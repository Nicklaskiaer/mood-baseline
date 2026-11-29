"""Dashboard: one self-contained HTML file, built from small synthetic outputs (no real data)."""

import json
import re
from datetime import date

import numpy as np
import pandas as pd
import pytest

from pipeline import dashboard
from pipeline.baseline import baseline_history, load_population_priors
from pipeline.config import PipelineConfig
from pipeline.contracts import FEATURES, AlertRecord, Contribution
from pipeline.dashboard import build_dashboard, dashboard_data
from pipeline.notify import record_feedback, write_alerts
from pipeline.questions import load_bank
from pipeline.replay import replay

from test_baseline import features, onboarding

PERSONAS = ("alpha", "beta")
N_DAYS = 45
MESSAGE = 'Your routine changed: "slept less" & <b>woke early</b>.\nDoes this match?'   # shown verbatim


@pytest.fixture(scope="module")
def world(tmp_path_factory, cfg: PipelineConfig):
    """outputs/ for two personas: replayed scores (with a data gap), baseline history, onboarding, alerts."""
    root = tmp_path_factory.mktemp("dash")
    out = root / "outputs"
    for sub in ("scores", "baseline", "onboarding"):
        (out / sub).mkdir(parents=True)
    bank, pop = load_bank(), load_population_priors()
    sleep = np.where(np.arange(N_DAYS) >= 25, 3.5, 7.0)
    valid = np.ones(N_DAYS, bool)
    valid[8:13] = False                                     # a gap of invalid days
    df = features(N_DAYS, sleep=sleep, valid=valid)
    df.loc[~valid, list(FEATURES)] = np.nan
    persona_dir = root / "personas"
    persona_dir.mkdir()
    alerts = []
    for name in PERSONAS:
        onb = onboarding(communication_style="direct").model_copy(update={"persona": name})
        res = replay(df, onb, bank, cfg, pop)
        res.scored.to_parquet(out / "scores" / f"{name}.parquet")
        baseline_history(df, onb, bank, cfg, pop).to_parquet(out / "baseline" / f"{name}.parquet")
        (out / "onboarding" / f"{name}.json").write_text(onb.model_dump_json(), encoding="utf-8")
        (persona_dir / f"{name}.json").write_text(json.dumps({"description": f"Synthetic {name}."}), encoding="utf-8")
        alerts.append(AlertRecord(
            id=f"{name}-mania_like-2023-06-05", persona=name, date=date(2023, 6, 5), pattern="mania_like", score=0.3,
            top_features=[Contribution(feature="sleep_duration", z=-2.0, direction=-1, contribution=0.4, diff=-3.0,
                                       mu=7.0, days_exceeding=3, window_days=7)], message=MESSAGE))
    write_alerts(alerts, out / "alerts.jsonl", "alpha")
    write_alerts(alerts[1:], out / "alerts.jsonl", "beta")
    # An ablation run next to the default one must not show up as a persona.
    (out / "scores" / "alpha__sr_only.parquet").write_bytes((out / "scores" / "alpha.parquet").read_bytes())
    return root, out


@pytest.fixture
def env(world, cfg, monkeypatch):
    root, out = world
    monkeypatch.setattr(dashboard, "PERSONA_DIR", root / "personas")
    cfg2 = cfg.model_copy(update={"data": cfg.data.model_copy(update={"figures_dir": out / "figures"})})
    return cfg2, out


def embedded(html: str) -> dict:
    m = re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S)
    assert m, "no embedded data block"
    return json.loads(m.group(1))


def test_builds_one_file_with_personas_and_alerts(env):
    cfg, out = env
    path = build_dashboard(cfg)
    assert path == out / "dashboard.html" and path.stat().st_size > 10_000
    data = embedded(path.read_text(encoding="utf-8"))
    assert list(data["personas"]) == list(PERSONAS)                # no "alpha__sr_only"
    a = data["personas"]["alpha"]
    assert len(a["dates"]) == N_DAYS and a["dates"][0] == "2023-05-08"
    assert [x["id"] for x in a["alerts"]] == ["alpha-mania_like-2023-06-05"]
    assert a["alerts"][0]["state"] == "mania" and a["alerts"][0]["message"] == MESSAGE   # verbatim
    assert a["alerts"][0]["feedback"] is None
    assert data["meta"]["threshold"] == cfg.alerts.threshold
    for st in ("mania", "depression"):
        assert len(a["states"][st]["smooth"]) == N_DAYS
    assert set(a["sens"]) == {"mania", "depression"} and a["baseline"]["rows"]
    assert data["metrics"]["tables"] == {}                          # no metrics dir


def test_gaps_stay_null_never_interpolated(env):
    cfg, _ = env
    a = dashboard_data(cfg, env[1])["personas"]["alpha"]
    assert all(a["features"]["sleep_duration"]["x"][i] is None for i in range(8, 13))
    assert all(a["states"]["mania"]["smooth"][i] is None for i in range(8, 13))


def test_self_contained_no_network_references(env):
    html = build_dashboard(env[0]).read_text(encoding="utf-8")
    assert not re.search(r"https?://", html, re.I)
    assert not re.search(r"<(link|iframe|img)\b", html, re.I)
    assert not re.search(r"<script[^>]+\bsrc=", html, re.I)
    assert not re.search(r"@import|url\((?!#)", html, re.I)
    assert "__DASHBOARD_DATA__" not in html
    assert "not a diagnostic tool" in html.lower()


def test_markup_in_text_cannot_break_out_of_the_data_block(env):
    html = build_dashboard(env[0]).read_text(encoding="utf-8")
    block = re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S).group(1)
    assert "<b>" not in block and "</script" not in block
    assert embedded(html)["personas"]["alpha"]["alerts"][0]["message"] == MESSAGE


def test_feedback_is_attached_and_the_last_reply_wins(env):
    cfg, out = env
    fb = out / "feedback.jsonl"
    try:
        record_feedback(fb, "alpha-mania_like-2023-06-05", False, date(2023, 6, 6))
        record_feedback(fb, "alpha-mania_like-2023-06-05", True, date(2023, 6, 7))
        data = embedded(build_dashboard(cfg).read_text(encoding="utf-8"))
    finally:
        fb.unlink(missing_ok=True)
    assert data["personas"]["alpha"]["alerts"][0]["feedback"] == {"confirmed": True, "replied_on": "2023-06-07"}
    assert data["personas"]["beta"]["alerts"][0]["feedback"] is None


def test_optional_inputs_missing_do_not_break(env):
    cfg, out = env
    (out / "baseline" / "beta.parquet").rename(out / "baseline" / "beta.bak")
    try:
        data = embedded(build_dashboard(cfg, out / "x" / "d.html").read_text(encoding="utf-8"))
    finally:
        (out / "baseline" / "beta.bak").rename(out / "baseline" / "beta.parquet")
    assert data["personas"]["beta"]["baseline"] is None and data["personas"]["alpha"]["baseline"]


def test_metrics_tables_tolerate_extra_columns_and_unreadable_files(env):
    cfg, out = env
    m = out / "metrics"
    m.mkdir(exist_ok=True)
    try:
        pd.DataFrame({"persona": ["alpha"], "setting": ["blended"], "kind": ["mania"], "start_day": [14], "trials": [5],
                      "detection_rate": [0.8], "det_lo": [0.4], "det_hi": [0.97], "new_column": ["x"]}
                     ).to_csv(m / "episodes_summary.csv", index=False)
        pd.DataFrame({"persona": ["alpha"], "threshold": [0.15], "per30_observed": [0.5], "part": ["all"]}
                     ).to_csv(m / "calibration.csv", index=False)
        pd.DataFrame({"setting": ["blended"] * 2, "persona": ["alpha"] * 2, "threshold": [0.1, 0.2],
                      "detection_rate": [0.9, 0.7], "false_alerts_per30": [2.0, 0.5]}).to_csv(m / "operating_curve.csv", index=False)
        pd.DataFrame({"persona": ["alpha"], "kind": ["mania"], "scale": [1.0], "start_day": [14], "trials": [5],
                      "detection_rate": [0.6], "det_lo": [0.2], "det_hi": [0.9]}).to_csv(m / "dose_response.csv", index=False)
        (m / "false_alarms.csv").write_text("", encoding="utf-8")            # half-written by a running evaluation
        (m / "summary.md").write_text("# Summary\n", encoding="utf-8")
        data = embedded(build_dashboard(cfg).read_text(encoding="utf-8"))
    finally:
        for f in m.iterdir():
            f.unlink()
        m.rmdir()
    t = data["metrics"]["tables"]
    assert set(t) == {"episodes_summary", "calibration", "operating_curve", "dose_response"}
    assert "new_column" in t["episodes_summary"]["columns"] and "det_lo" in t["episodes_summary"]["columns"]
    assert data["metrics"]["summary"] == "# Summary\n"


def test_no_persona_outputs_is_a_clear_error(env, tmp_path):
    cfg, _ = env
    empty = cfg.model_copy(update={"data": cfg.data.model_copy(update={"figures_dir": tmp_path / "outputs" / "figures"})})
    with pytest.raises(FileNotFoundError, match="pipeline all"):
        build_dashboard(empty)


def test_embedded_values_are_rounded_and_finite(env):
    html = build_dashboard(env[0]).read_text(encoding="utf-8")
    assert not re.search(r"NaN|Infinity", embedded_raw(html))
    assert not re.search(r"\d\.\d{7,}", embedded_raw(html))


def embedded_raw(html: str) -> str:
    return re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S).group(1)
