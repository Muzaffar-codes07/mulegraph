"""Exact paisa-level taint ledger tracking scam money flows."""

from __future__ import annotations

from collections import defaultdict

import pandas as pd


class TaintLedger:
    """Tracks held tainted money per (scam_case_id, account_idx) in exact integer paise.

    Conservation invariant:
    For every scam_case_id, the total amount injected from victim(s) equals the sum of
    held balances across all accounts (including ATM cash-out sinks).
    """

    def __init__(self, account_ids: list[str]) -> None:
        self._account_ids = account_ids
        self._held: dict[tuple[str, int], int] = defaultdict(int)
        self._cases: list[str] = []
        self._accounts: list[str] = []
        self._txns: list[int] = []
        self._ts: list[int] = []  # integer epoch microseconds
        self._in: list[int] = []
        self._out: list[int] = []
        self._after: list[int] = []

    def held(self, case_id: str, account_idx: int) -> int:
        return self._held.get((case_id, account_idx), 0)

    def inject(
        self,
        case_id: str,
        dst_idx: int,
        txn_id: int,
        ts_us: int,
        amount_paise: int,
    ) -> None:
        """Record victim -> first-hop inflow of new stolen money."""
        if amount_paise <= 0:
            raise ValueError("amount_paise must be positive")
        new_held = self._held[(case_id, dst_idx)] + amount_paise
        self._held[(case_id, dst_idx)] = new_held

        self._cases.append(case_id)
        self._accounts.append(self._account_ids[dst_idx])
        self._txns.append(txn_id)
        self._ts.append(ts_us)
        self._in.append(amount_paise)
        self._out.append(0)
        self._after.append(new_held)

    def transfer(
        self,
        case_id: str,
        src_idx: int,
        dst_idx: int,
        txn_id: int,
        ts_us: int,
        amount_paise: int,
    ) -> int:
        """Move up to amount_paise of tainted money from src to dst.

        Returns the actual tainted amount moved (exact integer paise).
        """
        available = self._held.get((case_id, src_idx), 0)
        moved = min(available, amount_paise)
        if moved <= 0:
            return 0

        src_after = available - moved
        self._held[(case_id, src_idx)] = src_after
        dst_after = self._held[(case_id, dst_idx)] + moved
        self._held[(case_id, dst_idx)] = dst_after

        # Debit row on sender
        self._cases.append(case_id)
        self._accounts.append(self._account_ids[src_idx])
        self._txns.append(txn_id)
        self._ts.append(ts_us)
        self._in.append(0)
        self._out.append(moved)
        self._after.append(src_after)

        # Credit row on receiver
        self._cases.append(case_id)
        self._accounts.append(self._account_ids[dst_idx])
        self._txns.append(txn_id)
        self._ts.append(ts_us)
        self._in.append(moved)
        self._out.append(0)
        self._after.append(dst_after)

        return moved

    def to_dataframe(self) -> pd.DataFrame:
        if not self._cases:
            return pd.DataFrame(
                {
                    "scam_case_id": pd.Series(dtype="object"),
                    "account_id": pd.Series(dtype="object"),
                    "txn_id": pd.Series(dtype="int64"),
                    "ts": pd.Series(dtype="datetime64[us]"),
                    "amount_in_paise": pd.Series(dtype="int64"),
                    "amount_out_paise": pd.Series(dtype="int64"),
                    "held_after_paise": pd.Series(dtype="int64"),
                }
            )
        return pd.DataFrame(
            {
                "scam_case_id": self._cases,
                "account_id": self._accounts,
                "txn_id": self._txns,
                "ts": pd.to_datetime(self._ts, unit="us"),
                "amount_in_paise": self._in,
                "amount_out_paise": self._out,
                "held_after_paise": self._after,
            }
        )
