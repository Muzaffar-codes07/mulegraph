"""E2: how does each method hold up as the gangs get better at hiding? (#69)

It repeats E1 on levels 1 to 5, with every method trained again on each level.
Make the data and the scores of all five levels first, as for E1.
"""

from mulegraph.eval import e1

LEVELS = (1, 2, 3, 4, 5)


def run() -> dict:
    """The content of results/e2.json: the rows and details of E1, with their level.

    run_id has the training runs in the order of the levels, and of the seeds within each.
    """
    found = {level: e1.run(level) for level in LEVELS}
    return {
        "exp": "e2",
        "run_id": ", ".join(body["run_id"] for body in found.values()),
        "budget": e1.MAIN_BUDGET,
        "seeds": list(e1.SEEDS),
        "rows": _with_level(found, "rows"),
        "details": _with_level(found, "details"),
    }


def _with_level(found: dict[int, dict], part: str) -> list[dict]:
    return [{"level": level, **row} for level, body in found.items() for row in body[part]]
