"""Command line entry point: `python -m pipeline <command>`.

    run --persona NAME     end to end for one persona: features (if needed) -> onboarding ->
                           baseline -> daily scores -> alerts and messages -> figures
    all                    features, `run` for every persona, then `evaluate` and `dashboard`
    evaluate               threshold calibration, injected episodes/confounders, ablations, paper figures
    dashboard              one self-contained HTML page (outputs/dashboard.html) from the outputs above
    features | onboard | baseline | download-model   single steps (see --help)

Everything is driven by config/pipeline.yaml (+ the other files in config/).
"""

from __future__ import annotations

import argparse
import logging
from datetime import timedelta
from pathlib import Path

import pandas as pd

from .config import DEFAULT_CONFIG, PipelineConfig, load_config
from .contracts import OnboardingProfile
from .questions import QuestionBank

log = logging.getLogger("pipeline")


# ---------------------------------------------------------------- shared steps

def _outputs(cfg: PipelineConfig) -> Path:
    return cfg.resolve(cfg.data.figures_dir).parent


def _personas() -> list[str]:
    from .onboarding import PERSONA_DIR

    return sorted(p.stem for p in PERSONA_DIR.glob("*.json"))


def step_features(cfg: PipelineConfig, config_path: str, force: bool = False) -> pd.DataFrame:
    """Daily features; rebuilt when missing or older than the raw data or the config."""
    from .features import build_features, load_features, save_features
    from .load import load_raw
    from .plots import plot_feature_overview

    out, raw_path = cfg.resolve(cfg.data.features_path), cfg.resolve(cfg.data.raw_path)
    if not raw_path.exists() and not out.exists():
        raise SystemExit(f"No raw data at {raw_path}. Put the Apple Health CSV there (see README).")
    newest_input = max(p.stat().st_mtime for p in (raw_path, Path(config_path)) if p.exists())
    if not force and out.exists() and out.stat().st_mtime >= newest_input:
        return load_features(out)
    df = build_features(load_raw(cfg.data, raw_path), cfg.features, cfg.data.onboarding_date)
    save_features(df, out)
    fig = plot_feature_overview(df, cfg.resolve(cfg.data.figures_dir) / "features_overview.png")
    valid = {c.removeprefix("valid_"): int(df[c].sum()) for c in df.columns if c.startswith("valid_")}
    log.info("features: %d days (%s to %s), valid days %s -> %s, %s", len(df), df.index.min().date(),
             df.index.max().date(), valid, out, fig.name)
    return df


def step_onboard(cfg: PipelineConfig, bank: QuestionBank, persona: str, scorer=None) -> OnboardingProfile:
    """Score the persona's answers and save the profile as JSON."""
    from .onboarding import build_profile, load_persona
    from .questions import load_hypotheses
    from .scoring import NLIScorer

    scorer = scorer or NLIScorer(bank, load_hypotheses(), cfg.scoring)
    try:
        profile = build_profile(load_persona(persona), bank, scorer, cfg.onboarding)
    except OSError as e:
        raise SystemExit(f"The NLI model is not in the local cache ({e}).\n"
                         "Download it once with: python -m pipeline download-model") from e
    out = _outputs(cfg) / "onboarding" / f"{persona}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(profile.model_dump_json(indent=2), encoding="utf-8")
    return profile


def step_baseline(cfg: PipelineConfig, bank: QuestionBank, df: pd.DataFrame, onb: OnboardingProfile,
                  persona: str) -> None:
    """Baseline history (SR and sensor parts per day) and the lambda / baseline figures."""
    from .baseline import baseline_history, combine, load_population_priors
    from .plots import plot_baseline_example, plot_lambda

    hist = baseline_history(df, onb, bank, cfg, load_population_priors())
    out = _outputs(cfg) / "baseline" / f"{persona}.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    hist.to_parquet(out)
    combined = combine(hist, "blended", cfg.baseline)
    figs = cfg.resolve(cfg.data.figures_dir)
    plot_lambda(combined, persona, figs / f"lambda_{persona}.png",
                ["sleep_onset", "sleep_duration", "steps", "activity_timing"], cfg.baseline.lambda_min)
    plot_baseline_example(df, combined, "sleep_duration", "weekday", persona,
                          figs / f"baseline_sleep_duration_{persona}.png")


# ---------------------------------------------------------------- commands

def cmd_run(config_path: str, persona: str, mode: str = "blended", sensitivity_on: bool = True,
            scorer=None) -> None:
    from .alerts import to_results
    from .baseline import load_population_priors
    from .notify import build_alerts, confirmed_episodes, load_messages, read_alerts, write_alerts
    from .plots import plot_scores
    from .questions import load_bank
    from .replay import replay

    cfg = load_config(config_path)
    bank = load_bank()
    # Ablation runs get their own name so they never overwrite the default run's outputs.
    name = persona if (mode, sensitivity_on) == ("blended", True) else \
        f"{persona}__{mode}{'' if sensitivity_on else '_nosens'}"
    out = _outputs(cfg)

    df = step_features(cfg, config_path)
    onb = step_onboard(cfg, bank, persona, scorer)
    step_baseline(cfg, bank, df, onb, persona)

    alerts_path, feedback_path = out / "alerts.jsonl", out / "feedback.jsonl"
    episodes = confirmed_episodes(read_alerts(alerts_path), feedback_path, name)
    res = replay(df, onb, bank, cfg, load_population_priors(), mode=mode, sensitivity_on=sensitivity_on,
                 episodes=episodes)
    records = build_alerts(name, res.events, onb, load_messages())
    write_alerts(records, alerts_path, name)

    for sub in ("scores", "results"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    res.scored.to_parquet(out / "scores" / f"{name}.parquet")
    results = to_results(res.scored, onb, cfg)
    (out / "results" / f"{name}.jsonl").write_text("\n".join(r.model_dump_json() for r in results) + "\n",
                                                   encoding="utf-8")
    plot_scores(res.scored, name, cfg.alerts.threshold, cfg.resolve(cfg.data.figures_dir) / f"scores_{name}.png")

    n = {s: sum(1 for r in records if r.pattern.startswith(s)) for s in ("mania", "depression")}
    log.info("%s: %d days replayed, %d alerts (%d mania-like, %d depression-like), %d confirmed episodes used",
             name, len(df), len(records), n["mania"], n["depression"], len(episodes))
    log.info("  outputs: %s, results/%s.jsonl, scores/%s.parquet, onboarding/%s.json, figures/*%s*.png",
             alerts_path.name, name, name, persona, persona)


def cmd_evaluate(config_path: str, scorer=None) -> None:
    from .baseline import load_population_priors
    from .evaluate import SETTINGS, Ctx, calibrate, evaluate, setting_name, write_report
    from .plots import (plot_ablation, plot_band, plot_dose_response, plot_operating_curve, plot_report_summary,
                        plot_scores)
    from .questions import load_bank
    from .replay import replay
    from .simulate import inject, shift_to_coverage

    cfg = load_config(config_path)
    bank = load_bank()
    pop = load_population_priors()
    df = step_features(cfg, config_path)
    ctxs = [Ctx(p, step_onboard(cfg, bank, p, scorer), bank, cfg, pop, df) for p in _personas()]

    threshold, calibration = calibrate(ctxs, cfg)
    log.info("calibrated threshold: %s (config: %s)", threshold, cfg.alerts.threshold)
    if threshold != cfg.alerts.threshold:
        raise SystemExit(f"Calibrated threshold {threshold} differs from config ({cfg.alerts.threshold}). "
                         "Set alerts.threshold in config/pipeline.yaml and re-run, so it is frozen before "
                         "episodes are evaluated.")

    results = evaluate(ctxs)
    write_report(results, calibration, threshold, cfg, _outputs(cfg) / "metrics")
    log.info("wrote %s", _outputs(cfg) / "metrics" / "summary.md")

    # Paper figures: one replay per persona with a mania-like episode (day 14, 7 days) and a
    # depression-like episode (day 60, 14 days), moved past data gaps like the trials.
    figs = cfg.resolve(cfg.data.figures_dir)
    onboarding, sim = df.index.min().date(), cfg.simulation
    s1 = shift_to_coverage(df, onboarding + timedelta(days=14), 7, sim)
    s2 = shift_to_coverage(df, onboarding + timedelta(days=60), 14, sim)
    for c in ctxs:
        mod, ep1 = inject(df, "mania", s1, 7, sim, cfg.features)
        mod, ep2 = inject(mod, "depression", s2, 14, sim, cfg.features)
        mod = mod.loc[: pd.Timestamp(onboarding + timedelta(days=110))]
        res = replay(mod, c.onb, bank, cfg, pop)
        eps = [(e.kind, pd.Timestamp(e.start), pd.Timestamp(e.end)) for e in (ep1, ep2)]
        plot_scores(res.scored, c.persona, cfg.alerts.threshold, figs / f"paper_scores_{c.persona}.png", eps)
        feature = "steps" if c.persona == "activity_sensitive" else "sleep_duration"
        plot_band(res.scored, res.sensitivities, feature, c.persona, figs / f"paper_band_{c.persona}.png", eps)
    main_settings = [setting_name(m, s, x) for m, s, x in SETTINGS[:3]] + [setting_name("blended", False)]
    plot_ablation(results["episodes_summary"], main_settings, figs / "paper_ablation.png")
    plot_operating_curve(results["operating_curve"], main_settings, threshold, figs / "paper_operating_curve.png")
    plot_dose_response(results["dose_response"], figs / "paper_dose_response.png")
    plot_report_summary(results["episodes"], results["false_alarms"], figs / "report_results.png", sim.ci_level)
    log.info("wrote paper figures to %s", figs)


def cmd_dashboard(config_path: str, out_path: str | None = None) -> None:
    from .dashboard import build_dashboard

    try:
        path = build_dashboard(load_config(config_path), Path(out_path) if out_path else None)
    except FileNotFoundError as e:
        raise SystemExit(str(e)) from e
    log.info("wrote %s (%.1f MB)", path, path.stat().st_size / 1e6)


def cmd_all(config_path: str) -> None:
    from .questions import load_bank, load_hypotheses
    from .scoring import NLIScorer

    cfg = load_config(config_path)
    step_features(cfg, config_path, force=True)
    scorer = NLIScorer(load_bank(), load_hypotheses(), cfg.scoring)   # load the model once
    for persona in _personas():
        cmd_run(config_path, persona, scorer=scorer)
    cmd_evaluate(config_path, scorer=scorer)
    cmd_dashboard(config_path)


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("pipeline.notify").setLevel(logging.WARNING)   # messages are in alerts.jsonl
    p = argparse.ArgumentParser(prog="pipeline", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", default=str(DEFAULT_CONFIG))
    sub = p.add_subparsers(dest="command", required=True)
    rn = sub.add_parser("run", help="end to end for one persona: features -> onboarding -> baseline -> alerts")
    rn.add_argument("--persona", required=True, choices=_personas())
    rn.add_argument("--mode", default="blended", choices=["blended", "sr_only", "sensor_only"])
    rn.add_argument("--no-sensitivity", action="store_true", help="ablation: equal weights for all features")
    sub.add_parser("all", help="features, run for every persona, then evaluate and build the dashboard")
    sub.add_parser("evaluate", help="calibrate, inject episodes/confounders, metrics, ablations, figures")
    db = sub.add_parser("dashboard", help="build the interactive HTML dashboard from the existing outputs")
    db.add_argument("--out", help="output file (default: outputs/dashboard.html)")
    f = sub.add_parser("features", help="(re)build daily features and the overview plot")
    f.add_argument("--force", action="store_true")
    on = sub.add_parser("onboard", help="score a persona's answers and print the profile")
    on.add_argument("--persona", required=True, choices=_personas())
    bl = sub.add_parser("baseline", help="baseline history and lambda figures for a persona")
    bl.add_argument("--persona", required=True, choices=_personas())
    sub.add_parser("download-model", help="download the NLI model once (scoring itself stays offline)")
    args = p.parse_args(argv)

    if args.command == "run":
        cmd_run(args.config, args.persona, args.mode, not args.no_sensitivity)
    elif args.command == "all":
        cmd_all(args.config)
    elif args.command == "evaluate":
        cmd_evaluate(args.config)
    elif args.command == "dashboard":
        cmd_dashboard(args.config, args.out)
    elif args.command == "features":
        step_features(load_config(args.config), args.config, force=True)
    elif args.command == "onboard":
        from .questions import load_bank

        print(step_onboard(load_config(args.config), load_bank(), args.persona).model_dump_json(indent=2))
    elif args.command == "baseline":
        from .questions import load_bank

        cfg, bank = load_config(args.config), load_bank()
        df = step_features(cfg, args.config)
        step_baseline(cfg, bank, df, step_onboard(cfg, bank, args.persona), args.persona)
    elif args.command == "download-model":
        from .scoring import download_model

        download_model(load_config(args.config).scoring)


if __name__ == "__main__":
    main()
