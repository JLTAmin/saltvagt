import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import xarray as xr

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import saltvagt as sv


def section(vo, so, times, depth=(5.0, 15.0), lat=60.0):
    lon = np.array([10.0, 10.1])
    shape = (len(times), len(depth), 1, 2)
    dims = ("time", "depth", "latitude", "longitude")
    fill = lambda v: np.broadcast_to(np.asarray(v, float)[None, :, None, None], shape).copy()
    return xr.Dataset({"vo": (dims, fill(vo)), "so": (dims, fill(so))},
                      coords={"time": times, "depth": list(depth), "latitude": [lat], "longitude": lon})


def test_known_two_layer_flow():
    # 10 m brackish water going north over 10 m salt water going south
    out = sv.transport(section([0.1, -0.2], [20, 34], pd.date_range("2020-01-01T12", periods=2)))
    width = 2 * 0.1 * 111_195 * 0.5
    water_in = 0.2 * 10 * width * 86400 / 1e9
    assert out.water_in.iloc[0] == pytest.approx(water_in)
    assert out.water_out.iloc[0] == pytest.approx(water_in / 2)
    assert out.salt_in.iloc[0] == pytest.approx(water_in * 34 * (1000 + .78 * 34) / 1000)
    assert out.index[0] == pd.Timestamp("2020-01-01")


def test_land_is_ignored_and_empty_days_dropped():
    ds = section([-0.1, -0.1], [30, 30], pd.date_range("2020-01-01", periods=2))
    full = sv.transport(ds).water_in.iloc[0]
    ds.vo[0, :, :, 1] = np.nan
    ds.vo[1] = np.nan
    out = sv.transport(ds)
    assert len(out) == 1 and out.water_in.iloc[0] == pytest.approx(full / 2)


def test_update_resumes_and_merges(tmp_path, monkeypatch):
    monkeypatch.setattr(sv, "RAW", tmp_path / "raw")
    monkeypatch.setattr(sv, "APP", tmp_path / "app")
    today = pd.Timestamp.now(tz="UTC").tz_localize(None).normalize()
    monkeypatch.setitem(sv.DATASETS, "my", ("my", str((today - pd.Timedelta(days=800)).date())))
    monkeypatch.setitem(sv.DATASETS, "anfc", ("anfc", str((today - pd.Timedelta(days=400)).date())))
    ends = {"my": today - pd.Timedelta(days=100), "anfc": today + pd.Timedelta(days=5)}
    speed = {"my": -0.1, "anfc": -0.2}

    def opener(dataset_id, name):
        times = pd.date_range(sv.DATASETS[dataset_id][1], ends[dataset_id])
        return section([speed[dataset_id]] * 2, [30, 30], times + pd.Timedelta(hours=12))

    for source in ("my", "anfc"):
        for name in sv.SECTIONS:
            sv.update(source, name, opener)
    sv.build_app_files()
    d = pd.read_csv(tmp_path / "app" / "kattegat.csv", parse_dates=["date"]).set_index("date")
    assert len(d) == 806 and d.index.is_unique
    assert d.kind.value_counts().to_dict() == {"reanalyse": 701, "analyse": 99, "prognose": 6}
    total = pd.read_csv(tmp_path / "app" / "baelter.csv")
    assert total.salt_in.iloc[0] == pytest.approx(3 * d.salt_in.iloc[0], rel=1e-3)

    # New model values replace the last days, and older days stay
    speed["anfc"] = -0.4
    sv.update("anfc", "kattegat", opener)
    raw = sv.read_raw("anfc", "kattegat")
    assert raw.water_in.iloc[-1] == pytest.approx(2 * raw.water_in.iloc[0], rel=1e-3)
    assert len(raw) == 406


def test_no_data_yet(tmp_path, monkeypatch):
    monkeypatch.setattr(sv, "RAW", tmp_path / "raw")
    monkeypatch.setattr(sv, "APP", tmp_path / "app")
    sv.build_app_files()
    assert (tmp_path / "app" / "meta.json").exists()
