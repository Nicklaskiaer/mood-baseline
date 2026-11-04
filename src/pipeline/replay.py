"""Replay the data day by day after onboarding: baseline -> deviation scores -> alerts.

Confirmed episodes (from feedback) only affect days *after* they were confirmed: the replay is
split into segments at each confirmation date, and each segment uses the episodes known by then
for both the baseline day weights and the sensitivity update. No look-ahead.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

from .alerts import run_alerts, speed_for, top_contributions
from .baseline import PopulationPriors, baseline_history, combine
from .config import PipelineConfig
from .contracts import STATES, BaselineMode, Contribution, OnboardingProfile
from .deviation import Sensitivity, apply_episode_updates, daily_scores, sensitivities
from .notify import Episode
from .questions import QuestionBank


@dataclass
class ReplayResult:
    scored: pd.DataFrame                              # daily scores, D raw/smooth, alerts
    combined: pd.DataFrame                            # baseline (last segment) with lam/mu/sigma
    sensitivities: dict[str, dict[str, Sensitivity]]  # last segment
    events: list[tuple[date, str, float, list[Contribution]]]


def _dates(ep: Episode) -> set[date]:
    return {ep.start + timedelta(days=i) for i in range((ep.end - ep.start).days + 1)}


def replay(df: pd.DataFrame, onb: OnboardingProfile, bank: QuestionBank, cfg: PipelineConfig,
           pop: PopulationPriors, mode: BaselineMode = "blended", sensitivity_on: bool = True,
           episodes: list[Episode] = ()) -> ReplayResult:
    first, last = df.index.min().date(), df.index.max().date()
    cuts = sorted({e.confirmed_on + timedelta(days=1) for e in episodes if first < e.confirmed_on + timedelta(days=1) <= last})
    bounds = [first, *cuts]
    pieces, comb, sens = [], None, None
    for i, seg_start in enumerate(bounds):
        seg_end = bounds[i + 1] - timedelta(days=1) if i + 1 < len(bounds) else last
        known = [e for e in episodes if e.confirmed_on < seg_start]
        ep_dates = set().union(*(_dates(e) for e in known)) if known else set()
        comb = combine(baseline_history(df, onb, bank, cfg, pop, episode_dates=ep_dates), mode, cfg.baseline)
        sens = sensitivities(onb, bank, cfg, pop, enabled=sensitivity_on)
        scores = daily_scores(df, comb, sens, cfg)
        if known and sensitivity_on:
            by_state = {s: [(e.start, e.end) for e in known if e.state == s] for s in STATES}
            sens = apply_episode_updates(sens, scores, by_state, cfg)
            scores = daily_scores(df, comb, sens, cfg)
        pieces.append(scores.loc[pd.Timestamp(seg_start):pd.Timestamp(seg_end)])

    scored = run_alerts(pd.concat(pieces), onb, cfg)
    n = speed_for(onb, cfg).n
    events = []
    for state in STATES:
        for t in (scored[f"alert_{state}"].to_numpy().nonzero()[0]):
            top = top_contributions(scored, int(t), state, n, cfg.alerts.top_features)
            events.append((scored.index[t].date(), state, float(scored[f"D_{state}_smooth"].iloc[t]), top))
    events.sort(key=lambda e: e[0])
    return ReplayResult(scored=scored, combined=comb, sensitivities=sens, events=events)
