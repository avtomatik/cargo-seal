# syntax=docker/dockerfile:1
FROM python:3.13-slim AS builder
ENV PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
COPY packages/mergefolio /build/packages/mergefolio
COPY pyproject.toml README.md /build/
COPY src /build/src
RUN python -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir /build/packages/mergefolio /build

FROM python:3.13-slim AS runtime
ENV PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 CARGO_SEAL_CONFIG=/app/config/settings.toml
RUN groupadd --gid 10001 cargo && useradd --uid 10001 --gid 10001 --no-create-home cargo \
    && mkdir -p /app/config /app/var && chown -R cargo:cargo /app
COPY --from=builder /opt/venv /opt/venv
WORKDIR /app
COPY --chown=cargo:cargo config/settings.toml /app/config/settings.toml
COPY --chown=cargo:cargo fixtures /app/fixtures
USER cargo
EXPOSE 8000
ENTRYPOINT ["cargo-seal"]
CMD ["serve", "--host", "0.0.0.0"]
