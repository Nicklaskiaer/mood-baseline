"""Question bank, persona validation, structured mapping and scoring math. No model needed."""

import numpy as np
import pytest
from pydantic import ValidationError

from pipeline.contracts import FEATURES, Answer, Persona
from pipeline.onboarding import PERSONA_DIR, build_profile, load_persona, map_structured, validate_persona
from pipeline.questions import check_bank_against_hypotheses, load_bank, load_hypotheses
from pipeline.scoring import split_sentences

from conftest import FakeNLI

PERSONAS = sorted(p.stem for p in PERSONA_DIR.glob("*.json"))


@pytest.fixture(scope="module")
def bank():
    return load_bank()


@pytest.fixture(scope="module")
def hyps():
    return load_hypotheses()


# ---------------------------------------------------------------- bank and fixtures

def test_bank_and_hypotheses_are_consistent(bank, hyps):
    check_bank_against_hypotheses(bank, hyps)
    roles = {q.role for q in bank.questions}
    assert roles == {"A", "B", "C", "D", "E"}


def test_every_persona_is_valid(bank):
    assert PERSONAS == ["activity_sensitive", "sleep_sensitive", "vague"]
    for name in PERSONAS:
        validate_persona(load_persona(name), bank)


@pytest.mark.parametrize("answer, message", [
    (Answer(question_id="nope", type="S", value=1), "unknown question"),
    (Answer(question_id="age", type="C", text="x"), "type"),
    (Answer(question_id="age", type="S", value=150), "outside"),
    (Answer(question_id="typical_bedtime", type="S", value="25:99"), "HH:MM"),
    (Answer(question_id="sleep_variation", type="S+F", value="chaotic"), "not one of"),
    (Answer(question_id="substances", type="S+F", value=["coffee"]), "non-empty list"),
    (Answer(question_id="helpers", type="C", value="x", text="y"), "structured value"),
])
def test_invalid_answers_are_rejected(bank, answer, message):
    with pytest.raises(ValueError, match=message):
        validate_persona(Persona(name="t", description="", answers=[answer]), bank)


def test_duplicate_answers_are_rejected():
    a = Answer(question_id="age", type="S", value=30)
    with pytest.raises(ValidationError, match="duplicate"):
        Persona(name="t", description="", answers=[a, a])


# ---------------------------------------------------------------- structured mapping

@pytest.mark.parametrize("qid, value, feature, expected", [
    ("typical_bedtime", "01:00", "sleep_onset", 420),     # minutes after 18:00
    ("typical_bedtime", "23:30", "sleep_onset", 330),
    ("typical_bedtime", "19:00", "sleep_onset", 60),
    ("typical_wake_time", "07:30", "wake_time", 450),     # minutes after 00:00
    ("typical_sleep_duration", 6.5, "sleep_duration", 6.5),
])
def test_number_and_time_answers(bank, qid, value, feature, expected):
    q = bank[qid]
    priors, _, _, c = map_structured(q, Answer(question_id=qid, type=q.type, value=value))
    assert [(p.feature, p.param, p.value, p.confidence) for p in priors] == [(feature, "mean", expected, 1.0)]
    assert c == 1.0


def test_choice_maps_to_configured_values(bank):
    q = bank["sleep_variation"]
    priors, _, _, c = map_structured(q, Answer(question_id=q.id, type="S+F", value="shift_based"))
    assert {(p.feature, p.param): p.value for p in priors}[("sleep_onset", "sd")] == 120
    assert c == 1.0


def test_not_sure_gives_nothing_and_zero_confidence(bank):
    q = bank["activity_level"]
    priors, settings, widen, c = map_structured(q, Answer(question_id=q.id, type="S+F", value="not_sure"))
    assert (priors, settings, widen, c) == ([], {}, [], 0.0)


def test_substances_widen_and_list(bank):
    q = bank["substances"]
    _, settings, widen, _ = map_structured(q, Answer(question_id=q.id, type="S+F", value=["alcohol", "caffeine"]))
    assert settings == {"substances": ["alcohol", "caffeine"]}
    assert widen.count("sleep_onset") == 2 and "steps" not in widen


# ---------------------------------------------------------------- scoring math (fake model)

def test_split_sentences():
    assert split_sentences("I sleep less. I walk more!\nAnd then?  ") == ["I sleep less.", "I walk more!", "And then?"]
    assert split_sentences("   ") == []


def test_score_math_and_unmapped_features_are_none(cfg, bank, hyps):
    h = hyps["mania"]
    fake = FakeNLI(bank, hyps, cfg.scoring, {h["steps"].up: 0.8, h["steps"].down: 0.2,
                                             h["sleep_duration"].down: 0.9})
    res = fake.score("early_signs_mania", Answer(question_id="early_signs_mania", type="C", text="Whatever."))
    assert set(res) == {"mania"}
    steps = res["mania"]["steps"]
    assert (steps.value, steps.direction, round(steps.confidence, 6)) == (0.8, 1, 0.6)
    sleep = res["mania"]["sleep_duration"]
    assert (sleep.value, sleep.direction, sleep.confidence) == (0.9, -1, 0.9)
    # Mapped but unmentioned -> scored (low), unmapped -> None, never 0.5.
    assert res["mania"]["wake_time"].value == 0.0
    assert set(FEATURES) == set(res["mania"])
    assert res["mania"]["watch_wear_hours"] is None


def test_empty_free_text_scores_nothing(cfg, bank, hyps):
    res = FakeNLI(bank, hyps, cfg.scoring).score("early_signs_mania",
                                                 Answer(question_id="early_signs_mania", type="C", text="  "))
    assert all(v is None for v in res["mania"].values())


def test_max_over_sentences(cfg, bank, hyps):
    up = hyps["mania"]["steps"].up

    class PerSentence(FakeNLI):
        def entailment(self, premises, hypotheses):
            return np.array([[0.9 if (p.startswith("B") and h == up) else 0.1 for h in hypotheses]
                             for p in premises])

    res = PerSentence(bank, hyps, cfg.scoring).score_text("A first. B second.", "mania", ["steps"], "q")
    assert res["steps"].value == pytest.approx(0.9)


# ---------------------------------------------------------------- profile assembly (fake model)

def test_profile_from_persona(cfg, bank, hyps):
    h = hyps
    table = {
        h["weekend"]["sleep_onset"].up: 1.0,          # -> weekend gap +max for onset
        h["mania"]["sleep_duration"].down: 0.9,
        h["first_signs"]["sleep_duration"].any: 0.8,  # -> boost in both states
    }
    profile = build_profile(load_persona("sleep_sensitive"), bank, FakeNLI(bank, hyps, cfg.scoring, table),
                            cfg.onboarding)
    gap = profile.prior("sleep_onset", "weekend_gap")
    assert gap.value == cfg.onboarding.weekend_max_gap["sleep_onset"] and gap.confidence == 1.0
    assert profile.prior("sleep_onset", "mean").value == 420
    s = profile.sensitivities["mania"]["sleep_duration"]
    assert [(x.value, x.direction, x.question_id) for x in s] == [(0.9, -1, "early_signs_mania")]
    assert profile.first_signs == {"mania": ["sleep_duration"], "depression": ["sleep_duration"]}
    assert profile.settings.onset_speed == "fast" and profile.settings.bipolar_type == "bipolar_1"
    assert profile.sd_widen_counts == {"sleep_onset": 1, "night_awakenings": 1}
    assert profile.texts["helpers"].startswith("Talking to my sister")


def test_vague_persona_leaves_gaps_for_population_fallback(cfg, bank, hyps):
    profile = build_profile(load_persona("vague"), bank, FakeNLI(bank, hyps, cfg.scoring), cfg.onboarding)
    assert profile.prior("sleep_duration", "mean") is None     # skipped question
    assert profile.prior("steps", "mean") is None              # "not sure"
    assert profile.confidences["activity_level"] == 0.0
    assert profile.settings.bipolar_type is None and profile.settings.onset_speed is None
