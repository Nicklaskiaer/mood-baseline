"""Persona fixtures -> validated answers -> OnboardingProfile.

Structured answers map straight to values via config/questions.yaml (confidence 1,
or 0 for "not sure"). Free-text answers go through a Scorer. Missing answers produce
nothing; the baseline falls back to population priors for them.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import time
from pathlib import Path
from typing import Any

from .config import REPO_ROOT, OnboardingConfig
from .contracts import STATES, Answer, OnboardingProfile, OnboardingSettings, Persona, PriorValue, Score
from .questions import Question, QuestionBank
from .scoring import Scorer

PERSONA_DIR = REPO_ROOT / "data" / "personas"


# ---------------------------------------------------------------- loading and validation

def load_persona(name_or_path: str | Path) -> Persona:
    p = Path(name_or_path)
    if not p.suffix:
        p = PERSONA_DIR / f"{name_or_path}.json"
    return Persona.model_validate(json.loads(p.read_text(encoding="utf-8")))


def _parse_time(v: Any) -> time:
    if not isinstance(v, str):
        raise ValueError("expected 'HH:MM'")
    return time.fromisoformat(v)


def answer_problems(a: Answer, bank: QuestionBank) -> list[str]:
    if a.question_id not in bank:
        return [f"{a.question_id}: unknown question"]
    q = bank[a.question_id]
    where = q.id
    if a.type != q.type:
        return [f"{where}: type {a.type!r} but the bank says {q.type!r}"]
    problems = []
    if q.type == "S" and a.text:
        problems.append(f"{where}: structured question has text")
    v = a.value
    if q.answer == "number":
        if not isinstance(v, (int, float)):
            problems.append(f"{where}: expected a number, got {v!r}")
        elif q.range and not q.range[0] <= v <= q.range[1]:
            problems.append(f"{where}: {v} outside {list(q.range)}")
    elif q.answer == "time":
        try:
            _parse_time(v)
        except ValueError:
            problems.append(f"{where}: expected 'HH:MM', got {v!r}")
    elif q.answer == "choice":
        if v not in q.options:
            problems.append(f"{where}: {v!r} is not one of {sorted(q.options)}")
    elif q.answer == "multi_choice":
        if not isinstance(v, list) or not v or set(v) - set(q.options):
            problems.append(f"{where}: expected a non-empty list from {sorted(q.options)}, got {v!r}")
    elif q.answer == "text":
        if v is not None:
            problems.append(f"{where}: free-text question has a structured value")
    return problems


def validate_persona(persona: Persona, bank: QuestionBank) -> None:
    problems = [p for a in persona.answers for p in answer_problems(a, bank)]
    if problems:
        raise ValueError(f"persona {persona.name!r} is invalid:\n  " + "\n  ".join(problems))


# ---------------------------------------------------------------- structured answers

def map_structured(q: Question, a: Answer) -> tuple[list[PriorValue], dict[str, Any], list[str], float]:
    """Return (priors, settings, widen_sd features, confidence) for a structured answer."""
    priors: list[PriorValue] = []
    settings: dict[str, Any] = {}
    widen: list[str] = []

    if q.answer in ("number", "time"):
        if q.answer == "number":
            value = float(a.value)
        else:
            t, ref = _parse_time(a.value), time.fromisoformat(q.time_ref)
            value = float((t.hour * 60 + t.minute - ref.hour * 60 - ref.minute) % 1440)
        priors = [PriorValue(feature=e.feature, param=e.param, value=value, confidence=1.0,
                             question_id=q.id) for e in q.effects]
        if q.setting:
            settings[q.setting] = value
        return priors, settings, widen, 1.0

    chosen = [a.value] if q.answer == "choice" else list(a.value)
    confidence = min(q.options[o].confidence for o in chosen)
    for o in chosen:
        opt = q.options[o]
        if opt.confidence == 0:
            continue
        priors += [PriorValue(feature=e.feature, param=e.param, value=e.value,
                              confidence=opt.confidence, question_id=q.id) for e in opt.effects]
        for k, v in opt.settings.items():
            if isinstance(v, list):
                settings.setdefault(k, []).extend(v)
            else:
                settings[k] = v
        widen += opt.widen_sd
    return priors, settings, widen, confidence


# ---------------------------------------------------------------- profile

def build_profile(persona: Persona, bank: QuestionBank, scorer: Scorer, cfg: OnboardingConfig) -> OnboardingProfile:
    validate_persona(persona, bank)
    priors: list[PriorValue] = []
    settings: dict[str, Any] = {}
    widen: Counter[str] = Counter()
    sensitivities: dict[str, dict[str, list[Score]]] = {s: {} for s in STATES}
    first_signs: dict[str, list[str]] = {s: [] for s in STATES}
    texts: dict[str, str] = {}
    confidences: dict[str, float] = {}

    for a in persona.answers:
        q = bank[a.question_id]
        if a.text and a.text.strip():
            texts[q.id] = a.text.strip()

        if q.answer != "text":
            p, s, w, c = map_structured(q, a)
            priors += p
            widen.update(w)
            confidences[q.id] = c
            for k, v in s.items():
                if isinstance(v, list):
                    settings.setdefault(k, []).extend(v)
                else:
                    settings[k] = v
            continue

        if not q.scores_as:
            continue   # stored text only (confounders, helpers)
        result = scorer.score(q.id, a)
        scored = [sc for per_feature in result.values() for sc in per_feature.values() if sc is not None]
        confidences[q.id] = max((sc.confidence for sc in scored), default=0.0)

        for set_name, per_feature in result.items():
            for feature, sc in per_feature.items():
                if sc is None:
                    continue
                if q.scores_as == "sensitivity":
                    sensitivities[set_name].setdefault(feature, []).append(sc)
                elif q.scores_as == "first_signs":
                    if sc.value >= cfg.first_signs_min_a:
                        for state in STATES:
                            if feature not in first_signs[state]:
                                first_signs[state].append(feature)
                elif q.scores_as == "weekend_gap":
                    # (p_up - p_down) = s * c: an answer that is ambiguous about the direction gives ~0.
                    gap = (sc.p_up - sc.p_down) * cfg.weekend_max_gap[feature]
                    priors.append(PriorValue(feature=feature, param="weekend_gap", value=gap,
                                             confidence=sc.confidence, question_id=q.id))

    return OnboardingProfile(
        persona=persona.name,
        priors=priors,
        sensitivities=sensitivities,
        first_signs=first_signs,
        sd_widen_counts=dict(widen),
        settings=OnboardingSettings.model_validate(settings),
        texts=texts,
        confidences=confidences,
    )
