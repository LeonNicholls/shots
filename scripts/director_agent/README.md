# Standalone Director Agent (`scripts/director_agent`)

Autonomous/interactive Python CLI runner powered by the `google-antigravity` SDK. It loads its system instructions directly from `.agents/skills/director-{producer,stage-and-coverage,lookdev-and-repair}/SKILL.md` and orchestrates the deterministic JSON-native `director` CLI tools.

## Setup

Reuse the existing writer virtualenv (which already has `google-antigravity` installed) or create a dedicated venv:

```bash
./scripts/writer/.venv/bin/python scripts/director_agent/main.py --help
```

## Examples

### 1. Autonomous Triage & Cross-Stage Repair

```bash
./scripts/writer/.venv/bin/python scripts/director_agent/main.py \
  --movie-id my_movie_id \
  --mode triage
```

### 2. Targeted Single-Shot Goal with Interactive Follow-up

```bash
./scripts/writer/.venv/bin/python scripts/director_agent/main.py \
  --movie-id my_movie_id \
  --mode stage \
  --shot shot_004 \
  --goal "Fix clipped framing on LIEUTENANT in shot_004, re-render, and verify beauty pass." \
  --interactive
```

### 3. Local RTX 4090 (Ollama) or Ollama Cloud Run

```bash
# Local RTX 4090 Ollama (no GEMINI_API_KEY needed)
./scripts/writer/.venv/bin/python scripts/director_agent/main.py \
  --movie-id my_movie_id \
  --provider ollama \
  --model ollama:qwen4:35b-a3b-q4_K_M \
  --mode triage

# Ollama Cloud (uses OLLAMA_API_KEY loopback auth proxy or local `ollama signin` daemon)
./scripts/writer/.venv/bin/python scripts/director_agent/main.py \
  --movie-id my_movie_id \
  --provider ollama-cloud \
  --model ollama:kimi-k3.1-pro:cloud \
  --mode producer
```

### 4. Dry-Run Audit (No Mutations Executed)

```bash
./scripts/writer/.venv/bin/python scripts/director_agent/main.py \
  --movie-id my_movie_id \
  --mode producer \
  --dry-run
```
