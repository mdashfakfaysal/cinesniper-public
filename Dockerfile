# Stage 1: Build lean React + Vite frontend
FROM node:22-alpine AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Minimal Python 3.12 runtime (zero headless browser overhead!)
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=Asia/Dhaka \
    CINESNIPER_HOST=0.0.0.0 \
    CINESNIPER_PORT=8420 \
    CINESNIPER_DESKTOP_NOTIFICATIONS=false

WORKDIR /app
RUN addgroup --system cinesniper && adduser --system --ingroup cinesniper cinesniper

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/ ./backend/
COPY fixtures/ ./fixtures/
COPY scripts/ ./scripts/
COPY --from=frontend-builder /build/frontend/dist ./frontend/dist

RUN mkdir -p /app/data /app/logs && chown -R cinesniper:cinesniper /app
USER cinesniper

EXPOSE 8420
HEALTHCHECK --interval=60s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8420/api/health', timeout=3)"

WORKDIR /app/backend
CMD ["python", "-m", "app.main"]
