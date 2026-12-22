#!/usr/bin/env bash

set -euo pipefail

# ==========================================
# Input configuration
# ==========================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

INPUT_TIF="${1:-$SCRIPT_DIR/data/etopo_wcfa.tif}"
COLOR_FILE="${2:-$SCRIPT_DIR/colors/bathymetry_colors_wcfa.txt}"
OUTPUT_DIR="${3:-$SCRIPT_DIR/../frontend/public/tiles/wcfa/v3}"

# Geographic bounds (WCFA)
MIN_LON=-130.0
MAX_LON=-124.0
MIN_LAT=48.0
MAX_LAT=52.0

# Tile configuration
MIN_ZOOM=0
MAX_ZOOM=9
TILE_SIZE=256
QUALITY=90
PROCESSES=4

# Temporary working directory
WORK_DIR=$(mktemp -d)
trap 'rm -rf "$WORK_DIR"' EXIT

CROPPED_TIF="$WORK_DIR/cropped.tif"
COLORED_TIF="$WORK_DIR/colored.tif"

# ==========================================
# Validate inputs
# ==========================================

if [ ! -f "$INPUT_TIF" ]; then
    echo "Error: Input GeoTIFF not found"
    exit 1
fi

if [ ! -f "$COLOR_FILE" ]; then
    echo "Error: Colour file not found"
    exit 1
fi

for cmd in gdalwarp gdaldem gdalinfo; do
    if ! command -v "$cmd" >/dev/null 2>&1; then
        echo "Error: $cmd is not installed"
        exit 1
    fi
done

if command -v gdal2tiles.py >/dev/null 2>&1; then
    TILE_CMD=gdal2tiles.py
elif command -v gdal2tiles >/dev/null 2>&1; then
    TILE_CMD=gdal2tiles
else
    echo "Error: gdal2tiles is not installed"
    exit 1
fi

# Prevent mixing old and new tiles
if [ -d "$OUTPUT_DIR" ] && [ -n "$(ls -A "$OUTPUT_DIR")" ]; then
    echo "Warning: Output directory is not empty."
    echo "Directory: $OUTPUT_DIR"

    read -r -p "Replace existing tiles? (y/N): " response

    case "$response" in
        [yY]|[yY][eE][sS])
            echo "Removing existing tiles..."
            find "$OUTPUT_DIR" -mindepth 1 -maxdepth 1 -exec rm -rf -- {} +
            ;;
        *)
            echo "Operation cancelled. Existing tiles preserved."
            exit 1
            ;;
    esac
fi

mkdir -p "$OUTPUT_DIR"

# ==========================================
# Step 1: Crop to geographic bounds
# ==========================================

echo "[1/3] Cropping bathymetry GeoTIFF..."

gdalwarp \
    -te "$MIN_LON" "$MIN_LAT" "$MAX_LON" "$MAX_LAT" \
    -te_srs EPSG:4326 \
    -t_srs EPSG:4326 \
    -r bilinear \
    -ot Float32 \
    -dstnodata -99999 \
    -co COMPRESS=DEFLATE \
    "$INPUT_TIF" \
    "$CROPPED_TIF"

# ==========================================
# Step 2: Apply bathymetry colours
# ==========================================

echo "[2/3] Applying colour palette..."

gdaldem color-relief \
    "$CROPPED_TIF" \
    "$COLOR_FILE" \
    "$COLORED_TIF" \
    -alpha \
    -co COMPRESS=DEFLATE

# ==========================================
# Step 3: Generate WebP tiles
# ==========================================

echo "[3/3] Generating XYZ tiles..."

"$TILE_CMD" \
    --xyz \
    --profile=mercator \
    --zoom="$MIN_ZOOM-$MAX_ZOOM" \
    --tilesize="$TILE_SIZE" \
    --tiledriver=WEBP \
    --webp-quality="$QUALITY" \
    --processes="$PROCESSES" \
    --resampling=average \
    --webviewer=none \
    "$COLORED_TIF" \
    "$OUTPUT_DIR"

chmod -R a+rX "$OUTPUT_DIR"

# ==========================================
# Summary
# ==========================================

echo ""
echo "Tile generation complete!"
echo "Output: $OUTPUT_DIR"
echo "Zoom levels: $MIN_ZOOM-$MAX_ZOOM"
echo "Tile count: $(find "$OUTPUT_DIR" -name '*.webp' | wc -l)"
echo "Total size: $(du -sh "$OUTPUT_DIR" | cut -f1)"