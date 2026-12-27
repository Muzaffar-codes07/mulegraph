"""Follow stolen money from account to account, with one of two rules.

fifo: each account the money reaches is a queue, so what came in first goes out first. Money that
was already there when the stolen money arrived came in earlier, so it goes out before it.

proportional: an account's money is mixed. If a quarter of it is stolen, a quarter of every payment
it makes is stolen too.
"""

from collections import deque
from dataclasses import dataclass

import pandas as pd

EDGE_COLUMNS = ["src", "dst", "ts", "amount", "tainted", "hop"]
FREEZE_COLUMNS = ["account_id", "bank_id", "tainted_held", "recoverable"]

WEEK = pd.Timedelta(days=7)

# Part of an account's money: paise, and when it arrived if it is stolen (None if it is not).
Lot = tuple[int, pd.Timestamp | None]


@dataclass(frozen=True)
class Complaint:
    """The payment a victim reported. The amount is in paise."""

    dst_account: str
    ts: pd.Timestamp
    amount: int
    reported_at: pd.Timestamp


@dataclass(frozen=True)
class TraceResult:
    """Where the stolen money is. Every amount is in paise.

    stolen = tainted_held of the freeze list + lost_to_cashout + untraced
    """

    edges: pd.DataFrame  # src, dst, ts, amount, tainted, hop: each payment that moved stolen money
    freeze_list: pd.DataFrame  # account_id, bank_id, tainted_held, recoverable: largest first
    lost_to_cashout: int  # withdrawn as cash or spent at a shop
    untraced: int  # moved on after the last hop or after the window


def trace(
    complaint: Complaint,
    payments: pd.DataFrame,
    balances: pd.Series,
    scores: pd.Series | None = None,
    rule: str = "fifo",
    max_hops: int = 4,
    window: pd.Timedelta = WEEK,
) -> TraceResult:
    """Follow one reported payment until the moment it was reported.

    balances: paise in each account at reported_at, indexed by account_id.
    rule: "fifo" or "proportional", explained at the top of this file.
    max_hops: counted from the account the victim paid, which is hop 0.
    window: how long stolen money may wait in an account and still be followed.
    scores: not used yet. #71 adds it.
    """
    if rule not in RULES:
        raise ValueError(f"unknown rule {rule!r}: use one of {', '.join(RULES)}")
    take = RULES[rule]
    known = (payments["ts"] >= complaint.ts) & (payments["ts"] <= complaint.reported_at)
    events = payments[known].sort_values(["ts", "txn_id"])
    reported = events[
        (events["ts"] == complaint.ts)
        & (events["dst_account"] == complaint.dst_account)
        & (events["amount_paise"] == complaint.amount)
    ]
    if reported.empty:
        raise ValueError(f"payments do not contain the reported payment {complaint}")
    stolen_txn = reported["txn_id"].iloc[0]

    balance = _balances_before(events, balances)  # of accounts the money hasn't reached
    lots: dict[str, deque[Lot]] = {}  # of accounts it has reached, oldest first
    hops: dict[str, int] = {}
    banks: dict[str, str] = {}
    edges = []
    lost = untraced = 0

    for p in events.itertuples():
        src, dst, amount = p.src_account, p.dst_account, p.amount_paise
        moved: list[Lot] = [(amount, None)]
        hop = 0
        if src in lots:
            moved = take(lots[src], amount, src)
            hop = hops[src] + 1
            for i, (part, arrived) in enumerate(moved):
                if arrived and (hop > max_hops or p.ts > arrived + window):
                    untraced += part
                    moved[i] = (part, None)
        else:
            balance[src] -= amount
        if p.txn_id == stolen_txn:
            moved = [(amount, p.ts)]

        tainted = sum(part for part, arrived in moved if arrived)
        if tainted and hop:
            edges.append((src, dst, p.ts, amount, tainted, hop))
        if tainted and (p.channel == "P2M" or dst.startswith("CASH_")):
            lost += tainted
            tainted = 0
            moved = [(amount, None)]

        if tainted:
            if dst not in lots:
                if balance[dst] < 0:
                    raise _mismatch(dst)
                lots[dst] = deque([(balance[dst], None)])
            hops[dst] = min(hop, hops.get(dst, hop))
            banks[dst] = p.dst_bank
        if dst in lots:
            lots[dst].extend((part, p.ts if arrived else None) for part, arrived in moved)
        else:
            balance[dst] += amount

    held = {a: sum(part for part, arrived in queue if arrived) for a, queue in lots.items()}
    freeze_list = pd.DataFrame(
        [(a, banks[a], h, min(h, int(balances[a]))) for a, h in held.items() if h],
        columns=FREEZE_COLUMNS,
    ).sort_values(["recoverable", "account_id"], ascending=[False, True], ignore_index=True)
    return TraceResult(pd.DataFrame(edges, columns=EDGE_COLUMNS), freeze_list, lost, untraced)


def _balances_before(events: pd.DataFrame, balances: pd.Series) -> dict[str, int]:
    """What each account in events had before the first of them."""
    came_in = events.groupby("dst_account")["amount_paise"].sum()
    went_out = events.groupby("src_account")["amount_paise"].sum()
    change = came_in.sub(went_out, fill_value=0).astype("int64")
    return (balances.loc[change.index] - change).to_dict()


def _take_first(queue: deque[Lot], amount: int, account: str) -> list[Lot]:
    """Take an amount from the front of an account's queue."""
    taken = []
    while amount:
        if not queue:
            raise _mismatch(account)
        part, arrived = queue.popleft()
        if part > amount:
            queue.appendleft((part - amount, arrived))
            part = amount
        taken.append((part, arrived))
        amount -= part
    return taken


def _take_share(queue: deque[Lot], amount: int, account: str) -> list[Lot]:
    """Take the same share of all the money in an account.

    Whole paise only: the stolen part is rounded down, and the account's own money fills the gap.
    """
    total = sum(part for part, _ in queue)
    if amount > total:
        raise _mismatch(account)
    parts: dict[pd.Timestamp | None, int] = {}  # by arrival time, so that the list stays short
    for part, arrived in queue:
        parts[arrived] = parts.get(arrived, 0) + part
    parts[None] = parts.pop(None, 0)  # the account's own money goes last
    queue.clear()
    taken = []
    seen = out = 0
    for arrived, part in parts.items():
        seen += part
        share = amount * seen // total - out
        out += share
        if share:
            taken.append((share, arrived))
        if part > share:
            queue.append((part - share, arrived))
    return taken


RULES = {"fifo": _take_first, "proportional": _take_share}


def _mismatch(account: str) -> ValueError:
    return ValueError(f"the balance of {account} does not fit its payments: it goes below zero")
