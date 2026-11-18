"""Typed access to config/pipeline.yaml. Unknown keys fail loudly."""

from __future__ import annotations

from datetime import date, time
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = REPO_ROOT / "config" / "pipeline.yaml"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def _parse_window(v: list[str | time]) -> tuple[time, time]:
    start, end = (x if isinstance(x, time) else time.fromisoformat(x) for x in v)
    return start, end


class DataConfig(_Strict):
    raw_path: Path
    features_path: Path
    figures_dir: Path
    onboarding_date: date
    source_map: dict[str, str]
    heart_rate_valid_bpm: tuple[float, float]
    step_block_max_s: float = Field(gt=0)


class WearConfig(_Strict):
    max_gap_min: float = Field(gt=0)
    night_window: tuple[time, time]
    min_night_wear_h: float = Field(ge=0)
    min_day_wear_h: float = Field(ge=0)

    _w = field_validator("night_window", mode="before")(_parse_window)


class SleepConfig(_Strict):
    merge_gap_min: float = Field(ge=0)
    night_onset_window: tuple[time, time]
    min_main_session_h: float = Field(ge=0)
    awakening_min_gap_min: float = Field(gt=0)

    _w = field_validator("night_onset_window", mode="before")(_parse_window)


class ActivityConfig(_Strict):
    phone_carried_min_steps: float = Field(ge=0)


class RollingConfig(_Strict):
    window_days: int = Field(ge=2)
    min_valid_days: int = Field(ge=2)


class FeatureConfig(_Strict):
    weekend_days: list[int]
    wear: WearConfig
    sleep: SleepConfig
    activity: ActivityConfig
    rolling: RollingConfig


class OnboardingConfig(_Strict):
    reliability: dict[Literal["S", "S+F", "C", "C+F"], float]
    first_signs_min_a: float = Field(ge=0, le=1)
    weekend_max_gap: dict[str, float]


class ScoringConfig(_Strict):
    model: str
    device: str
    local_files_only: bool
    batch_size: int = Field(ge=1)
    separation_margin: float = Field(ge=0, le=1)


class BaselineConfig(_Strict):
    k_base: dict[str, float]
    k_base_default: float = Field(gt=0)
    population_reliability: float = Field(gt=0, le=1)
    lambda_min: float = Field(ge=0, lt=1)
    include_mean_uncertainty: bool
    min_answer_confidence: float = Field(ge=0, le=1)
    substance_sd_factor: float = Field(ge=1)
    substance_sd_cap: float = Field(ge=1)
    wear_k_multiplier: dict[Literal["always", "mostly", "sometimes", "never"], float]
    weight_reported_episode: float = Field(ge=0, le=1)
    reported_episode_days: int = Field(ge=0)
    weight_confounder: float = Field(ge=0, le=1)
    weight_treatment_settling: float = Field(ge=0, le=1)
    treatment_settling_days: int = Field(ge=0)
    min_days_for_spread: int = Field(ge=2)
    sensor_only_warmup_days: int = Field(ge=1)
    delay_days: int = Field(ge=0)
    window_days: int = Field(ge=0)

    def k_base_for(self, feature: str) -> float:
        return self.k_base.get(feature, self.k_base_default)


class DeviationConfig(_Strict):
    tau_min: float = Field(gt=0)
    tau_max: float = Field(gt=0)
    first_signs_boost: float = Field(ge=1)
    min_total_confidence: float = Field(ge=0)
    min_direction_confidence: float = Field(ge=0, le=1)
    excess_cap: float = Field(gt=0)
    min_available_weight: float = Field(ge=0, le=1)
    adherence_needs_behaviour: bool
    adherence_in_score: bool
    sensitivity_off_w: float = Field(ge=0, le=1)
    k_w: float = Field(gt=0)


class AlertSpeed(_Strict):
    alpha: float = Field(gt=0, le=1)
    k: int = Field(ge=1)
    n: int = Field(ge=1)
    cooldown_days: int = Field(ge=0)


class AlertConfig(_Strict):
    threshold: float = Field(gt=0)
    default_onset_speed: Literal["fast", "slow"]
    fast: AlertSpeed
    slow: AlertSpeed
    top_features: int = Field(ge=1)
    suppress_tagged_days: bool
    one_message_per_window: bool


class EventChange(_Strict):
    add: float | None = None
    mul: float | None = None


class EventSpec(_Strict):
    duration_days: tuple[int, int]
    ramp_days: int = Field(ge=0)
    changes: dict[str, EventChange]


class SimulationConfig(_Strict):
    seed: int
    events: dict[str, EventSpec]
    episode_types: list[str]
    confounder_types: list[str]
    start_days: list[int]
    confounder_start_days: list[int]
    repeats: int = Field(ge=1)
    start_jitter_days: int = Field(ge=0)
    min_valid_share: float = Field(ge=0, le=1)
    max_shift_days: int = Field(ge=0)
    detection_grace_days: int = Field(ge=0)
    post_days: int = Field(ge=1)
    calibration_grid: list[float]
    target_false_alerts_per_30d: float = Field(gt=0)
    calibration_split_day: int = Field(ge=1)
    magnitude_scales: list[float]
    ci_level: float = Field(gt=0, lt=1)
    workers: int = Field(ge=0)


class PipelineConfig(_Strict):
    data: DataConfig
    features: FeatureConfig
    onboarding: OnboardingConfig
    scoring: ScoringConfig
    baseline: BaselineConfig
    deviation: DeviationConfig
    alerts: AlertConfig
    simulation: SimulationConfig

    def resolve(self, p: Path) -> Path:
        """Relative paths in the config are relative to the repo root."""
        return p if p.is_absolute() else REPO_ROOT / p


def load_config(path: Path | str = DEFAULT_CONFIG) -> PipelineConfig:
    with open(path, encoding="utf-8") as f:
        return PipelineConfig.model_validate(yaml.safe_load(f))
