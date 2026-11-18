"""All matplotlib figures, rendered headlessly to base64 PNG.
"""

import base64
import io
from functools import lru_cache

import matplotlib

matplotlib.use("Agg")  # no GUI backend on a server

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import Normalize  # noqa: E402
from matplotlib.patches import Ellipse  # noqa: E402
from matplotlib.tri import Triangulation  # noqa: E402
from shapely import MultiPoint, concave_hull  # noqa: E402

from . import sites  # noqa: E402
from .bathymetry import load_grid_frame  # noqa: E402
from .geometry import calculate_terminus_points  # noqa: E402
from scipy.ndimage import uniform_filter1d

DPI = 110

METRES_PER_NMI = 1852.0

# Units the range plots can show range in. The model works in metres
# throughout; these only rescale the axis and the ranges quoted on the plot.
# unit -> (metres per unit, label, decimals when quoting a range)
RANGE_UNITS = {
    "m": (1.0, "m", 1),
    "nmi": (METRES_PER_NMI, "NM", 2),
}


def range_text(metres, unit="m"):
    """A range for a title or legend, in the given unit: '4321.5 m', '2.33 NM'."""
    per_unit, label, decimals = RANGE_UNITS[unit]
    return f"{metres / per_unit:.{decimals}f} {label}"


def _encode(fig, title, tight=True):
    """
    tight=False keeps the canvas at exactly figsize*dpi pixels, so a pixel
    bounding box captured before saving (see overview_map_figure) still lines
    up with the saved PNG. bbox_inches='tight' crops after the fact and would
    invalidate that mapping.
    """
    buffer = io.BytesIO()
    kwargs = {"format": "png", "dpi": DPI}
    if tight:
        kwargs["bbox_inches"] = "tight"
    fig.savefig(buffer, **kwargs)
    plt.close(fig)
    buffer.seek(0)
    encoded = base64.b64encode(buffer.read()).decode("ascii")
    return {"title": title, "image": f"data:image/png;base64,{encoded}"}


# The source cross and bearing line, drawn the same way on the overview map
# and on the range plots' bearing inset.
SOURCE_STYLE = {"marker": "+", "mew": 2, "color": "red"}
BEARING_LINE_STYLE = {"color": "red", "alpha": 0.6, "linestyle": "dashed", "lw": 2}


@lru_cache(maxsize=1)
def _map_bathymetry():
    """The overview map's bathymetry: (triangulation in lon/lat, depths, colour scale).

    Shared by the overview map and the range plots' bearing inset, so a spot
    on the seabed is the same colour in both.
    """
    lon_lims, lat_lims = _map_extent()
    frame = load_grid_frame()
    # Keep a little grid beyond the axes so the triangulation reaches the edges.
    frame = frame[
        (frame["Long"] > lon_lims[0] - MAP_PAD_LON / 2)
        & (frame["Long"] < lon_lims[1] + MAP_PAD_LON / 2)
        & (frame["Lat"] > lat_lims[0] - MAP_PAD_LAT / 2)
        & (frame["Lat"] < lat_lims[1] + MAP_PAD_LAT / 2)
    ]
    depth = frame["Depth"].to_numpy()
    triangulation = Triangulation(frame["Long"].to_numpy(), frame["Lat"].to_numpy())
    return triangulation, depth, Normalize(float(depth.min()), float(depth.max()))


def _map_aspect():
    """Axes aspect giving equal ground distance per degree at the map's mid-latitude."""
    _lon_lims, lat_lims = _map_extent()
    return 1 / np.cos(np.radians(np.mean(lat_lims)))


def _add_bearing_inset(ax, track):
    """Draw a small top-down view of the slice in the top-right corner of a range plot.

    track is {"lat", "lon", "bearing", "range_m"}: the slice's start, compass
    bearing and length. The inset is a cut-out of the overview map centred on
    the source, north up, with the same bathymetry colours, source cross and
    bearing line; the line reaches most of the way to its rim.
    """
    lat, lon = track["lat"], track["lon"]
    x, y = sites.lonlat_to_local_metres(lon, lat)
    end_x, end_y, _ = calculate_terminus_points(
        x, y, 90.0 - track["bearing"], track["range_m"], "PCS"
    )
    end_lon, end_lat = sites.local_metres_to_lonlat(end_x, end_y)

    # Work in units of the bearing line's length, in degrees of latitude and
    # of longitude, so the disc is round on the page and the line fits in it.
    aspect = _map_aspect()
    unit_lat = float(np.hypot((end_lon - lon) / aspect, end_lat - lat)) or 1e-6
    unit_lon = unit_lat * aspect
    rim = 1.12  # disc radius
    half_width = 1.2

    # zorder: above the plot's own lines, so they do not run across the inset.
    inset = ax.inset_axes([0.895, 0.75, 0.1, 0.24], zorder=10)
    inset.set_xlim(lon - half_width * unit_lon, lon + half_width * unit_lon)
    # Extra room below the disc for the caption.
    inset.set_ylim(lat - 1.52 * unit_lat, lat + half_width * unit_lat)
    inset.set_aspect(aspect)
    inset.axis("off")

    disc = Ellipse(
        (lon, lat), 2 * rim * unit_lon, 2 * rim * unit_lat,
        facecolor="white", edgecolor="0.3", linewidth=0.8,
    )
    inset.add_patch(disc)

    # Only the triangles near the disc: the same triangles as the map, so the
    # same colours, without drawing the whole grid on every plot.
    triangulation, depth, norm = _map_bathymetry()
    corners_lon = triangulation.x[triangulation.triangles]
    corners_lat = triangulation.y[triangulation.triangles]
    near = (
        (corners_lon.max(axis=1) > lon - rim * unit_lon)
        & (corners_lon.min(axis=1) < lon + rim * unit_lon)
        & (corners_lat.max(axis=1) > lat - rim * unit_lat)
        & (corners_lat.min(axis=1) < lat + rim * unit_lat)
    )
    if near.any():
        seabed = inset.tripcolor(
            triangulation.x, triangulation.y, triangulation.triangles[near], depth,
            cmap="Blues", norm=norm, shading="flat",
        )
        seabed.set_clip_path(disc)

    inset.plot([lon, end_lon], [lat, end_lat], **BEARING_LINE_STYLE)
    inset.plot([lon], [lat], markersize=10, **SOURCE_STYLE)
    inset.text(
        0.5, 0.11, f"Bearing {track['bearing']:g}°", transform=inset.transAxes,
        ha="center", va="top", fontsize=7,
        bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.85, "pad": 1},
    )


def transmission_loss_figure(title, tl, bathy_range, bathy_depth, source_depth, receiver_depth, dist_km, tight=True, track=None, range_unit="m"):
    """TL heatmap over range and depth, with range shown in range_unit (see RANGE_UNITS).

    track adds a top-down inset of the slice (see _add_bearing_inset).
    """
    fig, ax = plt.subplots(figsize=(12, 6))

    per_unit, unit_label, _ = RANGE_UNITS[range_unit]
    deepest_model_depth = int(np.ceil(max(bathy_depth) + 1))
    max_range = dist_km * 1000.0 / per_unit

    image = ax.imshow(
        tl,
        vmin=40,
        vmax=90,
        cmap="jet_r",
        aspect="auto",
        extent=[0, max_range, deepest_model_depth, 0],
    )
    ax.fill_between(np.asarray(bathy_range) / per_unit, bathy_depth, deepest_model_depth, color="0.4")
    fig.colorbar(image, ax=ax, label="Transmission loss (dB)")
    ax.axhline(y=receiver_depth, color="black", linestyle="--", linewidth=0.5, label="Receiver")
    ax.plot(0, source_depth, marker=">", markersize=10, color="k", clip_on=False, label="Source")
    ax.set_xlim(0, max_range)
    ax.set_ylim(deepest_model_depth, 0)
    ax.set_xlabel(f"Range ({unit_label})")
    ax.set_ylabel("Depth (m)")
    ax.set_title(title)
    ax.legend(loc="lower right")
    if track is not None:
        _add_bearing_inset(ax, track)

    if not tight:
        fig.tight_layout()
    return _encode(fig, title, tight=tight)


def ssp_figure(ssp_depth, ssp_speed, label):
    fig, ax = plt.subplots(figsize=(5, 7))
    ax.plot(ssp_speed, [-d for d in ssp_depth])
    ax.set_xlabel("Sound speed (m/s)")
    ax.set_ylabel("Depth (m)")
    ax.set_title(f"SSP: {label}")
    ax.grid(alpha=0.3)
    return _encode(fig, f"SSP: {label}")

def tl_slice_figure(tl, receiver_depth, receiver_depth_step, raylength_m, source_level, ambient_level, frequency, ylim=None, tight=True, track=None, range_unit="m"):
    """TL versus range at one receiver depth, with the figure-of-merit line.

    Range is shown in range_unit (see RANGE_UNITS); the smoothing works in
    metres either way. ylim fixes the TL axis, so a sweep's slices share one
    scale. track adds a top-down inset of the slice (see _add_bearing_inset).
    """
    per_unit, unit_label, _ = RANGE_UNITS[range_unit]
    row = int(round(receiver_depth / receiver_depth_step))
    row = max(0, min(row, tl.shape[0] - 1))

    tl_db = [-value for value in tl[row]]

    fig, ax = plt.subplots(figsize=(10, 5))
    slice_x = np.linspace(0, raylength_m, tl.shape[1])

    fom = -(source_level - ambient_level)

    # Average the TL curve to reduce noise and get a more stable figure-of-merit.
    spacing = np.median(np.diff(slice_x))
    window = max(1, round(50 / spacing))

    tl_db_smooth = -np.asarray(tl[row], dtype=float)

    valid = np.isfinite(tl_db_smooth)

    tl_db_smooth[~valid] = np.interp(
        slice_x[~valid],
        slice_x[valid],
        tl_db_smooth[valid]
    )

    smoothed_tl = uniform_filter1d(
        tl_db_smooth,
        size=window,
    )

    smoothed_detected = smoothed_tl >= fom

    # Farthest detectable point after smoothing
    smoothed_indices = np.where(smoothed_detected)[0]
    smoothed_range = (
        slice_x[smoothed_indices[-1]]
        if len(smoothed_indices) else 0
    )

    plot_x = slice_x / per_unit
    ax.plot(plot_x, tl_db, label="Transmission Loss")
    ax.plot(plot_x, smoothed_tl, label=f"Smoothed Transmission Loss", color="orange")
    ax.plot([0, raylength_m / per_unit], [fom, fom], color="red", label=f"Figure of Merit: {fom:.1f} dB")
    ax.plot(
        [smoothed_range / per_unit], [fom], 'ro', markersize=6,
        label=f"Detectable Range: {range_text(smoothed_range, range_unit)}",
    )

    ax.set_xlabel(f"Range ({unit_label})")
    ax.set_ylabel("Transmission loss (dB)")
    ax.set_title(f"TL at {receiver_depth} metres and {frequency} Hz")
    ax.legend(loc="lower left")
    ax.grid(alpha=0.3)
    if ylim is not None:
        ax.set_ylim(*ylim)
    if not tight:
        fig.tight_layout()
    return _encode(fig, f"TL at {receiver_depth} m", tight=tight)


@lru_cache(maxsize=1)
def _land_boundary():
    """Concave hull of the shallow (<50 m) grid points in lon/lat, cached -- it is slow."""
    frame = load_grid_frame()
    land_points = frame.loc[frame["Depth"] < 50, ["Long", "Lat"]].to_numpy()
    hull = concave_hull(MultiPoint(land_points), ratio=0.2)
    lons, lats = hull.exterior.xy
    return np.asarray(lons), np.asarray(lats)


# Map padding around the survey boundary, in degrees (~20 km each way at 49N).
MAP_PAD_LON = 0.3
MAP_PAD_LAT = 0.2


def _map_extent():
    """Lon/lat axis limits: the survey boundary plus MAP_PAD_LON / MAP_PAD_LAT."""
    lon_lims = [min(sites.BOUNDARY_LON) - MAP_PAD_LON, max(sites.BOUNDARY_LON) + MAP_PAD_LON]
    lat_lims = [min(sites.BOUNDARY_LAT) - MAP_PAD_LAT, max(sites.BOUNDARY_LAT) + MAP_PAD_LAT]
    return lon_lims, lat_lims


def overview_map_figure(lat=None, lon=None, bearing=None, raylength=None):
    """
    The bathymetry / survey-area map in lon/lat, optionally with the source
    and bearing line.

    The source is plotted directly. The bearing-line end point is computed in
    local metres, the same way the bathymetry slice is, so the preview line
    matches the slice the model actually uses.
    """
    lon_lims, lat_lims = _map_extent()
    triangulation, depth, norm = _map_bathymetry()

    fig, ax = plt.subplots(figsize=(10, 8), dpi=DPI)
    ax.set_xlim(*lon_lims)
    ax.set_ylim(*lat_lims)
    ax.set_autoscale_on(False)

    tpc = ax.tripcolor(triangulation, depth, cmap="Blues", norm=norm, shading="flat")

    boundary_lon, boundary_lat = _land_boundary()
    ax.plot(boundary_lon, boundary_lat, color="black", lw=0.5)
    ax.fill(boundary_lon, boundary_lat, color="lightgray", alpha=0.5)

    colorbar = fig.colorbar(tpc, ax=ax, label="Depth (m)")
    colorbar.ax.invert_yaxis()

    ax.plot(sites.BOUNDARY_LON, sites.BOUNDARY_LAT, lw=1, color="red")

    if lat is not None and lon is not None:
        ax.plot([lon], [lat], markersize=15, **SOURCE_STYLE)
        if bearing is not None and raylength:
            x, y = sites.lonlat_to_local_metres(lon, lat)
            end_x, end_y, _ = calculate_terminus_points(x, y, bearing, raylength, "PCS")
            end_lon, end_lat = sites.local_metres_to_lonlat(end_x, end_y)
            ax.plot([lon, end_lon], [lat, end_lat], **BEARING_LINE_STYLE)

    ax.set_xlabel("Longitude (°)")
    ax.set_ylabel("Latitude (°)")
    ax.set_title("WCFA Acoustic Modelling")
    ax.set_aspect(_map_aspect(), adjustable="box")

    fig.tight_layout()
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    axes_bbox = ax.get_window_extent(renderer=renderer)
    fig_width_px, fig_height_px = fig.canvas.get_width_height()
    xlim = ax.get_xlim()
    ylim = ax.get_ylim()

    result = _encode(fig, "Survey area", tight=False)
    result["image_size"] = {"width": fig_width_px, "height": fig_height_px}
    result["data_bounds"] = {
        "lon_min": float(xlim[0]), "lon_max": float(xlim[1]),
        "lat_min": float(ylim[0]), "lat_max": float(ylim[1]),
    }
    # Pixel box of the plotted axes within the PNG, top-left origin (matches
    # the coordinate system a browser reports from a click on an <img>).
    result["pixel_bounds"] = {
        "left": float(axes_bbox.x0),
        "right": float(axes_bbox.x1),
        "top": float(fig_height_px - axes_bbox.y1),
        "bottom": float(fig_height_px - axes_bbox.y0),
    }
    return result
