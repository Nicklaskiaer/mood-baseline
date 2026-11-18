"""Evaluation on synthetic personas with injected episodes and confounders.

1. Calibrate the alert threshold on *unmodified* data: the lowest grid value whose false
   alert rate is <= target for every persona (blended baseline, sensitivity on). This
   happens before any episode is scored.
2. Episode trials: inject one episode, replay up to post_days after it, check for an alert of
   the matching state between its start and end + grace. Same seeded events for every setting.
3. Confounder trials: inject a travel/exam week (tagged or not), count alerts in its window.
4. False alerts on unmodified data, per setting.
Ablations: baseline mode (blended / sr_only / sensor_only) x sensitivity (on / off), plus
blended with alerts suppressed on tagged confounder days.
Alerts that also occur on the unmodified data in the same window are reported separately:
they were not caused by the injection.

On top of the brief's metrics:
- Detection rates carry a Wilson score interval, and each ablation is compared with the blended
  baseline on the same seeded events (exact McNemar test on the discordant pairs).
- Operating curve: every episode trial is re-scored at each threshold of the calibration grid, so
  detection can be read against false alerts for any threshold, not only the calibrated one.
- Dose-response: the blended setting also runs with the injected changes scaled up and down.
- Calibration stability: the threshold the rule would pick from the early or the late part of the
  data alone, and the false-alert rate that threshold gives on the other part.
Each (persona, setting) pair is one job; jobs run in parallel processes (simulation.workers).
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import timedelta
from math import comb, sqrt
from statistics import NormalDist

import numpy as np
import pandas as pd

from .alerts import run_alerts
from .baseline import PopulationPriors
from .config import PipelineConfig
from .contracts import STATES, OnboardingProfile
from .questions import QuestionBank
from .replay import replay
from .simulate import Injected, inject, sample_event, shift_to_coverage

# (baseline mode, sensitivity on, suppress alerts on tagged days)
SETTINGS: list[tuple[str, bool, bool]] = [
    ("blended", True, False), ("sr_only", True, False), ("sensor_only", True, False),
    ("blended", False, False), ("sr_only", False, False), ("sensor_only", False, False),
    ("blended", True, True),
]


def setting_name(mode: str, sens: bool, suppress: bool = False) -> str:
    return mode + ("" if sens else " (sensitivity off)") + (" + suppress tagged" if suppress else "")


@dataclass
class Ctx:
    persona: str
    onb: OnboardingProfile
    bank: QuestionBank
    cfg: PipelineConfig
    pop: PopulationPriors
    df: pd.DataFrame


def with_threshold(cfg: PipelineConfig, threshold: float) -> PipelineConfig:
    return cfg.model_copy(update={"alerts": cfg.alerts.model_copy(update={"threshold": threshold})})


def with_suppress(cfg: PipelineConfig, suppress: bool) -> PipelineConfig:
    return cfg.model_copy(update={"alerts": cfg.alerts.model_copy(update={"suppress_tagged_days": suppress})})


def false_alarm_stats(scored: pd.DataFrame) -> dict:
    observed = int(scored[[f"D_{s}" for s in STATES]].notna().any(axis=1).sum())
    alerts = int(sum(scored[f"alert_{s}"].sum() for s in STATES))
    return {"alerts": alerts, "observed_days": observed, "calendar_days": len(scored),
            "per30_observed": 30 * alerts / observed if observed else np.nan,
            "per30_calendar": 30 * alerts / len(scored)}


def raw_scores(scored: pd.DataFrame) -> pd.DataFrame:
    """Daily scores without the alert columns, ready for run_alerts at another threshold."""
    return scored[[col for col in scored.columns if not col.startswith("alert_") and not col.endswith("_smooth")]]


def wilson(hits: int, n: int, level: float) -> tuple[float, float]:
    """Wilson score interval for a proportion; (nan, nan) without trials."""
    if n == 0:
        return np.nan, np.nan
    z = NormalDist().inv_cdf((1 + level) / 2)
    p = hits / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def mcnemar_exact(only_a: int, only_b: int) -> float:
    """Two-sided exact McNemar p-value from the discordant pairs (1.0 when there are none)."""
    n = only_a + only_b
    if n == 0:
        return 1.0
    tail = sum(comb(n, i) for i in range(min(only_a, only_b) + 1)) / 2**n
    return min(1.0, 2 * tail)


# ---------------------------------------------------------------- 1. calibration

def _choose(table: pd.DataFrame, cfg: PipelineConfig) -> float:
    """Lowest grid threshold whose worst persona stays within the false-alert target."""
    worst = table.groupby("threshold")["per30_observed"].max()
    ok = worst[worst <= cfg.simulation.target_false_alerts_per_30d]
    return float(ok.index.min()) if len(ok) else float(max(cfg.simulation.calibration_grid))


def calibrate(ctxs: list[Ctx], cfg: PipelineConfig) -> tuple[float, pd.DataFrame]:
    """Also returns, per persona and threshold, the stats for the early and late part of the data
    (`part` column; split at simulation.calibration_split_day) for the stability check."""
    rows = []
    for c in ctxs:
        raw = raw_scores(replay(c.df, c.onb, c.bank, cfg, c.pop).scored)
        split = c.df.index.min() + pd.Timedelta(days=cfg.simulation.calibration_split_day)
        for t in cfg.simulation.calibration_grid:
            alerts = run_alerts(raw, c.onb, with_threshold(cfg, t))
            parts = {"all": alerts, "early": alerts.loc[alerts.index < split], "late": alerts.loc[alerts.index >= split]}
            rows += [{"persona": c.persona, "threshold": t, "part": part, **false_alarm_stats(a)}
                     for part, a in parts.items() if len(a)]
    table = pd.DataFrame(rows)
    return _choose(table[table["part"] == "all"], cfg), table


def calibration_stability(table: pd.DataFrame, cfg: PipelineConfig) -> pd.DataFrame:
    """Threshold chosen from one part of the data, and the worst persona's false alerts per 30
    observed days at that threshold on the same part and on the part it did not see."""
    def worst(part: str, t: float) -> float:
        sel = table[(table["part"] == part) & (table["threshold"] == t)]
        return float(sel["per30_observed"].max()) if len(sel) else np.nan

    other = {"all": None, "early": "late", "late": "early"}
    rows = []
    for part in [p for p in other if p in set(table["part"])]:
        t = _choose(table[table["part"] == part], cfg)
        days = int(table[(table["part"] == part) & (table["threshold"] == t)]["observed_days"].min())
        rows.append({"calibrated_on": part, "min_observed_days": days, "threshold": t,
                     "worst_per30_same_part": worst(part, t),
                     "worst_per30_held_out": worst(other[part], t) if other[part] else np.nan})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- 2./3. trials

def _rng(cfg: PipelineConfig, kind: str, start_day: int, rep: int) -> np.random.Generator:
    # Independent of persona and setting: every setting sees the same events (paired comparison).
    kinds = sorted(cfg.simulation.events)
    return np.random.default_rng([cfg.simulation.seed, kinds.index(kind), start_day, rep])


def _trial(c: Ctx, kind: str, start_day: int, rep: int, mode: str, sens: bool, tagged: bool = False,
           scale: float = 1.0):
    sim = c.cfg.simulation
    onboarding = c.df.index.min().date()
    start, duration = sample_event(kind, start_day, onboarding, sim, _rng(c.cfg, kind, start_day, rep))
    start = shift_to_coverage(c.df, start, duration, sim)
    df_mod, truth = inject(c.df, kind, start, duration, sim, c.cfg.features, tagged=tagged, scale=scale)
    stop = pd.Timestamp(truth.end + timedelta(days=sim.post_days))
    res = replay(df_mod.loc[:stop], c.onb, c.bank, c.cfg, c.pop, mode=mode, sensitivity_on=sens)
    return res.scored, truth


def _window(scored: pd.DataFrame, truth: Injected, grace: int) -> pd.DataFrame:
    return scored.loc[pd.Timestamp(truth.start):pd.Timestamp(truth.end + timedelta(days=grace))]


def episode_trials(c: Ctx, mode: str, sens: bool, base: pd.DataFrame, name: str, scale: float = 1.0,
                   curve: list[dict] | None = None) -> list[dict]:
    """`base` = the same setting on unmodified data: alerts there would have happened anyway.
    `scale` multiplies the injected changes (dose-response). If `curve` is given, each trial is
    also re-scored at every calibration-grid threshold and the outcomes are appended to it."""
    sim = c.cfg.simulation
    rows = []
    for kind in sim.episode_types:
        other = [s for s in STATES if s != kind][0]
        for start_day in sim.start_days:
            for rep in range(sim.repeats):
                scored, truth = _trial(c, kind, start_day, rep, mode, sens, scale=scale)
                w = _window(scored, truth, sim.detection_grace_days)
                if curve is not None:
                    raw = raw_scores(scored)
                    for t in sim.calibration_grid:
                        at = _window(run_alerts(raw, c.onb, with_threshold(c.cfg, t)), truth, sim.detection_grace_days)
                        curve.append({"persona": c.persona, "setting": name, "kind": kind, "start_day": start_day,
                                      "rep": rep, "threshold": t, "detected": bool(at[f"alert_{kind}"].any())})
                bw = _window(base, truth, sim.detection_grace_days)
                hits = w.index[w[f"alert_{kind}"]]
                valid_days = int(w.loc[:pd.Timestamp(truth.end), f"D_{kind}"].notna().sum())
                rows.append({
                    "persona": c.persona, "setting": name, "mode": mode, "sensitivity": sens,
                    "kind": kind, "scale": scale, "start_day": start_day, "rep": rep,
                    "start": truth.start, "end": truth.end,
                    "actual_start_day": (truth.start - c.df.index.min().date()).days,
                    "duration": (truth.end - truth.start).days + 1, "scored_days_in_episode": valid_days,
                    "detected": len(hits) > 0,
                    "delay_days": (hits[0].date() - truth.start).days if len(hits) else np.nan,
                    "wrong_state_alert": bool(w[f"alert_{other}"].any()),
                    # Same alerts on unmodified data: not caused by the injection.
                    "matching_alert_without_injection": bool(bw[f"alert_{kind}"].any()),
                    "wrong_state_alert_without_injection": bool(bw[f"alert_{other}"].any()),
                })
    return rows


def confounder_trials(c: Ctx, mode: str, sens: bool, base: pd.DataFrame, name: str) -> list[dict]:
    sim = c.cfg.simulation
    rows = []
    for kind in sim.confounder_types:
        for tagged in (False, True):
            for start_day in sim.confounder_start_days:
                for rep in range(sim.repeats):
                    scored, truth = _trial(c, kind, start_day, rep, mode, sens, tagged=tagged)
                    w = _window(scored, truth, sim.detection_grace_days)
                    bw = _window(base, truth, sim.detection_grace_days)
                    n_alerts = int(sum(w[f"alert_{s}"].sum() for s in STATES))
                    n_base = int(sum(bw[f"alert_{s}"].sum() for s in STATES))
                    rows.append({
                        "persona": c.persona, "setting": name, "mode": mode,
                        "sensitivity": sens, "kind": kind, "tagged": tagged, "start_day": start_day, "rep": rep,
                        "any_alert": n_alerts > 0, "alerts": n_alerts, "alerts_without_injection": n_base,
                        "extra_alerts": max(0, n_alerts - n_base), "window_days": len(w),
                    })
    return rows


# ---------------------------------------------------------------- 4. everything

def run_setting(job: tuple[Ctx, tuple[str, bool, bool]]) -> dict[str, list[dict]]:
    """Everything for one persona and one setting (one parallel job)."""
    c0, (mode, sens, suppress) = job
    c = Ctx(c0.persona, c0.onb, c0.bank, with_suppress(c0.cfg, suppress), c0.pop, c0.df)
    sim, name = c.cfg.simulation, setting_name(mode, sens, suppress)
    key = {"persona": c.persona, "setting": name, "mode": mode, "sensitivity": sens}
    base = replay(c.df, c.onb, c.bank, c.cfg, c.pop, mode=mode, sensitivity_on=sens).scored
    out: dict[str, list[dict]] = {"false_alarms": [{**key, "suppress_tagged": suppress, **false_alarm_stats(base)}],
                                  "curve": [], "curve_fa": [], "dose": []}
    out["episodes"] = episode_trials(c, mode, sens, base, name, curve=None if suppress else out["curve"])
    out["confounders"] = confounder_trials(c, mode, sens, base, name)
    if not suppress:   # false alerts on unmodified data across the same threshold grid
        raw = raw_scores(base)
        out["curve_fa"] = [{**key, "threshold": t, **false_alarm_stats(run_alerts(raw, c.onb, with_threshold(c.cfg, t)))}
                           for t in sim.calibration_grid]
    if (mode, sens, suppress) == ("blended", True, False):
        for scale in sim.magnitude_scales:
            out["dose"] += out["episodes"] if scale == 1.0 else episode_trials(c, mode, sens, base, name, scale=scale)
    return out


def _with_ci(g: pd.DataFrame, level: float) -> pd.DataFrame:
    """Add det_lo / det_hi (Wilson interval of detection_rate) from the `detected_n` and `trials` columns."""
    ci = [wilson(int(k), int(n), level) for k, n in zip(g["detected_n"], g["trials"])]
    g["det_lo"], g["det_hi"] = [lo for lo, _ in ci], [hi for _, hi in ci]
    return g


def paired_vs_blended(ep: pd.DataFrame) -> pd.DataFrame:
    """Each setting against blended on the same seeded events: discordant pairs and exact McNemar p."""
    keys = ["persona", "kind", "start_day", "rep"]
    ref = ep[ep["setting"] == "blended"].set_index(keys)["detected"]
    rows = []
    for name in [n for n in dict.fromkeys(ep["setting"]) if n != "blended" and "suppress" not in n]:
        both = pd.concat([ref.rename("a"), ep[ep["setting"] == name].set_index(keys)["detected"].rename("b")],
                         axis=1, join="inner")
        only_a, only_b = int((both["a"] & ~both["b"]).sum()), int((~both["a"] & both["b"]).sum())
        rows.append({"setting": name, "pairs": len(both), "blended_rate": float(both["a"].mean()),
                     "setting_rate": float(both["b"].mean()), "only_blended_detects": only_a,
                     "only_setting_detects": only_b, "mcnemar_p": mcnemar_exact(only_a, only_b)})
    return pd.DataFrame(rows)


def evaluate(ctxs: list[Ctx], settings=SETTINGS) -> dict[str, pd.DataFrame]:
    jobs = [(c, s) for c in ctxs for s in settings]
    sim = ctxs[0].cfg.simulation
    if sim.workers == 1 or len(jobs) == 1:
        parts = [run_setting(j) for j in jobs]
    else:
        with ProcessPoolExecutor(max_workers=sim.workers or None) as pool:   # 0 = one per core
            parts = list(pool.map(run_setting, jobs))                         # keeps the job order
    frames = {k: pd.DataFrame([r for p in parts for r in p[k]]) for k in parts[0]}
    ep, cf, fa, level = frames["episodes"], frames["confounders"], frames["false_alarms"], sim.ci_level

    def detection(df: pd.DataFrame, by: list[str]) -> pd.DataFrame:
        return _with_ci(df.groupby(by, sort=False).agg(trials=("detected", "size"), detected_n=("detected", "sum"),
                                                       detection_rate=("detected", "mean")).reset_index(), level)

    ep_summary = (ep.groupby(["persona", "setting", "kind", "start_day"], sort=False)
                  .agg(trials=("detected", "size"), detected_n=("detected", "sum"),
                       actual_start_day=("actual_start_day", "mean"),
                       detection_rate=("detected", "mean"),
                       median_delay_days=("delay_days", "median"), wrong_state_rate=("wrong_state_alert", "mean"),
                       wrong_state_without_injection=("wrong_state_alert_without_injection", "mean"),
                       hit_without_injection=("matching_alert_without_injection", "mean"),
                       mean_scored_days=("scored_days_in_episode", "mean"))
                  .reset_index())
    ep_summary = _with_ci(ep_summary, level)
    cf_summary = (cf.groupby(["persona", "setting", "kind", "tagged"], sort=False)
                  .agg(trials=("any_alert", "size"), share_with_alert=("any_alert", "mean"),
                       alerts=("alerts", "sum"), extra_alerts=("extra_alerts", "sum"), days=("window_days", "sum"))
                  .reset_index())
    cf_summary["alerts_per30"] = 30 * cf_summary["alerts"] / cf_summary["days"]
    cf_summary["extra_alerts_per30"] = 30 * cf_summary["extra_alerts"] / cf_summary["days"]

    out = {"episodes": ep, "episodes_summary": ep_summary, "confounders": cf,
           "confounders_summary": cf_summary, "false_alarms": fa,
           "detection_by_setting": detection(ep, ["setting", "kind"]),
           "detection_by_start_day": detection(ep, ["setting", "start_day"]),
           "paired_vs_blended": paired_vs_blended(ep)}
    if len(frames["curve"]):
        curve = (frames["curve"].groupby(["setting", "persona", "threshold"], sort=False)
                 .agg(trials=("detected", "size"), detection_rate=("detected", "mean")).reset_index())
        fa_grid = frames["curve_fa"][["setting", "persona", "threshold", "per30_observed"]]
        out["operating_curve"] = curve.merge(fa_grid.rename(columns={"per30_observed": "false_alerts_per30"}),
                                             on=["setting", "persona", "threshold"])
    if len(frames["dose"]):
        out["dose_response"] = detection(frames["dose"], ["persona", "kind", "scale", "start_day"])
    return out


# ---------------------------------------------------------------- report

def _md(df: pd.DataFrame, floatfmt: str = "{:.2f}") -> str:
    """Markdown table without extra dependencies."""
    def cell(v):
        if isinstance(v, float):
            return "–" if np.isnan(v) else floatfmt.format(v)
        return str(v)
    head = "| " + " | ".join(df.columns) + " |"
    sep = "| " + " | ".join("---" for _ in df.columns) + " |"
    rows = ["| " + " | ".join(cell(v) for v in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join([head, sep, *rows])


def _rate_ci(df: pd.DataFrame) -> pd.Series:
    """'0.80 (0.63-0.90)': detection rate with its Wilson interval."""
    return pd.Series([f"{r:.2f} ({lo:.2f}–{hi:.2f})" for r, lo, hi in
                      zip(df["detection_rate"], df["det_lo"], df["det_hi"])], index=df.index)


def write_report(results: dict[str, pd.DataFrame], calibration: pd.DataFrame, threshold: float,
                 cfg: PipelineConfig, out_dir) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    stability = calibration_stability(calibration, cfg)
    for name, df in {**results, "calibration": calibration, "calibration_stability": stability}.items():
        df.to_csv(out_dir / f"{name}.csv", index=False)

    s = cfg.simulation
    ep, cf, fa = results["episodes_summary"], results["confounders_summary"], results["false_alarms"]
    main = ep[ep["setting"] == "blended"].copy()
    main["detection_rate"] = _rate_ci(main)
    main = main[["persona", "kind", "start_day", "actual_start_day", "trials", "detection_rate",
                 "median_delay_days", "wrong_state_rate", "wrong_state_without_injection"]]

    no_suppress = lambda df: df[~df["setting"].str.contains("suppress")]   # noqa: E731
    abl = no_suppress(ep).groupby(["persona", "kind", "setting"], sort=False)["detection_rate"].mean().reset_index()
    abl_wide = abl.pivot_table(index=["persona", "kind"], columns="setting", values="detection_rate", sort=False)
    abl_wide = abl_wide.reset_index()
    pooled = no_suppress(results["detection_by_setting"]).copy()
    pooled["detection_rate"] = _rate_ci(pooled)
    pooled_wide = pooled.pivot(index="setting", columns="kind", values="detection_rate").reindex(
        list(dict.fromkeys(pooled["setting"])))[list(s.episode_types)].reset_index()
    by_day = no_suppress(results["detection_by_start_day"]).copy()
    by_day["detection_rate"] = _rate_ci(by_day)
    by_day_wide = by_day.pivot(index="setting", columns="start_day", values="detection_rate").reindex(
        list(dict.fromkeys(by_day["setting"]))).reset_index()
    by_day_wide.columns = [c if c == "setting" else f"start day {c}" for c in by_day_wide.columns]
    paired = results["paired_vs_blended"]

    fa_wide = fa.pivot_table(index="setting", columns="persona", values="per30_observed", sort=False).reset_index()
    cal_wide = (calibration[calibration["part"] == "all"]
                .pivot_table(index="threshold", columns="persona", values="per30_observed").reset_index())
    cfs = cf[cf["setting"].isin(["blended", "blended + suppress tagged"])][
        ["persona", "setting", "kind", "tagged", "trials", "share_with_alert", "extra_alerts_per30"]]

    extra = ""
    if "operating_curve" in results:
        oc = results["operating_curve"]
        oc = oc[oc["setting"] == "blended"]
        oc_wide = oc.pivot(index="threshold", columns="persona", values="detection_rate")
        oc_wide.columns = [f"{c}: detection" for c in oc_wide.columns]
        fa_w = oc.pivot(index="threshold", columns="persona", values="false_alerts_per30")
        fa_w.columns = [f"{c}: false alerts / 30 d" for c in fa_w.columns]
        both = pd.concat([oc_wide, fa_w], axis=1).sort_index(axis=1).reset_index()
        extra += f"""
## 6. Operating curve: detection against false alerts as the threshold moves (blended)

Every episode trial re-scored at each threshold of the calibration grid; false alerts from the
unmodified data at the same threshold. The calibrated threshold is {threshold}. All settings:
`operating_curve.csv`, figure `paper_operating_curve.png`.

{_md(both)}
"""
    if "dose_response" in results:
        dr = results["dose_response"]
        dr = _with_ci(dr.groupby(["persona", "kind", "scale"], sort=False)
                      .agg(trials=("trials", "sum"), detected_n=("detected_n", "sum")).reset_index(), s.ci_level)
        dr["detection_rate"] = dr["detected_n"] / dr["trials"]
        dr["detection_rate"] = _rate_ci(dr)
        dr_wide = dr.pivot(index=["persona", "kind"], columns="scale", values="detection_rate")
        dr_wide = dr_wide.reindex(list(dict.fromkeys(zip(dr["persona"], dr["kind"]))))
        dr_wide.columns = [f"x{c:g}" for c in dr_wide.columns]
        extra += f"""
## 7. Dose-response: detection against the size of the injected change (blended)

The injected changes of section 2 multiplied by a scale (x1 = the brief's magnitudes; an additive
change is multiplied, a factor f becomes 1 + scale * (f - 1), floored at 0). Pooled over start
days. Per start day: `dose_response.csv`, figure `paper_dose_response.png`. A detection counts
every alert in the window, including those that also occur on the unmodified data
(`hit_without_injection` in `episodes_summary.csv`): a curve that stays flat as the change grows
is such background alerts, not the injection.

{_md(dr_wide.reset_index())}
"""

    text = f"""# Evaluation results

Generated by `python -m pipeline evaluate`. Seed {s.seed}; {s.repeats} seeded repeats per cell
(random duration in range, start jitter ±{s.start_jitter_days} days, then moved forward by at most
{s.max_shift_days} days until >= {s.min_valid_share:.0%} of the event's days have sleep and activity data:
`actual_start_day`); an alert counts as a detection
if it fires between the episode start and {s.detection_grace_days} days after its end.
Detection rates are given with their {s.ci_level:.0%} Wilson interval. The repeats of one cell share
the same person's data around the same start day, so they are not independent samples: the
intervals describe the spread over the seeded durations and start jitter, not over people.
Synthetic personas on one person's real data with injected episodes: these numbers show that the
method separates clearly normal from clearly deviating data. They are not clinical performance.

## 1. Threshold calibration (unmodified data, before any episode was scored)

False alerts per 30 observed days, blended baseline, sensitivity on. Target <= {s.target_false_alerts_per_30d}
for every persona. **Chosen threshold: {threshold}** (used for everything below).

{_md(cal_wide)}

**Stability of the choice.** The same rule applied to one part of the data only (early = the
first {s.calibration_split_day} days after onboarding, where every episode is injected; late = the rest), with
the worst persona's false alerts per 30 observed days at that threshold on the part it was
chosen on and on the part it did not see. The threshold above is calibrated on all of the data,
which is also the data the false-alert rates in section 4 come from.

{_md(stability)}

## 2. Main result: blended baseline, sensitivity on

`wrong_state_without_injection` = share of trials where the other state's alert in the window also
occurs on the unmodified data, i.e. was not caused by the injection.

{_md(main)}

## 3. Ablations: detection rate

Mean over start days, per persona:

{_md(abl_wide)}

Pooled over personas and start days, per episode type:

{_md(pooled_wide)}

Pooled over personas and episode types, by start day:

{_md(by_day_wide)}

Each setting against blended on the same seeded events (paired). `only_blended_detects` and
`only_setting_detects` count the trials where exactly one of the two detected the episode;
`mcnemar_p` is the exact two-sided McNemar test on those.

{_md(paired, floatfmt="{:.3f}")}

Per start day and persona: `episodes_summary.csv`. Sensor-only has no baseline before
{max(cfg.baseline.sensor_only_warmup_days, cfg.baseline.min_days_for_spread)} valid days.

## 4. False alerts on unmodified data (per 30 observed days)

{_md(fa_wide)}

## 5. Confounder weeks (travel, exam)

`share_with_alert` = share of trials with any alert in the week + {s.detection_grace_days} days;
`extra_alerts_per30` = alerts not present on the unmodified data, per 30 days.

{_md(cfs)}
{extra}"""
    (out_dir / "summary.md").write_text(text, encoding="utf-8")
