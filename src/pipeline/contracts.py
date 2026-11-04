"""Data contracts passed between modules. Later phases add Score, FeatureProfile, DailyResult."""

from __future__ import annotations

import math
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

# Feature name -> group. The group decides which valid_<group> flag applies.
FEATURE_GROUPS: dict[str, str] = {
    "sleep_duration": "sleep",       # hours
    "sleep_onset": "sleep",          # minutes after 18:00 of the previous day
    "wake_time": "sleep",            # minutes after 00:00 of the day
    "night_awakenings": "sleep",     # count
    "sleep_variability": "sleep",    # minutes, rolling SD of sleep_onset
    "steps": "activity",             # steps/day (watch)
    "activity_timing": "activity",   # hour, step-weighted mean
    "activity_variability": "activity",  # steps, rolling SD
    "distance": "mobility",          # km/day (phone)
    "watch_wear_hours": "adherence",  # hours
    "watch_worn_at_night": "adherence",  # 0/1
}
FEATURES: list[str] = list(FEATURE_GROUPS)
GROUPS: list[str] = sorted(set(FEATURE_GROUPS.values()))


class DailyFeatures(BaseModel):
    """One day of features. A feature is None when it could not be computed."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    date: date
    day_type: Literal["weekday", "weekend"]
    features: dict[str, float | None]
    valid: dict[str, bool]           # group -> valid flag
    wear_hours: float = Field(ge=0, le=24)
    worn_at_night: bool
    tags: list[str] = Field(default_factory=list)  # confounder tags (simulation / user)

    @field_validator("features")
    @classmethod
    def _known_features(cls, v: dict[str, float | None]) -> dict[str, float | None]:
        unknown = set(v) - set(FEATURES)
        if unknown:
            raise ValueError(f"unknown features: {sorted(unknown)}")
        # NaN from pandas means "missing"; store it as None.
        return {k: (None if x is None or (isinstance(x, float) and math.isnan(x)) else float(x))
                for k, x in v.items()}

    @field_validator("valid")
    @classmethod
    def _known_groups(cls, v: dict[str, bool]) -> dict[str, bool]:
        if set(v) != set(GROUPS):
            raise ValueError(f"valid flags must cover exactly {GROUPS}, got {sorted(v)}")
        return v

    def value(self, feature: str) -> float | None:
        """Feature value, or None if missing or its group is invalid that day."""
        if not self.valid[FEATURE_GROUPS[feature]]:
            return None
        return self.features.get(feature)


# ---------------------------------------------------------------- onboarding

State = Literal["mania", "depression"]
STATES: tuple[str, ...] = ("mania", "depression")
QuestionType = Literal["S", "S+F", "C", "C+F"]


class Answer(BaseModel):
    """One onboarding answer as stored in a persona fixture."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    question_id: str
    type: QuestionType
    value: float | str | list[str] | None = None   # structured part (number, "HH:MM", option id(s))
    text: str | None = None                         # free text (C) or follow-up text (S+F, C+F)


class Persona(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    description: str
    answers: list[Answer]

    @field_validator("answers")
    @classmethod
    def _unique(cls, v: list[Answer]) -> list[Answer]:
        ids = [a.question_id for a in v]
        dupes = {i for i in ids if ids.count(i) > 1}
        if dupes:
            raise ValueError(f"duplicate answers for {sorted(dupes)}")
        return v


class Score(BaseModel):
    """Free-text score for one feature: sensitivity a, direction s, confidence c."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    value: float = Field(ge=0, le=1)        # a = max(p_down, p_up)
    direction: Literal[-1, 1]               # s
    confidence: float = Field(ge=0, le=1)   # c = |p_down - p_up|
    question_id: str
    p_up: float = Field(ge=0, le=1)
    p_down: float = Field(ge=0, le=1)


class PriorValue(BaseModel):
    """A self-reported starting value for one feature parameter."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    feature: str
    param: Literal["mean", "sd", "weekend_gap"]
    value: float
    confidence: float = Field(ge=0, le=1)
    question_id: str


Frequency = Literal["always", "mostly", "sometimes", "never"]


class OnboardingSettings(BaseModel):
    """Non-feature settings from structured answers. None = not answered or not sure."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    onset_speed: Literal["fast", "slow"] | None = None
    mood_state: Literal["stable", "low", "high", "mixed"] | None = None
    treatment_recent_change: bool | None = None
    wears_watch_daily: Frequency | None = None
    sleeps_with_watch: Frequency | None = None
    carries_phone: Frequency | None = None
    substances: list[str] = Field(default_factory=list)
    age: float | None = None
    bipolar_type: Literal["bipolar_1", "bipolar_2", "depression"] | None = None
    communication_style: Literal["direct", "gentle", "brief"] | None = None
    show_data: bool | None = None
    follow_up: bool | None = None


class OnboardingProfile(BaseModel):
    """Everything onboarding produces; the baseline turns it into the day-0 FeatureProfile."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    persona: str
    priors: list[PriorValue]                              # role A
    sensitivities: dict[str, dict[str, list[Score]]]      # state -> feature -> scores (role B)
    first_signs: dict[str, list[str]]                     # state -> features with the "appears first" boost
    sd_widen_counts: dict[str, int]                       # feature -> number of substances affecting it
    settings: OnboardingSettings                          # roles B (onset), C, D, E
    texts: dict[str, str]                                 # question_id -> free text kept for context/messages
    confidences: dict[str, float]                         # question_id -> answer confidence (0 = not sure)

    def prior(self, feature: str, param: str) -> PriorValue | None:
        for p in self.priors:
            if p.feature == feature and p.param == param:
                return p
        return None


# ---------------------------------------------------------------- baseline

DayType = Literal["weekday", "weekend"]
BaselineMode = Literal["blended", "sr_only", "sensor_only"]


class SelfReportPart(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    sr: float                       # SR_f, starting mean
    sr_sigma: float = Field(gt=0)   # SR_sigma,f, starting spread (after substance widening)
    k: float = Field(gt=0)          # days of data the self-report is worth
    source_mean: Literal["answer", "population"]
    source_sigma: Literal["answer", "population"]


class SensorPart(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    x_bar: float | None             # weighted median of past valid days (None before any)
    s: float | None                 # robust SD (None before min_days_for_spread)
    n_eff: float = Field(ge=0)      # sum of day weights
    n_days: int = Field(ge=0)       # number of contributing days


class StateSensitivity(BaseModel):
    """Per-state sensitivity, tolerance band and expected direction for one feature."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    w: float = Field(ge=0, le=1)
    s: Literal[-1, 1]
    tau: float


class FeatureProfile(BaseModel):
    """Baseline for one feature and day type, as known at the start of `as_of` (days before it only)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    feature: str
    day_type: DayType
    as_of: date
    enabled: bool                   # False: feature gated off (e.g. phone not carried)
    mode: BaselineMode
    self_report: SelfReportPart
    sensor: SensorPart
    lam: float | None               # None: no baseline yet (sensor_only before warm-up)
    mu: float | None
    sigma: float | None
    sigma_eff: float | None
    sensitivity: dict[str, StateSensitivity] | None = None   # set when profile_at gets sensitivities


# ---------------------------------------------------------------- deviation and alerts

class Contribution(BaseModel):
    """One feature's part in a state's score, summarised over the alert window."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    feature: str
    z: float                        # latest z in the window
    direction: Literal[-1, 1]       # direction of the change (= expected s on exceeding days)
    contribution: float             # mean w * capped excess over the window
    diff: float                     # mean (x - mu) on exceeding days, feature units
    mu: float                       # baseline on the latest exceeding day
    days_exceeding: int             # days in the window outside the band in direction s
    window_days: int


class DailyResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    date: date
    z: dict[str, float | None]
    d_raw: dict[str, float | None]      # state -> D_t (None: too little data that day)
    d_smooth: dict[str, float | None]
    alert: dict[str, bool]
    top_features: dict[str, list[Contribution]]   # filled for states that alert that day


class AlertRecord(BaseModel):
    """Written to outputs/alerts.jsonl. `pattern` is internal and never shown to the user."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    persona: str
    date: date
    pattern: Literal["mania_like", "depression_like"]
    score: float
    top_features: list[Contribution]
    message: str
