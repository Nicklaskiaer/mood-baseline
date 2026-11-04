"""Daily features and validity flags from the clean record tables.

Day conventions:
- Activity, wear and phone features use calendar days (midnight to midnight).
- Sleep uses noon-to-noon windows: a night belongs to the day it ends on. A night
  is assigned by the start time of its sessions, so a late wake-up after 12:00
  does not split it.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from .config import FeatureConfig
from .contracts import FEATURES, GROUPS, DailyFeatures
from .load import RawTables

MIN_PER_DAY = 1440
ONSET_ANCHOR = time(18, 0)  # sleep_onset = minutes after 18:00 the evening before


# ---------------------------------------------------------------- wear

def wear_minutes(hr_times: pd.Series, t0: datetime, n_days: int, max_gap_min: float) -> np.ndarray:
    """Boolean per-minute wear array starting at t0 (midnight).

    A minute is worn if it has an HR sample, or lies between two samples at most
    `max_gap_min` apart.
    """
    n = n_days * MIN_PER_DAY
    idx = ((hr_times - t0) // pd.Timedelta(minutes=1)).to_numpy(dtype=np.int64)
    idx = np.unique(idx[(idx >= 0) & (idx < n)])
    worn = np.zeros(n, dtype=bool)
    worn[idx] = True
    if len(idx) > 1:
        a, b = idx[:-1], idx[1:]
        fill = (b - a) <= max_gap_min
        delta = np.zeros(n + 1, dtype=np.int64)
        np.add.at(delta, a[fill], 1)
        np.add.at(delta, b[fill], -1)
        worn |= np.cumsum(delta)[:n] > 0
    return worn


def _window_slice(day_offset: int, start: time, end: time) -> slice:
    """Minute slice for a day's window; a window with start > end begins the evening before."""
    s = start.hour * 60 + start.minute
    e = end.hour * 60 + end.minute
    base = day_offset * MIN_PER_DAY
    if s > e:
        return slice(base - MIN_PER_DAY + s, base + e)
    return slice(base + s, base + e)


# ---------------------------------------------------------------- sleep

def _in_window(t: pd.Timestamp, start: time, end: time) -> bool:
    tt = t.time()
    return (tt >= start or tt < end) if start > end else (start <= tt < end)


def sleep_nights(sleep: pd.DataFrame, cfg: FeatureConfig) -> pd.DataFrame:
    """One row per night (indexed by the date the night ends on).

    Columns: sleep_duration (h), sleep_onset (min after 18:00), wake_time (min after 00:00),
    night_awakenings, longest_session_h.
    """
    sc = cfg.sleep
    is_asleep = sleep["stage"].astype("string").str.startswith("asleep").fillna(False)
    seg = sleep[(sleep["device"] == "watch") & is_asleep]
    seg = seg.sort_values("start").reset_index(drop=True)
    cols = ["sleep_duration", "sleep_onset", "wake_time", "night_awakenings", "longest_session_h"]
    if seg.empty:
        return pd.DataFrame(columns=cols, index=pd.DatetimeIndex([], name="date"))

    # Merge asleep segments into sessions.
    gap = (seg["start"] - seg["end"].shift()).dt.total_seconds() / 60
    seg["session"] = (gap.isna() | (gap > sc.merge_gap_min)).cumsum()
    seg["asleep_h"] = (seg["end"] - seg["start"]).dt.total_seconds() / 3600
    sessions = seg.groupby("session").agg(
        start=("start", "min"), end=("end", "max"), asleep_h=("asleep_h", "sum")
    )

    # Keep night sessions; assign each to the noon-to-noon window it starts in.
    lo, hi = sc.night_onset_window
    sessions = sessions[sessions["start"].map(lambda t: _in_window(t, lo, hi))]
    sessions["night"] = (sessions["start"] + pd.Timedelta(hours=12)).dt.normalize()
    seg = seg[seg["session"].isin(sessions.index)].copy()
    seg["night"] = seg["session"].map(sessions["night"])

    rows = {}
    for night, ss in sessions.groupby("night"):
        segs = seg[seg["night"] == night]
        gaps = (segs["start"] - segs["end"].shift()).dt.total_seconds() / 60
        anchor = night - pd.Timedelta(days=1) + pd.Timedelta(hours=ONSET_ANCHOR.hour)
        rows[night] = {
            "sleep_duration": ss["asleep_h"].sum(),
            "sleep_onset": (ss["start"].min() - anchor).total_seconds() / 60,
            "wake_time": (ss["end"].max() - night).total_seconds() / 60,
            "night_awakenings": float((gaps >= sc.awakening_min_gap_min).sum()),
            "longest_session_h": (ss["end"] - ss["start"]).dt.total_seconds().max() / 3600,
        }
    out = pd.DataFrame.from_dict(rows, orient="index", columns=cols)
    out.index = pd.DatetimeIndex(out.index, name="date")
    return out


# ---------------------------------------------------------------- activity

def daily_steps(steps: pd.DataFrame, device: str) -> pd.DataFrame:
    """Daily step total and step-weighted mean hour (by block midpoint) for one device."""
    s = steps[steps["device"] == device]
    if s.empty:
        return pd.DataFrame(columns=["steps", "activity_timing"], index=pd.DatetimeIndex([], name="date"))
    mid = s["start"] + (s["end"] - s["start"]) / 2
    hour = mid.dt.hour + mid.dt.minute / 60 + mid.dt.second / 3600
    df = pd.DataFrame({"date": s["start"].dt.normalize(), "steps": s["steps"], "wh": s["steps"] * hour})
    g = df.groupby("date").sum()
    g["activity_timing"] = g["wh"] / g["steps"].where(g["steps"] > 0)
    return g[["steps", "activity_timing"]]


# ---------------------------------------------------------------- assemble

def build_features(raw: RawTables, cfg: FeatureConfig, start: date, end: date | None = None) -> pd.DataFrame:
    """One row per date from `start` to `end` (inclusive; default: last date with data)."""
    if end is None:
        last = [raw.heart_rate["time"].max(), raw.steps["end"].max(), raw.sleep["end"].max()]
        end = max(t for t in last if pd.notna(t)).date()
    days = pd.date_range(start, end, freq="D", name="date").as_unit("ns")
    df = pd.DataFrame(index=days)

    # Wear: per-minute array starting the midnight before `start` (night window reaches back).
    t0 = datetime.combine(start - timedelta(days=1), time(0))
    worn = wear_minutes(raw.heart_rate["time"], t0, len(days) + 1, cfg.wear.max_gap_min)
    per_day = worn.reshape(-1, MIN_PER_DAY).sum(axis=1)[1:] / 60
    w0, w1 = cfg.wear.night_window
    night_h = np.array([worn[_window_slice(i + 1, w0, w1)].sum() / 60 for i in range(len(days))])
    df["watch_wear_hours"] = per_day
    df["watch_worn_at_night"] = (night_h >= cfg.wear.min_night_wear_h).astype(float)

    # Sleep.
    nights = sleep_nights(raw.sleep, cfg).reindex(days)
    for c in ["sleep_duration", "sleep_onset", "wake_time", "night_awakenings"]:
        df[c] = nights[c]
    has_main = nights["longest_session_h"] >= cfg.sleep.min_main_session_h
    df["valid_sleep"] = has_main.fillna(False).astype(bool) & (df["watch_worn_at_night"] == 1)

    # Activity (watch). A worn day with no step records at all is a sync gap
    # (HR present, steps missing), not a day without movement, so it is invalid.
    act = daily_steps(raw.steps, "watch").reindex(days)
    has_records = act["steps"].notna()
    df["steps"] = act["steps"].fillna(0.0).astype(float)
    df["activity_timing"] = act["activity_timing"]
    df["valid_activity"] = (df["watch_wear_hours"] >= cfg.wear.min_day_wear_h) & has_records

    # Mobility (phone): distance only counts on days the phone was carried.
    phone_steps = daily_steps(raw.steps, "phone").reindex(days)["steps"].fillna(0.0)
    dist = raw.distance[raw.distance["device"] == "phone"]
    df["distance"] = dist.groupby(dist["start"].dt.normalize())["km"].sum().reindex(days).fillna(0.0)
    df["valid_mobility"] = phone_steps >= cfg.activity.phone_carried_min_steps

    # Adherence is always observed (not wearing the watch is itself the signal).
    df["valid_adherence"] = True

    add_rolling(df, cfg)

    df["day_type"] = np.where(days.weekday.isin(cfg.weekend_days), "weekend", "weekday")
    df["wear_hours"] = df["watch_wear_hours"]
    df["worn_at_night"] = df["watch_worn_at_night"] == 1
    df[FEATURES] = df[FEATURES].astype(float)
    cols = ["day_type", *FEATURES, *[f"valid_{g}" for g in GROUPS], "wear_hours", "worn_at_night"]
    return df[cols]


def add_rolling(df: pd.DataFrame, cfg: FeatureConfig) -> pd.DataFrame:
    """(Re)compute the rolling variability features over valid days only (in place)."""
    r = cfg.rolling
    onset = df["sleep_onset"].where(df["valid_sleep"])
    steps = df["steps"].where(df["valid_activity"])
    df["sleep_variability"] = onset.rolling(r.window_days, min_periods=r.min_valid_days).std()
    df["activity_variability"] = steps.rolling(r.window_days, min_periods=r.min_valid_days).std()
    return df


# ---------------------------------------------------------------- contract and I/O

def to_daily_features(df: pd.DataFrame) -> list[DailyFeatures]:
    out = []
    for d, row in df.iterrows():
        out.append(DailyFeatures(
            date=d.date(),
            day_type=row["day_type"],
            features={f: row[f] for f in FEATURES},
            valid={g: bool(row[f"valid_{g}"]) for g in GROUPS},
            wear_hours=float(row["wear_hours"]),
            worn_at_night=bool(row["worn_at_night"]),
        ))
    return out


def save_features(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path)


def load_features(path: Path) -> pd.DataFrame:
    df = pd.read_parquet(path)
    df.index = pd.DatetimeIndex(df.index, name="date").as_unit("ns")
    return df

