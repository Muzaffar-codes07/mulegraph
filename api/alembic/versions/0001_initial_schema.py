"""Initial MuleGraph PostgreSQL schema (06 Protocol and data).

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-19
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "datasets",
        sa.Column("level", sa.Integer(), primary_key=True),
        sa.Column("seed", sa.Integer(), nullable=False, server_default="42"),
        sa.Column("loaded_at", sa.DateTime(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("n_accounts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("n_payments", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("n_rings", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("start_ts", sa.String(32), nullable=False),
        sa.Column("end_ts", sa.String(32), nullable=False),
    )

    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("username", sa.String(64), nullable=False, unique=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("password_hash", sa.String(256), nullable=False),
    )
    op.create_index("ix_users_username", "users", ["username"], unique=True)

    op.create_table(
        "banks",
        sa.Column("bank_id", sa.String(8), primary_key=True),
        sa.Column("name", sa.String(64), nullable=False),
    )

    op.create_table(
        "accounts",
        sa.Column("level", sa.Integer(), primary_key=True),
        sa.Column("account_id", sa.String(32), primary_key=True),
        sa.Column("bank_id", sa.String(8), nullable=False),
        sa.Column("persona", sa.String(32), nullable=False),
        sa.Column("opened_at", sa.DateTime(), nullable=False),
        sa.Column("initial_balance_paise", sa.BigInteger(), nullable=False),
    )
    op.create_index("ix_accounts_bank_id", "accounts", ["bank_id"])

    op.create_table(
        "payments",
        sa.Column("level", sa.Integer(), primary_key=True),
        sa.Column("txn_id", sa.BigInteger(), primary_key=True),
        sa.Column("ts", sa.DateTime(), nullable=False),
        sa.Column("src_account", sa.String(32), nullable=False),
        sa.Column("dst_account", sa.String(32), nullable=False),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column("channel", sa.String(32), nullable=False),
        sa.Column("src_bank", sa.String(8), nullable=False),
        sa.Column("dst_bank", sa.String(8), nullable=False),
    )
    op.create_index("ix_payments_level_src_ts", "payments", ["level", "src_account", "ts"])
    op.create_index("ix_payments_level_dst_ts", "payments", ["level", "dst_account", "ts"])
    op.create_index("ix_payments_level_ts", "payments", ["level", "ts"])

    op.create_table(
        "scores",
        sa.Column("level", sa.Integer(), primary_key=True),
        sa.Column("model", sa.String(32), primary_key=True),
        sa.Column("checkpoint_ts", sa.DateTime(), primary_key=True),
        sa.Column("account_id", sa.String(32), primary_key=True),
        sa.Column("score", sa.Float(), nullable=False),
    )

    op.create_table(
        "explanations",
        sa.Column("level", sa.Integer(), primary_key=True),
        sa.Column("model", sa.String(32), primary_key=True),
        sa.Column("checkpoint_ts", sa.DateTime(), primary_key=True),
        sa.Column("account_id", sa.String(32), primary_key=True),
        sa.Column("factors", sa.JSON(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
    )

    op.create_table(
        "complaints",
        sa.Column("level", sa.Integer(), primary_key=True),
        sa.Column("complaint_id", sa.String(32), primary_key=True),
        sa.Column("victim_account", sa.String(32), nullable=False),
        sa.Column("txn_id", sa.BigInteger(), nullable=False),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column("reported_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_complaints_reported_at", "complaints", ["reported_at"])

    op.create_table(
        "cases",
        sa.Column("case_id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.String(32), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="NEW"),
        sa.Column("assigned_to", sa.String(64), nullable=True),
        sa.Column("notes", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("level", "account_id", name="uq_cases_level_account"),
    )

    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("username", sa.String(64), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("target", sa.String(128), nullable=False),
        sa.Column("ts", sa.DateTime(), nullable=False),
        sa.Column("detail", sa.JSON(), nullable=False),
    )
    op.create_index("ix_audit_log_target", "audit_log", ["target"])

    op.create_table(
        "results",
        sa.Column("exp_id", sa.String(32), primary_key=True),
        sa.Column("level", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("body", sa.JSON(), nullable=False),
    )

    # Protected ground-truth tables (read only by api/app/routers/results.py)
    op.create_table(
        "accounts_truth",
        sa.Column("level", sa.Integer(), primary_key=True),
        sa.Column("account_id", sa.String(32), primary_key=True),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("ring_id", sa.String(32), nullable=True),
        sa.Column("recruited_at", sa.DateTime(), nullable=True),
        sa.Column("first_scam_in_at", sa.DateTime(), nullable=True),
    )

    op.create_table(
        "payments_truth",
        sa.Column("level", sa.Integer(), primary_key=True),
        sa.Column("txn_id", sa.BigInteger(), primary_key=True),
        sa.Column("scam_case_id", sa.String(32), nullable=True),
    )


def downgrade() -> None:
    for table in (
        "payments_truth",
        "accounts_truth",
        "results",
        "audit_log",
        "cases",
        "complaints",
        "explanations",
        "scores",
        "payments",
        "accounts",
        "banks",
        "users",
        "datasets",
    ):
        op.drop_table(table)
