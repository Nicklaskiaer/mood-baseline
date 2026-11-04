from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from pipeline.config import PipelineConfig, load_config
from pipeline.load import RawTables
from pipeline.scoring import NLIScorer


@pytest.fixture(scope="session")
def cfg() -> PipelineConfig:
    return load_config()


def with_features(cfg: PipelineConfig, section: str, **changes) -> PipelineConfig:
    """Copy of the config with one features sub-section changed (configs are frozen)."""
    sub = getattr(cfg.features, section).model_copy(update=changes)
    return cfg.model_copy(update={"features": cfg.features.model_copy(update={section: sub})})


def ts(s: str) -> datetime:
    return datetime.fromisoformat(s)


def hr_every(start: str, end: str, every_min: float = 1) -> list[datetime]:
    t, stop, out = ts(start), ts(end), []
    while t < stop:
        out.append(t)
        t += timedelta(minutes=every_min)
    return out


def make_raw(
    hr: list[datetime] = (),
    sleep: list[tuple[str, str, str]] = (),          # (start, end, stage), watch
    steps: list[tuple[str, str, float, str]] = (),   # (start, end, steps, device)
    distance: list[tuple[str, str, float]] = (),     # (start, end, km), phone
) -> RawTables:
    return RawTables(
        sleep=pd.DataFrame(
            {"start": [ts(s) for s, _, _ in sleep], "end": [ts(e) for _, e, _ in sleep],
             "stage": [g for *_, g in sleep], "device": "watch"},
            columns=["start", "end", "stage", "device"],
        ).astype({"start": "datetime64[ns]", "end": "datetime64[ns]"}),
        steps=pd.DataFrame(
            {"start": [ts(r[0]) for r in steps], "end": [ts(r[1]) for r in steps],
             "steps": [float(r[2]) for r in steps], "device": [r[3] for r in steps]},
            columns=["start", "end", "steps", "device"],
        ).astype({"start": "datetime64[ns]", "end": "datetime64[ns]", "steps": float}),
        heart_rate=pd.DataFrame({"time": pd.to_datetime(list(hr)), "bpm": 70.0},
                                columns=["time", "bpm"]).astype({"time": "datetime64[ns]"}),
        distance=pd.DataFrame(
            {"start": [ts(r[0]) for r in distance], "end": [ts(r[1]) for r in distance],
             "km": [r[2] for r in distance], "device": "phone"},
            columns=["start", "end", "km", "device"],
        ).astype({"start": "datetime64[ns]", "end": "datetime64[ns]", "km": float}),
    )


class FakeNLI(NLIScorer):
    """NLIScorer with a scripted entailment function instead of the model."""

    def __init__(self, bank, hyps, cfg, table: dict[str, float] | None = None):
        super().__init__(bank, hyps, cfg)
        self.table = table or {}   # hypothesis sentence -> probability (default 0)

    def entailment(self, premises, hypotheses):
        row = [self.table.get(h, 0.0) for h in hypotheses]
        return np.array([row] * len(premises))
