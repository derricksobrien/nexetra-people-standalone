#!/bin/bash
# deploy/ollama_setup.sh
# ──────────────────────
# Install Ollama and pull the Hermes model on DGX Spark (10.0.0.7).
#
# USAGE:
#   ssh gx10@10.0.0.7
#   bash /path/to/nexetra-people/deploy/ollama_setup.sh

set -euo pipefail

echo "=== Ollama + Hermes setup on DGX Spark ==="

# ── Install Ollama (idempotent) ─────────────────────────────────────────────
if command -v ollama &>/dev/null; then
  echo "Ollama already installed: $(ollama --version)"
else
  echo "Installing Ollama…"
  curl -fsSL https://ollama.com/install.sh | sh
fi

# ── Start Ollama service ─────────────────────────────────────────────────────
echo "Starting Ollama service…"
systemctl enable ollama 2>/dev/null || true
systemctl start ollama 2>/dev/null || ollama serve &
sleep 3

# ── Pull Hermes model ────────────────────────────────────────────────────────
# Hermes 3 (NousResearch) — good at instruction following and structured output
echo "Pulling hermes3 model (this may take a few minutes)…"
ollama pull hermes3

echo ""
echo "Available models:"
ollama list

echo ""
echo "=== Ollama setup complete ==="
echo "API endpoint: http://$(hostname -I | awk '{print $1}'):11434"
echo "Update config.yaml llm.hermes.base_url if the IP differs from 10.0.0.7"
