---
trigger: glob
globs: "scripts/sim/**,scripts/writer/**"
---

# Self-Improvement Memory (SIM) & CRSI

- **Shared Package & Stores:** Stdlib-only SIM package (`scripts/sim/`) stores structured harness edit history (`modification`, `rationale`, `predicted_outcome`, `observed_outcome`, `provenance`) grouped by root-cause diagnostic codes in `scripts/writer/sim_memory.json` and `blender/sets/generator/sim_memory.json`.
- **CLI & Loops:** Supports `validate`, `render`, `compare`, `record`, and `prune-candidates` via `scripts/sim/cli.py`, an opt-in Writer CRSI loop (`scripts/writer/sim_optimize.py`), isolated Overlord golden evals (`batch_runner.py --tier golden --eval-dir`), and intra-session `RobustAgent` handoff memory (`session_sim_log.json`).
