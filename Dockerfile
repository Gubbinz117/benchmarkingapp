# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:0.13.16 AS uv

# Optional HTTPS address, see docs/HTTPS.md. Update with each release.
FROM tailscale/tailscale:v1.106.6 AS tailscale

FROM python:3.14.11-slim-trixie AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/venv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev
COPY . .
RUN SECRET_KEY=build-only /venv/bin/python manage.py collectstatic --noinput

FROM python:3.14.11-slim-trixie AS runtime
ARG APP_VERSION=dev
LABEL org.opencontainers.image.title="benchmarkingapp" \
      org.opencontainers.image.source="https://github.com/Gubbinz117/benchmarkingapp" \
      org.opencontainers.image.version="${APP_VERSION}"
# Chrome and its driver make the PDFs. The font is for symbols that Open Sans lacks.
RUN apt-get update \
 && apt-get install -y --no-install-recommends chromium chromium-driver fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app \
 && install -d -o app -g app /data
COPY --from=tailscale /usr/local/bin/tailscale /usr/local/bin/tailscaled /usr/local/bin/
COPY --from=build /venv /venv
COPY --from=build /app /app
ENV PATH="/venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DATA_DIR=/data \
    APP_VERSION="${APP_VERSION}"
WORKDIR /app
USER app
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD ["python", "deploy/healthcheck.py"]
CMD ["/app/deploy/entrypoint.sh"]

# Build with `--target smoke` to test the image from the inside. Not shipped.
FROM runtime AS smoke
RUN timeout 300 deploy/smoke-test.sh

# Default target: the release image.
FROM runtime AS release
