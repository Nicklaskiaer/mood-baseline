"""Messages: wording rules, personalisation, formatting, alert log and feedback."""

import itertools
import json
from datetime import date

import pytest

from pipeline.contracts import FEATURES, AlertRecord, Contribution
from pipeline.notify import (
    build_alerts,
    care_text,
    compose,
    confirmed_episodes,
    fmt_amount,
    fmt_value,
    load_messages,
    read_alerts,
    record_feedback,
    write_alerts,
)

from test_baseline import onboarding

MSGS = load_messages()
TYPICAL = {  # (mu, diff) in feature units
    "sleep_duration": (6.0, -2.0), "sleep_onset": (420, 90), "wake_time": (450, -60),
    "night_awakenings": (1, 3), "sleep_variability": (40, 50), "steps": (7000, -3500),
    "activity_timing": (14.5, 3), "activity_variability": (2500, 2000), "distance": (4, -3),
    "watch_wear_hours": (20, -12), "watch_worn_at_night": (0.95, -0.9),
}


def contrib(f, direction=None, days=3, window=3):
    mu, diff = TYPICAL[f]
    if direction is not None:
        diff = abs(diff) * direction
    return Contribution(feature=f, z=diff, direction=1 if diff > 0 else -1, contribution=0.5, diff=diff,
                        mu=mu, days_exceeding=days, window_days=window)


def onb(**settings):
    o = onboarding(**settings)
    return o.model_copy(update={"texts": {"helpers": "Talking to my sister"}})


@pytest.mark.parametrize("tone, show, follow", list(itertools.product(["direct", "gentle", "brief"],
                                                                        [True, False], [True, False])))
def test_every_feature_and_direction_respects_wording_rules(tone, show, follow):
    profile = onb(communication_style=tone, show_data=show, follow_up=follow)
    for f, d in itertools.product(FEATURES, (-1, 1)):
        c = contrib(f, d)
        msg = compose([c], profile, MSGS)       # raises on any forbidden word
        assert ("“Talking to my sister.”" in msg)
        assert (MSGS.tones[tone].question in msg) == follow
        usual = fmt_value(MSGS.features[f].kind, c.mu)
        if not show:
            assert usual not in msg or usual in ("0", "1")   # tiny counts can appear as day counts


def test_care_text_depends_on_pattern_and_quotes_helpers():
    profile = onb()
    low, high = care_text("depression_like", profile, MSGS), care_text("mania_like", profile, MSGS)
    assert low["line"] == MSGS.care.depression_like and high["line"] == MSGS.care.mania_like
    assert "“Talking to my sister.”" in low["advice"]
    none = care_text("depression_like", profile.model_copy(update={"texts": {}}), MSGS)
    assert none["advice"] == MSGS.care.no_helpers


def test_at_most_three_features_named():
    msg = compose([contrib(f) for f in FEATURES[:6]], onb(show_data=True), MSGS)
    assert sum(line.startswith("- ") for line in msg.splitlines()) == 3


def test_example_message_reads_like_the_brief():
    msg = compose([contrib("sleep_duration", days=4, window=7)], onb(communication_style="direct", show_data=True),
                  MSGS)
    assert "- You've slept about 2 hours less than usual (4.0 h vs. your usual 6.0 h), on 4 of the last 7 nights." in msg


def test_forbidden_word_is_rejected():
    bad = MSGS.model_copy(update={"tones": {**MSGS.tones, "gentle": MSGS.tones["gentle"].model_copy(
        update={"opener": "You may be manic."})}})
    with pytest.raises(ValueError, match="forbidden"):
        compose([contrib("steps")], onb(), bad)


def test_formatting():
    assert fmt_value("clock_after_18", 435) == "01:15"
    assert fmt_value("clock_after_00", 452) == "07:30"
    assert fmt_amount("hours", -2.1) == "2 hours"
    assert fmt_amount("clock_after_18", 40) == "40 minutes"
    assert fmt_amount("steps", 3456) == "3,500"
    assert fmt_value("hour", 19.5) == "19:30"


def test_alert_log_and_feedback_roundtrip(tmp_path):
    profile = onb()
    events = [(date(2023, 5, 10), "mania", 0.4, [contrib("sleep_duration")])]
    records = build_alerts("p1", events, profile, MSGS)
    assert records[0].id == "p1-mania_like-2023-05-10" and records[0].pattern == "mania_like"
    path = tmp_path / "alerts.jsonl"
    other = AlertRecord(**{**records[0].model_dump(), "id": "p2-x", "persona": "p2"})
    write_alerts([other], path, "p2")
    write_alerts(records, path, "p1")
    write_alerts(records, path, "p1")                  # re-run replaces, does not duplicate
    assert [json.loads(line)["persona"] for line in path.read_text().splitlines()] == ["p2", "p1"]

    fb = tmp_path / "feedback.jsonl"
    record_feedback(fb, records[0].id, confirmed=True, replied_on=date(2023, 5, 11))
    eps = confirmed_episodes(read_alerts(path), fb, "p1")
    assert len(eps) == 1 and eps[0].state == "mania"
    assert (eps[0].start, eps[0].end, eps[0].confirmed_on) == (date(2023, 5, 8), date(2023, 5, 10), date(2023, 5, 11))
    record_feedback(fb, records[0].id, confirmed=False, replied_on=date(2023, 5, 12))   # changed their mind
    assert confirmed_episodes(read_alerts(path), fb, "p1") == []
