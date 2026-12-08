"""Bathymetry slice extraction and .bty file writing."""

import threading
from functools import lru_cache

import numpy as np
import pandas as pd
from scipy.interpolate import LinearNDInterpolator
from scipy.ndimage import gaussian_filter1d
from scipy.spatial import ConvexHull, Delaunay

from . import config, sites
from .errors import InputError
from .geometry import calculate_terminus_points

BATHY_STEP_M = 100.0  # spacing of bathymetry samples along the slice (grid is ~150-250 m)
# How much the slice is smoothed depends on the Bellhop engine; see
# config.ENGINES for the values and why.


@lru_cache(maxsize=1)
def load_grid():
    """The bathymetric grid as (xy, depth), cached.

    xy is an (N, 2) array in the model's local metres, worked out from each
    point's lat/lon with sites.lonlat_to_local_metres, as the source and the
    slice are. The file's own x/y columns are not used: grid files written
    before November 2026 measured them from the grid's south-west corner, not
    the model origin, which put every slice ~2.9 km from the source position
    the map shows.
    """
    frame = load_grid_frame()
    x, y = sites.lonlat_array_to_local_metres(frame["Long"].to_numpy(), frame["Lat"].to_numpy())
    return np.column_stack((x, y)), frame["Depth"].to_numpy()


# Points up to this far (m) outside the grid's convex hull still go to the
# interpolator, which settles points on the hull's edge itself.
_HULL_TOLERANCE_M = 1e-3

# The server warms the interpolator in a background thread at startup (see
# main.py). A request arriving meanwhile waits for that build instead of
# starting a second one.
_depth_interpolator_lock = threading.Lock()


def _depth_interpolator():
    """(interpolator, hull equations) for the grid; see _build_depth_interpolator."""
    with _depth_interpolator_lock:
        return _build_depth_interpolator()


@lru_cache(maxsize=1)
def _build_depth_interpolator():
    """Linear interpolator over the grid's Delaunay triangulation, built once (~8 s).

    The grid's survey lines are sparse inside the survey area, and the
    triangulation is what fills the gaps between them. Same triangles and
    values as griddata(method="linear"), but griddata re-triangulates on
    every call. matplotlib's LinearTriInterpolator gives the same values too,
    but building its trapezoid-map search takes ~27 s on the 1.1M-point grid.

    SciPy's own point search is quick inside the grid but falls back to a
    brute-force search (~40 ms a point) for points outside it, so
    _interpolate_depth screens those out first with the hull's equations.
    """
    xy, depth_data = load_grid()
    tri = Delaunay(xy)
    # SciPy builds Delaunay.transform on the first lookup, with LAPACK calls
    # per triangle: ~100 s for this grid. The same transforms vectorised take
    # ~0.2 s. Seeding SciPy's cache attribute is private API: should a SciPy
    # release rename it, SciPy computes the transforms itself again (slowly,
    # to the same values).
    tri._transform = _barycentric_transforms(tri.points, tri.simplices)
    interpolator = LinearNDInterpolator(tri, depth_data)
    return interpolator, ConvexHull(xy).equations


def _barycentric_transforms(points, simplices):
    """
    Delaunay.transform for 2-D triangles, vectorised: for each triangle, the
    inverse of T = [v0 - v2, v1 - v2] (vertices as columns) in rows 0-1 and
    v2 in row 2. NaN for degenerate triangles, by SciPy's rule: a reciprocal
    condition number below 1000 machine epsilons.
    """
    vertices = points[simplices]
    last = vertices[:, 2, :]
    t = (vertices[:, :2, :] - last[:, None, :]).transpose(0, 2, 1)
    a, b, c, d = t[:, 0, 0], t[:, 0, 1], t[:, 1, 0], t[:, 1, 1]
    with np.errstate(divide="ignore", invalid="ignore"):
        inverse = np.stack(
            (np.stack((d, -b), axis=-1), np.stack((-c, a), axis=-1)), axis=1
        ) / (a * d - b * c)[:, None, None]
        rcond = 1.0 / (np.abs(t).sum(axis=1).max(axis=1) * np.abs(inverse).sum(axis=1).max(axis=1))
    transforms = np.concatenate((inverse, last[:, None, :]), axis=1)
    transforms[~(rcond >= 1000 * np.finfo(float).eps)] = np.nan  # also catches NaN
    return transforms


def _interpolate_depth(points):
    """Depth at each (x, y) point; NaN outside the gridded area."""
    interpolator, hull = _depth_interpolator()
    points = np.asarray(points, dtype=float)
    # Each hull row is (unit outward normal, offset): positive outside.
    inside = np.all(points @ hull[:, :2].T + hull[:, 2] <= _HULL_TOLERANCE_M, axis=1)
    depth = np.full(len(points), np.nan)
    if inside.any():
        depth[inside] = interpolator(points[inside])
    return depth


def water_depth_at(x, y):
    """Water depth (m) at one point in local metres, or None outside the grid."""
    depth = float(_interpolate_depth(np.array([[x, y]]))[0])
    return None if np.isnan(depth) else depth


@lru_cache(maxsize=1)
def load_grid_frame():
    """Full grid as a DataFrame (Lat, Long, Depth), cached.

    The file's x/y columns are left out; see load_grid for why.
    """
    return pd.read_csv(
        config.GRID_FILE,
        delimiter=" ",
        names=["Lat", "Long", "Depth", "x", "y"],
        usecols=["Lat", "Long", "Depth"],
        header=0,
        skipinitialspace=True,
    )


def bathymetry_slice(x, y, bearing, raylength, smooth_sigma_m=0.0, step=BATHY_STEP_M):
    """Interpolate depth along the scenario slice, every `step` metres from the source.

    Samples sit at the same ranges whatever the slice length, so a 40 km run
    sees the same seabed over its first 10 km as a 10 km run does. A fixed
    sample count did not: 30 samples over 40 km missed features near the source.

    smooth_sigma_m is the Gaussian smoothing applied along the slice (0 = none).

    Returns (bathy_range_m, bathy_depth_m).
    Raises InputError if the slice leaves the gridded area.
    """
    end_x, end_y, _ = calculate_terminus_points(x, y, bearing, raylength, kind="PCS")

    bathy_range = np.arange(0.0, raylength, step)
    bathy_range = np.append(bathy_range, float(raylength))  # always end at the last receiver
    fraction = bathy_range / raylength
    line_xy = np.column_stack((x + fraction * (end_x - x), y + fraction * (end_y - y)))

    bathy_depth = _interpolate_depth(line_xy)

    if np.isnan(bathy_depth).any():
        raise InputError(
            "Insufficient bathymetry data for this scenario. "
            "Move the source inside the gridded area or shorten the range."
        )

    if smooth_sigma_m > 0:
        bathy_depth = gaussian_filter1d(bathy_depth, smooth_sigma_m / step, mode="nearest")
    return bathy_range, bathy_depth


def write_bty(bathy_range, bathy_depth, path=None):
    """Write the Bellhop bathymetry file. Ranges are written in km."""
    path = path or config.BTY_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as btyfile:
        btyfile.write("'C'\n")
        btyfile.write(f"{len(bathy_depth)}\n")
        for r, d in zip(bathy_range, bathy_depth):
            btyfile.write(f"{r / 1000.0} {d}\n")
    return path


def prepare_bathymetry(x, y, bearing, raylength, source_depth, smooth_sigma_m=0.0):
    """Main function to extract the bathymetry slice and write the .bty file."""
    bathy_range, bathy_depth = bathymetry_slice(x, y, bearing, raylength, smooth_sigma_m)

    if source_depth > float(np.max(bathy_depth)):
        raise InputError(
            f"Source depth ({source_depth} m) cannot exceed the water depth "
            f"({float(np.max(bathy_depth)):.1f} m) along this slice."
        )

    write_bty(bathy_range, bathy_depth)
    return bathy_range, bathy_depth
