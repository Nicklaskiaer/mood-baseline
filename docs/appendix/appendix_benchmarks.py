"""Extra benchmarks for the algorithm appendix (docs/APPENDIX_ALGORITHM.md).

These complement `python -m pipeline evaluate` (detection, false alerts, ablations), which
must have run first: the onboarding profiles in outputs/onboarding/ are reused here.

    python docs/appendix/appendix_benchmarks.py            # all parts, about 3-5 min
    python docs/appendix/appendix_benchmarks.py --skip-nli # without the NLI model

Writes docs/appendix/results/*.csv and prints Markdown tables. Seeded (simulation.seed).

1. robust_estimator.csv  median/MAD vs mean/SD under contaminated (glitch) days
2. single_day.csv        one-day spikes: alerts with the full rule vs. without persistence/smoothing
3. lambda_schedule.csv   self-report weight lambda after n valid days, per k
4. runtime.csv           wall time of one full replay (839 days) per persona
5. sensitivities.csv     w, s, tau per persona, state and feature (what the onboarding produced)
6. nli_separation.csv    NLI scorer: mean a of high vs low example answers per feature
"""

from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.alerts import run_alerts
from pipeline.baseline import MAD_TO_SD, load_population_priors, weighted_median
from pipeline.config import REPO_ROOT, load_config
from pipeline.contracts import FEATURE_GROUPS, FEATURES, STATES, OnboardingProfile
from pipeline.deviation import in_score, sensitivities
from pipeline.evaluate import wilson
from pipeline.features import load_features
from pipeline.questions import load_bank
from pipeline.replay import replay

OUT = Path(__file__).parent / "results"
PERSONAS = ("activity_sensitive", "sleep_sensitive", "vague")


def md(df: pd.DataFrame, fmt: str = "{:.2f}") -> str:
    def cell(v):
        return fmt.format(v) if isinstance(v, (float, np.floating)) else str(v)
    head = "| " + " | ".join(map(str, df.columns)) + " |"
    sep = "| " + " | ".join("---" for _ in df.columns) + " |"
    rows = ["| " + " | ".join(cell(v) for v in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join([head, sep, *rows])


def load_ctx():
    cfg = load_config()
    df = load_features(cfg.resolve(cfg.data.features_path))
    onbs = {}
    for p in PERSONAS:
        path = REPO_ROOT / "outputs" / "onboarding" / f"{p}.json"
        if not path.exists():
            sys.exit(f"{path} missing: run `python -m pipeline evaluate` first")
        onbs[p] = OnboardingProfile.model_validate_json(path.read_text())
    return cfg, df, onbs, load_bank(), load_population_priors()


# ------------------------------------------------------------------ 1. robust estimator

def robust_estimator(cfg, df) -> pd.DataFrame:
    """Contaminate a share of real weekday values with glitch values (6 clean SDs away, in
    one direction, e.g. a watch that logs a 30-minute night) and measure how far the location
    and spread estimates move, in units of the clean SD. 500 random draws per cell."""
    rng = np.random.default_rng(cfg.simulation.seed)
    rows = []
    for f in ("sleep_duration", "sleep_onset", "steps"):
        ok = df[f"valid_{FEATURE_GROUPS[f]}"].astype(bool) & (df["day_type"] == "weekday")
        clean = df.loc[ok, f].dropna().to_numpy(float)
        sd0 = clean.std()
        w = np.ones(len(clean))
        med0 = weighted_median(clean, w)
        mad0 = MAD_TO_SD * weighted_median(np.abs(clean - med0), w)
        mean0 = clean.mean()
        for share in (0.0, 0.02, 0.05, 0.10, 0.20):
            loc_med, loc_mean, sp_mad, sp_sd = [], [], [], []
            for _ in range(500):
                x = clean.copy()
                n_bad = int(round(share * len(x)))
                idx = rng.choice(len(x), n_bad, replace=False)
                sign = -1 if f == "sleep_duration" else 1
                x[idx] = mean0 + sign * 6 * sd0
                med = weighted_median(x, w)
                loc_med.append(abs(med - med0) / sd0)
                loc_mean.append(abs(x.mean() - mean0) / sd0)
                sp_mad.append(MAD_TO_SD * weighted_median(np.abs(x - med), w) / mad0)
                sp_sd.append(x.std() / sd0)
            rows.append({"feature": f, "days": len(clean), "contaminated_share": share,
                         "median_shift_sd": np.mean(loc_med), "mean_shift_sd": np.mean(loc_mean),
                         "mad_spread_ratio": np.mean(sp_mad), "sd_spread_ratio": np.mean(sp_sd)})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ 2. single-day spikes

def _variants(cfg):
    """Full rule; no persistence (1 of 1 day, EWMA kept); raw threshold (no EWMA, no persistence)."""
    def with_speed(**upd):
        a = cfg.alerts
        return cfg.model_copy(update={"alerts": a.model_copy(update={
            "fast": a.fast.model_copy(update=upd), "slow": a.slow.model_copy(update=upd)})})
    return {"full rule": cfg, "no persistence": with_speed(k=1, n=1),
            "raw threshold": with_speed(k=1, n=1, alpha=1.0)}


def _spike(df, day, scale, cfg):
    """Mania-like change of the simulation config, x scale, on one day only (no ramp)."""
    out = df.copy()
    for feature, ch in cfg.simulation.events["mania"].changes.items():
        if not out.at[day, f"valid_{FEATURE_GROUPS[feature]}"] or pd.isna(out.at[day, feature]):
            continue
        x = out.at[day, feature]
        x = x + scale * ch.add if ch.add is not None else x * (1 + scale * (ch.mul - 1))
        out.at[day, feature] = max(x, 0.0)
    return out


def _single_day_job(args):
    persona, onb, bank, pop, cfg, df, days, scale = args
    variants = _variants(cfg)
    base = replay(df, onb, bank, cfg, pop).scored
    base_alerts = {v: run_alerts(base, onb, c) for v, c in variants.items()}
    rows = []
    for day in days:
        scored = replay(_spike(df, day, scale, cfg), onb, bank, cfg, pop).scored
        win = slice(day, day + pd.Timedelta(days=7))
        for v, c in variants.items():
            alerted = run_alerts(scored, onb, c)
            new = any((alerted.loc[win, f"alert_{s}"] & ~base_alerts[v].loc[win, f"alert_{s}"]).any()
                      for s in STATES)
            rows.append({"persona": persona, "scale": scale, "variant": v, "day": day.date(), "new_alert": new})
    return rows


def single_day(cfg, df, onbs, bank, pop, n_days=20) -> tuple[pd.DataFrame, pd.DataFrame]:
    """One-day mania-like spikes at x1/x2/x4 the episode magnitudes on random well-covered
    days (day >= 30). A new alert within 7 days that is absent on the unmodified data is a
    false alert caused by a single outlier day."""
    rng = np.random.default_rng(cfg.simulation.seed)
    both = (df["valid_sleep"] & df["valid_activity"]).astype(bool)
    pool = df.index[30:][both.iloc[30:].to_numpy()]
    days = sorted(pd.Timestamp(d) for d in rng.choice(pool, n_days, replace=False))
    jobs = [(p, onbs[p], bank, pop, cfg, df, days, s) for p in PERSONAS for s in (1.0, 2.0, 4.0)]
    with ProcessPoolExecutor() as ex:
        rows = [r for part in ex.map(_single_day_job, jobs) for r in part]
    raw = pd.DataFrame(rows)
    g = raw.groupby(["variant", "scale"])["new_alert"].agg(["sum", "count"]).reset_index()
    g["alert_rate"] = g["sum"] / g["count"]
    ci = [wilson(int(s), int(n), cfg.simulation.ci_level) for s, n in zip(g["sum"], g["count"])]
    g["ci"] = [f"{lo:.2f}–{hi:.2f}" for lo, hi in ci]
    return raw, g.rename(columns={"sum": "spikes_with_alert", "count": "spikes"})


# ------------------------------------------------------------------ 3. lambda schedule

def lambda_schedule(cfg) -> pd.DataFrame:
    lam_min = cfg.baseline.lambda_min
    rows = []
    for label, k in (("onset / wake (S answer)", 10.0), ("sleep duration (S answer)", 7.0),
                     ("steps (S+F answer, c=1)", 3 * 0.9), ("population fallback", 3 * 0.5)):
        row = {"feature / source": label, "k": k}
        for n in (0, 1, 3, 7, 14, 30, 60, 120):
            row[f"n={n}"] = 1.0 if n == 0 else max(lam_min, k / (k + n))
        rows.append(row)
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ 4. runtime

def runtime(cfg, df, onbs, bank, pop, repeats=5) -> pd.DataFrame:
    rows = []
    for p in PERSONAS:
        times = []
        for _ in range(repeats):
            t0 = time.perf_counter()
            replay(df, onbs[p], bank, cfg, pop)
            times.append(time.perf_counter() - t0)
        med = float(np.median(times))
        rows.append({"persona": p, "days": len(df), "median_s": med, "ms_per_day": 1000 * med / len(df)})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ 5. sensitivities

def sensitivity_table(cfg, onbs, bank, pop) -> pd.DataFrame:
    rows = []
    for p in PERSONAS:
        sens = sensitivities(onbs[p], bank, cfg, pop)
        for state in STATES:
            for f in FEATURES:
                if not in_score(f, cfg):
                    continue
                sv = sens[state][f]
                rows.append({"persona": p, "state": state, "feature": f, "w": sv.w, "s": sv.s,
                             "tau": sv.tau, "source": sv.source + (" + first signs" if sv.boosted else "")})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ 6. NLI separation

def nli_separation(cfg) -> pd.DataFrame:
    import yaml

    from pipeline.questions import load_hypotheses
    from pipeline.scoring import NLIScorer

    ex = yaml.safe_load((REPO_ROOT / "tests" / "fixtures" / "scorer_examples.yaml").read_text())
    sc = NLIScorer(load_bank(), load_hypotheses(), cfg.scoring)
    rows = []
    for set_name, feats in ex.items():
        for f, e in feats.items():
            high = [sc.score_text(t, set_name, [f], "bench")[f] for t, _ in e["high"]]
            low = [sc.score_text(t, set_name, [f], "bench")[f] for t in e["low"]]
            mh, ml = np.mean([s.value for s in high]), np.mean([s.value for s in low])
            rows.append({"set": set_name, "feature": f, "n_high": len(high), "n_low": len(low),
                         "mean_a_high": mh, "mean_a_low": ml, "margin": mh - ml,
                         "direction_correct": f"{sum(s.direction == d for s, (_, d) in zip(high, e['high']))}/{len(high)}"})
    return pd.DataFrame(rows)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-nli", action="store_true")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    cfg, df, onbs, bank, pop = load_ctx()

    parts = {
        "robust_estimator": lambda: robust_estimator(cfg, df),
        "lambda_schedule": lambda: lambda_schedule(cfg),
        "sensitivities": lambda: sensitivity_table(cfg, onbs, bank, pop),
        "runtime": lambda: runtime(cfg, df, onbs, bank, pop),
    }
    for name, fn in parts.items():
        t = fn()
        t.to_csv(OUT / f"{name}.csv", index=False)
        print(f"\n## {name}\n\n{md(t)}")

    raw, summary = single_day(cfg, df, onbs, bank, pop)
    raw.to_csv(OUT / "single_day_trials.csv", index=False)
    summary.to_csv(OUT / "single_day.csv", index=False)
    print(f"\n## single_day\n\n{md(summary)}")

    if not args.skip_nli:
        t = nli_separation(cfg)
        t.to_csv(OUT / "nli_separation.csv", index=False)
        print(f"\n## nli_separation\n\n{md(t)}")


if __name__ == "__main__":
    main()
