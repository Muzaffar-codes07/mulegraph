"""E5 on a few made-up payments in AMLworld's format, never on the real file."""

import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from mulegraph.days import DAY_1
from mulegraph.eval import e5
from mulegraph.eval.__main__ import main
from mulegraph.models.graphsage import GraphSettings

HEADER = (
    "Timestamp,From Bank,Account,To Bank,Account,Amount Received,Receiving Currency,"
    "Amount Paid,Payment Currency,Payment Format,Is Laundering"
)
# Someone pays 4,000 rupees and the other side receives 50 dollars: a dollar is 80 rupees.
RATE = "2022/09/01 00:10,09,R,09,S,50,US Dollar,4000,Rupee,ACH,0"


def line(day, src, dst, amount=10, bad=0, currency="US Dollar", time="12:00") -> str:
    """One payment. Accounts are written as bank:number."""
    (from_bank, a), (to_bank, b) = src.split(":"), dst.split(":")
    money = f"{amount},{currency},{amount},{currency}"
    return f"2022/09/{day:02d} {time},{from_bank},{a},{to_bank},{b},{money},ACH,{bad}"


def read(tmp_path: Path, *lines: str) -> e5.Amlworld:
    path = tmp_path / "HI-Small_Trans.csv"
    path.write_text("\n".join([HEADER, RATE, *lines]) + "\n", encoding="utf-8")
    return e5.Amlworld(path)


def test_amounts_become_rupees_and_the_first_day_becomes_day_1(tmp_path):
    data = read(
        tmp_path,
        line(2, "01:A", "02:B", amount=10),
        line(2, "01:A", "02:B", amount=10, currency="Rupee", time="13:00"),
    )
    assert data.payments["amount_paise"].tolist() == [400_000, 80_000, 1_000]
    assert data.payments["amount_paise"].dtype == "int64"
    assert data.payments["ts"].tolist() == [
        DAY_1 + pd.Timedelta(minutes=10),
        DAY_1 + pd.Timedelta(days=1, hours=12),
        DAY_1 + pd.Timedelta(days=1, hours=13),
    ]


def test_a_currency_can_get_its_rate_from_the_other_direction(tmp_path):
    bought = "2022/09/02 12:00,01,A,02,B,0.5,Bitcoin,10000,US Dollar,ACH,0"
    data = read(tmp_path, bought, line(3, "01:A", "02:B", amount=2, currency="Bitcoin"))
    assert data.payments["amount_paise"].iloc[-1] == 2 * 20_000 * 80 * 100


def test_a_currency_without_a_rate_is_an_error(tmp_path):
    with pytest.raises(ValueError, match="Yen"):
        read(tmp_path, line(2, "01:A", "02:B", currency="Yen"))


def test_payments_to_yourself_and_after_day_10_are_dropped(tmp_path):
    data = read(
        tmp_path,
        line(2, "01:A", "01:A"),
        line(10, "01:A", "02:B", time="23:59"),
        line(11, "01:A", "02:C", bad=1, time="00:00"),
    )
    assert len(data.payments) == 2  # the one with the rate, and the one on day 10
    assert len(data.accounts) == 4  # C is only in a dropped payment


def test_the_same_number_at_two_banks_is_two_accounts(tmp_path):
    data = read(tmp_path, line(2, "01:A", "02:A"))
    assert len(data.accounts) == 4
    assert data.accounts["bank_id"].tolist() == ["01", "02", "09", "09"]
    assert data.payments[["src_account", "dst_account"]].iloc[-1].tolist() == [0, 1]


def every_day(src: str, dst: str) -> list[str]:
    return [line(day, src, dst, time="01:00") for day in range(1, 11)]


def test_both_sides_are_positive_from_the_first_laundering_payment_on(tmp_path):
    data = read(tmp_path, *every_day("01:A", "02:B"), line(3, "01:A", "02:B", bad=1))
    for cp in data.checkpoints("train"):
        now = cp.labels.loc[[0, 1]].tolist() if 0 in cp.labels else None
        # Before it, they have done nothing wrong yet, but they aren't ordinary accounts either.
        assert now == ([1, 1] if cp.ts >= DAY_1 + pd.Timedelta(days=2, hours=12) else None)


def test_accounts_that_first_launder_in_another_part_have_no_label(tmp_path):
    data = read(
        tmp_path,
        *every_day("01:A", "02:B"),
        *every_day("03:C", "04:D"),
        *every_day("05:E", "06:F"),
        *every_day("07:G", "08:H"),
        line(2, "01:A", "02:B", bad=1),
        line(7, "03:C", "04:D", bad=1),
        line(9, "05:E", "06:F", bad=1),
        line(9, "01:A", "02:B", bad=1),  # the second time changes nothing
    )
    ordinary = {6: 0, 7: 0}
    last = {part: data.checkpoints(part)[-1] for part in ("train", "validation", "test")}
    assert last["train"].labels.drop([8, 9]).to_dict() == {0: 1, 1: 1} | ordinary
    assert last["validation"].labels.to_dict() == {2: 1, 3: 1} | ordinary
    assert last["test"].labels.to_dict() == {4: 1, 5: 1} | ordinary


def test_the_checkpoints_cover_their_own_days_every_6_hours(tmp_path):
    data = read(tmp_path, *every_day("01:A", "02:B"))
    days = {}
    for part in ("train", "validation", "test"):
        times = [cp.ts for cp in data.checkpoints(part)]
        days[part] = (len(times), (times[0] - DAY_1) / e5.DAY, (times[-1] - DAY_1) / e5.DAY)
    assert days == {"train": (24, 0.25, 6), "validation": (8, 6.25, 8), "test": (8, 8.25, 10)}


def test_what_amlworld_does_not_tell_is_held_at_zero(tmp_path):
    cp = read(tmp_path, *every_day("01:A", "02:B")).checkpoints("train")[-1]
    assert (cp.features[["account_age_days", "balance_ratio"]] == 0).all(axis=None)
    assert (cp.features["in_count_24h"] > 0).any()
    wanted = cp.features.loc[cp.graph.account_ids].fillna({"dwell_median_min": 7 * 24 * 60})
    np.testing.assert_allclose(cp.graph.x.numpy(), wanted.to_numpy(), rtol=1e-6)


def small_world() -> list[str]:
    """Forty people who pay each other, and a pair that launders in each part."""
    rng = np.random.default_rng(0)
    lines = []
    for day in range(1, 11):
        for person in range(40):
            other = (person + int(rng.integers(1, 40))) % 40
            amount = int(rng.integers(5, 90))
            lines.append(line(day, f"01:P{person:02d}", f"02:P{other:02d}", amount))
    for pair, day in enumerate([1, 2, 4, 5, 7, 8, 9, 10]):
        for hour in range(1, 5):
            src, dst = f"03:M{pair}", f"04:N{pair}"
            lines.append(line(day, src, dst, 5_000, bad=1, time=f"{hour:02d}:00"))
    return lines


@pytest.fixture
def small(tmp_path, monkeypatch) -> Path:
    """A working folder with a small dataset, and models that train in no time."""
    folder = tmp_path / "data/amlworld"
    folder.mkdir(parents=True)
    read(folder, *small_world())
    monkeypatch.chdir(tmp_path)
    quick = GraphSettings(
        hidden=8, embedding=4, learning_rate=0.01, max_epochs=2, patience=2, seed=0
    )
    monkeypatch.setattr(e5, "load_settings", lambda: quick)
    few_trees = e5.xgboost_defaults() | {"n_estimators": 20}
    monkeypatch.setattr(e5, "xgboost_defaults", lambda: few_trees)
    return tmp_path


def test_the_result_has_every_method_and_the_average_of_the_seeds(small):
    main(["E5"])
    body = json.loads((small / "results/e5.json").read_text(encoding="utf-8"))
    names = ["mulegraph", "per_account", "per_account_same_days", "rules"]
    assert body["exp"] == "e5"
    assert body["part"] == "test"
    assert 0 < body["mule_share"] < 1
    assert [row["model"] for row in body["rows"]] == names
    assert len(body["details"]) == len(e5.SEEDS) * len(names)
    details = pd.DataFrame(body["details"])
    for row in body["rows"]:
        each = details.loc[details["model"] == row["model"], "pr_auc"]
        assert row["pr_auc"] == pytest.approx(each.mean(), abs=1e-3)
        assert 0 < row["pr_auc"] <= 1


def test_the_same_days_baseline_trains_on_what_mulegraphs_xgboost_sees(small, monkeypatch):
    seen = {}

    class Spy(e5.PerAccountScorer):
        def fit(self, train, val):
            seen.setdefault(len(train), [cp.ts for cp in train])
            super().fit(train, val)

    monkeypatch.setattr(e5, "PerAccountScorer", Spy)
    e5.run("validation")
    assert sorted(seen) == [10, 24]
    assert seen[10] == seen[24][14:]


# The download script


@pytest.fixture
def script(tmp_path, monkeypatch):
    path = Path(__file__).parents[2] / "scripts/get_amlworld.py"
    spec = importlib.util.spec_from_file_location("get_amlworld", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    source = tmp_path / "on-kaggle.csv"
    source.write_bytes(b"hello")
    monkeypatch.setattr(module, "URL", source.as_uri())
    monkeypatch.setattr(
        module, "SHA256", "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"
    )
    monkeypatch.chdir(tmp_path)
    return module


def test_the_script_downloads_the_file_once(script, tmp_path):
    script.main()
    assert e5.FILE.read_bytes() == b"hello"
    (tmp_path / "on-kaggle.csv").unlink()
    script.main()  # already there, so it doesn't need Kaggle


def test_a_file_with_other_content_is_refused(script, tmp_path):
    (tmp_path / "on-kaggle.csv").write_bytes(b"hello, half of it")
    with pytest.raises(SystemExit, match="expected"):
        script.main()
    assert list(e5.FILE.parent.iterdir()) == []
