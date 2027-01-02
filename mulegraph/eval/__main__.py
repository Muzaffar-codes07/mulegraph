"""python -m mulegraph.eval E1

Runs an experiment and writes its result, such as results/e1.json.
"""

import argparse
import json
from pathlib import Path

import pandas as pd

from mulegraph.eval import e1, e3, e3b, e5

EXPERIMENTS = {"E1": e1.run, "E3": e3.run, "E3b": e3b.run, "E5": e5.run}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m mulegraph.eval")
    parser.add_argument("experiment", choices=EXPERIMENTS)
    name = parser.parse_args(argv).experiment
    body = EXPERIMENTS[name]()
    path = Path(f"results/{name.lower()}.json")
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(body, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(pd.DataFrame(body["rows"]).to_string(index=False))
    print(f"Wrote {path}")


if __name__ == "__main__":
    main()
