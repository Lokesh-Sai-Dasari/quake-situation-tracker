"""Reasenberg-Jones style aftershock forecasting.

The rate of aftershocks at or above magnitude 4, t days after a mainshock of
magnitude Mm, is

    rate(t) = K * (t + c) ** -p,   with a generic K0(Mm) = 10 ** (a + alpha * (Mm - 4))

p and c (how fast the rate decays) and a, alpha (how productive a mainshock of a
given size usually is) are fit once on past sequences. For a new sequence the
productivity K is then updated from what was actually seen in the first hours:
a gamma prior centred on K0 with shape `shape`, updated by a Poisson count.
That gives a negative-binomial forecast with a mean and an interval.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
from scipy import optimize, stats

MIN_MAG = 4.0


def omori_integral(t1, t2, p, c):
    """Integral of (t + c) ** -p from t1 to t2 (days)."""
    t1 = np.asarray(t1, dtype=float)
    t2 = np.asarray(t2, dtype=float)
    if abs(p - 1.0) < 1e-9:
        return np.log((t2 + c) / (t1 + c))
    return ((t2 + c) ** (1 - p) - (t1 + c) ** (1 - p)) / (1 - p)


def fit_decay(sequences: list[np.ndarray], t_end: float,
              p_grid=None, c_grid=None) -> tuple[float, float]:
    """Pooled maximum-likelihood p and c from many sequences' aftershock times.

    Each sequence's own productivity cancels out when we condition on its count,
    so only the shape of the decay is fit here.
    """
    p_grid = np.round(np.arange(0.5, 1.81, 0.02), 3) if p_grid is None else p_grid
    c_grid = np.geomspace(0.002, 1.0, 40) if c_grid is None else c_grid
    times = [np.asarray(s, dtype=float) for s in sequences if len(s)]
    allt = np.concatenate(times) if times else np.array([])
    counts = np.array([len(s) for s in times])
    best, best_ll = (1.0, 0.05), -np.inf
    for p in p_grid:
        for c in c_grid:
            ll = -p * np.log(allt + c).sum() - counts.sum() * np.log(omori_integral(0.0, t_end, p, c))
            if ll > best_ll:
                best, best_ll = (float(p), float(c)), ll
    return best


def fit_productivity(counts, mags, integrals) -> tuple[float, float]:
    """Poisson MLE of log10 K0 = a + alpha * (Mm - 4)."""
    counts = np.asarray(counts, float)
    dm = np.asarray(mags, float) - MIN_MAG
    integ = np.asarray(integrals, float)

    def nll(theta):
        a, alpha = theta
        mu = 10 ** (a + alpha * dm) * integ
        return float(np.sum(mu - counts * np.log(mu + 1e-300)))

    res = optimize.minimize(nll, x0=[-1.5, 1.0], method="Nelder-Mead",
                            options={"xatol": 1e-6, "fatol": 1e-8, "maxiter": 4000})
    return float(res.x[0]), float(res.x[1])


@dataclass
class Forecaster:
    p: float = 1.08
    c: float = 0.05
    a: float = -1.67
    alpha: float = 0.91
    shape: float = 1.0  # gamma prior shape: low = trust the first day, high = trust the generic model

    def generic_k(self, mainshock_mag: float) -> float:
        return float(10 ** (self.a + self.alpha * (mainshock_mag - MIN_MAG)))

    def _posterior(self, mainshock_mag, n_seen, t_obs):
        k0 = self.generic_k(mainshock_mag)
        r = self.shape + n_seen
        rate = self.shape / k0 + float(omori_integral(0.0, t_obs, self.p, self.c))
        return r, rate

    def forecast(self, mainshock_mag: float, n_seen: int, t_obs: float = 1.0,
                 t_end: float = 8.0, level: float = 0.90) -> dict:
        """Expected count of M4+ aftershocks in (t_obs, t_end] days, given n_seen in (0, t_obs]."""
        r, rate = self._posterior(mainshock_mag, n_seen, t_obs)
        return self._nb(r, rate, t_obs, t_end, level)

    def generic(self, mainshock_mag: float, t_obs: float = 1.0, t_end: float = 8.0,
                level: float = 0.90) -> dict:
        """Same model, but ignoring what the sequence has done so far."""
        return self._nb(self.shape, self.shape / self.generic_k(mainshock_mag), t_obs, t_end, level)

    def log_score(self, mainshock_mag: float, n_seen: int, n_next: int,
                  t_obs: float = 1.0, t_end: float = 8.0) -> float:
        """Log probability the forecast gave to what actually happened (higher is better)."""
        r, rate = self._posterior(mainshock_mag, n_seen, t_obs)
        i_fut = float(omori_integral(t_obs, t_end, self.p, self.c))
        return float(stats.nbinom(r, rate / (rate + i_fut)).logpmf(n_next))

    def _nb(self, r, rate, t_obs, t_end, level):
        i_fut = float(omori_integral(t_obs, t_end, self.p, self.c))
        prob = rate / (rate + i_fut)
        dist = stats.nbinom(r, prob)
        lo_q = (1 - level) / 2
        return {"mean": r * i_fut / rate,
                "lo": int(dist.ppf(lo_q)), "hi": int(dist.ppf(1 - lo_q))}

    def save(self, path: Path | str) -> None:
        Path(path).write_text(json.dumps(asdict(self), indent=2))

    @classmethod
    def load(cls, path: Path | str) -> "Forecaster":
        return cls(**json.loads(Path(path).read_text()))
