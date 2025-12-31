FROM python:3.11-slim

WORKDIR /app

# Install uv
COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv

# Copy dependency files
COPY pyproject.toml uv.lock ./

# Install dependencies
RUN uv sync --frozen --no-dev

# Copy application code
COPY services/thingsboard_bridge /app/services/thingsboard_bridge
COPY common /app/common

# Set python path
ENV PYTHONPATH=/app

# Run the service
CMD ["uv", "run", "python", "-m", "services.thingsboard_bridge.main"]
