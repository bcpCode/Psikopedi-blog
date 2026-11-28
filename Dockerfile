# Stage 1: build the admin panel (a static single-page app). Only its output,
# panel/dist, goes into the final image; Node does not.
FROM node:26-slim AS panel
WORKDIR /panel
COPY panel/package.json panel/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY panel/ ./
RUN npm run build

# Stage 2: the application.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Pick up Debian security fixes released after the base image was built.
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY alembic.ini .
COPY backend ./backend
COPY frontend ./frontend
COPY --from=panel /panel/dist ./panel/dist

# Run as an unprivileged user. Data lives in PostgreSQL; processed images in
# /app/media, a volume (the only directory the app writes to).
RUN useradd --create-home --uid 10001 appuser && mkdir -p /app/media && chown appuser /app/media
USER appuser

ENV PORT=8000 \
    MEDIA_ROOT=/app/media
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/api/health')"

# Migrations are a separate step (`alembic upgrade head`); the web process refuses
# to start against an out-of-date schema.
CMD ["sh", "-c", "exec uvicorn backend.main:create_app --factory --host 0.0.0.0 --port ${PORT} --proxy-headers --no-server-header --timeout-keep-alive 5"]
