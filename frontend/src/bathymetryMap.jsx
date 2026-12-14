
import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";

import { WCFA_BATHYMETRY } from "./bathymetryConfig";
import { bearingLineEnd } from "./bearingLine";
import "./styles.css";

import Control from "ol/control/Control";

/**
 * Width / height of a lat/lon box as drawn on a Web Mercator map. Setting the
 * container to this aspect ratio makes its outline match the tile extent.
 */
function mercatorAspectRatio(bounds) {
  const sw = L.CRS.EPSG3857.project(L.latLng(bounds[0]));
  const ne = L.CRS.EPSG3857.project(L.latLng(bounds[1]));
  return Math.abs(ne.x - sw.x) / Math.abs(ne.y - sw.y);
}

export const WCFA_BOUNDARY = [
  [49.500000, -127.666667],
  [49.500000, -127.233333],
  [49.461667, -127.183333],
  [49.410000, -127.170000],
  [49.250000, -127.041667],
  [49.205000, -127.000000],
  [49.000000, -127.000000],
  [49.000000, -127.666667],
  [49.500000, -127.666667],
];

// Red "+". A divIcon avoids Leaflet's default
// marker PNGs, which don't resolve under Vite without extra setup.
const SOURCE_ICON = L.divIcon({
  className: "source-marker",
  iconSize: [20, 20],
  iconAnchor: [10, 10],
});

function addCoordinateGrid(map, bounds, interval = 0.25) {
  const gridLayer = L.layerGroup();

  const south = bounds.getSouth();
  const north = bounds.getNorth();
  const west = bounds.getWest();
  const east = bounds.getEast();

  // Latitude lines (horizontal)
  for (
    let lat = Math.ceil(south / interval) * interval;
    lat <= north;
    lat += interval
  ) {
    gridLayer.addLayer(
      L.polyline(
        [[lat, west], [lat, east]],
        {
          color: "black",
          weight: 1,
          opacity: 0.4,
          interactive: false,
        }
      )
    );
  }

  // Longitude lines (vertical)
  for (
    let lon = Math.ceil(west / interval) * interval;
    lon <= east;
    lon += interval
  ) {
    gridLayer.addLayer(
      L.polyline(
        [[south, lon], [north, lon]],
        {
          color: "black",
          weight: 1,
          opacity: 0.4,
          interactive: false,
        }
      )
    );
  }

  gridLayer.addTo(map);
  return gridLayer;
}

/**
 * Leaflet bathymetry map.
 *
 * sourceLat / sourceLon: the current source position (strings or numbers;
 *   blank or invalid hides the marker).
 * bearing / rangeM: compass bearing (deg) and range (m) for the dashed
 *   bearing line from the source; blank or invalid hides the line.
 * onPlaceSource(lat, lon): called with numbers when the user clicks the map.
 */
export default function BathymetryMap({
  sourceLat,
  sourceLon,
  bearing,
  rangeM,
  onPlaceSource,
}) {
  const mapRef = useRef(null);
  const containerRef = useRef(null);
  const sourceMarkerRef = useRef(null);
  const bearingLineRef = useRef(null);

  // The map is created once, so its click handler reads the latest callback
  // through a ref rather than capturing the first one.
  const onPlaceSourceRef = useRef(onPlaceSource);
  onPlaceSourceRef.current = onPlaceSource;

  const config = WCFA_BATHYMETRY;

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      minZoom: config.minZoom,
      maxZoom: config.maxZoom,
      maxBounds: config.bounds,
      maxBoundsViscosity: 1,
      zoomControl: true,
      // Allow fractional zoom so fitBounds fills the container exactly
      // instead of snapping to the nearest whole zoom level.
      zoomSnap: 0,
    });

    L.tileLayer(config.tileUrl, {
      minZoom: config.minZoom,
      maxZoom: config.maxZoom,
      maxNativeZoom: config.maxNativeZoom,
      bounds: config.bounds,
      noWrap: true,
      tileSize: 256,
      attribution: config.attribution,
    }).addTo(map);

    // Draw WCFA boundary
    L.polyline(WCFA_BOUNDARY, {
      color: "#e63946",
      weight: 2.5,
      opacity: 0.95,
      lineJoin: "round",
      lineCap: "round",
      interactive: false,
    }).addTo(map);

    const div = document.createElement("div");

    div.className = "depth-legend ol-unselectable ol-control";

    div.innerHTML = `
      <div class="depth-legend-title">Depth (m)</div>
      <div class="depth-legend-bar"></div>
      <div class="depth-legend-labels">
        <span>0</span>
        <span>500</span>
        <span>1,000</span>
        <span>1,500</span>
        <span>2,000</span>
        <span>2,500</span>
      </div>
    `;

    const depthLegend = new Control({
      element: div,
    });

    map.addControl(depthLegend);

    const bounds = L.latLngBounds(
      [49.0, -128.0],
      [50.0, -127.0]
    );

    const grid = addCoordinateGrid(map, bounds, 0.25);

    // Zoom that makes the bounds exactly fill the container. Used as the
    // minimum zoom so the user can't zoom out past the edge of the data.
    const fitZoom = () => {
      map.setMinZoom(config.minZoom); // so getBoundsZoom isn't clamped
      return map.getBoundsZoom(config.bounds);
    };

    map.fitBounds(config.bounds, { animate: false });
    map.setMinZoom(fitZoom());

    // Refit whenever the container changes size (window resize, layout
    // changes). If the user was fully zoomed out, keep it fully zoomed out;
    // otherwise keep their view and just update the zoom-out limit.
    const observer = new ResizeObserver(() => {
      const wasFullyZoomedOut = map.getZoom() <= map.getMinZoom() + 1e-6;
      map.invalidateSize();
      const z = fitZoom();
      if (wasFullyZoomedOut) map.fitBounds(config.bounds, { animate: false });
      map.setMinZoom(z);
    });
    observer.observe(containerRef.current);

    // Click to place the source. Leaflet doesn't fire "click" after a drag,
    // so panning the map won't move the source.
    map.on("click", (event) => {
      const { lat, lng } = event.latlng;
      onPlaceSourceRef.current?.(lat, lng);
    });

    mapRef.current = map;

    return () => {
      observer.disconnect();
      map.remove();
      mapRef.current = null;
      sourceMarkerRef.current = null;
      bearingLineRef.current = null;
    };
  }, [config]);

  // Dashed bearing/range line from the source, like the old matplotlib map.
  // Leaflet draws lines below markers, so the "+" stays on top.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    const end = bearingLineEnd(sourceLat, sourceLon, bearing, rangeM);
    if (!end) {
      bearingLineRef.current?.remove();
      bearingLineRef.current = null;
      return;
    }

    const points = [[Number(sourceLat), Number(sourceLon)], end];
    if (bearingLineRef.current) {
      bearingLineRef.current.setLatLngs(points);
    } else {
      bearingLineRef.current = L.polyline(points, {
        color: "#d00000",
        weight: 2.5,
        opacity: 0.75,
        dashArray: "8 6",
        interactive: false,
      }).addTo(map);
    }
  }, [sourceLat, sourceLon, bearing, rangeM]);

  // Keep the source marker in sync with the lat/lon fields, so typed
  // coordinates show up too, not just clicks.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    const lat = Number.parseFloat(sourceLat);
    const lon = Number.parseFloat(sourceLon);
    const valid =
      Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 90;

    if (!valid) {
      sourceMarkerRef.current?.remove();
      sourceMarkerRef.current = null;
      return;
    }

    if (sourceMarkerRef.current) {
      sourceMarkerRef.current.setLatLng([lat, lon]);
    } else {
      sourceMarkerRef.current = L.marker([lat, lon], {
        icon: SOURCE_ICON,
        interactive: false, // clicks pass through, so you can click again nearby
        keyboard: false,
      }).addTo(map);
    }
  }, [sourceLat, sourceLon]);

  return (
    <figure>
      <div
        ref={containerRef}
        className="bathymetry-map"
        style={{ aspectRatio: mercatorAspectRatio(config.bounds) }}
      />
    </figure>
  );
}
