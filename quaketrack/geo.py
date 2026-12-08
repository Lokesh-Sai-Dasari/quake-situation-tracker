"""Distances and the Gardner-Knopoff aftershock zone size."""
from __future__ import annotations

import numpy as np

EARTH_RADIUS_KM = 6371.0


def haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in km (works on scalars or numpy arrays)."""
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))


def aftershock_radius_km(mag):
    """Gardner & Knopoff (1974) distance window: about 53 km for M6, 70 km for M7, 94 km for M8."""
    return 10 ** (0.1238 * np.asarray(mag, dtype=float) + 0.983)
