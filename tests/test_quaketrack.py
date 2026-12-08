import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy import integrate

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from quaketrack.backtest import aftershock_times, find_mainshocks, score  # noqa: E402
from quaketrack.geo import aftershock_radius_km, haversine_km  # noqa: E402
from quaketrack.omori import Forecaster, fit_decay, fit_productivity, omori_integral  # noqa: E402
from quaketrack.report import write_report  # noqa: E402
from quaketrack.situations import cluster, situations  # noqa: E402

T0 = pd.Timestamp("2023-01-01")


def ev(rows):
    df = pd.DataFrame(rows, columns=["id", "hours", "latitude", "longitude", "mag"])
    df["time"] = T0 + pd.to_timedelta(df.pop("hours"), unit="h")
    df["depth"] = 10.0
    df["place"] = "test <place>"
    return df.sort_values("time").reset_index(drop=True)


def test_haversine_one_degree_latitude():
    assert haversine_km(0, 0, 1, 0) == pytest.approx(111.19, abs=0.1)


def test_radius_grows_with_magnitude():
    assert 50 < aftershock_radius_km(6.0) < 56
    assert aftershock_radius_km(8.0) > aftershock_radius_km(7.0) > aftershock_radius_km(6.0)


@pytest.mark.parametrize("p", [0.8, 1.0, 1.2])
def test_omori_integral_matches_numeric(p):
    num, _ = integrate.quad(lambda t: (t + 0.05) ** -p, 1.0, 8.0)
    assert omori_integral(1.0, 8.0, p, 0.05) == pytest.approx(num, rel=1e-6)


def _simulate(rng, k, p, c, t_end):
    """Draw aftershock times from rate k (t + c)^-p by inverting the CDF."""
    n = rng.poisson(k * omori_integral(0, t_end, p, c))
    u = rng.random(n)
    total = omori_integral(0, t_end, p, c)
    return np.sort(((u * total * (1 - p)) + c ** (1 - p)) ** (1 / (1 - p)) - c)


def test_fit_decay_recovers_p():
    rng = np.random.default_rng(0)
    seqs = [_simulate(rng, k, 1.1, 0.03, 8.0) for k in rng.uniform(5, 40, 300)]
    p, c = fit_decay(seqs, 8.0)
    assert p == pytest.approx(1.1, abs=0.06)
    assert 0.01 < c < 0.08


def test_fit_productivity_recovers_scaling():
    rng = np.random.default_rng(1)
    mags = rng.uniform(6, 8, 400)
    integ = np.full(400, 5.0)
    counts = rng.poisson(10 ** (-1.5 + 0.9 * (mags - 4)) * integ)
    a, alpha = fit_productivity(counts, mags, integ)
    assert a == pytest.approx(-1.5, abs=0.15)
    assert alpha == pytest.approx(0.9, abs=0.07)


def test_forecast_follows_first_day():
    f = Forecaster(shape=1.0)
    quiet = f.forecast(6.5, n_seen=0)
    busy = f.forecast(6.5, n_seen=40)
    assert busy["mean"] > 5 * quiet["mean"]
    assert busy["lo"] <= busy["mean"] <= busy["hi"]
    # a very strong prior ignores the first day and matches the generic forecast
    strong = Forecaster(shape=1e6)
    assert strong.forecast(6.5, 40)["mean"] == pytest.approx(strong.generic(6.5)["mean"], rel=1e-3)


def test_mainshock_selection_skips_aftershocks():
    cat = ev([("a", 0, 10.0, 20.0, 7.0),     # mainshock
              ("b", 5, 10.2, 20.1, 6.2),     # inside a's zone, a day later: aftershock
              ("c", 6, -30.0, 100.0, 6.1),   # far away: its own mainshock
              ("d", 30, 10.1, 20.0, 4.5)])
    ms = find_mainshocks(cat, T0 - pd.Timedelta(days=1), T0 + pd.Timedelta(days=5))
    assert list(ms["id"]) == ["a", "c"]
    times = aftershock_times(cat, ms.iloc[0])
    assert len(times) == 2 and times[0] == pytest.approx(5 / 24)


def test_score_has_three_methods():
    seqs = pd.DataFrame({"id": ["x", "y"], "time": [T0, T0], "mag": [6.2, 7.1], "depth": [10, 10],
                         "place": ["p", "q"], "lat": [0, 1], "lon": [0, 1],
                         "n_first": [2, 30], "n_next": [3, 25], "times": [np.array([]), np.array([])]})
    per, summ = score(seqs, Forecaster())
    assert list(summ["key"]) == ["persistence", "generic", "forecast"]
    assert (per["persistence"] == [14, 210]).all()


def test_clusters_and_growth_flag():
    rows = [("m", 0, 35.0, 140.0, 6.4)]
    rows += [(f"a{i}", 1 + i, 35.0 + 0.05 * i, 140.05, 4.2) for i in range(6)]  # sequence near m
    rows += [("far1", 2, -10.0, -75.0, 3.0), ("far2", 40, 50.0, 0.0, 3.1)]      # unrelated singles
    cat = ev(rows)
    labels = cluster(cat)
    seq = labels[~cat["id"].str.startswith("far").to_numpy()]
    assert len(set(seq)) == 1 and len(set(labels)) == 3
    now = T0 + pd.Timedelta(hours=20)
    _, sits = situations(cat[cat["time"] <= now], now, forecaster=Forecaster())
    assert len(sits) == 1
    s = sits[0]
    assert s["growing"] and s["n"] == 7 and s["max_mag"] == 6.4
    assert s["forecast"]["m4_so_far"] == 6


def test_report_is_single_file_and_escapes(tmp_path):
    cat = ev([("m", 0, 35.0, 140.0, 6.4), ("a", 1, 35.0, 140.1, 4.0), ("b", 2, 35.1, 140.0, 4.1)])
    now = T0 + pd.Timedelta(hours=3)
    labelled, sits = situations(cat, now)
    p = write_report(tmp_path / "r.html", labelled, sits, now, 1, 2.5)
    page = p.read_text(encoding="utf-8")
    assert "leaflet" in page and "__EVENTS__" not in page and "</place>" not in page
