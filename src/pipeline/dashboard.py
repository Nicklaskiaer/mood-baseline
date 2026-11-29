"""Interactive dashboard: one self-contained HTML file built from the pipeline's outputs.

`build_dashboard` reads what `python -m pipeline all` wrote (scores, alerts, feedback, baseline
history, onboarding profiles, evaluation metrics) and writes outputs/dashboard.html. It shows,
per persona, what the pipeline did and why each alert fired: the score timeline, the message the
person would get next to the features behind it, each feature against its baseline and tolerance
band, how the baseline moved from self-report to sensor data, the sensitivity profile, and the
evaluation results.

The file works offline: data is embedded as JSON, the charts are inline SVG drawn by the script in
dashboard_template.html, and nothing is loaded from the network (project rule: nothing leaves the
machine). Nothing is recomputed here except the sensitivities, which are not stored in a file.
Missing optional inputs (feedback, baseline history, any metrics file) leave their section out.

Wording: "mania-like" / "depression-like" are internal pattern labels for the researcher. The
dashboard describes changes from a personal baseline and is not a diagnostic tool.
"""

from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from .alerts import speed_for
from .baseline import combine, load_population_priors
from .config import PipelineConfig
from .contracts import FEATURE_GROUPS, FEATURES, STATES, OnboardingProfile
from .deviation import in_score, sensitivities
from .notify import STATE_OF
from .onboarding import PERSONA_DIR
from .questions import load_bank

TEMPLATE_PATH = Path(__file__).with_name("dashboard_template.html")
DATA_TOKEN = "__DASHBOARD_DATA__"

# Presentation only: label and how values are formatted (the unit kinds of config/messages.yaml).
FEATURE_INFO: dict[str, tuple[str, str]] = {
    "sleep_duration": ("Sleep duration", "hours"),
    "sleep_onset": ("Sleep onset", "clock_after_18"),
    "wake_time": ("Wake time", "clock_after_00"),
    "night_awakenings": ("Night awakenings", "count"),
    "sleep_variability": ("Sleep timing variability", "minutes"),
    "steps": ("Steps", "steps"),
    "activity_timing": ("Activity timing", "hour"),
    "activity_variability": ("Activity variability", "steps"),
    "distance": ("Distance", "km"),
    "watch_wear_hours": ("Watch wear", "hours"),
    "watch_worn_at_night": ("Watch worn at night", "share"),
}
# Metrics tables shown (per-trial files are left out: the summaries carry the results).
METRIC_FILES = ("calibration", "episodes_summary", "false_alarms", "confounders_summary",
                "operating_curve", "dose_response")
# Free-text answers quoted next to the sensitivity profile: question id -> neutral heading.
QUOTED_ANSWERS = {"early_signs_mania": "Early signs of a high period",
                  "early_signs_depression": "Early signs of a low period",
                  "first_signs": "What changes first"}
SHOWN_SETTINGS = ("onset_speed", "communication_style", "show_data", "follow_up", "wears_watch_daily",
                  "sleeps_with_watch", "carries_phone")
SIG_DIGITS = 4      # significant digits kept for embedded values (file size)


# ---------------------------------------------------------------- JSON helpers

def _num(v, digits: int = SIG_DIGITS) -> float | int | None:
    """Float rounded to `digits` significant digits; None for missing / non-finite."""
    if v is None:
        return None
    v = float(v)
    if not math.isfinite(v):
        return None
    if v == 0:
        return 0
    r = round(v, digits - 1 - math.floor(math.log10(abs(v))))
    return int(r) if r == int(r) else r


def _arr(values, digits: int = SIG_DIGITS) -> list:
    return [_num(v, digits) for v in np.asarray(values, dtype=float)]


def _cell(v):
    """A CSV cell as JSON: NaN -> None, numpy scalars -> Python, floats rounded."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    if isinstance(v, (bool, np.bool_)):
        return bool(v)
    if isinstance(v, (int, np.integer)):
        return int(v)
    if isinstance(v, (float, np.floating)):
        return _num(v)
    return str(v)


def _jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


# ---------------------------------------------------------------- payload

def _personas(out: Path) -> list[str]:
    """Personas as the CLI finds them, kept only if their default run's outputs exist."""
    names = sorted(p.stem for p in PERSONA_DIR.glob("*.json"))
    return [n for n in names if (out / "scores" / f"{n}.parquet").exists()
            and (out / "onboarding" / f"{n}.json").exists()]


def _description(persona: str) -> str:
    try:
        return str(json.loads((PERSONA_DIR / f"{persona}.json").read_text(encoding="utf-8")).get("description", ""))
    except (OSError, ValueError):
        return ""


def _baseline(path: Path, dates: pd.DatetimeIndex, cfg: PipelineConfig) -> dict | None:
    """Lambda per day and the day-0 / latest baseline rows; None without a baseline history."""
    if not path.exists():
        return None
    comb = combine(pd.read_parquet(path), "blended", cfg.baseline)
    lam = comb.pivot(index="date", columns=["feature", "day_type"], values="lam").reindex(dates)
    first, last = comb[comb["date"] == comb["date"].min()], comb[comb["date"] == comb["date"].max()]
    last = last.set_index(["feature", "day_type"])
    rows = []
    for r in first.itertuples():
        end = last.loc[(r.feature, r.day_type)]
        rows.append({
            "feature": r.feature, "day_type": r.day_type, "enabled": bool(r.enabled),
            "sr": _num(r.sr), "sr_sigma": _num(r.sr_sigma), "k": _num(r.k),
            "source_mean": r.source_mean, "source_sigma": r.source_sigma,
            "x_bar": _num(end["x_bar"]), "s": _num(end["s"]), "n_days": int(end["n_days"]),
            "lam": _num(end["lam"], 3), "mu": _num(end["mu"]), "sigma": _num(end["sigma"]),
        })
    return {"lam": {f: {dt: _arr(lam[(f, dt)], 3) for dt in lam[f].columns}
                    for f in FEATURES if f in lam.columns.get_level_values(0)},
            "rows": rows, "as_of": comb["date"].max().date().isoformat()}


def _persona(persona: str, out: Path, cfg: PipelineConfig, bank, pop, alerts: list[dict],
             feedback: dict[str, dict]) -> dict:
    s = pd.read_parquet(out / "scores" / f"{persona}.parquet").sort_index()
    onb = OnboardingProfile.model_validate_json((out / "onboarding" / f"{persona}.json").read_text(encoding="utf-8"))
    features = [f for f in FEATURES if f"x_{f}" in s.columns]
    scored = {f: in_score(f, cfg) for f in features}

    feat = {f: {"x": _arr(s[f"x_{f}"]), "mu": _arr(s[f"mu_{f}"]), "sd": _arr(s[f"sd_{f}"]),
                "z": _arr(s[f"z_{f}"], 3), "on": bool(s[f"on_{f}"].any()), "scored": scored[f]}
            for f in features}
    states = {}
    for st in STATES:
        states[st] = {
            "raw": _arr(s[f"D_{st}"], 3), "smooth": _arr(s[f"D_{st}_smooth"], 3),
            "alert": np.flatnonzero(s[f"alert_{st}"].to_numpy(bool)).tolist(),
            # Days outside the band in the state's direction, as day indices (sparse).
            "exceed": {f: np.flatnonzero(s[f"exceed_{st}_{f}"].to_numpy(bool)).tolist()
                       for f in features if scored[f] and f"exceed_{st}_{f}" in s.columns},
        }

    sens = sensitivities(onb, bank, cfg, pop)
    speed = speed_for(onb, cfg)
    mine = sorted((a for a in alerts if a.get("persona") == persona), key=lambda a: (a["date"], a["pattern"]))
    weekend = pd.Series(s.index.weekday, index=s.index).isin(cfg.features.weekend_days)
    return {
        "name": persona,
        "description": _description(persona),
        "dates": [d.date().isoformat() for d in s.index],
        "weekend": weekend.astype(int).tolist(),
        "tagged": np.flatnonzero(s["tagged"].to_numpy(bool)).tolist() if "tagged" in s.columns else [],
        "features": feat,
        "states": states,
        "alerts": [{"id": a["id"], "date": a["date"], "state": STATE_OF.get(a["pattern"], a["pattern"]),
                    "score": _num(a.get("score")), "message": a.get("message", ""),
                    "top": [{k: (_num(v) if isinstance(v, float) else v) for k, v in c.items()}
                            for c in a.get("top_features", [])],
                    "feedback": feedback.get(a["id"])} for a in mine],
        "sens": {st: {f: {"w": _num(v.w, 3), "s": v.s, "tau": _num(v.tau, 3), "source": v.source,
                          "boosted": v.boosted} for f, v in per.items() if f in feat}
                 for st, per in sens.items()},
        "speed": {"name": onb.settings.onset_speed or cfg.alerts.default_onset_speed,
                  "answered": onb.settings.onset_speed is not None, **speed.model_dump()},
        "settings": {k: getattr(onb.settings, k) for k in SHOWN_SETTINGS},
        "quotes": [{"title": title, "text": onb.texts[q]} for q, title in QUOTED_ANSWERS.items()
                   if onb.texts.get(q)],
        "baseline": _baseline(out / "baseline" / f"{persona}.parquet", s.index, cfg),
    }


def _metrics(mdir: Path) -> dict:
    """Each metrics CSV that exists as {columns, rows}; unknown extra columns are kept."""
    tables = {}
    for name in METRIC_FILES:
        path = mdir / f"{name}.csv"
        if not path.exists():
            continue
        try:
            df = pd.read_csv(path)
        except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError):
            continue   # half-written while the evaluation is running: leave the section out
        tables[name] = {"columns": list(df.columns),
                        "rows": [[_cell(v) for v in row] for row in df.itertuples(index=False, name=None)]}
    summary = mdir / "summary.md"
    return {"tables": tables, "summary": summary.read_text(encoding="utf-8") if summary.exists() else None}


def dashboard_data(cfg: PipelineConfig, out: Path) -> dict:
    """Everything the page shows, as JSON-ready data."""
    personas = _personas(out)
    if not personas:
        raise FileNotFoundError(f"No persona outputs under {out} (scores/ and onboarding/). "
                                "Run `python -m pipeline all` first.")
    bank, pop = load_bank(), load_population_priors()
    alerts = _jsonl(out / "alerts.jsonl")
    feedback = {fb["alert_id"]: {"confirmed": bool(fb["confirmed"]), "replied_on": str(fb["replied_on"])}
                for fb in _jsonl(out / "feedback.jsonl")}          # later lines win, as in notify
    a, d, b = cfg.alerts, cfg.deviation, cfg.baseline
    return {
        "meta": {
            "generated": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "states": list(STATES),
            "features": [{"id": f, "label": FEATURE_INFO.get(f, (f, "count"))[0],
                          "kind": FEATURE_INFO.get(f, (f, "count"))[1], "group": FEATURE_GROUPS[f]}
                         for f in FEATURES],
            "threshold": a.threshold, "suppress_tagged_days": a.suppress_tagged_days,
            "tau_min": d.tau_min, "tau_max": d.tau_max, "first_signs_boost": d.first_signs_boost,
            "adherence_in_score": d.adherence_in_score, "lambda_min": b.lambda_min,
            "target_false_alerts_per_30d": cfg.simulation.target_false_alerts_per_30d,
        },
        "personas": {p: _persona(p, out, cfg, bank, pop, alerts, feedback) for p in personas},
        "metrics": _metrics(out / "metrics"),
    }


# ---------------------------------------------------------------- HTML

def build_dashboard(cfg: PipelineConfig, out_path: Path | None = None) -> Path:
    """Write the dashboard for every persona with outputs; returns the path of the HTML file."""
    out = cfg.resolve(cfg.data.figures_dir).parent
    out_path = Path(out_path) if out_path is not None else out / "dashboard.html"
    data = json.dumps(dashboard_data(cfg, out), ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    # Inside <script type="application/json">: "<" must not be able to close the element.
    html = TEMPLATE_PATH.read_text(encoding="utf-8").replace(DATA_TOKEN, data.replace("<", "\\u003c"))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8")
    return out_path
