# Stage 1: Build the React application
FROM node:22-alpine AS build

WORKDIR /app

# Install Node.js dependencies
COPY package.json package-lock.json ./

RUN npm ci

# Copy the frontend source code
COPY . .

# Build the Vite application
RUN npm run build


# Stage 2: Serve the application
FROM nginx:alpine

# Copy compiled frontend
COPY --from=build /app/dist /usr/share/nginx/html

# Create a directory for externally mounted tiles
RUN mkdir -p /usr/share/nginx/html/tiles

# Copy Nginx configuration
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]