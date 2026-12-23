# Built from the project root:  docker build -f infrastructure/Dockerfile .

# ---- 1. Build the React app into plain HTML, CSS and JavaScript ----
FROM node:24-alpine AS frontend
WORKDIR /build
# Copy the package lists first: Docker reuses this layer until they change.
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- 2. The Python application ----
FROM python:3.14-slim AS base
# MALLOC_ARENA_MAX keeps memory use lower, which matters on a 512 MB free server.
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MALLOC_ARENA_MAX=2
WORKDIR /app
COPY backend/requirements.txt ./backend/
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/ ./backend/

# ---- 3. Only for running tests (docker compose run --rm tests) ----
FROM base AS test
COPY backend/requirements-dev.txt ./backend/
RUN pip install --no-cache-dir -r backend/requirements-dev.txt
COPY pyproject.toml ./
COPY tests/ ./tests/
CMD ["pytest", "-p", "no:cacheprovider"]

# ---- 4. What actually runs (the last stage is the default) ----
FROM base AS production
COPY --from=frontend /build/dist ./frontend/dist
COPY infrastructure/start-all.sh ./
RUN useradd --create-home appuser
# Do not run the app as root.
USER appuser
WORKDIR /app/backend
EXPOSE 8000
CMD ["bash", "/app/start-all.sh"]
