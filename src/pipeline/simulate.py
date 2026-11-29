"""Inject synthetic episodes and non-mood confounders into the real daily features.

Changes are applied at the daily-feature level, on valid days only (missing days stay
missing, as they would in reality), with a linear ramp-in. The rolling variability features
are recomputed afterwards. Every injection returns its ground truth.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd

from .config import FeatureConfig, SimulationConfig
from .contracts import FEATURE_GROUPS
from .features import add_rolling


@dataclass(frozen=True)
class Injected:
    kind: str          # mania | depression | travel | exam
    start: date
    end: date          # inclusive
    tagged: bool = False

    @property
    def is_episode(self) -> bool:
        return self.kind in ("mania", "depression")


def intensity(day: int, ramp_days: int) -> float:
    return min(1.0, (day + 1) / (ramp_days + 1))


def inject(df: pd.DataFrame, kind: str, start: date, duration: int, sim: SimulationConfig,
           fcfg: FeatureConfig, tagged: bool = False, scale: float = 1.0) -> tuple[pd.DataFrame, Injected]:
    """Return a modified copy of df and the ground truth for one event.

    `scale` multiplies the size of every change (dose-response): 1 = the configured event."""
    spec = sim.events[kind]
    out = df.copy()
    if "tags" not in out.columns:
        out["tags"] = [[] for _ in range(len(out))]
    for d in range(duration):
        day = pd.Timestamp(start + timedelta(days=d))
        if day not in out.index:
            break
        k = scale * intensity(d, spec.ramp_days)
        for feature, ch in spec.changes.items():
            if not out.at[day, f"valid_{FEATURE_GROUPS[feature]}"]:
                continue
            x = out.at[day, feature]
            if pd.isna(x):
                continue
            if ch.add is not None:
                x = x + k * ch.add
            if ch.mul is not None:
                x = x * (1 + k * (ch.mul - 1))
            out.at[day, feature] = max(x, 0.0)
        if tagged:
            out.at[day, "tags"] = [*out.at[day, "tags"], kind]
    add_rolling(out, fcfg)
    end = min(start + timedelta(days=duration - 1), out.index.max().date())
    return out, Injected(kind=kind, start=start, end=end, tagged=tagged)


def sample_event(kind: str, start_day: int, onboarding: date, sim: SimulationConfig,
                 rng: np.random.Generator) -> tuple[date, int]:
    """Random duration within the configured range and a jittered start (never before day 1)."""
    lo, hi = sim.events[kind].duration_days
    duration = int(rng.integers(lo, hi + 1))
    jitter = int(rng.integers(-sim.start_jitter_days, sim.start_jitter_days + 1))
    return onboarding + timedelta(days=max(1, start_day + jitter)), duration


def shift_to_coverage(df: pd.DataFrame, start: date, duration: int, sim: SimulationConfig) -> date:
    """First start >= `start` (at most max_shift_days later) whose event window has enough data."""
    both = (df["valid_sleep"] & df["valid_activity"]).astype(float)
    for shift in range(sim.max_shift_days + 1):
        s = start + timedelta(days=shift)
        window = both.loc[pd.Timestamp(s):pd.Timestamp(s + timedelta(days=duration - 1))]
        if len(window) == duration and window.mean() >= sim.min_valid_share:
            return s
    return start
