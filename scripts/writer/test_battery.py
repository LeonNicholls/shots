"""test_battery.py — Automated Multi-Genre Benchmark & Evaluation Harness.

Runs test matrices across genres and story ideas from STORY_IDEAS.md:
- Tier Smoke: Zero-token AST/schema/linter/fallback validation across all 22 genres.
- Tier Core: Live evaluation on 5 core structural archetypes (whodunit, open_line, loop, cams, broadcast).
- Tier Broad: Live evaluation on 10 diverse genres.
- Tier Full: Live evaluation across all 22 genres.
- Targeted: --genre <id> [--story <title|index>]

Emits comprehensive reports:
- scripts/writer/evals/<run_id>/eval_report.json
- scripts/writer/evals/<run_id>/eval_report.md
"""

import os
import sys
import json
import time
import asyncio
import argparse
import subprocess
from datetime import datetime
from typing import Dict, Any, List, Optional

# Ensure local imports work
_WRITER_DIR = os.path.dirname(os.path.abspath(__file__))
_WORKSPACE_DIR = os.path.abspath(os.path.join(_WRITER_DIR, "..", ".."))
if _WRITER_DIR not in sys.path:
    sys.path.append(_WRITER_DIR)
if _WORKSPACE_DIR not in sys.path:
    sys.path.insert(0, _WORKSPACE_DIR)

from story_extractor import load_story_matrix, extract_and_save_fixtures
from scripts.sim.schema import extract_diagnostic_codes
from schemas import (
    StoryOutline, SettingSpec, CharacterSpec, PropSpec, ZoneSpec,
    LoopSpec, CameraSpec, GraphicSpec, SeriesSpec, MotifSpec
)
from nss_compiler import compile_nss_header
from genre_prompts import (
    get_genre_architect_prompt,
    get_causal_gate_prompt,
    get_logic_critic_prompt,
    get_continuity_critic_prompt,
    GENERIC_FALLBACK_ARCHITECT_RULES,
)
from runtime_estimator import estimate_script_runtime

TIER_CORE_GENRES = [
    "one_room_mystery",
    "open_line",
    "time_loop_room",
    "security_cam",
    "emergency_broadcast",
]

TIER_BROAD_GENRES = TIER_CORE_GENRES + [
    "dinner",
    "deposition",
    "noir_confession",
    "cursed_pawn_shop",
    "space_capsule",
]


def run_ts_linter(script_path: str, workspace_dir: str, draft_mode: bool = True) -> tuple[bool, str]:
    """Runs TypeScript NSS linter against a script file."""
    catalog_path = os.path.join(workspace_dir, "blender", "standing_sets_catalog.json")
    cmd = ["npx", "tsx", "scripts/generator/cli.ts", "lint", script_path]
    if os.path.exists(catalog_path):
        cmd.extend(["--registry", catalog_path])
    if draft_mode:
        cmd.append("--draft")

    try:
        res = subprocess.run(
            cmd,
            cwd=workspace_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=20
        )
        out = res.stdout.strip()
        passed = (res.returncode == 0) and ("✓ render-ready" in out or "0 error(s)" in out)
        return passed, out
    except Exception as e:
        return False, f"Linter exception: {e}"


def check_genre_invariants(genre_id: str, script_text: str) -> tuple[bool, List[str]]:
    """Checks AST-based genre-specific invariants on screenplay text."""
    issues = []

    # 1. Open Line invariants
    if genre_id == "open_line":
        if "presence: voice_only" not in script_text:
            issues.append("Missing 'presence: voice_only' in CAST declaration for caller")
        if "audio_bed:" not in script_text:
            issues.append("Missing 'audio_bed:' in CAST declaration for caller")
        # Check that caller is never in blocking
        # If @CALLER is declared, search for @CALLER: {zone}
        match = re.search(r"@([A-Z0-9_]+)\s*\n\s*presence:\s*voice_only", script_text)
        if match:
            caller_name = match.group(1)
            if re.search(rf"@{caller_name}:\s*\{{", script_text):
                issues.append(f"Voice-only caller @{caller_name} is illegally assigned to a room zone in blocking")

    # 2. Time Loop Room invariants
    elif genre_id == "time_loop_room":
        if "== LOOP ==" not in script_text:
            issues.append("Missing '== LOOP ==' boneyard block")
        if "persists: true" not in script_text and "persists:" not in script_text:
            issues.append("Missing persistent prop ('persists: true' or 'persists:') in LOOP block")
        if "> RESET." not in script_text and ">RESET." not in script_text:
            issues.append("Missing '> RESET.' transition directive")

    # 3. Security Cam invariants
    elif genre_id == "security_cam":
        if "== CAMERAS ==" not in script_text:
            issues.append("Missing '== CAMERAS ==' boneyard block")
        if "cam: %" not in script_text:
            issues.append("Missing 'cam: %CAM_...' camera binding directive in beats")
        if "timestamp:" not in script_text:
            issues.append("Missing 'timestamp:' OSD timestamp directive in beats")

    # 4. Emergency Broadcast invariants
    elif genre_id == "emergency_broadcast":
        if "== GRAPHICS ==" not in script_text:
            issues.append("Missing '== GRAPHICS ==' boneyard block")
        if "on_air: true" not in script_text:
            issues.append("Missing 'on_air: true' broadcast beat directive")
        if "on_air: false" not in script_text:
            issues.append("Missing 'on_air: false' backstage beat directive")

    # 5. Noir Confession invariants
    elif genre_id == "noir_confession":
        if "== MOTIFS ==" not in script_text:
            issues.append("Missing '== MOTIFS ==' boneyard block")

    # 6. Cursed Pawn Shop invariants
    elif genre_id == "cursed_pawn_shop":
        if "== SERIES ==" not in script_text:
            issues.append("Missing '== SERIES ==' boneyard block")

    # 7. Deposition invariants
    elif genre_id == "deposition":
        if "on_air: true" not in script_text:
            issues.append("Missing 'on_air: true' (on the record) directive")
        if "exhibit" not in script_text.lower():
            issues.append("Missing exhibit prop declaration or role: exhibit")

    # 8. Dinner invariants
    elif genre_id == "dinner":
        if "table" not in script_text.lower():
            issues.append("Missing dining table zone")

    # 9. Space Capsule invariants
    elif genre_id == "space_capsule":
        if "capsule" not in script_text.lower() and "cockpit" not in script_text.lower() and "cabin" not in script_text.lower():
            issues.append("Missing space capsule / cockpit / cabin setting")

    return (len(issues) == 0), issues


import re


def run_smoke_tests() -> Dict[str, Any]:
    """Executes fast, zero-token structural smoke test across all 22 genres."""
    print("=" * 80)
    print("  🧪 RUNNING MULTI-GENRE SMOKE TESTS (Zero-Token AST & Compiler Validation)")
    print("=" * 80)

    base_dir = os.path.dirname(os.path.abspath(__file__))
    workspace_dir = os.path.abspath(os.path.join(base_dir, "..", ".."))
    genres_dir = os.path.join(base_dir, "genres")

    results = {
        "timestamp": datetime.now().isoformat(),
        "tier": "smoke",
        "total_genres": 0,
        "passed_genres": 0,
        "failed_genres": 0,
        "checks": []
    }

    # 1. Verify story matrix extraction
    stories = load_story_matrix()
    print(f"✓ Story Matrix: Loaded {len(stories)} stories across all genres.")

    # 2. Check each genre folder
    all_genres = [d for d in os.listdir(genres_dir) if os.path.isdir(os.path.join(genres_dir, d))]
    results["total_genres"] = len(all_genres)

    temp_test_dir = os.path.join(base_dir, "evals", "tmp_smoke")
    os.makedirs(temp_test_dir, exist_ok=True)

    for genre_id in sorted(all_genres):
        genre_path = os.path.join(genres_dir, genre_id)
        config_path = os.path.join(genre_path, "genre.json")

        check = {
            "genre_id": genre_id,
            "has_config": False,
            "id_matches_dir": False,
            "has_stories": False,
            "prompt_compiles": False,
            "nss_compiles": False,
            "linter_passes": False,
            "passed": False,
            "error": None
        }

        try:
            # Check config exists
            if not os.path.exists(config_path):
                check["error"] = "Missing genre.json"
                results["checks"].append(check)
                continue
            check["has_config"] = True

            with open(config_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)

            # Check genre_id matches dir
            if cfg.get("genre_id") != genre_id:
                check["error"] = f"genre_id '{cfg.get('genre_id')}' != directory '{genre_id}'"
                results["checks"].append(check)
                continue
            check["id_matches_dir"] = True

            # Check stories exist in story matrix
            genre_stories = [s for s in stories if s["genre_id"] == genre_id]
            if not genre_stories:
                check["error"] = f"No stories extracted for genre '{genre_id}'"
                results["checks"].append(check)
                continue
            check["has_stories"] = True

            # Test prompt generation
            arch_prompt = get_genre_architect_prompt(genre_id, cfg, "catalog_summary_mock")
            causal_prompt = get_causal_gate_prompt(genre_id, cfg)
            logic_prompt = get_logic_critic_prompt(genre_id, cfg)
            cont_prompt = get_continuity_critic_prompt(genre_id, cfg)
            if not (arch_prompt and causal_prompt and logic_prompt and cont_prompt):
                check["error"] = "Failed to generate system prompts"
                results["checks"].append(check)
                continue
            check["prompt_compiles"] = True

            # Test deterministic header compilation
            sample_outline = StoryOutline(
                title=f"TEST_{genre_id.upper()}",
                genre_id=genre_id,
                logline=f"A test logline for {genre_id}.",
                setting=SettingSpec(
                    set_id="test_room",
                    exists_in_catalog=False,
                    slug="INT. TEST ROOM - NIGHT",
                    desc="A test room.",
                    zones=["desk", "door"]
                ),
                characters=[
                    CharacterSpec(
                        name="@LEAD",
                        sex="female",
                        age="30s",
                        role="Protagonist",
                        dna="Sharp eyes, dark hair, focused expression",
                        wardrobe_default="Practical work attire",
                    )
                ],
                props=[
                    PropSpec(
                        name="$NOTEBOOK",
                        prompt="A leather notebook",
                        narrative_role="solving_clue",
                        initial_placement="surface({desk}, center)"
                    )
                ],
                parts=[]
            )

            # Add voice_only caller for open_line
            if genre_id == "open_line":
                sample_outline.characters.append(
                    CharacterSpec(
                        name="@CALLER",
                        sex="male",
                        age="40s",
                        role="Caller",
                        dna="Disembodied voice on telephone",
                        wardrobe_default="N/A",
                        presence="voice_only",
                        audio_bed={"claimed": "quiet room", "actual": "rain and thunder"}
                    )
                )

            compiled_header = compile_nss_header(sample_outline, cfg)
            check["nss_compiles"] = bool(compiled_header and "/*== CAST ==" in compiled_header)

            # Test minimal body through linter
            beat_directive = ">> intro | part: 1"
            if genre_id == "security_cam":
                beat_directive = ">> intro | part: 1 | cam: %CAM_01_DESK | timestamp: 00:01:00"
            elif genre_id == "emergency_broadcast":
                beat_directive = ">> intro | part: 1 | on_air: true | cam: %STUDIO_A"

            sample_script = f"{compiled_header}\n\n#TEST_ROOM\n\n{beat_directive}\n\nAction begins here.\n\nFADE OUT.\n"
            test_script_path = os.path.join(temp_test_dir, f"{genre_id}_smoke.nss.md")
            with open(test_script_path, "w", encoding="utf-8") as tf:
                tf.write(sample_script)

            lint_pass, lint_out = run_ts_linter(test_script_path, workspace_dir, draft_mode=True)
            check["linter_passes"] = lint_pass
            if not lint_pass:
                check["error"] = f"Linter failed: {lint_out[:200]}"
                results["checks"].append(check)
                continue

            check["passed"] = True
            results["passed_genres"] += 1
            print(f"  ✓ [{genre_id}] Smoke test PASSED")

        except Exception as ex:
            check["error"] = str(ex)
            print(f"  ✗ [{genre_id}] Smoke test FAILED: {ex}")

        results["checks"].append(check)

    # 3. Test Generic Fallback Prompt for an unknown genre
    mock_unknown_cfg = {
        "genre_id": "mock_custom_genre",
        "display_name": "Mock Custom Sci-Fi",
        "description": "An experimental unconfigured genre"
    }
    fb_prompt = get_genre_architect_prompt("mock_custom_genre", mock_unknown_cfg, "")
    fallback_valid = "Dramatic Structure (Universal High-Stakes Conflict)" in fb_prompt
    print(f"✓ Generic Fallback Prompt Test: {'PASSED' if fallback_valid else 'FAILED'}")

    results["failed_genres"] = results["total_genres"] - results["passed_genres"]
    results["generic_fallback_passed"] = fallback_valid

    print("-" * 80)
    print(f"Smoke Test Summary: {results['passed_genres']}/{results['total_genres']} genres passed.")
    print("=" * 80 + "\n")
    return results


def _get_git_sha(workspace_dir: str) -> str:
    """Return short HEAD SHA for eval provenance, or 'unknown'."""
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=workspace_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=5,
        )
        return res.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def _resolve_writer_models(
    *,
    provider: Optional[str] = None,
    thinking_model: Optional[str] = None,
    model: Optional[str] = None,
    draft_model: Optional[str] = None,
    critic_model: Optional[str] = None,
    fast_model: Optional[str] = None,
) -> Dict[str, str]:
    """Return resolved writer model names matching ollama_client / agent_config defaults."""
    from ollama_client import resolve_writer_model_target

    arch = resolve_writer_model_target("thinking", provider=provider, model_spec=thinking_model)
    draft = resolve_writer_model_target("workhorse", provider=provider, model_spec=draft_model, fallback_workhorse_spec=model)
    critic = resolve_writer_model_target("critic", provider=provider, model_spec=critic_model, fallback_workhorse_spec=model)
    fast = resolve_writer_model_target("fast", provider=provider, model_spec=fast_model, fallback_workhorse_spec=model)
    return {
        "provider": provider or ("ollama-cloud" if draft["is_cloud"] else str(draft["provider"])),
        "thinking": str(arch["model"]),
        "workhorse": str(draft["model"]),
        "critic": str(critic["model"]),
        "fast": str(fast["model"]),
    }


def _extract_diagnostic_codes(v_res: Any, inv_issues: List[str]) -> List[str]:
    """Collect structured diagnostic codes from VerificationResult and genre invariants."""
    codes: List[str] = []
    if v_res is not None:
        for diag in getattr(v_res, "body_lint_diagnostics", []) or []:
            if getattr(diag, "severity", "") == "error" and getattr(diag, "code", None):
                codes.append(str(diag.code))
        for diag in getattr(v_res, "header_lint_diagnostics", []) or []:
            if getattr(diag, "severity", "") == "error" and getattr(diag, "code", None):
                codes.append(str(diag.code))
        codes.extend(extract_diagnostic_codes(getattr(v_res, "exposition_issues", None) or []))
        codes.extend(extract_diagnostic_codes(getattr(v_res, "coverage_issues", None) or []))
        for attr, code in (
            ("logic_audit", "LOGIC_CRITIC_FAIL"),
            ("continuity_audit", "CONTINUITY_CRITIC_FAIL"),
            ("format_audit", "FORMAT_CRITIC_FAIL"),
        ):
            audit = getattr(v_res, attr, None)
            if audit is not None and not getattr(audit, "passed", True):
                codes.append(code)
    if inv_issues:
        codes.append("GENRE_INVARIANT_FAIL")
    return codes


def _get_usage_ledger_path(workspace_dir: str) -> str:
    return os.environ.get("SHOTS_USAGE_LEDGER_PATH") or os.path.join(workspace_dir, "output", "usage_ledger.jsonl")


def _get_usage_ledger_offset(workspace_dir: str) -> int:
    path = _get_usage_ledger_path(workspace_dir)
    return os.path.getsize(path) if os.path.exists(path) else 0


def _usage_ledger_cost_delta(workspace_dir: str, start_pos: int) -> float:
    path = _get_usage_ledger_path(workspace_dir)
    if not os.path.exists(path):
        return 0.0
    total = 0.0
    try:
        with open(path, "r", encoding="utf-8") as f:
            f.seek(start_pos)
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                    total += float(rec.get("estimated_cost") or 0.0)
                except Exception:
                    pass
    except Exception:
        return 0.0
    return round(total, 6)


async def run_live_evaluation(
    genres_to_run: List[str],
    eval_dir: str,
    story_filter: Optional[str] = None,
    max_retries: int = 2,
    tier: str = "custom",
    paired_runs: int = 1,
    provider: Optional[str] = None,
    thinking_model: Optional[str] = None,
    model: Optional[str] = None,
    draft_model: Optional[str] = None,
    critic_model: Optional[str] = None,
    fast_model: Optional[str] = None,
) -> Dict[str, Any]:
    """Runs end-to-end script generation across selected genres using story ideas from STORY_IDEAS.md."""
    from main import run_pipeline

    base_dir = os.path.dirname(os.path.abspath(__file__))
    workspace_dir = os.path.abspath(os.path.join(base_dir, "..", ".."))

    os.makedirs(eval_dir, exist_ok=True)
    report_path_json = os.path.join(eval_dir, "eval_report.json")
    report_path_md = os.path.join(eval_dir, "eval_report.md")

    stories = load_story_matrix()
    paired_runs = max(1, int(paired_runs or 1))
    resolved_models = _resolve_writer_models(
        provider=provider,
        thinking_model=thinking_model,
        model=model,
        draft_model=draft_model,
        critic_model=critic_model,
        fast_model=fast_model,
    )

    eval_data = {
        "run_id": os.path.basename(eval_dir),
        "harness": "scripts/writer",
        "timestamp": datetime.now().isoformat(),
        "provenance": {
            "git_sha": _get_git_sha(workspace_dir),
            "models": resolved_models,
            "tier": tier,
            "paired_runs": paired_runs,
        },
        "total_evaluated": 0,
        "passed_count": 0,
        "failed_count": 0,
        "metrics": {},
        "evaluations": []
    }

    print("=" * 80)
    print(f"  🚀 STARTING LIVE SCRIPT WRITER BENCHMARK BATTERY ({len(genres_to_run)} Genres x {paired_runs} Run(s))")
    print(f"  Target Directory: {eval_dir}")
    print("=" * 80)

    for trial in range(1, paired_runs + 1):
        for genre_id in genres_to_run:
            genre_stories = [s for s in stories if s["genre_id"] == genre_id]
            if not genre_stories:
                print(f"⚠️ Warning: No story ideas found for genre '{genre_id}'. Skipping.")
                continue

            target_story = genre_stories[0]
            if story_filter:
                for s in genre_stories:
                    if story_filter.lower() in s["title"].lower() or str(s["idea_index"]) == story_filter:
                        target_story = s
                        break

            print("\n" + "═" * 80)
            print(f"  ▶ GENRE: {genre_id.upper()} (Run {trial}/{paired_runs}) | Story Idea: [{target_story.get('idea_index', 1)}] '{target_story['title']}'")
            print(f"  Full Story Prompt:\n  \"{target_story['prompt']}\"")
            print("═" * 80)

            start_time = time.time()
            ledger_start = _get_usage_ledger_offset(workspace_dir)
            eval_item = {
                "genre_id": genre_id,
                "trial": trial,
                "story_title": target_story["title"],
                "prompt": target_story["prompt"],
                "linter_passed": False,
                "logic_passed": False,
                "continuity_passed": False,
                "format_passed": False,
                "invariants_passed": False,
                "overall_passed": False,
                "first_pass_succeeded": False,
                "stage1_retries": 0,
                "stage3_retries": 0,
                "diagnostic_codes": [],
                "est_cost_usd": 0.0,
                "warnings_count": 0,
                "runtime_est": None,
                "elapsed_seconds": 0,
                "error": None,
                "script_path": None,
            }

            try:
                # Run the generation pipeline in auto-complete mode
                slug = target_story["title"].lower().replace(" ", "_")
                suffix = f"_run{trial}" if paired_runs > 1 else ""
                out_override = os.path.join(eval_dir, f"{genre_id}_{slug}{suffix}")
                res = await run_pipeline(
                    genre_id=genre_id,
                    prompt=target_story["prompt"],
                    auto_complete=True,
                    draft_mode=True,
                    output_override=out_override,
                    provider=provider,
                    thinking_model=thinking_model,
                    model=model,
                    draft_model=draft_model,
                    critic_model=critic_model,
                    fast_model=fast_model,
                )

                elapsed = round(time.time() - start_time, 2)
                eval_item["elapsed_seconds"] = elapsed
                eval_item["est_cost_usd"] = _usage_ledger_cost_delta(workspace_dir, ledger_start)
                if isinstance(res, dict):
                    eval_item["stage1_retries"] = int(res.get("stage1_retries") or 0)
                    eval_item["stage3_retries"] = int(res.get("stage3_retries") or 0)
                    eval_item["first_pass_succeeded"] = bool(res.get("first_pass_succeeded", False))
                    if res.get("models"):
                        eval_data["provenance"]["models"] = res["models"]

                if not res or not res.get("final_script_path"):
                    eval_item["error"] = "Pipeline did not produce final_script_path"
                    v_res = res.get("verification_result") if isinstance(res, dict) else None
                    eval_item["diagnostic_codes"] = _extract_diagnostic_codes(v_res, []) or ["PIPELINE_ERROR"]
                    eval_data["failed_count"] += 1
                    eval_data["total_evaluated"] += 1
                    eval_data["evaluations"].append(eval_item)
                    continue

                script_path = res["final_script_path"]
                eval_item["script_path"] = script_path

                with open(script_path, "r", encoding="utf-8") as sf:
                    script_text = sf.read()

                # 1. Run TypeScript NSS Linter
                lint_pass, lint_out = run_ts_linter(script_path, workspace_dir, draft_mode=True)
                eval_item["linter_passed"] = lint_pass
                eval_item["linter_output"] = lint_out

                # 2. Check Genre Invariants
                inv_pass, inv_issues = check_genre_invariants(genre_id, script_text)
                eval_item["invariants_passed"] = inv_pass
                eval_item["invariant_issues"] = inv_issues

                # 3. Check Critics from VerificationResult
                v_res = res.get("verification_result")
                if v_res:
                    eval_item["logic_passed"] = v_res.logic_audit.passed if v_res.logic_audit else True
                    eval_item["continuity_passed"] = v_res.continuity_audit.passed if v_res.continuity_audit else True
                    eval_item["format_passed"] = v_res.format_audit.passed if v_res.format_audit else True
                    eval_item["verification_summary"] = v_res.summary
                else:
                    eval_item["logic_passed"] = True
                    eval_item["continuity_passed"] = True
                    eval_item["format_passed"] = True

                eval_item["diagnostic_codes"] = _extract_diagnostic_codes(v_res, inv_issues)

                # 4. Runtime estimation
                try:
                    est = estimate_script_runtime(script_text)
                    eval_item["runtime_est"] = f"~{est.formatted_time} ({est.total_dialogue_words} words)"
                except Exception:
                    pass

                # Overall pass
                overall_pass = lint_pass and inv_pass and eval_item["logic_passed"] and eval_item["continuity_passed"] and eval_item["format_passed"]
                eval_item["overall_passed"] = overall_pass
                if not overall_pass:
                    eval_item["first_pass_succeeded"] = False

                if overall_pass:
                    eval_data["passed_count"] += 1
                    print(f"  ✓ {genre_id.upper()} ({target_story['title']}): PASS in {elapsed}s")
                else:
                    eval_data["failed_count"] += 1
                    print(f"  ✗ {genre_id.upper()} ({target_story['title']}): FAIL in {elapsed}s")

            except Exception as e:
                eval_item["error"] = str(e)
                eval_item["elapsed_seconds"] = round(time.time() - start_time, 2)
                eval_item["est_cost_usd"] = _usage_ledger_cost_delta(workspace_dir, ledger_start)
                eval_item["diagnostic_codes"] = ["PIPELINE_ERROR"]
                eval_data["failed_count"] += 1
                print(f"  ✗ Exception evaluating {genre_id}: {e}")

            eval_data["total_evaluated"] += 1
            eval_data["evaluations"].append(eval_item)

    total_n = eval_data["total_evaluated"]
    diag_counts: Dict[str, int] = {}
    for ev in eval_data["evaluations"]:
        for code in ev.get("diagnostic_codes") or []:
            diag_counts[code] = diag_counts.get(code, 0) + 1
    first_pass_n = sum(1 for ev in eval_data["evaluations"] if ev.get("first_pass_succeeded"))
    retries_sum = sum(int(ev.get("stage3_retries") or 0) for ev in eval_data["evaluations"])
    cost_sum = round(sum(float(ev.get("est_cost_usd") or 0.0) for ev in eval_data["evaluations"]), 6)
    eval_data["metrics"] = {
        "overall_pass_rate": round(eval_data["passed_count"] / total_n, 4) if total_n else 0.0,
        "first_pass_rate": round(first_pass_n / total_n, 4) if total_n else 0.0,
        "avg_stage3_retries": round(retries_sum / total_n, 4) if total_n else 0.0,
        "diagnostic_counts": diag_counts,
        "total_defects": sum(diag_counts.values()),
        "est_cost_usd": cost_sum,
    }

    # Write evaluation outputs
    with open(report_path_json, "w", encoding="utf-8") as jf:
        json.dump(eval_data, jf, indent=2)

    # Build Markdown Scorecard
    md_lines = [
        f"# Multi-Genre Evaluation Scorecard — Run `{eval_data['run_id']}`",
        f"\n**Generated**: {eval_data['timestamp']} | **Total Evaluated**: {eval_data['total_evaluated']} | **Passed**: {eval_data['passed_count']} | **Failed**: {eval_data['failed_count']} | **Est Cost**: ${cost_sum:.4f}\n",
        "| Genre | Story Title | Run | Linter | Invariants | Logic | Continuity | Format | First-Pass | Retries | Est Cost | Est Runtime | Status |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- | :---: |",
    ]

    for ev in eval_data["evaluations"]:
        l_stat = "✓ PASS" if ev.get("linter_passed") else "✗ FAIL"
        i_stat = "✓ PASS" if ev.get("invariants_passed") else "✗ FAIL"
        log_stat = "✓ PASS" if ev.get("logic_passed") else "✗ FAIL"
        cont_stat = "✓ PASS" if ev.get("continuity_passed") else "✗ FAIL"
        fmt_stat = "✓ PASS" if ev.get("format_passed") else "✗ FAIL"
        fp_stat = "✓" if ev.get("first_pass_succeeded") else "✗"
        status_badge = "**PASSED**" if ev.get("overall_passed") else "**FAILED**"
        r_time = ev.get("runtime_est") or "N/A"
        cost_str = f"${float(ev.get('est_cost_usd') or 0.0):.4f}"

        md_lines.append(
            f"| `{ev['genre_id']}` | **{ev['story_title']}** | {ev.get('trial', 1)} | {l_stat} | {i_stat} | {log_stat} | {cont_stat} | {fmt_stat} | {fp_stat} | {ev.get('stage3_retries', 0)} | {cost_str} | {r_time} | {status_badge} |"
        )

    # Add diagnostic sections for failures
    md_lines.append("\n## Diagnostic Details\n")
    for ev in eval_data["evaluations"]:
        if not ev.get("overall_passed"):
            md_lines.append(f"### `{ev['genre_id']}` — {ev['story_title']}")
            if ev.get("error"):
                md_lines.append(f"- **Error**: `{ev['error']}`")
            if not ev.get("linter_passed"):
                md_lines.append(f"- **Linter Diagnostics**:\n```\n{ev.get('linter_output', '')}\n```")
            if ev.get("invariant_issues"):
                md_lines.append(f"- **Invariant Violations**:\n  - " + "\n  - ".join(ev["invariant_issues"]))
            md_lines.append("")

    with open(report_path_md, "w", encoding="utf-8") as mf:
        mf.write("\n".join(md_lines))

    print("\n" + "=" * 80)
    print(f"  🏁 BENCHMARK COMPLETE: {eval_data['passed_count']}/{eval_data['total_evaluated']} Passed")
    print(f"  📄 JSON Report: {report_path_json}")
    print(f"  📄 Markdown Scorecard: {report_path_md}")
    print("=" * 80 + "\n")

    return eval_data


def main():
    parser = argparse.ArgumentParser(description="Multi-Genre Script Writer Benchmark & Evaluation Battery")
    parser.add_argument("--tier", type=str, default="smoke", choices=["smoke", "core", "broad", "full"],
                        help="Benchmark tier: 'smoke' (zero token), 'core' (5 genres), 'broad' (10 genres), 'full' (22 genres)")
    parser.add_argument("--genre", type=str, default=None, help="Evaluate specific genre (e.g. 'open_line')")
    parser.add_argument("--story", type=str, default=None, help="Filter story idea by title keyword or index (e.g. 'Sixty Hertz')")
    parser.add_argument("--output-dir", type=str, default=None, help="Custom output directory for evaluation reports")
    parser.add_argument("--repeat", type=int, default=1, help="Number of repeated paired runs per genre")
    parser.add_argument("--provider", type=str, default=None, help="Default LLM provider: gemini, ollama, or ollama-cloud")
    parser.add_argument("--thinking-model", type=str, default=None, help="Override thinking model or provider:model spec")
    parser.add_argument("--model", type=str, default=None, help="Override workhorse model or provider:model spec")
    parser.add_argument("--draft-model", type=str, default=None, help="Override draft writer/polish model or provider:model spec")
    parser.add_argument("--critic-model", type=str, default=None, help="Override critic model or provider:model spec")
    parser.add_argument("--fast-model", type=str, default=None, help="Override fast model or provider:model spec")

    args = parser.parse_args()

    # Tier: Smoke
    if args.tier == "smoke" and not args.genre:
        smoke_res = run_smoke_tests()
        if smoke_res["failed_genres"] > 0 or not smoke_res.get("generic_fallback_passed"):
            sys.exit(1)
        sys.exit(0)

    # Determine genres to run for live tiers
    if args.genre:
        genres = [args.genre]
    elif args.tier == "core":
        genres = TIER_CORE_GENRES
    elif args.tier == "broad":
        genres = TIER_BROAD_GENRES
    elif args.tier == "full":
        base_dir = os.path.dirname(os.path.abspath(__file__))
        genres_dir = os.path.join(base_dir, "genres")
        genres = sorted([d for d in os.listdir(genres_dir) if os.path.isdir(os.path.join(genres_dir, d))])
    else:
        genres = TIER_CORE_GENRES

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    eval_dir = args.output_dir or os.path.abspath(os.path.join(os.path.dirname(__file__), "evals", f"battery_{args.tier}_{timestamp}"))

    asyncio.run(run_live_evaluation(
        genres_to_run=genres,
        eval_dir=eval_dir,
        story_filter=args.story,
        tier=args.tier,
        paired_runs=args.repeat,
        provider=args.provider,
        thinking_model=args.thinking_model,
        model=args.model,
        draft_model=args.draft_model,
        critic_model=args.critic_model,
        fast_model=args.fast_model,
    ))


if __name__ == "__main__":
    main()
