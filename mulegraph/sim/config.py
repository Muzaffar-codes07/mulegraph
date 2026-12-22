"""Simulator configuration and difficulty dial settings (04 TRD)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

CONFIGS_DIR = Path(__file__).resolve().parents[2] / "configs" / "sim"


def _load_level_yaml(level: int) -> dict[str, int | float]:
    """Load canonical difficulty-dial settings from configs/sim/level{level}.yaml."""
    if not 1 <= level <= 5:
        raise ValueError(f"level must be 1..5, got {level}")
    path = CONFIGS_DIR / f"level{level}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"Missing simulator config: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {k: v for k, v in raw.items() if k != "level"}


@dataclass(frozen=True)
class SimConfig:
    """Configuration for one simulated dataset."""

    level: int = 3
    seed: int = 42
    days: int = 45
    n_accounts: int = 20_000
    n_banks: int = 8
    n_rings: int = 70
    start: str = "2026-06-01"
    toy: bool = False
    complaint_prob: float = 0.7
    complaint_delay_median_h: float = 6.0
    camouflage: float = 0.50
    delay_median_min: float = 240.0
    hops_min: int = 2
    hops_max: int = 3
    split_min_paise: int = 500_000
    split_max_paise: int = 1_500_000
    mule_age_min_days: int = 7
    mule_age_max_days: int = 400
    test_window_fraction: float = 1.0 / 3.0

    def __post_init__(self) -> None:
        if not 1 <= self.level <= 5:
            raise ValueError(f"level must be 1..5, got {self.level}")
        if not 1 <= self.n_banks <= 8:
            raise ValueError(f"n_banks must be 1..8, got {self.n_banks}")
        if self.days < 1:
            raise ValueError(f"days must be >= 1, got {self.days}")
        if self.hops_min < 1 or self.hops_max < self.hops_min:
            raise ValueError("invalid hop bounds")

    @classmethod
    def for_level(cls, level: int, seed: int = 42, **overrides: object) -> SimConfig:
        params: dict[str, object] = {"level": level, "seed": seed, **_load_level_yaml(level)}
        params.update(overrides)
        return cls(**params)  # type: ignore[arg-type]

    @classmethod
    def for_toy(cls, seed: int = 42, level: int = 3) -> SimConfig:
        return cls.for_level(
            level=level,
            seed=seed,
            days=14,
            n_accounts=200,
            n_banks=4,
            n_rings=1,
            toy=True,
            # Ensure toy dataset always demonstrates multi-hop layering even if called with L1
            hops_min=2,
            hops_max=2,
        )

    @classmethod
    def from_yaml(cls, path: Path) -> SimConfig:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        return cls(**raw)

    def default_out_dir(self, base: Path = Path("data/sim")) -> Path:
        if self.toy:
            return base / f"toy_seed{self.seed}"
        return base / f"level{self.level}_seed{self.seed}"
