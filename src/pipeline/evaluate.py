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
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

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


# ---------------------------------------------------------------- 1. calibration

def calibrate(ctxs: list[Ctx], cfg: PipelineConfig) -> tuple[float, pd.DataFrame]:
    rows = []
    for c in ctxs:
        scores = replay(c.df, c.onb, c.bank, cfg, c.pop).scored
        raw = scores[[col for col in scores.columns if not col.startswith("alert_") and not col.endswith("_smooth")]]
        for t in cfg.simulation.calibration_grid:
            st = false_alarm_stats(run_alerts(raw, c.onb, with_threshold(cfg, t)))
            rows.append({"persona": c.persona, "threshold": t, **st})
    table = pd.DataFrame(rows)
    worst = table.groupby("threshold")["per30_observed"].max()
    ok = worst[worst <= cfg.simulation.target_false_alerts_per_30d]
    chosen = float(ok.index.min()) if len(ok) else float(max(cfg.simulation.calibration_grid))
    return chosen, table


# ---------------------------------------------------------------- 2./3. trials

def _rng(cfg: PipelineConfig, kind: str, start_day: int, rep: int) -> np.random.Generator:
    # Independent of persona and setting: every setting sees the same events (paired comparison).
    kinds = sorted(cfg.simulation.events)
    return np.random.default_rng([cfg.simulation.seed, kinds.index(kind), start_day, rep])


def _trial(c: Ctx, kind: str, start_day: int, rep: int, mode: str, sens: bool, tagged: bool = False):
    sim = c.cfg.simulation
    onboarding = c.df.index.min().date()
    start, duration = sample_event(kind, start_day, onboarding, sim, _rng(c.cfg, kind, start_day, rep))
    start = shift_to_coverage(c.df, start, duration, sim)
    df_mod, truth = inject(c.df, kind, start, duration, sim, c.cfg.features, tagged=tagged)
    stop = pd.Timestamp(truth.end + timedelta(days=sim.post_days))
    res = replay(df_mod.loc[:stop], c.onb, c.bank, c.cfg, c.pop, mode=mode, sensitivity_on=sens)
    return res.scored, truth


def _window(scored: pd.DataFrame, truth: Injected, grace: int) -> pd.DataFrame:
    return scored.loc[pd.Timestamp(truth.start):pd.Timestamp(truth.end + timedelta(days=grace))]


def episode_trials(c: Ctx, mode: str, sens: bool, base: pd.DataFrame, name: str) -> list[dict]:
    """`base` = the same setting on unmodified data: alerts there would have happened anyway."""
    sim = c.cfg.simulation
    rows = []
    for kind in sim.episode_types:
        other = [s for s in STATES if s != kind][0]
        for start_day in sim.start_days:
            for rep in range(sim.repeats):
                scored, truth = _trial(c, kind, start_day, rep, mode, sens)
                w = _window(scored, truth, sim.detection_grace_days)
                bw = _window(base, truth, sim.detection_grace_days)
                hits = w.index[w[f"alert_{kind}"]]
                valid_days = int(w.loc[:pd.Timestamp(truth.end), f"D_{kind}"].notna().sum())
                rows.append({
                    "persona": c.persona, "setting": name, "mode": mode, "sensitivity": sens,
                    "kind": kind, "start_day": start_day, "rep": rep, "start": truth.start, "end": truth.end,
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

def evaluate(ctxs: list[Ctx], settings=SETTINGS) -> dict[str, pd.DataFrame]:
    episodes, confounders, fa = [], [], []
    for c0 in ctxs:
        for mode, sens, suppress in settings:
            c = Ctx(c0.persona, c0.onb, c0.bank, with_suppress(c0.cfg, suppress), c0.pop, c0.df)
            name = setting_name(mode, sens, suppress)
            base = replay(c.df, c.onb, c.bank, c.cfg, c.pop, mode=mode, sensitivity_on=sens).scored
            fa.append({"persona": c.persona, "setting": name, "mode": mode, "sensitivity": sens,
                       "suppress_tagged": suppress, **false_alarm_stats(base)})
            episodes += episode_trials(c, mode, sens, base, name)
            confounders += confounder_trials(c, mode, sens, base, name)
    ep, cf, fa = pd.DataFrame(episodes), pd.DataFrame(confounders), pd.DataFrame(fa)

    ep_summary = (ep.groupby(["persona", "setting", "kind", "start_day"], sort=False)
                  .agg(trials=("detected", "size"), actual_start_day=("actual_start_day", "mean"),
                       detection_rate=("detected", "mean"),
                       median_delay_days=("delay_days", "median"), wrong_state_rate=("wrong_state_alert", "mean"),
                       wrong_state_without_injection=("wrong_state_alert_without_injection", "mean"),
                       hit_without_injection=("matching_alert_without_injection", "mean"),
                       mean_scored_days=("scored_days_in_episode", "mean"))
                  .reset_index())
    cf_summary = (cf.groupby(["persona", "setting", "kind", "tagged"], sort=False)
                  .agg(trials=("any_alert", "size"), share_with_alert=("any_alert", "mean"),
                       alerts=("alerts", "sum"), extra_alerts=("extra_alerts", "sum"), days=("window_days", "sum"))
                  .reset_index())
    cf_summary["alerts_per30"] = 30 * cf_summary["alerts"] / cf_summary["days"]
    cf_summary["extra_alerts_per30"] = 30 * cf_summary["extra_alerts"] / cf_summary["days"]
    return {"episodes": ep, "episodes_summary": ep_summary, "confounders": cf,
            "confounders_summary": cf_summary, "false_alarms": fa}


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


def write_report(results: dict[str, pd.DataFrame], calibration: pd.DataFrame, threshold: float,
                 cfg: PipelineConfig, out_dir) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, df in results.items():
        df.to_csv(out_dir / f"{name}.csv", index=False)
    calibration.to_csv(out_dir / "calibration.csv", index=False)

    ep, cf, fa = results["episodes_summary"], results["confounders_summary"], results["false_alarms"]
    main = ep[ep["setting"] == "blended"][["persona", "kind", "start_day", "actual_start_day", "trials", "detection_rate",
                                          "median_delay_days", "wrong_state_rate", "wrong_state_without_injection"]]
    abl = (ep[~ep["setting"].str.contains("suppress")].groupby(["persona", "kind", "setting"], sort=False)
           .agg(detection_rate=("detection_rate", "mean"), median_delay_days=("median_delay_days", "median"))
           .reset_index())
    abl_wide = abl.pivot_table(index=["persona", "kind"], columns="setting", values="detection_rate", sort=False)
    abl_wide = abl_wide.reset_index()
    fa_wide = fa.pivot_table(index="setting", columns="persona", values="per30_observed", sort=False).reset_index()
    cal_wide = calibration.pivot_table(index="threshold", columns="persona", values="per30_observed").reset_index()
    cfs = cf[cf["setting"].isin(["blended", "blended + suppress tagged"])][
        ["persona", "setting", "kind", "tagged", "trials", "share_with_alert", "extra_alerts_per30"]]

    s = cfg.simulation
    text = f"""# Evaluation results

Generated by `python -m pipeline evaluate`. Seed {s.seed}; {s.repeats} seeded repeats per cell
(random duration in range, start jitter ±{s.start_jitter_days} days, then moved forward by at most
{s.max_shift_days} days until >= {s.min_valid_share:.0%} of the event's days have sleep and activity data:
`actual_start_day`); an alert counts as a detection
if it fires between the episode start and {s.detection_grace_days} days after its end.
Synthetic personas on one person's real data with injected episodes: these numbers show that the
method separates clearly normal from clearly deviating data. They are not clinical performance.

## 1. Threshold calibration (unmodified data, before any episode was scored)

False alerts per 30 observed days, blended baseline, sensitivity on. Target <= {s.target_false_alerts_per_30d}
for every persona. **Chosen threshold: {threshold}** (used for everything below).

{_md(cal_wide)}

## 2. Main result: blended baseline, sensitivity on

`wrong_state_without_injection` = share of trials where the other state's alert in the window also
occurs on the unmodified data, i.e. was not caused by the injection.

{_md(main)}

## 3. Ablations: detection rate (mean over start days)

{_md(abl_wide)}

Per start day: `episodes_summary.csv`. Sensor-only has no baseline before
{max(cfg.baseline.sensor_only_warmup_days, cfg.baseline.min_days_for_spread)} valid days.

## 4. False alerts on unmodified data (per 30 observed days)

{_md(fa_wide)}

## 5. Confounder weeks (travel, exam)

`share_with_alert` = share of trials with any alert in the week + {s.detection_grace_days} days;
`extra_alerts_per30` = alerts not present on the unmodified data, per 30 days.

{_md(cfs)}
"""
    (out_dir / "summary.md").write_text(text, encoding="utf-8")
