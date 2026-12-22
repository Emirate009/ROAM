# Stage 1: Build the React application
FROM node:22-alpine AS build

WORKDIR /app

# Install Node.js dependencies
COPY package.json package-lock.json ./

RUN npm ci

# Copy the frontend source code
COPY . .

# Build the Vite application. Vite copies public/ into dist/, so the map tiles
# in public/tiles (from roam_bathymetry/generate_tiles.sh) are built into the
# image and served at /tiles/. Regenerated tiles need a frontend rebuild.
# gdal2tiles writes owner-only (0600) tiles, which nginx's worker user can't
# read (403), so everything served is made world-readable.
RUN npm run build \
    && chmod -R a+rX dist \
    && if [ -z "$(find dist/tiles -name '*.webp' 2>/dev/null | head -n 1)" ]; then \
        echo "WARNING: no map tiles in frontend/public/tiles. The map will be blank until you run roam_bathymetry/generate_tiles.sh and rebuild." >&2; \
    fi


# Stage 2: Serve the application
FROM nginx:alpine

# Copy compiled frontend, map tiles included
COPY --from=build /app/dist /usr/share/nginx/html

# Copy Nginx configuration
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]