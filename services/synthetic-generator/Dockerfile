FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Copy building-sensors package
COPY packages/building-sensors /app/packages/building-sensors

# Install building-sensors package with all features
RUN pip install --no-cache-dir /app/packages/building-sensors[all]

# Copy service code
COPY services/synthetic-generator/pyproject.toml /app/
COPY services/synthetic-generator/src /app/src

# Install service
RUN pip install --no-cache-dir -e .

# Expose API port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD python -c "import httpx; httpx.get('http://localhost:8000/health')" || exit 1

# Run service
CMD ["python", "-m", "synthetic_generator.main"]
