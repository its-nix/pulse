FROM python:3.12-slim AS base
RUN pip install --no-cache-dir uv
WORKDIR /srv
COPY pyproject.toml uv.lock* ./
RUN uv sync --frozen --no-dev --no-install-project
COPY app ./app
COPY alembic.ini ./
COPY migrations ./migrations
RUN useradd -r -u 10001 appuser
ENV UV_CACHE_DIR=/tmp/uv-cache
USER appuser
EXPOSE 8000
# --proxy-headers/--forwarded-allow-ips trust Caddy's X-Forwarded-For so
# request.client.host (what app/core/ratelimit.py keys on) is the real
# client IP, not Caddy's docker-internal one. Trusting '*' is safe here only
# because this container has no host port mapping (deploy/docker-compose.yml)
# — Caddy is the sole reachable peer on :8000.
CMD ["uv", "run", "--no-sync", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips=*"]
