"""Data contracts: every Parquet file the pipeline writes or reads.

Money is integer paise. Times are simulated IST with no timezone attached.
Ground truth is not here on purpose: it lives in mulegraph/truth.py.

These contracts are frozen on 21 Dec 2026. Changing one needs all three approvals.
"""

import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

BANKS = ("A", "B", "C", "D", "E", "F", "G", "H")
PERSONAS = ("student", "salaried", "shopkeeper", "elderly", "merchant", "cash_sink")
CHANNELS = ("P2P", "P2M", "SALARY", "PENSION", "ATM_CASHOUT")
MODELS = ("mulegraph", "per_account", "rules")

FEATURE_COLUMNS = (
    "in_count_24h",
    "out_count_24h",
    "in_amt_24h",
    "out_amt_24h",
    "in_amt_7d",
    "out_amt_7d",
    "pass_through_24h",
    "dwell_median_min",
    "new_senders_24h",
    "uniq_cp_7d",
    "fan_in_7d",
    "fan_out_7d",
    "night_share_7d",
    "round_share_7d",
    "account_age_days",
    "dormant_days_before",
    "cross_bank_share_7d",
    "balance_ratio",
)

ACCOUNT_ID = r"^(A\d{6}|CASH_[A-H])$"
COMPLAINT_ID = r"^C\d{4,}$"

TS = pa.timestamp("us")


class SchemaError(ValueError):
    """A table or file does not match its contract."""


@dataclass(frozen=True)
class TableSpec:
    """One Parquet file: its columns, and the rules its values must follow."""

    name: str
    schema: pa.Schema
    key: tuple[str, ...] = ()
    allowed: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    patterns: Mapping[str, str] = field(default_factory=dict)
    above_zero: tuple[str, ...] = ()
    zero_or_more: tuple[str, ...] = ()

    @property
    def filename(self) -> str:
        return f"{self.name}.parquet"


def col(name: str, kind: pa.DataType, optional: bool = False) -> pa.Field:
    return pa.field(name, kind, nullable=optional)


ACCOUNTS = TableSpec(
    "accounts",
    pa.schema(
        [
            col("account_id", pa.string()),
            col("bank_id", pa.string()),
            col("persona", pa.string()),
            col("opened_at", TS),
            col("initial_balance_paise", pa.int64()),
        ]
    ),
    key=("account_id",),
    allowed={"bank_id": BANKS, "persona": PERSONAS},
    patterns={"account_id": ACCOUNT_ID},
    zero_or_more=("initial_balance_paise",),
)

PAYMENTS = TableSpec(
    "payments",
    pa.schema(
        [
            col("txn_id", pa.int64()),
            col("ts", TS),
            col("src_account", pa.string()),
            col("dst_account", pa.string()),
            col("amount_paise", pa.int64()),
            col("channel", pa.string()),
            col("src_bank", pa.string()),
            col("dst_bank", pa.string()),
        ]
    ),
    key=("txn_id",),
    allowed={"channel": CHANNELS, "src_bank": BANKS, "dst_bank": BANKS},
    patterns={"src_account": ACCOUNT_ID, "dst_account": ACCOUNT_ID},
    above_zero=("amount_paise",),
)

COMPLAINTS = TableSpec(
    "complaints",
    pa.schema(
        [
            col("complaint_id", pa.string()),
            col("victim_account", pa.string()),
            col("txn_id", pa.int64()),
            col("amount_paise", pa.int64()),
            col("reported_at", TS),
        ]
    ),
    key=("complaint_id",),
    patterns={"complaint_id": COMPLAINT_ID, "victim_account": ACCOUNT_ID},
    above_zero=("amount_paise",),
)

# A feature can be empty when it has no meaning yet, such as dwell time with no money in.
FEATURES = TableSpec(
    "features",
    pa.schema(
        [col("checkpoint_ts", TS), col("account_id", pa.string())]
        + [col(name, pa.float64(), optional=True) for name in FEATURE_COLUMNS]
    ),
    key=("checkpoint_ts", "account_id"),
    patterns={"account_id": ACCOUNT_ID},
)

SCORES = TableSpec(
    "scores",
    pa.schema(
        [
            col("model", pa.string()),
            col("checkpoint_ts", TS),
            col("account_id", pa.string()),
            col("score", pa.float32()),
        ]
    ),
    key=("model", "checkpoint_ts", "account_id"),
    allowed={"model": MODELS},
    patterns={"account_id": ACCOUNT_ID},
)

# factors is a JSON list of {"feature": str, "value": number, "shap": number}.
EXPLANATIONS = TableSpec(
    "explanations",
    pa.schema(
        [
            col("model", pa.string()),
            col("checkpoint_ts", TS),
            col("account_id", pa.string()),
            col("factors", pa.string()),
            col("text", pa.string()),
        ]
    ),
    key=("model", "checkpoint_ts", "account_id"),
    allowed={"model": MODELS},
    patterns={"account_id": ACCOUNT_ID},
)


def write_table(df: pd.DataFrame, folder: Path, spec: TableSpec) -> Path:
    """Check df against its contract, then write it. Nothing is written if it fails."""
    table = _to_arrow(df, spec)
    _check_values(table, spec)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / spec.filename
    pq.write_table(table, path)
    return path


def read_table(folder: Path, spec: TableSpec) -> pd.DataFrame:
    """Read one file and check it against its contract."""
    table = pq.read_table(Path(folder) / spec.filename)
    _check_columns(table.column_names, spec)
    table = table.select(spec.schema.names)
    for want in spec.schema:
        got = table.schema.field(want.name).type
        # Plain pandas saves text as large_string. The content is the same.
        if got != want.type and not (pa.types.is_large_string(got) and want.type == pa.string()):
            raise SchemaError(f"{spec.name}.{want.name} is {got}, expected {want.type}")
    table = table.cast(pa.schema([f.with_nullable(True) for f in spec.schema]))
    _check_values(table, spec)
    return table.to_pandas()


@dataclass(frozen=True)
class Meta:
    """meta.json: how a simulated dataset was made."""

    level: int
    seed: int
    start_ts: str
    end_ts: str
    n_accounts: int
    n_payments: int
    n_rings: int
    git_commit: str

    def write(self, folder: Path) -> None:
        text = json.dumps(asdict(self), indent=2) + "\n"
        (Path(folder) / "meta.json").write_text(text, encoding="utf-8")

    @classmethod
    def read(cls, folder: Path) -> "Meta":
        body = json.loads((Path(folder) / "meta.json").read_text(encoding="utf-8"))
        want = {f.name for f in fields(cls)}
        if set(body) != want:
            raise SchemaError(f"meta.json must have exactly these fields: {sorted(want)}")
        return cls(**body)


@dataclass(frozen=True)
class Dataset:
    """What models, features and tracing may see. It never holds ground truth."""

    accounts: pd.DataFrame
    payments: pd.DataFrame
    complaints: pd.DataFrame
    meta: Meta


def read_dataset(path: Path) -> Dataset:
    """Read one simulated dataset, such as data/sim/level3_seed42."""
    return Dataset(
        accounts=read_table(path, ACCOUNTS),
        payments=read_table(path, PAYMENTS),
        complaints=read_table(path, COMPLAINTS),
        meta=Meta.read(path),
    )


def _check_columns(names: list[str], spec: TableSpec) -> None:
    want = set(spec.schema.names)
    if missing := sorted(want - set(names)):
        raise SchemaError(f"{spec.name} is missing columns: {missing}")
    if extra := sorted(set(names) - want):
        raise SchemaError(f"{spec.name} has unexpected columns: {extra}")


def _to_arrow(df: pd.DataFrame, spec: TableSpec) -> pa.Table:
    _check_columns([str(c) for c in df.columns], spec)
    for f in spec.schema:
        values = df[f.name]
        # Arrow would quietly accept both of these and change what the numbers mean.
        if pa.types.is_integer(f.type) and len(df) and not pd.api.types.is_integer_dtype(values):
            raise SchemaError(f"{spec.name}.{f.name} must be an integer, not {values.dtype}")
        if isinstance(values.dtype, pd.DatetimeTZDtype):
            raise SchemaError(f"{spec.name}.{f.name} must not carry a timezone")
    arrays = []
    for f in spec.schema:
        try:
            arrays.append(pa.Array.from_pandas(df[f.name], type=f.type))
        except (pa.ArrowInvalid, pa.ArrowTypeError) as err:
            raise SchemaError(f"{spec.name}.{f.name} is not {f.type}: {err}") from err
    return pa.Table.from_arrays(arrays, schema=spec.schema)


def _check_values(table: pa.Table, spec: TableSpec) -> None:
    for f in spec.schema:
        if not f.nullable and table[f.name].null_count:
            raise SchemaError(f"{spec.name}.{f.name} has empty values")

    for name, options in spec.allowed.items():
        _reject(table, spec, name, pc.is_in(table[name], pa.array(options)), "an allowed value")
    for name, pattern in spec.patterns.items():
        _reject(table, spec, name, pc.match_substring_regex(table[name], pattern), "a valid ID")
    for name in spec.above_zero:
        _reject(table, spec, name, pc.greater(table[name], 0), "above 0")
    for name in spec.zero_or_more:
        _reject(table, spec, name, pc.greater_equal(table[name], 0), "0 or more")

    if spec.key:
        key = list(spec.key)
        if table.group_by(key).aggregate([]).num_rows != table.num_rows:
            raise SchemaError(f"{spec.name} has duplicate rows for {', '.join(key)}")

    if spec is EXPLANATIONS:
        for text in table["factors"].to_pylist():
            _check_factors(text)


def _reject(table: pa.Table, spec: TableSpec, name: str, ok: pa.ChunkedArray, rule: str) -> None:
    # An empty value in an optional column gives a null here, and is fine.
    bad = table[name].filter(pc.invert(pc.fill_null(ok, True)))
    if len(bad):
        examples = pc.unique(bad).to_pylist()[:3]
        raise SchemaError(f"{spec.name}.{name} must be {rule}; found {examples}")


def _check_factors(text: str) -> None:
    try:
        factors = json.loads(text)
    except json.JSONDecodeError as err:
        raise SchemaError(f"explanations.factors is not JSON: {text[:60]!r}") from err
    keys = {"feature", "value", "shap"}
    if not isinstance(factors, list) or any(
        not isinstance(f, dict) or set(f) != keys for f in factors
    ):
        raise SchemaError("explanations.factors must be a JSON list of {feature, value, shap}")
