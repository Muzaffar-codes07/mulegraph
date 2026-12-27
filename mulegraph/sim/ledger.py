"""Taint ledger and ground-truth builder for the simulator (#108 / #16).

Tracks clean vs. tainted money per account and per scam case in integer paise so
normal-life spending stays clean and stolen money is strictly conserved.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from mulegraph.truth import Truth


@dataclass(frozen=True)
class ScamRecord:
    """One initial scam payment (victim -> L1 mule) eligible for reporting."""

    case_id: str
    victim_idx: int
    txn_id: int
    ts_us: int
    amount_paise: int


class TaintLedger:
    """Tracks per-case tainted balances, payment provenance, and account roles."""

    def __init__(self, account_ids: list[str]) -> None:
        self.account_ids = account_ids
        n = len(account_ids)
        self.roles: list[str] = ["normal"] * n
        self.ring_ids: list[str | None] = [None] * n
        self.recruited_us: list[int | None] = [None] * n
        self.first_scam_in_us: list[int | None] = [None] * n
        self._held: dict[int, dict[str, int]] = {}
        self._tainted_sum = np.zeros(n, dtype=np.int64)
        self._pay_cases: list[str | None] = []
        self._rows: list[tuple[str, str, int, pd.Timestamp, int, int, int]] = []
        self.scam_records: list[ScamRecord] = []

    def assign_role(self, acc_idx: int, role: str, ring_id: str, recruited_us: int) -> None:
        self.roles[acc_idx] = role
        self.ring_ids[acc_idx] = ring_id
        self.recruited_us[acc_idx] = recruited_us

    def tainted_total(self, acc_idx: int) -> int:
        return int(self._tainted_sum[acc_idx])

    def held_for(self, acc_idx: int, case_id: str) -> int:
        return self._held.get(acc_idx, {}).get(case_id, 0)

    def clean_balances(self, balances: np.ndarray) -> np.ndarray:
        return balances - self._tainted_sum

    def record_clean_payment(self) -> None:
        self._pay_cases.append(None)

    def record_theft(
        self, case_id: str, victim_idx: int, dst_idx: int, txn_id: int, ts_us: int, amt: int
    ) -> None:
        self._pay_cases.append(case_id)
        if self.roles[victim_idx] == "normal":
            self.roles[victim_idx] = "victim"
        new_dst = self._credit(dst_idx, case_id, amt, ts_us)
        self._add_row(case_id, dst_idx, txn_id, ts_us, amt, 0, new_dst)
        self.scam_records.append(ScamRecord(case_id, victim_idx, txn_id, ts_us, amt))

    def record_transfer(
        self,
        case_id: str,
        src_idx: int,
        dst_idx: int,
        txn_id: int,
        ts_us: int,
        amt: int,
        *,
        is_cashout: bool,
    ) -> None:
        self._pay_cases.append(case_id)
        new_src = self._debit(src_idx, case_id, amt)
        self._add_row(case_id, src_idx, txn_id, ts_us, 0, amt, new_src)
        if is_cashout:
            # #16: CASH_* sinks and P2M shop purchases count as cashed out and stop the taint.
            return
        new_dst = self._credit(dst_idx, case_id, amt, ts_us)
        self._add_row(case_id, dst_idx, txn_id, ts_us, amt, 0, new_dst)

    def _credit(self, acc_idx: int, case_id: str, amt: int, ts_us: int) -> int:
        bucket = self._held.setdefault(acc_idx, {})
        new_held = bucket.get(case_id, 0) + amt
        bucket[case_id] = new_held
        self._tainted_sum[acc_idx] += amt
        prev = self.first_scam_in_us[acc_idx]
        if prev is None or ts_us < prev:
            self.first_scam_in_us[acc_idx] = ts_us
        return new_held

    def _debit(self, acc_idx: int, case_id: str, amt: int) -> int:
        bucket = self._held[acc_idx]
        new_held = bucket[case_id] - amt
        if new_held < 0:
            raise ValueError(f"Negative tainted balance for {self.account_ids[acc_idx]} {case_id}")
        if new_held == 0:
            del bucket[case_id]
        else:
            bucket[case_id] = new_held
        self._tainted_sum[acc_idx] -= amt
        return new_held

    def _add_row(
        self,
        case_id: str,
        acc_idx: int,
        txn_id: int,
        ts_us: int,
        amt_in: int,
        amt_out: int,
        held_after: int,
    ) -> None:
        self._rows.append(
            (
                case_id,
                self.account_ids[acc_idx],
                txn_id,
                pd.Timestamp(ts_us, unit="us"),
                amt_in,
                amt_out,
                held_after,
            )
        )

    def build_truth(self, txn_ids: list[int]) -> Truth:
        """Assemble validated Truth DataFrames (account, payment, and ledger tables)."""
        recruited = pd.Series(
            [pd.NaT if v is None else pd.Timestamp(v, unit="us") for v in self.recruited_us],
            dtype="datetime64[us]",
        )
        first_in = pd.Series(
            [pd.NaT if v is None else pd.Timestamp(v, unit="us") for v in self.first_scam_in_us],
            dtype="datetime64[us]",
        )
        accounts_df = pd.DataFrame(
            {
                "account_id": self.account_ids,
                "role": self.roles,
                "ring_id": self.ring_ids,
                "recruited_at": recruited,
                "first_scam_in_at": first_in,
            }
        )
        payments_df = pd.DataFrame(
            {"txn_id": np.asarray(txn_ids, dtype=np.int64), "scam_case_id": self._pay_cases}
        )
        cols = [
            "scam_case_id",
            "account_id",
            "txn_id",
            "ts",
            "amount_in_paise",
            "amount_out_paise",
            "held_after_paise",
        ]
        ledger_df = pd.DataFrame(self._rows, columns=cols)
        if ledger_df.empty:
            ledger_df["txn_id"] = ledger_df["txn_id"].astype("int64")
            ledger_df["ts"] = ledger_df["ts"].astype("datetime64[us]")
            for c in ("amount_in_paise", "amount_out_paise", "held_after_paise"):
                ledger_df[c] = ledger_df[c].astype("int64")
        return Truth(accounts=accounts_df, payments=payments_df, ledger=ledger_df)
