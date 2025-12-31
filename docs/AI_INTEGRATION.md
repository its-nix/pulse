# AI Integration - Architectural Simplification

## Decision: ThingsBoard Native AI vs Custom Service

**Date:** 2025-12-30
**Status:** ✅ Implemented

## Context

Originally planned architecture included a separate `ai-insight-service` microservice that would:
- Consume `alerts.created` from Kafka
- Generate insights via templates (M1) or external LLM APIs (M5)
- Persist to database
- Publish `insights.generated` events
- Require bridge service to sync to ThingsBoard

ThingsBoard 4.2+ includes native AI capabilities with support for:
- Multiple LLM providers (OpenAI, Anthropic, Google, Mistral, AWS Bedrock, **Ollama**)
- AI request nodes in rule chains
- Templated prompts with device context
- JSON-structured responses
- Local execution via Ollama (no API costs)

## Decision

**Adopt ThingsBoard's native AI integration** with Ollama for all insight generation.

### What Changed

**Before:**
```
alert-service → Kafka → ai-insight-service → Database → thingsboard-bridge → ThingsBoard
                           (separate microservice)
```

**After:**
```
alert-service → thingsboard-bridge → ThingsBoard Alarm → AI Rule Chain → Ollama → Device Attributes
                                                          (native integration)
```

### Implementation

1. **Removed:**
   - `ai-insight-service` microservice
   - `insights.generated` Kafka topic
   - Insights consumer in thingsboard-bridge
   - Template-based insight generation code

2. **Added:**
   - Ollama container in docker-compose
   - AI model configuration in ThingsBoard
   - AI rule chain (drag-and-drop in UI)
   - Setup scripts and documentation

3. **Service Count:**
   - Before: 6 microservices
   - After: 5 microservices (-17% complexity)

## Benefits

### Speed (Primary Goal)
- ✅ **Faster setup:** 5 minutes in UI vs hours of code
- ✅ **Faster iteration:** Change prompts instantly via UI, no code deployment
- ✅ **Faster insights:** Direct path, no Kafka round-trip

### Simplicity
- ✅ **Less code to maintain:** ~500 lines of Python eliminated
- ✅ **Fewer moving parts:** One less service, one less topic
- ✅ **No Kafka dependency for AI:** ThingsBoard rule engine handles orchestration
- ✅ **Native integration:** Built-in feature, not custom glue code

### Cost & Privacy
- ✅ **Zero API costs:** Ollama runs locally
- ✅ **Data privacy:** Telemetry never leaves infrastructure
- ✅ **Predictable costs:** Fixed compute, no per-token pricing

### Flexibility
- ✅ **Easy model swaps:** Change model in UI, no redeployment
- ✅ **Prompt engineering:** Edit prompts live, see results immediately
- ✅ **Multiple models:** Can configure different models for different use cases

## Tradeoffs

### What We Lose
- ❌ **Kafka event bus for insights:** Can't easily consume insights in other services
- ❌ **Technology agnostic:** Locked into ThingsBoard's AI abstraction
- ❌ **Separate scaling:** AI processing scales with ThingsBoard, not independently

### Why It's Worth It
For a PoC prioritizing **speed**, the benefits massively outweigh the costs:
- We're not building a general-purpose platform (yet)
- ThingsBoard is already our primary UI
- Independent scaling not needed at PoC scale
- Can always add a separate service later if requirements change

## Technical Details

### Ollama Setup
- **Image:** `ollama/ollama:latest`
- **Model:** `llama3.2:3b` (~2GB, fast, good quality)
- **Port:** 11434
- **Volume:** Persistent model storage

### ThingsBoard AI Configuration
- **Provider:** Ollama
- **Base URL:** `http://ollama:11434` (Docker network)
- **Temperature:** 0.7 (balanced creativity/consistency)
- **Max Tokens:** 500 (sufficient for insights)

### Rule Chain Flow
1. **Input:** Alarm created in ThingsBoard
2. **Enrichment:** Fetch last 20 telemetry values
3. **Enrichment:** Get device attributes (floor, location, system)
4. **AI Request:** Send context to Ollama with structured prompt
5. **Transform:** Parse JSON response
6. **Save:** Write insights to device server attributes
7. **Error Handling:** Log failures, don't break alarm creation

### Prompt Structure
```
System: You are a predictive maintenance expert...

User:
Alert: {type}
Sensor: {deviceName}
Location: {location}, {floor}
System: {system}
Severity: {severity}
Recent data: {telemetry}

Provide JSON with:
- summary
- likely_cause
- recommended_action
- severity_rationale
- confidence_explanation
```

## Migration Path

If requirements change and we need a separate service:
1. Keep ThingsBoard AI for real-time operator insights
2. Add event-driven service consuming alarms via REST API
3. Store insights in separate system (data warehouse, etc.)
4. Best of both worlds: fast UI + flexible architecture

## Setup Guide

See: **config/OLLAMA_AI_SETUP.md**

Quick start: `./quick-start.sh`

## Lessons Learned

1. **Research platform capabilities first** - Could have saved hours by checking ThingsBoard docs earlier
2. **UI > Code for PoC** - Faster to configure in UI than write microservice
3. **Native features beat custom integrations** - Less to maintain, better support
4. **Local LLMs are viable** - No need for cloud APIs, Ollama works great

## Future Enhancements

- Experiment with different models (mistral:7b, llama3.1:8b)
- Fine-tune prompts based on feedback
- Add model evaluation metrics
- Create specialized rule chains for different alert types
- Dashboard widgets showing AI insights alongside telemetry
