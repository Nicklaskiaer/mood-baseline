"""Load the flattened Apple Health CSV into clean internal tables.

Raw data is read-only. Device names are mapped to generic labels ("watch", "phone")
so personal names in `sourceName` never reach processed data.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

from .config import DataConfig

_TIME_FMT = "%Y-%m-%d %I:%M:%S %p"
_USECOLS = ["type", "sourceName", "m_startDate", "m_startTime", "m_endDate", "m_endTime", "value"]


@dataclass(frozen=True)
class RawTables:
    """Clean, typed record tables. Times are local wall-clock (naive datetimes).

    sleep:      start, end, stage ("asleep_core", "asleep_deep", "asleep_rem", "awake", "in_bed"), device
    steps:      start, end, steps, device
    heart_rate: time, bpm                (watch only, deduplicated)
    distance:   start, end, km, device
    """

    sleep: pd.DataFrame
    steps: pd.DataFrame
    heart_rate: pd.DataFrame
    distance: pd.DataFrame


_SLEEP_STAGES = {
    "AsleepCore": "asleep_core",
    "AsleepDeep": "asleep_deep",
    "AsleepREM": "asleep_rem",
    "AsleepUnspecified": "asleep_unspecified",
    "Asleep": "asleep_unspecified",
    "Awake": "awake",
    "InBed": "in_bed",
}


def map_device(source: pd.Series, source_map: dict[str, str]) -> pd.Series:
    out = pd.Series("other", index=source.index, dtype="object")
    for needle, label in source_map.items():
        out[source.str.contains(needle, regex=False, na=False)] = label
    return out


def _parse_times(df: pd.DataFrame) -> pd.DataFrame:
    start = pd.to_datetime(df["m_startDate"] + " " + df["m_startTime"], format=_TIME_FMT)
    end = pd.to_datetime(df["m_endDate"] + " " + df["m_endTime"], format=_TIME_FMT)
    return df.assign(start=start, end=end)


def load_raw(cfg: DataConfig, path: Path | None = None) -> RawTables:
    """Read the CSV and return clean tables, trimmed to the onboarding cutoff.

    Cutoff: noon of the day before onboarding, so the first feature day can have
    its night (noon-to-noon window) but nothing earlier is ever loaded.
    """
    path = Path(path or cfg.raw_path)
    df = pd.read_csv(path, usecols=_USECOLS, dtype=str, keep_default_na=False)
    df = df[df["type"].isin(["SleepAnalysis", "StepCount", "HeartRate", "DistanceWalkingRunning"])]
    df = _parse_times(df)
    df["device"] = map_device(df["sourceName"], cfg.source_map)
    df = df.drop(columns=["sourceName", "m_startDate", "m_startTime", "m_endDate", "m_endTime"])

    cutoff = datetime.combine(cfg.onboarding_date, datetime.min.time()) - timedelta(hours=12)
    df = df[(df["start"] >= cutoff) & (df["end"] >= df["start"])]
    return RawTables(
        sleep=_clean_sleep(df[df["type"] == "SleepAnalysis"]),
        steps=_drop_overlapping_summaries(
            _clean_numeric(df[df["type"] == "StepCount"], "steps"), cfg.step_block_max_s
        ),
        heart_rate=_clean_hr(df[df["type"] == "HeartRate"], cfg.heart_rate_valid_bpm),
        distance=_clean_numeric(df[df["type"] == "DistanceWalkingRunning"], "km"),
    )


def _clean_sleep(df: pd.DataFrame) -> pd.DataFrame:
    stage = df["value"].map(_SLEEP_STAGES)
    out = pd.DataFrame({"start": df["start"], "end": df["end"], "stage": stage, "device": df["device"]})
    out = out.dropna(subset=["stage"]).drop_duplicates()
    return out.sort_values("start").reset_index(drop=True)


def _clean_numeric(df: pd.DataFrame, name: str) -> pd.DataFrame:
    val = pd.to_numeric(df["value"], errors="coerce")
    out = pd.DataFrame({"start": df["start"], "end": df["end"], name: val, "device": df["device"]})
    out = out[out[name].notna() & (out[name] >= 0)].drop_duplicates()
    return out.sort_values("start").reset_index(drop=True)


def _clean_hr(df: pd.DataFrame, valid_range: tuple[float, float]) -> pd.DataFrame:
    df = df[df["device"] == "watch"]
    bpm = pd.to_numeric(df["value"], errors="coerce")
    out = pd.DataFrame({"time": df["start"], "bpm": bpm})
    lo, hi = valid_range
    out = out[out["bpm"].between(lo, hi)]
    # Exact duplicate timestamps exist in the export; keep one sample per timestamp.
    out = out.drop_duplicates(subset="time")
    return out.sort_values("time").reset_index(drop=True)


def _drop_overlapping_summaries(steps: pd.DataFrame, block_max_s: float) -> pd.DataFrame:
    """Drop step records longer than one block that overlap another record of the same device.

    These are workout summaries laid over the regular blocks; keeping them double-counts.
    """
    keep = pd.Series(True, index=steps.index)
    for _, g in steps.groupby("device"):
        long = g[(g["end"] - g["start"]).dt.total_seconds() > block_max_s]
        for i, row in long.iterrows():
            others = g.drop(index=i)
            if ((others["start"] < row["end"]) & (others["end"] > row["start"])).any():
                keep[i] = False
    return steps[keep].reset_index(drop=True)
