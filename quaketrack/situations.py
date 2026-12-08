"""Group recent quakes into "developing situations" and flag the growing ones.

Two quakes are linked when they happened within `link_hours` of each other and
are closer than the aftershock-zone radius of the bigger one (at least
`min_link_km`). Linked quakes form a cluster (single linkage, union-find).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .geo import aftershock_radius_km, haversine_km
from .omori import MIN_MAG, Forecaster


def _find(parent, i):
    while parent[i] != i:
        parent[i] = parent[parent[i]]
        i = parent[i]
    return i


def cluster(events: pd.DataFrame, link_hours: float = 72.0, min_link_km: float = 30.0) -> np.ndarray:
    """Return a cluster label for every event (events must be sorted by time)."""
    n = len(events)
    parent = list(range(n))
    t = events["time"].to_numpy()
    lat = events["latitude"].to_numpy(float)
    lon = events["longitude"].to_numpy(float)
    mag = events["mag"].to_numpy(float)
    win = np.timedelta64(int(link_hours * 3600), "s")
    for i in range(n):
        j_hi = np.searchsorted(t, t[i] + win, "right")
        if j_hi <= i + 1:
            continue
        js = np.arange(i + 1, j_hi)
        d = haversine_km(lat[i], lon[i], lat[js], lon[js])
        reach = np.maximum(min_link_km, aftershock_radius_km(np.maximum(mag[i], mag[js])))
        for j in js[d <= reach]:
            ri, rj = _find(parent, i), _find(parent, int(j))
            if ri != rj:
                parent[rj] = ri
    return np.array([_find(parent, i) for i in range(n)])


def situations(events: pd.DataFrame, now: pd.Timestamp, min_events: int = 3,
               forecaster: Forecaster | None = None) -> tuple[pd.DataFrame, list[dict]]:
    """Label events and summarise each cluster with at least `min_events` quakes."""
    ev = events.sort_values("time").reset_index(drop=True).copy()
    ev["cluster"] = cluster(ev) if len(ev) else []
    day = pd.Timedelta(days=1)
    out = []
    for lab, g in ev.groupby("cluster"):
        if len(g) < min_events:
            continue
        top = g.loc[g["mag"].idxmax()]
        last24 = g[g["time"] > now - day]
        older = g[g["time"] <= now - day]
        span_days = max(1.0, (now - day - g["time"].min()) / day) if len(older) else 1.0
        prior_rate = len(older) / span_days
        growing = len(last24) >= 3 and (len(last24) >= 2 * prior_rate or top["time"] > now - day)
        s = {"cluster": int(lab), "n": int(len(g)), "n_last24h": int(len(last24)),
             "prior_per_day": round(prior_rate, 2), "growing": bool(growing),
             "max_mag": float(top["mag"]), "place": str(top["place"]),
             "lat": float(g["latitude"].mean()), "lon": float(g["longitude"].mean()),
             "first": g["time"].min().isoformat(), "last": g["time"].max().isoformat(),
             "largest_time": top["time"].isoformat()}
        age = (now - top["time"]) / day
        if forecaster is not None and top["mag"] >= 6.0 and age >= 0.1:
            seen = g[(g["time"] > top["time"]) & (g["mag"] >= MIN_MAG)]
            d = haversine_km(top["latitude"], top["longitude"], seen["latitude"].to_numpy(), seen["longitude"].to_numpy())
            n_seen = int((d <= aftershock_radius_km(top["mag"])).sum())
            fc = forecaster.forecast(float(top["mag"]), n_seen, t_obs=age, t_end=age + 7.0)
            s["forecast"] = {"m4_so_far": n_seen, "age_days": round(age, 2),
                             "next7d_mean": round(fc["mean"], 1), "next7d_90": [fc["lo"], fc["hi"]]}
        out.append(s)
    out.sort(key=lambda s: (not s["growing"], -s["max_mag"], -s["n"]))
    return ev, out
