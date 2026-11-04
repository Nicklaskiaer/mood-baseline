"""Sanity checks on the real export. Skipped when the (git-ignored) file is absent."""

import pandas as pd
import pytest

from pipeline.features import build_features
from pipeline.load import load_raw


@pytest.fixture(scope="module")
def real(cfg):
    path = cfg.resolve(cfg.data.raw_path)
    if not path.exists():
        pytest.skip("data/raw/health_data.csv not present")
    raw = load_raw(cfg.data, path)
    return raw, build_features(raw, cfg.features, cfg.data.onboarding_date)


pytestmark = pytest.mark.realdata


def test_period_and_no_pre_onboarding_data(cfg, real):
    raw, df = real
    assert df.index.min().date() == cfg.data.onboarding_date
    assert len(df) == (df.index.max() - df.index.min()).days + 1
    cutoff = pd.Timestamp(cfg.data.onboarding_date) - pd.Timedelta(hours=12)
    assert raw.heart_rate["time"].min() >= cutoff
    assert raw.sleep["start"].min() >= cutoff


def test_good_stretch_is_mostly_valid(real):
    _, df = real
    first = df.loc[:"2023-07-13"]
    assert first["valid_sleep"].mean() > 0.75
    assert first["valid_activity"].mean() > 0.8   # 11-day step sync gap in June 2023


def test_valid_values_are_plausible(real):
    _, df = real
    s = df[df["valid_sleep"]]
    assert s["sleep_duration"].between(2, 16).all()
    assert s["sleep_onset"].between(0, 14 * 60).all()   # night onset window 18:00-08:00
    a = df[df["valid_activity"]]
    assert a["steps"].between(0, 60_000).all()
    assert df["watch_wear_hours"].between(0, 24).all()


def test_devices_are_generic_labels(real):
    raw, _ = real
    for t in (raw.sleep, raw.steps, raw.distance):
        assert set(t["device"]) <= {"watch", "phone", "other"}
