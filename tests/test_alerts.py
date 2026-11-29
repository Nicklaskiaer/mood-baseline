"""Alert rule, smoothing, cooldown, and the end-to-end replay. No model needed."""

from datetime import timedelta

import numpy as np
import pytest

import pandas as pd

from pipeline.alerts import alert_days, alert_days_joint, candidate_days, ewma, run_alerts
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


# ---------------------------------------------------------------- one message per window

def smooth_of(raw, sp):
    return ewma(raw, sp.alpha, sp.n)


def joint(cfg, mania, depression, blocked=None, speed="fast"):
    sp = getattr(cfg.alerts, speed)
    raw = {"mania": np.asarray(mania, float), "depression": np.asarray(depression, float)}
    sm = {s: smooth_of(v, sp) for s, v in raw.items()}
    out = alert_days_joint(raw, sm, cfg.alerts.threshold, sp, blocked)
    return {s: list(np.flatnonzero(v)) for s, v in out.items()}, sp


def ones(n, lo, hi, v=1.0):
    x = np.zeros(n)
    x[lo:hi] = v
    return x


def test_candidate_days_are_alert_days_before_cooldown(cfg):
    sp = cfg.alerts.fast
    raw = np.ones(30)
    cand = candidate_days(raw, smooth_of(raw, sp), cfg.alerts.threshold, sp)
    assert cand.nonzero()[0][0] == 1 and cand[1:].all()            # k = 2 of the last 3 days
    assert len(alert_days(raw, smooth_of(raw, sp), cfg.alerts.threshold, sp).nonzero()[0]) < cand.sum()


def test_joint_with_one_active_state_equals_per_state(cfg):
    sp = cfg.alerts.fast
    mania = np.ones(40)
    mania[20] = np.nan
    fired, _ = joint(cfg, mania, np.zeros(40))
    assert fired["mania"] == list(alert_days(mania, smooth_of(mania, sp), cfg.alerts.threshold, sp).nonzero()[0])
    assert fired["depression"] == []
    assert np.diff(fired["mania"]).min() >= sp.cooldown_days       # own cooldown still holds


def test_joint_alert_blocks_the_other_state_for_n_days(cfg):
    n = 40
    mania, dep = ones(n, 5, 40), ones(n, 6, 40)
    fired, sp = joint(cfg, mania, dep)
    alone = alert_days(dep, smooth_of(dep, sp), cfg.alerts.threshold, sp).nonzero()[0]
    assert fired["mania"][0] == 6 and alone[0] == 7              # depression would fire a day later
    # The mania alert on day 6 covers days 6..8 (n = 3): depression waits until day 9.
    assert fired["depression"][0] == 6 + sp.n
    assert fired["mania"] == [6, 13, 20, 27, 34] and fired["depression"] == [9, 16, 23, 30, 37]
    assert min(np.diff(sorted(fired["mania"] + fired["depression"]))) >= sp.n   # never two messages within n days


def test_joint_tie_day_fires_the_higher_smoothed_score_only(cfg):
    n = 30
    fired, sp = joint(cfg, ones(n, 5, 30, 1.0), ones(n, 5, 30, 0.5))
    assert fired["mania"][0] == 6 and fired["depression"][0] > 6
    fired, _ = joint(cfg, ones(n, 5, 30, 0.5), ones(n, 5, 30, 1.0))
    assert fired["depression"][0] == 6 and fired["mania"][0] > 6
    assert fired["depression"][0] != fired["mania"][0]


def test_joint_blocked_days_neither_count_nor_fire(cfg):
    n = 30
    blocked = np.zeros(n, dtype=bool)
    blocked[5:10] = True
    fired, sp = joint(cfg, ones(n, 5, 12), ones(n, 5, 30), blocked)
    # Mania only has 2 untagged days (10, 11) above threshold: it fires on 11, not before.
    assert fired["mania"] == [11]
    # Depression is also ready on day 11, but mania took it: it waits n days.
    assert all(not blocked[t] for s in fired for t in fired[s])
    assert fired["depression"][0] == 11 + sp.n
    # A blocked state does not silence the other: all of mania's days are tagged.
    fired, _ = joint(cfg, ones(n, 5, 10), ones(n, 5, 30), blocked)
    assert fired["mania"] == [] and fired["depression"][0] == 11


def test_run_alerts_switch(cfg):
    onb = sleep_sensitive_onb()
    n = 30
    scores = pd.DataFrame({"D_mania": ones(n, 5, 30), "D_depression": ones(n, 6, 30)},
                          index=pd.date_range(START, periods=n, freq="D"))
    sp = cfg.alerts.fast

    def with_switch(on: bool):
        return cfg.model_copy(update={"alerts": cfg.alerts.model_copy(update={"one_message_per_window": on})})

    off = run_alerts(scores, onb, with_switch(False))
    for s in ("mania", "depression"):
        sm = smooth_of(scores[f"D_{s}"].to_numpy(), sp)
        assert off[f"alert_{s}"].to_numpy().tolist() == alert_days(scores[f"D_{s}"].to_numpy(), sm, cfg.alerts.threshold, sp).tolist()
    assert off["alert_mania"].iloc[6] and off["alert_depression"].iloc[7]
    on = run_alerts(scores, onb, with_switch(True))
    assert on["alert_mania"].iloc[6] and not on["alert_depression"].iloc[7] and on["alert_depression"].iloc[9]
    assert cfg.alerts.one_message_per_window                      # on by default (config/pipeline.yaml)
    assert run_alerts(scores, onb, cfg).equals(on)
    assert on["D_mania_smooth"].equals(off["D_mania_smooth"])
