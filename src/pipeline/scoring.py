"""Zero-shot scoring of free-text answers to per-feature scores in [0, 1].

Runs a local NLI model (no answers leave the machine). For each feature:
  p_up / p_down = max entailment probability over the answer's sentences
  a = max(p_down, p_up),  s = -1 if p_down > p_up else +1,  c = |p_down - p_up|
Direction-free hypotheses ("any") give a = p, s = +1, c = 0; only a is meaningful there.
Only features a question is mapped to are scored; all others are None (never 0.5).

The `Scorer` protocol keeps this swappable (e.g. for an LLM-based scorer later).
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Protocol

import numpy as np

from .config import ScoringConfig
from .contracts import FEATURES, Answer, Score
from .questions import Hypotheses, QuestionBank, check_bank_against_hypotheses

ScoreResult = dict[str, dict[str, Score | None]]   # hypothesis set -> feature -> score


class Scorer(Protocol):
    def score(self, question_id: str, answer: Answer) -> ScoreResult: ...


_SPLIT = re.compile(r"(?<=[.!?;])\s+|\n+")


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SPLIT.split(text) if s and s.strip()]


@lru_cache(maxsize=2)
def _load_model(name: str, device: str, local_files_only: bool = True):
    # Imported lazily: torch/transformers are heavy and only needed for free text.
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    tok = AutoTokenizer.from_pretrained(name, local_files_only=local_files_only)
    model = AutoModelForSequenceClassification.from_pretrained(name, local_files_only=local_files_only)
    model = model.to(device).eval()
    labels = {v.lower(): k for k, v in model.config.id2label.items()}
    return tok, model, labels["entailment"], torch


class NLIScorer:
    def __init__(self, bank: QuestionBank, hypotheses: Hypotheses, cfg: ScoringConfig):
        check_bank_against_hypotheses(bank, hypotheses)
        self.bank, self.hypotheses, self.cfg = bank, hypotheses, cfg
        self._cache: dict[tuple[str, str], float] = {}

    # ------------------------------------------------------------ model

    def entailment(self, premises: list[str], hypotheses: list[str]) -> np.ndarray:
        """P(entailment) for every premise x hypothesis pair, shape (len(premises), len(hypotheses))."""
        pairs = [(p, h) for p in premises for h in hypotheses]
        todo = [pair for pair in dict.fromkeys(pairs) if pair not in self._cache]
        if todo:
            tok, model, ent, torch = _load_model(self.cfg.model, self.cfg.device, self.cfg.local_files_only)
            for i in range(0, len(todo), self.cfg.batch_size):
                batch = todo[i : i + self.cfg.batch_size]
                enc = tok([p for p, _ in batch], [h for _, h in batch], padding=True,
                          truncation=True, return_tensors="pt").to(self.cfg.device)
                with torch.no_grad():
                    probs = model(**enc).logits.softmax(dim=-1)[:, ent].cpu().numpy()
                self._cache.update(zip(batch, probs.tolist()))
        return np.array([self._cache[p] for p in pairs]).reshape(len(premises), len(hypotheses))

    # ------------------------------------------------------------ scoring

    def score_text(self, text: str, set_name: str, features: list[str], question_id: str) -> dict[str, Score]:
        sentences = split_sentences(text)
        if not sentences:
            return {}
        hyps = self.hypotheses[set_name]
        # Direction-free hypotheses use the same sentence for both: a = p, s = +1, c = 0.
        sentences_up = [hyps[f].up or hyps[f].any for f in features]
        sentences_down = [hyps[f].down or hyps[f].any for f in features]
        ent = self.entailment(sentences, sentences_up + sentences_down).max(axis=0)
        out = {}
        for i, f in enumerate(features):
            p_up, p_down = float(ent[i]), float(ent[len(features) + i])
            out[f] = Score(
                value=max(p_up, p_down),
                direction=-1 if p_down > p_up else 1,
                confidence=abs(p_down - p_up),
                question_id=question_id,
                p_up=p_up,
                p_down=p_down,
            )
        return out

    def score(self, question_id: str, answer: Answer) -> ScoreResult:
        q = self.bank[question_id]
        text = answer.text or ""
        result: ScoreResult = {}
        for set_name in q.hypothesis_sets:
            scored = self.score_text(text, set_name, q.target_features, question_id)
            result[set_name] = {f: scored.get(f) for f in FEATURES}
        return result


def download_model(cfg: ScoringConfig) -> None:
    """One-time download of the model weights (the only network access scoring needs)."""
    _load_model(cfg.model, "cpu", False)
