#!/bin/bash
set -e

echo "========================================="
echo " PdM PoC - Quick Start with AI Insights"
echo "========================================="
echo ""

# Start services
echo "📦 Starting services..."
docker-compose up -d

echo ""
echo "⏳ Waiting for services to be ready (30s)..."
sleep 30

# Pull Ollama model
echo ""
echo "🤖 Pulling Ollama model (llama3.2:3b - ~2GB, may take a few minutes)..."
docker exec poc-ollama-1 ollama pull llama3.2:3b

echo ""
echo "✅ Setup Complete!"
echo ""
echo "========================================="
echo " Next Steps (5 minutes in UI)"
echo "========================================="
echo ""
echo "1. Open ThingsBoard: http://localhost:9090"
echo "   Login: tenant@thingsboard.org / tenant"
echo ""
echo "2. Configure AI Model:"
echo "   → Resources → AI models → Add"
echo "   → Name: Alert Insights AI"
echo "   → Provider: Ollama"
echo "   → Base URL: http://ollama:11434"
echo "   → Model ID: llama3.2:3b"
echo "   → Click 'Check connectivity' → Add"
echo ""
echo "3. Create AI Rule Chain:"
echo "   → Rule Chains → + → 'AI Alert Insights'"
echo "   → Add nodes: Filter → Enrichment → AI Request → Save Attributes"
echo "   → See config/OLLAMA_AI_SETUP.md for detailed steps"
echo ""
echo "4. Test it:"
echo "   → curl -X POST http://localhost:8000/trigger-leak"
echo "   → Check Devices → Attributes for ai_* fields"
echo ""
echo "========================================="
echo ""
echo "📚 Full guide: config/OLLAMA_AI_SETUP.md"
echo "🚀 Services:"
echo "   - ThingsBoard: http://localhost:9090"
echo "   - Synthetic Data API: http://localhost:8000"
echo "   - Ollama API: http://localhost:11434"
echo ""
