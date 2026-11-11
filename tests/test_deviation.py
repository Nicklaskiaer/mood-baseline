"""Sensitivities, bands, daily scores, episode updates. No model needed."""

from datetime import timedelta

import numpy as np
import pandas as pd
import pytest

from pipeline.baseline import baseline_history, combine, load_population_priors, self_report_parts
from pipeline.contracts import FEATURES, GROUPS, Score
from pipeline.deviation import (
    in_score,
    Sensitivity,
    apply_episode_updates,
    daily_scores,
    episode_w_hat,
    sensitivities,
    tau_for,
    update_sensitivity,
)
from pipeline.questions import load_bank

from test_baseline import START, onboarding

FEATS_SLEEP = ["sleep_duration", "sleep_onset", "wake_time"]


@pytest.fixture(scope="module")
def bank():
    return load_bank()


@pytest.fixture(scope="module")
def pop():
    return load_population_priors()


def score(qid, a, p_up, p_down):
    return Score(value=a, direction=1 if p_up >= p_down else -1, confidence=abs(p_up - p_down),
                 question_id=qid, p_up=p_up, p_down=p_down)


def onb_with(sens: dict, confidences: dict, **settings):
    o = onboarding(**settings)
    return o.model_copy(update={"sensitivities": {"mania": {}, "depression": {}, **sens},
                                "confidences": confidences})


def neutral_features(onb, cfg, bank, pop, n_days=40, start=START) -> pd.DataFrame:
    """Every feature exactly at its day-0 self-report value for the day type: z = 0 on day 0."""
    sr = self_report_parts(onb, bank, cfg, pop)
    days = pd.date_range(start, periods=n_days, freq="D", name="date").as_unit("ns")
    df = pd.DataFrame(index=days)
    df["day_type"] = np.where(days.weekday.isin(cfg.features.weekend_days), "weekend", "weekday")
    for f in FEATURES:
        df[f] = [sr[(f, dt)].sr for dt in df["day_type"]]
    for g in GROUPS:
        df[f"valid_{g}"] = True
    return df


def scores_for(df, onb, cfg, bank, pop, sens=None):
    comb = combine(baseline_history(df, onb, bank, cfg, pop), "blended", cfg.baseline)
    return daily_scores(df, comb, sens or sensitivities(onb, bank, cfg, pop), cfg)


# ---------------------------------------------------------------- sensitivities

def test_tau_band(cfg):
    assert tau_for(1.0, cfg) == cfg.deviation.tau_min
    assert tau_for(0.0, cfg) == cfg.deviation.tau_max
    assert tau_for(0.5, cfg) == pytest.approx((cfg.deviation.tau_min + cfg.deviation.tau_max) / 2)


def test_w_is_reliability_and_confidence_weighted(cfg, bank, pop):
    s1 = score("early_signs_mania", 0.9, 0.05, 0.9)     # C   -> r = 0.7
    s2 = score("first_signs", 0.3, 0.1, 0.3)            # C+F -> r = 0.8
    onb = onb_with({"mania": {"sleep_duration": [s1, s2]}}, {"early_signs_mania": 1.0, "first_signs": 0.5})
    sv = sensitivities(onb, bank, cfg, pop)["mania"]["sleep_duration"]
    w1, w2 = 0.7 * 1.0, 0.8 * 0.5
    assert sv.w == pytest.approx((w1 * 0.9 + w2 * 0.3) / (w1 + w2))
    assert sv.s == -1 and sv.source == "answer"
    assert sv.tau == pytest.approx(tau_for(sv.w, cfg))


def test_clear_answer_not_mentioning_a_feature_gives_low_w(cfg, bank, pop):
    # "My sleep doesn't change" next to strong activity signs: answer is definite overall.
    onb = onb_with({"mania": {"steps": [score("early_signs_mania", 0.98, 0.98, 0.01)],
                              "sleep_duration": [score("early_signs_mania", 0.06, 0.01, 0.06)]}},
                   {"early_signs_mania": 0.97})
    sv = sensitivities(onb, bank, cfg, pop)["mania"]
    assert sv["sleep_duration"].w == pytest.approx(0.06) and sv["sleep_duration"].source == "answer"
    assert sv["steps"].w == pytest.approx(0.98) and sv["steps"].s == 1


def test_vague_answer_falls_back_to_population(cfg, bank, pop):
    onb = onb_with({"mania": {"steps": [score("early_signs_mania", 0.1, 0.1, 0.05)]}},
                   {"early_signs_mania": 0.1}, bipolar_type="bipolar_2")
    sv = sensitivities(onb, bank, cfg, pop)["mania"]["steps"]
    assert sv.source == "population"
    assert sv.w == pytest.approx(pop.sensitivity["mania"]["steps"].w * 0.7)   # bipolar_2 mania factor
    assert sv.s == pop.sensitivity["mania"]["steps"].s


def test_ambiguous_direction_uses_population_direction(cfg, bank, pop):
    onb = onb_with({"depression": {"sleep_onset": [score("early_signs_depression", 0.9, 0.85, 0.9)]}},
                   {"early_signs_depression": 0.9})
    sv = sensitivities(onb, bank, cfg, pop)["depression"]["sleep_onset"]
    assert sv.w == pytest.approx(0.9) and sv.s == pop.sensitivity["depression"]["sleep_onset"].s


def test_first_signs_boost_is_capped(cfg, bank, pop):
    onb = onb_with({"mania": {"sleep_duration": [score("early_signs_mania", 0.8, 0.0, 0.8)],
                              "steps": [score("early_signs_mania", 0.4, 0.4, 0.0)]}},
                   {"early_signs_mania": 1.0})
    onb = onb.model_copy(update={"first_signs": {"mania": ["sleep_duration", "steps"], "depression": []}})
    sv = sensitivities(onb, bank, cfg, pop)["mania"]
    assert sv["sleep_duration"].w == 1.0 and sv["sleep_duration"].boosted
    assert sv["steps"].w == pytest.approx(0.4 * cfg.deviation.first_signs_boost)


def test_sensitivity_off_ablation(cfg, bank, pop):
    sv = sensitivities(onboarding(), bank, cfg, pop, enabled=False)
    assert {v.w for st in sv.values() for v in st.values()} == {cfg.deviation.sensitivity_off_w}


# ---------------------------------------------------------------- daily scores

def test_unexpected_direction_adds_nothing(cfg, bank, pop):
    onb = onboarding()
    df = neutral_features(onb, cfg, bank, pop)
    df.loc[df.index[30], "sleep_duration"] += 6.0       # far MORE sleep: expected only for depression
    s = scores_for(df, onb, cfg, bank, pop)
    sens = sensitivities(onb, bank, cfg, pop)
    assert sens["mania"]["sleep_duration"].s == -1 and sens["depression"]["sleep_duration"].s == 1
    assert s["c_mania_sleep_duration"].iloc[30] == 0
    assert s["c_depression_sleep_duration"].iloc[30] > 0
    assert s["D_depression"].iloc[30] > 0


def test_score_formula_and_cap(cfg, bank, pop):
    onb = onboarding()
    df = neutral_features(onb, cfg, bank, pop)
    df.loc[df.index[30], "sleep_duration"] -= 50.0      # absurd glitch: excess must be capped
    s = scores_for(df, onb, cfg, bank, pop)
    sens = sensitivities(onb, bank, cfg, pop)["mania"]
    t = 30
    contribs = {f: s[f"c_mania_{f}"].iloc[t] for f in FEATURES}
    assert contribs["sleep_duration"] == pytest.approx(sens["sleep_duration"].w * cfg.deviation.excess_cap)
    expected = sum(np.nan_to_num(c) for c in contribs.values()) / sum(sens[f].w for f in FEATURES if in_score(f, cfg))
    assert s["D_mania"].iloc[t] == pytest.approx(expected)


def test_missing_features_add_zero_but_stay_in_the_denominator(cfg, bank, pop):
    # Brief formula: D = sum w*excess / sum w over all features. Dropping missing features from the
    # denominator inflated D whenever few features were observed (found in the Phase 5 ablation).
    onb = onboarding()
    df = neutral_features(onb, cfg, bank, pop)
    df.loc[df.index[30], "valid_activity"] = False
    df.loc[df.index[30], "sleep_duration"] -= 4.0
    s = scores_for(df, onb, cfg, bank, pop)
    sens = sensitivities(onb, bank, cfg, pop)["mania"]
    expected = s["c_mania_sleep_duration"].iloc[30] / sum(sens[f].w for f in FEATURES if in_score(f, cfg))
    assert s["D_mania"].iloc[30] == pytest.approx(expected)


def with_wear_in_score(cfg, on: bool):
    return cfg.model_copy(update={"deviation": cfg.deviation.model_copy(update={"adherence_in_score": on})})


def test_watch_wear_out_of_score_adds_nothing(cfg, bank, pop):
    c = with_wear_in_score(cfg, False)
    onb = onboarding()
    df = neutral_features(onb, c, bank, pop)
    df.loc[df.index[30], "watch_wear_hours"] = 0.0         # watch barely worn, everything else normal
    s = scores_for(df, onb, c, bank, pop)
    assert s["z_watch_wear_hours"].iloc[30] < 0             # still measured ...
    assert s["D_depression"].iloc[30] == 0 and s["D_mania"].iloc[30] == 0   # ... but not scored
    assert s["c_depression_watch_wear_hours"].isna().all()


def test_watch_wear_in_score_is_brief_behaviour(cfg, bank, pop):
    c = with_wear_in_score(cfg, True)
    onb = onboarding()
    df = neutral_features(onb, c, bank, pop)
    df.loc[df.index[30], "watch_wear_hours"] = 0.0
    s = scores_for(df, onb, c, bank, pop)
    assert s["D_depression"].iloc[30] > 0


def test_watch_wear_alone_produces_no_score(cfg, bank, pop):
    cfg = with_wear_in_score(cfg, True)
    onb = onboarding()
    df = neutral_features(onb, cfg, bank, pop)
    for g in ("sleep", "activity", "mobility"):
        df.loc[df.index[30], f"valid_{g}"] = False
    df.loc[df.index[30], "watch_wear_hours"] = 0.0
    s = scores_for(df, onb, cfg, bank, pop)
    assert np.isnan(s["D_depression"].iloc[30]) and np.isnan(s["D_mania"].iloc[30])


def test_day0_scores_exist_without_history(cfg, bank, pop):
    onb = onboarding()
    df = neutral_features(onb, cfg, bank, pop)
    df.loc[df.index[0], "sleep_duration"] -= 4.0
    s = scores_for(df, onb, cfg, bank, pop)
    assert s["D_mania"].iloc[0] > 0                      # scored against self-report only


# ---------------------------------------------------------------- sensitivity updates from episodes

def test_update_formula():
    assert update_sensitivity(0.2, 1.0, 0, 2) == 0.2
    assert update_sensitivity(0.2, 1.0, 2, 2) == pytest.approx(0.6)
    assert update_sensitivity(0.2, 1.0, 1000, 2) == pytest.approx(1.0, abs=0.01)


def test_episode_w_hat_and_update(cfg):
    days = pd.date_range(START, periods=10, freq="D")
    z = pd.DataFrame({f"z_{f}": 0.0 for f in FEATURES}, index=days)
    z.loc[days[2]:days[5], "z_steps"] = 4.0          # steps up strongly in the episode
    z.loc[days[2]:days[5], "z_sleep_duration"] = -2.0  # sleep down, half as much
    z.loc[days[2]:days[5], "z_distance"] = -3.0        # distance in the unexpected direction
    sens = {f: Sensitivity(w=0.2, s=(-1 if f == "sleep_duration" else 1), tau=2.7, source="answer")
            for f in FEATURES}
    w_hat = episode_w_hat(z, sens, [(days[2].date(), days[5].date())])
    assert w_hat["steps"] == 1.0 and w_hat["sleep_duration"] == pytest.approx(0.5)
    assert w_hat["distance"] == 0.0
    updated = apply_episode_updates({"mania": sens, "depression": sens}, z,
                                    {"mania": [(days[2].date(), days[5].date())]}, cfg)
    assert updated["mania"]["steps"].w == pytest.approx((2 * 0.2 + 1 * 1.0) / 3)
    assert updated["depression"]["steps"].w == 0.2                # no confirmed episodes for this state
