"""Deviation scoring: z-scores, per-state sensitivities and bands, daily scores D^M and D^D.

    z_{f,t} = (x_{f,t} - mu_f) / sigma_eff,f                     (weekday or weekend baseline)
    w_f^S   = sum_q r_q c_q a_q / sum_q r_q c_q                  (population if sum_q r_q c_q is low)
    tau_f   = tau_max - (tau_max - tau_min) * w_f
    D_t^S   = sum_f w_f * min(cap, max(0, s_f z_{f,t} - tau_f)) / sum_f w_f   (all enabled features;
              a feature missing that day adds 0, as in the brief; D is None if < min_available_weight observed)
Watch-wear (adherence) features are left out of D unless `deviation.adherence_in_score` is on.

c_q is the answer's overall confidence (how definite it was), not the per-feature c: a clear
answer that does not mention a feature is evidence the feature is *not* sensitive, and must
not fall back to the population value.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .baseline import PopulationPriors
from .config import PipelineConfig
from .contracts import FEATURE_GROUPS, FEATURES, STATES, OnboardingProfile
from .questions import QuestionBank


@dataclass(frozen=True)
class Sensitivity:
    w: float
    s: int
    tau: float
    source: str   # "answer" | "population" | "off"
    boosted: bool = False


def tau_for(w: float, cfg: PipelineConfig) -> float:
    d = cfg.deviation
    return d.tau_max - (d.tau_max - d.tau_min) * w


def population_sensitivity(state: str, feature: str, onb: OnboardingProfile, pop: PopulationPriors) -> tuple[float, int]:
    ps = pop.sensitivity[state][feature]
    factor = pop.sensitivity_by_type[onb.settings.bipolar_type or "unknown"][state]
    return min(1.0, ps.w * factor), ps.s


def sensitivities(onb: OnboardingProfile, bank: QuestionBank, cfg: PipelineConfig, pop: PopulationPriors,
                  enabled: bool = True) -> dict[str, dict[str, Sensitivity]]:
    """state -> feature -> Sensitivity. `enabled=False` is the 'sensitivity off' ablation."""
    d = cfg.deviation
    out: dict[str, dict[str, Sensitivity]] = {}
    for state in STATES:
        out[state] = {}
        for f in FEATURES:
            pop_w, pop_s = population_sensitivity(state, f, onb, pop)
            if not enabled:
                w = d.sensitivity_off_w
                out[state][f] = Sensitivity(w=w, s=pop_s, tau=tau_for(w, cfg), source="off")
                continue

            scores = onb.sensitivities.get(state, {}).get(f, [])
            weights = [cfg.onboarding.reliability[bank[sc.question_id].type] * onb.confidences.get(sc.question_id, 0)
                       for sc in scores]
            total = sum(weights)
            if total >= d.min_total_confidence:
                w = sum(wt * sc.value for wt, sc in zip(weights, scores)) / total
                signed = sum(wt * (sc.p_up - sc.p_down) for wt, sc in zip(weights, scores)) / total
                s = (1 if signed > 0 else -1) if abs(signed) >= d.min_direction_confidence else pop_s
                source = "answer"
            else:
                w, s, source = pop_w, pop_s, "population"

            boosted = f in onb.first_signs.get(state, [])
            if boosted:
                w = min(1.0, w * d.first_signs_boost)
            out[state][f] = Sensitivity(w=w, s=s, tau=tau_for(w, cfg), source=source, boosted=boosted)
    return out


def update_sensitivity(w_sr: float, w_hat: float, m: int, k_w: float) -> float:
    """w(m) = (k_w * w_SR + m * w_hat) / (k_w + m). Only confirmed episodes move w."""
    return (k_w * w_sr + m * w_hat) / (k_w + m)


def episode_w_hat(scores: pd.DataFrame, sens: dict[str, Sensitivity], episodes: list[tuple]) -> dict[str, float]:
    """Observed normalised deviation per feature over confirmed episodes (date ranges, inclusive).

    Per episode: mean of max(0, s_f z_f) over its days, divided by the largest feature's value,
    so the most deviating feature gets 1. Averaged over episodes.
    """
    per_episode = []
    for start, end in episodes:
        window = scores.loc[pd.Timestamp(start):pd.Timestamp(end)]
        dev = {f: float(np.nanmean(np.maximum(0, sens[f].s * window[f"z_{f}"].to_numpy(float))))
               if window[f"z_{f}"].notna().any() else 0.0 for f in FEATURES}
        top = max(dev.values())
        if top > 0:
            per_episode.append({f: v / top for f, v in dev.items()})
    if not per_episode:
        return {f: 0.0 for f in FEATURES}
    return {f: float(np.mean([e[f] for e in per_episode])) for f in FEATURES}


def apply_episode_updates(sens: dict[str, dict[str, Sensitivity]], scores: pd.DataFrame,
                          confirmed: dict[str, list[tuple]], cfg: PipelineConfig) -> dict[str, dict[str, Sensitivity]]:
    """Update w per state from confirmed episodes (state -> list of (start, end))."""
    out = {}
    for state, per_feature in sens.items():
        episodes = confirmed.get(state, [])
        if not episodes:
            out[state] = per_feature
            continue
        w_hat = episode_w_hat(scores, per_feature, episodes)
        out[state] = {}
        for f, sv in per_feature.items():
            w = update_sensitivity(sv.w, w_hat[f], len(episodes), cfg.deviation.k_w)
            out[state][f] = Sensitivity(w=w, s=sv.s, tau=tau_for(w, cfg), source=sv.source, boosted=sv.boosted)
    return out


# ---------------------------------------------------------------- daily scores

def in_score(feature: str, cfg: PipelineConfig) -> bool:
    """Watch-wear features enter D only if `adherence_in_score` is on (brief behaviour)."""
    return cfg.deviation.adherence_in_score or FEATURE_GROUPS[feature] != "adherence"


def baseline_for_days(df: pd.DataFrame, combined: pd.DataFrame) -> pd.DataFrame:
    """Wide mu / sigma_eff / enabled per feature, using each day's own day type."""
    days = df[["day_type"]].reset_index()
    m = combined.merge(days, on=["date", "day_type"], how="inner")
    wide = m.pivot(index="date", columns="feature", values=["mu", "sigma_eff", "enabled"])
    return wide.reindex(df.index)


def daily_scores(df: pd.DataFrame, combined: pd.DataFrame, sens: dict[str, dict[str, Sensitivity]],
                 cfg: PipelineConfig) -> pd.DataFrame:
    """Per day: x, mu, z per feature; per state: capped contributions and D (raw)."""
    d = cfg.deviation
    base = baseline_for_days(df, combined)
    cols: dict[str, np.ndarray | pd.Series] = {}   # built once at the end (no fragmented frame)
    for f in FEATURES:
        valid = df[f"valid_{FEATURE_GROUPS[f]}"].astype(bool) & base[("enabled", f)].astype(bool)
        x = df[f].where(valid)
        mu, sd = base[("mu", f)].astype(float), base[("sigma_eff", f)].astype(float)
        cols[f"x_{f}"], cols[f"mu_{f}"], cols[f"sd_{f}"] = x, mu, sd
        cols[f"z_{f}"] = (x - mu) / sd
        cols[f"on_{f}"] = base[("enabled", f)].astype(bool)

    cols["tagged"] = (df["tags"].map(lambda t: t is not None and len(t) > 0) if "tags" in df.columns
                      else pd.Series(False, index=df.index)).astype(bool)

    n = len(df)
    for state in STATES:
        num = np.zeros(n)
        total = 0.0                 # sum of w over enabled features (brief: missing days add 0)
        share_avail = np.zeros(n)   # numerator of the "enough data today" share
        share_total = 0.0
        for f in FEATURES:
            sv = sens[state][f]
            z = np.asarray(cols[f"z_{f}"], dtype=float)
            if not in_score(f, cfg):   # z is still computed and stored, but adds nothing to D
                cols[f"c_{state}_{f}"] = np.full(n, np.nan)
                cols[f"exceed_{state}_{f}"] = np.zeros(n, dtype=bool)
                continue
            excess = np.minimum(d.excess_cap, np.maximum(0.0, sv.s * z - sv.tau))
            contrib = np.where(np.isnan(z), np.nan, sv.w * excess)
            cols[f"c_{state}_{f}"] = contrib
            cols[f"exceed_{state}_{f}"] = (sv.s * z > sv.tau) & ~np.isnan(z)
            num += np.nan_to_num(contrib)
            enabled = bool(np.asarray(cols[f"on_{f}"], dtype=bool).any())
            total += sv.w if enabled else 0.0
            counts_for_share = not (d.adherence_needs_behaviour and FEATURE_GROUPS[f] == "adherence")
            if counts_for_share and enabled:
                share_avail += np.where(np.isnan(z), 0.0, sv.w)
                share_total += sv.w
        share = share_avail / share_total if share_total > 0 else np.zeros(n)
        with np.errstate(invalid="ignore", divide="ignore"):
            cols[f"D_{state}"] = np.where((share >= d.min_available_weight) & (total > 0), num / total, np.nan)
    return pd.DataFrame({k: np.asarray(v) for k, v in cols.items()}, index=df.index)
