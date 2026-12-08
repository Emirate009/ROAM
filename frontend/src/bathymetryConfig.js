
export const WCFA_BATHYMETRY = {
  name: "West Coast Firing Area",

  // Static tile URL, relative to frontend/public/
  tileUrl: "/bathymetry/wcfa/v3/{z}/{x}/{y}.webp",

  // Geographic bounding box
  bounds: [
    [48.8, -128.0], // Southwest
    [49.7, -126.7], // Northeast
  ],

  minZoom: 5,
  maxNativeZoom: 9,
  maxZoom: 11,

  attribution: "Bathymetry: NOAA ETOPO 2022",
};
