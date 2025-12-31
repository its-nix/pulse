#!/bin/bash
set -e

# Activate venv if it exists
if [ -d ".venv" ]; then
    source .venv/bin/activate
fi

echo "========================================"
echo "Running Static Analysis (Ruff)"
echo "========================================"
# Check if ruff is installed, if not, skip or warn
if command -v ruff &> /dev/null; then
    ruff check .
else
    echo "WARNING: ruff not found. Skipping linting."
fi

echo ""
echo "========================================"
echo "Running Tests (Pytest)"
echo "========================================"
# Check if pytest is installed
if command -v pytest &> /dev/null; then
    export PYTHONPATH=$PYTHONPATH:.
    pytest -v
else
    echo "ERROR: pytest not found. Please install dev dependencies."
    exit 1
fi

echo ""
echo "✅ All checks passed!"
