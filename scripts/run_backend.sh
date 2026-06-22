#!/usr/bin/env bash
# Start the CaptureFlow backend for a LIVE interactive demo (real LLM agent calls).
# Usage:
#   1) put your key in captureflow/.env   ->   OPENAI_API_KEY=sk-...
#      (optionally PINECONE_API_KEY=... and CAPTUREFLOW_RETRIEVER=live)
#   2) ./scripts/run_backend.sh
set -e
cd "$(dirname "$0")/.."                      # -> captureflow/

# load .env if present
if [ -f .env ]; then set -a; . ./.env; set +a; fi

# defaults for a live demo (LLM agents, offline RAG corpus so no Pinecone needed)
: "${CAPTUREFLOW_PROVIDER:=openai}"
: "${CAPTUREFLOW_RETRIEVER:=local}"
: "${CAPTUREFLOW_DB:=$(pwd)/data/captureflow.db}"
export CAPTUREFLOW_PROVIDER CAPTUREFLOW_RETRIEVER CAPTUREFLOW_DB

if [ "$CAPTUREFLOW_PROVIDER" = "openai" ] && [ -z "$OPENAI_API_KEY" ]; then
  echo "ERROR: OPENAI_API_KEY not set (put it in captureflow/.env). Aborting."; exit 1
fi

# build the local RAG store once (needed when CAPTUREFLOW_RETRIEVER=local)
if [ "$CAPTUREFLOW_RETRIEVER" = "local" ] && [ ! -f data/index/past_proposals.jsonl ]; then
  echo "Building local RAG index..."; python pipeline/load_index.py
fi

echo "==> provider=$CAPTUREFLOW_PROVIDER  retriever=$CAPTUREFLOW_RETRIEVER  db=$CAPTUREFLOW_DB"
echo "==> backend at http://localhost:8000   (docs: /docs)"
cd server && python -m uvicorn app:app --reload --port 8000
