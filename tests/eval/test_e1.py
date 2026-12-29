"""E1 on made-up scores, small enough to work out every number by hand."""

import json
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from mulegraph import io
from mulegraph.days import DAY_1
from mulegraph.eval import e1
from mulegraph.eval.__main__ import main
from mulegraph.truth import ACCOUNTS_TRUTH

N_DAYS = 14  # training is days 1-7, validation 8-9 and the test 10-14
HOURS = pd.date_range(DAY_1 + pd.Timedelta(days=9), DAY_1 + pd.Timedelta(days=14), freq="h")[1:]
NUMBERS = ["pr_auc", "caught_24h", "caught_end", "delay_median_h"]


def at(day: int, hour: int) -> pd.Timestamp:
    return DAY_1 + pd.Timedelta(days=day - 1, hours=hour)


OLD, OLDER, FAST, SLOW, MISSED, EARLY, LATE = (f"A{i:06d}" for i in range(20, 27))
SCAM_MONEY = {
    OLD: at(8, 5),  # its gang starts in the validation days
    OLDER: at(2, 5),  # and this one in the training days
    FAST: at(10, 5),
    SLOW: at(10, 5),
    MISSED: at(14, 0),  # exactly 24 hours before the data ends, so it counts
    EARLY: at(13, 10),
    LATE: at(14, 10),
}
RINGS = {OLD: "R001", OLDER: "R000"}  # the others are all in R002
# Enough for all free places. They have lower IDs, so they go first at equal scores.
ORDINARY = [f"A{i:06d}" for i in range(20)]
# When the made-up model starts to give an account a high score. Everyone else gets 0.1.
HIGH_FROM = {
    OLD: at(10, 1),
    OLDER: at(10, 1),
    FAST: at(10, 8),  # 3 hours after its first scam money
    SLOW: at(12, 5),  # 48 hours
    EARLY: at(11, 1),  # before it did anything wrong
    LATE: at(14, 12),  # 2 hours, but the data ends before its first 24 hours are over
}


def scores(model: str, high_from: dict[str, pd.Timestamp]) -> pd.DataFrame:
    rows = [
        (model, ts, name, 0.9 if name in high_from and ts >= high_from[name] else 0.1)
        for ts in HOURS
        for name in [*ORDINARY, *SCAM_MONEY]
    ]
    table = pd.DataFrame(rows, columns=io.SCORES.schema.names)
    return table.assign(score=table["score"].mask(table["account_id"] == MISSED, 0.0))


def write_scores(folder: Path, *tables: pd.DataFrame, run_id: str = "abc") -> None:
    schema = io.SCORES.schema.with_metadata({"run_id": run_id})
    table = pa.Table.from_pandas(pd.concat(tables), schema=schema, preserve_index=False)
    pq.write_table(table, folder / io.SCORES.filename)


def make(folder: Path, seed: int = 42, **high_from: dict[str, pd.Timestamp]) -> Path:
    """A dataset folder with only the files that E1 reads."""
    names = [*ORDINARY, *SCAM_MONEY]
    since = pd.Series([SCAM_MONEY.get(name) for name in names], dtype="datetime64[us]")
    truth = pd.DataFrame(
        {
            "account_id": names,
            "role": ["mule_l1" if name in SCAM_MONEY else "normal" for name in names],
            "ring_id": [RINGS.get(name, "R002") if name in SCAM_MONEY else None for name in names],
            "recruited_at": since,
            "first_scam_in_at": since,
        }
    )
    io.write_table(truth, folder, ACCOUNTS_TRUTH)
    end = DAY_1 + pd.Timedelta(days=N_DAYS)
    io.Meta(3, seed, str(DAY_1), str(end), len(names), 0, 3, "abc1234").write(folder)
    given = {model: high_from.get(model, HIGH_FROM) for model in io.MODELS}
    write_scores(folder, *[scores(*pair) for pair in given.items()], run_id=f"run{seed}")
    return folder


def numbers(table: pd.DataFrame, model: str = "mulegraph", budget: int = 2) -> dict:
    [row] = table[(table["model"] == model) & (table["budget"] == budget)].to_dict("records")
    return row


def test_the_four_numbers(tmp_path):
    found = numbers(e1.measure(make(tmp_path), budgets=[2]))
    # All three are about FAST, SLOW and MISSED. EARLY and LATE don't count.
    assert found["caught_24h"] == pytest.approx(1 / 3)
    assert found["caught_end"] == pytest.approx(2 / 3)
    assert found["delay_median_h"] == (3 + 48) / 2


def test_pr_auc_is_about_the_accounts_that_count(tmp_path):
    """Scores that are right from the first scam money on. Old gangs don't spoil them."""
    right = {**SCAM_MONEY, OLD: at(10, 1), OLDER: at(10, 1)}
    folder = make(tmp_path, mulegraph=right, rules={OLD: at(10, 1), OLDER: at(10, 1)})
    table = pd.read_parquet(folder / "scores.parquet")
    missed = (table["account_id"] == MISSED) & (table["checkpoint_ts"] >= SCAM_MONEY[MISSED])
    table["score"] = table["score"].mask(missed & (table["model"] == "mulegraph"), 0.9)
    write_scores(folder, table)
    found = e1.measure(folder, budgets=[2])
    assert numbers(found)["pr_auc"] == 1
    # All others get 0.1 or less, so this is about the share of mules.
    assert numbers(found, "rules")["pr_auc"] < 0.2


def test_every_method_and_queue_size_has_a_row(tmp_path):
    found = e1.measure(make(tmp_path, rules={}), budgets=[1, 2])
    assert list(zip(found["model"], found["budget"], strict=True)) == [
        (model, budget) for model in io.MODELS for budget in (1, 2)
    ]
    assert numbers(found, "mulegraph")["caught_end"] > numbers(found, "rules")["caught_end"]


def test_a_method_that_catches_nobody_has_no_delay(tmp_path):
    found = numbers(e1.measure(make(tmp_path, rules={}), budgets=[1]), "rules", budget=1)
    assert found["caught_end"] == 0
    assert pd.isna(found["delay_median_h"])


@pytest.mark.parametrize(
    ("spoil", "message"),
    [
        (lambda t: t[t["model"] != "rules"], "rules"),
        (
            lambda t: t[(t["checkpoint_ts"] != HOURS[50]) | (t["model"] != "rules")],
            "rules.*119 of the 120",
        ),
        (lambda t: t[(t["account_id"] != FAST) | (t["model"] != "rules")], "rules.*3120.*3240"),
    ],
    ids=["a model", "an hour", "an account"],
)
def test_incomplete_scores_are_refused(tmp_path, spoil, message):
    folder = make(tmp_path)
    write_scores(folder, spoil(pd.read_parquet(folder / "scores.parquet")))
    with pytest.raises(ValueError, match=message):
        e1.measure(folder, budgets=[2])


@pytest.fixture
def three_seeds(tmp_path, monkeypatch) -> Path:
    """MuleGraph finds FAST and SLOW at the same hour. With seed 44 it finds FAST 6 hours later.

    With one place a day, SLOW waits for the next day (20 hours). With seed 44 it gets the place
    first, and gives it to FAST when that one is found.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(e1, "BUDGETS", (1, 2))
    monkeypatch.setattr(e1, "MAIN_BUDGET", 2)
    for seed in e1.SEEDS:
        folder = tmp_path / f"data/sim/level3_seed{seed}"
        found = {**HIGH_FROM, FAST: at(10, 14 if seed == 44 else 8), SLOW: at(10, 8)}
        make(folder, seed, mulegraph=found)
    return tmp_path


def test_the_results_file(three_seeds):
    main(["E1"])
    text = (three_seeds / "results/e1.json").read_text(encoding="utf-8")
    body = json.loads(text)
    assert {name: body[name] for name in ("exp", "level", "run_id", "budget", "seeds")} == {
        "exp": "e1",
        "level": 3,
        "run_id": "run42, run43, run44",
        "budget": 2,
        "seeds": [42, 43, 44],
    }
    assert [row["model"] for row in body["rows"]] == list(io.MODELS)
    assert all(list(row) == ["model", *NUMBERS] for row in body["rows"])
    assert body["rows"][0]["delay_median_h"] == 4  # the average of 3, 3 and (9 + 3) / 2
    assert body["rows"][0]["caught_24h"] == pytest.approx(2 / 3, abs=0.0001)

    details = pd.DataFrame(body["details"])
    assert list(details.columns) == ["seed", "budget", "model", *NUMBERS]
    assert len(details) == 3 * 2 * 3
    of_mulegraph = details[details["model"] == "mulegraph"].set_index("budget")
    assert of_mulegraph.loc[2, "delay_median_h"].tolist() == [3, 3, 6]
    assert of_mulegraph.loc[1, "delay_median_h"].tolist() == [11.5, 11.5, 6]

    main(["E1"])  # again
    assert (three_seeds / "results/e1.json").read_text(encoding="utf-8") == text


def test_an_average_without_every_seed_is_empty(three_seeds):
    """Leaving out the seed in which a method caught nobody would make it look better."""
    make(three_seeds / "data/sim/level3_seed43", 43, rules={MISSED: at(14, 23)})
    folder = three_seeds / "data/sim/level3_seed43"
    table = pd.read_parquet(folder / "scores.parquet")
    nobody = (table["model"] == "rules") & table["account_id"].isin(SCAM_MONEY)
    write_scores(folder, table.assign(score=table["score"].mask(nobody, 0.0)))
    body = e1.run()
    rules = next(row for row in body["rows"] if row["model"] == "rules")
    assert rules["delay_median_h"] is None
    assert rules["caught_end"] == pytest.approx((2 / 3 + 0 + 2 / 3) / 3, abs=0.0001)


def test_the_wrong_dataset_is_refused(three_seeds):
    make(three_seeds / "data/sim/level3_seed43", seed=7)
    with pytest.raises(ValueError, match="seed 7"):
        e1.run()
