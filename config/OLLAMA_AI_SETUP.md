# Ollama AI Integration - Quick Setup Guide

This guide shows how to set up AI-powered alert insights using Ollama (local LLM) integrated directly into ThingsBoard.

## Architecture

**OLD (Pre-AI Integration):**
```
Alerts → alert-service → Kafka → ai-insight-service → Database → thingsboard-bridge → ThingsBoard
```

**NEW (AI-Native):**
```
Alerts → alert-service → ThingsBoard Alarm → AI Rule Chain (Ollama) → Device Attributes
```

## Setup Steps (All in UI - 5 Minutes!)

### 1. Start Services

```bash
docker-compose up -d

# Pull Ollama model (one time, ~2GB download)
docker exec -it poc-ollama-1 ollama pull llama3.2:3b
```

### 2. Configure AI Model in ThingsBoard

1. Open ThingsBoard: **http://localhost:9090**
2. Login: `tenant@thingsboard.org` / `tenant`
3. Go to **Resources** → **AI models** (left sidebar)
4. Click **"+"** (Add AI model)
5. Fill in:
   - **Name**: `Alert Insights AI`
   - **Provider**: `Ollama`
   - **Base URL**: `http://ollama:11434`
   - **Model ID**: `llama3.2:3b`
   - **Temperature**: `0.7`
   - **Max tokens**: `500`
6. Click **"Check connectivity"** to verify
7. Click **"Add"**

✅ Done! AI model is ready to use.

### 3. Create AI Rule Chain (Drag & Drop)

1. Go to **Rule Chains** (left sidebar)
2. Click **"+"** → **"Create new rule chain"**
3. Name: `AI Alert Insights`
4. Click **"Add"**
5. Open the new rule chain
6. **Drag these nodes** from the left panel:
   - **Filter** → "Message Type Filter" → Set to `ALARM`
   - **Enrichment** → "Get Telemetry" → Last 20 values
   - **Enrichment** → "Get Attributes" → floor, location, system
   - **External** → **"AI Request"** → Configure:
     - AI Model: `Alert Insights AI`
     - System Prompt: `You are a predictive maintenance expert. Analyze sensor alerts and provide actionable insights.`
     - User Prompt:
       ```
       Alert: ${type}
       Sensor: ${deviceName}
       Location: ${ss_location}, ${ss_floor}
       System: ${ss_system}
       Severity: ${severity}

       Recent data: ${telemetry}

       Provide JSON with: summary, likely_cause, recommended_action, severity_rationale, confidence_explanation
       ```
     - Response Format: `JSON`
   - **Transform** → "Transform" → Parse and format response
   - **Action** → "Save Attributes" → Save to Server scope
   - **Action** → "Log" → For errors
7. **Connect the nodes**:
   - Message Type Filter → Get Telemetry
   - Get Telemetry → Get Attributes
   - Get Attributes → AI Request
   - AI Request → Transform → Save Attributes
   - All failures → Log
8. **Apply changes**

### 4. Link to Root Rule Chain

1. Go to **Rule Chains** → **"Root Rule Chain"**
2. Find where alarms are created
3. Add node: **Rule Chain** → Select `AI Alert Insights`
4. Connect alarm creation → AI Alert Insights
5. **Apply changes**

✅ Setup complete!

## How It Works

When an alert is created:

1. **ThingsBoard receives alarm** via thingsboard-bridge
2. **AI Rule Chain triggers**:
   - Fetches recent sensor readings (last 20 values)
   - Gets device metadata (floor, location, system)
   - Sends context to Ollama with structured prompt
3. **Ollama generates insight** (summary, cause, action, rationale)
4. **Insight saved as device attributes**:
   - `ai_summary`
   - `ai_likely_cause`
   - `ai_recommended_action`
   - `ai_severity_rationale`
   - `ai_confidence_explanation`
   - `ai_generated_at`

## Testing

### Trigger a Test Alert

```bash
# Use the synthetic generator to create anomalies
curl -X POST http://localhost:8000/trigger-leak
```

### View AI Insights

1. Go to **Devices** in ThingsBoard
2. Select a sensor (e.g., LEAK_SENSOR_01)
3. Click **Attributes** tab → **Server attributes**
4. You should see all `ai_*` attributes with the generated insights

## Model Options

Default model: `llama3.2:3b` (~2GB, fast, good for PoC)

Other options for better quality:
- `llama3.1:8b` - Better quality, slower
- `mistral:7b` - Good balance
- `gemma2:9b` - Google's model

To change model:
```bash
# Pull new model
docker exec -it poc-ollama-1 ollama pull llama3.1:8b

# Update in ThingsBoard UI:
# Resources → AI Models → "Ollama Insights Generator" → Edit → Model ID
```

## Advantages Over Custom ai-insight-service

✅ **Faster**: No separate service, no Kafka round-trip
✅ **Simpler**: Fewer moving parts, less code to maintain
✅ **Native**: Uses ThingsBoard's built-in AI capabilities
✅ **Flexible**: Easy to change prompts and models via UI
✅ **Local**: No API costs, data stays private

## Troubleshooting

### Check Ollama Status
```bash
docker exec -it poc-ollama-1 ollama list
curl http://localhost:11434/api/tags
```

### Check ThingsBoard Logs
```bash
docker logs poc-thingsboard-1 -f
```

### Test Ollama Directly
```bash
curl http://localhost:11434/api/generate -d '{
  "model": "llama3.2:3b",
  "prompt": "What is predictive maintenance?",
  "stream": false
}'
```

## Next Steps

1. Customize the AI prompts in the rule chain for your specific use cases
2. Create dashboards showing AI insights alongside telemetry
3. Set up notification rules based on AI-detected severity
4. Remove the old `ai-insight-service` to simplify architecture
