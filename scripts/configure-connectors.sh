#!/bin/bash
set -e

echo "Waiting for Kafka Connect to be ready..."
until curl -s http://localhost:8083/connectors > /dev/null 2>&1; do
    echo "Kafka Connect not ready yet, waiting..."
    sleep 5
done

echo "Kafka Connect is ready!"

# Install JDBC connector if not already installed
echo "Installing Confluent JDBC Sink Connector..."
confluent-hub install --no-prompt confluentinc/kafka-connect-jdbc:latest || true

# Wait for connector plugin to be loaded
sleep 10

echo "Creating JDBC Sink Connector for TimescaleDB..."
curl -X POST http://localhost:8083/connectors \
  -H "Content-Type: application/json" \
  -d '{
    "name": "timescaledb-sink",
    "config": {
      "connector.class": "io.confluent.connect.jdbc.JdbcSinkConnector",
      "tasks.max": "2",
      "topics": "sensor.readings",
      "connection.url": "jdbc:postgresql://timescaledb:5432/pdm",
      "connection.user": "pdm_user",
      "connection.password": "pdm_password",
      "auto.create": "false",
      "auto.evolve": "false",
      "insert.mode": "insert",
      "table.name.format": "sensor_readings",
      "pk.mode": "none",
      "key.converter": "org.apache.kafka.connect.json.JsonConverter",
      "value.converter": "org.apache.kafka.connect.json.JsonConverter",
      "value.converter.schemas.enable": "false",
      "key.converter.schemas.enable": "false",
      "transforms": "Cast",
      "transforms.Cast.type": "org.apache.kafka.connect.transforms.Cast$Value",
      "transforms.Cast.spec": "value:float64,floor:int32",
      "errors.tolerance": "all",
      "errors.log.enable": "true",
      "errors.log.include.messages": "true",
      "errors.deadletterqueue.topic.name": "sensor.readings.dlq",
      "errors.deadletterqueue.topic.replication.factor": "1",
      "errors.deadletterqueue.context.headers.enable": "true"
    }
  }' || echo "Connector may already exist"

echo ""
echo "Checking connector status..."
curl -s http://localhost:8083/connectors/timescaledb-sink/status | python3 -m json.tool || echo "Connector not found"

echo ""
echo "==================================="
echo "Kafka Connect configuration complete!"
echo "==================================="
echo ""
echo "Available connectors:"
curl -s http://localhost:8083/connectors | python3 -m json.tool

echo ""
echo "To check connector status:"
echo "  curl http://localhost:8083/connectors/timescaledb-sink/status"
echo ""
echo "To delete connector:"
echo "  curl -X DELETE http://localhost:8083/connectors/timescaledb-sink"
echo ""
