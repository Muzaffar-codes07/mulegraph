"""Simulator configuration loaded solely from configs/sim/level<L>.yaml."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

CONFIGS_DIR = Path(__file__).resolve().parents[2] / "configs" / "sim"


@dataclass(frozen=True)
class SimConfig:
    """Configuration for one simulator run."""

    level: int
    seed: int
    days: int
    n_accounts: int
    n_banks: int
    start: str
    toy_days: int
    toy_accounts: int
    toy_banks: int
    daily_txns_per_account: float
    p2m_share: float
    cashout_share: float
    camouflage: float
    delay_median_min: float
    hops_min: int
    hops_max: int
    split_min_paise: int
    split_cap_paise: int
    mule_age_min_days: int | None = None
    mule_age_max_days: int | None = None
    toy: bool = False

    def __post_init__(self) -> None:
        if not 1 <= self.level <= 5:
            raise ValueError(f"level must be 1..5, got {self.level}")
        if not 1 <= self.n_banks <= 8:
            raise ValueError(f"n_banks must be 1..8, got {self.n_banks}")
        if self.days < 1:
            raise ValueError(f"days must be >= 1, got {self.days}")
        if self.n_accounts <= self.n_banks:
            raise ValueError("n_accounts must exceed n_banks")
        if not 0.0 <= self.camouflage <= 1.0:
            raise ValueError(f"camouflage must be in [0, 1], got {self.camouflage}")
        if self.delay_median_min <= 0:
            raise ValueError(f"delay_median_min must be > 0, got {self.delay_median_min}")
        if not 1 <= self.hops_min <= self.hops_max:
            raise ValueError(f"invalid hop bounds: {self.hops_min}..{self.hops_max}")
        if not 0 < self.split_min_paise <= self.split_cap_paise:
            raise ValueError(
                f"invalid split bounds: {self.split_min_paise}..{self.split_cap_paise}"
            )
        if (self.mule_age_min_days is None) != (self.mule_age_max_days is None):
            raise ValueError("mule_age_min_days and mule_age_max_days must both be set or null")
        if self.mule_age_min_days is not None and self.mule_age_max_days is not None:
            if not 0 <= self.mule_age_min_days <= self.mule_age_max_days:
                raise ValueError(
                    f"invalid mule age bounds: {self.mule_age_min_days}..{self.mule_age_max_days}"
                )

    @classmethod
    def from_yaml(
        cls,
        path: Path,
        *,
        seed: int | None = None,
        toy: bool = False,
        **overrides: Any,
    ) -> SimConfig:
        """Load SimConfig from YAML; an explicit seed always overrides YAML."""
        raw: dict[str, Any] = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        if toy:
            raw["days"] = raw["toy_days"]
            raw["n_accounts"] = raw["toy_accounts"]
            raw["n_banks"] = raw["toy_banks"]
        raw["toy"] = toy
        raw.update(overrides)
        if seed is not None:
            raw["seed"] = seed
        return cls(**raw)

    @classmethod
    def for_level(
        cls,
        level: int = 3,
        *,
        seed: int = 42,
        toy: bool = False,
        **overrides: Any,
    ) -> SimConfig:
        """Load canonical config for a difficulty level from configs/sim/level<L>.yaml."""
        path = CONFIGS_DIR / f"level{level}.yaml"
        if not path.exists():
            raise FileNotFoundError(f"Missing simulator config: {path}")
        return cls.from_yaml(path, seed=seed, toy=toy, **overrides)

    def default_out_dir(self, base: Path = Path("data/sim")) -> Path:
        name = f"toy_seed{self.seed}" if self.toy else f"level{self.level}_seed{self.seed}"
        return base / name
