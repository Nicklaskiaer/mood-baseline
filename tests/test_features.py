from datetime import date

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from pipeline.contracts import FEATURES, DailyFeatures
from pipeline.features import build_features, load_features, save_features, to_daily_features

from conftest import hr_every, make_raw, with_features

D0 = date(2023, 5, 8)  # a Monday


def build(raw, cfg, start=D0, end=None):
    return build_features(raw, cfg.features, start, end or start)


def night_hr(day_before: str, day: str):
    """Watch worn 22:00 the evening before until 10:00 (12 h, passes the 4 h night threshold)."""
    return hr_every(f"{day_before} 22:00", f"{day} 10:00")


# ---------------------------------------------------------------- sleep

def test_basic_night_values(cfg):
    raw = make_raw(hr=night_hr("2023-05-07", "2023-05-08"),
                   sleep=[("2023-05-07 23:30", "2023-05-08 07:00", "asleep_core")])
    row = build(raw, cfg).iloc[0]
    assert row["sleep_duration"] == pytest.approx(7.5)
    assert row["sleep_onset"] == 330          # 23:30 is 330 min after 18:00
    assert row["wake_time"] == 420            # 07:00
    assert row["night_awakenings"] == 0
    assert row["valid_sleep"]


def test_night_belongs_to_day_it_ends_on_and_naps_are_ignored(cfg):
    raw = make_raw(
        hr=night_hr("2023-05-07", "2023-05-08"),
        sleep=[("2023-05-08 01:00", "2023-05-08 07:00", "asleep_core"),   # after midnight -> 05-08
               ("2023-05-08 14:00", "2023-05-08 15:30", "asleep_core")],  # afternoon nap -> ignored
    )
    df = build(raw, cfg, end=date(2023, 5, 9))
    assert df.loc["2023-05-08", "sleep_onset"] == 420
    assert df.loc["2023-05-08", "sleep_duration"] == pytest.approx(6.0)
    assert np.isnan(df.loc["2023-05-09", "sleep_duration"])


def test_split_night_and_awakenings(cfg):
    raw = make_raw(
        hr=night_hr("2023-05-07", "2023-05-08"),
        sleep=[
            ("2023-05-07 23:00:00", "2023-05-08 00:59:59", "asleep_core"),
            ("2023-05-08 01:00:00", "2023-05-08 01:59:59", "asleep_deep"),  # 1 s gap: contiguous
            ("2023-05-08 02:01:00", "2023-05-08 02:59:59", "asleep_rem"),   # 61 s gap: awakening
            ("2023-05-08 05:00:00", "2023-05-08 07:00:00", "asleep_core"),  # 2 h gap: new session
        ],
    )
    row = build(raw, cfg).iloc[0]
    assert row["sleep_onset"] == 300
    assert row["wake_time"] == 420
    assert row["night_awakenings"] == 2
    assert row["sleep_duration"] == pytest.approx(6.0, abs=0.02)  # 2 h + 1 h + 1 h + 2 h


def test_sleep_validity_needs_night_wear_and_a_main_session(cfg):
    sleep = [("2023-05-08 01:00", "2023-05-08 03:00", "asleep_core")]  # 2 h, below 3 h minimum
    worn = make_raw(hr=night_hr("2023-05-07", "2023-05-08"), sleep=sleep)
    assert not build(worn, cfg).iloc[0]["valid_sleep"]
    relaxed = with_features(cfg, "sleep", min_main_session_h=1.5)
    assert build(worn, relaxed).iloc[0]["valid_sleep"]

    not_worn = make_raw(sleep=sleep)
    assert not build(not_worn, relaxed).iloc[0]["valid_sleep"]


# ---------------------------------------------------------------- wear

@pytest.mark.parametrize("every, expected_h", [(1, 12.0), (5, 12.0), (15, 48 / 60)])
def test_wear_hours_fill_short_gaps_only(cfg, every, expected_h):
    raw = make_raw(hr=hr_every("2023-05-08 08:00", "2023-05-08 20:00", every))
    row = build(raw, cfg).iloc[0]
    assert row["watch_wear_hours"] == pytest.approx(expected_h, abs=0.1)


def test_worn_at_night_threshold(cfg):
    three_h = make_raw(hr=hr_every("2023-05-08 01:00", "2023-05-08 04:00"))
    five_h = make_raw(hr=hr_every("2023-05-08 01:00", "2023-05-08 06:00"))
    assert not build(three_h, cfg).iloc[0]["worn_at_night"]
    assert build(five_h, cfg).iloc[0]["worn_at_night"]


# ---------------------------------------------------------------- activity and mobility

def test_steps_and_activity_timing(cfg):
    raw = make_raw(
        hr=hr_every("2023-05-08 08:00", "2023-05-08 20:00"),
        steps=[("2023-05-08 10:00", "2023-05-08 10:10", 1000, "watch"),
               ("2023-05-08 14:00", "2023-05-08 14:10", 1000, "watch"),
               ("2023-05-08 12:00", "2023-05-08 12:10", 9999, "phone")],  # phone steps not counted
    )
    row = build(raw, cfg).iloc[0]
    assert row["steps"] == 2000
    assert row["activity_timing"] == pytest.approx((10 + 5 / 60 + 14 + 5 / 60) / 2)
    assert row["valid_activity"]


def test_activity_validity(cfg):
    blocks = [("2023-05-08 10:00", "2023-05-08 10:10", 50, "watch")]
    short_wear = make_raw(hr=hr_every("2023-05-08 08:00", "2023-05-08 16:00"), steps=blocks)
    sync_gap = make_raw(hr=hr_every("2023-05-08 08:00", "2023-05-08 20:00"))  # worn, no step records
    assert not build(short_wear, cfg).iloc[0]["valid_activity"]
    assert not build(sync_gap, cfg).iloc[0]["valid_activity"]


def test_distance_only_valid_when_phone_carried(cfg):
    dist = [("2023-05-08 09:00", "2023-05-08 09:30", 2.5)]
    carried = make_raw(steps=[("2023-05-08 09:00", "2023-05-08 09:30", 3000, "phone")], distance=dist)
    left_home = make_raw(steps=[("2023-05-08 09:00", "2023-05-08 09:30", 20, "phone")], distance=dist)
    assert build(carried, cfg).iloc[0][["distance", "valid_mobility"]].tolist() == [2.5, True]
    assert not build(left_home, cfg).iloc[0]["valid_mobility"]


# ---------------------------------------------------------------- rolling, calendar, contract

def _nights(days, onsets):
    hr, sleep = [], []
    for d, onset in zip(days, onsets):
        prev = (pd.Timestamp(d) - pd.Timedelta(days=1)).date().isoformat()
        hr += night_hr(prev, d)
        start = pd.Timestamp(prev) + pd.Timedelta(hours=18, minutes=onset)
        sleep.append((start.isoformat(), (start + pd.Timedelta(hours=6)).isoformat(), "asleep_core"))
    return make_raw(hr=hr, sleep=sleep)


def test_rolling_sd_needs_minimum_valid_days(cfg):
    days = ["2023-05-08", "2023-05-09", "2023-05-10", "2023-05-12"]
    onsets = [300, 330, 360, 420]
    df = build(_nights(days, onsets), cfg, end=date(2023, 5, 12))
    assert df["sleep_variability"].loc[:"2023-05-11"].isna().all()   # at most 3 valid nights
    assert df.loc["2023-05-12", "sleep_variability"] == pytest.approx(np.std(onsets, ddof=1))


def test_one_row_per_date_with_day_type(cfg):
    df = build(make_raw(), cfg, start=date(2023, 5, 8), end=date(2023, 5, 14))
    assert len(df) == 7
    assert df["day_type"].tolist() == ["weekday"] * 5 + ["weekend"] * 2
    assert not df["valid_sleep"].any() and not df["valid_activity"].any()
    assert df["valid_adherence"].all() and (df["watch_wear_hours"] == 0).all()


def test_contract_roundtrip_and_masking(cfg, tmp_path):
    raw = make_raw(hr=hr_every("2023-05-08 08:00", "2023-05-08 20:00"),
                   steps=[("2023-05-08 10:00", "2023-05-08 10:10", 800, "watch")])
    df = build(raw, cfg)
    save_features(df, tmp_path / "f.parquet")
    pd.testing.assert_frame_equal(load_features(tmp_path / "f.parquet"), df, check_freq=False)

    day = to_daily_features(df)[0]
    assert set(day.features) == set(FEATURES)
    assert day.features["sleep_duration"] is None       # NaN -> None
    assert day.value("steps") == 800
    assert day.value("sleep_onset") is None              # sleep group invalid

    with pytest.raises(ValidationError):
        DailyFeatures(**{**day.model_dump(), "features": {"mood": 1.0}})
    with pytest.raises(ValidationError):
        DailyFeatures(**{**day.model_dump(), "valid": {"sleep": True}})


def test_config_rejects_unknown_keys(cfg):
    from pipeline.config import PipelineConfig
    data = cfg.model_dump()
    data["features"]["sleep"]["typo_key"] = 1
    with pytest.raises(ValidationError):
        PipelineConfig.model_validate(data)
