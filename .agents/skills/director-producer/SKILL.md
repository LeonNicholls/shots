---
name: director-producer
description: Stage-gate producer control plane for the Shots Director pipeline. Orchestrates end-to-end production (shotlist -> setup -> render -> storyboard/prune -> assets -> location-ref -> style -> motion/edit) using atomic --json CLI primitives, cost-aware model routing, and parallel shot-repair workflows.
---

# Director Producer (Control Plane)

Drive the Shots `director` pipeline as an explicit stage-gate producer over deterministic JSON-native CLI primitives (`npx tsx src/cli.ts director <cmd> --json`). Always inspect `status --json` before retrying expensive AI passes.

## Stage-Gate Sequence

1. **Parse & Compile Shotlist**
   - `npx tsx src/cli.ts director shotlist -i <script.nss.md> [--movie-id <id>] --json`
2. **Stage 3D Set(s) & Render Ground-Truth Plates**
   - `npx tsx src/cli.ts director setup --movie-id <id> [--set <set_id>] [--skip-preview-renders] --json` (use `--set <set_id>` to re-stage a single set, or `--skip-preview-renders` for fast multi-episode geometry/QA sweeps before rendering previews)
   - `npx tsx src/cli.ts director render --movie-id <id> [--previz-video] --json` (add `--previz-video` to export 720p EEVEE `previz.mp4` for animated shots when using Gemini Omni video-edit mode)
   - Run `npx tsx src/cli.ts director status --movie-id <id> --json` and fix any `setup_qa_status == "fail"` or `sync_errors` before styling (see `director-stage-and-coverage`).
   - To fix mannequin body language/pose before styling, run `director patch-shot --movie-id <id> --shot <shot_id> --pose CHAR_ID=<pose_id>` (use `=none` to clear), then re-run `setup` + `render --shot <shot_id> --force-render` (see `director-stage-and-coverage`).
3. **Editorial Rough Check & Prune (Recommended Default — Zero AI Image/Video Cost)**
   - `npx tsx src/cli.ts director storyboard --movie-id <id> --json`
   - `npx tsx src/cli.ts director prune --movie-id <id> --priority must --json`
   - Cut dead shots before spending `2K` image or video generation credits.
4. **Lock Pre-Production Lookdev Plates & Style Pack Gate**
   - `npx tsx src/cli.ts director assets --movie-id <id> --json` (defaults to `2K`; visually inspect `vault/characters/*/dna_sheet.png`, companion `side_profile.png`, and `vault/props/*/reference.png` before styling shots; pass `--no-profile` only for fast drafts)
   - `npx tsx src/cli.ts director location-ref --movie-id <id> --json` (visually inspect `location_ref_realistic*.png`)
   - **Style Pack Curation Gate:** Optionally curate 3–6 approved reference frames in `vault/style_pack/` (strictly excluding 80% near-misses) and set `metadata.cinematography_lock` in `director_sequence.json` so every lookdev/style/motion pass shares a verbatim immutable look lock.
5. **Keyframe Styling (Skip Already-Locked Pre-Prod)**
   - `npx tsx src/cli.ts director style --movie-id <id> --skip-assets --skip-location-ref [--batch] --json` (defaults to `2K`; use `--resolution 1K` for cheap drafts)
   - Run `director status --movie-id <id> --json`. For any shot with `style_qa_passed == false` or `stale_reasons`, triage root cause (`director-lookdev-and-repair` or `director-stage-and-coverage`) instead of blindly re-running the full movie.
6. **Motion, Audio & Unified Finishing**
   - Standard run: `npx tsx src/cli.ts director motion --movie-id <id> --video-model gemini-omni-1.2-flash --silent-video-model ltx-2.5 --video-resolution 360p --video-upscale 2 --upscale-stage final --lens-pass 35mm_subtle [--previz-video] --json`
   - Granular repair: use `director video --shot <id> --json`, `director audio --shot <id> --json`, and `director assemble --movie-id <id> --lens-pass 35mm_subtle --json`.
7. **Rough-Cut Edit & NLE Export**
   - `npx tsx src/cli.ts director edit --movie-id <id> [--lens-pass 35mm_subtle] [--deflicker auto] --json`
8. **Zero-LLM Delivery Signal QA Gate**
   - `npx tsx src/cli.ts director qa --movie-id <id> --target all --json` (verifies black dropouts, freezes, pops, shimmer, intra-scene cut seams, BT.709 color tags, A/V drift, BS.1770-4 LUFS/dBTP, clicks, chops, and HF-floor steps; writes `qa_report.json`).

## Cost & Routing Rules

- Select LLM/QA provider explicitly via `--provider <gemini|ollama|ollama-cloud>` or per-tier `provider:model` specs on `--model`, `--thinking-model`, `--fast-model`, `--qa-model`, and `--decision-model`. Use `--provider ollama` with local ComfyUI models (`qwen-image-2.1`, `ltx-2.5`) for zero-cloud local RTX 4090 runs, or `--provider ollama-cloud` (`kimi-k3.1-pro:cloud`, `mistral-large-4:cloud`) when larger reasoning capacity is needed.
- Route non-dialogue inserts and static reaction cutaways to local `--silent-video-model ltx-2.5` while keeping dialogue takes on `--video-model`.
- Use `--batch` on `director style` / `director assets` / `director location-ref` when styling >= 4 shots with Nano Banana models.
- Never run full-movie `assemble` inside a per-shot loop; pass `--no-assemble-movie` (or call `video` + `audio`) per shot and run `director assemble --movie-id <id> --json` once at the end.

## Parallel Shot-Repair Workflow

When `director status --movie-id <id> --json` reports multiple failed or stale shots, execute the bundled `run_workflow` script:
- Path: `.agents/skills/director-producer/workflows/repair_failed_shots.py`
- Args: `{"movie_id": "<movie_id>", "output_dir": "./output"}`
- It discovers `failed_shots` + `stale_shots`, fans out `parallel()` per-shot repair agents (never concatenating full movie in parallel), and runs a single `director assemble --json` + final `director status --json`.
