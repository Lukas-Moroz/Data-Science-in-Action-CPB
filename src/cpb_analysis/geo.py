"""Small, deterministic geographic helpers; coordinates are latitude/longitude."""

from __future__ import annotations

import numpy as np

EARTH_RADIUS_KM = 6371.0088


def haversine_km(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Return the great-circle distances between N and M coordinate pairs.

    Both inputs have shape (rows, 2), in degrees ordered latitude, longitude.
    The result has shape (N, M). Distances describe a straight geographic route,
    not a road route or travel time.
    """
    arrays = []
    for values in (a, b):
        values = np.asarray(values, dtype=float)
        if values.ndim != 2 or values.shape[1] != 2:
            raise ValueError("Coordinates must have shape (rows, 2).")
        if not np.isfinite(values).all():
            raise ValueError("Coordinates must be finite.")
        if (np.abs(values[:, 0]) > 90).any() or (np.abs(values[:, 1]) > 180).any():
            raise ValueError("Latitude/longitude outside valid degree ranges.")
        arrays.append(np.radians(values))
    left, right = arrays
    delta = left[:, None, :] - right[None, :, :]
    chord = (
        np.sin(delta[:, :, 0] / 2) ** 2
        + np.cos(left[:, None, 0])
        * np.cos(right[None, :, 0])
        * np.sin(delta[:, :, 1] / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(chord, 0, 1)))
