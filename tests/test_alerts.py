"""Alert rule, smoothing, cooldown, and the end-to-end replay. No model needed."""

from datetime import timedelta

import numpy as np
import pytest

from pipeline.alerts import alert_days, ewma
from pipeline.baseline import load_population_priors
from pipeline.contracts import Score
from pipeline.notify import Episode
from pipeline.questions import load_bank
from pipeline.replay import replay

from test_baseline import START
from test_deviation import neutral_features, onb_with, score


@pytest.fixture(scope="module")
def bank():
    return load_bank()


@pytest.fixture(scope="module")
def pop():
    return load_population_priors()


@pytest.mark.parametrize("speed", ["fast", "slow"])
def test_single_outlier_never_fires(cfg, speed):
    sp = getattr(cfg.alerts, speed)
    raw = np.zeros(30)
    raw[10] = 50.0
    assert not alert_days(raw, ewma(raw, sp.alpha, sp.n), cfg.alerts.threshold, sp).any()


@pytest.mark.parametrize("speed, first_alert", [("fast", 11), ("slow", 13)])
def test_sustained_deviation_fires_after_k_days(cfg, speed, first_alert):
    sp = getattr(cfg.alerts, speed)
    raw = np.zeros(40)
    raw[10:30] = 1.0
    fired = alert_days(raw, ewma(raw, sp.alpha, sp.n), cfg.alerts.threshold, sp)
    assert fired.nonzero()[0][0] == first_alert     # k-th day above threshold (k = 2 fast, 4 slow)


def test_cooldown(cfg):
    sp = cfg.alerts.fast
    raw = np.ones(30)
    fired = alert_days(raw, ewma(raw, sp.alpha, sp.n), cfg.alerts.threshold, sp).nonzero()[0]
    assert list(np.diff(fired)) == [sp.cooldown_days] * (len(fired) - 1)


def test_missing_days_are_not_smoothed_over(cfg):
    raw = np.array([1.0, np.nan, np.nan, 1.0] + [np.nan] * 5 + [0.0])
    sm = ewma(raw, 0.5, reset_after=3)
    assert np.isnan(sm[1]) and sm[3] == 1.0
    assert sm[-1] == 0.0                              # restarted after a 6-day gap
    # Missing days never count towards persistence.
    sp = cfg.alerts.fast
    gappy = np.array([1.0, np.nan, np.nan, np.nan, 1.0])
    assert not alert_days(gappy, ewma(gappy, sp.alpha, sp.n), cfg.alerts.threshold, sp).any()


# ---------------------------------------------------------------- end to end

def sleep_sensitive_onb():
    return onb_with({"mania": {"sleep_duration": [score("early_signs_mania", 0.95, 0.02, 0.95)]}},
                    {"early_signs_mania": 0.95}, onset_speed="fast")


def test_alert_on_day_one_without_any_history(cfg, bank, pop):
    onb = sleep_sensitive_onb()
    df = neutral_features(onb, cfg, bank, pop, n_days=20)
    df.loc[df.index[:5], "sleep_duration"] -= 4.0        # sleeping 4 h less from the very first night
    res = replay(df, onb, bank, cfg, pop)
    first = res.scored.index[res.scored["alert_mania"]][0]
    assert first == df.index[1]                         # 2 of 3 days -> second day
    assert res.events[0][3][0].feature == "sleep_duration"
    assert not res.scored["alert_depression"].any()


def test_normal_data_gives_no_alerts(cfg, bank, pop):
    onb = sleep_sensitive_onb()
    res = replay(neutral_features(onb, cfg, bank, pop, n_days=60), onb, bank, cfg, pop)
    assert not res.scored[["alert_mania", "alert_depression"]].any().any()


def test_confirmed_episode_only_affects_later_days(cfg, bank, pop):
    onb = sleep_sensitive_onb()
    df = neutral_features(onb, cfg, bank, pop, n_days=60)
    df.loc[df.index[10:16], "steps"] += 20_000                 # an episode, mostly in steps
    df.loc[df.index[10:16], "sleep_duration"] -= 3.0
    confirmed_on = (df.index[16]).date()
    ep = Episode(state="mania", start=df.index[10].date(), end=df.index[15].date(), confirmed_on=confirmed_on)
    base = replay(df, onb, bank, cfg, pop)
    upd = replay(df, onb, bank, cfg, pop, episodes=[ep])
    cut = df.index[16]
    assert base.scored.loc[:cut].equals(upd.scored.loc[:cut])          # nothing changes up to confirmation
    assert upd.sensitivities["mania"]["steps"].w > base.sensitivities["mania"]["steps"].w


def test_tagged_days_cannot_fire_or_count(cfg):
    sp = cfg.alerts.fast
    raw = np.zeros(20)
    raw[5:12] = 1.0
    blocked = np.zeros(20, dtype=bool)
    blocked[5:10] = True                                # tagged week covers most of the run
    fired = alert_days(raw, ewma(raw, sp.alpha, sp.n), cfg.alerts.threshold, sp, blocked).nonzero()[0]
    assert all(not blocked[t] for t in fired)
    assert fired[0] == 11                               # needs 2 untagged days above threshold (10, 11)
    assert cfg.alerts.suppress_tagged_days              # on by default (group decision)
