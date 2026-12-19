"""Simulator configuration and difficulty dial settings (04 TRD)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

# Difficulty dial starting values from 04 TRD.
LEVEL_DEFAULTS: dict[int, dict[str, int | float]] = {
    1: {
        "camouflage": 0.0,
        "delay_median_min": 10.0,
        "hops_min": 1,
        "hops_max": 1,
        "split_min_paise": 5_000_000,  # ₹50,000 round chunks
        "split_max_paise": 5_000_000,
        "mule_age_min_days": 0,
        "mule_age_max_days": 7,
    },
    2: {
        "camouflage": 0.25,
        "delay_median_min": 60.0,
        "hops_min": 2,
        "hops_max": 2,
        "split_min_paise": 1_000_000,  # ₹10,000-20,000
        "split_max_paise": 2_000_000,
        "mule_age_min_days": 1,
        "mule_age_max_days": 30,
    },
    3: {
        "camouflage": 0.50,
        "delay_median_min": 240.0,
        "hops_min": 2,
        "hops_max": 3,
        "split_min_paise": 500_000,  # ₹5,000-15,000
        "split_max_paise": 1_500_000,
        "mule_age_min_days": 7,
        "mule_age_max_days": 400,
    },
    4: {
        "camouflage": 0.75,
        "delay_median_min": 720.0,
        "hops_min": 3,
        "hops_max": 3,
        "split_min_paise": 200_000,  # uneven under ₹10,000
        "split_max_paise": 990_000,
        "mule_age_min_days": 180,
        "mule_age_max_days": 900,
    },
    5: {
        "camouflage": 1.0,
        "delay_median_min": 2160.0,
        "hops_min": 3,
        "hops_max": 4,
        "split_min_paise": 100_000,  # uneven under ₹5,000
        "split_max_paise": 490_000,
        "mule_age_min_days": 365,
        "mule_age_max_days": 1460,
    },
}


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
        if self.level not in LEVEL_DEFAULTS:
            raise ValueError(f"level must be 1..5, got {self.level}")
        if not 1 <= self.n_banks <= 8:
            raise ValueError(f"n_banks must be 1..8, got {self.n_banks}")
        if self.days < 1:
            raise ValueError(f"days must be >= 1, got {self.days}")
        if self.hops_min < 1 or self.hops_max < self.hops_min:
            raise ValueError("invalid hop bounds")

    @classmethod
    def for_level(cls, level: int, seed: int = 42, **overrides: object) -> SimConfig:
        if level not in LEVEL_DEFAULTS:
            raise ValueError(f"level must be 1..5, got {level}")
        params: dict[str, object] = {"level": level, "seed": seed, **LEVEL_DEFAULTS[level]}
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
