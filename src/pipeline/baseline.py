"""Personal baseline: self-report prior blended with sensor data as valid days accumulate.

Per feature f and day type (weekday/weekend), with n_eff = sum of day weights v_d:
    lambda_f = max(lambda_min, k_f / (k_f + n_eff)),     k_f = k_base,f * r_q * c_q
    mu_f     = lambda_f * SR_f + (1 - lambda_f) * x_bar_f
    sigma_f^2 = lambda_f * SR_sigma,f^2 + (1 - lambda_f) * s_f^2
    sigma_eff^2 = sigma_f^2 * (1 + 1 / (k_f + n_eff))        (config switch)
x_bar is a weighted median, s = 1.4826 * weighted MAD (weighted SD if the MAD is 0,
which happens for discrete features). Day 0 has n_eff = 0, so the profile is pure
self-report. The parts are stored separately per day and combined at runtime.
"""

from __future__ import annotations

from collections.abc import Set as AbstractSet
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from pydantic import BaseModel, ConfigDict, Field

from .config import REPO_ROOT, BaselineConfig, PipelineConfig
from .contracts import (
    FEATURE_GROUPS,
    FEATURES,
    BaselineMode,
    FeatureProfile,
    OnboardingProfile,
    SelfReportPart,
    SensorPart,
    StateSensitivity,
)
from .questions import QuestionBank

POPULATION_PATH = REPO_ROOT / "config" / "population_priors.yaml"
DAY_TYPES = ("weekday", "weekend")
MAD_TO_SD = 1.4826


# ---------------------------------------------------------------- population priors

class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PopFeature(_Strict):
    mean: float
    sd: float = Field(gt=0)
    weekend_gap: float
    by_age: dict[str, float] = Field(default_factory=dict)


class PopSensitivity(_Strict):
    w: float = Field(ge=0, le=1)
    s: int = Field(ge=-1, le=1)


class PopulationPriors(_Strict):
    age_groups: dict[str, tuple[float, float]]
    default_age_group: str
    features: dict[str, PopFeature]
    sensitivity: dict[str, dict[str, PopSensitivity]]
    sensitivity_by_type: dict[str, dict[str, float]]

    def age_group(self, age: float | None) -> str:
        if age is not None:
            for name, (lo, hi) in self.age_groups.items():
                if lo <= age <= hi:
                    return name
        return self.default_age_group

    def mean(self, feature: str, age: float | None) -> float:
        pf = self.features[feature]
        return pf.by_age.get(self.age_group(age), pf.mean)


def load_population_priors(path: Path | str = POPULATION_PATH) -> PopulationPriors:
    with open(path, encoding="utf-8") as f:
        pop = PopulationPriors.model_validate(yaml.safe_load(f))
    missing = set(FEATURES) - set(pop.features)
    if missing:
        raise ValueError(f"population priors missing features {sorted(missing)}")
    return pop


# ---------------------------------------------------------------- self-report part

def substance_factor(count: int, cfg: BaselineConfig) -> float:
    return min(cfg.substance_sd_factor ** count, cfg.substance_sd_cap)


def feature_enabled(feature: str, onb: OnboardingProfile) -> bool:
    """Phone features are gated off for people who don't normally carry their phone."""
    if FEATURE_GROUPS[feature] == "mobility":
        return onb.settings.carries_phone not in ("sometimes", "never")
    return True


def self_report_parts(onb: OnboardingProfile, bank: QuestionBank, cfg: PipelineConfig,
                      pop: PopulationPriors) -> dict[tuple[str, str], SelfReportPart]:
    """Day-0 self-report part per (feature, day type), with population fallback."""
    b = cfg.baseline
    age = onb.settings.age
    wear_mult = b.wear_k_multiplier[onb.settings.wears_watch_daily or "always"]
    out = {}
    for f in FEATURES:
        pf = pop.features[f]

        mean = onb.prior(f, "mean")
        if mean is not None and mean.confidence >= b.min_answer_confidence:
            sr, src_mean = mean.value, "answer"
            r = cfg.onboarding.reliability[bank[mean.question_id].type]
            c = mean.confidence
        else:
            sr, src_mean = pop.mean(f, age), "population"
            r, c = b.population_reliability, 1.0

        sd = onb.prior(f, "sd")
        if sd is not None and sd.confidence >= b.min_answer_confidence:
            sigma, src_sigma = sd.value, "answer"
        else:
            sigma, src_sigma = pf.sd, "population"
        sigma *= substance_factor(onb.sd_widen_counts.get(f, 0), b)

        k = b.k_base_for(f) * r * c * wear_mult
        # The weekend gap is already scaled by the answer's confidence, so it is used whenever
        # the question was answered ("I don't know" gives ~0); population gap only if skipped.
        gap_prior = onb.prior(f, "weekend_gap")
        gap = gap_prior.value if gap_prior is not None else pf.weekend_gap

        for day_type, value in (("weekday", sr), ("weekend", sr + gap)):
            out[(f, day_type)] = SelfReportPart(sr=value, sr_sigma=sigma, k=k,
                                                source_mean=src_mean, source_sigma=src_sigma)
    return out


# ---------------------------------------------------------------- day weights

def day_weights(df: pd.DataFrame, onb: OnboardingProfile, cfg: BaselineConfig,
                episode_dates: AbstractSet[date] = frozenset()) -> pd.DataFrame:
    """v_d = wear_d * state_d * context_d per feature group; also returns the factors."""
    start = df.index.min()
    days_in = (df.index - start).days

    state = np.ones(len(df))
    if onb.settings.mood_state in ("low", "high", "mixed"):
        state[days_in < cfg.reported_episode_days] = cfg.weight_reported_episode
    if episode_dates:
        state[df.index.map(lambda d: d.date() in episode_dates).to_numpy(bool)] = cfg.weight_reported_episode

    context = np.ones(len(df))
    if "tags" in df.columns:
        tagged = df["tags"].map(lambda t: t is not None and len(t) > 0).to_numpy(bool)
        context[tagged] *= cfg.weight_confounder
    if onb.settings.treatment_recent_change:
        context[days_in < cfg.treatment_settling_days] *= cfg.weight_treatment_settling

    out = pd.DataFrame({"state": state, "context": context}, index=df.index)
    for group in sorted(set(FEATURE_GROUPS.values())):
        out[f"v_{group}"] = df[f"valid_{group}"].astype(float).to_numpy() * state * context
    return out


# ---------------------------------------------------------------- sensor part

def weighted_median(x: np.ndarray, w: np.ndarray) -> float:
    order = np.argsort(x)
    x, w = x[order], w[order]
    cum = np.cumsum(w)
    return float(x[np.searchsorted(cum, cum[-1] / 2)])


def sensor_part(x: np.ndarray, w: np.ndarray, cfg: BaselineConfig) -> SensorPart:
    if len(x) == 0:
        return SensorPart(x_bar=None, s=None, n_eff=0.0, n_days=0)
    med = weighted_median(x, w)
    s = None
    if len(x) >= cfg.min_days_for_spread:
        s = MAD_TO_SD * weighted_median(np.abs(x - med), w)
        if s == 0:   # discrete features (e.g. worn_at_night) collapse the MAD
            mean = np.average(x, weights=w)
            s = float(np.sqrt(np.average((x - mean) ** 2, weights=w)))
    return SensorPart(x_bar=med, s=s, n_eff=float(w.sum()), n_days=len(x))


# ---------------------------------------------------------------- history (replay, no look-ahead)

def baseline_history(df: pd.DataFrame, onb: OnboardingProfile, bank: QuestionBank, cfg: PipelineConfig,
                     pop: PopulationPriors, episode_dates: AbstractSet[date] = frozenset()) -> pd.DataFrame:
    """One row per (date, feature, day type): SR part and sensor part from days before that date,
    excluding the last `delay_days` days (delayed baseline; 0 = every earlier day) and, with a
    rolling window, days more than `window_days` before that (0 = keep every day)."""
    sr = self_report_parts(onb, bank, cfg, pop)
    weights = day_weights(df, onb, cfg.baseline, episode_dates)
    seen: dict[tuple[str, str], tuple[list[float], list[float], list[pd.Timestamp]]] = {
        key: ([], [], []) for key in sr
    }
    first = dict.fromkeys(sr, 0)   # rolling window: seen[key][..][first[key]:] are still in it
    window = pd.Timedelta(days=cfg.baseline.window_days)
    enabled = {f: feature_enabled(f, onb) for f in FEATURES}
    sensor_cache: dict[tuple[str, str], SensorPart] = {}
    rows = []
    delay = pd.Timedelta(days=cfg.baseline.delay_days)
    dates = list(df.index)
    added = 0   # dates[:added] are in the sensor part
    for d in dates:
        # Day e counts for day d only if e < d - delay_days: the profile never sees the last
        # delay_days days before d, nor d itself.
        while added < len(dates) and dates[added] < d - delay:
            e = dates[added]
            dt_e = df.at[e, "day_type"]
            for f in FEATURES:
                x, v = df.at[e, f], weights.at[e, f"v_{FEATURE_GROUPS[f]}"]
                if v > 0 and pd.notna(x):
                    seen[(f, dt_e)][0].append(float(x))
                    seen[(f, dt_e)][1].append(float(v))
                    seen[(f, dt_e)][2].append(e)
                    sensor_cache.pop((f, dt_e), None)
            added += 1
        for (f, dt), part in sr.items():
            xs, ws, es = seen[(f, dt)]
            if cfg.baseline.window_days:
                # Day e stays while d - delay_days - window_days <= e.
                while first[(f, dt)] < len(es) and es[first[(f, dt)]] < d - delay - window:
                    first[(f, dt)] += 1
                    sensor_cache.pop((f, dt), None)
            if (f, dt) not in sensor_cache:
                lo = first[(f, dt)]
                sensor_cache[(f, dt)] = sensor_part(np.array(xs[lo:]), np.array(ws[lo:]), cfg.baseline)
            sp = sensor_cache[(f, dt)]
            rows.append((d, f, dt, enabled[f], part.sr, part.sr_sigma, part.k, part.source_mean,
                         part.source_sigma, sp.x_bar, sp.s, sp.n_eff, sp.n_days))
    cols = ["date", "feature", "day_type", "enabled", "sr", "sr_sigma", "k", "source_mean", "source_sigma",
            "x_bar", "s", "n_eff", "n_days"]
    hist = pd.DataFrame(rows, columns=cols)
    hist["x_bar"] = hist["x_bar"].astype(float)
    hist["s"] = hist["s"].astype(float)
    return hist


# ---------------------------------------------------------------- combining (runtime)

def combine(hist: pd.DataFrame, mode: BaselineMode, cfg: BaselineConfig) -> pd.DataFrame:
    """Add lam, mu, sigma, sigma_eff columns for the given mode (vectorised)."""
    h = hist.copy()
    k, n = h["k"].to_numpy(float), h["n_eff"].to_numpy(float)
    sr, srs = h["sr"].to_numpy(float), h["sr_sigma"].to_numpy(float)
    xb, s = h["x_bar"].to_numpy(float), h["s"].to_numpy(float)

    if mode == "blended":
        lam = np.maximum(cfg.lambda_min, k / (k + n))
        lam = np.where(n == 0, 1.0, lam)
    elif mode == "sr_only":
        lam = np.ones(len(h))
    elif mode == "sensor_only":
        lam = np.zeros(len(h))
    else:
        raise ValueError(mode)

    s_used = np.where(np.isnan(s), srs, s)            # before min_days_for_spread
    xb_used = np.where(np.isnan(xb), sr, xb)          # only reached when lam == 1
    mu = lam * sr + (1 - lam) * xb_used
    var = lam * srs**2 + (1 - lam) * s_used**2
    k_eff = 0 if mode == "sensor_only" else k
    if cfg.include_mean_uncertainty:
        with np.errstate(divide="ignore"):
            var = var * (1 + 1 / (k_eff + n))

    sigma = np.sqrt(lam * srs**2 + (1 - lam) * s_used**2)
    if mode == "sensor_only":
        ready = (h["n_days"].to_numpy() >= max(cfg.sensor_only_warmup_days, cfg.min_days_for_spread))
        lam, mu, sigma, var = (np.where(ready, a, np.nan) for a in (lam, mu, sigma, var))
    h["lam"], h["mu"], h["sigma"], h["sigma_eff"] = lam, mu, sigma, np.sqrt(var)
    return h


def profile_at(hist: pd.DataFrame, day: date, feature: str, day_type: str, mode: BaselineMode,
               cfg: BaselineConfig, sens: dict | None = None) -> FeatureProfile:
    """The FeatureProfile contract for one feature/day type/date. `sens` (state -> feature ->
    object with w, s, tau, e.g. deviation.sensitivities()) fills the per-state part."""
    row = combine(hist[(hist["date"] == pd.Timestamp(day)) & (hist["feature"] == feature)
                       & (hist["day_type"] == day_type)], mode, cfg)
    if len(row) != 1:
        raise KeyError((day, feature, day_type))
    r = row.iloc[0]

    def opt(v):
        return None if pd.isna(v) else float(v)

    return FeatureProfile(
        feature=feature, day_type=day_type, as_of=day, enabled=bool(r["enabled"]), mode=mode,
        self_report=SelfReportPart(sr=r["sr"], sr_sigma=r["sr_sigma"], k=r["k"],
                                   source_mean=r["source_mean"], source_sigma=r["source_sigma"]),
        sensor=SensorPart(x_bar=opt(r["x_bar"]), s=opt(r["s"]), n_eff=r["n_eff"], n_days=int(r["n_days"])),
        lam=opt(r["lam"]), mu=opt(r["mu"]), sigma=opt(r["sigma"]), sigma_eff=opt(r["sigma_eff"]),
        sensitivity=None if sens is None else {
            state: StateSensitivity(w=per[feature].w, s=per[feature].s, tau=per[feature].tau)
            for state, per in sens.items()},
    )

