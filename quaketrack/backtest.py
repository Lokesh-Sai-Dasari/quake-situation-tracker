"""Score the aftershock forecast on every M6+ mainshock in a multi-year window.

Parameters are fit on the training years only, then frozen and scored on the
later test years. Each forecast is made 24 hours after its mainshock, using
only those 24 hours, and is checked against the next 7 days.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .geo import aftershock_radius_km, haversine_km
from .usgs import naive
from .omori import MIN_MAG, Forecaster, fit_decay, fit_productivity, omori_integral

DAY = pd.Timedelta(days=1)


def _days(td) -> np.ndarray:
    return np.asarray(td / DAY, dtype=float)


def find_mainshocks(cat: pd.DataFrame, start, end, min_mag: float = 6.0,
                    lookback_days: float = 30.0) -> pd.DataFrame:
    """M6+ events that were not preceded, in the last 30 days, by an equal or
    bigger quake whose aftershock zone they fall inside."""
    cat = cat.sort_values("time").reset_index(drop=True)
    t = cat["time"].to_numpy()
    big = cat[(cat["mag"] >= min_mag) & (cat["time"] >= naive(start)) & (cat["time"] < naive(end))]
    keep = []
    for idx, ev in big.iterrows():
        lo = np.searchsorted(t, (ev["time"] - pd.Timedelta(days=lookback_days)).to_datetime64(), "left")
        prior = cat.iloc[lo:idx]
        prior = prior[prior["mag"] >= ev["mag"]]
        if len(prior):
            d = haversine_km(ev["latitude"], ev["longitude"], prior["latitude"].to_numpy(), prior["longitude"].to_numpy())
            if np.any(d <= aftershock_radius_km(prior["mag"].to_numpy())):
                continue
        keep.append(idx)
    return cat.loc[keep].reset_index(drop=True)


def aftershock_times(cat: pd.DataFrame, ms: pd.Series, t_end: float = 8.0,
                     min_mag: float = MIN_MAG) -> np.ndarray:
    """Days after the mainshock of every M4+ event inside its aftershock zone."""
    t = cat["time"].to_numpy()
    lo = np.searchsorted(t, ms["time"].to_datetime64(), "right")
    hi = np.searchsorted(t, (ms["time"] + pd.Timedelta(days=t_end)).to_datetime64(), "right")
    w = cat.iloc[lo:hi]
    w = w[(w["mag"] >= min_mag) & (w["id"] != ms["id"])]
    d = haversine_km(ms["latitude"], ms["longitude"], w["latitude"].to_numpy(), w["longitude"].to_numpy())
    w = w[d <= float(aftershock_radius_km(ms["mag"]))]
    return np.sort(_days(w["time"] - ms["time"]))


def build_sequences(cat, mainshocks, t_obs=1.0, t_end=8.0) -> pd.DataFrame:
    rows = []
    for _, ms in mainshocks.iterrows():
        times = aftershock_times(cat, ms, t_end)
        rows.append({"id": ms["id"], "time": ms["time"], "mag": float(ms["mag"]),
                     "depth": float(ms["depth"]), "place": ms["place"],
                     "lat": float(ms["latitude"]), "lon": float(ms["longitude"]),
                     "n_first": int((times <= t_obs).sum()),
                     "n_next": int((times > t_obs).sum()), "times": times})
    return pd.DataFrame(rows)


def fit(train: pd.DataFrame, t_obs=1.0, t_end=8.0,
        shapes=(0.05, 0.1, 0.25, 0.5, 1, 2, 4, 8, 16)) -> Forecaster:
    p, c = fit_decay(list(train["times"]), t_end)
    integ = omori_integral(0.0, t_end, p, c)
    a, alpha = fit_productivity(train["n_first"] + train["n_next"], train["mag"], np.full(len(train), integ))
    best, best_ll = None, -np.inf
    for s in shapes:  # how much to trust the first day: best log score on training data only
        f = Forecaster(p=p, c=c, a=a, alpha=alpha, shape=float(s))
        ll = np.mean([f.log_score(m, n, y, t_obs, t_end)
                      for m, n, y in zip(train["mag"], train["n_first"], train["n_next"])])
        if ll > best_ll:
            best, best_ll = f, ll
    return best


def score(seqs: pd.DataFrame, f: Forecaster, t_obs=1.0, t_end=8.0) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Per-mainshock predictions for three methods, plus a summary table."""
    out = seqs.drop(columns=["times"]).copy()
    out["persistence"] = out["n_first"] * (t_end - t_obs) / t_obs
    gen = [f.generic(m, t_obs, t_end) for m in out["mag"]]
    fc = [f.forecast(m, n, t_obs, t_end) for m, n in zip(out["mag"], out["n_first"])]
    out["generic"] = [g["mean"] for g in gen]
    out["generic_lo"] = [g["lo"] for g in gen]
    out["generic_hi"] = [g["hi"] for g in gen]
    out["forecast"] = [x["mean"] for x in fc]
    out["forecast_lo"] = [x["lo"] for x in fc]
    out["forecast_hi"] = [x["hi"] for x in fc]
    y = out["n_next"].to_numpy(float)
    rows = []
    for name, label in [("persistence", "Naive: first day's count repeated for 7 days"),
                        ("generic", "Generic decay curve (ignores the first day)"),
                        ("forecast", "Decay curve updated with the first day (this repo)")]:
        pr = out[name].to_numpy(float)
        ratio = (pr + 1) / (y + 1)
        r = {"method": label, "key": name,
             "MAE (count)": np.mean(np.abs(pr - y)),
             "median abs error": np.median(np.abs(pr - y)),
             "MAE log10(N+1)": np.mean(np.abs(np.log10(pr + 1) - np.log10(y + 1))),
             "within 2x": np.mean((ratio >= 0.5) & (ratio <= 2.0))}
        if name != "persistence":
            r["90% range covers"] = np.mean((y >= out[f"{name}_lo"]) & (y <= out[f"{name}_hi"]))
        rows.append(r)
    return out, pd.DataFrame(rows)
