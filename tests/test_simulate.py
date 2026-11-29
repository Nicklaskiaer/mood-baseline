"""Episode/confounder injection and evaluation helpers. No model needed."""

from datetime import timedelta

import numpy as np
import pandas as pd
import pytest

from pipeline.baseline import load_population_priors
from pipeline.evaluate import Ctx, calibrate, episode_trials, false_alarm_stats
from pipeline.questions import load_bank
from pipeline.replay import replay
from pipeline.simulate import inject, intensity, sample_event, shift_to_coverage

from test_alerts import sleep_sensitive_onb
from test_baseline import START
from test_deviation import neutral_features


@pytest.fixture(scope="module")
def bank():
    return load_bank()


@pytest.fixture(scope="module")
def pop():
    return load_population_priors()


def test_ramp():
    assert [intensity(d, 2) for d in range(4)] == pytest.approx([1 / 3, 2 / 3, 1, 1])
    assert intensity(0, 0) == 1


def test_inject_mania_changes_valid_days_with_ramp(cfg, bank, pop):
    df = neutral_features(sleep_sensitive_onb(), cfg, bank, pop, n_days=30)
    df.loc[df.index[11], "valid_sleep"] = False
    start = (df.index[10]).date()
    mod, truth = inject(df, "mania", start, 6, cfg.simulation, cfg.features, tagged=True)
    spec = cfg.simulation.events["mania"]
    d = mod["sleep_duration"] - df["sleep_duration"]
    assert d.iloc[10] == pytest.approx(spec.changes["sleep_duration"].add / 3)      # ramp day 1 of 3
    assert d.iloc[11] == 0                                                         # invalid day untouched
    assert d.iloc[12] == pytest.approx(spec.changes["sleep_duration"].add)
    assert (mod["steps"].iloc[12] / df["steps"].iloc[12]) == pytest.approx(spec.changes["steps"].mul)
    assert (d.iloc[:10] == 0).all() and (d.iloc[16:] == 0).all()
    assert (truth.start, truth.end, truth.is_episode) == (start, start + timedelta(days=5), True)
    assert mod["tags"].iloc[10] == ["mania"] and mod["tags"].iloc[16] == []
    assert not mod["sleep_variability"].equals(df["sleep_variability"])           # rolling recomputed
    assert df["sleep_duration"].iloc[12] != mod["sleep_duration"].iloc[12]         # original untouched copy


def test_sampling_is_seeded_and_in_range(cfg):
    a = sample_event("depression", 14, START, cfg.simulation, np.random.default_rng(1))
    b = sample_event("depression", 14, START, cfg.simulation, np.random.default_rng(1))
    assert a == b
    lo, hi = cfg.simulation.events["depression"].duration_days
    assert lo <= a[1] <= hi
    assert abs((a[0] - START).days - 14) <= cfg.simulation.start_jitter_days


def test_shift_past_a_data_gap(cfg, bank, pop):
    df = neutral_features(sleep_sensitive_onb(), cfg, bank, pop, n_days=60)
    df.loc[df.index[20]:df.index[29], "valid_activity"] = False
    s = shift_to_coverage(df, df.index[20].date(), 7, cfg.simulation)
    window = df.loc[pd.Timestamp(s):pd.Timestamp(s + timedelta(days=6))]
    assert (window["valid_sleep"] & window["valid_activity"]).mean() >= cfg.simulation.min_valid_share
    assert s > df.index[20].date()


def test_detection_and_background_flags(cfg, bank, pop):
    cfg = cfg.model_copy(update={"simulation": cfg.simulation.model_copy(update={"repeats": 3})})   # fast
    onb = sleep_sensitive_onb()
    df = neutral_features(onb, cfg, bank, pop, n_days=90)
    c = Ctx("t", onb, bank, cfg, pop, df)
    base = replay(df, onb, bank, cfg, pop).scored
    rows = episode_trials(c, "blended", True, base, "blended")
    mania = [r for r in rows if r["kind"] == "mania" and r["start_day"] == 14]
    assert all(r["detected"] for r in mania)                      # sleep -2 h vs. a flat baseline
    assert all(0 <= r["delay_days"] <= r["duration"] for r in mania)
    assert not any(r["matching_alert_without_injection"] for r in rows)   # nothing on unmodified data


def test_false_alarm_stats_and_calibration(cfg, bank, pop):
    onb = sleep_sensitive_onb()
    df = neutral_features(onb, cfg, bank, pop, n_days=60)
    st = false_alarm_stats(replay(df, onb, bank, cfg, pop).scored)
    assert st["alerts"] == 0 and st["observed_days"] == 60
    chosen, table = calibrate([Ctx("t", onb, bank, cfg, pop, df)], cfg)
    assert chosen == min(cfg.simulation.calibration_grid)        # flat data: lowest threshold already passes
    assert set(table["threshold"]) == set(cfg.simulation.calibration_grid)


# ---------------------------------------------------------------- dose-response scale

def scaled(cfg, bank, pop, kind, scale, n_days=30, tagged=False):
    df = neutral_features(sleep_sensitive_onb(), cfg, bank, pop, n_days=n_days)
    start = df.index[10].date()
    mod, _ = inject(df, kind, start, 8, cfg.simulation, cfg.features, tagged=tagged, scale=scale)
    return df, mod


def test_scale_one_is_the_default(cfg, bank, pop):
    df = neutral_features(sleep_sensitive_onb(), cfg, bank, pop, n_days=30)
    start = df.index[10].date()
    for kind in ("mania", "depression", "travel"):
        a, ta = inject(df, kind, start, 8, cfg.simulation, cfg.features, tagged=True)
        b, tb = inject(df, kind, start, 8, cfg.simulation, cfg.features, tagged=True, scale=1.0)
        pd.testing.assert_frame_equal(a, b)
        assert ta == tb


def test_additive_changes_scale_linearly(cfg, bank, pop):
    add = cfg.simulation.events["mania"].changes["sleep_duration"].add
    deltas = {}
    for scale in (0.5, 1.0, 2.0):
        df, mod = scaled(cfg, bank, pop, "mania", scale)
        deltas[scale] = (mod["sleep_duration"] - df["sleep_duration"]).iloc[10:18]
        assert deltas[scale].iloc[3] == pytest.approx(scale * add)            # past the 2-day ramp
    assert deltas[2.0].to_numpy() == pytest.approx(4 * deltas[0.5].to_numpy())
    assert deltas[1.0].to_numpy() == pytest.approx(2 * deltas[0.5].to_numpy())


def test_multiplicative_changes_follow_the_documented_mapping(cfg, bank, pop):
    f = cfg.simulation.events["mania"].changes["steps"].mul                    # 1.4
    for scale in (0.5, 1.0, 2.0):
        df, mod = scaled(cfg, bank, pop, "mania", scale)
        assert (mod["steps"].iloc[13] / df["steps"].iloc[13]) == pytest.approx(1 + scale * (f - 1))
    # The ramp multiplies the scale too: day 1 of 3 at scale 2 is 2/3 of the full change x 2.
    df, mod = scaled(cfg, bank, pop, "mania", 2.0)
    assert (mod["steps"].iloc[10] / df["steps"].iloc[10]) == pytest.approx(1 + 2 * (f - 1) / 3)


def test_scaled_changes_are_floored_at_zero(cfg, bank, pop):
    g = cfg.simulation.events["depression"].changes["steps"].mul               # 0.5
    df, mod = scaled(cfg, bank, pop, "depression", 3.0, n_days=40)
    assert 1 + 3 * (g - 1) < 0                                                 # factor would be negative
    assert mod["steps"].iloc[14] == 0 and (mod["steps"] >= 0).all()
    df, mod = scaled(cfg, bank, pop, "mania", 10.0)
    assert (mod["sleep_duration"] >= 0).all() and mod["sleep_duration"].iloc[14] == 0   # 7 h - 20 h
    df, mod = scaled(cfg, bank, pop, "depression", 0.0)
    for col in ("sleep_duration", "sleep_onset", "wake_time", "steps", "distance"):
        pd.testing.assert_series_equal(mod[col], df[col])                      # scale 0: nothing changes
