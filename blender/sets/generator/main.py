"""Project Overlord v2 — Declarative Blueprint -> Solver -> Compiler Blender Set Generator.

Drop-in replacement for the retired v1 7-phase imperative Python-patching pipeline.
Emits a typed declarative SetBlueprint JSON (1 structured LLM call), solves spatial
constraints deterministically in Python, compiles the Blender scene using `scene_lib.py`,
renders fast EEVEE-Next views for a single staging review checkpoint (opt-out via
`--no-vision-review`), and finalizes via `finalize.py`.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any

_HERE = os.path.dirname(os.path.abspath(__file__))
_WORKSPACE_ROOT = os.path.abspath(os.path.join(_HERE, "..", "..", ".."))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

try:
    from dotenv import load_dotenv

    env_path = os.path.join(_WORKSPACE_ROOT, ".env")
    if os.path.exists(env_path):
        load_dotenv(dotenv_path=env_path)
    else:
        load_dotenv()
except ImportError:
    pass

from blueprint_schema import (  # noqa: E402
    SetBlueprint,
    apply_patches,
    blueprint_json_schema,
    parse_blueprint,
    validate_blueprint_completeness,
)
from catalog_index import CatalogIndex  # noqa: E402
from finalize import finalize_set, get_blender_path  # noqa: E402
from hero_codegen import generate_bespoke_hero_scripts  # noqa: E402
from llm_client import LLMResult, generate_structured_json  # noqa: E402
from location_layouts import (  # noqa: E402
    audit_and_normalize_set_spec,
    format_layout_instructions_for_prompt,
    resolve_location_layout,
)
from ollama_adapter import (  # noqa: E402
    collect_local_ollama_models,
    free_comfyui_vram,
    model_supports_vision,
    prepare_gpu_for_blender,
    prepare_gpu_for_ollama,
    resolve_overlord_model_target,
    resolve_overlord_provider,
)
from pbr_textures import synthesize_set_pbr_textures  # noqa: E402
from previs import MAX_BASE_SET_PROPS, partition_base_set_hero_props  # noqa: E402
from reviewer import audit_render_exposure, review_rendered_set  # noqa: E402
from sim_metrics import (  # noqa: E402
    SessionMetricsTracker,
    _CODE_RE,
    load_overlord_sim_guidance,
    resolve_overlord_models,
)
from solver import SolveResult, SolvedBlueprint, solve_blueprint  # noqa: E402
from validate_archetype_compliance import validate_compliance  # noqa: E402

_BLUEPRINT_SYSTEM_PROMPT = """You are the Architectural Layout & Set Blueprint Designer for Project Overlord v2.
Output a single valid JSON object matching the SetBlueprint schema to stage a clean,
accurate 3D standing set in Blender.

CORE DESIGN RULES:
1. Reference-Grade Architectural & Secondary Dressing Fidelity: Blender renders are used as
   spatial, blocking, and lighting references for a downstream generative image model. Match BOTH
   the SetSpec AND the visible richness of the Reference Image: accurate room dimensions, alcoves,
   doors, windows, architectural features (`fireplace`, `bar_counter`, `builtin_shelving`,
   `booth_banquette`, `partition_wall`, `column`, `platform_stage`), primary furniture silhouettes,
   AND visible secondary dressing from the reference image (framed wall art/diplomas/maps on bare
   walls, bookshelves/credenzas, potted plants in empty corners, curtains or window blinds, practical
   lamps, full-length kitchen islands/counters, and tabletop/credenza accents like books, decanters,
   coffee makers, and clocks). Skip only tiny sub-5cm micro-clutter.
   Set `palette.wall_rgb` / `floor_rgb` faithfully to the reference image's actual material
   richness (e.g., terracotta red brick, dark walnut, warm oak) — never bleach colored/dark
   surfaces to near-white.
2. Semantic Anchors Only (NO blind raw coordinates when an anchor fits):
   - Use `mode: "wall"` (`wall`, `offset_along_m`, `gap_from_wall_m`) for items against walls.
   - Use `mode: "relative_to"` (`target_id`, `relation`, `distance_m`, `facing`) for paired
     furniture (for desks, `facing` is the operator/kneehole side, so the operator chair
     sits `in_front_of` the desk facing `toward_target` and visitor chairs sit `behind`
     the desk facing `toward_target`; for sofas/beds, coffee table sits `in_front_of` sofa).
   - Use `mode: "on_surface"` (`parent_id`, `region`, `offset_xy`) for tabletop/mantel props.
   - Use `mode: "floor"` (`x_m`, `y_m`, `facing`) for freestanding centerpieces.
3. Catalog First, Clean Proxies When Needed:
   - Always pick an exact `asset_id` filename from the Catalog Shortlist for tables,
     chairs, armchairs, sofas, desks, lamps, and cabinets (and pass `target_dims_m`
     [W, D, H] to resize the GLB to match the SetSpec).
   - Emit EXACTLY ONE placement per physical object: NEVER create both a proxy entry
     (`asset_id: null`) and a second `*_asset` / `*_surface` entry for the same item.
   - Only leave `asset_id` null for bespoke props with no catalog category match,
     specifying `proxy_shape` ("box"|"cylinder"), `proxy_dims_m` [W,D,H], and `material_tint`.
4. Alcoves, Wings, & Hull Types:
   - An `alcove` in `room.alcoves` ALREADY cuts an open architectural recess into its
     host wall. Do NOT add a duplicate `archway` opening on the same wall as an alcove.
   - Use `room.wings` for L-shaped or attached secondary rooms (`partition_mode`: `"open"` or `"doorway"`).
   - For outdoor sets use `enclosure_type: "open_air"`, `open_walls`, `parapet_height_m`, and `ceiling_type: "open_sky"`; for aircraft/train cabins use `enclosure_type: "vehicle_tube"`, `ceiling_type: "vaulted_tube"`.
5. Action Zones & Dynamic Props:
   - Include EVERY zone id from the SetSpec in `action_zones`.
   - Bind seated zones to their chair placement via `chair_id` (and `surface_id` if at a desk/table).
   - Mark movable story props with `is_movable_prop: true` and `prop_id`.
   - NEVER emit an empty `placements` array; every `chair_id`, `surface_id`, `parent_id`, and `target_id` referenced anywhere MUST exist in `placements` or `architecture_modules`.
6. Room Coordinate System:
   - Origin `(0, 0, 0)` is floor center. +Y = North, -Y = South, +X = East, -X = West.
   - `offset_along_m` on North/South walls runs along X (`-W/2..+W/2`); on East/West walls along Y (`-D/2..+D/2`)."""


def _load_set_spec(args: argparse.Namespace) -> tuple[str, dict[str, Any], str]:
    """Loads/normalizes SetSpec or constructs one from --prompt / --prompt-file."""
    spec: dict[str, Any] = {}
    if args.set_spec:
        with open(args.set_spec, "r", encoding="utf-8") as f:
            spec = json.load(f)
        if isinstance(spec.get("sets"), list):
            all_sets = [s for s in spec["sets"] if isinstance(s, dict)]
            if args.set_id:
                matched = next((s for s in all_sets if str(s.get("set_id") or "") == args.set_id), None)
                if matched is not None:
                    spec = dict(matched)
            elif not spec.get("set_id") and all_sets:
                spec = dict(all_sets[0])
            spec.pop("sets", None)
            if len(all_sets) > 1:
                print(
                    f"[OverlordV2] Multi-set spec contains {len(all_sets)} sets; "
                    f"building '{spec.get('set_id') or args.set_id}' (pass --set-id <id> to select another)."
                )
        set_id = args.set_id or str(spec.get("set_id") or Path(args.set_spec).stem.replace("_spec", ""))
        spec["set_id"] = set_id
    else:
        prompt_text = args.prompt or ""
        if args.prompt_file and os.path.exists(args.prompt_file):
            with open(args.prompt_file, "r", encoding="utf-8") as f:
                prompt_text = f.read().strip()
        set_id = args.set_id or "custom_set"
        spec = {
            "set_id": set_id,
            "slug": f"INT. {set_id.upper().replace('_', ' ')} - DAY",
            "description": prompt_text or f"3D standing set for {set_id}",
            "dimensions_m": [6.0, 7.0, 3.0],
            "zones": [],
            "hero_props": [],
        }

    if not args.strict_spec:
        spec, norm_notes = audit_and_normalize_set_spec(spec)
        for n in norm_notes:
            print(f"[OverlordV2] Spec normalizer: {n}")

    if args.inflate_to_archetypes and args.archetype:
        # Preserve optional archetype room floor-size inflation when requested
        arch_path = os.path.join(_WORKSPACE_ROOT, "blender", "archetypes_catalog.json")
        if os.path.exists(arch_path):
            try:
                with open(arch_path, "r", encoding="utf-8") as f:
                    arch_data = json.load(f).get("archetypes", {})
                dims = list(spec.get("dimensions_m") or [6.0, 7.0, 3.0])
                for aid in [a.strip() for a in args.archetype.split(",") if a.strip()]:
                    rs = (arch_data.get(aid) or {}).get("room_size_m")
                    if isinstance(rs, list) and len(rs) >= 2:
                        dims[0] = max(float(dims[0]), float(rs[0]))
                        dims[1] = max(float(dims[1]), float(rs[1]))
                spec["dimensions_m"] = dims
            except Exception:
                pass

    desc = str(spec.get("description") or spec.get("slug") or f"Standing set for {set_id}")
    return set_id, spec, desc


def _prepare_prompt_set_spec(set_spec: dict[str, Any]) -> tuple[dict[str, Any], dict[str, int]]:
    """Partitions hero_props via previs MAX_BASE_SET_PROPS for prompt clarity without mutating disk spec."""
    prompt_spec = dict(set_spec)
    prompt_spec.pop("sets", None)
    hero_props = list(set_spec.get("hero_props") or [])
    if not hero_props:
        return prompt_spec, {"kept": 0, "held_omitted": 0, "ephemeral_omitted": 0}
    is_multi_episode = (
        int(set_spec.get("merged_episode_count") or 1) >= 2
        or bool(set_spec.get("series_id"))
        or any(isinstance(hp, dict) and int(hp.get("episode_appearances") or 1) >= 2 for hp in hero_props)
    )
    base_props, held_props, ephemeral_omitted = partition_base_set_hero_props(
        hero_props,
        max_base_props=MAX_BASE_SET_PROPS,
        is_multi_episode=is_multi_episode,
    )
    prompt_spec["hero_props"] = base_props
    stats = {
        "kept": len(base_props),
        "held_omitted": len(held_props),
        "ephemeral_omitted": len(ephemeral_omitted),
    }
    return prompt_spec, stats


def _build_blueprint_user_prompt(
    set_id: str,
    set_spec: dict[str, Any],
    catalog: CatalogIndex,
    *,
    repair_feedback: str = "",
    include_sim_memory: bool = True,
    previs_meta: dict[str, Any] | None = None,
) -> str:
    prompt_spec, prop_stats = _prepare_prompt_set_spec(set_spec)
    if prop_stats["held_omitted"] or prop_stats["ephemeral_omitted"]:
        print(
            f"[OverlordV2] Partitioned hero_props for base set: kept {prop_stats['kept']} "
            f"(omitted {prop_stats['held_omitted']} held, {prop_stats['ephemeral_omitted']} ephemeral)."
        )
    shortlist = catalog.shortlist_for_spec(prompt_spec, max_items=55)
    catalog_table = catalog.format_shortlist_for_prompt(shortlist)

    layout_bp = resolve_location_layout(set_id, str(prompt_spec.get("slug") or ""))
    layout_notes = ""
    if layout_bp:
        layout_notes = format_layout_instructions_for_prompt(layout_bp, spec_zones=prompt_spec.get("zones"))

    sim_guidance = load_overlord_sim_guidance() if include_sim_memory else ""

    parts = [
        f"Design a complete declarative `SetBlueprint` JSON for `set_id`: `{set_id}`.",
        f"\n[SETSPEC JSON]\n{json.dumps(prompt_spec, indent=2)}",
    ]
    if isinstance(previs_meta, dict) and previs_meta:
        previs_summary = {
            k: previs_meta[k]
            for k in ("cinematic_trope", "primary_wall_material", "ceiling_type", "trope_deconstruction")
            if k in previs_meta and previs_meta[k]
        }
        if previs_summary:
            parts.append(f"\n[PREVIS ART DIRECTION]\n{json.dumps(previs_summary, indent=2)}")
    if layout_notes:
        parts.append(f"\n[CANONICAL LAYOUT GUIDANCE]\n{layout_notes}")
    if sim_guidance:
        parts.append(f"\n[SELF-IMPROVEMENT MEMORY GUARDRAILS]\n{sim_guidance}")
    parts.append(f"\n[CATALOG SHORTLIST (prefer these filenames)]\n{catalog_table}")
    if repair_feedback:
        parts.append(f"\n[PREVIOUS ATTEMPT ERRORS — FIX THESE]\n{repair_feedback}")
    return "\n".join(parts)


def _log_solved_summary(solved: SolvedBlueprint, solve_res: SolveResult, *, stage_label: str) -> None:
    """Prints a compact diagnostic dump of all solved room elements, dims, scales, and warnings."""
    print(
        f"\n[Solver][{stage_label}] set='{solved.set_id}' room={solved.dimensions_m} "
        f"ceiling={solved.ceiling_type} alcoves={len(solved.alcoves)} openings={len(solved.openings)} "
        f"arch={len(solved.architecture_modules)} placements={len(solved.placements)} "
        f"zones={len(solved.action_zones)} rugs={len(solved.rugs)} practicals={len(solved.practicals)}"
    )
    for alc in solved.alcoves:
        print(f"  Alcove: {alc.id} | wall={alc.wall} off={alc.offset_along_m}m size={alc.width_m}x{alc.depth_m}x{alc.height_m}m")
    for op in solved.openings:
        wg = " wet_glass" if op.wet_glass else ""
        print(f"  Opening: {op.id} | {op.kind} | wall={op.wall} off={op.offset_along_m}m size={op.width_m}x{op.height_m}m{wg}")
    for mod in solved.architecture_modules:
        print(f"  Arch: {mod.id} | {mod.kind} | wall={mod.wall} loc={mod.location_xyz} dims={mod.dims_m}")
    for p in solved.placements:
        anchor_desc = f"on:{p.surface_parent_id}" if p.surface_parent_id else p.anchor_mode
        print(
            f"  Placement: {p.id} | {p.role} | asset={p.asset_id or 'PROXY'} ({p.resolution_mode}) | "
            f"{anchor_desc} | loc={p.location_xyz} | dims={p.dims_m} | scale={p.scale_xyz} | compass={p.compass_deg}"
        )
    for z in solved.action_zones:
        print(
            f"  Zone: {z.id} | {z.posture} | loc={z.location_xyz} facing={z.facing_deg} | "
            f"chair={z.chair_object} surface={z.surface_object}"
        )
    for rug in solved.rugs:
        print(f"  Rug: {rug.get('id')} | center={rug.get('center_xy')} dims={rug.get('dims_m')}")
    for pl in solved.practicals:
        print(f"  Practical: {pl.id} | {pl.kind} | loc={pl.location_xyz} {pl.color_temp_k}K energy={pl.intensity}")
    for w in solve_res.warnings:
        print(f"[Solver][{stage_label}] WARNING: {w}")


def _log_compile_and_exposure(
    compile_report: dict[str, Any],
    exposure_audit: dict[str, Any],
    *,
    stage_label: str,
) -> None:
    cw = compile_report.get("warnings") or []
    print(
        f"[CompileReport][{stage_label}] engine={compile_report.get('engine')} "
        f"objects={compile_report.get('object_count')} zones={compile_report.get('action_zone_count')} "
        f"warnings={len(cw)}"
    )
    for w in cw:
        print(f"  [CompileWarning] {w}")
    if compile_report.get("zone_visibility"):
        print(f"  zone_visibility: {json.dumps(compile_report['zone_visibility'])}")
    if compile_report.get("focal_visibility"):
        print(f"  focal_visibility: {json.dumps(compile_report['focal_visibility'])}")
    if compile_report.get("conversational_axes"):
        print(f"  conversational_axes: {json.dumps(compile_report['conversational_axes'])}")
    imgs = exposure_audit.get("images") or {}
    img_str = ", ".join(
        f"{name}(luma={m.get('mean_luma')}, dark={m.get('dark_frac')}, bright={m.get('bright_frac')})"
        for name, m in imgs.items()
    )
    print(f"[Exposure][{stage_label}] ok={exposure_audit.get('ok')} | {img_str or 'no previews'}")


def _run_blender_compiler(
    blender_path: str,
    solved_path: str,
    out_blend: str,
    report_path: str,
    *,
    use_cycles: bool = False,
    render_previews_dir: str | None = None,
    verbose: bool = True,
) -> dict[str, Any]:
    compiler_py = os.path.join(_HERE, "compiler.py")
    cmd = [
        blender_path,
        "-b",
        "--factory-startup",
        "--python-exit-code",
        "1",
        "-P",
        compiler_py,
        "--",
        os.path.abspath(solved_path),
        os.path.abspath(out_blend),
        os.path.abspath(report_path),
    ]
    if use_cycles:
        cmd.append("--cycles")
    if render_previews_dir:
        cmd.extend(["--render-previews", os.path.abspath(render_previews_dir)])

    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=180)
    if verbose:
        interesting = ("[Compiler]", "SCENE INTEGRITY", "WARNING", "[LightingState]", "ASSET_FALLBACK", "[AUTO-CORRECTED")
        for ln in (res.stdout or "").splitlines():
            if any(tok in ln for tok in interesting):
                print(f"  [Blender] {ln}")
    if res.returncode != 0:
        raise RuntimeError(
            f"Blender compiler failed (exit {res.returncode}):\n{res.stdout[-1500:]}\n{res.stderr[-1500:]}"
        )
    if os.path.isfile(report_path):
        with open(report_path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"warnings": [], "zone_visibility": {}}


def _render_preview_views(
    blender_path: str,
    blend_path: str,
    session_dir: str,
    *,
    use_cycles: bool = False,
) -> list[str]:
    render_script = os.path.join(_HERE, "render_viewport.py")
    engine_arg = "CYCLES_FAST" if use_cycles else "EEVEE"
    views = [
        ("CAM_master_wide", os.path.join(session_dir, "preview_master_wide.png")),
        ("CAM_master_reverse", os.path.join(session_dir, "preview_master_reverse.png")),
        ("CAM_plan_topdown", os.path.join(session_dir, "preview_plan_topdown.png")),
    ]
    rendered: list[str] = []
    for cam_name, out_png in views:
        cmd = [
            blender_path,
            "-b",
            os.path.abspath(blend_path),
            "--python-exit-code",
            "1",
            "-P",
            render_script,
            "--",
            out_png,
            cam_name,
            engine_arg,
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120)
        if res.returncode != 0 or not os.path.isfile(out_png):
            raise RuntimeError(
                f"Viewport render failed for {cam_name} (exit {res.returncode}):\n{res.stdout[-1000:]}\n{res.stderr[-1000:]}"
            )
        rendered.append(out_png)
    return rendered


def run_pipeline(args: argparse.Namespace) -> str:
    t0 = time.time()
    verbose = not bool(getattr(args, "quiet", False))
    set_id, set_spec, scene_desc = _load_set_spec(args)

    session_dir = os.path.abspath(
        args.session_dir or os.path.join(_HERE, "sessions", f"{set_id}_session")
    )
    if args.clean_session and os.path.isdir(session_dir):
        shutil.rmtree(session_dir)
    os.makedirs(session_dir, exist_ok=True)

    spec_out_path = os.path.join(session_dir, "set_spec.json")
    with open(spec_out_path, "w", encoding="utf-8") as f:
        json.dump(set_spec, f, indent=2)
        f.write("\n")

    eff_provider = resolve_overlord_provider(args.provider)
    planner_target = resolve_overlord_model_target("planner", provider=eff_provider, explicit_model=args.planner_model)
    vision_target = resolve_overlord_model_target("vision", provider=eff_provider, explicit_model=args.vision_model)
    fast_target = resolve_overlord_model_target("fast", provider=eff_provider, explicit_model=args.fast_model)
    local_ollama_models = collect_local_ollama_models([planner_target, vision_target, fast_target])

    if verbose:
        zone_ids = [z.get("id") for z in (set_spec.get("zones") or []) if isinstance(z, dict)]
        print(
            f"[OverlordV2][Stage0] set_id='{set_id}' dims={set_spec.get('dimensions_m')} "
            f"provider={eff_provider} planner={planner_target['model']} vision={vision_target['model']} "
            f"fast={fast_target['model']} engine={'CYCLES' if args.cycles else 'EEVEE'} "
            f"zones={zone_ids} hero_props={len(set_spec.get('hero_props') or [])}"
        )
        print(f"[OverlordV2][Stage0] session_dir={session_dir} output_dir={args.output_dir or 'blender/sets/'}")

    run_session_id = f"{set_id}_session_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}"
    metrics = SessionMetricsTracker(
        set_id,
        _WORKSPACE_ROOT,
        session_id=run_session_id,
        models=resolve_overlord_models(
            provider=eff_provider,
            planner_model=args.planner_model,
            builder_model=args.builder_model,
            vision_model=args.vision_model,
            fast_model=args.fast_model,
        ),
    )

    # Optional reference image generation via previs.py
    ref_images: list[str] = []
    previs_meta: dict[str, Any] = {}
    if args.reference_image and os.path.isfile(args.reference_image):
        ref_images.append(os.path.abspath(args.reference_image))
    elif args.generate_reference:
        try:
            from previs import generate_set_previs

            prepare_gpu_for_ollama(planner_target["model"], local_ollama_models)
            ref_path = os.path.join(session_dir, f"reference_{set_id}.png")
            out_ref_path, raw_previs_meta = generate_set_previs(
                set_spec,
                output_image_path=ref_path,
                provider=planner_target["provider"],
                model_name=planner_target["model"],
                image_provider=args.image_provider or "auto",
            )
            if isinstance(raw_previs_meta, dict):
                previs_meta = raw_previs_meta
            if eff_provider == "ollama":
                free_comfyui_vram(only_if_dirty=False)
            final_ref = out_ref_path or ref_path
            if final_ref and os.path.isfile(final_ref):
                ref_images.append(final_ref)
        except Exception as exc:
            print(f"[OverlordV2] Warning: previs reference generation skipped: {exc}")

    catalog = CatalogIndex.from_file()
    blueprint: SetBlueprint | None = None
    solve_res: SolveResult | None = None
    synth_retries = 0
    total_llm_cost = 0.0
    llm_calls = 0

    # Stage 1: Blueprint Synthesis + Solver
    if args.from_blueprint:
        with open(args.from_blueprint, "r", encoding="utf-8") as f:
            raw_bp = json.load(f)
        blueprint, parse_errs = parse_blueprint(raw_bp, default_set_id=set_id)
        if blueprint is None:
            raise ValueError(f"Invalid --from-blueprint file: {'; '.join(parse_errs)}")
        solve_res = solve_blueprint(blueprint, set_spec=set_spec, catalog=catalog)
        if solve_res.hard_errors or solve_res.solved is None:
            raise RuntimeError(f"Solver failed on --from-blueprint: {'; '.join(solve_res.hard_errors)}")
        metrics.record_phase("blueprint_synthesis", first_pass=True, retries=0, passed=True, skipped=True)
    else:
        repair_feedback = ""
        bp_schema = blueprint_json_schema()
        for attempt in range(3):
            t_attempt = time.time()
            user_prompt = _build_blueprint_user_prompt(
                set_id,
                set_spec,
                catalog,
                repair_feedback=repair_feedback,
                include_sim_memory=not bool(getattr(args, "no_sim_memory", False)),
                previs_meta=previs_meta if eff_provider in ("ollama", "ollama-cloud") else None,
            )
            prepare_gpu_for_ollama(planner_target["model"], local_ollama_models)
            stage1_images = (
                (ref_images or None)
                if (planner_target["provider"] == "gemini" or model_supports_vision(planner_target["model"]))
                else None
            )
            llm_res: LLMResult = generate_structured_json(
                _BLUEPRINT_SYSTEM_PROMPT,
                user_prompt,
                bp_schema,
                provider=planner_target["provider"],
                model=planner_target["model"],
                role="planner",
                images=stage1_images,
                session_id=run_session_id,
            )
            llm_calls += 1
            total_llm_cost += llm_res.cost_usd
            if verbose:
                print(
                    f"[OverlordV2][Stage1] Synthesis attempt {attempt + 1}/3 finished in "
                    f"{time.time() - t_attempt:.2f}s (cost=${llm_res.cost_usd:.4f})"
                )
            candidate, parse_errs = parse_blueprint(llm_res.data, default_set_id=set_id)
            if candidate is None:
                synth_retries += 1
                repair_feedback = "Schema validation errors:\n" + "\n".join(parse_errs)
                if verbose:
                    print(f"[OverlordV2][Stage1] Schema retry ({synth_retries}): {parse_errs}")
                continue
            comp_errs = validate_blueprint_completeness(candidate, set_spec=set_spec)
            if comp_errs:
                synth_retries += 1
                repair_feedback = (
                    "Blueprint completeness/reference errors (emit a fully furnished room with all referenced IDs):\n"
                    + "\n".join(comp_errs)
                )
                if verbose:
                    print(f"[OverlordV2][Stage1] Completeness retry ({synth_retries}): {comp_errs}")
                continue
            cand_solve = solve_blueprint(candidate, set_spec=set_spec, catalog=catalog)
            if cand_solve.hard_errors or cand_solve.solved is None:
                synth_retries += 1
                repair_feedback = "Spatial solver errors:\n" + "\n".join(cand_solve.hard_errors)
                if verbose:
                    print(f"[OverlordV2][Stage1] Solver retry ({synth_retries}): {cand_solve.hard_errors}")
                continue
            blueprint = candidate
            solve_res = cand_solve
            break

        if blueprint is None or solve_res is None or solve_res.solved is None:
            metrics.record_phase("blueprint_synthesis", first_pass=False, retries=synth_retries, passed=False)
            metrics.save(session_dir)
            raise RuntimeError(f"Failed to synthesize valid blueprint for '{set_id}': {repair_feedback}")

        metrics.record_phase("blueprint_synthesis", first_pass=(synth_retries == 0), retries=synth_retries, passed=True)

    for fix in solve_res.auto_fixes:
        print(f"[Solver] Auto-fix: {fix}")
    if verbose:
        _log_solved_summary(solve_res.solved, solve_res, stage_label="Initial Solve")

    bp_path = os.path.join(session_dir, "blueprint.json")
    solved_path = os.path.join(session_dir, "solved_blueprint.json")
    session_blend = os.path.join(session_dir, "session_scene.blend")
    report_path = os.path.join(session_dir, "compile_report.json")

    cg_scripts: dict[str, str] = {}
    if not bool(getattr(args, "no_bespoke_codegen", False)) and not args.from_blueprint:
        prepare_gpu_for_ollama(fast_target["model"], local_ollama_models)
        cg_scripts, cg_cost = generate_bespoke_hero_scripts(
            solve_res.solved,
            set_spec,
            session_dir,
            provider=fast_target["provider"],
            model=fast_target["model"],
            session_id=run_session_id,
        )
        total_llm_cost += cg_cost
        if cg_scripts:
            llm_calls += len(cg_scripts)

    cached_pbr_textures: dict[str, dict[str, str]] = {}
    if not bool(getattr(args, "no_textures", False)):
        cached_pbr_textures = synthesize_set_pbr_textures(
            solve_res.solved,
            set_spec,
            session_dir,
            provider=eff_provider,
            image_provider=args.image_provider or "auto",
            enabled=True,
            local_ollama_models=local_ollama_models,
        )
        if cached_pbr_textures.get("wall"):
            solve_res.solved.palette["wall_textures"] = cached_pbr_textures["wall"]
        if cached_pbr_textures.get("floor"):
            solve_res.solved.palette["floor_textures"] = cached_pbr_textures["floor"]

    def _write_bp_artifacts(bp: SetBlueprint, sr: SolveResult) -> None:
        if cg_scripts and sr.solved is not None:
            for sp in sr.solved.placements:
                if sp.id in cg_scripts and sp.asset_id is None:
                    sp.bespoke_script_path = cg_scripts[sp.id]
        if cached_pbr_textures.get("wall") and not sr.solved.palette.get("wall_textures"):
            sr.solved.palette["wall_textures"] = cached_pbr_textures["wall"]
        if cached_pbr_textures.get("floor") and not sr.solved.palette.get("floor_textures"):
            sr.solved.palette["floor_textures"] = cached_pbr_textures["floor"]
        with open(bp_path, "w", encoding="utf-8") as f:
            json.dump(bp.to_dict(), f, indent=2)
            f.write("\n")
        with open(solved_path, "w", encoding="utf-8") as f:
            json.dump(sr.solved.to_dict(), f, indent=2)
            f.write("\n")

    _write_bp_artifacts(blueprint, solve_res)

    # Evict local Ollama models before Blender GPU compilation/rendering
    prepare_gpu_for_blender(local_ollama_models)

    blender_path = get_blender_path()
    compile_report = _run_blender_compiler(
        blender_path,
        solved_path,
        session_blend,
        report_path,
        use_cycles=args.cycles,
        render_previews_dir=session_dir,
        verbose=verbose,
    )
    rendered_paths = [
        p for p in (compile_report.get("preview_paths") or []) if p and os.path.isfile(p)
    ]
    if not rendered_paths:
        rendered_paths = _render_preview_views(
            blender_path,
            session_blend,
            session_dir,
            use_cycles=args.cycles,
        )
    exposure_audit = audit_render_exposure(rendered_paths)
    if verbose:
        _log_compile_and_exposure(compile_report, exposure_audit, stage_label="Initial Build")
    if not exposure_audit["ok"]:
        print(f"[Reviewer] Exposure warnings: {exposure_audit['issues']}")

    # Stage 2: Single Staging Review Checkpoint (unless --no-vision-review)
    rev_count = 0
    if args.no_vision_review:
        metrics.record_phase("staging_review", first_pass=True, retries=0, passed=True, skipped=True)
    else:
        max_revs = max(0, int(args.max_revisions))
        passed_review = False
        while True:
            t_rev = time.time()
            prepare_gpu_for_ollama(vision_target["model"], local_ollama_models)
            verdict, rev_res = review_rendered_set(
                set_spec,
                blueprint,
                rendered_paths,
                compile_report,
                provider=vision_target["provider"],
                model=vision_target["model"],
                session_id=run_session_id,
            )
            if rev_res is not None:
                llm_calls += 1
                total_llm_cost += rev_res.cost_usd
            if verbose:
                v_status = verdict.get("status", "PASS")
                print(
                    f"\n[Reviewer][Stage2] VLM verdict={v_status} in {time.time() - t_rev:.2f}s | "
                    f"issues={len(verdict.get('issues') or [])} patches={len(verdict.get('patches') or [])} | "
                    f"summary={verdict.get('summary', '')}"
                )
                for iss in verdict.get("issues") or []:
                    print(f"  [Reviewer Issue] {iss}")
                for pi, raw_p in enumerate(verdict.get("patches") or [], 1):
                    print(f"  [Reviewer RawPatch {pi}] {json.dumps(raw_p)}")

            if (rev_res and rev_res.skipped) or verdict.get("status", "PASS").upper() == "PASS":
                passed_review = True
                break
            if rev_count >= max_revs or not verdict.get("patches"):
                print(f"[Reviewer] Reached max revisions ({max_revs}); proceeding with best layout.")
                passed_review = True
                break

            rev_count += 1
            print(f"[Reviewer] Applying {len(verdict['patches'])} patch(es) (revision {rev_count}/{max_revs}): {verdict.get('summary', '')}")
            patched_bp, patch_notes = apply_patches(blueprint, verdict["patches"], set_spec=set_spec, catalog=catalog)
            for pn in patch_notes:
                print(f"[Reviewer]   {pn}")
            patched_solve = solve_blueprint(patched_bp, set_spec=set_spec, catalog=catalog)
            if patched_solve.solved is None:
                print(f"[Reviewer] Patch rejected by solver ({patched_solve.hard_errors}); keeping prior layout.")
                passed_review = True
                break

            blueprint = patched_bp
            solve_res = patched_solve
            if verbose:
                _log_solved_summary(solve_res.solved, solve_res, stage_label=f"Revision {rev_count}")
            _write_bp_artifacts(blueprint, solve_res)
            prepare_gpu_for_blender(local_ollama_models)
            compile_report = _run_blender_compiler(
                blender_path,
                solved_path,
                session_blend,
                report_path,
                use_cycles=args.cycles,
                render_previews_dir=session_dir,
                verbose=verbose,
            )
            rendered_paths = [
                p for p in (compile_report.get("preview_paths") or []) if p and os.path.isfile(p)
            ]
            if not rendered_paths:
                rendered_paths = _render_preview_views(
                    blender_path,
                    session_blend,
                    session_dir,
                    use_cycles=args.cycles,
                )
            exposure_audit = audit_render_exposure(rendered_paths)
            if verbose:
                _log_compile_and_exposure(compile_report, exposure_audit, stage_label=f"Revision {rev_count}")
            if not exposure_audit["ok"]:
                print(f"[Reviewer] Exposure warnings: {exposure_audit['issues']}")

        metrics.record_phase(
            "staging_review",
            first_pass=(rev_count == 0),
            retries=rev_count,
            passed=passed_review,
            skipped=bool(rev_res and rev_res.skipped),
        )

    # Stage 3: Finalize into output_dir (or canonical blender/sets/)
    target_archetypes = (
        [a.strip() for a in args.archetype.split(",") if a.strip()]
        if args.archetype
        else [str(a).strip() for a in (set_spec.get("compatible_archetypes") or []) if str(a).strip()]
    )
    final_json_path = finalize_set(
        set_id,
        session_dir,
        scene_desc,
        target_archetypes=target_archetypes or None,
        render_coverage_sheet=args.render_coverage_sheet,
        output_dir=args.output_dir,
        provider=fast_target["provider"],
        model_name=fast_target["model"],
        local_ollama_models=local_ollama_models,
        render_engine="CYCLES" if args.cycles else "EEVEE",
        skip_llm_metadata=bool(args.offline_metadata),
    )

    archetype_compliance: dict[str, Any] | None = None
    manifest_path = os.path.join(_WORKSPACE_ROOT, "blender", "archetype_manifest.json")
    if target_archetypes and os.path.isfile(final_json_path) and os.path.isfile(manifest_path):
        try:
            comp_res = validate_compliance(
                final_json_path,
                manifest_path,
                target_archetypes,
                explicit_dimensions=bool(set_spec.get("explicit_dimensions")),
            )
            archetype_compliance = {
                "passed": bool(comp_res.get("passed", True)),
                "issues": list(comp_res.get("issues") or []),
            }
            if verbose:
                print(
                    f"[OverlordV2][Stage3] Archetype compliance ({target_archetypes}): "
                    f"passed={archetype_compliance['passed']} issues={archetype_compliance['issues']}"
                )
            elif not archetype_compliance["passed"]:
                print(f"[OverlordV2] Archetype compliance warnings for '{set_id}': {archetype_compliance['issues']}")
        except Exception as exc:
            print(f"[OverlordV2] Warning: archetype compliance check skipped: {exc}")

    metrics.passed = True
    for w_text in list(compile_report.get("warnings") or []) + list(solve_res.warnings or []):
        for m in _CODE_RE.finditer(str(w_text)):
            code = m.group(1)
            metrics.warning_counts[code] = metrics.warning_counts.get(code, 0) + 1
    m_dict = metrics.to_dict()
    m_dict["llm_calls"] = llm_calls
    m_dict["est_cost_usd"] = round(total_llm_cost, 6)
    m_dict["auto_fixes"] = list(solve_res.auto_fixes)
    m_dict["compile_warnings"] = list(compile_report.get("warnings") or [])
    if archetype_compliance is not None:
        m_dict["archetype_compliance"] = archetype_compliance
    m_dict["completed_at"] = datetime.now(timezone.utc).isoformat()
    m_dict["duration_s"] = round(time.time() - t0, 2)
    with open(os.path.join(session_dir, "session_metrics.json"), "w", encoding="utf-8") as mf:
        json.dump(m_dict, mf, indent=2)
        mf.write("\n")

    print(f"[OverlordV2] Completed '{set_id}' in {m_dict['duration_s']}s ({llm_calls} LLM calls, ${m_dict['est_cost_usd']:.4f}) -> {final_json_path}")
    return final_json_path


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Project Overlord v2 Declarative Blender Set Generator")
    parser.add_argument("--set-id", help="Unique identifier for the set (e.g. executive_office)")
    parser.add_argument("--reference-image", help="Path to initial reference image")
    parser.add_argument("--generate-reference", action="store_true", help="Generate previs reference image before blueprint synthesis")
    parser.add_argument("--image-provider", choices=["auto", "gemini", "comfyui"], default=None, help="Previs image provider")
    parser.add_argument("--archetype", help="Comma-separated archetype IDs to target")

    group = parser.add_mutually_exclusive_group(required=False)
    group.add_argument("--prompt", help="Text description of what the 3D scene should contain")
    group.add_argument("--prompt-file", help="Path to a text file containing the scene description")
    group.add_argument("--set-spec", help="Path to a JSON set-spec file")

    parser.add_argument("--from-blueprint", help="Skip LLM synthesis and compile an existing SetBlueprint JSON file")
    parser.add_argument("--auto-complete", "--auto", action="store_true", help="Run non-interactively through finalization (default in v2)")
    parser.add_argument("--strict-spec", action="store_true", help="Bypass auto-normalization of set_spec against location_layouts")
    parser.add_argument("--inflate-to-archetypes", action="store_true", help="Expand SetSpec dimensions_m up to archetype minimums")
    parser.add_argument("--clean-session", action="store_true", help="Purge stale files in session directory before starting")
    parser.add_argument("--render-coverage-sheet", action="store_true", help="Render 6-panel 3x2 coverage contact sheet during finalization")
    parser.add_argument("--output-dir", help="Optional directory to export finalized .blend/.json (defaults to blender/sets/)")
    parser.add_argument("--session-dir", help="Optional override for session working directory")
    parser.add_argument("--provider", choices=["auto", "gemini", "ollama", "ollama-cloud"], default=None, help="Model provider")
    parser.add_argument("--thinking-model", "--planner-model", dest="planner_model", default=None, help="Blueprint planner model override")
    parser.add_argument("--model", "--builder-model", dest="builder_model", default=None, help="Accepted for CLI compatibility")
    parser.add_argument("--vision-model", default=None, help="Staging review vision model override")
    parser.add_argument("--fast-model", default=None, help="Fast utility model override (finalize metadata)")
    parser.add_argument("--no-vision-review", action="store_true", help="Skip the VLM staging review checkpoint (pure deterministic 1-call build)")
    parser.add_argument("--no-textures", action="store_true", help="Disable default AI PBR diffuse/normal/roughness synthesis")
    parser.add_argument("--no-bespoke-codegen", action="store_true", help="Disable sandboxed Python bmesh/scene_lib hero-prop codegen")
    parser.add_argument("--no-sim-memory", action="store_true", help="Skip injecting active sim_memory.json rules into blueprint synthesis")
    parser.add_argument("--offline-metadata", action="store_true", help="Skip LLM cinematic metadata generation during finalization")
    parser.add_argument("--cycles", action="store_true", help="Use Cycles GPU renderer instead of default EEVEE-Next")
    parser.add_argument("--max-revisions", type=int, default=2, help="Max VLM patch revision cycles (default: 2)")
    parser.add_argument("--quiet", action="store_true", help="Reduce verbose solver, compiler, and review debug logging")
    return parser


def main() -> None:
    parser = build_arg_parser()
    args = parser.parse_args()
    if not (args.set_spec or args.prompt or args.prompt_file or args.from_blueprint or args.set_id):
        parser.error("Provide --set-spec, --prompt, --prompt-file, --from-blueprint, or --set-id.")
    run_pipeline(args)


if __name__ == "__main__":
    main()
