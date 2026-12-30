"""Daily water and salt transport into the inner Danish waters, from Copernicus Marine.

Usage: python saltvagt.py            update everything (first run fetches all history)
       python saltvagt.py --merge    only rebuild the app files from data/raw
"""
#---------------------------------------------------------------------------
# Setup
#---------------------------------------------------------------------------
import argparse
import datetime as dt
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "data" / "raw"
APP = ROOT / "docs" / "data"

DATASETS = {
    # Reanalysis, from 1993, extended about twice a year
    "my": ("cmems_mod_bal_phy_my_P1D-m", "1993-01-01"),
    # Analysis and forecast, updated daily
    "anfc": ("cmems_mod_bal_phy_anfc_P1D-m", "2022-12-02"),
}

# East-west sections: latitude, west end, east end. Both ends are on land.
SECTIONS = {
    "kattegat": (57.70, 10.50, 11.90),
    "storebaelt": (55.34, 10.72, 11.15),
    "lillebaelt": (55.33, 9.58, 9.92),
    "oresund": (55.80, 12.55, 12.98),
}
STRAITS = ["storebaelt", "lillebaelt", "oresund"]

FLUX = ["water_in", "water_out", "salt_in", "salt_out"]
REFRESH_DAYS = 10

#---------------------------------------------------------------------------
# Transport calculation
#---------------------------------------------------------------------------
def layer_thickness(depth):
    """Layer thickness in metres, with borders halfway between the depth levels."""
    depth = np.asarray(depth, dtype=float)
    mid = (depth[1:] + depth[:-1]) / 2
    top = np.concatenate([[0.0], mid])
    bottom = np.concatenate([mid, [depth[-1] + (depth[-1] - mid[-1])]])
    return bottom - top


def transport(ds):
    """Daily transports through an east-west section. Southward counts as inflow.

    Water in km3/day, salt in million tonnes/day. All four columns are positive.
    """
    ds = ds.squeeze("latitude").transpose("time", "depth", "longitude")
    lat = float(ds.latitude)
    lon = ds.longitude.values.astype(float)
    width = np.median(np.diff(lon)) * 111_195 * np.cos(np.radians(lat))
    area = layer_thickness(ds.depth.values)[None, :, None] * width

    south = -ds.vo.values.astype(float)
    salinity = ds.so.values.astype(float)
    wet = np.isfinite(south) & np.isfinite(salinity)
    if not wet.any():
        raise ValueError("Ingen havceller i tværsnittet")

    # m3/s to km3/day
    water = np.where(wet, south, 0) * area * 86_400 / 1e9
    s = np.where(wet, salinity, 0)
    # km3 * kg/m3 * g/kg / 1000 gives million tonnes
    salt = water * (1000 + 0.78 * s) * s / 1000

    axis = (1, 2)
    out = pd.DataFrame({
        "water_in": np.where(water > 0, water, 0).sum(axis),
        "water_out": -np.where(water < 0, water, 0).sum(axis),
        "salt_in": np.where(water > 0, salt, 0).sum(axis),
        "salt_out": -np.where(water < 0, salt, 0).sum(axis),
    }, index=pd.DatetimeIndex(ds.time.values).normalize().rename("date"))
    # A day without any valid cell is missing, not zero
    return out[wet.any(axis)]

#---------------------------------------------------------------------------
# Download
#---------------------------------------------------------------------------
def open_section(dataset_id, section):
    import copernicusmarine

    lat, west, east = SECTIONS[section]
    return copernicusmarine.open_dataset(
        dataset_id=dataset_id,
        variables=["so", "vo"],
        minimum_latitude=lat, maximum_latitude=lat,
        minimum_longitude=west, maximum_longitude=east,
        coordinates_selection_method="nearest",
    )


def read_raw(source, section):
    path = RAW / f"{section}_{source}.csv"
    if not path.exists():
        return pd.DataFrame(columns=FLUX, index=pd.DatetimeIndex([], name="date"), dtype=float)
    return pd.read_csv(path, index_col="date", parse_dates=True)


def with_retry(func, tries=4):
    for attempt in range(tries):
        try:
            return func()
        except Exception as err:
            if attempt == tries - 1:
                raise
            print(f"  prøver igen: {err}")
            time.sleep(20 * (attempt + 1))


def update(source, section, opener=open_section):
    """Fetch what is missing, one year at a time, and save after each year."""
    dataset_id, first = DATASETS[source]
    have = read_raw(source, section)
    start = pd.Timestamp(first)
    if len(have):
        start = have.index.max() + pd.Timedelta(days=1)
        if source == "anfc":
            # Recent days began as forecasts, so fetch them again
            today = pd.Timestamp.now(tz="UTC").tz_localize(None).normalize()
            start = min(start, today - pd.Timedelta(days=REFRESH_DAYS))

    ds = with_retry(lambda: opener(dataset_id, section))
    end = pd.Timestamp(ds.time.values[-1]).normalize()
    while start <= end:
        stop = min(end, pd.Timestamp(start.year, 12, 31))
        # The stop label is a full day, so mean values stamped at noon are included
        part = ds.sel(time=slice(start, stop + pd.Timedelta(hours=23, minutes=59)))
        if part.sizes["time"]:
            new = transport(with_retry(part.load))
            old = have[~have.index.isin(new.index)]
            have = new if old.empty else pd.concat([old, new]).sort_index()
            RAW.mkdir(parents=True, exist_ok=True)
            have.to_csv(RAW / f"{section}_{source}.csv", float_format="%.5g")
            print(f"{section} {source}: {start.date()} til {stop.date()}", flush=True)
        start = stop + pd.Timedelta(days=1)

#---------------------------------------------------------------------------
# Files for the app
#---------------------------------------------------------------------------
def merge_sources(my, anfc, today):
    """Reanalysis where it exists, then analysis, then forecast from today onwards."""
    my = my.assign(kind="reanalyse")
    anfc = anfc[~anfc.index.isin(my.index)]
    anfc = anfc.assign(kind=np.where(anfc.index >= today, "prognose", "analyse"))
    parts = [p for p in (my, anfc) if len(p)]
    return pd.concat(parts).sort_index() if parts else my


def overlap_stats(my, anfc):
    """How well the two products agree on the days both cover."""
    days = my.index.intersection(anfc.index)
    if len(days) < 30:
        return None
    a, b = my.loc[days], anfc.loc[days]
    return {
        "days": len(days),
        "salt_in_ratio": round(float(b.salt_in.sum() / a.salt_in.sum()), 3),
        "correlation": round(float(a.salt_in.corr(b.salt_in)), 3),
    }


def finish(frame):
    out = pd.DataFrame(index=frame.index)
    out["salt_in"] = frame.salt_in
    out["salt_net"] = frame.salt_in - frame.salt_out
    out["water_in"] = frame.water_in
    out["water_net"] = frame.water_in - frame.water_out
    out["kind"] = frame.kind
    return out


def build_app_files(today=None):
    today = today or pd.Timestamp.now(tz="UTC").tz_localize(None).normalize()
    APP.mkdir(parents=True, exist_ok=True)
    merged, meta = {}, {"overlap": {}}
    for section in SECTIONS:
        my, anfc = read_raw("my", section), read_raw("anfc", section)
        merged[section] = merge_sources(my, anfc, today)
        meta["overlap"][section] = overlap_stats(my, anfc)

    # Sum of the three straits, only for days where all three have data
    days = merged[STRAITS[0]].index
    for name in STRAITS[1:]:
        days = days.intersection(merged[name].index)
    total = sum(merged[name].loc[days, FLUX] for name in STRAITS)
    total["kind"] = merged[STRAITS[0]].loc[days, "kind"]
    merged["baelter"] = total

    for name, frame in merged.items():
        if len(frame):
            daily = finish(frame)
            daily.to_csv(APP / f"{name}.csv", float_format="%.4g")
            # Monthly means of complete, non-forecast months
            past = daily[daily.kind != "prognose"].drop(columns="kind")
            grouped = past.resample("MS")
            monthly = grouped.mean()[grouped.size() == grouped.mean().index.days_in_month]
            monthly.index = monthly.index.strftime("%Y-%m")
            monthly.rename_axis("month").to_csv(APP / f"{name}_maaned.csv", float_format="%.4g")

    meta["updated"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")
    (APP / "meta.json").write_text(json.dumps(meta, indent=1))

#---------------------------------------------------------------------------
# Main
#---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--merge", action="store_true")
    args = parser.parse_args()
    failed = []
    if not args.merge:
        # Recent data first, so the app has something to show early
        for source in ("anfc", "my"):
            for section in SECTIONS:
                try:
                    update(source, section)
                except Exception as err:
                    failed.append(f"{section} {source}: {err}")
    build_app_files()
    if failed:
        raise SystemExit("Fejl:\n" + "\n".join(failed))


if __name__ == "__main__":
    main()
