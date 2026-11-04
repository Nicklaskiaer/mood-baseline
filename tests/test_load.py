from datetime import datetime

import pandas as pd

from pipeline.load import load_raw

HEADER = ("type,sourceName,sourceVersion,unit,m_creationDate,m_creationTime,m_creationTime_am_pm,"
          "m_creationTimeZone,m_startDate,m_startTime,m_startTime_am_pm,m_startTimeZone,m_endDate,"
          "m_endTime,m_endTime_am_pm,m_endTimeZone,value,device")


def row(type_, source, start_d, start_t, end_d, end_t, value):
    return (f"{type_},{source},1,u,{start_d},{start_t},X,+0530,{start_d},{start_t},X,+0530,"
            f"{end_d},{end_t},X,+0530,{value},")


def write_csv(tmp_path, rows):
    p = tmp_path / "health.csv"
    p.write_text("\n".join([HEADER, *rows]) + "\n", encoding="utf-8")
    return p


def test_parsing_mapping_and_cleaning(cfg, tmp_path):
    # onboarding_date in repo config is 2023-03-26 -> cutoff 2023-03-25 12:00
    rows = [
        row("HeartRate", "Zepp", "2023-03-26", "12:30:00 AM", "2023-03-26", "12:30:00 AM", 60),
        row("HeartRate", "Zepp", "2023-03-26", "12:30:00 AM", "2023-03-26", "12:30:00 AM", 60),  # dup
        row("HeartRate", "Zepp", "2023-03-26", "12:31:00 PM", "2023-03-26", "12:31:00 PM", 300),  # implausible
        row("HeartRate", "Alice’s iPhone", "2023-03-26", "01:00:00 PM", "2023-03-26", "01:00:00 PM", 70),
        row("HeartRate", "Zepp", "2023-03-24", "10:00:00 AM", "2023-03-24", "10:00:00 AM", 70),  # pre-onboarding
        row("StepCount", "Alice’s iPhone", "2023-03-26", "09:00:00 AM", "2023-03-26", "09:05:00 AM", 120),
        row("StepCount", "Zepp", "2023-03-26", "10:00:00 AM", "2023-03-26", "10:09:59 AM", 500),
        row("StepCount", "Zepp", "2023-03-26", "10:10:00 AM", "2023-03-26", "10:19:59 AM", 400),
        row("StepCount", "Zepp", "2023-03-26", "10:02:00 AM", "2023-03-26", "10:40:00 AM", 950),  # summary
        row("StepCount", "Zepp", "2023-03-26", "03:00:00 PM", "2023-03-26", "03:45:00 PM", 2000),  # long, alone
        row("SleepAnalysis", "Zepp", "2023-03-26", "01:00:00 AM", "2023-03-26", "01:30:59 AM", "AsleepCore"),
        row("SleepAnalysis", "Alice’s iPhone", "2023-03-26", "12:30:00 AM", "2023-03-26", "07:00:00 AM", "InBed"),
        row("SleepAnalysis", "Zepp", "2023-03-26", "02:00:00 AM", "2023-03-26", "01:00:00 AM", "AsleepREM"),  # end<start
        row("DistanceWalkingRunning", "Alice’s iPhone", "2023-03-26", "09:00:00 AM", "2023-03-26", "09:05:00 AM", 0.1),
        row("BodyMass", "Zepp", "2023-03-26", "09:00:00 AM", "2023-03-26", "09:00:00 AM", 70),
    ]
    raw = load_raw(cfg.data, write_csv(tmp_path, rows))

    # 12:30 AM -> 00:30; duplicate, implausible, phone-HR and pre-onboarding rows removed.
    assert list(raw.heart_rate["time"]) == [pd.Timestamp("2023-03-26 00:30:00")]

    # Watch summary overlapping the 10-min blocks is dropped; a long record with no overlap stays.
    watch = raw.steps[raw.steps["device"] == "watch"]
    assert sorted(watch["steps"]) == [400, 500, 2000]
    assert set(raw.steps["device"]) == {"watch", "phone"}

    assert list(raw.sleep["stage"]) == ["in_bed", "asleep_core"]
    assert raw.sleep.loc[raw.sleep["stage"] == "asleep_core", "start"].iloc[0] == datetime(2023, 3, 26, 1, 0)
    assert list(raw.distance["device"]) == ["phone"]


def test_personal_names_never_leave_the_loader(cfg, tmp_path):
    rows = [row("StepCount", "Alice’s iPhone", "2023-03-26", "09:00:00 AM", "2023-03-26", "09:05:00 AM", 10)]
    raw = load_raw(cfg.data, write_csv(tmp_path, rows))
    for table in (raw.sleep, raw.steps, raw.heart_rate, raw.distance):
        assert "sourceName" not in table.columns
        assert not table.astype(str).apply(lambda c: c.str.contains("Alice")).any().any()
