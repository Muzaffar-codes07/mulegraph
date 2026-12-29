"""Tests for SQLAlchemy ORM models, Alembic migrations, and model-migration parity (#32)."""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import inspect

from api.app import models  # noqa: F401 - ensure all ORM tables are registered
from api.app.db import Base, make_engine

ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = ROOT / "api" / "alembic.ini"


def _alembic_config(db_url: str) -> Config:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


def test_alembic_upgrade_and_downgrade_on_empty_db(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'upgrade.db'}"
    cfg = _alembic_config(db_url)

    command.upgrade(cfg, "head")
    engine = make_engine(db_url)
    try:
        tables = set(inspect(engine).get_table_names()) - {"alembic_version"}
        assert tables == set(Base.metadata.tables)
    finally:
        engine.dispose()

    command.downgrade(cfg, "base")
    engine = make_engine(db_url)
    try:
        tables_after = set(inspect(engine).get_table_names()) - {"alembic_version"}
        assert tables_after == set()
    finally:
        engine.dispose()


def test_models_match_migration(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'parity.db'}"
    command.upgrade(_alembic_config(db_url), "head")

    engine = make_engine(db_url)
    try:
        insp = inspect(engine)
        db_tables = set(insp.get_table_names()) - {"alembic_version"}
        assert db_tables == set(Base.metadata.tables)

        for table_name, model_table in Base.metadata.tables.items():
            db_cols = {c["name"]: c for c in insp.get_columns(table_name)}
            model_cols = {c.name: c for c in model_table.columns}
            assert set(db_cols) == set(model_cols), f"Column mismatch on {table_name}"
            for col_name, model_col in model_cols.items():
                assert db_cols[col_name]["nullable"] == model_col.nullable, (
                    f"Nullability mismatch on {table_name}.{col_name}"
                )

            db_pk = insp.get_pk_constraint(table_name)["constrained_columns"]
            model_pk = [c.name for c in model_table.primary_key.columns]
            assert db_pk == model_pk, f"PK mismatch on {table_name}"

            db_uniques = {
                tuple(u["column_names"])
                for u in insp.get_unique_constraints(table_name)
                if u.get("column_names")
            }
            model_uniques = {
                tuple(c.name for c in u.columns)
                for u in model_table.constraints
                if u.__class__.__name__ == "UniqueConstraint"
            }
            assert db_uniques == model_uniques, f"Unique constraint mismatch on {table_name}"

            db_fks = {
                (
                    tuple(fk["constrained_columns"]),
                    fk["referred_table"],
                    tuple(fk["referred_columns"]),
                )
                for fk in insp.get_foreign_keys(table_name)
            }
            model_fks = {
                (
                    (fk.parent.name,),
                    fk.column.table.name,
                    (fk.column.name,),
                )
                for fk in model_table.foreign_keys
            }
            assert db_fks == model_fks, f"FK mismatch on {table_name}"

            db_indexes = {
                ix["name"]: (tuple(ix["column_names"]), bool(ix["unique"]))
                for ix in insp.get_indexes(table_name)
                if not ix.get("duplicates_constraint")
            }
            model_indexes = {
                ix.name: (tuple(col.name for col in ix.columns), bool(ix.unique))
                for ix in model_table.indexes
            }
            assert db_indexes == model_indexes, (
                f"Index mismatch on {table_name}: db={db_indexes}, model={model_indexes}"
            )

        with engine.connect() as conn:
            mc = MigrationContext.configure(conn)
            diffs = compare_metadata(mc, Base.metadata)
            assert diffs == [], f"Alembic detected schema drift: {diffs}"
    finally:
        engine.dispose()


def test_api_startup_does_not_create_tables(tmp_path: Path) -> None:
    db_path = tmp_path / "startup.db"
    db_url = f"sqlite:///{db_path}"
    env = os.environ.copy()
    env["DATABASE_URL"] = db_url
    env["JWT_SECRET"] = secrets.token_hex(32)
    env["PYTHONPATH"] = str(ROOT)
    script = (
        "from fastapi.testclient import TestClient\n"
        "from api.app.main import app\n"
        "with TestClient(app) as client:\n"
        "    res = client.get('/health')\n"
        "    assert res.status_code == 200\n"
    )
    subprocess.run([sys.executable, "-c", script], cwd=str(ROOT), env=env, check=True)

    engine = make_engine(db_url)
    try:
        assert inspect(engine).get_table_names() == []
    finally:
        engine.dispose()
