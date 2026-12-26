FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.7.13 /uv /usr/local/bin/uv
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY backend/review_console ./review_console
RUN uv sync --locked --no-dev
COPY tests/fixtures/runs /app/samples
COPY --from=web /web/dist /app/web
RUN mkdir /data
ENV REVIEW_CONSOLE_DB=/data/console.sqlite \
    REVIEW_CONSOLE_FIXTURES=/app/samples \
    REVIEW_CONSOLE_STATIC=/app/web
EXPOSE 8000
HEALTHCHECK --interval=5s --timeout=3s --retries=12 \
  CMD ["/app/backend/.venv/bin/python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/health')"]
CMD ["/app/backend/.venv/bin/review-console", "serve", "--host", "0.0.0.0", "--port", "8000"]
