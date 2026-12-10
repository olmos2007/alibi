# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
# Benchmark a local Ollama model on the 30-document case and write the scores into README.md.
# Usage (PowerShell, from the repo root):   .\scripts\benchmark_ollama.ps1 qwen2.5:14b
#                                           .\scripts\benchmark_ollama.ps1 llama3.1:8b
param([string]$Model = "qwen2.5:14b")
$ErrorActionPreference = "Stop"
$slug = ($Model -replace '[^A-Za-z0-9._-]', '_')
ollama pull $Model
$env:ALIBI_LLM_BASE_URL = "http://localhost:11434/v1"
$env:ALIBI_LLM_MODEL = $Model
$sw = [Diagnostics.Stopwatch]::StartNew()
python -m alibi build --source llm --cache "data/extracted/$slug" --out "data/case_$slug.rl"
$sw.Stop()
Write-Host ("Extraction took {0:N1} min" -f $sw.Elapsed.TotalMinutes)
python -m alibi eval --cache "data/extracted/$slug" --label "$Model (Ollama)" --write-readme
