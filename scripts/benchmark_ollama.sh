#!/usr/bin/env bash
# Benchmark a local Ollama model on the 30-document case and write the scores into README.md.
# Usage:  ./scripts/benchmark_ollama.sh qwen2.5:14b      ./scripts/benchmark_ollama.sh llama3.1:8b
set -euo pipefail
MODEL="${1:-qwen2.5:14b}"
SLUG="$(echo "$MODEL" | tr -c 'A-Za-z0-9._-\n' '_')"
ollama pull "$MODEL"
export ALIBI_LLM_BASE_URL=http://localhost:11434/v1 ALIBI_LLM_MODEL="$MODEL"
start=$(date +%s)
python -m alibi build --source llm --cache "data/extracted/$SLUG" --out "data/case_$SLUG.rl"
echo "Extraction took $(( ($(date +%s) - start) / 60 )) min"
python -m alibi eval --cache "data/extracted/$SLUG" --label "$MODEL (Ollama)" --write-readme
