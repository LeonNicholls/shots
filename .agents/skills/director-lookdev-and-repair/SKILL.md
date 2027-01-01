---
name: director-lookdev-and-repair
description: Lookdev, styling, motion, and audio repair specialist for Shots Director runs. Use when refreshing character DNA sheets or location plates, triaging MannequinEditor QA failures across 3D vs styling boundaries, or fixing video/voice/trim sync per shot.
---

# Director Lookdev & Repair (Assets, Style, Motion & Audio)

Decide cleanly whether a visual/audio defect is **local to lookdev/motion/audio** or **caused upstream by 3D staging**, and repair only the affected shot(s).

## Pre-Production Lookdev Gates

1. **Vault Character & Prop Sheets (`director assets`)**
   - `npx tsx src/cli.ts director assets --movie-id <id> [--character CHAR_A] [--state wounded] [--no-profile] [--force] --json`
   - Defaults to `2K` (`1K` for `nano-banana-2-lite`). Verify 3-panel turnaround sheets (`dna_sheet.png`: headless front left, back middle, 3/4 face portrait right; full color; neutral expression) AND companion `side_profile.png` (90° left/right busts on neutral grey) before styling shots.
   - **DNA Sheet Model-Readability Check:** Confirm crisp silhouette separation, unambiguous facial/prop contours, and consistent nose bridge/jawline/hairline between `dna_sheet.png` and `side_profile.png`. Redesign ambiguous features before locking the vault — downstream models amplify reference ambiguities.
2. **Canonical Set Plate (`director location-ref`) & Style Pack**
   - `npx tsx src/cli.ts director location-ref --movie-id <id> [--set <set_id>] [--force] --json`
   - Verify `location_ref_realistic*.png` locks room lighting and architectural geometry before running shot styling waves. Keep `vault/style_pack/` strictly curated (3–6 approved references; exclude 80% near-misses).

## Cross-Stage QA Triage (`turns/qa_report.json`)

Inspect `shots/<shot_id>/turns/qa_report.json` alongside `beauty.png` and `styled_base.png`:
- **3D Root Cause (escalate upstream):** Subject clipped by lens, furniture blocking torso, wrong character posture/facing, or `beauty.png` framing mismatch -> fix via `director-stage-and-coverage` (`adjust-camera --re-render` or `patch-shot`), then re-run `director style --movie-id <id> --shot <shot_id> --skip-assets --skip-location-ref --force-render --json`.
- **Character Identity/Wardrobe Drift:** Re-generate that character's sheet (`director assets --character <CHAR> --force --json`) and re-style only affected shots.
- **Transient Diffusion Defect (extra fingers, residual mannequin tint, background hallucination):** Re-run `director style --movie-id <id> --shot <shot_id> --skip-assets --skip-location-ref --force-render --json`.
- **Source-Plate-Only Repair Rule:** Always re-run single-detail fixes from the original `beauty.png` (or original previz clip) plus clean vault anchors. NEVER chain-edit an already degraded `styled_base.png` or `motion.mp4`, which compounds diffusion blur and drift.
- **Layer-Isolated Repair Escalation:** If full-frame inpainting repeatedly mutates background architecture when fixing a single subject or prop, isolate the subject/prop repair onto a neutral studio plate or tight sub-frame crop and composite it back over the untouched plate.

## Surgical Motion, Audio & Assembly

- **Regenerate raw video only:** `npx tsx src/cli.ts director video --movie-id <id> --shot <shot_id> --json`
- **Re-run Chatterbox VC / TTS / `silencedetect` trim without regenerating video:**
  `npx tsx src/cli.ts director audio --movie-id <id> --shot <shot_id> [--use-tts] [--no-auto-trim] --json`
- **Re-mux shot(s) & concat movie (zero AI calls):**
  `npx tsx src/cli.ts director assemble --movie-id <id> [--shot <shot_id> --no-assemble-movie] [--deflicker auto] [--no-match-shots] [--target-lufs -16.5] [--ceiling-dbtp -1.6] --json`
- **Run zero-LLM signal QA triage (writes `qa_report.json` & `shots/<shot_id>/signal_qa.json`):**
  `npx tsx src/cli.ts director qa --movie-id <id> [--shot <shot_id>] [--target all|shots|final|edited] [--strict] [--min-snr-db <db>] --json`
