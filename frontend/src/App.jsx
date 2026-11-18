import { useEffect, useState } from 'react'
import { getHealth, getMap, getWaterDepth, postRun } from './api'
import SweepPlayer from './SweepPlayer'
import TableAccordion from './TableAccordion'

/**
 * The sweep scenarios. Each sweeps one quantity from min to max in count
 * steps, and is sent to the backend as { mode, sweep: { min, max, count } }.
 * To add a sweep, add an entry here and a matching mode in the backend
 * (SWEEP_MODES in schemas.py, MODES in scenarios.py).
 *
 * replaces: the form field the sweep takes over, which is greyed out.
 */
const SWEEPS = {
  sweep_depth: {
    label: 'Depth sweep',
    defaults: { min: 100, max: 450, count: 10 },
    fields: {
      min: 'Shallowest source depth (m)',
      max: 'Deepest source depth (m)',
      count: 'Number of depths (2-50)',
    },
    replaces: 'source_depth',
    showWaterDepth: true,
    hint: 'Bellhop solves every depth in one run, so run time grows with the number of depths. The source depth field above is not used.',
  },
  sweep_bearing: {
    label: 'Bearing sweep',
    defaults: { min: 0, max: 360, count: 12 },
    fields: {
      min: 'First bearing (°)',
      max: 'Last bearing (°)',
      count: 'Number of bearings (2-50)',
    },
    replaces: 'bearing',
    showWaterDepth: false,
    hint: 'Bellhop runs once per bearing, so this takes about as long as that many standard runs. Bearings step clockwise from first to last; 0 to 360 is a full circle. The bearing field above is not used.',
  },
}

const DEFAULTS = {
  lat: '',
  lon: '',
  bearing: '',
  frequency: 500,
  source_depth: 200,
  receiver_depth: 200,
  source_level: 125,
  ambient_level: 70,
  range_m: 5000,
  mode: 'standard',
  engine: 'bellhop',
  use_current_ssp: false,
  ssp_date: '20250211',
  depth_data: [],
  temperature_data: [],
  // Each sweep keeps its own values, so switching scenario never mixes them up.
  sweeps: Object.fromEntries(Object.entries(SWEEPS).map(([mode, s]) => [mode, { ...s.defaults }])),
}

const MODES = [
  { value: 'standard', label: 'Standard' },
  { value: 'ranges', label: 'Tactical (range)' },
  { value: 'depths', label: 'Tactical (depth)' },
  ...Object.entries(SWEEPS).map(([value, { label }]) => ({ value, label })),
]

const NUMERIC_FIELDS = [
  ['frequency', 'Frequency (Hz)'],
  ['source_depth', 'Source depth (m)'],
  ['receiver_depth', 'Receiver depth (m)'],
  ['source_level', 'Source level (dB)'],
  ['ambient_level', 'Ambient level (dB)'],
  ['range_m', 'Range (m)'],
]

/** Debounce a value so the map preview doesn't refetch on every keystroke. */
function useDebounced(value, delay = 600) {
  const [debounced, setDebounced] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delay)
    return () => clearTimeout(timer)
  }, [value, delay])
  return debounced
}

/** Which configured paths the backend could not find. */
function missingPaths(health) {
  if (!health) return []
  const checks = [
    ['grid_file_exists', 'grid_file', 'Bathymetry grid'],
    ['bellhop_exe_exists', 'bellhop_exe', 'Bellhop executable'],
    ['ssp_dir_exists', 'ssp_dir', 'SSP directory'],
  ]
  return checks
    .filter(([flag]) => health[flag] === false)
    .map(([, pathKey, label]) => `${label}: ${health[pathKey]}`)
}

export default function App() {
  const [form, setForm] = useState(DEFAULTS)
  const [health, setHealth] = useState(null)
  const [backendError, setBackendError] = useState(null)
  const [mapFigure, setMapFigure] = useState(null)
  const [mapError, setMapError] = useState(null)
  const [result, setResult] = useState(null)
  const [error, setError] = useState(null)
  const [running, setRunning] = useState(false)
  // Water depth at the source: { status: 'idle' | 'loading' | 'ready' | 'outside' | 'error', value }
  const [waterDepth, setWaterDepth] = useState({ status: 'idle', value: null })

  const sourcePoint = useDebounced(JSON.stringify({ lat: form.lat, lon: form.lon }))

  const preview = useDebounced(
    JSON.stringify({
      lat: form.lat,
      lon: form.lon,
      bearing: form.bearing,
      range_m: form.range_m,
    }),
  )

  // Reachability + configuration check. Failures here are shown in the UI, but do not throw an exception that would break the whole app.
  useEffect(() => {
    let cancelled = false

    getHealth()
      .then((body) => !cancelled && setHealth(body))
      .catch((err) => !cancelled && setBackendError(err.message))

    return () => {
      cancelled = true
    }
  }, [])

  // Redraw the survey map whenever the source position or bearing settles.
  useEffect(() => {
    if (backendError) return undefined

    const { lat, lon, bearing, range_m } = JSON.parse(preview)
    const params = new URLSearchParams()
    if (lat !== '' && lon !== '') {
      params.set('lat', lat)
      params.set('lon', lon)
      if (bearing !== '') params.set('bearing', bearing)
      if (range_m !== '') params.set('range_m', range_m)
    }

    let cancelled = false
    getMap(params)
      .then((figure) => {
        if (cancelled) return
        setMapFigure(figure)
        setMapError(null)
      })
      .catch((err) => {
        if (cancelled) return
        setMapFigure(null)
        setMapError(err.message)
      })

    return () => {
      cancelled = true
    }
  }, [preview, backendError])

  // Look up the water depth at the source whenever its position settles.
  useEffect(() => {
    const { lat, lon } = JSON.parse(sourcePoint)
    if (backendError || lat === '' || lon === '') {
      setWaterDepth({ status: 'idle', value: null })
      return undefined
    }

    let cancelled = false
    setWaterDepth({ status: 'loading', value: null })
    getWaterDepth(new URLSearchParams({ lat, lon }))
      .then(({ water_depth_m: value }) => {
        if (cancelled) return
        setWaterDepth(value == null ? { status: 'outside', value: null } : { status: 'ready', value })
      })
      .catch(() => !cancelled && setWaterDepth({ status: 'error', value: null }))

    return () => {
      cancelled = true
    }
  }, [sourcePoint, backendError])

  // Keep the depth sweep above the seabed at the source.
  useEffect(() => {
    if (waterDepth.status === 'ready' && Number(form.sweeps.sweep_depth.max) >= waterDepth.value) {
      setForm((prev) => ({
        ...prev,
        sweeps: { ...prev.sweeps, sweep_depth: { ...prev.sweeps.sweep_depth, max: waterDepth.value - 1 } },
      }))
    }
  }, [waterDepth])

  // The selected sweep's entry in SWEEPS, or undefined for the other scenarios.
  const sweep = SWEEPS[form.mode]

  function update(key, value) {
    setForm((prev) => ({ ...prev, [key]: value }))
  }

  /** Edit one value (min, max or count) of the selected sweep. */
  function updateSweep(key, value) {
    setForm((prev) => ({
      ...prev,
      sweeps: { ...prev.sweeps, [prev.mode]: { ...prev.sweeps[prev.mode], [key]: value } },
    }))
  }

  /** Turn a click on the map <img> into a lat/lon, using the pixel and data bounds returned by the backend. */
  function placeSourceFromClick(event) {
    const { pixel_bounds: px, data_bounds: db } = mapFigure ?? {}
    if (!px || !db) return

    const img = event.currentTarget
    const rect = img.getBoundingClientRect()
    const scaleX = img.naturalWidth / rect.width
    const scaleY = img.naturalHeight / rect.height
    const clickX = (event.clientX - rect.left) * scaleX
    const clickY = (event.clientY - rect.top) * scaleY

    if (clickX < px.left || clickX > px.right || clickY < px.top || clickY > px.bottom) {
      return // clicked outside the plotted axes (e.g. on the colorbar or title)
    }

    const fracX = (clickX - px.left) / (px.right - px.left)
    const fracY = (clickY - px.top) / (px.bottom - px.top)
    const lon = db.lon_min + fracX * (db.lon_max - db.lon_min)
    const lat = db.lat_max - fracY * (db.lat_max - db.lat_min)

    setForm((prev) => ({ ...prev, lat: lat.toFixed(5), lon: lon.toFixed(5) }))
  }

  async function runScenario(event) {
    event.preventDefault()
    setRunning(true)
    setError(null)
    setResult(null)

    const { sweeps, ...payload } = form
    for (const key of ['lat', 'lon', 'bearing', ...NUMERIC_FIELDS.map((f) => f[0])]) {
      payload[key] = Number(payload[key])
    }
    if (sweep) {
      const { min, max, count } = sweeps[form.mode]
      payload.sweep = { min: Number(min), max: Number(max), count: Number(count) }
    }

    try {
      setResult(await postRun(payload))
    } catch (err) {
      setError(err.traceback ? `${err.message}\n\n${err.traceback.join('\n')}` : err.message)
    } finally {
      setRunning(false)
    }
  }

  const configProblems = missingPaths(health)

  /** The accordion always has a few trailing blank rows -- drop those rather
   * than sending Number('') === 0 as a bogus (depth 0, temp 0) point, which
   * breaks Bellhop's "depths must be monotone increasing" requirement. */
  function setSsp(rows) {
    const filled = rows
      .filter((row) => row.a.trim() !== '' && row.b.trim() !== '')
      .map((row) => ({ depth: Number(row.a), temp: Number(row.b) }))
      .filter((row) => Number.isFinite(row.depth) && Number.isFinite(row.temp))

    setForm((prev) => ({
      ...prev,
      depth_data: filled.map((row) => row.depth),
      temperature_data: filled.map((row) => row.temp),
    }))
  }

  return (
    <div className="layout">
      <form className="panel" onSubmit={runScenario}>
        <h1>WG Acoustic Ranging</h1>

        {backendError && (
          <p className="error">
            <strong>Backend unreachable</strong>
            {'\n'}
            {backendError}
          </p>
        )}

        {configProblems.length > 0 && (
          <p className="warning">
            <strong>Backend is running but cannot find its data:</strong>
            {'\n'}
            {configProblems.join('\n')}
            {'\n\n'}
            Set WG_DATA_ROOT to the folder containing bellhop/ and ssp/.
          </p>
        )}

        <h2>Source location</h2>

        <p className="hint">Click the map to place the source, or enter coordinates directly.</p>

        <label>
          Latitude (°)
          <input value={form.lat} onChange={(e) => update('lat', e.target.value)} required />
        </label>
        <label>
          Longitude (°)
          <input value={form.lon} onChange={(e) => update('lon', e.target.value)} required />
        </label>
        <label>
          Bearing (deg)
          <input
            value={form.bearing}
            onChange={(e) => update('bearing', e.target.value)}
            disabled={sweep?.replaces === 'bearing'}
            required={sweep?.replaces !== 'bearing'}
          />
        </label>

        <h2>Input parameters</h2>

        {NUMERIC_FIELDS.map(([key, label]) => (
          <label key={key}>
            {label}
            <input
              value={form[key]}
              onChange={(e) => update(key, e.target.value)}
              disabled={sweep?.replaces === key}
            />
          </label>
        ))}

        <h2>Sound Speed Profile</h2>

        <label>
          SSP date (yyyymmdd)
          <input
            value={form.use_current_ssp ? 'current' : form.ssp_date}
            disabled={form.use_current_ssp}
            onChange={(e) => update('ssp_date', e.target.value)}
          />
        </label>

        <label className="checkbox">
          <input
            type="checkbox"
            checked={form.use_current_ssp}
            onChange={(e) => update('use_current_ssp', e.target.checked)}
          />
          Use current SSP
        </label>

        <h2>Manual Temperature Profile</h2>

        <p className="hint">Optional — override the temperature values from the SSP</p>

        <TableAccordion
          title="Enter Temperature Profile"
          columns={['Depth (m)', 'Temperature (°C)']}
          onChange={(rows) => setSsp(rows)}
        />

        <fieldset>
          <legend>Scenario</legend>
          {MODES.map((mode) => (
            <label key={mode.value} className="checkbox">
              <input
                type="radio"
                name="mode"
                value={mode.value}
                checked={form.mode === mode.value}
                onChange={(e) => update('mode', e.target.value)}
              />
              {mode.label}
            </label>
          ))}
        </fieldset>

        {sweep && (
          <>
            {sweep.showWaterDepth && (
              <>
                <p className="hint">
                  {{
                    idle: 'Place the source to see the water depth there.',
                    loading: 'Looking up water depth at the source…',
                    ready: `Water depth at the source: ${waterDepth.value} m`,
                    outside: 'The source is outside the bathymetry grid.',
                    error: 'Could not look up the water depth at the source.',
                  }[waterDepth.status]}
                </p>
                {waterDepth.status === 'ready' && Number(form.sweeps.sweep_depth.max) >= waterDepth.value && (
                  <p className="warning">
                    The deepest source depth must be shallower than {waterDepth.value} m.
                  </p>
                )}
              </>
            )}
            {Object.entries(sweep.fields).map(([key, label]) => (
              <label key={key}>
                {label}
                <input value={form.sweeps[form.mode][key]} onChange={(e) => updateSweep(key, e.target.value)} />
              </label>
            ))}
            <p className="hint">{sweep.hint}</p>
          </>
        )}

        {/* Off runs Porter's original Bellhop; on runs bellhopcxx, its C++ port. The
            backend also smooths the seabed to suit each (ENGINES in backend/app/config.py). */}
        <label className="checkbox" title="bellhopcxx, a C++ port of Bellhop">
          <input
            type="checkbox"
            checked={form.engine === 'fast'}
            disabled={running}
            onChange={(e) => update('engine', e.target.checked ? 'fast' : 'bellhop')}
          />
          Run ROAM Lite (bellhopcxx)
        </label>
        {form.engine === 'fast' && (
          <p className="hint">About 3× quicker; blurs small seabed features (600 m smoothing). Not recommended for areas with significant bathymetric variation.</p>
        )}
        {form.engine === 'bellhop' && health?.porter_bellhop_exe_exists === false && (
          <p className="warning">
            Bellhop not found at {health.porter_bellhop_exe}. Turn on Fast mode, or set WG_PORTER_BELLHOP_EXE to its
            path.
          </p>
        )}

        <button type="submit" disabled={running || !!backendError}>
          {running ? 'Running Bellhop…' : 'Run scenario'}
        </button>

        {error && <p className="error">{error}</p>}
      </form>

      <main className="results">
        {mapError && !backendError && (
          <p className="error">
            <strong>Map could not be drawn</strong>
            {'\n'}
            {mapError}
          </p>
        )}

        {mapFigure && (
          <figure>
            <img
              className="map-image"
              src={mapFigure.image}
              alt="Survey area — click to place the source"
              onClick={placeSourceFromClick}
            />
          </figure>
        )}

        {result?.warnings?.map((warning, i) => (
          <p key={i} className="warning">
            {warning}
          </p>
        ))}

        {result?.notes?.length > 0 && (
          <div className="notes">
            {result.notes.map((note, i) => (
              <p key={i}>{note}</p>
            ))}
          </div>
        )}

        {result?.sweep_frames?.length > 0 && (
          <SweepPlayer frames={result.sweep_frames} axis={result.sweep_axis} unit={result.sweep_unit} />
        )}

        {result?.plots?.map((figure) => (
          <figure key={figure.title}>
            <figcaption>{figure.title}</figcaption>
            <img src={figure.image} alt={figure.title} />
          </figure>
        ))}

        {result?.diagnostics && (
          <details>
            <summary>TL diagnostics</summary>
            <pre>{JSON.stringify(result.diagnostics, null, 2)}</pre>
          </details>
        )}
      </main>
    </div>
  )
}
