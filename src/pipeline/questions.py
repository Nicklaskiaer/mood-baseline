"""Question bank (config/questions.yaml) and NLI hypotheses (config/hypotheses.yaml)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .config import REPO_ROOT
from .contracts import FEATURES, QuestionType

QUESTIONS_PATH = REPO_ROOT / "config" / "questions.yaml"
HYPOTHESES_PATH = REPO_ROOT / "config" / "hypotheses.yaml"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Effect(_Strict):
    feature: str
    param: Literal["mean", "sd"]
    value: float | None = None   # None: taken from a number/time answer

    @model_validator(mode="after")
    def _known(self) -> "Effect":
        if self.feature not in FEATURES:
            raise ValueError(f"unknown feature {self.feature!r}")
        return self


class Option(_Strict):
    label: str
    confidence: float = Field(default=1.0, ge=0, le=1)
    effects: list[Effect] = Field(default_factory=list)
    settings: dict[str, Any] = Field(default_factory=dict)
    widen_sd: list[str] = Field(default_factory=list)


class Question(_Strict):
    id: str
    wording: str
    followup: str | None = None
    type: QuestionType
    role: Literal["A", "B", "C", "D", "E"]
    answer: Literal["number", "time", "choice", "multi_choice", "text"]
    range: tuple[float, float] | None = None
    time_ref: str | None = None
    effects: list[Effect] = Field(default_factory=list)
    setting: str | None = None
    options: dict[str, Option] = Field(default_factory=dict)
    hypothesis_sets: list[str] = Field(default_factory=list)
    target_features: list[str] = Field(default_factory=list)
    scores_as: Literal["sensitivity", "first_signs", "weekend_gap"] | None = None

    @model_validator(mode="after")
    def _consistent(self) -> "Question":
        free_text = self.type in ("C", "C+F")
        if free_text != (self.answer == "text"):
            raise ValueError(f"{self.id}: C/C+F questions (and only those) take text answers")
        if self.answer in ("choice", "multi_choice") and not self.options:
            raise ValueError(f"{self.id}: choice question without options")
        if self.answer == "time" and self.time_ref is None:
            raise ValueError(f"{self.id}: time question needs time_ref")
        if not (bool(self.hypothesis_sets) == bool(self.target_features) == bool(self.scores_as)):
            raise ValueError(f"{self.id}: hypothesis_sets, target_features and scores_as go together")
        unknown = set(self.target_features) - set(FEATURES)
        if unknown:
            raise ValueError(f"{self.id}: unknown target features {sorted(unknown)}")
        return self


class QuestionBank(_Strict):
    questions: list[Question]

    @model_validator(mode="after")
    def _unique(self) -> "QuestionBank":
        ids = [q.id for q in self.questions]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate question ids")
        return self

    def __getitem__(self, qid: str) -> Question:
        for q in self.questions:
            if q.id == qid:
                return q
        raise KeyError(qid)

    def __contains__(self, qid: object) -> bool:
        return any(q.id == qid for q in self.questions)


class Hypothesis(_Strict):
    """Either a directional pair (up/down) or one direction-free sentence (any)."""

    up: str | None = None
    down: str | None = None
    any: str | None = None

    @model_validator(mode="after")
    def _shape(self) -> "Hypothesis":
        if (self.any is None) == (self.up is None or self.down is None):
            raise ValueError("give either both up and down, or only any")
        if self.any is not None and (self.up or self.down):
            raise ValueError("give either both up and down, or only any")
        return self


Hypotheses = dict[str, dict[str, Hypothesis]]   # set -> feature -> sentences


def load_bank(path: Path | str = QUESTIONS_PATH) -> QuestionBank:
    with open(path, encoding="utf-8") as f:
        return QuestionBank.model_validate(yaml.safe_load(f))


def load_hypotheses(path: Path | str = HYPOTHESES_PATH) -> Hypotheses:
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    out: Hypotheses = {}
    for set_name, feats in raw.items():
        unknown = set(feats) - set(FEATURES)
        if unknown:
            raise ValueError(f"hypotheses[{set_name}]: unknown features {sorted(unknown)}")
        out[set_name] = {f: Hypothesis.model_validate(h) for f, h in feats.items()}
    return out


def check_bank_against_hypotheses(bank: QuestionBank, hyps: Hypotheses) -> None:
    """Every (set, target feature) a question asks for must have a hypothesis pair."""
    for q in bank.questions:
        for s in q.hypothesis_sets:
            if s not in hyps:
                raise ValueError(f"{q.id}: unknown hypothesis set {s!r}")
            missing = set(q.target_features) - set(hyps[s])
            if missing:
                raise ValueError(f"{q.id}: no hypotheses in {s!r} for {sorted(missing)}")
