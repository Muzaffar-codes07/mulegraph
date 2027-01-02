"""E2 on made-up numbers for each level. How they are measured is tested in test_e1.py."""

import json
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
import pytest

from mulegraph import io
from mulegraph.eval import e1
from mulegraph.eval.__main__ import main

NUMBERS = ["pr_auc", "caught_24h", "caught_end", "delay_median_h"]


def make(root: Path, level: int, seed: int, folder_level: int | None = None) -> None:
    """A dataset folder with only what run() reads itself."""
    folder = root / f"data/sim/level{folder_level or level}_seed{seed}"
    folder.mkdir(parents=True, exist_ok=True)
    io.Meta(level, seed, "2026-06-01", "2026-07-16", 10, 0, 3, "abc1234").write(folder)
    schema = io.SCORES.schema.with_metadata({"run_id": f"run{level}-{seed}"})
    pq.write_table(schema.empty_table(), folder / io.SCORES.filename)


def measured(folder: Path, budgets: tuple[int, ...]) -> pd.DataFrame:
    """Every method gets worse from level to level, and the average seed is seed 43.

    The rules catch nobody at level 5 with seed 44.
    """
    meta = io.Meta.read(folder)
    rows = []
    for place, model in enumerate(io.MODELS):
        for budget in budgets:
            share = 0.9 - 0.1 * meta.level - 0.1 * place + 0.01 * (meta.seed - 43) + budget / 1000
            nobody = (model, meta.level, meta.seed) == ("rules", 5, 44)
            rows.append((model, budget, share, share, share, None if nobody else meta.level * 2.0))
    return pd.DataFrame(rows, columns=["model", "budget", *NUMBERS])


@pytest.fixture
def all_levels(tmp_path, monkeypatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(e1, "measure", measured)
    for level in range(1, 6):
        for seed in e1.SEEDS:
            make(tmp_path, level, seed)
    return tmp_path


def test_the_results_file(all_levels):
    main(["E2"])
    body = json.loads((all_levels / "results/e2.json").read_text(encoding="utf-8"))
    assert {name: body[name] for name in ("exp", "budget", "seeds")} == {
        "exp": "e2",
        "budget": 10,
        "seeds": [42, 43, 44],
    }
    assert "level" not in body  # it is about all of them
    runs = body["run_id"].split(", ")
    assert runs == [f"run{level}-{seed}" for level in range(1, 6) for seed in (42, 43, 44)]

    rows = body["rows"]
    assert [(row["level"], row["model"]) for row in rows] == [
        (level, model) for level in range(1, 6) for model in io.MODELS
    ]
    assert all(list(row) == ["level", "model", *NUMBERS] for row in rows)


def test_each_row_is_the_average_of_its_own_level(all_levels):
    main(["E2"])
    body = json.loads((all_levels / "results/e2.json").read_text(encoding="utf-8"))
    rows = {(row["level"], row["model"]): row for row in body["rows"]}
    # Seed 43 is in the middle, and 10 places a day add 0.01.
    assert rows[1, "mulegraph"]["caught_24h"] == pytest.approx(0.81)
    assert rows[5, "mulegraph"]["caught_24h"] == pytest.approx(0.41)
    assert rows[2, "rules"]["pr_auc"] == pytest.approx(0.51)
    assert [rows[level, "per_account"]["delay_median_h"] for level in range(1, 6)] == [
        2,
        4,
        6,
        8,
        10,
    ]
    assert rows[5, "rules"]["delay_median_h"] is None  # as in E1, with one seed missing


def test_the_details_have_every_level_seed_and_queue_size(all_levels):
    main(["E2"])
    body = json.loads((all_levels / "results/e2.json").read_text(encoding="utf-8"))
    details = pd.DataFrame(body["details"])
    assert list(details.columns) == ["level", "seed", "budget", "model", *NUMBERS]
    assert len(details) == 5 * 3 * len(e1.BUDGETS) * 3
    assert not details.duplicated(["level", "seed", "budget", "model"]).any()


def test_level_3_is_the_same_as_e1(all_levels):
    main(["E1"])
    main(["E2"])
    one, two = (
        json.loads((all_levels / f"results/{name}.json").read_text(encoding="utf-8"))
        for name in ("e1", "e2")
    )
    assert one["level"] == 3
    for part in ("rows", "details"):
        level_3 = [row for row in two[part] if row.pop("level") == 3]
        assert level_3 == one[part]


def test_the_wrong_level_is_refused(all_levels):
    make(all_levels, level=3, seed=43, folder_level=4)
    with pytest.raises(ValueError, match="level4_seed43 holds level 3"):
        main(["E2"])
