"""Download earthquakes from the USGS ComCat FDSN event service (public, no key)."""
from __future__ import annotations

import io
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

BASE = "https://earthquake.usgs.gov/fdsnws/event/1/query"
COLUMNS = ["id", "time", "latitude", "longitude", "depth", "mag", "place"]


def naive(ts) -> pd.Timestamp:
    """All times in this repo are tz-naive UTC."""
    ts = pd.Timestamp(ts)
    return ts.tz_convert(None) if ts.tzinfo else ts


def _parse(text: str) -> pd.DataFrame:
    if not text.strip():
        return pd.DataFrame(columns=COLUMNS)
    df = pd.read_csv(io.StringIO(text))
    if df.empty:
        return pd.DataFrame(columns=COLUMNS)
    df = df[COLUMNS].dropna(subset=["mag", "latitude", "longitude"]).copy()
    df["time"] = pd.to_datetime(df["time"], utc=True, format="ISO8601").dt.tz_localize(None)
    return df


def fetch(start: datetime, end: datetime, minmag: float, retries: int = 3) -> pd.DataFrame:
    """One query of the USGS catalog, earthquakes only, oldest first."""
    params = {
        "format": "csv",
        "starttime": start.strftime("%Y-%m-%dT%H:%M:%S"),
        "endtime": end.strftime("%Y-%m-%dT%H:%M:%S"),
        "minmagnitude": minmag,
        "eventtype": "earthquake",
        "orderby": "time-asc",
    }
    url = BASE + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "quake-situation-tracker/1.0"})
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return _parse(r.read().decode("utf-8"))
        except Exception:
            if attempt == retries - 1:
                raise
            time.sleep(2 * (attempt + 1))
    raise RuntimeError("unreachable")


def _month_starts(start: datetime, end: datetime):
    cur = datetime(start.year, start.month, 1, tzinfo=timezone.utc)
    while cur < end:
        nxt = datetime(cur.year + (cur.month == 12), cur.month % 12 + 1, 1, tzinfo=timezone.utc)
        yield cur, nxt
        cur = nxt


def catalog(start: datetime, end: datetime, minmag: float, cache_dir: Path | str = "data") -> pd.DataFrame:
    """Month-by-month download with an on-disk cache (finished months only)."""
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    parts = []
    for m0, m1 in _month_starts(start, end):
        f = cache / f"usgs_M{minmag:g}_{m0:%Y-%m}.csv"
        if f.exists():
            df = pd.read_csv(f)
            df["time"] = pd.to_datetime(df["time"], utc=True, format="ISO8601").dt.tz_localize(None)
        else:
            df = fetch(m0, m1, minmag)
            if m1 < now - timedelta(days=2):
                df.to_csv(f, index=False)
        parts.append(df)
    out = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=COLUMNS)
    out = out[(out["time"] >= naive(start)) & (out["time"] < naive(end))]
    return out.drop_duplicates("id").sort_values("time").reset_index(drop=True)
