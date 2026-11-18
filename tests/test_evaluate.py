"""Evaluation statistics and the parallel run. No model and no real data needed."""

from math import sqrt
from statistics import NormalDist

import numpy as np
import pandas as pd
import pytest

from pipeline.baseline import load_population_priors
from pipeline.evaluate import (
    Ctx,
    calibrate,
    calibration_stability,
    evaluate,
    mcnemar_exact,
    wilson,
)
from pipeline.questions import load_bank

from test_alerts import sleep_sensitive_onb
from test_deviation import neutral_features


@pytest.fixture(scope="module")
def bank():
    return load_bank()


@pytest.fixture(scope="module")
def pop():
    return load_population_priors()


# ---------------------------------------------------------------- Wilson interval

def test_wilson_against_hand_computed_values():
    z = 1.959964                                         # 95 %
    lo, hi = wilson(8, 10, 0.95)
    assert (lo, hi) == pytest.approx((0.4902, 0.9433), abs=1e-4)
    lo, hi = wilson(0, 10, 0.95)                         # 0/n: lower bound 0, upper z^2 / (n + z^2)
    assert lo == pytest.approx(0, abs=1e-12) and hi == pytest.approx(z * z / (10 + z * z), abs=1e-6)
    assert hi == pytest.approx(0.2775, abs=1e-4)
    lo, hi = wilson(10, 10, 0.95)                        # n/n: mirror image
    assert hi == pytest.approx(1, abs=1e-12) and lo == pytest.approx(10 / (10 + z * z), abs=1e-6)
    lo, hi = wilson(1, 1, 0.95)
    assert (lo, hi) == pytest.approx((0.2065, 1.0), abs=1e-4)
    lo, hi = wilson(50, 100, 0.95)
    assert (lo, hi) == pytest.approx((0.4038, 0.5962), abs=1e-4)


def test_wilson_level_and_edge_cases():
    assert all(np.isnan(v) for v in wilson(0, 0, 0.95))
    w90, w95, w99 = (wilson(15, 30, lvl) for lvl in (0.90, 0.95, 0.99))
    assert w99[0] < w95[0] < w90[0] < 0.5 < w90[1] < w95[1] < w99[1]
    z = NormalDist().inv_cdf(0.975)
    lo, hi = wilson(15, 30, 0.95)
    assert (lo + hi) / 2 == pytest.approx((0.5 + z * z / 60) / (1 + z * z / 30))
    for k in range(0, 21):                               # always inside [0, 1] and contains the estimate
        lo, hi = wilson(k, 20, 0.95)
        assert 0 <= lo <= k / 20 <= hi <= 1


def test_mcnemar_exact():
    assert mcnemar_exact(0, 0) == 1.0
    assert mcnemar_exact(5, 5) == 1.0
    assert mcnemar_exact(0, 5) == pytest.approx(2 / 32)
    assert mcnemar_exact(2, 8) == mcnemar_exact(8, 2) == pytest.approx(2 * sum(sqrt(1) * c for c in (1, 10, 45)) / 1024)


# ---------------------------------------------------------------- calibration stability

def test_calibration_stability_applies_the_rule_to_each_part():
    cfg_like = type("C", (), {"simulation": type("S", (), {"target_false_alerts_per_30d": 1.0,
                                                           "calibration_grid": [0.1, 0.2, 0.5]})})()
    rows = []
    for part, per30 in (("all", [3.0, 0.5, 0.0]), ("early", [5.0, 2.0, 0.0]), ("late", [0.5, 0.0, 0.0])):
        for t, v in zip((0.1, 0.2, 0.5), per30):
            rows.append({"persona": "p", "threshold": t, "part": part, "per30_observed": v, "observed_days": 100})
    out = calibration_stability(pd.DataFrame(rows), cfg_like).set_index("calibrated_on")
    assert out["threshold"].to_dict() == {"all": 0.2, "early": 0.5, "late": 0.1}
    assert out.loc["early", "worst_per30_held_out"] == 0.0 and out.loc["late", "worst_per30_held_out"] == 5.0
    assert np.isnan(out.loc["all", "worst_per30_held_out"])


def test_calibrate_splits_at_the_split_day(cfg, bank, pop):
    onb = sleep_sensitive_onb()
    df = neutral_features(onb, cfg, bank, pop, n_days=60)
    sim = cfg.simulation.model_copy(update={"calibration_split_day": 20, "calibration_grid": [0.15, 0.5]})
    c = cfg.model_copy(update={"simulation": sim})
    _, table = calibrate([Ctx("t", onb, bank, c, pop, df)], c)
    days = table[table["threshold"] == 0.15].set_index("part")["calendar_days"].to_dict()
    assert days == {"all": 60, "early": 20, "late": 40}


# ---------------------------------------------------------------- parallel == serial

def test_serial_and_parallel_runs_give_identical_tables(cfg, bank, pop):
    onb = sleep_sensitive_onb()
    df = neutral_features(onb, cfg, bank, pop, n_days=45)
    df.loc[df.index[25:29], "steps"] *= 0.2                       # something for the scores to do
    sim = cfg.simulation.model_copy(update={
        "repeats": 1, "start_days": [14], "confounder_start_days": [14], "post_days": 5,
        "calibration_grid": [0.15, 0.5], "magnitude_scales": [0.5, 1.0], "calibration_split_day": 20})
    settings = [("blended", True, False), ("sr_only", True, False)]

    def run(workers):
        c = cfg.model_copy(update={"simulation": sim.model_copy(update={"workers": workers})})
        ctxs = [Ctx("a", onb, bank, c, pop, df), Ctx("b", onb, bank, c, pop, df.iloc[:40])]
        return evaluate(ctxs, settings)

    serial, parallel = run(1), run(2)
    assert serial.keys() == parallel.keys() and {"operating_curve", "dose_response"} <= serial.keys()
    for name in serial:
        pd.testing.assert_frame_equal(serial[name], parallel[name], obj=name)
    ep = serial["episodes"]
    assert list(ep["persona"].unique()) == ["a", "b"]             # job order kept
    dose = serial["dose_response"]
    assert set(dose["scale"]) == {0.5, 1.0}
    # The operating curve at the configured threshold is the main run's detection rate.
    oc = serial["operating_curve"]
    at = oc[(oc["setting"] == "blended") & (oc["threshold"] == cfg.alerts.threshold)].set_index("persona")["detection_rate"]
    main = ep[ep["setting"] == "blended"].groupby("persona")["detected"].mean()
    assert at.to_dict() == pytest.approx(main.to_dict())
