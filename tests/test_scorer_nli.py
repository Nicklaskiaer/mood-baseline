"""Tests with the real NLI model. Skipped if the model is not in the local cache
(download once with `python -m pipeline download-model`)."""

from pathlib import Path

import pytest
import yaml

from pipeline.onboarding import build_profile, load_persona
from pipeline.questions import load_bank, load_hypotheses
from pipeline.scoring import NLIScorer

pytestmark = pytest.mark.nli
EXAMPLES = yaml.safe_load((Path(__file__).parent / "fixtures" / "scorer_examples.yaml").read_text())
CASES = [(s, f) for s, feats in EXAMPLES.items() for f in feats]


@pytest.fixture(scope="module")
def scorer(cfg):
    sc = NLIScorer(load_bank(), load_hypotheses(), cfg.scoring)
    try:
        sc.entailment(["I sleep."], ["I sleep."])
    except OSError as e:
        pytest.skip(f"NLI model not cached: {e}")
    return sc


@pytest.mark.parametrize("set_name, feature", CASES, ids=[f"{s}-{f}" for s, f in CASES])
def test_high_and_low_answers_separate(scorer, cfg, set_name, feature):
    ex = EXAMPLES[set_name][feature]
    high = [scorer.score_text(t, set_name, [feature], "test")[feature] for t, _ in ex["high"]]
    low = [scorer.score_text(t, set_name, [feature], "test")[feature] for t in ex["low"]]
    mean_high = sum(s.value for s in high) / len(high)
    mean_low = sum(s.value for s in low) / len(low)
    assert mean_high - mean_low >= cfg.scoring.separation_margin, (mean_high, mean_low)
    assert [s.direction for s in high] == [d for _, d in ex["high"]]


@pytest.fixture(scope="module")
def profiles(scorer, cfg):
    bank = load_bank()
    return {n: build_profile(load_persona(n), bank, scorer, cfg.onboarding)
            for n in ("sleep_sensitive", "activity_sensitive", "vague")}


def _top(profile, state, feature):
    return profile.sensitivities[state][feature][0]


def test_personas_show_their_profile(profiles):
    sleep, act, vague = profiles["sleep_sensitive"], profiles["activity_sensitive"], profiles["vague"]

    # sleep_sensitive: sleep features dominate, in the stated directions.
    assert _top(sleep, "mania", "sleep_duration").direction == -1
    assert _top(sleep, "mania", "sleep_onset").value > 0.8 and _top(sleep, "mania", "sleep_onset").direction == 1
    assert _top(sleep, "depression", "sleep_duration").direction == 1
    assert _top(sleep, "depression", "wake_time").value > 0.8
    assert "sleep_duration" in sleep.first_signs["mania"]

    # activity_sensitive: activity dominates, sleep stays low.
    for state, direction in (("mania", 1), ("depression", -1)):
        s = _top(act, state, "steps")
        assert s.value > 0.8 and s.direction == direction
        assert _top(act, state, "sleep_duration").value < 0.3
    assert {"steps", "distance"} <= set(act.first_signs["mania"])

    # vague: nothing stands out.
    for state in ("mania", "depression"):
        assert all(sc.value < 0.2 for scores in vague.sensitivities[state].values() for sc in scores)
    assert vague.first_signs == {"mania": [], "depression": []}
