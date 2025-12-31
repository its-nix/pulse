FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY common/ ./common/
COPY services/anomaly/ ./services/anomaly/

ENV PYTHONPATH=/app

CMD ["python", "-m", "services.anomaly.main"]
