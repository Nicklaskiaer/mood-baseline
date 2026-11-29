"""Alert rule: EWMA smoothing, k-of-n persistence, cooldown, top contributing features.

Smoothing restarts after a gap of n or more days without a score.
An alert for state S fires on day t when all hold:
  - D_t^S was observed and the smoothed score is >= threshold,
  - the raw D^S was >= threshold on at least k of the last n days (today included),
  - no alert for S fired in the last cooldown_days.
Persistence uses the raw score so a single outlier day can never fire: with smoothing alone,
one extreme day stays above threshold for several smoothed days.

With `alerts.one_message_per_window` on, the two states are decided together: an alert of one
state keeps the other state silent for the n days its message describes, and if both could fire
on the same day only the one with the higher smoothed score does. A feature can count for both
states (a later bedtime, for example), and without this the person gets two messages about the
same days.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .config import AlertSpeed, PipelineConfig
from .contracts import FEATURES, STATES, Contribution, DailyResult, OnboardingProfile


def speed_for(onb: OnboardingProfile, cfg: PipelineConfig) -> AlertSpeed:
    speed = onb.settings.onset_speed or cfg.alerts.default_onset_speed
    return getattr(cfg.alerts, speed)


def ewma(values: np.ndarray, alpha: float, reset_after: int) -> np.ndarray:
    """Exponential smoothing over observed days. Missing days give NaN (nothing is shown or
    carried as if observed); after a gap of `reset_after` or more days the smoothing restarts."""
    out = np.full(len(values), np.nan)
    prev, last_seen = np.nan, -10**9
    for i, v in enumerate(values):
        if np.isnan(v):
            continue
        if np.isnan(prev) or i - last_seen > reset_after:
            prev = v
        else:
            prev = alpha * v + (1 - alpha) * prev
        out[i], last_seen = prev, i
    return out


def candidate_days(raw: np.ndarray, smooth: np.ndarray, threshold: float, speed: AlertSpeed,
                   blocked: np.ndarray | None = None) -> np.ndarray:
    """Days that meet the score and persistence conditions, before any cooldown.
    `blocked` days (e.g. tagged confounders, if suppression is on) neither count nor fire."""
    above = np.nan_to_num(raw, nan=-np.inf) >= threshold
    if blocked is not None:
        above &= ~blocked
    ok = np.zeros(len(raw), dtype=bool)
    for t in range(len(raw)):
        if blocked is not None and blocked[t]:
            continue
        window = above[max(0, t - speed.n + 1): t + 1]
        ok[t] = not np.isnan(raw[t]) and smooth[t] >= threshold and window.sum() >= speed.k
    return ok


def alert_days(raw: np.ndarray, smooth: np.ndarray, threshold: float, speed: AlertSpeed,
               blocked: np.ndarray | None = None) -> np.ndarray:
    """One state on its own: candidate days thinned by the cooldown."""
    ok = candidate_days(raw, smooth, threshold, speed, blocked)
    fired = np.zeros(len(raw), dtype=bool)
    last = -10**9
    for t in np.flatnonzero(ok):
        if t - last >= speed.cooldown_days:
            fired[t] = True
            last = t
    return fired


def alert_days_joint(raw: dict[str, np.ndarray], smooth: dict[str, np.ndarray], threshold: float,
                     speed: AlertSpeed, blocked: np.ndarray | None = None) -> dict[str, np.ndarray]:
    """All states together (`one_message_per_window`): each state keeps its own cooldown, an alert
    of another state in the last n - 1 days blocks it, and on a tie day the higher smoothed score fires."""
    ok = {s: candidate_days(raw[s], smooth[s], threshold, speed, blocked) for s in raw}
    fired = {s: np.zeros(len(raw[s]), dtype=bool) for s in raw}
    last = {s: -10**9 for s in raw}
    for t in range(len(next(iter(raw.values())))):
        free = [s for s in raw if ok[s][t] and t - last[s] >= speed.cooldown_days
                and all(t - last[o] >= speed.n for o in raw if o != s)]
        if free:
            s = max(free, key=lambda st: smooth[st][t])
            fired[s][t] = True
            last[s] = t
    return fired


def top_contributions(scores: pd.DataFrame, t: int, state: str, n: int, top: int) -> list[Contribution]:
    window = scores.iloc[max(0, t - n + 1): t + 1]
    ranked = []
    for f in FEATURES:
        c = window[f"c_{state}_{f}"]
        if c.notna().any() and c.mean() > 0:
            ranked.append((float(c.mean()), f))
    ranked.sort(reverse=True)
    out = []
    for mean_c, f in ranked[:top]:
        exceed = window[f"exceed_{state}_{f}"].astype(bool)
        diffs = (window[f"x_{f}"] - window[f"mu_{f}"])[exceed]
        z = window[f"z_{f}"].dropna()
        out.append(Contribution(
            feature=f, z=float(z.iloc[-1]), direction=int(np.sign(diffs.mean())) or 1,
            contribution=mean_c, diff=float(diffs.mean()), mu=float(window.loc[exceed, f"mu_{f}"].iloc[-1]),
            days_exceeding=int(exceed.sum()), window_days=len(window),
        ))
    return out


def run_alerts(scores: pd.DataFrame, onb: OnboardingProfile, cfg: PipelineConfig) -> pd.DataFrame:
    """Add D_<state>_smooth and alert_<state> columns to the daily scores."""
    speed = speed_for(onb, cfg)
    out = scores.copy()
    raw = {s: out[f"D_{s}"].to_numpy(float) for s in STATES}
    smooth = {s: ewma(raw[s], speed.alpha, reset_after=speed.n) for s in STATES}
    blocked = None
    if cfg.alerts.suppress_tagged_days and "tagged" in out.columns:
        blocked = out["tagged"].to_numpy(bool)
    if cfg.alerts.one_message_per_window:
        fired = alert_days_joint(raw, smooth, cfg.alerts.threshold, speed, blocked)
    else:
        fired = {s: alert_days(raw[s], smooth[s], cfg.alerts.threshold, speed, blocked) for s in STATES}
    for state in STATES:
        out[f"D_{state}_smooth"] = smooth[state]
        out[f"alert_{state}"] = fired[state]
    return out


def to_results(scored: pd.DataFrame, onb: OnboardingProfile, cfg: PipelineConfig) -> list[DailyResult]:
    speed = speed_for(onb, cfg)

    def opt(v):
        return None if pd.isna(v) else float(v)

    results = []
    for t, (d, row) in enumerate(scored.iterrows()):
        alert = {s: bool(row[f"alert_{s}"]) for s in STATES}
        results.append(DailyResult(
            date=d.date(),
            z={f: opt(row[f"z_{f}"]) for f in FEATURES},
            d_raw={s: opt(row[f"D_{s}"]) for s in STATES},
            d_smooth={s: opt(row[f"D_{s}_smooth"]) for s in STATES},
            alert=alert,
            top_features={s: top_contributions(scored, t, s, speed.n, cfg.alerts.top_features)
                          for s in STATES if alert[s]},
        ))
    return results
