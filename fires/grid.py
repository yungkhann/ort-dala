"""The regular latitude/longitude grid shared by the exploration and the model."""

from __future__ import annotations

import numpy as np
import pandas as pd
import shapely

from . import config, regions


def cell_index(lat, lon, deg: float = config.GRID_DEG) -> tuple[np.ndarray, np.ndarray]:
    """Row/column of the grid cell containing each point."""
    row = np.floor(np.asarray(lat, dtype=float) / deg).astype(int)
    col = np.floor(np.asarray(lon, dtype=float) / deg).astype(int)
    return row, col


def cell_id(row, col) -> np.ndarray:
    return np.char.add(np.char.add(np.asarray(row).astype(str), "_"), np.asarray(col).astype(str))


def country_cells(deg: float = config.GRID_DEG) -> pd.DataFrame:
    """Every grid cell whose centre lies inside Kazakhstan."""
    kz = regions.load_country()
    minx, miny, maxx, maxy = kz.bounds
    rows = np.arange(int(np.floor(miny / deg)), int(np.ceil(maxy / deg)))
    cols = np.arange(int(np.floor(minx / deg)), int(np.ceil(maxx / deg)))
    R, C = np.meshgrid(rows, cols, indexing="ij")
    R, C = R.ravel(), C.ravel()
    lat_c, lon_c = (R + 0.5) * deg, (C + 0.5) * deg
    inside = shapely.contains_xy(kz, lon_c, lat_c)
    return pd.DataFrame({"row": R[inside], "col": C[inside],
                         "lat": lat_c[inside], "lon": lon_c[inside]})
