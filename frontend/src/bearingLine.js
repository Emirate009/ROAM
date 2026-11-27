/**
 * Bearing/range line end point, computed the same way as the backend so the
 * map preview matches the slice the model actually runs:
 *
 *   backend/app/sites.py     lon/lat <-> UTM zone 9N metres (EPSG:32609)
 *   backend/app/geometry.py  straight line in those metres
 *   backend/app/main.py      compass bearing -> math angle (90 - bearing)
 *
 * The bearing is therefore measured from UTM grid north, which here differs
 * from true north by about 1.2 degrees, so a plain geodesic would not match.
 *
 * UTM uses Karney's (2011) Krüger series to 6th order, accurate to well under
 * a millimetre within a zone.
 */

// Keep in sync with config.TARGET_CRS (EPSG:32609 = UTM zone 9N, WGS84).
const UTM_ZONE = 9;

const a = 6378137; // WGS84 semi-major axis (m)
const f = 1 / 298.257223563; // WGS84 flattening
const k0 = 0.9996; // UTM central meridian scale factor
const FALSE_EASTING = 500000;
const LON0 = ((UTM_ZONE - 1) * 6 - 180 + 3) * (Math.PI / 180); // -129 deg

const e = Math.sqrt(f * (2 - f));
const n = f / (2 - f);
const n2 = n * n, n3 = n2 * n, n4 = n3 * n, n5 = n4 * n, n6 = n5 * n;

// Rectifying radius.
const A = (a / (1 + n)) * (1 + n2 / 4 + n4 / 64 + n6 / 256);

// Forward (geographic -> TM) coefficients.
const ALPHA = [
  n / 2 - (2 / 3) * n2 + (5 / 16) * n3 + (41 / 180) * n4 - (127 / 288) * n5 + (7891 / 37800) * n6,
  (13 / 48) * n2 - (3 / 5) * n3 + (557 / 1440) * n4 + (281 / 630) * n5 - (1983433 / 1935360) * n6,
  (61 / 240) * n3 - (103 / 140) * n4 + (15061 / 26880) * n5 + (167603 / 181440) * n6,
  (49561 / 161280) * n4 - (179 / 168) * n5 + (6601661 / 7257600) * n6,
  (34729 / 80640) * n5 - (3418889 / 1995840) * n6,
  (212378941 / 319334400) * n6,
];

// Inverse (TM -> geographic) coefficients.
const BETA = [
  n / 2 - (2 / 3) * n2 + (37 / 96) * n3 - (1 / 360) * n4 - (81 / 512) * n5 + (96199 / 604800) * n6,
  (1 / 48) * n2 + (1 / 15) * n3 - (437 / 1440) * n4 + (46 / 105) * n5 - (1118711 / 3870720) * n6,
  (17 / 480) * n3 - (37 / 840) * n4 - (209 / 4480) * n5 + (5569 / 90720) * n6,
  (4397 / 161280) * n4 - (11 / 504) * n5 - (830251 / 7257600) * n6,
  (4583 / 161280) * n5 - (108847 / 3991680) * n6,
  (20648693 / 638668800) * n6,
];

const RAD = Math.PI / 180;

/** Conformal latitude tangent (tau') from geodetic latitude tangent (tau). */
function conformalTau(tau) {
  const sigma = Math.sinh(e * Math.atanh((e * tau) / Math.sqrt(1 + tau * tau)));
  return tau * Math.sqrt(1 + sigma * sigma) - sigma * Math.sqrt(1 + tau * tau);
}

/** WGS84 lon/lat (degrees) -> UTM zone 9N easting/northing (metres). */
export function lonLatToUtm(lon, lat) {
  const lambda = lon * RAD - LON0;
  const tauP = conformalTau(Math.tan(lat * RAD));

  const xiP = Math.atan2(tauP, Math.cos(lambda));
  const etaP = Math.asinh(Math.sin(lambda) / Math.hypot(tauP, Math.cos(lambda)));

  let xi = xiP;
  let eta = etaP;
  for (let j = 1; j <= 6; j++) {
    xi += ALPHA[j - 1] * Math.sin(2 * j * xiP) * Math.cosh(2 * j * etaP);
    eta += ALPHA[j - 1] * Math.cos(2 * j * xiP) * Math.sinh(2 * j * etaP);
  }

  return [k0 * A * eta + FALSE_EASTING, k0 * A * xi];
}

/** UTM zone 9N easting/northing (metres) -> WGS84 lon/lat (degrees). */
export function utmToLonLat(x, y) {
  const eta = (x - FALSE_EASTING) / (k0 * A);
  const xi = y / (k0 * A);

  let xiP = xi;
  let etaP = eta;
  for (let j = 1; j <= 6; j++) {
    xiP -= BETA[j - 1] * Math.sin(2 * j * xi) * Math.cosh(2 * j * eta);
    etaP -= BETA[j - 1] * Math.cos(2 * j * xi) * Math.sinh(2 * j * eta);
  }

  const sinhEtaP = Math.sinh(etaP);
  const cosXiP = Math.cos(xiP);
  const tauP = Math.sin(xiP) / Math.hypot(sinhEtaP, cosXiP);

  // Newton iteration from conformal back to geodetic latitude.
  let tau = tauP;
  for (let i = 0; i < 10; i++) {
    const tauIP = conformalTau(tau);
    const delta =
      ((tauP - tauIP) / Math.sqrt(1 + tauIP * tauIP)) *
      ((1 + (1 - e * e) * tau * tau) / ((1 - e * e) * Math.sqrt(1 + tau * tau)));
    tau += delta;
    if (Math.abs(delta) < 1e-12) break;
  }

  const lat = Math.atan(tau) / RAD;
  const lon = (LON0 + Math.atan2(sinhEtaP, cosXiP)) / RAD;
  return [lon, lat];
}

/**
 * End point [lat, lon] of the bearing line, or null if any input is blank or
 * invalid. bearing is a compass bearing in degrees (0 = north, clockwise);
 * rangeM is in metres.
 */
export function bearingLineEnd(lat, lon, bearing, rangeM) {
  const values = [lat, lon, bearing, rangeM].map((v) =>
    v === "" || v == null ? NaN : Number(v),
  );
  if (!values.every(Number.isFinite) || values[3] <= 0) return null;
  const [la, lo, b, r] = values;

  const [x, y] = lonLatToUtm(lo, la);
  const theta = (90 - b) * RAD; // compass -> counter-clockwise from +x
  const [endLon, endLat] = utmToLonLat(x + r * Math.cos(theta), y + r * Math.sin(theta));
  return [endLat, endLon];
}
