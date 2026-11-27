import React, { useEffect, useRef, useState } from "react";

import Map from "ol/Map";
import View from "ol/View";
import TileLayer from "ol/layer/Tile";
import XYZ from "ol/source/XYZ";
import { fromLonLat, toLonLat, transformExtent } from "ol/proj";

import Graticule from "ol/layer/Graticule";
import Stroke from "ol/style/Stroke";

import VectorLayer from "ol/layer/Vector";
import VectorSource from "ol/source/Vector";
import Feature from "ol/Feature";
import LineString from "ol/geom/LineString";
import Point from "ol/geom/Point";
import Style from "ol/style/Style";
import RegularShape from "ol/style/RegularShape";
import { getWidth, getHeight } from "ol/extent";

import { bearingLineEnd } from "./bearingLine";
import Control from "ol/control/Control";

import "ol/ol.css";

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

const tileExtent = transformExtent(
  [-128.0, 48.8, -126.7, 49.7],
  "EPSG:4326",
  "EPSG:3857"
);
const TILE_ASPECT = getWidth(tileExtent) / getHeight(tileExtent);

// Red "+" with a thin white halo, like the Leaflet marker: the white cross is
// drawn first and slightly wider, then the red one on top.
const crossStyle = (color, width) =>
    new Style({
        image: new RegularShape({
            points: 4,
            radius: 10,
            radius2: 0,
            angle: 0,
            stroke: new Stroke({ color, width }),
        }),
        zIndex: 2,
    });
const SOURCE_STYLE = [crossStyle("rgba(255, 255, 255, 0.9)", 5), crossStyle("#d00000", 3)];

// Dashed bearing/range line from the source, drawn under the marker.
const BEARING_STYLE = new Style({
    stroke: new Stroke({
        color: "rgba(208, 0, 0, 0.75)",
        width: 2.5,
        lineDash: [8, 6],
    }),
    zIndex: 1,
});

/**
 * OpenLayers bathymetry map.
 *
 * sourceLat / sourceLon: the current source position (strings or numbers;
 *   blank or invalid hides the marker).
 * bearing / rangeM: compass bearing (deg) and range (m) for the dashed
 *   bearing line from the source; blank or invalid hides the line.
 * onPlaceSource(lat, lon): called with numbers when the user clicks the map.
 */
export default function OpenLayersMap({
    sourceLat,
    sourceLon,
    bearing,
    rangeM,
    onPlaceSource,
}) {
    const mapRef = useRef(null);

    // The map is created once, so its click handler reads the latest callback
    // through a ref rather than capturing the first one.
    const onPlaceSourceRef = useRef(onPlaceSource);
    onPlaceSourceRef.current = onPlaceSource;

    // Created once and kept if the map is rebuilt (StrictMode, hot reload).
    // The effects below only swap their geometry; no geometry hides them.
    const [sourceFeature] = useState(() => {
        const feature = new Feature();
        feature.setStyle(SOURCE_STYLE);
        return feature;
    });
    const [bearingFeature] = useState(() => {
        const feature = new Feature();
        feature.setStyle(BEARING_STYLE);
        return feature;
    });

    useEffect(() => {
        const view = new View ({
            center: fromLonLat([-127.5, 49.25]), // Center of the WCFA
            zoom: 9,
            extent: tileExtent,
            showFullExtent: false,
            maxZoom: 11,
        });

        const bathymetryLayer = new TileLayer({
            extent: tileExtent,
            source: new XYZ({
                url: "../tiles/wcfa/v3/{z}/{x}/{y}.webp",
                maxZoom: 9,
                minZoom: 5,
            }),
        });
        
        const gridLayer = new Graticule({
            strokeStyle: new Stroke({
                color: 'rgba(0, 0, 0, 0.4)',
                width: 1,
                lineDash: [4, 4],
            }),
            showLabels: true,
            wrapX: false,
            targetSize: 120, // Interval for grid lines in degrees
        });

        gridLayer.set('lonLabelPosition', 0); // Position of longitude labels
        gridLayer.set('latLabelPosition', 0); // Position of latitude labels

        gridLayer.set('lonLabelFormatter', (lon) => `${lon.toFixed(2)}°`); // Format for longitude labels
        gridLayer.set('latLabelFormatter', (lat) => `${lat.toFixed(2)}°`); // Format for latitude labels

        const WCFABoundaryFeature = new Feature({
            geometry: new LineString(WCFA_BOUNDARY.map(coord => fromLonLat([coord[1], coord[0]]))),
        });

        const boundaryLayer = new VectorLayer({
            source: new VectorSource({
                features: [WCFABoundaryFeature],
            }),
            style: new Style({
                stroke: new Stroke({
                    color: 'red',
                    width: 2,
                }),
            }),
        });

        const sourceLayer = new VectorLayer({
            source: new VectorSource({
                features: [bearingFeature, sourceFeature],
            }),
        });

        const map = new Map({
            target: mapRef.current,
            layers: [bathymetryLayer, gridLayer, boundaryLayer, sourceLayer],
            view: view,
        });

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

        const fitToTiles = () => {
            const mapSize = map.getSize();
            if (!mapSize || !mapSize[0] || !mapSize[1]) return;

            view.setMinZoom(0);
            view.fit(tileExtent, { size: mapSize, padding: [0, 0, 0, 0], nearest: false });
            view.setMinZoom(view.getZoom());
        };

        fitToTiles();

        map.on("change:size", fitToTiles);

        // Click to place the source. "singleclick" skips drags and double-clicks,
        // so panning or double-click zooming won't move the source.
        map.on("singleclick", (event) => {
            const [lon, lat] = toLonLat(event.coordinate);
            onPlaceSourceRef.current?.(lat, lon);
        });

        return () => map.setTarget(null);
    }, [sourceFeature, bearingFeature]);

    // Keep the source marker in sync with the lat/lon fields, so typed
    // coordinates show up too, not just clicks.
    useEffect(() => {
        const lat = Number.parseFloat(sourceLat);
        const lon = Number.parseFloat(sourceLon);
        const valid = Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 90;
        sourceFeature.setGeometry(valid ? new Point(fromLonLat([lon, lat])) : undefined);
    }, [sourceFeature, sourceLat, sourceLon]);

    // Bearing/range line, computed the same way as the backend (bearingLine.js).
    useEffect(() => {
        const end = bearingLineEnd(sourceLat, sourceLon, bearing, rangeM);
        bearingFeature.setGeometry(
            end
                ? new LineString([
                      fromLonLat([Number(sourceLon), Number(sourceLat)]),
                      fromLonLat([end[1], end[0]]),
                  ])
                : undefined
        );
    }, [bearingFeature, sourceLat, sourceLon, bearing, rangeM]);

    return (
        <div
            ref={mapRef}
            style={{ width: "100%", aspectRatio: TILE_ASPECT, cursor: "crosshair" }}
        />
    );
}