"""Micro-Video Script Generator CLI.

Leveraging the Google Antigravity SDK, this tool orchestrates a multi-agent pipeline
(Narrative Architect -> Screenplay Writer -> Verification Critics) to write micro-video
screenplays in Noosphere Screenplay Syntax (NSS) v0.1.
"""

import argparse
import asyncio
import contextlib
import os
import re
import sys
import json
import shutil
import datetime
import difflib
from dotenv import load_dotenv

# Ensure local imports work
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from google.antigravity import Agent
from google.antigravity.types import ThinkingLevel
from agent_config import (
    ARCHITECT_BUDGET,
    SINGLE_TURN_BUDGET,
    WRITER_AUTO_BUDGET,
    create_agent_config,
    create_agent,
    inspect_turn_outcome,
    log_writer_usage_event,
    resolve_writer_auto_budget,
)
from ollama_client import (
    ollama_chat,
    resolve_writer_model_target,
)
from genre_prompts import extract_story_engine
from system_prompts import (
    get_architect_instructions,
    get_writer_instructions,
    get_causal_gate_instructions,
    COVERAGE_DIRECTOR_SYSTEM_PROMPT,
    DIALOGUE_POLISH_SYSTEM_PROMPT,
)
from schemas import StoryOutline, CausalAudit
from nss_compiler import (
    _extract_dialogue_turns,
    compile_nss_header,
    detach_mismatched_catalog_set,
    find_catalog_set_mismatch_issue,
    find_window_wall_issue,
    align_new_set_spec_with_archetypes,
    split_prompt_and_test_focus,
    resolve_automatic_capability_constraints,
    find_production_story_conflicts,
    resolve_production_story_conflicts,
    render_clean_screenplay,
    select_playable_catalog_zones,
    merge_dialogue_polish,
)
from tools import create_tools
from verify_script import verify_script, verify_coverage_compliance
from runtime_estimator import estimate_script_runtime

# Load workspace .env
workspace_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
load_dotenv(os.path.join(workspace_dir, ".env"))

MAX_VERIFICATION_RETRIES = 2
MAX_WINDOW_REPAIRS = 2


def apply_set_id_override(outline: StoryOutline, set_id: str | None, catalog_sets: dict) -> None:
    """Forces the outline onto the explicitly requested standing set (--set-id)."""
    if not set_id:
        return
    outline.setting.set_id = set_id
    outline.setting.exists_in_catalog = True
    outline.setting.missing_set_spec = None
    outline.setting.missing_set_description = None
    if not outline.setting.zones:
        playable = select_playable_catalog_zones(
            catalog_sets[set_id].get("action_zones", []),
            limit=8,
            wall_features=catalog_sets[set_id].get("wall_features"),
        )
        outline.setting.zones = [z.get("name") for z in playable if z.get("name")]


def sanitize_filename_slug(title: str) -> str:
    """Converts a screenplay title into a filesystem-safe lowercase underscore slug."""
    slug = re.sub(r"[\s\-]+", "_", (title or "").strip().lower())
    slug = re.sub(r"[^a-z0-9_]+", "", slug)
    slug = re.sub(r"_+", "_", slug).strip("_")
    return slug or "screenplay"


_FEATURE_BIBLE_TAG_RE = re.compile(r"\[FEATURE BIBLE:\s*([^\]]+)\]", flags=re.IGNORECASE)


def load_feature_bible_from_prompt(prompt: str) -> tuple[dict | None, str]:
    """Loads a companion `<slug>_feature_bible.json` referenced via `[FEATURE BIBLE: <path>]`."""
    m = _FEATURE_BIBLE_TAG_RE.search(prompt or "")
    if not m:
        return None, ""
    raw_path = m.group(1).strip()
    candidate_paths = [raw_path]
    if not os.path.isabs(raw_path):
        candidate_paths.append(os.path.join(workspace_dir, raw_path))
        candidate_paths.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), raw_path))
    bible_path = next((p for p in candidate_paths if os.path.isfile(p)), None)
    if not bible_path:
        return None, ""
    try:
        with open(bible_path, "r", encoding="utf-8") as f:
            bible = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None, ""

    cast_lines = []
    for member in bible.get("recurring_cast") or []:
        cid = member.get("char_id") or ("@" + re.sub(r"[^A-Z0-9_]", "_", str(member.get("name", "")).upper()).strip("_"))
        cast_lines.append(
            f"- {cid} ({member.get('name', '')}, {member.get('role', '')}): "
            f"DNA='{member.get('dna_summary', '')}' | Voice='{member.get('voice_hint', '')}' | Arc='{member.get('arc_summary', '')}'"
        )
    context_block = ""
    if cast_lines:
        context_block = (
            "\n\n[FEATURE CONTINUITY BIBLE — LOCKED RECURRING CAST & DNA]\n"
            f"Feature Title: {bible.get('title', '')}\n"
            "Keep recurring character names, `@CHAR_ID` handles, physical DNA traits, and voice profiles strictly consistent with this bible:\n"
            + "\n".join(cast_lines)
        )
    return bible, context_block


def apply_feature_bible_locks(outline: StoryOutline, bible: dict | None) -> None:
    """Locks recurring character `@ID`, DNA, and voice hints on `outline` to match `feature_bible.json`."""
    if not bible:
        return
    by_key: dict[str, dict] = {}
    for member in bible.get("recurring_cast") or []:
        raw_name = str(member.get("name", "")).strip()
        if not raw_name:
            continue
        cid = member.get("char_id") or ("@" + re.sub(r"[^A-Z0-9_]", "_", raw_name.upper()).strip("_"))
        norm_full = re.sub(r"[^A-Z0-9_]", "_", raw_name.upper()).strip("_")
        norm_given = re.sub(r"[^A-Z0-9_]", "_", raw_name.split()[0].upper()).strip("_")
        by_key[norm_full] = {**member, "char_id": cid}
        by_key.setdefault(norm_given, {**member, "char_id": cid})
        by_key.setdefault(cid.lstrip("@").upper(), {**member, "char_id": cid})

    for ch in outline.characters or []:
        raw_cname = ch.name.lstrip("@").strip()
        candidates = [
            re.sub(r"[^A-Z0-9_]", "_", raw_cname.upper()).strip("_"),
            re.sub(r"[^A-Z0-9_]", "_", raw_cname.split()[0].upper()).strip("_") if raw_cname else "",
        ]
        matched = next((by_key[k] for k in candidates if k and k in by_key), None)
        if not matched:
            continue
        ch.name = matched["char_id"]
        if matched.get("dna_summary"):
            ch.dna = matched["dna_summary"]
        if matched.get("voice_hint"):
            ch.voice_profile = matched["voice_hint"]
            if not ch.voice:
                ch.voice = matched["voice_hint"]


def build_causal_repair_prompt(premise: str, outline: StoryOutline, causal_audit: CausalAudit) -> str:
    """Builds the Narrative Architect repair request for Causal Validation Gate findings.

    Repairs reuse the Stage 1 architect session for thought continuity while still
    including the premise and current post-processed outline JSON so deterministic
    overrides (e.g., apply_set_id_override, apply_feature_bible_locks) are preserved.
    """
    repair_lines = [
        "The causal validation gate found issues with your outline:",
        f"- Fair Play: [{causal_audit.fair_play_clue_placement.status}] {causal_audit.fair_play_clue_placement.details}",
        f"- Physical Plausibility: [{causal_audit.physical_plausibility.status}] {causal_audit.physical_plausibility.details}",
        f"- Alibi Contradiction Integrity: [{causal_audit.alibi_contradiction_integrity.status}] {causal_audit.alibi_contradiction_integrity.details}",
        f"- Character Agency: [{causal_audit.character_agency_and_motivation.status}] {causal_audit.character_agency_and_motivation.details}",
        f"- Dramatic Turn Progression: [{causal_audit.dramatic_turn_progression.status}] {causal_audit.dramatic_turn_progression.details}",
        f"- Mechanic Geometry & Premise Fidelity: [{causal_audit.mechanic_geometry_and_premise_fidelity.status}] {causal_audit.mechanic_geometry_and_premise_fidelity.details}",
        f"- Production-Story Compatibility: [{causal_audit.production_story_compatibility.status}] {causal_audit.production_story_compatibility.details}",
    ]
    for c in causal_audit.contradictions:
        repair_lines.append(f"- Contradiction ({c.severity}): {c.description}")
    repair_lines.append(f"Issues Summary: {causal_audit.summary}\n")
    repair_lines.append(f"Original story premise:\n'{premise}'\n")
    repair_lines.append(f"Current Story Outline:\n{outline.model_dump_json(indent=2)}\n")
    repair_lines.append(
        "Fix these causal logic and timing flaws through natural character action and situation design—"
        "NEVER patch holes by inventing unprompted exculpatory forms/receipts or stiff legalistic disclaimer lines in dialogue. "
        "Output the complete revised StoryOutline."
    )
    return "\n".join(repair_lines)


def build_window_repair_prompt(
    premise: str,
    outline: StoryOutline,
    window_issue: str,
    set_id: str | None,
    catalog_sets: dict,
) -> str:
    """Builds the Narrative Architect repair request for a window-wall inconsistency."""
    if set_id:
        options = (
            f"The standing set is fixed to '{set_id}' (--set-id). Either:\n"
            f"  (a) set `setting.window_wall` to a wall of this set that has a window (if any) and stage the window light there, or\n"
            f"  (b) remove the story's dependence on window light: set `setting.window_wall` to null and motivate any lighting changes another way."
        )
    else:
        windowed_sets = sorted(
            sid for sid, entry in catalog_sets.items()
            if any("window" in str(feature).lower() for feature in (entry.get("wall_features") or {}).values())
        )
        options = (
            "Choose ONE fix:\n"
            "  (a) set `setting.window_wall` to a wall of the current set that has a window, or\n"
            f"  (b) switch to a catalog set whose walls include a window: {', '.join(windowed_sets) or '(none available)'}, or\n"
            "  (c) design a new set (`exists_in_catalog: false`) whose `missing_set_spec.walls` describes the window on the `window_wall`, or\n"
            "  (d) remove the story's dependence on window light (set `setting.window_wall` to null)."
        )
    return (
        f"The deterministic set consistency check rejected your Story Outline:\n{window_issue}\n\n"
        f"{options}\n\n"
        f"Original story premise:\n'{premise}'\n\n"
        f"Current Story Outline:\n{outline.model_dump_json(indent=2)}\n\n"
        f"Output the complete revised StoryOutline, keeping everything unrelated to this fix unchanged."
    )


def load_standing_sets_summary() -> tuple[dict, str]:
    """Loads standing sets catalog and formats a text summary for the Narrative Architect."""
    catalog_path = os.path.join(workspace_dir, "blender", "standing_sets_catalog.json")
    if not os.path.exists(catalog_path):
        return {}, "No catalog available."

    try:
        with open(catalog_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        return {}, f"Failed to load catalog: {e}"

    sets = data.get("sets", {})
    summary_lines = []
    for set_id, sdata in sets.items():
        summary = sdata.get("summary", "")
        dims = sdata.get("dimensions_m", [])
        dim_str = f"{dims[0]}x{dims[1]}x{dims[2]}m" if len(dims) == 3 else "N/A"
        playable = select_playable_catalog_zones(
            sdata.get("action_zones", []), limit=10, wall_features=sdata.get("wall_features")
        )
        zones = [z.get("name", "") for z in playable if z.get("name")]
        summary_lines.append(f"- set_id: '{set_id}' | {summary} | Dimensions: {dim_str} | Zones: {zones}")

    return sets, "\n".join(summary_lines)


def load_archetype_manifest() -> dict:
    """Loads blender/archetype_manifest.json (archetype_id -> {num_actors, room_size_m, ...})."""
    manifest_path = os.path.join(workspace_dir, "blender", "archetype_manifest.json")
    if not os.path.exists(manifest_path):
        print(f"  (Archetype manifest not found at {manifest_path}; new-set archetype alignment skipped.)")
        return {}
    try:
        with open(manifest_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print(f"  (Failed to load archetype manifest {manifest_path}: {e}; new-set archetype alignment skipped.)")
        return {}


def format_archetype_size_summary(manifest: dict) -> str:
    """One line per archetype so the architect picks archetypes and room sizes Project Overlord accepts."""
    if not manifest:
        return ""
    lines = [
        "\n\nArchetypes for missing_set_spec.compatible_archetypes (pick only archetypes whose num_actors <= the "
        "number of on-camera characters; missing_set_spec.dimensions_m must be >= every chosen archetype's room_size_m):"
    ]
    for arch_id, arch in sorted(manifest.items()):
        lines.append(f"- {arch_id}: num_actors={arch.get('num_actors')}, room_size_m={arch.get('room_size_m')}")
    return "\n".join(lines)


def validate_and_format_set_constraint(set_id: str, catalog_sets: dict) -> tuple[str, list[str]]:
    """Validates set_id against catalog_sets and builds the mandatory location constraint prompt.

    Returns:
        (constraint_prompt, close_matches)
        If valid: (prompt_string, [])
        If invalid: ("", list_of_closest_matches)
    """
    if set_id not in catalog_sets:
        matches = difflib.get_close_matches(set_id, list(catalog_sets.keys()), n=5)
        return "", matches

    target_set = catalog_sets[set_id]
    playable = select_playable_catalog_zones(
        target_set.get("action_zones", []), limit=14, wall_features=target_set.get("wall_features")
    )
    set_zones = [z.get("name", "") for z in playable if z.get("name")]
    set_summary_text = target_set.get("summary", "")
    set_dims = target_set.get("dimensions_m", [])
    set_dim_str = f"{set_dims[0]}x{set_dims[1]}x{set_dims[2]}m" if len(set_dims) == 3 else "N/A"

    constraint_prompt = (
        f"\n\n[MANDATORY LOCATION CONSTRAINT]\n"
        f"The story MUST take place in standing set '{set_id}'.\n"
        f"- Summary: {set_summary_text}\n"
        f"- Dimensions: {set_dim_str}\n"
        f"- Action Zones: {', '.join(set_zones)}\n"
        f"You MUST set setting.set_id = '{set_id}', setting.exists_in_catalog = true, "
        f"and place characters and props strictly within these declared action zones. "
        f"Do NOT generate a missing_set_spec or choose another location."
    )
    return constraint_prompt, []


def print_verification_result(label: str, v_res) -> None:
    """Prints the one-line verification summary followed by every critic/linter finding."""
    print(f"\n[{label}]: {v_res.summary}")
    if v_res.report:
        print(v_res.report)


def build_dialogue_polish_prompt(outline: StoryOutline, pre_polish_text: str) -> str:
    """Builds the Stage 2A.5 prompt with voice profiles, subtext scaffold, and locked causal/timeline facts."""
    voice_brief = [
        {
            "name": c.name,
            "role": c.role,
            "voice_profile": c.voice_profile,
            "voice_constraints": c.voice_constraints.model_dump() if c.voice_constraints else None,
        }
        for c in (outline.characters or [])
    ]
    part_subtext_brief = [
        {
            "part_number": p.part_number,
            "title": p.title,
            "unspoken_truth": p.unspoken_truth,
            "surface_proxy": p.surface_proxy,
        }
        for p in (outline.parts or [])
    ]
    spoken_props_brief = [
        {
            "prop_id": p.name,
            "spoken_referent": p.spoken_referent or p.name.lstrip("$").lower().replace("_", " "),
            "narrative_role": p.narrative_role,
        }
        for p in (outline.props or [])
    ]
    causal_facts = {
        "incident_or_premise": outline.incident_or_premise or outline.crime,
        "anomaly_or_flaw": outline.anomaly_or_flaw or outline.flaw,
        "causal_ledger": outline.causal_ledger.model_dump() if outline.causal_ledger else None,
    }
    return (
        f"=== CHARACTER VOICE PROFILES ===\n{json.dumps(voice_brief, indent=2)}\n\n"
        f"=== PART-BY-PART SUBTEXT SCAFFOLD (UNSPOKEN TRUTH vs. SURFACE PROXY) ===\n"
        f"{json.dumps(part_subtext_brief, indent=2)}\n\n"
        f"=== SPOKEN PROP VOCABULARY (USE EVERYDAY SPEECH, NEVER 3D ASSET SPECS) ===\n"
        f"{json.dumps(spoken_props_brief, indent=2)}\n\n"
        f"=== LOCKED CAUSAL LEDGER & TIMELINE FACTS (NEVER ALTER TIMESTAMPS, DURATIONS, OR NUMBERS) ===\n"
        f"{json.dumps(causal_facts, indent=2)}\n\n"
        f"=== CURRENT NSS SCREENPLAY (KEEP EXACT SPEAKER TURN SEQUENCE & FACTUAL TIMESTAMPS; REPLACE ALL DIALOGUE EM-DASHES WITH COMMAS) ===\n{pre_polish_text}"
    )


def extract_compiled_header_manifest(compiled_header: str) -> str:
    """Extracts the locked sigil inventory (#SET, {zone}, $PROP, @CAST) from a compiled header."""
    if not compiled_header or not compiled_header.strip():
        return ""
    boneyard_match = re.search(r"/\\?\*==(.*?)==\\?\*/", compiled_header, flags=re.DOTALL)
    boneyard = boneyard_match.group(1) if boneyard_match else compiled_header

    def _dedupe(items: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for item in items:
            if item not in seen:
                seen.add(item)
                out.append(item)
        return out

    cast_match = re.search(
        r"==\s*CAST\s*==\s*\n(.*?)(?:\n==\s*[A-Z_]+\s*==|\Z)",
        boneyard,
        flags=re.DOTALL | re.IGNORECASE,
    )
    cast_source = cast_match.group(1) if cast_match else boneyard
    cast_tags = _dedupe(re.findall(r"^(@[A-Z][A-Z0-9_]*)$", cast_source, re.M))
    prop_tags = _dedupe(re.findall(r"^(\$[A-Z][A-Z0-9_]*)\s*:", boneyard, re.M))
    zone_tags = _dedupe(re.findall(r"^(\{[a-z0-9_]+\})$", boneyard, re.M))
    set_tags = _dedupe(re.findall(r"^(#[A-Z][A-Z0-9_]*)$", boneyard, re.M))

    return (
        "=== LOCKED COMPILED ENTITIES (USE THESE EXACT SIGILS ONLY — DO NOT INVENT OTHER #SET, {zone}, OR $PROP TOKENS) ===\n"
        f"Sets: {', '.join(set_tags) if set_tags else '(none)'}\n"
        f"Zones: {', '.join(zone_tags) if zone_tags else '(none)'}\n"
        f"Props: {', '.join(prop_tags) if prop_tags else '(none)'}\n"
        f"Cast: {', '.join(cast_tags) if cast_tags else '(none)'}"
    )


def build_stage2b_coverage_prompt(
    coverage_spec_json: str,
    coverage_issues: list[str],
    current_draft_text: str,
    *,
    min_shots: int = 1,
    subject: str = "the subject",
) -> str:
    """Builds the Stage 2B Coverage Director prompt anchored to the current on-disk draft."""
    issues_block = "\n".join(f"- {ci}" for ci in coverage_issues)
    return (
        f"{COVERAGE_DIRECTOR_SYSTEM_PROMPT}\n\n"
        f"=== CURRENT ON-DISK SCREENPLAY (EDIT THIS EXACT SCRIPT — PRESERVE TITLE, PREMISE, CHARACTERS, PROPS, AND DIALOGUE VERBATIM) ===\n"
        f"{current_draft_text.strip()}\n\n"
        f"=== COVERAGE REQUIREMENTS TO SATISFY ===\n"
        f"{coverage_spec_json}\n\n"
        f"=== CURRENT UNMET COVERAGE DIAGNOSTICS ===\n"
        f"{issues_block}\n\n"
        f"Fit the required shot callouts (including every required shot_size such as ECU on the subject's eyes/scar, "
        f"every height, every orientation, and at least {min_shots} shots on {subject}) "
        f"directly onto the existing dramatic beats of the CURRENT ON-DISK SCREENPLAY above. "
        f"Do NOT invent a new story, change the title, characters, or props, or drop existing dialogue/beats. "
        f"Invoke `write_screenplay` to save the updated script."
    )


def check_draft_regression(pre_nss: str, post_nss: str) -> str | None:
    """Returns a failure reason if a Stage 2B/Stage 3 edit drastically shrank or rewrote the screenplay."""
    pre_body = re.split(r"==\\?\*/", pre_nss, maxsplit=1)[-1].strip()
    post_body = re.split(r"==\\?\*/", post_nss, maxsplit=1)[-1].strip()
    if len(pre_body) >= 800 and len(post_body) < int(0.55 * len(pre_body)):
        return f"body shrunk from {len(pre_body)} to {len(post_body)} chars"

    pre_props = set(re.findall(r"\$[A-Z][A-Z0-9_]*", pre_body))
    post_props = set(re.findall(r"\$[A-Z][A-Z0-9_]*", post_body))
    if len(pre_props) >= 2 and len(pre_props & post_props) < (len(pre_props) / 2):
        return f"props dropped ({len(pre_props & post_props)}/{len(pre_props)} retained)"

    pre_turns = _extract_dialogue_turns(pre_body)
    post_turns = _extract_dialogue_turns(post_body)
    if len(pre_turns) >= 4 and len(post_turns) < int(0.5 * len(pre_turns)):
        return f"dialogue turns dropped from {len(pre_turns)} to {len(post_turns)}"

    return None


check_stage2b_regression = check_draft_regression


def build_stage3_retry_prompt(issues_for_agent: str, current_draft_text: str) -> str:
    """Builds the Stage 3 auto-correction prompt anchored to the current on-disk (post-Stage-2A.5) screenplay."""
    if not current_draft_text or not current_draft_text.strip():
        return issues_for_agent
    return (
        f"=== CURRENT ON-DISK SCREENPLAY (EDIT THIS EXACT VERSION — DO NOT REVERT POLISHED DIALOGUE) ===\n"
        f"{current_draft_text.strip()}\n\n"
        f"{issues_for_agent}\n"
        f"CRITICAL: Apply surgical fixes directly to the CURRENT ON-DISK SCREENPLAY above so all polished dialogue "
        f"lines unrelated to the flagged failure(s) remain intact, then invoke `write_screenplay`."
    )


def check_btw_trigger(user_input: str) -> tuple[bool, str]:
    triggers = [
        "/btw", "btw", "by the way", "side question", "quick question",
        "unrelated but", "off-topic but", "while I have you"
    ]
    lower_input = user_input.lower()
    for trigger in triggers:
        if lower_input.startswith(trigger):
            remainder = user_input[len(trigger):]
            if not remainder or remainder[0].isspace() or remainder[0] in [",", ":", "-", "?", "!"]:
                question = remainder.strip()
                while question and (question[0] in [",", ":", "-", "?", "!"] or question[0].isspace()):
                    question = question[1:].strip()
                return True, question
    return False, ""


async def handle_btw_command(
    question: str,
    api_key: str,
    draft_path: str = None,
    *,
    provider: str = "gemini",
    model_name: str | None = None,
):
    print("\n[Script Writer] Answering side question...")
    try:
        script_context = ""
        if draft_path and os.path.exists(draft_path):
            try:
                with open(draft_path, "r", encoding="utf-8") as f:
                    draft_text = f.read()
                est = estimate_script_runtime(draft_text)
                script_context = (
                    f"\n\nCURRENT SCREENPLAY DRAFT CONTEXT:\n"
                    f"File Path: {draft_path}\n\n"
                    f"{est.formatted_summary}\n\n"
                    f"Full Screenplay Content:\n{draft_text}"
                )
            except Exception as fe:
                script_context = f"\n\n(Draft file exists at {draft_path} but could not be read: {fe})"

        system_instruction = (
            "You are a helpful AI assistant in a screenplay generation session.\n"
            "Answer the user's side question directly and concisely.\n"
            "If the user asks about screenplay running time, video timing, word count, or scene length, "
            "use the provided current screenplay draft context and runtime estimation to give an exact, specific answer."
            f"{script_context}"
        )

        if provider == "ollama":
            btw_model = model_name or "qwen4:35b-a3b-q4_K_M"
            res = await asyncio.to_thread(
                ollama_chat,
                btw_model,
                [
                    {"role": "system", "content": system_instruction},
                    {"role": "user", "content": question},
                ],
                think=False,
                max_output_tokens=4096,
            )
            log_writer_usage_event(
                "btw_question",
                btw_model,
                input_tokens=int(res.get("input_tokens") or 0),
                output_tokens=int(res.get("output_tokens") or 0),
                thoughts_tokens=int(res.get("thoughts_tokens") or 0),
                total_tokens=int(res.get("total_tokens") or 0),
                cached_tokens=int(res.get("cached_tokens") or 0),
                provider="ollama-cloud" if res.get("is_cloud") else "ollama",
            )
            answer = str(res.get("text") or "").strip()
        else:
            from google import genai
            from google.genai import types
            client = genai.Client(api_key=api_key)
            loop = asyncio.get_event_loop()
            def call_gemini():
                btw_model = model_name or os.environ.get("GEMINI_FAST_MODEL", os.environ.get("GEMINI_MODEL", "gemini-helium"))
                btw_level = (
                    types.ThinkingLevel.MINIMAL
                    if "flash-lite" in btw_model.lower()
                    else types.ThinkingLevel.LOW
                )
                cfg_kwargs = {
                    "system_instruction": system_instruction,
                    "thinking_config": types.ThinkingConfig(thinking_level=btw_level),
                }
                try:
                    from agent_config import gemini_cache_off_http_options
                    cache_http = gemini_cache_off_http_options(btw_model)
                except ImportError:
                    env_mode = (os.environ.get("GEMINI_CACHE_CONTROL") or "").strip().lower()
                    cache_http = (
                        types.HttpOptions(extra_body={"cacheControl": {"mode": "OFF"}})
                        if str(btw_model or "").strip().lower().startswith(("gemini-4", "gemini-helium")) and env_mode != "auto"
                        else None
                    )
                if cache_http is not None:
                    cfg_kwargs["http_options"] = cache_http
                res = client.models.generate_content(
                    model=btw_model,
                    contents=question,
                    config=types.GenerateContentConfig(**cfg_kwargs),
                )
                return res.text.strip()
            answer = await loop.run_in_executor(None, call_gemini)

        print("\n" + "-" * 80)
        print(answer)
        print("-" * 80)
        print("Back to screenplay writing — let me know what you'd like to adjust next!\n")
    except Exception as e:
        print(f"Error answering side question: {e}")


async def run_pipeline(
    genre_id: str,
    prompt: str,
    auto_complete: bool = False,
    draft_mode: bool = True,
    output_override: str = None,
    set_id: str = None,
    axis_override: str = None,
    aspect_ratio: str = "16:9",
    skip_dialogue_polish: bool = False,
    provider: str | None = None,
    thinking_model: str | None = None,
    model: str | None = None,
    draft_model: str | None = None,
    critic_model: str | None = None,
    fast_model: str | None = None,
):
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(line_buffering=True)
    except Exception:
        pass

    draft_role = os.environ.get("WRITER_DRAFT_ROLE", "workhorse").strip().lower()
    if draft_role not in ("thinking", "workhorse", "fast"):
        draft_role = "workhorse"

    architect_target = resolve_writer_model_target(
        "thinking", provider=provider, model_spec=thinking_model
    )
    causal_target = resolve_writer_model_target(
        "critic",
        provider=provider,
        model_spec=critic_model,
        fallback_workhorse_spec=model,
    )
    writer_target = resolve_writer_model_target(
        draft_role,
        provider=provider,
        model_spec=draft_model,
        fallback_workhorse_spec=model,
    )
    polish_target = writer_target
    critic_target = causal_target
    fast_target = resolve_writer_model_target(
        "fast",
        provider=provider,
        model_spec=fast_model,
        fallback_workhorse_spec=model,
    )

    api_key = os.getenv("GEMINI_API_KEY") or ""
    active_targets = (
        architect_target,
        causal_target,
        writer_target,
        polish_target,
        critic_target,
    )
    if any(t["provider"] == "gemini" for t in active_targets) and not api_key:
        print("Error: GEMINI_API_KEY not found in environment or .env file.")
        print("Get an API key from Google AI Studio: https://aistudio.google.com/app/api-keys")
        print("Tip: Pass `--provider ollama` (local RTX 4090) or `--provider ollama-cloud` to run without GEMINI_API_KEY.")
        sys.exit(1)

    # 1. Load genre config
    genre_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "genres", genre_id)
    genre_config_path = os.path.join(genre_dir, "genre.json")
    if not os.path.exists(genre_config_path):
        print(f"Notice: Genre '{genre_id}' not found in genres/ directory. Using dynamic Generic Drama Fallback.")
        genre_config = {
            "genre_id": genre_id,
            "display_name": genre_id.replace("_", " ").title(),
            "description": f"Custom micro-video drama in the {genre_id.replace('_', ' ')} genre.",
            "parts_count": 4,
            "target_seconds": 120,
            "max_words_per_part": 110,
            "rules": [
                "Single location high-stakes micro-drama.",
                "Adhere to Universal Continuity Invariants.",
                "Clear 4-part dramatic progression with causal closure."
            ]
        }
        example_script = ""
    else:
        with open(genre_config_path, "r", encoding="utf-8") as f:
            genre_config = json.load(f)
        example_script_path = os.path.join(genre_dir, "example.nss.md")
        example_script = ""
        if os.path.exists(example_script_path):
            with open(example_script_path, "r", encoding="utf-8") as f:
                example_script = f.read()

    # Stamp requested aspect ratio onto genre_config (default: 16:9 widescreen)
    vf_cfg = genre_config.setdefault("vertical_format", {})
    vf_cfg["aspect_ratio"] = aspect_ratio
    if aspect_ratio != "9:16" and isinstance(vf_cfg.get("forbidden_shots"), list):
        vf_cfg["forbidden_shots"] = [
            s for s in vf_cfg["forbidden_shots"]
            if s not in ("wide horizontal two-shot", "horizontal camera pan")
        ]

    # Load standing sets summary
    catalog_sets, sets_summary = load_standing_sets_summary()
    archetype_manifest = load_archetype_manifest()
    sets_summary += format_archetype_size_summary(archetype_manifest)

    if set_id:
        constraint_prompt, matches = validate_and_format_set_constraint(set_id, catalog_sets)
        if not constraint_prompt:
            print(f"\n❌ Error: Standing set '{set_id}' not found in standing_sets_catalog.json.")
            if matches:
                print(f"   Did you mean: {', '.join(matches)}?")
            print("   Tip: If you recently created or updated a set in blender/sets/, run 'python3 blender/generate_set_catalog.py' to update the catalog.")
            sys.exit(1)

    # Create session directory
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    run_id = f"{genre_id}_{timestamp}"
    session_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "sessions", run_id))
    os.makedirs(session_dir, exist_ok=True)

    print("=" * 80)
    genre_label = genre_config.get("display_name") or genre_config.get("name") or genre_id
    print(f"  🎬 MICRO-VIDEO SCRIPT GENERATOR — Genre: {genre_label}")
    print(f"  Session Directory: {session_dir}")
    print(
        f"  Models: Architect={architect_target['provider']}:{architect_target['model']} | "
        f"Writer={writer_target['provider']}:{writer_target['model']} | "
        f"Critics={critic_target['provider']}:{critic_target['model']}"
    )
    print("=" * 80)

    # -------------------------------------------------------------------------
    # STAGE 1: Narrative Architect (Story Outline Generation)
    # -------------------------------------------------------------------------
    print("\n[Stage 1: Narrative Architect] Designing Story Outline & Dramatic Mechanics...")
    story_engine = extract_story_engine(prompt)
    feature_bible, feature_bible_context = load_feature_bible_from_prompt(prompt)
    architect_instructions = get_architect_instructions(genre_config, sets_summary, premise=prompt)
    architect_config = create_agent_config(
        api_key=api_key,
        system_instructions=architect_instructions,
        response_schema=StoryOutline,
        thinking_level=ThinkingLevel.HIGH,
        budget_config=ARCHITECT_BUDGET,
        role="thinking",
        provider=architect_target["provider"],
        model_name=architect_target["model"],
    )

    raw_outline = None
    story_premise, test_focus = split_prompt_and_test_focus(prompt)
    auto_constraints_text, auto_prod_spec, _ = resolve_automatic_capability_constraints(
        genre_config,
        premise=story_premise,
        explicit_test_focus=test_focus,
        axis_override=axis_override,
    )
    print(f"  Active Capability Axes: {', '.join(auto_prod_spec.active_axes) or 'default'}")
    arch_prompt = (
        f"Create a structural Story Outline for the following story premise and capability boundary conditions.\n\n"
        f"[STORY PREMISE — Drives Dramatic Plot, Character Stakes, Reversals & Baseline Numbers]\n"
        f"'{story_premise}'\n\n"
        f"[PRODUCTION & CAPABILITY CONSTRAINTS — Boundary Conditions Only; Do NOT Use as the Plot Spine]\n"
        f"{auto_constraints_text}"
        f"{feature_bible_context}\n\n"
        f"CRITICAL: Design a gripping human drama first (with a comparable film benchmark, protagonist personal stake, "
        f"at least one protagonist mistake and costly choice, distinct character voice_constraints, part-level unspoken_truth vs. surface_proxy, "
        f"and answered 'why doesn't she just...' defenses), then fit the production/capability constraints around it."
    )
    if set_id:
        constraint_prompt, _ = validate_and_format_set_constraint(set_id, catalog_sets)
        arch_prompt += constraint_prompt

    arch_halted = False
    async with contextlib.AsyncExitStack() as arch_stack:
        try:
            arch_agent = await arch_stack.enter_async_context(create_agent(architect_config))
            resp = await arch_agent.chat(arch_prompt)
            raw_outline = await resp.structured_output()
            arch_halted = bool(inspect_turn_outcome("Stage 1 Architect", arch_agent, resp, ARCHITECT_BUDGET))
        except Exception as e:
            print(f"Error during Narrative Architect execution: {e}")
            sys.exit(1)

        if not raw_outline:
            print("Error: Narrative Architect failed to produce a structured Story Outline.")
            sys.exit(1)

        if isinstance(raw_outline, dict):
            outline = StoryOutline.model_validate(raw_outline)
        else:
            outline = raw_outline

        if story_engine and not outline.dramatic_engine:
            outline.dramatic_engine = story_engine
            outline = outline.sync_dramatic_fields()

        min_req_chars = int(getattr(auto_prod_spec, "min_on_camera", 1) or 1)
        outline_hollow_reasons: list[str] = []
        if not (outline.parts and len(outline.parts) > 0):
            outline_hollow_reasons.append("missing `parts` beat breakdown (must include 4 distinct PartSpec objects)")
        if len(outline.characters or []) < min_req_chars:
            outline_hollow_reasons.append(
                f"only {len(outline.characters or [])} character(s) declared, fewer than required min_on_camera={min_req_chars}"
            )
        if outline_hollow_reasons and not arch_halted:
            print(
                f"  ⚠️ [Stage 1 Completeness] Outline incomplete ({'; '.join(outline_hollow_reasons)}); requesting completion..."
            )
            try:
                comp_resp = await arch_agent.chat(
                    "Your StoryOutline was truncated/incomplete and cannot drive Stage 2 screenplay generation.\n"
                    f"Missing/invalid items: {'; '.join(outline_hollow_reasons)}.\n"
                    "Return the COMPLETE JSON StoryOutline keeping the strong premise/title/setting, "
                    f"ensuring at least {min_req_chars} distinct `characters` (with non-empty voice_constraints), "
                    "concrete `props`, non-placeholder dramatic fields (`incident_or_premise`, `status_quo_baseline`, "
                    "`anomaly_or_flaw`, `dramatic_reversal`), and all 4 `parts` (`parts_count`)."
                )
                comp_raw = await comp_resp.structured_output()
                if inspect_turn_outcome("Stage 1 Architect Completeness", arch_agent, comp_resp, ARCHITECT_BUDGET):
                    arch_halted = True
                elif comp_raw:
                    outline = StoryOutline.model_validate(comp_raw) if isinstance(comp_raw, dict) else comp_raw
                    if story_engine and not outline.dramatic_engine:
                        outline.dramatic_engine = story_engine
                        outline = outline.sync_dramatic_fields()
            except Exception as ce:
                print(f"  Warning during Stage 1 completeness repair: {ce}")

        if not set_id:
            mismatch_issue = find_catalog_set_mismatch_issue(outline, catalog_sets, genre_config)
            if mismatch_issue:
                print(f"  ⚠️ [Stage 1 Set Check] {mismatch_issue}")
                if not arch_halted:
                    try:
                        set_fix_resp = await arch_agent.chat(
                            f"Your StoryOutline selected an incompatible catalog set: {mismatch_issue}\n"
                            "Return the COMPLETE revised StoryOutline keeping the exact plot, title, characters, and props intact, "
                            "but set `setting.exists_in_catalog = false`, choose a fresh descriptive lower_snake_case `setting.set_id` "
                            "not in the catalog, replace borrowed catalog zones in `setting.zones` with authentic story zones, "
                            "and populate `setting.missing_set_spec` with accurate walls, zones, and lighting."
                        )
                        set_fix_raw = await set_fix_resp.structured_output()
                        if inspect_turn_outcome("Stage 1 Architect Set Check", arch_agent, set_fix_resp, ARCHITECT_BUDGET):
                            arch_halted = True
                        elif set_fix_raw:
                            outline = StoryOutline.model_validate(set_fix_raw) if isinstance(set_fix_raw, dict) else set_fix_raw
                            if story_engine and not outline.dramatic_engine:
                                outline.dramatic_engine = story_engine
                                outline = outline.sync_dramatic_fields()
                    except Exception as se:
                        print(f"  Warning during Stage 1 catalog-set repair: {se}")
                if find_catalog_set_mismatch_issue(outline, catalog_sets, genre_config):
                    if detach_mismatched_catalog_set(outline, catalog_sets, genre_config):
                        print(
                            f"  [Stage 1 Set Check] Detached incompatible catalog set -> new set "
                            f"'{outline.setting.set_id}' (exists_in_catalog=False)."
                        )

        apply_set_id_override(outline, set_id, catalog_sets)
        apply_feature_bible_locks(outline, feature_bible)

        # Save outline JSON to session
        outline_path = os.path.join(session_dir, "outline.json")
        with open(outline_path, "w", encoding="utf-8") as f:
            f.write(outline.model_dump_json(indent=2))

        # Display outline summary
        print("\n" + "═" * 80)
        print(f"  📖 TITLE: {outline.title.upper()}")
        print(f"  Logline: {outline.logline}")
        print(f"  Setting: {outline.setting.slug} (set_id: '{outline.setting.set_id}')")
        print(f"  Characters: {', '.join(c.name for c in outline.characters)}")
        print(f"  Props: {', '.join(p.name for p in outline.props)}")
        print(f"  Premise/Incident: {outline.incident_or_premise or outline.crime}")
        print(f"  Status Quo / Alibi: {outline.status_quo_baseline or outline.alibi}")
        print(f"  Anomaly / Tell: {outline.anomaly_or_flaw or outline.flaw}")
        print(f"  Reversal / Climax: {outline.dramatic_reversal or outline.columbo_turn}")
        print("═" * 80)

        # Missing set detection & specification notice
        if not outline.setting.exists_in_catalog:
            print("\n" + "⚠️ " * 40)
            print(f"  [W_MISSING_SET] Standing set '{outline.setting.set_id}' does NOT exist in the 3D asset catalog!")
            if outline.setting.missing_set_spec:
                spec_path = os.path.join(session_dir, "set_spec.json")
                try:
                    with open(spec_path, "w", encoding="utf-8") as f:
                        json.dump(outline.setting.missing_set_spec.model_dump(), f, indent=2)
                    print(f"  [Project Overlord Set Spec JSON Saved to {spec_path}]")
                except Exception as se:
                    print(f"  (Failed to write set_spec.json: {se})")
            if outline.setting.missing_set_description:
                print("\n  [Project Overlord 3D Set Specification Generated]:")
                print("  ----------------------------------------------------------------")
                print(outline.setting.missing_set_description)
                print("  ----------------------------------------------------------------")
            print(f"  Tip: Run `npx tsx scripts/generator/cli.ts compile-set-spec <script.nss.md> -o {session_dir}/set_spec.json` or pass the spec above to Project Overlord.")
            print("⚠️ " * 40 + "\n")

        # -------------------------------------------------------------------------
        # STAGE 1.5: Causal Validation Gate
        # -------------------------------------------------------------------------
        print("\n[Stage 1.5: Causal Validation Gate] Auditing narrative mechanics, alibi integrity & physical plausibility...")
        causal_instructions = get_causal_gate_instructions(genre_config, premise=prompt)
        causal_config = create_agent_config(
            api_key=api_key,
            system_instructions=causal_instructions,
            response_schema=CausalAudit,
            thinking_level=ThinkingLevel.LOW,
            budget_config=SINGLE_TURN_BUDGET,
            role="workhorse",
            provider=causal_target["provider"],
            model_name=causal_target["model"],
        )

        causal_passed = False
        causal_retries = 0
        MAX_CAUSAL_RETRIES = 2
        causal_audit = None

        while not causal_passed and causal_retries <= MAX_CAUSAL_RETRIES:
            causal_halted = False
            try:
                async with create_agent(causal_config) as causal_agent:
                    prod_conflicts = find_production_story_conflicts(outline, prompt)
                    conflict_block = (
                        "\n\n[DETERMINISTIC PRODUCTION-STORY CONFLICTS DETECTED]\n"
                        + "\n".join(f"- {c}" for c in prod_conflicts)
                        if prod_conflicts else ""
                    )
                    audit_prompt = (
                        f"Audit the following Story Outline for causal validity, fair-play clue distribution, "
                        f"alibi contradiction integrity, physical/geometric plausibility, qualitative dramatic turns, "
                        f"and production-vs-story compatibility:\n\n"
                        f"Original User Prompt:\n'{prompt}'\n\n"
                        f"Story Outline:\n{outline.model_dump_json(indent=2)}"
                        f"{conflict_block}"
                    )
                    resp = await causal_agent.chat(audit_prompt)
                    raw_audit = await resp.structured_output()
                    causal_halted = bool(
                        inspect_turn_outcome("Stage 1.5 Causal Gate", causal_agent, resp, SINGLE_TURN_BUDGET)
                    )
                    if not causal_halted:
                        if isinstance(raw_audit, dict):
                            causal_audit = CausalAudit.model_validate(raw_audit)
                        elif raw_audit:
                            causal_audit = raw_audit
            except Exception as e:
                print(f"Warning: Causal Gate validation encountered error: {e}")
                causal_audit = None
                break

            if causal_halted:
                causal_audit = None
                break

            if causal_audit and causal_audit.passed:
                causal_passed = True
                print(f"✓ Causal Validation Gate Passed: {causal_audit.summary}")
                causal_path = os.path.join(session_dir, "causal_audit.json")
                try:
                    with open(causal_path, "w", encoding="utf-8") as f:
                        f.write(causal_audit.model_dump_json(indent=2))
                except Exception as ce:
                    print(f"  (Failed to write causal_audit.json: {ce})")
                break
            elif causal_audit:
                causal_retries += 1
                print(f"⚠️ Causal Validation Gate Issues (Attempt {causal_retries}/{MAX_CAUSAL_RETRIES}): {causal_audit.summary}")
                if causal_retries > MAX_CAUSAL_RETRIES:
                    print("Proceeding to screenplay drafting with noted causal warnings...")
                    break
                if arch_halted:
                    print("Skipping causal repair: Narrative Architect reached budget/quota limit.")
                    break

                print("[Stage 1.5 -> Stage 1 Repair] Requesting Narrative Architect fix causal mechanics...")
                repair_prompt = build_causal_repair_prompt(prompt, outline, causal_audit)
                try:
                    resp = await arch_agent.chat(repair_prompt)
                    raw_outline = await resp.structured_output()
                    if inspect_turn_outcome("Stage 1.5 Architect Repair", arch_agent, resp, ARCHITECT_BUDGET):
                        arch_halted = True
                        break
                    if isinstance(raw_outline, dict):
                        outline = StoryOutline.model_validate(raw_outline)
                    elif raw_outline:
                        outline = raw_outline
                    if story_engine and not outline.dramatic_engine:
                        outline.dramatic_engine = story_engine
                        outline = outline.sync_dramatic_fields()
                    apply_set_id_override(outline, set_id, catalog_sets)
                    apply_feature_bible_locks(outline, feature_bible)
                    with open(outline_path, "w", encoding="utf-8") as f:
                        f.write(outline.model_dump_json(indent=2))
                except Exception as e:
                    print(f"Error during Narrative Architect repair: {e}")
                    break

        # -------------------------------------------------------------------------
        # STAGE 1.6: Window-Wall Consistency Check (deterministic)
        # -------------------------------------------------------------------------
        window_issue = find_window_wall_issue(outline, catalog_sets)
        window_repairs = 0
        while window_issue and window_repairs < MAX_WINDOW_REPAIRS and not arch_halted:
            window_repairs += 1
            print(f"\n⚠️ [Window-Wall Check] {window_issue}")
            print(f"[Stage 1.6 -> Stage 1 Repair] Requesting Narrative Architect fix (attempt {window_repairs}/{MAX_WINDOW_REPAIRS})...")
            try:
                resp = await arch_agent.chat(build_window_repair_prompt(prompt, outline, window_issue, set_id, catalog_sets))
                raw_outline = await resp.structured_output()
            except Exception as e:
                print(f"Error during Narrative Architect window repair: {e}")
                break
            if inspect_turn_outcome("Stage 1.6 Window Repair", arch_agent, resp, ARCHITECT_BUDGET):
                arch_halted = True
                break
            if not raw_outline:
                print("Narrative Architect returned no outline during window repair; keeping the previous outline.")
                break
            outline = StoryOutline.model_validate(raw_outline) if isinstance(raw_outline, dict) else raw_outline
            if story_engine and not outline.dramatic_engine:
                outline.dramatic_engine = story_engine
                outline = outline.sync_dramatic_fields()
            apply_set_id_override(outline, set_id, catalog_sets)
            apply_feature_bible_locks(outline, feature_bible)
            with open(outline_path, "w", encoding="utf-8") as f:
                f.write(outline.model_dump_json(indent=2))
            window_issue = find_window_wall_issue(outline, catalog_sets)

        if window_issue:
            print(f"\n⚠️ [Window-Wall Check] Unresolved after {window_repairs} repair attempt(s); continuing. {window_issue}")
        elif window_repairs:
            print("✓ Window-Wall Check passed after repair.")

    # -------------------------------------------------------------------------
    # STAGE 1.7: New-Set Archetype Alignment & Production Conflict Resolution
    # -------------------------------------------------------------------------
    archetype_notes = align_new_set_spec_with_archetypes(outline, archetype_manifest)
    prod_notes = resolve_production_story_conflicts(
        outline, prompt, genre_config=genre_config, axis_override=axis_override
    )
    if archetype_notes or prod_notes:
        print("\n[Stage 1.7: New-Set Archetype Alignment & Production Spec Hygiene]")
        for note in archetype_notes + prod_notes:
            print(f"  - {note}")
        with open(outline_path, "w", encoding="utf-8") as f:
            f.write(outline.model_dump_json(indent=2))
    if outline.setting.missing_set_spec:
        # (Re)write set_spec.json so it reflects every Stage 1.5-1.7 repair, not just the first outline.
        spec_path = os.path.join(session_dir, "set_spec.json")
        with open(spec_path, "w", encoding="utf-8") as f:
            json.dump(outline.setting.missing_set_spec.model_dump(), f, indent=2)

    # -------------------------------------------------------------------------
    # STAGE 2: Screenplay Writer (NSS Script Generation)
    # -------------------------------------------------------------------------
    # Deterministically compile the Title Page & boneyard declarations
    compiled_header = compile_nss_header(outline, genre_config, catalog_sets)
    header_path = os.path.join(session_dir, "header.nss.snippet")
    try:
        with open(header_path, "w", encoding="utf-8") as hf:
            hf.write(compiled_header)
        print(f"\n[Stage 2: Deterministic NSS Header Compiled] Saved to {header_path}")
    except Exception as he:
        print(f"  (Warning: failed to write header snippet: {he})")

    nss_guide_path = os.path.join(workspace_dir, "scripts", "nss_guide.md")
    nss_guide = ""
    if os.path.exists(nss_guide_path):
        with open(nss_guide_path, "r", encoding="utf-8") as f:
            nss_guide = f.read()

    writer_instructions = get_writer_instructions(genre_config, nss_guide, example_script)
    tools = create_tools(session_dir, genre_id)
    writer_budget = (
        resolve_writer_auto_budget(writer_target["provider"], writer_target["model"])
        if auto_complete
        else None
    )
    writer_config = create_agent_config(
        tools=tools,
        api_key=api_key,
        system_instructions=writer_instructions,
        thinking_level=ThinkingLevel.MEDIUM,
        budget_config=writer_budget,
        role=draft_role,
        provider=writer_target["provider"],
        model_name=writer_target["model"],
    )

    print("\n[Stage 2A: Screenplay Writer] Generating dramatic scene body (NSS v0.2)...")
    draft_path = os.path.join(session_dir, "draft.nss.md")

    writer_halted = False
    async with create_agent(writer_config) as writer_agent:
        story_only_outline = outline.model_dump(exclude={"coverage"})
        header_manifest = extract_compiled_header_manifest(compiled_header)
        manifest_section = f"\n\n{header_manifest}" if header_manifest else ""
        writer_prompt = (
            f"Write the dramatic screenplay body in Noosphere Screenplay Syntax (NSS v0.2) for this Story Outline:\n\n"
            f"{json.dumps(story_only_outline, indent=2)}\n\n"
            f"NOTE: The Title Page, /*== CAST == ... == SETS == ... ==*/ boneyard blocks, and scene heading have already been compiled.\n"
            f"Focus 100% of your energy on writing a gripping dramatic scene body: subtextual dialogue, character turns, "
            f"protagonist mistake & costly choice, answered 'why doesn't she just...' defenses, and physical blocking (`>>`).\n"
            f"Remember: NEVER recite math equations aloud in muted self-talk, NEVER recap prior logged numbers in the climax, "
            f"NEVER mix metric and imperial units in dialogue, and NEVER write 'along the Z-axis' or raw Kelvin tags ('3200K') in action prose.\n"
            f"Aim for 4–6 breathable conversational turns per 60s part (not clipped telegraphese), never use em-dashes ('—' or '--') in spoken dialogue (use commas instead), refer to props using their plain `spoken_referent` rather than `prompt` 3D asset specs, and never repeat in dialogue what an `INSERT` or action line just showed visually.\n"
            f"Use the `write_screenplay` tool to save the `.nss.md` script to disk (the compiled header will be automatically prepended)."
            f"{manifest_section}"
        )

        stage2a_chunks: list[str] = []
        nudge_chunks: list[str] = []
        try:
            resp = await writer_agent.chat(writer_prompt)
            async for chunk in resp:
                print(chunk, end="", flush=True)
                stage2a_chunks.append(str(chunk))
            print()
            writer_halted = bool(inspect_turn_outcome("Stage 2A Writer", writer_agent, resp, writer_budget))
        except Exception as e:
            print(f"Error during Screenplay Writer execution: {e}")
            sys.exit(1)

        if not os.path.exists(draft_path) and not writer_halted:
            print("  [Notice: Screenplay Writer has not called write_screenplay yet; nudging to save draft...]")
            try:
                save_nudge = await writer_agent.chat(
                    "CRITICAL INSTRUCTION: You must invoke the `write_screenplay` tool right now to save your complete NSS screenplay to disk."
                )
                async for chunk in save_nudge:
                    print(chunk, end="", flush=True)
                    nudge_chunks.append(str(chunk))
                print()
                writer_halted = bool(
                    inspect_turn_outcome("Stage 2A Writer Save Nudge", writer_agent, save_nudge, writer_budget)
                )
            except Exception as e:
                print(f"Warning during Stage 2A save nudge: {e}")

        if not os.path.exists(draft_path):
            tools_by_name = {getattr(fn, "__name__", ""): fn for fn in (tools or [])}
            write_fn = tools_by_name.get("write_screenplay")
            raw_candidate = "".join(nudge_chunks).strip() or "".join(stage2a_chunks).strip()
            cleaned_candidate = re.sub(r"^```[a-zA-Z0-9_-]*\n|\n```$", "", raw_candidate).strip()
            looks_like_nss = (
                bool(cleaned_candidate)
                and (
                    "# Part" in cleaned_candidate
                    or ">>" in cleaned_candidate
                    or len(cleaned_candidate) >= 200
                )
            )
            if write_fn is not None and looks_like_nss:
                print("  [Notice: Saving Screenplay Writer prose output to draft.nss.md via write_screenplay fallback...]")
                try:
                    write_fn(nss_content=cleaned_candidate)
                except Exception as fe:
                    print(f"  Warning: write_screenplay prose fallback failed: {fe}")

        # -------------------------------------------------------------------------
        # STAGE 2B: Dedicated Camera Coverage Fitting Pass (when outline.coverage is set)
        # -------------------------------------------------------------------------
        if outline.coverage and os.path.exists(draft_path) and not writer_halted:
            with open(draft_path, "r", encoding="utf-8") as df:
                pre_cov_text = df.read()
            initial_cov_issues = verify_coverage_compliance(pre_cov_text, outline.coverage)
            if initial_cov_issues:
                print(f"\n[Stage 2B: Coverage Director Pass] Fitting explicit camera coverage onto dramatic beats ({len(initial_cov_issues)} requirement(s) to satisfy)...")
                cov_prompt = build_stage2b_coverage_prompt(
                    outline.coverage.model_dump_json(indent=2),
                    initial_cov_issues,
                    pre_cov_text,
                    min_shots=outline.coverage.min_shots or 1,
                    subject=outline.coverage.subject or "the subject",
                )
                try:
                    cov_resp = await writer_agent.chat(cov_prompt)
                    async for chunk in cov_resp:
                        print(chunk, end="", flush=True)
                    print()
                    writer_halted = bool(
                        inspect_turn_outcome("Stage 2B Coverage", writer_agent, cov_resp, writer_budget)
                    )
                    if os.path.exists(draft_path):
                        with open(draft_path, "r", encoding="utf-8") as df:
                            post_cov_text = df.read()
                        regression_reason = check_stage2b_regression(pre_cov_text, post_cov_text)
                        if regression_reason:
                            with open(draft_path, "w", encoding="utf-8") as df:
                                df.write(pre_cov_text)
                            try:
                                clean_draft_path = os.path.join(session_dir, "draft.clean.md")
                                with open(clean_draft_path, "w", encoding="utf-8") as cf:
                                    cf.write(render_clean_screenplay(pre_cov_text))
                            except Exception:
                                pass
                            print(
                                f"  [Warning: Stage 2B Coverage Pass regressed draft ({regression_reason}); "
                                f"restored Stage 2A screenplay.]"
                            )
                except Exception as e:
                    print(f"Warning during Stage 2B Coverage Director pass: {e}")

        # -------------------------------------------------------------------------
        # STAGE 2A.5: Dialogue & Subtext Table-Read Polish Pass (default ON)
        # -------------------------------------------------------------------------
        if not skip_dialogue_polish and os.path.exists(draft_path):
            print("\n[Stage 2A.5: Dialogue & Subtext Polish] Sharpening subtext, voice asymmetry & natural cadence...")
            try:
                with open(draft_path, "r", encoding="utf-8") as df:
                    pre_polish_text = df.read()
                polish_config = create_agent_config(
                    api_key=api_key,
                    system_instructions=DIALOGUE_POLISH_SYSTEM_PROMPT,
                    thinking_level=ThinkingLevel.MEDIUM,
                    budget_config=SINGLE_TURN_BUDGET,
                    role=draft_role,
                    provider=polish_target["provider"],
                    model_name=polish_target["model"],
                )
                polish_prompt = build_dialogue_polish_prompt(outline, pre_polish_text)
                chunks: list[str] = []
                polish_halted = False
                async with create_agent(polish_config) as polish_agent:
                    p_resp = await polish_agent.chat(polish_prompt)
                    async for ch_txt in p_resp:
                        chunks.append(ch_txt)
                    polish_halted = bool(
                        inspect_turn_outcome("Stage 2A.5 Dialogue Polish", polish_agent, p_resp, SINGLE_TURN_BUDGET)
                    )
                raw_polished = "".join(chunks).strip()
                raw_polished = re.sub(r"^```[a-zA-Z0-9_-]*\n|\n```$", "", raw_polished).strip()
                if raw_polished and not polish_halted:
                    merged_nss, replaced_turns = merge_dialogue_polish(pre_polish_text, raw_polished)
                    if replaced_turns > 0:
                        with open(draft_path, "w", encoding="utf-8") as wf:
                            wf.write(merged_nss)
                        try:
                            clean_draft_path = os.path.join(session_dir, "draft.clean.md")
                            with open(clean_draft_path, "w", encoding="utf-8") as cf:
                                cf.write(render_clean_screenplay(merged_nss))
                        except Exception:
                            pass
                        print(f"  ✓ Spliced {replaced_turns} polished dialogue turn(s) with 100% staging lock.")
                    else:
                        print("  (Dialogue polish returned non-matching turn sequence; preserved original draft.)")
            except Exception as e:
                print(f"Warning during Stage 2A.5 Dialogue Polish pass (preserving original draft): {e}")

        # -------------------------------------------------------------------------
        # STAGE 3: Verification & Critic Loop
        # -------------------------------------------------------------------------
        v_res = None
        stage3_retries = 0
        first_pass_succeeded = False
        mode_str = "draft" if draft_mode else "render"
        if os.path.exists(draft_path):
            print(f"\n[Stage 3: Verification Critics] Auditing screenplay draft ({mode_str} mode)...")
            v_res = await verify_script(
                draft_path,
                genre_config,
                api_key,
                mode=mode_str,
                compiled_header=compiled_header,
                test_focus=test_focus,
                outline=outline,
                premise=prompt,
                provider=critic_target["provider"],
                model_name=critic_target["model"],
            )
            first_pass_succeeded = bool(v_res and v_res.passed)
            print_verification_result("Verification Summary", v_res)

            # Auto-correction loop if verification found issues the writer can fix
            retries = 0
            while v_res.has_writer_fixable_failures and retries < MAX_VERIFICATION_RETRIES and not writer_halted:
                retries += 1
                stage3_retries = retries
                print(f"\n[Verification] Auto-correction retry {retries}/{MAX_VERIFICATION_RETRIES}...")
                mtime_before = os.path.getmtime(draft_path) if os.path.exists(draft_path) else 0
                try:
                    current_disk_text = ""
                    if os.path.exists(draft_path):
                        with open(draft_path, "r", encoding="utf-8") as df:
                            current_disk_text = df.read()
                    retry_prompt = build_stage3_retry_prompt(v_res.issues_for_agent, current_disk_text)
                    resp = await writer_agent.chat(retry_prompt)
                    async for chunk in resp:
                        print(chunk, end="", flush=True)
                    print()
                    if inspect_turn_outcome(f"Stage 3 Writer Retry {retries}", writer_agent, resp, writer_budget):
                        writer_halted = True
                    mtime_after = os.path.getmtime(draft_path) if os.path.exists(draft_path) else 0
                    if not writer_halted and mtime_after == mtime_before:
                        print("  [Notice: Screenplay Writer did not call write_screenplay; prompting to save changes to disk...]")
                        save_resp = await writer_agent.chat(
                            "CRITICAL INSTRUCTION: You must invoke the `write_screenplay` tool to save your revised screenplay with all fixes to disk."
                        )
                        async for chunk in save_resp:
                            print(chunk, end="", flush=True)
                        print()
                        if inspect_turn_outcome(f"Stage 3 Writer Save Nudge {retries}", writer_agent, save_resp, writer_budget):
                            writer_halted = True
                    if current_disk_text and os.path.exists(draft_path):
                        with open(draft_path, "r", encoding="utf-8") as df:
                            post_retry_text = df.read()
                        reg_reason = check_draft_regression(current_disk_text, post_retry_text)
                        if reg_reason:
                            with open(draft_path, "w", encoding="utf-8") as df:
                                df.write(current_disk_text)
                            try:
                                clean_draft_path = os.path.join(session_dir, "draft.clean.md")
                                with open(clean_draft_path, "w", encoding="utf-8") as cf:
                                    cf.write(render_clean_screenplay(current_disk_text))
                            except Exception:
                                pass
                            print(
                                f"  [Warning: Stage 3 Retry {retries} regressed draft ({reg_reason}); "
                                f"restored pre-retry screenplay.]"
                            )
                    if writer_halted:
                        break
                    v_res = await verify_script(
                draft_path,
                genre_config,
                api_key,
                mode=mode_str,
                compiled_header=compiled_header,
                test_focus=test_focus,
                outline=outline,
                premise=prompt,
                provider=critic_target["provider"],
                model_name=critic_target["model"],
            )
                    print_verification_result(f"Verification Summary Attempt {retries}", v_res)
                except Exception as e:
                    print(f"Error during auto-correction retry: {e}")
                    break

            if not v_res.passed and not v_res.has_writer_fixable_failures:
                print("\n[Verification] Remaining failures are not writer-fixable (compiled header or linter execution); skipping auto-correction retries.")

        # -------------------------------------------------------------------------
        # Interactive Feedback Loop
        # -------------------------------------------------------------------------
        while True:
            if os.path.exists(draft_path):
                print(f"\n>>> Current Screenplay Draft: {draft_path}")
                try:
                    with open(draft_path, "r", encoding="utf-8") as f:
                        cur_text = f.read()
                    est = estimate_script_runtime(cur_text)
                    print(f"{est.formatted_summary}\n")
                except Exception:
                    pass

            print("=" * 80)
            print("Options:")
            print("  - Enter feedback to refine the screenplay draft")
            print("  - Type '/btw <question>' to ask a quick side question")
            print("  - Type 'approve' to finalize and export the NSS screenplay")
            print("  - Type 'exit' to quit without saving")
            print("=" * 80)

            if auto_complete:
                user_input = "approve"
                print("\nAuto-complete > approve")
            else:
                try:
                    user_input = input("\nFeedback > ").strip()
                except KeyboardInterrupt:
                    print("\nExiting.")
                    break

                if not user_input:
                    continue

                if user_input.lower() == "exit":
                    print("Exiting without saving.")
                    break

            is_btw, btw_q = check_btw_trigger(user_input)
            if is_btw:
                if not btw_q:
                    print("Please specify a question after the trigger.")
                    continue
                await handle_btw_command(
                    btw_q,
                    api_key,
                    draft_path=draft_path,
                    provider=fast_target["provider"],
                    model_name=fast_target["model"],
                )
                continue

            if user_input.lower() == "approve":
                resolved_models = {
                    "provider": (
                        provider
                        or ("ollama-cloud" if writer_target["is_cloud"] else writer_target["provider"])
                    ),
                    "thinking": str(architect_target["model"]),
                    "workhorse": str(writer_target["model"]),
                    "draft": str(writer_target["model"]),
                    "critic": str(critic_target["model"]),
                    "fast": str(fast_target["model"]),
                }
                if not os.path.exists(draft_path) or os.path.getsize(draft_path) == 0:
                    print("\n" + "❌ " * 40)
                    print("  APPROVAL BLOCKED: No screenplay draft was written to disk (draft.nss.md is missing or empty).")
                    print(f"  Session directory: {session_dir}")
                    print("❌ " * 40 + "\n")
                    if auto_complete:
                        return {
                            "run_id": run_id,
                            "session_dir": session_dir,
                            "final_script_path": None,
                            "final_outline_path": None,
                            "draft_path": draft_path,
                            "outline": outline,
                            "verification_result": v_res,
                            "stage1_retries": causal_retries,
                            "stage3_retries": stage3_retries,
                            "first_pass_succeeded": False,
                            "models": resolved_models,
                        }
                    continue
                if auto_complete and v_res is not None and not v_res.lint_passed:
                    # A lint-blocked script cannot be compiled downstream (compileFull throws),
                    # so auto-complete must not export it as a finished screenplay.
                    print("\n" + "❌ " * 40)
                    print("  AUTO-APPROVAL BLOCKED: the NSS linter still reports errors.")
                    print(f"  Draft kept for inspection: {draft_path}")
                    print(v_res.lint_output)
                    print("❌ " * 40 + "\n")
                    return {
                        "run_id": run_id,
                        "session_dir": session_dir,
                        "final_script_path": None,
                        "final_outline_path": None,
                        "draft_path": draft_path,
                        "outline": outline,
                        "verification_result": v_res,
                        "stage1_retries": causal_retries,
                        "stage3_retries": stage3_retries,
                        "first_pass_succeeded": first_pass_succeeded,
                        "models": resolved_models,
                    }

                # Save finalized screenplay to output directory
                out_dir = output_override or os.path.abspath(os.path.join(os.path.dirname(__file__), "output", run_id))
                os.makedirs(out_dir, exist_ok=True)

                base_slug = sanitize_filename_slug(outline.title)
                final_script_filename = f"{base_slug}.nss.md"
                final_clean_filename = f"{base_slug}.clean.md"
                final_script_path = os.path.join(out_dir, final_script_filename)
                final_clean_path = os.path.join(out_dir, final_clean_filename)
                final_outline_path = os.path.join(out_dir, "outline.json")

                if os.path.exists(draft_path):
                    shutil.copy2(draft_path, final_script_path)
                    try:
                        with open(draft_path, "r", encoding="utf-8") as df:
                            nss_txt = df.read()
                        with open(final_clean_path, "w", encoding="utf-8") as cf:
                            cf.write(render_clean_screenplay(nss_txt))
                    except Exception:
                        pass
                if os.path.exists(outline_path):
                    shutil.copy2(outline_path, final_outline_path)

                all_settings = [outline.setting] + (outline.additional_settings or [])
                all_set_ids = [s.set_id for s in all_settings if getattr(s, "set_id", None)]

                print("\n" + "🎉 " * 40)
                print(f"  SUCCESS! Finalized NSS Screenplay exported to:")
                print(f"  📄 Screenplay (NSS):   {final_script_path}")
                print(f"  📄 Screenplay (Clean): {final_clean_path}")
                print(f"  📄 Outline:            {final_outline_path}")
                if len(all_set_ids) > 1:
                    print(f"  🏛️  Multiple Sets ({len(all_set_ids)}): {', '.join(all_set_ids)}")
                    for s in all_settings:
                        print(f"     • {s.set_id} ({s.slug})")
                elif len(all_set_ids) == 1:
                    print(f"  🏛️  Set ID:             {all_set_ids[0]} ({all_settings[0].slug})")
                print(f"  👉 Next step: npx tsx scripts/generator/cli.ts compile-set-spec \"{final_script_path}\" -o output/set_spec.json")
                print("🎉 " * 40 + "\n")
                return {
                    "run_id": run_id,
                    "session_dir": session_dir,
                    "final_script_path": final_script_path,
                    "final_outline_path": final_outline_path,
                    "outline": outline,
                    "verification_result": v_res,
                    "stage1_retries": causal_retries,
                    "stage3_retries": stage3_retries,
                    "first_pass_succeeded": first_pass_succeeded,
                    "models": resolved_models,
                }

            # Process user feedback
            print(f"\n[Screenplay Writer] Incorporating feedback...")
            cur_disk_for_fb = ""
            if os.path.exists(draft_path):
                with open(draft_path, "r", encoding="utf-8") as df:
                    cur_disk_for_fb = df.read()
            feedback_msg = build_stage3_retry_prompt(
                f"The user provided the following feedback for the screenplay:\n'{user_input}'\n\n"
                f"Update the script using `write_screenplay` to incorporate these changes.",
                cur_disk_for_fb,
            )
            try:
                resp = await writer_agent.chat(feedback_msg)
                async for chunk in resp:
                    print(chunk, end="", flush=True)
                print()
                inspect_turn_outcome("Interactive Feedback", writer_agent, resp, writer_budget)
                v_res = await verify_script(
                draft_path,
                genre_config,
                api_key,
                mode=mode_str,
                compiled_header=compiled_header,
                test_focus=test_focus,
                outline=outline,
                premise=prompt,
                provider=critic_target["provider"],
                model_name=critic_target["model"],
            )
                print_verification_result("Verification Summary", v_res)
            except Exception as e:
                print(f"Error executing feedback turn: {e}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Micro-Video Script Generator (Google Antigravity SDK)")
    parser.add_argument("--genre", type=str, default="one_room_mystery", help="Genre ID (default: 'one_room_mystery')")
    parser.add_argument("--set-id", type=str, default=None, help="Explicit standing set ID to use from standing_sets_catalog.json")
    parser.add_argument("--axis", "--capability", dest="axis", type=str, default=None, help="Optional capability test axis override (e.g. 'MV', 'C2', 'CV_LT', 'PS', 'FR')")
    parser.add_argument("--story", "--idea", type=str, default=None, help="Select story idea from STORY_IDEAS.md by title keyword or index (e.g. 'Sixty Hertz' or '1')")
    parser.add_argument("--prompt", type=str, default="", help="Story premise / prompt")
    parser.add_argument("--prompt-file", type=str, default="", help="Path to text file containing story premise")
    parser.add_argument("--auto-complete", "--auto", action="store_true", help="Run automatically to final approval")
    parser.add_argument("--draft", action="store_true", default=True, help="Allow ? stubs in NSS script (draft mode)")
    parser.add_argument("--aspect-ratio", type=str, default="16:9", choices=["16:9", "9:16"], help="Target video aspect ratio (default: '16:9')")
    parser.add_argument("--skip-dialogue-polish", action="store_true", help="Disable the Stage 2A.5 natural dialogue & subtext polish pass (enabled by default)")
    parser.add_argument("--provider", type=str, default=None, help="Default LLM provider: gemini (default), ollama (local RTX 4090), or ollama-cloud")
    parser.add_argument("--thinking-model", type=str, default=None, help="Stage 1 Narrative Architect model or provider:model spec (e.g. ollama:kimi-k3.1-pro:cloud)")
    parser.add_argument("--model", type=str, default=None, help="Workhorse model or provider:model spec (fallback for writer, polish, critics)")
    parser.add_argument("--draft-model", type=str, default=None, help="Override model for Stage 2A/2B Screenplay Writer & Stage 2A.5 Dialogue Polish")
    parser.add_argument("--critic-model", type=str, default=None, help="Override model for Stage 1.5 Causal Gate & Stage 3 Verification Critics")
    parser.add_argument("--fast-model", type=str, default=None, help="Fast model for interactive /btw side questions")
    parser.add_argument("--output-dir", type=str, default=None, help="Override output directory")
    return parser


def main():
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(line_buffering=True)
    except Exception:
        pass
    parser = build_parser()
    args = parser.parse_args()

    prompt_text = args.prompt
    if args.story:
        from story_extractor import get_story_prompt
        story_item = get_story_prompt(args.genre, args.story)
        if story_item:
            prompt_text = story_item["prompt"]
            print("\n" + "═" * 80)
            print(f"  📖 Loaded Story Idea: [{story_item['idea_index']}] '{story_item['title']}' ({story_item.get('category_tag', 'General')})")
            print(f"  Full Prompt: \"{prompt_text}\"")
            print("═" * 80 + "\n")
        else:
            print(f"Error: Story idea '{args.story}' not found for genre '{args.genre}'.")
            sys.exit(1)
    elif args.prompt_file:
        if os.path.exists(args.prompt_file):
            with open(args.prompt_file, "r", encoding="utf-8") as f:
                prompt_text = f.read().strip()
        else:
            print(f"Error: Prompt file not found at {args.prompt_file}")
            sys.exit(1)

    if not prompt_text:
        prompt_text = "An unappreciated lead developer is accused of causing a critical data breach, but proves their innocence using physical clues in the conference room."

    result = asyncio.run(run_pipeline(
        genre_id=args.genre,
        prompt=prompt_text,
        auto_complete=args.auto_complete,
        draft_mode=args.draft,
        output_override=args.output_dir,
        set_id=args.set_id,
        axis_override=args.axis,
        aspect_ratio=args.aspect_ratio,
        skip_dialogue_polish=args.skip_dialogue_polish,
        provider=args.provider,
        thinking_model=args.thinking_model,
        model=args.model,
        draft_model=args.draft_model,
        critic_model=args.critic_model,
        fast_model=args.fast_model,
    ))

    if args.auto_complete and not (result and result.get("final_script_path")):
        sys.exit(1)


if __name__ == "__main__":
    main()
