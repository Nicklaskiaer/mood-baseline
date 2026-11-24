"""Turn alerts into plain-language messages, log them, and store the user's feedback.

Nothing is sent to a device: messages go to the log and outputs/alerts.jsonl. Messages describe
changes from the person's baseline in their own terms and never name a state.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

from .config import REPO_ROOT
from .contracts import AlertRecord, Contribution, OnboardingProfile

log = logging.getLogger("pipeline.notify")
MESSAGES_PATH = REPO_ROOT / "config" / "messages.yaml"
PATTERN = {"mania": "mania_like", "depression": "depression_like"}
STATE_OF = {v: k for k, v in PATTERN.items()}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Tone(_Strict):
    opener: str
    suggestion: str
    no_helpers: str
    question: str


class Phrase(_Strict):
    plain: str
    data: str


class FeatureText(_Strict):
    kind: Literal["hours", "minutes", "clock_after_18", "clock_after_00", "count", "steps", "km", "share", "hour"]
    unit_days: str
    up: Phrase
    down: Phrase


class Care(_Strict):
    depression_like: str
    mania_like: str
    advice: str
    no_helpers: str


class Messages(_Strict):
    forbidden_words: list[str]
    default_tone: str
    tones: dict[str, Tone]
    care: Care | None = None
    features: dict[str, FeatureText]


def load_messages(path: Path | str = MESSAGES_PATH) -> Messages:
    with open(path, encoding="utf-8") as f:
        return Messages.model_validate(yaml.safe_load(f))


# ---------------------------------------------------------------- number formatting

def _duration_min(minutes: float) -> str:
    m = abs(minutes)
    if m < 55:
        return f"{int(round(m / 5) * 5) or 5} minutes"
    h = round(m / 30) / 2
    return f"{h:g} hour" + ("" if h == 1 else "s")


def _clock(minutes: float, offset_min: int) -> str:
    t = int(round(minutes + offset_min)) % 1440
    t = int(round(t / 5) * 5) % 1440
    return f"{t // 60:02d}:{t % 60:02d}"


def fmt_amount(kind: str, diff: float) -> str:
    if kind == "hours":
        return _duration_min(diff * 60)
    if kind in ("minutes", "clock_after_18", "clock_after_00"):
        return _duration_min(diff)
    if kind == "steps":
        return f"{int(round(abs(diff), -2)):,}"
    if kind == "km":
        return f"{abs(diff):.1f} km"
    if kind == "hour":
        return _duration_min(diff * 60)
    return f"{abs(diff):.1f}"


def fmt_value(kind: str, value: float) -> str:
    if kind == "hours":
        return f"{value:.1f} h"
    if kind == "minutes":
        return _duration_min(value)
    if kind == "clock_after_18":
        return _clock(value, 18 * 60)
    if kind == "clock_after_00":
        return _clock(value, 0)
    if kind == "hour":
        return _clock(value * 60, 0)
    if kind == "steps":
        return f"{int(round(value, -2)):,}"
    if kind == "km":
        return f"{value:.1f} km"
    if kind == "count":
        return f"{value:.0f}"
    return f"{value:.0%}"


# ---------------------------------------------------------------- composing

def _helpers(text: str | None) -> str | None:
    """The person's own words, quoted as written (ensures closing punctuation)."""
    if not text or not text.strip():
        return None
    t = text.strip()
    return t if t[-1] in ".!?" else t + "."


def _sentence(s: str) -> str:
    return s[0].upper() + s[1:] if s else s


def check_wording(message: str, msgs: Messages) -> None:
    for w in msgs.forbidden_words:
        if re.search(rf"\b{re.escape(w)}\b", message, flags=re.IGNORECASE):
            raise ValueError(f"message contains forbidden word {w!r}: {message!r}")


def compose(top: list[Contribution], onb: OnboardingProfile, msgs: Messages) -> str:
    """Message for one alert: at most the given top features (the alert stores <= 3)."""
    s = onb.settings
    tone = msgs.tones[s.communication_style or msgs.default_tone]
    show = bool(s.show_data)
    window = top[0].window_days if top else 0
    lines = [tone.opener.format(window=window)]
    for c in top[:3]:
        ft = msgs.features[c.feature]
        phrase = ft.up if c.direction > 0 else ft.down
        text = phrase.data if show else phrase.plain
        text = text.format(amount=fmt_amount(ft.kind, c.diff), value=fmt_value(ft.kind, c.mu + c.diff),
                           usual=fmt_value(ft.kind, c.mu))
        lines.append(f"- {_sentence(text)}, on {c.days_exceeding} of the last {c.window_days} {ft.unit_days}.")
    helpers = _helpers(onb.texts.get("helpers"))
    closing = tone.suggestion.format(helpers=helpers) if helpers else tone.no_helpers
    if closing:
        lines.append(closing)
    if s.follow_up:
        lines.append(tone.question)
    message = "\n".join(lines)
    check_wording(message, msgs)
    return message


def care_text(pattern: str, onb: OnboardingProfile, msgs: Messages) -> dict | None:
    """The caring line and personal advice the app shows under an alert (None if not configured)."""
    if msgs.care is None:
        return None
    helpers = _helpers(onb.texts.get("helpers"))
    out = {"line": getattr(msgs.care, pattern),
           "advice": msgs.care.advice.format(helpers=helpers) if helpers else msgs.care.no_helpers}
    for v in out.values():
        check_wording(v, msgs)
    return out


def build_alerts(persona: str, events: list[tuple[date, str, float, list[Contribution]]],
                 onb: OnboardingProfile, msgs: Messages) -> list[AlertRecord]:
    """events: (date, state, smoothed score, top features)."""
    out = []
    for d, state, score, top in events:
        out.append(AlertRecord(id=f"{persona}-{PATTERN[state]}-{d.isoformat()}", persona=persona, date=d,
                               pattern=PATTERN[state], score=score, top_features=top,
                               message=compose(top, onb, msgs)))
    return out


# ---------------------------------------------------------------- persistence and feedback

def write_alerts(records: list[AlertRecord], path: Path, persona: str) -> None:
    """Replace this persona's alerts in the jsonl file, keep other personas' lines."""
    path.parent.mkdir(parents=True, exist_ok=True)
    kept = []
    if path.exists():
        kept = [line for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip() and json.loads(line).get("persona") != persona]
    lines = kept + [r.model_dump_json() for r in records]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    for r in records:
        log.info("ALERT %s\n%s", r.id, r.message)


def read_alerts(path: Path) -> list[AlertRecord]:
    if not path.exists():
        return []
    return [AlertRecord.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


class Feedback(_Strict):
    alert_id: str
    confirmed: bool
    replied_on: date


def record_feedback(path: Path, alert_id: str, confirmed: bool, replied_on: date) -> Feedback:
    fb = Feedback(alert_id=alert_id, confirmed=confirmed, replied_on=replied_on)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(fb.model_dump_json() + "\n")
    return fb


class Episode(_Strict):
    """A confirmed alert, used as an episode for weights and sensitivity updates."""

    state: str
    start: date
    end: date
    confirmed_on: date


def confirmed_episodes(alerts: list[AlertRecord], feedback_path: Path, persona: str) -> list[Episode]:
    """Confirmed alerts become episodes covering the alert's window."""
    if not feedback_path.exists():
        return []
    latest: dict[str, Feedback] = {}
    for line in feedback_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            fb = Feedback.model_validate_json(line)
            latest[fb.alert_id] = fb
    out = []
    for a in alerts:
        fb = latest.get(a.id)
        if a.persona == persona and fb and fb.confirmed:
            window = a.top_features[0].window_days if a.top_features else 1
            out.append(Episode(state=STATE_OF[a.pattern], start=a.date - timedelta(days=window - 1), end=a.date,
                               confirmed_on=fb.replied_on))
    return out
