"""Scene verification module for Project Overlord.

Runs a separate Gemini verification call (GEMINI_THINKING_MODEL / gemini-4-neon) to analyze rendered images (EEVEE, overview,
top-down) against the design specification and produce a structured pass/fail
checklist. Results are printed for the user and injected into the agent's context
for self-correction.
"""

import asyncio
import base64
import json
import os
import random
import re
from dataclasses import dataclass, field, replace


def check_render_visibility(render_path: str) -> tuple[str | None, float, float, float]:
    """Detects pitch-black or flat blank single-color renders while skipping tiny (<64px) test PNGs."""
    try:
        from PIL import Image as PILImage

        with PILImage.open(render_path) as im:
            w, h = im.size
            if w < 64 or h < 64:
                return (None, 255.0, 0.0, 255.0)
            gray = im.convert("L").resize((64, 64))
            pixels = sorted(gray.tobytes())
        if not pixels:
            return (None, 255.0, 0.0, 255.0)
        mean_lum = sum(pixels) / len(pixels)
        p05_lum = float(pixels[int(0.05 * (len(pixels) - 1))])
        p95_lum = float(pixels[int(0.95 * (len(pixels) - 1))])
        if mean_lum < 3.0 and p95_lum < 8.0:
            return ("pitch_black", mean_lum, p05_lum, p95_lum)
        if (p95_lum - p05_lum) < 6.0:
            return ("flat_blank", mean_lum, p05_lum, p95_lum)
        return (None, mean_lum, p05_lum, p95_lum)
    except Exception:
        return (None, 255.0, 0.0, 255.0)


def check_render_not_black(render_path: str) -> tuple[bool, float, float]:
    """Backwards-compatible wrapper detecting pitch-black or flat blank viewport renders."""
    reason, mean_lum, _p05, p95_lum = check_render_visibility(render_path)
    return (reason is not None, mean_lum, p95_lum)


@dataclass
class VerificationResult:
    """Structured result from a scene verification check."""
    passed: bool
    checks: list[dict] = field(default_factory=list)
    summary: str = ""
    issues_for_agent: str = ""
    skipped: bool = False  # True when the verifier could not run (the phase was NOT actually verified)


# Deterministic scene-audit warnings that must be fixed before a phase can pass, even if the
# image-based verifier is satisfied (it repeatedly passed phases while flagging these as minor).
BLOCKING_SCENE_WARNING_CODES = (
    "ASSET_FALLBACK_PROXY_WARNING",
    "FLOOR_DATUM_WARNING",
    "LIGHT_PROXIMITY_BLOWOUT_WARNING",
    "ACTION_ZONE_DARK_FACE_WARNING",
    "HERO_PROP_SLOT_WARNING",
    "HERO_PROP_BOUNDS_WARNING",
    "FLOATING_PROP_WARNING",
    "PROP_OVERHANG_WARNING",
)

TRANSIENT_ERROR_MARKERS = ("503", "unavailable", "deadline", "429", "resource_exhausted", "high demand", "timeout")

_PHASE_DISALLOWED_CATEGORIES = {
    "1a": frozenset({"PALETTE_MOOD", "SET_REALISM_AND_INFRASTRUCTURE"}),
    "1b": frozenset({"PALETTE_MOOD", "SET_REALISM_AND_INFRASTRUCTURE"}),
    "2": frozenset({"PALETTE_MOOD", "SET_REALISM_AND_INFRASTRUCTURE"}),
    "3": frozenset({"SET_REALISM_AND_INFRASTRUCTURE"}),
}


def filter_checks_for_phase(
    checks: list[dict],
    phase_name: str,
    passed: bool,
) -> tuple[list[dict], bool]:
    """Drops verification categories belonging to later phases and recomputes `passed` when any are removed."""
    m = re.search(r"\bphase\s+(1a|1b|2|3b|3|4|5)\b", str(phase_name or ""), re.IGNORECASE)
    if not m:
        return checks, passed
    disallowed = _PHASE_DISALLOWED_CATEGORIES.get(m.group(1).lower(), frozenset())
    if not disallowed:
        return checks, passed
    filtered = [
        c for c in checks
        if str((c or {}).get("category", "")).strip().upper() not in disallowed
    ]
    if len(filtered) == len(checks):
        return checks, passed
    recomputed_passed = not any(str((c or {}).get("status", "")).strip().upper() == "FAIL" for c in filtered)
    return filtered, recomputed_passed
MAX_VERIFY_ATTEMPTS = 4
VERIFY_BACKOFF_BASE_S = 4.0
VERIFY_TIMEOUT_S = float(os.environ.get("OVERLORD_VERIFY_TIMEOUT_S", "180"))
VERIFY_ASYNC_GRACE_S = 5.0
DEFAULT_DECISION_MODEL = "gemini-decision-2"
DECISION_VERIFY_THRESHOLD = float(os.environ.get("OVERLORD_DECISION_VERIFY_THRESHOLD", "0.80"))
AUDIT_CLASSIFIER_CACHE_FILE = "audit_classifications.json"
_EXEMPT_AUDIT_CATEGORIES = frozenset({
    "wall_or_ceiling_fixture",
    "door_hardware",
    "architectural_shell",
})


def _decision_verify_enabled() -> bool:
    val = os.environ.get("OVERLORD_DECISION_VERIFY", "1").strip().lower()
    return val not in ("0", "false", "off", "no")


def _build_phase_decision_questions(current_phase: str | None) -> dict[str, dict]:
    """Return phase-appropriate atomic noul questions mirroring VERIFICATION_PROMPT."""
    phase = (current_phase or "1a").strip().lower()
    questions: dict[str, dict] = {
        "ROOM_STRUCTURE_OK": {
            "type": "noul",
            "instructions": "Are all rooms/zones from the spec present with visible doorway openings and doorways resting flush on the floor (Z=0.0m, no floating doorways)?",
        },
        "CIRCULATION_OK": {
            "type": "noul",
            "instructions": "Are walking paths clear with comfortable legroom (>=0.55m in front of desks/seating) and zero wall/furniture clipping?",
        },
        "FURNITURE_COMPLETE_OK": {
            "type": "noul",
            "instructions": "Are all major structural furniture items from the spec placed?",
        },
        "FURNITURE_GENRE_OK": {
            "type": "noul",
            "instructions": "Does major furniture materiality match the genre/setting (no domestic wood/spindle chairs or classical pediments in institutional interrogation/detention/clinical rooms)?",
        },
        "SCALE_PROPORTION_OK": {
            "type": "noul",
            "instructions": "Are all furniture items and rooms human-scale and properly proportioned relative to each other?",
        },
        "LAYOUT_MATCH_OK": {
            "type": "noul",
            "instructions": "Does the spatial arrangement match the spec layout (items in right zones, visitor chairs facing host across desks)?",
        },
    }
    if phase in ("2", "3", "3b", "4", "5"):
        questions["STAIRCASES_AND_SECONDARY_ARCH_OK"] = {
            "type": "noul",
            "instructions": "Are secondary architectural structures (windows, arches, doors) properly placed and any staircases continuous up to the upper floor/ceiling with connected handrails?",
        }
    if phase in ("3", "3b", "4", "5"):
        questions["PALETTE_MOOD_OK"] = {
            "type": "noul",
            "instructions": "Does the lighting mood, contrast ratio, and color palette match the spec without blown-out white emissive slabs or pitch-black mirror voids?",
        }
        questions["WINDOWS_EXTERIOR_FACADE_OK"] = {
            "type": "noul",
            "instructions": "Are windows transparent (not opaque grey/white slabs) and backed by a 3D exterior fake facade and sky backdrop rather than an empty void?",
        }
        questions["LIGHTING_FIXTURES_ORIENTED_OK"] = {
            "type": "noul",
            "instructions": "Are ceiling light fixtures logically constructed (e.g., fluorescent tubes horizontal inside troffers, never vertical piercing the ceiling)?",
        }
    if phase in ("3b", "4", "5"):
        questions["WALL_MOLDING_CLEARANCE_OK"] = {
            "type": "noul",
            "instructions": "Are wall clocks, framed art, sconces, and boards cleanly separated with zero overlaps and centered inside molding bays without straddling rail edges?",
        }
        questions["SHELVES_AND_DESK_GROUNDED_OK"] = {
            "type": "noul",
            "instructions": "Are shelf books/props seated squarely on parent furniture shelves (no floating props) and desk surfaces organized into functional zones?",
        }
        questions["MICRO_INFRASTRUCTURE_OK"] = {
            "type": "noul",
            "instructions": "Is architectural micro-infrastructure present (baseboard outlets, doorway switches, HVAC vents/grates)?",
        }
        questions["CAMERA_BACKGROUND_DEPTH_OK"] = {
            "type": "noul",
            "instructions": "Does the camera view background behind subjects have layered depth (perimeter furniture, art, lamps) rather than a bare solid-color wall?",
        }
        questions["ACTIVE_CLUTTER_OK"] = {
            "type": "noul",
            "instructions": "Do surfaces show lived-in active clutter and subtle organic asymmetry rather than sterile showroom symmetry?",
        }
    return questions


async def _run_decision_pregate(
    image_entries: list[tuple[str, str]],
    design_spec: str,
    phase_label: str,
    current_phase: str | None,
    inventory_text: str,
    api_key: str,
    timeout_s: float,
) -> tuple[VerificationResult | None, list[str]]:
    """Run Tier-0 gemini-decision-2 pre-gate. Returns (fast_pass_result, flagged_check_names)."""
    if not _decision_verify_enabled() or not api_key:
        return None, []

    try:
        from google import genai
    except ImportError:
        return None, []

    input_blocks: list[dict] = []
    for idx, (label, path) in enumerate(image_entries):
        if not path or not os.path.exists(path):
            continue
        try:
            with open(path, "rb") as f:
                raw = f.read()
        except OSError:
            continue
        ext = os.path.splitext(path)[1].lower()
        mime_type = "image/jpeg" if ext in (".jpg", ".jpeg") else "image/png"
        input_blocks.append({"type": "text", "text": f"{idx + 1}. {label}:\n"})
        input_blocks.append({
            "type": "image",
            "data": base64.b64encode(raw).decode("ascii"),
            "mime_type": mime_type,
        })

    if not input_blocks:
        return None, []

    input_blocks.append({
        "type": "text",
        "text": (
            f"Current Build Phase: {phase_label}\n\n"
            f"Design Specification:\n{design_spec}\n{inventory_text}\n"
        ),
    })

    questions = _build_phase_decision_questions(current_phase)
    timeout_ms = max(1, int(timeout_s * 1000))
    model_name = os.environ.get("GEMINI_DECISION_MODEL", DEFAULT_DECISION_MODEL)

    loop = asyncio.get_event_loop()

    def call_decisions():
        decision_client = genai.Client(
            api_key=api_key,
            http_options={"api_version": "v1beta", "timeout": timeout_ms},
        )
        return decision_client.decisions.create(
            model=model_name,
            input=input_blocks,
            questions=questions,
        )

    try:
        resp = await asyncio.wait_for(
            loop.run_in_executor(None, call_decisions),
            timeout=timeout_s + VERIFY_ASYNC_GRACE_S,
        )
    except Exception as exc:
        print(f"[Verification] Tier-0 Decision pre-gate unavailable ({type(exc).__name__}); escalating to generative verifier.")
        return None, []

    answers = getattr(resp, "answers", None)
    if not isinstance(answers, dict) or not answers:
        return None, []

    flagged: list[str] = []
    checks: list[dict] = []
    for q_key in questions:
        ans = answers.get(q_key)
        noul_val = ans.get("noul") if isinstance(ans, dict) else getattr(ans, "noul", None)
        conf_val = ans.get("confidence") if isinstance(ans, dict) else getattr(ans, "confidence", None)
        if not isinstance(noul_val, (int, float)) or not isinstance(conf_val, (int, float)):
            return None, []
        if noul_val < DECISION_VERIFY_THRESHOLD or conf_val < DECISION_VERIFY_THRESHOLD:
            flagged.append(f"{q_key} (P={noul_val:.2f}, conf={conf_val:.2f})")
        else:
            checks.append({
                "category": q_key,
                "status": "PASS",
                "details": f"Decision pre-gate passed (P={noul_val:.2f}, conf={conf_val:.2f}).",
            })

    if flagged:
        return None, flagged

    summary = (
        f"{phase_label} passed Tier-0 Decision pre-gate "
        f"({len(checks)}/{len(questions)} checks >= {DECISION_VERIFY_THRESHOLD:.2f})."
    )
    return VerificationResult(
        passed=True,
        checks=checks,
        summary=summary,
        issues_for_agent="",
    ), []


def is_transient_error(error: Exception) -> bool:
    if isinstance(error, (TimeoutError, ConnectionError)):
        return True
    text = f"{type(error).__name__} {error}".lower()
    return any(marker in text for marker in TRANSIENT_ERROR_MARKERS)


def backoff_delay_s(attempt: int, base_s: float = VERIFY_BACKOFF_BASE_S) -> float:
    """Exponential backoff with full jitter: uniform in [0.5, 1.0] x base * 2^(attempt-1)."""
    return base_s * (2 ** (attempt - 1)) * random.uniform(0.5, 1.0)


def apply_deterministic_findings(result: VerificationResult, scene_warnings: list[str]) -> VerificationResult:
    """Fails the result when the deterministic scene audit reported blocking warnings.

    Returns a new VerificationResult (the input is not mutated) with one FAIL check per blocking
    warning and an issues_for_agent directive that lists them.
    """
    blocking = sorted({w for w in scene_warnings if any(code in w for code in BLOCKING_SCENE_WARNING_CODES)})
    if not blocking:
        return result
    audit_checks = [{"category": "DETERMINISTIC_SCENE_AUDIT", "status": "FAIL", "details": w} for w in blocking]
    print("\n[Verification] Deterministic scene audit found blocking issues:")
    for w in blocking:
        print(f"  ❌ {w}")
    merged = replace(
        result,
        passed=False,
        checks=[*result.checks, *audit_checks],
        summary=(result.summary + f" | Deterministic audit: {len(blocking)} blocking issue(s).").strip(" |"),
    )
    return replace(merged, issues_for_agent=_format_issues_for_agent(merged))


def _audit_candidate_cache_key(cand: dict) -> str:
    code = str(cand.get("code") or "UNKNOWN")
    name = str(cand.get("name") or "")
    try:
        z_bucket = round(float(cand.get("z_min", 0.0)), 1)
    except (TypeError, ValueError):
        z_bucket = 0.0
    return f"{code}:{name}:{z_bucket}"


async def classify_ambiguous_audit_warnings(
    scene_warnings: list[str],
    audit_candidates: list[dict],
    *,
    session_dir: str | None = None,
    api_key: str | None = None,
    provider: str = "gemini",
    model_name: str | None = None,
    local_ollama_models: list[str] | None = None,
) -> list[str]:
    """Layer 3 tie-breaker: classifies only the 0-5 ambiguous audit failures via cached fast LLM.

    Exempts items classified as `wall_or_ceiling_fixture`, `door_hardware`, or `architectural_shell`
    while failing closed (preserving all warnings) if disabled, unconfigured, or errored.
    """
    if not scene_warnings or not audit_candidates:
        return list(scene_warnings)
    if os.environ.get("OVERLORD_AUDIT_CLASSIFIER", "1").strip() == "0":
        return list(scene_warnings)

    cache_path = os.path.join(session_dir, AUDIT_CLASSIFIER_CACHE_FILE) if session_dir else None
    cache: dict[str, dict] = {}
    if cache_path and os.path.exists(cache_path):
        try:
            with open(cache_path, "r", encoding="utf-8") as cf:
                loaded = json.load(cf)
            if isinstance(loaded, dict):
                cache = loaded
        except Exception:
            cache = {}

    uncached: list[tuple[str, dict]] = []
    seen_uncached: set[str] = set()
    for cand in audit_candidates:
        if not isinstance(cand, dict) or not cand.get("name"):
            continue
        ck = _audit_candidate_cache_key(cand)
        if ck not in cache and ck not in seen_uncached:
            seen_uncached.add(ck)
            uncached.append((ck, cand))

    if uncached:
        eff_provider = (provider or "gemini").strip().lower()
        payload_items = [
            {
                "name": str(c.get("name") or ""),
                "code": str(c.get("code") or ""),
                "collections": c.get("collections") or [],
                "size_m": c.get("size_m") or [],
                "z_min": c.get("z_min"),
                "dist_to_wall_m": c.get("dist_to_wall_m"),
                "dist_to_ceiling_m": c.get("dist_to_ceiling_m"),
            }
            for _ck, c in uncached
        ]
        sys_prompt = (
            "You classify ambiguous Blender 3D standing-set audit alerts. "
            "For each item, assign ONE category:\n"
            "- 'wall_or_ceiling_fixture': wall-mounted/ceiling-mounted fixture, sign, placard, intercom, hook, lamp/sconce, keypad, molding, cove, soffit, louver, bracket.\n"
            "- 'door_hardware': door track, rail, pull, handle, hinge, kickplate, recessed inset panel, grille bar, transom.\n"
            "- 'architectural_shell': bulkhead, pilaster, wainscot, cornice, partition trim, frame.\n"
            "- 'floor_or_surface_prop': movable tabletop/floor prop (mug, pen, book, folder, chair, laptop, glass, loose crate) or a genuine full doorway that SHOULD rest on Z=0."
        )
        user_prompt = (
            "Classify each flagged Blender object strictly by its physical role in an interior set:\n"
            + json.dumps(payload_items, indent=2)
        )
        schema = {
            "type": "OBJECT",
            "properties": {
                "classifications": {
                    "type": "ARRAY",
                    "items": {
                        "type": "OBJECT",
                        "properties": {
                            "name": {"type": "STRING"},
                            "category": {
                                "type": "STRING",
                                "enum": [
                                    "floor_or_surface_prop",
                                    "wall_or_ceiling_fixture",
                                    "door_hardware",
                                    "architectural_shell",
                                ],
                            },
                            "reason": {"type": "STRING"},
                        },
                        "required": ["name", "category", "reason"],
                    },
                }
            },
            "required": ["classifications"],
        }
        parsed_list: list[dict] = []
        try:
            if eff_provider in ("ollama", "ollama-cloud"):
                from ollama_adapter import (
                    is_ollama_cloud_model,
                    ollama_chat_structured,
                    prepare_gpu_for_ollama,
                    resolve_overlord_model_target,
                )

                eff_model = resolve_overlord_model_target(
                    "fast" if model_name else "vision",
                    provider=eff_provider,
                    explicit_model=model_name,
                )["model"]
                if not is_ollama_cloud_model(eff_model):
                    prepare_gpu_for_ollama(eff_model, local_ollama_models=local_ollama_models)
                loop = asyncio.get_event_loop()
                data, _usage = await asyncio.wait_for(
                    loop.run_in_executor(
                        None,
                        lambda: ollama_chat_structured(
                            eff_model,
                            sys_prompt,
                            user_prompt,
                            schema,
                            timeout_s=45.0,
                        ),
                    ),
                    timeout=50.0,
                )
                if isinstance(data, dict) and isinstance(data.get("classifications"), list):
                    parsed_list = data["classifications"]
            elif api_key:
                from google import genai
                from google.genai import types

                eff_model = model_name or os.environ.get("GEMINI_FAST_MODEL", "gemini-helium")
                cfg_kwargs: dict = {
                    "system_instruction": sys_prompt,
                    "response_mime_type": "application/json",
                    "response_schema": schema,
                    "temperature": 0.0,
                }
                try:
                    from agent_config import gemini_cache_off_http_options

                    cache_http = gemini_cache_off_http_options(eff_model)
                    if cache_http is not None:
                        cfg_kwargs["http_options"] = cache_http
                except Exception:
                    pass

                def _call_gemini_cls():
                    client = genai.Client(api_key=api_key, http_options={"timeout": 30_000})
                    resp = client.models.generate_content(
                        model=eff_model,
                        contents=user_prompt,
                        config=types.GenerateContentConfig(**cfg_kwargs),
                    )
                    return json.loads((resp.text or "{}").strip())

                loop = asyncio.get_event_loop()
                data = await asyncio.wait_for(
                    loop.run_in_executor(None, _call_gemini_cls),
                    timeout=35.0,
                )
                if isinstance(data, dict) and isinstance(data.get("classifications"), list):
                    parsed_list = data["classifications"]
        except Exception as exc:
            print(f"[Audit Classifier] Tie-breaker unavailable ({type(exc).__name__}); keeping deterministic audit warnings.")
            parsed_list = []

        by_name = {
            str(item.get("name")): item
            for item in parsed_list
            if isinstance(item, dict) and item.get("name") and item.get("category")
        }
        cache_dirty = False
        for ck, cand in uncached:
            item = by_name.get(str(cand.get("name")))
            if item:
                cache[ck] = {
                    "category": str(item["category"]),
                    "reason": str(item.get("reason") or ""),
                }
                cache_dirty = True
        if cache_dirty and cache_path:
            try:
                tmp_cp = f"{cache_path}.tmp"
                with open(tmp_cp, "w", encoding="utf-8") as cf:
                    json.dump(cache, cf, indent=2)
                os.replace(tmp_cp, cache_path)
            except Exception:
                pass

    exempt_warnings: set[str] = set()
    for cand in audit_candidates:
        if not isinstance(cand, dict):
            continue
        ck = _audit_candidate_cache_key(cand)
        entry = cache.get(ck)
        if isinstance(entry, dict) and entry.get("category") in _EXEMPT_AUDIT_CATEGORIES:
            w_text = cand.get("warning")
            if isinstance(w_text, str) and w_text:
                exempt_warnings.add(w_text)
                print(
                    f"[Audit Classifier] Exempted '{cand.get('name')}' "
                    f"({entry.get('category')}) from {cand.get('code')}."
                )

    if not exempt_warnings:
        return list(scene_warnings)
    return [w for w in scene_warnings if w not in exempt_warnings]


VERIFICATION_PROMPT = """\
You are a 3D scene verification inspector. You have been given:
1. A design specification describing what the scene SHOULD contain.
2. Rendered images of the scene AS BUILT (an EEVEE camera render, a 3/4 wireframe overview, and a top-down floor plan).
3. The current build phase (which tells you what level of detail to expect).

Your job is to compare what was specified against what was built and produce a structured verification report.

IMPORTANT: Base your assessment on what is VISIBLE in the images. The top-down floor plan is the most useful for layout, circulation, and spatial checks. The overview shows 3D structure. The EEVEE render shows materials and lighting.

Evaluate these categories:

1. **ROOM_STRUCTURE**: Are all rooms/zones from the spec present? Do enclosed rooms have visible doorway openings in their partition walls? Are signature architectural features (angled walls, corridors, staircases) built?
   - **Doorway Grounding (CRITICAL)**: All door frames and door leaves MUST rest flush on the floor ($Z = 0.0\text{m}$). Any doorway floating above the floor (e.g. at 1.1m) or punching through ceiling lintels, or any DOOR_ELEVATION_WARNING reported in the prompt, MUST be flagged as FAIL.
   - **Complete Staircases (CRITICAL)**: If a hallway or room includes a staircase, it MUST rise continuously to the upper floor/ceiling with proper stringers, grounded newel posts, balusters, and a connected handrail (using `add_staircase()`). A partial staircase of 5–6 steps that stops mid-air against a dead-end wall or has a floating cylinder handrail, or any STAIRCASE_INCOMPLETE_WARNING reported in the input, MUST be flagged as FAIL.
2. **CIRCULATION**: Are walking paths between furniture clear (not blocked)? Is there space around seating for people to sit/stand? Are visitor chairs given comfortable legroom (at least 0.55m of clear floor space in front of the desk) rather than jammed directly against desk edges? Can appliance/wardrobe doors plausibly open (clear space in front)? Are any objects clipping through walls or each other?
3. **FURNITURE_COMPLETENESS**: Are all MAJOR furniture items from the spec placed (beds, sofas, tables, chairs, appliances)? Note any missing items. During early phases (1a), only check for major structural furniture — do NOT flag missing decorative props, cushion colors, lamp details, or small accessories.
   - **Genre-Appropriate Institutional vs. Residential Furniture (CRITICAL)**: Check whether major furniture materiality matches the genre/setting! Placing domestic wooden dining tables, residential spindle chairs (`ikea_chair.glb`), or ornate classical doors with decorative pediments inside a police interrogation room, customs holding room, detention cell, or clinical room MUST be flagged as **FAIL** (never WARN) from Phase 1a onward — instruct the agent to use `add_interrogation_table()`, `add_institutional_metal_chair()`, and `add_door(..., door_style='commercial_steel')`.
4. **SCALE_PROPORTION**: Do objects look human-scale relative to each other? Is the desk appropriately proportioned (e.g. executive desks at least 1.8m x 0.9m if holding tech suites)? Are chairs at table height? Is the bed a reasonable size? Are rooms not absurdly large or small?
5. **LAYOUT_MATCH**: Does the general spatial arrangement match the spec's described layout? Are items in roughly the right zones (kitchen items in kitchen, bedroom items in bedroom, etc.)? In office/desk setups, are visitor chairs situated across the desk facing the host rather than placed awkwardly behind or on the same side as the host chair?
6. **PALETTE_MOOD** (Phase 3+ only): Name the 3 most dominant colors visible in the camera render. Compare them against the spec's color palette (primary/secondary/accent percentages). Does the lighting mood (bright vs moody, warm vs cool) match the spec? Every Action Zone (especially doorways, barstools, and corner zones) MUST also have readable motivated illumination at actor face height (`Z = 1.20–1.65m`, via angled practicals or soft surface bounce — never pitch-black unlit doorways or pure straight-down top lighting that leaves faces in heavy shadow); any `ACTION_ZONE_DARK_FACE_WARNING` or pitch-black Action Zone MUST be flagged as **FAIL**. Conversely, if the spec calls for dramatic contrast (e.g. `3:1`, `4:1`, `5:1` or higher) and the room looks flatly washed out by unmotivated mid-room omni fill lights, or if observation mirrors render as pitch-black light-absorbing voids instead of silvered reflective glass (`two_way_mirror_mat`), flag as **FAIL**. Check if any emissive surfaces appear as solid white rectangles (indicating blown-out emission clipping).
7. **SET_REALISM_AND_INFRASTRUCTURE** (Phase 3b+ only): Check for architectural micro-infrastructure, alignment, and lived-in authenticity:
   - **Wall Clearance, Molding Bay Centering & Non-Overlap (CRITICAL)**: Are acoustic baffles, wall art (`add_framed_art`), certificates, clocks, sconces, evidence boards, and perimeter bookshelves cleanly separated along walls with zero overlaps or mutual clipping? Furthermore, when walls have decorative picture-frame panel moldings (`Molding_L_*`, `Molding_R_*`, `Molding_Top_*`, `Molding_Bot_*`), every wall clock, framed painting, or sconce MUST be centered cleanly INSIDE a single molding frame bay (or in a clear unmolded pier) and NEVER overlap or straddle a vertical/horizontal molding rail edge! Any wall clock or framed artwork clipping into a picture-frame molding rail, or any WALL_COLLISION_WARNING reported in the input, MUST be flagged as FAIL (never WARN).
   - **Shelf Dressing Alignment**: Are books, stacks, and decorative props placed squarely on the shelves of their parent furniture rather than floating in mid-air beside the bookcase? Floating props MUST be flagged as FAIL.
   - **Desk Surface Organization**: Is the desk surface organized into clear functional zones (central work zone, angled monitor, corner lamp, phone/mug) rather than an undifferentiated, crowded pile?
   - **Lighting Fixtures & Tube Orientation**: Are ceiling light fixtures (troffers, pendants, chandeliers) logically constructed? Fluorescent light tubes MUST be horizontal inside their ceiling housing troffers. If fluorescent tubes are oriented vertically (piercing up through the ceiling and down into the room), this MUST be flagged as FAIL.
   - **Micro-Infrastructure**: Are electrical duplex outlet plates installed along baseboards? Are light switches visible near doorways/archways? Are HVAC return grates, vents, or radiators present?
   - **Camera View Background Depth**: Inspect the camera render. Does the background behind subjects have layered depth (secondary perimeter furniture like bookshelves, credenzas, corner plants, framed wall art, lamps)? Or is the camera staring at a flat, bare, solid-color wall? A bare or solid-color background with no visual interest or secondary dressing MUST be flagged as FAIL during Phase 3b+.
   - **Windows & 3D Exterior Fake Facades (CRITICAL)**: Are windows transparent (not opaque solid grey/white slabs)? Do exterior windows look out onto a 3D exterior fake facade and sky backdrop (`add_window_backdrop` in `07_Exterior`) rather than an empty void? Any window lacking an exterior facade/backdrop in Phase 3+ MUST be flagged as FAIL.
   - **Active Clutter & Lived-in Detail**: Do surfaces show signs of human routine (open notebooks, pens, mail stacks, mugs on coasters, book stacks, everyday accessories) rather than an unpopulated retail showroom?
   - **Organic Asymmetry**: Are chairs and tabletop props subtly varied in angle/offset, or locked in rigid showroom symmetry?

PHASE-AWARE SCORING RULES:
- During Phase 1a (Shell & Major Assets): Focus ONLY on room boundaries, major furniture placement, doorway openings, and overall layout. Do NOT flag missing decorative props, material/color accuracy, upholstery colors, prop detailing, or items explicitly listed as custom primitives. Rate missing decorative details as WARN at most, never FAIL.
- During Phase 1b (Dressing Props): Also check for decorative items, small props, and prop grounding. Because the Phase 1a shell was already approved and secondary architectural recesses/alcoves, door leaves, and trims are built in Phase 2, rate missing alcoves/foyer recesses/door leaves as WARN at most — only FAIL ROOM_STRUCTURE in Phase 1b for hard shell regressions (deleted walls, blocked doorway openings, DOOR_ELEVATION_WARNING, or STAIRCASE_INCOMPLETE_WARNING).
- During Phase 2 (Secondary Architecture): Also check secondary structures (windows, arches, doors, complete staircases).
- During Phase 3 (Architecture/Detailing/Lighting): Also check moldings, trims, exterior window facades/backdrops, and lighting fixtures.
- During Phase 3b (Set Realism & Environmental Stratification): Actively evaluate SET_REALISM_AND_INFRASTRUCTURE. Rate missing micro-infrastructure (outlets, switches), wall overlaps, wall clocks/art clipping into picture-frame molding edges, partial staircases leading nowhere, floating shelf props, opaque windows, missing exterior window facades/backdrops, bare solid-color camera backgrounds, or sterile showroom staging as FAIL. Note: high-resolution PBR surface texture maps, material grime/staining, and weathered concrete/canvas shaders are synthesized in Phase 4 — during Phase 3b, rate uniform/untextured primitive surfaces as WARN at most, NOT FAIL.
- During Phase 4+ (Texture Synthesis & PBR): Also check materials, colors, and fine texture details.

For each category, output a JSON object with:
- "category": one of the category names above
- "status": "PASS", "WARN", or "FAIL"
- "details": a brief explanation (1-2 sentences max)

PASS = looks correct based on images
WARN = minor concern or hard to tell from images
FAIL = clearly wrong, missing, or violating the spec (structural/blocking issues in early phases; wall items clipping into molding frames, partial staircases, missing exterior window facades, missing micro-infrastructure, opaque windows, bare backgrounds, or zero active clutter in Phase 3b+)

After the checks, provide:
- "summary": A 1-2 sentence overall assessment. IMPORTANT: Your summary MUST reference the current build phase name exactly (e.g. 'Phase 1a (Shell & Major Assets)').
- "passed": true if no FAIL items, false otherwise

Populate the structured response schema with one entry in `checks` per applicable category (`ROOM_STRUCTURE`, `CIRCULATION`, `FURNITURE_COMPLETENESS`, `SCALE_PROPORTION`, `LAYOUT_MATCH`, `PALETTE_MOOD`, `SET_REALISM_AND_INFRASTRUCTURE`), plus `summary` and `passed`.
"""


def _format_report_for_console(result: VerificationResult) -> str:
    """Format the verification result for console output with status indicators."""
    lines = [
        "",
        "=" * 72,
        "  SCENE VERIFICATION REPORT",
        "=" * 72,
    ]

    status_icons = {"PASS": "✅", "WARN": "⚠️ ", "FAIL": "❌"}

    for check in result.checks:
        icon = status_icons.get(check.get("status", ""), "?")
        category = check.get("category", "UNKNOWN")
        details = check.get("details", "")
        lines.append(f"  {icon} {category}: {details}")

    lines.append("")
    lines.append(f"  {'PASSED' if result.passed else 'ISSUES FOUND'}: {result.summary}")
    lines.append("=" * 72)

    return "\n".join(lines)


def _format_issues_for_agent(result: VerificationResult) -> str:
    """Format FAIL and WARN items as a directive for the agent."""
    issues = []
    for check in result.checks:
        status = check.get("status", "")
        if status in ("FAIL", "WARN"):
            category = check.get("category", "UNKNOWN")
            details = check.get("details", "")
            issues.append(f"- [{status}] {category}: {details}")

    if not issues:
        return ""

    header = (
        "[SCENE VERIFICATION REPORT — ISSUES DETECTED]\n"
        "The automated scene verifier found the following issues by analyzing "
        "the rendered overview and top-down images:\n\n"
    )
    footer = (
        "\n\nYou MUST address all FAIL items before proceeding. "
        "WARN items should be addressed if feasible. "
        "After fixing, re-render to verify corrections."
    )

    return header + "\n".join(issues) + footer


async def verify_scene(
    design_spec: str,
    render_path: str,
    overview_path: str,
    topdown_path: str,
    api_key: str,
    reference_image_path: str | None = None,
    current_phase: str | None = None,
    object_inventory: list[str] | None = None,
    verify_path: str | None = None,
    *,
    provider: str = "gemini",
    vision_model: str | None = None,
    local_ollama_models: list[str] | None = None,
) -> VerificationResult:
    """Run scene verification by comparing rendered images against the design spec."""
    eff_provider = (provider or "gemini").strip().lower()
    pregate_entries = [
        ("EEVEE camera render", render_path),
        ("3/4 wireframe overview", overview_path),
        ("top-down floor plan", topdown_path),
        ("EEVEE perspective verification view", verify_path or ""),
        ("original reference image", reference_image_path or ""),
    ]
    active_entries = [(lbl, p) for lbl, p in pregate_entries if p and os.path.exists(p)]
    if not active_entries:
        return VerificationResult(passed=True, skipped=True, summary="No rendered images available for verification")

    image_desc = ", ".join(f"{i+1}. {label}" for i, (label, _p) in enumerate(active_entries))

    phase_names = {
        "1a": "Phase 1a (Shell & Major Assets)",
        "1b": "Phase 1b (Dressing Props)",
        "2": "Phase 2 (Secondary Architecture)",
        "3": "Phase 3 (Fine Detailing & Lighting)",
        "3b": "Phase 3b (Set Realism & Environmental Stratification)",
        "4": "Phase 4 (Texture Synthesis & PBR)",
        "5": "Phase 5 (Finalization & Export)",
    }
    phase_label = phase_names.get(current_phase, "Unknown phase") if current_phase else "Phase 1a (Shell & Major Assets)"

    if render_path and os.path.exists(render_path):
        vis_issue, mean_lum, p05_lum, p95_lum = check_render_visibility(render_path)
        if vis_issue is not None:
            if vis_issue == "pitch_black":
                detail = (
                    f"Viewport render '{os.path.basename(render_path)}' is nearly pitch black "
                    f"(mean luminance {mean_lum:.1f}/255, p95 {p95_lum:.1f}/255). "
                    "Camera may be blocked by geometry or scene/world lighting is missing."
                )
                summary_msg = f"{phase_label} failed: viewport render is pitch black."
            else:
                detail = (
                    f"Viewport render '{os.path.basename(render_path)}' is a blank uniform frame "
                    f"with no visible scene geometry (mean {mean_lum:.1f}/255, p05..p95 {p05_lum:.1f}..{p95_lum:.1f}). "
                    "Ensure scene_builder.py builds all geometry (do not overwrite it with an empty stub) and aim CAM_master_wide at the set."
                )
                summary_msg = f"{phase_label} failed: viewport render is blank/uniform with no geometry."
            checks = [
                {
                    "category": "RENDER_VISIBILITY",
                    "status": "FAIL",
                    "details": detail,
                }
            ]
            vr = VerificationResult(
                passed=False,
                checks=checks,
                summary=summary_msg,
            )
            vr.issues_for_agent = _format_issues_for_agent(vr)
            print(_format_report_for_console(vr))
            return vr

    inventory_text = ""
    if object_inventory:
        inventory_text = f"\n\nScene Object Inventory (from Blender scene data, these objects EXIST in the file even if they are occluded or not fully visible in the camera viewport):\n{', '.join(object_inventory)}\n"

    user_prompt = (
        f"Current Build Phase: {phase_label}\n\n"
        f"Design Specification:\n{design_spec}\n{inventory_text}"
        f"\nAttached images (in order): {image_desc}\n\n"
        f"Analyze the rendered images and verify the scene against the design specification, "
        f"calibrating your strictness for the current build phase. Check that the summary references the build phase: '{phase_label}'."
    )

    pregate_result = None
    flagged_checks: list[str] = []
    if eff_provider == "gemini" and api_key:
        pregate_result, flagged_checks = await _run_decision_pregate(
            pregate_entries,
            design_spec,
            phase_label,
            current_phase,
            inventory_text,
            api_key,
            VERIFY_TIMEOUT_S,
        )
    if pregate_result is not None:
        print(_format_report_for_console(pregate_result))
        return pregate_result
    if flagged_checks:
        user_prompt += (
            "\n\n[DECISION PRE-GATE FLAGGED CHECKS]\n"
            f"Inspect these flagged/uncertain checks closely: {', '.join(flagged_checks)}."
        )

    response_schema = {
        "type": "OBJECT",
        "properties": {
            "checks": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "category": {"type": "STRING"},
                        "status": {"type": "STRING", "enum": ["PASS", "WARN", "FAIL"]},
                        "details": {"type": "STRING"},
                    },
                    "required": ["category", "status", "details"],
                },
            },
            "summary": {"type": "STRING"},
            "passed": {"type": "BOOLEAN"},
        },
        "required": ["checks", "summary", "passed"],
    }

    if eff_provider in ("ollama", "ollama-cloud"):
        from agent_config import log_usage_event
        from ollama_adapter import (
            _normalize_local_model_id,
            encode_image_for_ollama,
            is_ollama_cloud_model,
            model_supports_vision,
            ollama_chat_structured,
            prepare_gpu_for_ollama,
            resolve_overlord_model_target,
            unload_local_ollama_model,
        )

        ollama_entries = [(lbl, p) for lbl, p in active_entries if lbl != "original reference image"]
        if not ollama_entries:
            return VerificationResult(
                passed=True,
                skipped=True,
                summary="No rendered images available for Ollama verification",
            )
        ollama_image_desc = ", ".join(f"{i+1}. {label}" for i, (label, _p) in enumerate(ollama_entries))
        ollama_user_prompt = (
            f"Current Build Phase: {phase_label}\n\n"
            f"Design Specification:\n{design_spec}\n{inventory_text}"
            f"\nAttached images (in order): {ollama_image_desc}\n\n"
            "CRITICAL GROUNDING RULE: Judge ONLY what is literally visible in the attached Blender viewport render(s) "
            "(image 1 is the main camera render; additional images are wireframe/top-down geometry views). "
            "Do NOT assume open sky, daylight, props, or layout features exist just because they are listed in the Design Specification or Scene Object Inventory. "
            "In 'observed_render_description', first describe literally what image 1 shows (enclosed walls vs open sky, bright daytime vs dark/night/neon lighting, and which structures/props are visibly present), then score each check strictly against your observation.\n\n"
            f"Analyze the rendered images and verify the scene against the design specification, "
            f"calibrating your strictness for the current build phase. Check that the summary references the build phase: '{phase_label}'."
        )
        ollama_response_schema = {
            "type": "OBJECT",
            "properties": {
                "observed_render_description": {"type": "STRING"},
                **response_schema["properties"],
            },
            "required": ["observed_render_description", *response_schema["required"]],
        }

        resolved_vision_model = resolve_overlord_model_target(
            "vision", provider=eff_provider, explicit_model=vision_model
        )["model"]
        if not model_supports_vision(resolved_vision_model):
            print(f"[Verification] Skipped image verifier — '{resolved_vision_model}' is text-only.")
            return VerificationResult(
                passed=True,
                skipped=True,
                summary=f"Verification skipped ({resolved_vision_model} does not support vision)",
            )
        try:
            encoded_images = [encode_image_for_ollama(p, max_edge=1280) for _lbl, p in ollama_entries]
        except Exception as img_exc:
            print(f"[Verification] Skipped — failed to encode images for Ollama: {img_exc}")
            return VerificationResult(passed=True, skipped=True, summary=f"Verification skipped ({img_exc})")

        norm_vision = _normalize_local_model_id(resolved_vision_model)
        should_swap_vram = not is_ollama_cloud_model(resolved_vision_model)
        has_other_local_model = any(
            not is_ollama_cloud_model(m) and _normalize_local_model_id(m) not in ("", norm_vision)
            for m in (local_ollama_models or [])
        )
        if should_swap_vram:
            prepare_gpu_for_ollama(resolved_vision_model, local_ollama_models=local_ollama_models)

        print(f"[Verification] Analyzing rendered images against design spec using {resolved_vision_model}...")
        loop = asyncio.get_event_loop()
        data: dict = {}
        try:
            for _v_attempt in range(2):
                parsed_data, v_usage = await asyncio.wait_for(
                    loop.run_in_executor(
                        None,
                        lambda: ollama_chat_structured(
                            resolved_vision_model,
                            VERIFICATION_PROMPT,
                            ollama_user_prompt,
                            ollama_response_schema,
                            images=encoded_images,
                            timeout_s=VERIFY_TIMEOUT_S,
                        ),
                    ),
                    timeout=VERIFY_TIMEOUT_S + VERIFY_ASYNC_GRACE_S,
                )
                log_usage_event(
                    "overlord",
                    "verify_scene",
                    resolved_vision_model,
                    input_tokens=int((v_usage or {}).get("input_tokens") or 0),
                    output_tokens=int((v_usage or {}).get("output_tokens") or 0),
                    thoughts_tokens=int((v_usage or {}).get("thoughts_tokens") or 0),
                    total_tokens=int((v_usage or {}).get("total_tokens") or 0),
                    cached_tokens=int((v_usage or {}).get("cached_tokens") or 0),
                    service_tier="ollama-cloud" if (v_usage or {}).get("is_cloud") else "local",
                    provider="ollama",
                )
                if not model_supports_vision(resolved_vision_model):
                    print(
                        f"[Verification] ⚠️ '{resolved_vision_model}' rejected vision images; "
                        "skipping image audit and keeping deterministic checks."
                    )
                    return VerificationResult(
                        passed=True,
                        skipped=True,
                        summary=f"Verification skipped ({resolved_vision_model} does not support vision)",
                    )
                cand_data = parsed_data if isinstance(parsed_data, dict) else {}
                if cand_data.get("checks") or str(cand_data.get("summary") or "").strip():
                    data = cand_data
                    break
                data = cand_data
                if _v_attempt == 0:
                    print("[Verification] ⚠️ Vision verifier returned empty checklist; retrying once...")
        except Exception as e:
            err_desc = f"{type(e).__name__}: {e}" if str(e) else type(e).__name__
            print(f"[Verification] ⚠️ Ollama vision call failed: {err_desc}")
            print("[Verification] ⚠️ This phase was NOT verified by the image checker.")
            return VerificationResult(passed=True, skipped=True, summary=f"Verification skipped (LLM error: {err_desc})")
        finally:
            if should_swap_vram and has_other_local_model:
                unload_local_ollama_model(resolved_vision_model)

        obs_desc = str(data.get("observed_render_description") or "").strip()
        if obs_desc:
            print(f"[Verification] Render observation ({resolved_vision_model}): {obs_desc[:240]}")
        checks = data.get("checks", [])
        summary = data.get("summary", "")
        if not checks and not str(summary or "").strip():
            print("[Verification] ⚠️ Vision verifier returned empty response; marking verification skipped.")
            return VerificationResult(
                passed=True,
                skipped=True,
                summary="Verification skipped (empty vision response)",
                checks=[],
            )
        passed = data.get("passed", True)
        checks, passed = filter_checks_for_phase(checks, phase_label, passed)
        result = VerificationResult(
            passed=passed,
            checks=checks,
            summary=summary,
            issues_for_agent=_format_issues_for_agent(
                VerificationResult(passed=passed, checks=checks, summary=summary)
            ),
        )
        print(_format_report_for_console(result))
        return result

    try:
        from google import genai
        from google.genai import types
        from PIL import Image as PILImage
    except ImportError as e:
        print(f"[Verification] Skipped — missing dependency: {e}")
        return VerificationResult(passed=True, skipped=True, summary="Verification skipped (missing dependency)")

    opened_images = [PILImage.open(p) for _lbl, p in active_entries]
    contents = [*opened_images, user_prompt]

    print("[Verification] Analyzing rendered images against design spec...")

    timeout_ms = max(1, int(VERIFY_TIMEOUT_S * 1000))
    client = genai.Client(api_key=api_key, http_options={"timeout": timeout_ms})
    verify_model = os.environ.get("GEMINI_THINKING_MODEL", os.environ.get("GEMINI_MODEL", "gemini-4-neon"))
    raw_tier = (os.environ.get("OVERLORD_SERVICE_TIER") or os.environ.get("GEMINI_SERVICE_TIER") or "").strip().lower()
    use_flex = raw_tier == "flex"

    from agent_config import gemini_cache_off_http_options, log_usage_event

    loop = asyncio.get_event_loop()
    def call_gemini(force_standard: bool = False):
        cfg_kwargs = {
            "system_instruction": VERIFICATION_PROMPT,
            "response_mime_type": "application/json",
            "response_schema": response_schema,
            "thinking_config": types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
        }
        cache_http = gemini_cache_off_http_options(verify_model)
        if cache_http is not None:
            cfg_kwargs["http_options"] = cache_http
        active_tier = "standard"
        if use_flex and not force_standard:
            cfg_kwargs["service_tier"] = types.ServiceTier.FLEX
            active_tier = "flex"
        elif raw_tier == "priority" and not force_standard:
            cfg_kwargs["service_tier"] = types.ServiceTier.PRIORITY
            active_tier = "priority"
        response = client.models.generate_content(
            model=verify_model,
            contents=contents,
            config=types.GenerateContentConfig(**cfg_kwargs),
        )
        um = getattr(response, "usage_metadata", None)
        if um is not None:
            log_usage_event(
                "overlord",
                "verify_scene",
                verify_model,
                input_tokens=getattr(um, "prompt_token_count", 0) or 0,
                output_tokens=getattr(um, "candidates_token_count", 0) or 0,
                thoughts_tokens=getattr(um, "thoughts_token_count", 0) or 0,
                total_tokens=getattr(um, "total_token_count", 0) or 0,
                cached_tokens=getattr(um, "cached_content_token_count", 0) or 0,
                service_tier=active_tier,
            )
        return response.text.strip()

    raw_response = None
    try:
        for attempt in range(1, MAX_VERIFY_ATTEMPTS + 1):
            try:
                force_std = use_flex and attempt == MAX_VERIFY_ATTEMPTS
                raw_response = await asyncio.wait_for(
                    loop.run_in_executor(None, lambda fs=force_std: call_gemini(fs)),
                    timeout=VERIFY_TIMEOUT_S + VERIFY_ASYNC_GRACE_S,
                )
                break
            except Exception as e:
                err_desc = f"{type(e).__name__}: {e}" if str(e) else type(e).__name__
                if attempt < MAX_VERIFY_ATTEMPTS and is_transient_error(e):
                    delay = backoff_delay_s(attempt)
                    print(f"[Verification] Transient LLM error ({err_desc}). Retrying in {delay:.1f}s (attempt {attempt}/{MAX_VERIFY_ATTEMPTS})...")
                    await asyncio.sleep(delay)
                    continue
                print(f"[Verification] ⚠️ LLM call failed after {attempt} attempt(s): {err_desc}")
                print("[Verification] ⚠️ This phase was NOT verified by the image checker.")
                return VerificationResult(passed=True, skipped=True, summary=f"Verification skipped (LLM error: {err_desc})")
    finally:
        for im in opened_images:
            try:
                im.close()
            except Exception:
                pass

    # Parse the JSON response
    try:
        data = json.loads(raw_response)
    except (json.JSONDecodeError, ValueError) as e:
        print(f"[Verification] Failed to parse response as JSON: {e}")
        print(f"[Verification] Raw response:\n{raw_response[:500]}")
        return VerificationResult(
            passed=True,
            skipped=True,
            summary="Verification produced unparseable output",
            checks=[],
        )

    checks = data.get("checks", [])
    summary = data.get("summary", "")
    if not checks and not str(summary or "").strip():
        print("[Verification] ⚠️ Vision verifier returned empty response; marking verification skipped.")
        return VerificationResult(
            passed=True,
            skipped=True,
            summary="Verification skipped (empty vision response)",
            checks=[],
        )
    passed = data.get("passed", True)
    checks, passed = filter_checks_for_phase(checks, phase_label, passed)

    result = VerificationResult(
        passed=passed,
        checks=checks,
        summary=summary,
        issues_for_agent=_format_issues_for_agent(
            VerificationResult(passed=passed, checks=checks, summary=summary)
        ),
    )

    # Print the console report
    print(_format_report_for_console(result))

    return result
