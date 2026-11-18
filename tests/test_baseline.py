"""Baseline: self-report part, day weights, sensor part, blending and modes. No model needed."""

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from pipeline.baseline import (
    baseline_history,
    combine,
    day_weights,
    load_population_priors,
    profile_at,
    self_report_parts,
    sensor_part,
    weighted_median,
)
from pipeline.contracts import FEATURES, GROUPS, OnboardingProfile, OnboardingSettings, PriorValue
from pipeline.questions import load_bank

START = date(2023, 5, 8)   # Monday


@pytest.fixture(scope="module")
def bank():
    return load_bank()


@pytest.fixture(scope="module")
def pop():
    return load_population_priors()


def onboarding(priors=(), **settings) -> OnboardingProfile:
    return OnboardingProfile(
        persona="test", priors=list(priors), sensitivities={"mania": {}, "depression": {}},
        first_signs={"mania": [], "depression": []}, sd_widen_counts=settings.pop("widen", {}),
        settings=OnboardingSettings(**settings), texts={}, confidences={},
    )


def prior(feature, param, value, qid, c=1.0):
    return PriorValue(feature=feature, param=param, value=value, confidence=c, question_id=qid)


SLEEP_ANSWER = [prior("sleep_duration", "mean", 7.0, "typical_sleep_duration"),
                prior("sleep_duration", "sd", 0.75, "sleep_variation")]


def features(n_days: int, sleep=7.0, valid=True, start=START) -> pd.DataFrame:
    days = pd.date_range(start, periods=n_days, freq="D", name="date").as_unit("ns")
    df = pd.DataFrame(index=days)
    df["day_type"] = np.where(days.weekday >= 5, "weekend", "weekday")
    for f in FEATURES:
        df[f] = 1.0
    df["sleep_duration"] = sleep if np.isscalar(sleep) else list(sleep)
    for g in GROUPS:
        df[f"valid_{g}"] = valid if np.isscalar(valid) else list(valid)
    return df


def hist_for(df, onb, cfg, bank, pop, **kw):
    return baseline_history(df, onb, bank, cfg, pop, **kw)


def row(h, day, feature="sleep_duration", day_type="weekday"):
    r = h[(h["date"] == pd.Timestamp(day)) & (h["feature"] == feature) & (h["day_type"] == day_type)]
    assert len(r) == 1
    return r.iloc[0]


# ---------------------------------------------------------------- lambda

def _synthetic(k, n_eff):
    return pd.DataFrame({"k": [k], "n_eff": [n_eff], "sr": [7.0], "sr_sigma": [1.0],
                         "x_bar": [6.0 if n_eff else np.nan], "s": [0.5 if n_eff else np.nan],
                         "n_days": [int(n_eff)]})


def test_lambda_is_one_at_zero_half_at_k_and_floored(cfg):
    b = cfg.baseline
    assert combine(_synthetic(7, 0), "blended", b)["lam"].iloc[0] == 1.0
    assert combine(_synthetic(7, 7), "blended", b)["lam"].iloc[0] == pytest.approx(0.5)
    assert combine(_synthetic(7, 10_000), "blended", b)["lam"].iloc[0] == b.lambda_min
    no_floor = b.model_copy(update={"lambda_min": 0.0})
    assert combine(_synthetic(7, 10_000), "blended", no_floor)["lam"].iloc[0] < 0.001


def test_blend_formulas(cfg):
    c = combine(_synthetic(7, 7), "blended", cfg.baseline).iloc[0]
    assert c["mu"] == pytest.approx(0.5 * 7 + 0.5 * 6)
    assert c["sigma"] == pytest.approx(np.sqrt(0.5 * 1.0 + 0.5 * 0.25))
    assert c["sigma_eff"] == pytest.approx(c["sigma"] * np.sqrt(1 + 1 / 14))
    off = cfg.baseline.model_copy(update={"include_mean_uncertainty": False})
    assert combine(_synthetic(7, 7), "blended", off).iloc[0]["sigma_eff"] == pytest.approx(c["sigma"])


# ---------------------------------------------------------------- day 0 and self-report part

def test_day0_profile_is_onboarding_exactly(cfg, bank, pop):
    h = hist_for(features(10), onboarding(SLEEP_ANSWER), cfg, bank, pop)
    p = profile_at(h, START, "sleep_duration", "weekday", "blended", cfg.baseline)
    assert (p.lam, p.mu, p.sigma) == (1.0, 7.0, 0.75)
    assert p.sensor.n_eff == 0 and p.sensor.x_bar is None
    assert p.self_report.k == pytest.approx(7 * 1.0 * 1.0)      # k_base * r(S) * c
    assert p.sigma_eff == pytest.approx(0.75 * np.sqrt(1 + 1 / 7))
    # Every feature has a day-0 baseline, from an answer or the population.
    day0 = combine(h[h["date"] == pd.Timestamp(START)], "blended", cfg.baseline)
    assert day0["mu"].notna().all() and (day0["lam"] == 1).all()
    assert len(day0) == 2 * len(FEATURES)


def test_population_fallback_when_missing_or_low_confidence(cfg, bank, pop):
    low_c = [prior("sleep_duration", "mean", 4.0, "typical_sleep_duration", c=0.1)]
    for onb in (onboarding(age=24), onboarding(low_c, age=24)):
        sr = self_report_parts(onb, bank, cfg, pop)[("sleep_duration", "weekday")]
        assert sr.source_mean == "population"
        assert sr.sr == pop.features["sleep_duration"].by_age["young"]
        assert sr.k == pytest.approx(cfg.baseline.k_base_for("sleep_duration") * cfg.baseline.population_reliability)
    # No age -> default age group.
    sr = self_report_parts(onboarding(), bank, cfg, pop)[("sleep_duration", "weekday")]
    assert sr.sr == pop.features["sleep_duration"].mean


def test_k_uses_reliability_confidence_and_wear(cfg, bank, pop):
    p = [prior("sleep_variability", "mean", 60, "sleep_variation", c=0.8)]   # S+F -> r = 0.9
    sr = self_report_parts(onboarding(p), bank, cfg, pop)[("sleep_variability", "weekday")]
    assert sr.k == pytest.approx(5 * 0.9 * 0.8)
    rare = self_report_parts(onboarding(p, wears_watch_daily="sometimes"), bank, cfg, pop)
    assert rare[("sleep_variability", "weekday")].k == pytest.approx(5 * 0.9 * 0.8 * 1.5)


def test_weekend_gap_and_substance_widening(cfg, bank, pop):
    gap = prior("sleep_duration", "weekend_gap", 1.2, "weekday_weekend", c=0.9)
    sr = self_report_parts(onboarding([*SLEEP_ANSWER, gap], widen={"sleep_duration": 1}), bank, cfg, pop)
    assert sr[("sleep_duration", "weekend")].sr == pytest.approx(8.2)
    assert sr[("sleep_duration", "weekday")].sr_sigma == pytest.approx(0.75 * 1.25)
    capped = self_report_parts(onboarding(SLEEP_ANSWER, widen={"sleep_duration": 3}), bank, cfg, pop)
    assert capped[("sleep_duration", "weekday")].sr_sigma == pytest.approx(0.75 * 1.5)
    # Unanswered weekend question -> population gap.
    no_gap = self_report_parts(onboarding(SLEEP_ANSWER), bank, cfg, pop)
    assert no_gap[("sleep_duration", "weekend")].sr == pytest.approx(7.0 + pop.features["sleep_duration"].weekend_gap)


# ---------------------------------------------------------------- day weights and sensor part

def test_day_weights(cfg):
    df = features(40)
    df["tags"] = [["exam"] if i == 30 else [] for i in range(40)]
    df.loc[df.index[35], "valid_sleep"] = False
    onb = onboarding(mood_state="low", treatment_recent_change=True)
    w = day_weights(df, onb, cfg.baseline, episode_dates={(START + timedelta(days=33))})
    b = cfg.baseline
    assert w["v_sleep"].iloc[0] == pytest.approx(b.weight_reported_episode * b.weight_treatment_settling)
    assert w["v_sleep"].iloc[20] == pytest.approx(b.weight_treatment_settling)           # day 20: settling only
    assert w["v_sleep"].iloc[30] == pytest.approx(b.weight_confounder)                   # tagged
    assert w["v_sleep"].iloc[33] == pytest.approx(b.weight_reported_episode)             # confirmed episode
    assert w["v_sleep"].iloc[35] == 0 and w["v_activity"].iloc[35] == 1                  # invalid sleep only
    assert w["v_sleep"].iloc[39] == 1


def test_weighted_median_and_robust_spread(cfg):
    assert weighted_median(np.array([1.0, 2, 3, 100]), np.array([1.0, 1, 1, 0.1])) == 2
    x = np.array([5.0, 6, 7, 8, 9, 30])
    sp = sensor_part(x, np.ones(6), cfg.baseline)
    # Weighted median = first value past half the weight (lower middle for even n); outlier barely matters.
    assert sp.x_bar == 7 and sp.s == pytest.approx(1.4826 * 1.0)
    few = sensor_part(x[:3], np.ones(3), cfg.baseline)
    assert few.s is None                                              # below min_days_for_spread
    binary = sensor_part(np.array([1.0] * 9 + [0.0]), np.ones(10), cfg.baseline)
    assert binary.s == pytest.approx(0.3)                             # MAD = 0 -> weighted SD


# ---------------------------------------------------------------- replay properties

def test_invalid_days_do_not_change_the_baseline(cfg, bank, pop):
    valid = [True] * 20
    valid[5] = False
    a = features(20, sleep=[7.0] * 20, valid=valid)
    b = a.copy()
    b.loc[b.index[5], "sleep_duration"] = 20.0            # extreme value on the invalid day
    ha, hb = (hist_for(x, onboarding(SLEEP_ANSWER), cfg, bank, pop) for x in (a, b))
    pd.testing.assert_frame_equal(ha, hb)
    r5, r6 = row(ha, START + timedelta(days=5)), row(ha, START + timedelta(days=6))
    assert r5["n_eff"] == r6["n_eff"]


def test_no_look_ahead(cfg, bank, pop):
    a = features(30)
    b = a.copy()
    b.loc[b.index[15]:, "sleep_duration"] = 3.0           # change day 15 onwards
    ha, hb = (hist_for(x, onboarding(SLEEP_ANSWER), cfg, bank, pop) for x in (a, b))
    cutoff = pd.Timestamp(START + timedelta(days=15))
    pd.testing.assert_frame_equal(ha[ha["date"] <= cutoff].reset_index(drop=True),
                                  hb[hb["date"] <= cutoff].reset_index(drop=True))
    assert not ha[ha["date"] > cutoff].equals(hb[hb["date"] > cutoff])


def test_weekday_and_weekend_count_separately(cfg, bank, pop):
    h = hist_for(features(14), onboarding(SLEEP_ANSWER), cfg, bank, pop)
    end = START + timedelta(days=14 - 1)
    assert row(h, end, day_type="weekday")["n_eff"] == 10     # 13 earlier days from a Monday: 10 weekdays ...
    assert row(h, end, day_type="weekend")["n_eff"] == 3      # ... and 3 weekend days


def test_baseline_moves_from_self_report_to_sensor(cfg, bank, pop):
    h = combine(hist_for(features(120, sleep=5.0), onboarding(SLEEP_ANSWER), cfg, bank, pop),
                "blended", cfg.baseline)
    wk = h[(h["feature"] == "sleep_duration") & (h["day_type"] == "weekday")].reset_index(drop=True)
    assert wk["mu"].iloc[0] == 7.0
    assert wk["lam"].is_monotonic_decreasing
    assert wk["mu"].iloc[-1] == pytest.approx(cfg.baseline.lambda_min * 7 + (1 - cfg.baseline.lambda_min) * 5)


def test_modes(cfg, bank, pop):
    h = hist_for(features(30), onboarding(SLEEP_ANSWER), cfg, bank, pop)
    sr_only = combine(h, "sr_only", cfg.baseline)
    assert (sr_only["lam"] == 1).all() and (sr_only["mu"] == sr_only["sr"]).all()
    sensor = combine(h, "sensor_only", cfg.baseline)
    warm = cfg.baseline.sensor_only_warmup_days
    s = sensor[(sensor["feature"] == "sleep_duration") & (sensor["day_type"] == "weekday")]
    assert s.loc[s["n_days"] < warm, "mu"].isna().all()
    assert (s.loc[s["n_days"] >= warm, "lam"] == 0).all()


def test_phone_features_gated_by_carrying_answer(cfg, bank, pop):
    h = hist_for(features(3), onboarding(carries_phone="never"), cfg, bank, pop)
    assert not h.loc[h["feature"] == "distance", "enabled"].any()
    assert h.loc[h["feature"] == "steps", "enabled"].all()


# ---------------------------------------------------------------- delayed baseline

def with_delay(cfg, days):
    return cfg.model_copy(update={"baseline": cfg.baseline.model_copy(update={"delay_days": days})})


def test_delay_zero_uses_every_earlier_day(cfg, bank, pop):
    h = hist_for(features(5), onboarding(SLEEP_ANSWER), with_delay(cfg, 0), bank, pop)
    assert [row(h, START + timedelta(days=i))["n_days"] for i in range(5)] == [0, 1, 2, 3, 4]


def test_delayed_baseline_ignores_the_last_delay_days(cfg, bank, pop):
    delay = 7
    c = with_delay(cfg, delay)
    a = features(40)
    b = a.copy()
    b.loc[b.index[20]:, "sleep_duration"] = 3.0           # a change from day 20 onwards
    ha, hb = (hist_for(x, onboarding(SLEEP_ANSWER), c, bank, pop) for x in (a, b))
    # Day 20 + delay still has the pre-change baseline; the next day sees day 20.
    last_unchanged = pd.Timestamp(START + timedelta(days=20 + delay))
    pd.testing.assert_frame_equal(ha[ha["date"] <= last_unchanged].reset_index(drop=True),
                                  hb[hb["date"] <= last_unchanged].reset_index(drop=True))
    first_changed = last_unchanged + pd.Timedelta(days=1)
    assert not ha[ha["date"] == first_changed].equals(hb[hb["date"] == first_changed])


def test_delayed_baseline_counts_fewer_days(cfg, bank, pop):
    df = features(30)
    onb = onboarding(SLEEP_ANSWER)
    h0, h7 = (hist_for(df, onb, with_delay(cfg, d), bank, pop) for d in (0, 7))
    day = START + timedelta(days=29)
    n0 = row(h0, day)["n_days"] + row(h0, day, day_type="weekend")["n_days"]
    n7 = row(h7, day)["n_days"] + row(h7, day, day_type="weekend")["n_days"]
    assert (n0, n7) == (29, 22)
    assert row(h7, START + timedelta(days=7))["n_days"] == 0   # day 7 still pure self-report
    assert row(h7, START + timedelta(days=8))["n_days"] == 1


# ---------------------------------------------------------------- rolling window

def with_window(cfg, window, delay=0):
    return cfg.model_copy(update={"baseline": cfg.baseline.model_copy(
        update={"window_days": window, "delay_days": delay})})


def day_rows(h, i, feature="sleep_duration"):
    return h[(h["date"] == pd.Timestamp(START + timedelta(days=i))) & (h["feature"] == feature)]


def test_window_off_is_the_previous_behaviour(cfg, bank, pop):
    assert cfg.baseline.window_days == 0                  # off by default
    df = features(40, sleep=[5.0 + (i * 7) % 5 for i in range(40)])
    onb = onboarding(SLEEP_ANSWER)
    pd.testing.assert_frame_equal(hist_for(df, onb, cfg, bank, pop),
                                  hist_for(df, onb, with_window(cfg, 10_000), bank, pop))   # a window longer than the data
    h = hist_for(df, onb, cfg, bank, pop)
    assert [row(h, START + timedelta(days=i))["n_days"] for i in range(5)] == [0, 1, 2, 3, 4]


def test_window_keeps_exactly_the_last_window_days(cfg, bank, pop):
    w = 10
    sleep = [4.0 + 0.1 * i for i in range(40)]             # a ramp, so the median shows which days are in
    df = features(40, sleep=sleep)
    h = hist_for(df, onboarding(SLEEP_ANSWER), with_window(cfg, w), bank, pop)
    for i in range(1, 40):
        for dt in ("weekday", "weekend"):
            inside = [sleep[e] for e in range(max(0, i - w), i) if df["day_type"].iloc[e] == dt]
            r = row(h, START + timedelta(days=i), day_type=dt)
            assert r["n_days"] == len(inside)
            if inside:
                assert r["x_bar"] == pytest.approx(np.sort(inside)[(len(inside) - 1) // 2])   # lower median


def test_day_leaves_the_window_but_not_before(cfg, bank, pop):
    w = 10
    a = features(40, sleep=[4.0 + 0.1 * i for i in range(40)])
    b = a.copy()
    b.loc[b.index[2], "sleep_duration"] = 50.0             # a Wednesday
    onb, c = onboarding(SLEEP_ANSWER), with_window(cfg, w)
    ha, hb = (hist_for(x, onb, c, bank, pop) for x in (a, b))
    # Day 2 is in the window of days 3 .. 2 + w and gone from day 3 + w on.
    assert not day_rows(ha, 2 + w).equals(day_rows(hb, 2 + w))
    pd.testing.assert_frame_equal(ha[ha["date"] >= pd.Timestamp(START + timedelta(days=3 + w))].reset_index(drop=True),
                                  hb[hb["date"] >= pd.Timestamp(START + timedelta(days=3 + w))].reset_index(drop=True))
    # Without a window the day stays for good.
    na, nb = (hist_for(x, onb, cfg, bank, pop) for x in (a, b))
    assert not day_rows(na, 39).equals(day_rows(nb, 39))


def test_window_and_delay_combine(cfg, bank, pop):
    w, delay = 10, 3
    a = features(40, sleep=[4.0 + 0.1 * i for i in range(40)])
    onb, c = onboarding(SLEEP_ANSWER), with_window(cfg, w, delay)
    ha = hist_for(a, onb, c, bank, pop)
    # Day e counts for days e + delay + 1 .. e + delay + w. A median needs the spike on the right
    # side: a low one moves it when the window is young (3 days), a high one when it is full.
    first, last = 2 + delay + 1, 2 + delay + w
    for spike, edge in ((0.0, first), (50.0, last)):
        b = a.copy()
        b.loc[b.index[2], "sleep_duration"] = spike
        hb = hist_for(b, onb, c, bank, pop)
        assert not day_rows(ha, edge).equals(day_rows(hb, edge))
        assert day_rows(ha, first - 1).equals(day_rows(hb, first - 1))
        assert day_rows(ha, last + 1).equals(day_rows(hb, last + 1))
    n_days = lambda i: sum(day_rows(ha, i)["n_days"])       # noqa: E731
    assert [n_days(i) for i in (0, 3, 4, 5, 14, 30)] == [0, 0, 1, 2, 10, 10]


def test_window_has_no_look_ahead(cfg, bank, pop):
    a = features(40)
    b = a.copy()
    b.loc[b.index[25]:, "sleep_duration"] = 3.0
    onb, c = onboarding(SLEEP_ANSWER), with_window(cfg, 10)
    ha, hb = (hist_for(x, onb, c, bank, pop) for x in (a, b))
    cutoff = pd.Timestamp(START + timedelta(days=25))
    pd.testing.assert_frame_equal(ha[ha["date"] <= cutoff].reset_index(drop=True),
                                  hb[hb["date"] <= cutoff].reset_index(drop=True))


def test_window_raises_lambda_again(cfg, bank, pop):
    h = combine(hist_for(features(60, sleep=5.0), onboarding(SLEEP_ANSWER), with_window(cfg, 7), bank, pop),
                "blended", cfg.baseline)
    wk = h[(h["feature"] == "sleep_duration") & (h["day_type"] == "weekday")]
    assert wk["n_eff"].max() <= 5                          # at most 5 weekdays in any 7-day window
