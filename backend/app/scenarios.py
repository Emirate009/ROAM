"""
The scenario modes, as pure functions that return plots + diagnostics.
"""

import numpy as np

from . import config, plots, sites
from .bathymetry import prepare_bathymetry
from .bellhop_runner import (
    IMPLAUSIBLE_MAX_FRACTION,
    implausible_tl_fraction,
    implausible_tl_warning,
    run_bellhop,
    tl_diagnostics,
)
from .environment import SWEEP_MAX_NUMBER_OF_RANGES, sweep_receiver_depth_step, write_env
from .errors import InputError, ModelError
from .geometry import calculate_terminus_points, compass_to_math_bearing
from .progress import RunProgress
from .ssp import profile_for_plot

# Bathymetry, environment, Bellhop, reading TL, plotting.
STEPS_PER_RUN = 5
# A depth sweep's single run: bathymetry, environment, Bellhop, reading TL; then one plot per depth.
SWEEP_SETUP_STEPS = 4


def _engine(params):
    return config.ENGINES[params.engine]


def _engine_note(params):
    engine = _engine(params)
    sigma = engine.bathy_smooth_sigma_m
    seabed = f"seabed smoothed over {sigma:g} m" if sigma > 0 else "seabed unsmoothed"
    return f"Model: {engine.label}; {seabed}."


def _single_run(ssp_file, x, y, bearing, raylength, source_depth, freq, progress, engine, label="", title="Bellhop - WCFA", sweep_grid=False):
    """Bathymetry -> env -> Bellhop for one source position and depth.

    sweep_grid uses the coarser sweep receiver grid (see SWEEP_* in environment.py).
    """
    dist_km = raylength / 1000.0
    progress.step(f"{label}Bathymetry")
    bathy_range, bathy_depth = prepare_bathymetry(
        x, y, bearing, raylength, source_depth, engine.bathy_smooth_sigma_m
    )
    progress.step(f"{label}Environment")
    deepest_bathy = float(np.max(bathy_depth))
    grid = {}
    if sweep_grid:
        grid = {
            "max_ranges": SWEEP_MAX_NUMBER_OF_RANGES,
            "depth_step": sweep_receiver_depth_step(dist_km, deepest_bathy),
        }
    env_info = write_env(
        ssp_file=ssp_file,
        freq=freq,
        source_depth=source_depth,
        dist_km=dist_km,
        deepest_bathy=deepest_bathy,
        **grid,
    )
    progress.step(f"{label}Bellhop")
    tl, process = run_bellhop(progress, label, engine)
    return {
        "tl": tl,
        "bathy_range": bathy_range,
        "bathy_depth": bathy_depth,
        "env": env_info,
        "dist_km": dist_km,
        "diagnostics": tl_diagnostics(tl),
        "warning": implausible_tl_warning(
            implausible_tl_fraction(tl, dist_km, bathy_range, bathy_depth), title
        ),
        "process": process,
    }


def _source_metres(params):
    """Source lat/lon -> local metres, which the bathymetry slice works in."""
    return sites.lonlat_to_local_metres(params.lon, params.lat)


def _track(params, bearing=None, start=None):
    """The slice as the plots' bearing inset wants it (see plots._add_bearing_inset).

    bearing overrides params.bearing (compass degrees); start overrides the
    source position with local metres (x, y).
    """
    lon, lat = (params.lon, params.lat) if start is None else sites.local_metres_to_lonlat(*start)
    return {
        "lat": float(lat),
        "lon": float(lon),
        "bearing": params.bearing if bearing is None else bearing,
        "range_m": params.range_m,
    }


def run_standard(params, ssp_file, progress):
    """TL heatmap + SSP profile + TL-versus-range slice at the receiver depth."""
    bearing = compass_to_math_bearing(params.bearing)
    x, y = _source_metres(params)
    run = _single_run(
        ssp_file,
        x,
        y,
        bearing,
        params.range_m,
        params.source_depth,
        params.frequency,
        progress,
        _engine(params),
    )
    tl = run["tl"]
    env = run["env"]

    if params.receiver_depth > env.max_model_depth:
        raise InputError(
            f"Receiver depth ({params.receiver_depth} m) is below the deepest "
            f"modelled receiver ({env.max_model_depth:g} m) on this slice."
        )

    progress.step("Plotting")
    ssp_depth, ssp_speed = profile_for_plot(ssp_file)

    figures = [
        plots.transmission_loss_figure(
            f"Bellhop - WCFA | Source Depth: {params.source_depth}m | Frequency: {params.frequency}Hz",
            tl,
            run["bathy_range"],
            run["bathy_depth"],
            params.source_depth,
            params.receiver_depth,
            run["dist_km"],
            track=_track(params),
            range_unit=params.range_unit,
        ),
        plots.tl_slice_figure(
            tl,
            params.receiver_depth,
            env.receiver_depth_step,
            params.range_m,
            params.source_level,
            params.ambient_level,
            params.frequency,
            track=_track(params),
            range_unit=params.range_unit,
        ),
        plots.ssp_figure(ssp_depth, ssp_speed, str(ssp_file)),
    ]

    return {
        "plots": figures,
        "diagnostics": run["diagnostics"],
        "notes": [_engine_note(params), *env.notes],
        "warnings": [run["warning"]] if run["warning"] else [],
        "receiver_spacing_m": round(env.receiver_depth_step, 3),
    }


def _offset_label(offset_m, range_unit):
    """Title suffix for a source moved offset_m along track: '', ' +5km' or ' +2.7 NM'."""
    if offset_m == 0:
        return ""
    if range_unit == "nmi":
        return f" +{offset_m / plots.METRES_PER_NMI:.1f} NM"
    return f" +{offset_m / 1000:g}km"


def run_ranges(params, ssp_file, progress):
    """Same bearing and depth, source stepped 0 / +1 km / +2 km along track."""
    bearing = compass_to_math_bearing(params.bearing)
    figures = []
    diagnostics = []
    notes = [_engine_note(params)]
    warnings = []

    x, y = _source_metres(params)
    offsets = (0, 5000, 10000)
    for index, offset_m in enumerate(offsets, start=1):
        label = _offset_label(offset_m, params.range_unit)
        run_label = f"Run {index}/{len(offsets)}: "
        start_x, start_y, _ = calculate_terminus_points(
            x, y, bearing, offset_m, kind="PCS"
        )
        # The env is rewritten per run so the model depth matches each slice's bathymetry.
        run = _single_run(
            ssp_file,
            start_x,
            start_y,
            bearing,
            params.range_m,
            params.source_depth,
            params.frequency,
            progress,
            _engine(params),
            run_label,
            title=f"Bellhop - WCFA{label}",
        )
        progress.step(f"{run_label}Plotting")
        figures.append(
            plots.transmission_loss_figure(
                f"Bellhop - WCFA{label}",
                run["tl"],
                run["bathy_range"],
                run["bathy_depth"],
                params.source_depth,
                params.receiver_depth,
                run["dist_km"],
                track=_track(params, start=(start_x, start_y)),
                range_unit=params.range_unit,
            )
        )
        diagnostics.append(run["diagnostics"])
        notes.extend(run["env"].notes)
        if run["warning"]:
            warnings.append(run["warning"])

    return {"plots": figures, "diagnostics": diagnostics, "notes": notes, "warnings": warnings}


def run_depths(params, ssp_file, progress):
    """Same slice, source depth stepped by +50 m twice."""
    bearing = compass_to_math_bearing(params.bearing)
    figures = []
    diagnostics = []
    notes = [_engine_note(params)]
    warnings = []

    x, y = _source_metres(params)
    steps = (0, 50, 100)
    for index, step in enumerate(steps, start=1):
        run_label = f"Run {index}/{len(steps)}: "
        source_depth = params.source_depth + step
        run = _single_run(
            ssp_file,
            x,
            y,
            bearing,
            params.range_m,
            source_depth,
            params.frequency,
            progress,
            _engine(params),
            run_label,
            title=f"Bellhop - WCFA | Source Depth: {params.source_depth}m | Frequency: {params.frequency}Hz",
        )
        progress.step(f"{run_label}Plotting")
        figures.append(
            plots.transmission_loss_figure(
                f"Bellhop - WCFA | Source Depth: {params.source_depth}m | Frequency: {params.frequency}Hz",
                run["tl"],
                run["bathy_range"],
                run["bathy_depth"],
                params.source_depth,
                params.receiver_depth,
                run["dist_km"],
                track=_track(params),
                range_unit=params.range_unit,
            )
        )
        diagnostics.append(run["diagnostics"])
        notes.extend(run["env"].notes)
        if run["warning"]:
            warnings.append(run["warning"])

    return {"plots": figures, "diagnostics": diagnostics, "notes": notes, "warnings": warnings}


def run_depth_sweep(params, ssp_file, progress):
    """One Bellhop run covering many source depths, rendered as frames to step through.

    Every frame is a full Bellhop solution for its depth (nothing is
    interpolated), drawn on an identical canvas so switching frames in the
    browser only moves the source and the field. The receiver grid is sized
    for the plot rather than the other modes' grid (see SWEEP_* in
    environment.py) to keep the run short.
    """
    bearing = compass_to_math_bearing(params.bearing)
    x, y = _source_metres(params)
    dist_km = params.range_m / 1000.0
    depths = np.round(np.linspace(params.sweep.min, params.sweep.max, params.sweep.count), 1)

    progress.step("Bathymetry")
    bathy_range, bathy_depth = prepare_bathymetry(
        x, y, bearing, params.range_m, float(depths[-1]), _engine(params).bathy_smooth_sigma_m
    )
    # The source sits at range 0, so it must be above the seabed there, not
    # just above the deepest point along the slice.
    water_depth_at_source = float(bathy_depth[0])
    if depths[-1] >= water_depth_at_source:
        raise InputError(
            f"Deepest sweep depth ({depths[-1]:g} m) must be shallower than the "
            f"water depth at the source ({water_depth_at_source:.1f} m)."
        )

    progress.step("Environment")
    deepest_bathy = float(np.max(bathy_depth))
    env_info = write_env(
        ssp_file=ssp_file,
        freq=params.frequency,
        source_depth=depths,
        dist_km=dist_km,
        deepest_bathy=deepest_bathy,
        max_ranges=SWEEP_MAX_NUMBER_OF_RANGES,
        depth_step=sweep_receiver_depth_step(dist_km, deepest_bathy),
    )
    progress.step("Bellhop")
    tl_stack, _process = run_bellhop(progress, engine=_engine(params))

    empty = [f"{depth:g}" for depth, tl in zip(depths, tl_stack) if not np.isfinite(tl).any()]
    if empty:
        raise ModelError(
            f"Bellhop returned no sound field for source depth(s) {', '.join(empty)} m. "
            "A source at or very near the surface is cancelled by its reflection; "
            "start the sweep a little below the surface."
        )

    if params.receiver_depth > env_info.max_model_depth:
        raise InputError(
            f"Receiver depth ({params.receiver_depth} m) is below the deepest "
            f"modelled receiver ({env_info.max_model_depth:g} m) on this slice."
        )

    fractions = implausible_tl_fraction(tl_stack, dist_km, bathy_range, bathy_depth)
    worst = int(np.argmax(fractions))
    affected = [f"{depth:g}" for depth, f in zip(depths, fractions) if f > IMPLAUSIBLE_MAX_FRACTION]
    sweep_warning = implausible_tl_warning(
        fractions[worst], f"Source depth(s) {', '.join(affected)} m (worst at {depths[worst]:g} m)"
    )

    # One TL axis for every slice, so stepping through depths compares like with like.
    row = int(round(params.receiver_depth / env_info.receiver_depth_step))
    row = max(0, min(row, tl_stack.shape[1] - 1))
    slice_db = -tl_stack[:, row, :]
    slice_db = slice_db[np.isfinite(slice_db)]
    fom = -(params.source_level - params.ambient_level)
    slice_ylim = (
        min(float(np.percentile(slice_db, 0.5)), fom) - 5,
        max(float(np.max(slice_db)), fom) + 5,
    )

    frames = []
    for index, (depth, tl) in enumerate(zip(depths, tl_stack), start=1):
        progress.step(f"Plotting {index}/{len(depths)}")
        frames.append({
            "value": float(depth),
            "tl": plots.transmission_loss_figure(
                f"Bellhop - WCFA | Source Depth: {depth:g}m | Frequency: {params.frequency}Hz",
                tl,
                bathy_range,
                bathy_depth,
                depth,
                params.receiver_depth,
                dist_km,
                tight=False,
                track=_track(params),
                range_unit=params.range_unit,
            ),
            "tl_slice": plots.tl_slice_figure(
                tl,
                params.receiver_depth,
                env_info.receiver_depth_step,
                params.range_m,
                params.source_level,
                params.ambient_level,
                params.frequency,
                ylim=slice_ylim,
                tight=False,
                track=_track(params),
                range_unit=params.range_unit,
            ),
        })

    return {
        "plots": [],
        "sweep_frames": frames,
        "sweep_axis": "Source depth",
        "sweep_unit": "m",
        "diagnostics": tl_diagnostics(tl_stack),
        "notes": [_engine_note(params), *env_info.notes],
        "warnings": [sweep_warning] if sweep_warning else [],
        "receiver_spacing_m": round(env_info.receiver_depth_step, 3),
    }


def sweep_bearings(sweep):
    """Compass bearings for a bearing sweep, running clockwise from min to max.

    max below min sweeps through north (350 -> 10). 0 -> 360 is a full circle,
    spaced so that north is not solved twice.
    """
    span = (sweep.max - sweep.min) % 360
    if span == 0:
        bearings = sweep.min + np.linspace(0, 360, sweep.count, endpoint=False)
    else:
        bearings = sweep.min + np.linspace(0, span, sweep.count)
    return np.round(bearings % 360, 1)


def run_bearing_sweep(params, ssp_file, progress):
    """One Bellhop run per bearing, rendered as frames to step through.

    Unlike source depths, bearings cannot share a run: each one has its own
    bathymetry slice. The runs use the sweep receiver grid (see SWEEP_* in
    environment.py) to keep the total time down.
    """
    x, y = _source_metres(params)
    bearings = sweep_bearings(params.sweep)

    runs = []
    for index, compass in enumerate(bearings, start=1):
        run_label = f"Bearing {index}/{len(bearings)}: "
        title = f"Bellhop - WCFA | Bearing: {compass:g}° | Frequency: {params.frequency}Hz"
        run = _single_run(
            ssp_file,
            x,
            y,
            compass_to_math_bearing(float(compass)),
            params.range_m,
            params.source_depth,
            params.frequency,
            progress,
            _engine(params),
            run_label,
            title=title,
            sweep_grid=True,
        )
        if params.receiver_depth > run["env"].max_model_depth:
            raise InputError(
                f"Receiver depth ({params.receiver_depth} m) is below the deepest modelled "
                f"receiver ({run['env'].max_model_depth:g} m) on the {compass:g}° slice."
            )
        runs.append(run)

    # One TL axis for every slice, so stepping through bearings compares like with like.
    slices = []
    for run in runs:
        row = int(round(params.receiver_depth / run["env"].receiver_depth_step))
        row = max(0, min(row, run["tl"].shape[0] - 1))
        slice_db = -run["tl"][row, :]
        slices.append(slice_db[np.isfinite(slice_db)])
    slice_db = np.concatenate(slices)
    fom = -(params.source_level - params.ambient_level)
    slice_ylim = (
        min(float(np.percentile(slice_db, 0.5)), fom) - 5,
        max(float(np.max(slice_db)), fom) + 5,
    )

    frames = []
    for index, (compass, run) in enumerate(zip(bearings, runs), start=1):
        progress.step(f"Plotting {index}/{len(bearings)}")
        frames.append({
            "value": float(compass),
            "tl": plots.transmission_loss_figure(
                f"Bellhop - WCFA | Bearing: {compass:g}° | Frequency: {params.frequency}Hz",
                run["tl"],
                run["bathy_range"],
                run["bathy_depth"],
                params.source_depth,
                params.receiver_depth,
                run["dist_km"],
                tight=False,
                track=_track(params, bearing=float(compass)),
                range_unit=params.range_unit,
            ),
            "tl_slice": plots.tl_slice_figure(
                run["tl"],
                params.receiver_depth,
                run["env"].receiver_depth_step,
                params.range_m,
                params.source_level,
                params.ambient_level,
                params.frequency,
                ylim=slice_ylim,
                tight=False,
                track=_track(params, bearing=float(compass)),
                range_unit=params.range_unit,
            ),
        })

    # Notes repeat across bearings (same engine, same grid rules); keep each once.
    notes = list(dict.fromkeys(note for run in runs for note in run["env"].notes))
    return {
        "plots": [],
        "sweep_frames": frames,
        "sweep_axis": "Bearing",
        "sweep_unit": "°",
        "diagnostics": [run["diagnostics"] for run in runs],
        "notes": [_engine_note(params), *notes],
        "warnings": [run["warning"] for run in runs if run["warning"]],
    }


def _with_progress(title, number_of_runs, mode):
    """Wrap a mode so each request draws its own progress bar in the terminal."""
    def run(params, ssp_file):
        with RunProgress(title, number_of_runs * STEPS_PER_RUN) as progress:
            return mode(params, ssp_file, progress)
    return run


def _run_depth_sweep_with_progress(params, ssp_file):
    """Depth sweep with a progress bar: one Bellhop run, then one plot step per depth."""
    count = params.sweep.count
    with RunProgress(f"Depth sweep ({count} source depths)", SWEEP_SETUP_STEPS + count) as progress:
        return run_depth_sweep(params, ssp_file, progress)


def _run_bearing_sweep_with_progress(params, ssp_file):
    """Bearing sweep with a progress bar: a full run per bearing."""
    count = params.sweep.count
    with RunProgress(f"Bearing sweep ({count} bearings)", count * STEPS_PER_RUN) as progress:
        return run_bearing_sweep(params, ssp_file, progress)


MODES = {
    "standard": _with_progress("Standard run", 1, run_standard),
    "ranges": _with_progress("Ranges run (3 source positions)", 3, run_ranges),
    "depths": _with_progress("Depths run (3 source depths)", 3, run_depths),
    "sweep_depth": _run_depth_sweep_with_progress,
    "sweep_bearing": _run_bearing_sweep_with_progress,
}
