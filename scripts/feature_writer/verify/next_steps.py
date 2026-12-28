"""Deterministic end-of-run readiness & next-steps summary (zero LLM cost)."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def _display_path(raw: str | Path) -> str:
    """Return a clean POSIX path relative to cwd when possible."""
    p = Path(raw)
    try:
        return p.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return p.as_posix()


def _extract_issue_codes(report: dict[str, Any] | None, *, errors_only: bool = False) -> list[str]:
    if not isinstance(report, dict):
        return []
    codes: list[str] = []
    for item in report.get("issues") or []:
        if not isinstance(item, dict):
            continue
        if errors_only and str(item.get("severity") or "").lower() != "error":
            continue
        code = str(item.get("code") or "").strip()
        if code and code not in codes:
            codes.append(code)
    return codes


def _resolve_revise_command(
    proj_display: str,
    *,
    revise_model: str | None,
    drafting_family: str | None,
    coverage_judges: list[str],
) -> str:
    parts = [
        "python3 -m scripts.feature_writer.cli revise",
        proj_display,
    ]
    if revise_model:
        parts.extend(["--model", revise_model])
    if drafting_family:
        parts.extend(["--drafting-family", drafting_family])
    parts.append("--run-coverage")
    if coverage_judges:
        parts.extend(["--coverage-judges", ",".join(coverage_judges)])
    parts.append("--re-export")
    return " ".join(parts)


def build_next_steps_summary(
    *,
    project_dir: str | Path,
    physics: dict[str, Any] | None = None,
    breakdown: dict[str, Any] | None = None,
    voice_probe: dict[str, Any] | None = None,
    season_audit: dict[str, Any] | None = None,
    coverage_panel: dict[str, Any] | None = None,
    set_specs: list[dict[str, Any]] | None = None,
    set_spec_count: int | None = None,
    is_limited_series: bool = False,
    routing: dict[str, Any] | None = None,
    drafting_family: str | None = None,
    coverage_judges: list[str] | None = None,
    revise_model: str | None = None,
    exports: dict[str, Any] | None = None,
    project_slug: str | None = None,
    catalog_path: str = "blender/standing_sets_catalog.json",
) -> dict[str, Any]:
    """Compute a deterministic readiness verdict and copy-pastable next commands."""
    proj_path = Path(project_dir)
    proj_display = _display_path(proj_path)
    slug = (project_slug or proj_path.name).strip() or proj_path.name

    # --- Extract structured gate metrics ---
    phys = physics if isinstance(physics, dict) else {}
    physics_passed = phys.get("passed") if "passed" in phys else None
    total_scenes = phys.get("total_scenes")
    total_pages = phys.get("total_pages")
    empirical_runtime_min = phys.get("empirical_runtime_min")
    physics_issue_codes = _extract_issue_codes(phys)

    brk = breakdown if isinstance(breakdown, dict) else {}
    producible = brk.get("producible") if "producible" in brk else None
    on_camera_cast_count = brk.get("on_camera_cast_count")
    unique_locations = brk.get("unique_locations")
    breakdown_error_codes = _extract_issue_codes(brk, errors_only=True)

    sa = season_audit if isinstance(season_audit, dict) else None
    season_audit_passed = sa.get("passed") if sa and "passed" in sa else None
    season_audit_errors = 0
    season_audit_warnings = 0
    if sa is not None:
        sa_findings = sa.get("findings") or []
        for f in sa_findings:
            if not isinstance(f, dict):
                continue
            sev = str(f.get("severity") or "").lower()
            if sev == "error":
                season_audit_errors += 1
            elif sev:
                season_audit_warnings += 1
        if season_audit_passed is False and season_audit_errors == 0 and sa_findings:
            season_audit_errors = len(sa_findings)

    vp = voice_probe if isinstance(voice_probe, dict) else {}
    sv = vp.get("speaker_verification") if isinstance(vp.get("speaker_verification"), dict) else {}
    voice_confused_pairs = list(sv.get("confused_pairs") or [])
    voice_differentiability = sv.get("voice_differentiability")

    cov = coverage_panel if isinstance(coverage_panel, dict) else None
    coverage_passed = cov.get("passed") if cov and "passed" in cov else None
    coverage_consensus = cov.get("consensus_verdict") if cov else None
    coverage_verdicts: dict[str, str] = {}
    if cov is not None:
        for memo in cov.get("memos") or []:
            if not isinstance(memo, dict):
                continue
            key = str(memo.get("model") or memo.get("judge_family") or "").strip()
            verdict = str(memo.get("verdict") or "").strip()
            if key and verdict:
                coverage_verdicts[key] = verdict

    set_cov = brk.get("standing_set_coverage") if isinstance(brk.get("standing_set_coverage"), dict) else {}
    matched_set_tiers = dict(set_cov.get("matched_set_tiers") or {})
    unmatched_locations = list(set_cov.get("unmatched_locations_needing_overlord") or [])
    legacy_sets = list(set_cov.get("legacy_sets_needing_upgrade") or [])
    early_overlord_sets = list(set_cov.get("early_overlord_sets_needing_refinalize") or [])

    if set_specs is not None:
        eff_set_spec_count = len(set_specs)
    elif set_spec_count is not None:
        eff_set_spec_count = int(set_spec_count)
    else:
        eff_set_spec_count = len(unmatched_locations) + len(legacy_sets)

    set_spec_names: list[str] = []
    if set_specs:
        for sp in set_specs:
            if not isinstance(sp, dict):
                continue
            label = str(sp.get("set_id") or sp.get("loc_id") or sp.get("canonical_name") or "").strip()
            if label and label not in set_spec_names:
                set_spec_names.append(label)

    # --- Determine blockers and 3-tier readiness ---
    blockers: list[str] = []
    if physics_passed is False:
        detail = ", ".join(physics_issue_codes) if physics_issue_codes else "see verification.physics.issues"
        blockers.append(f"verify-physics failed ({detail})")
    if producible is False:
        parts: list[str] = []
        if breakdown_error_codes:
            parts.append(", ".join(breakdown_error_codes))
        if on_camera_cast_count is not None:
            parts.append(f"on_camera_cast={on_camera_cast_count}")
        detail = "; ".join(parts) if parts else "see verification.breakdown.issues"
        blockers.append(f"breakdown not producible ({detail})")
    if season_audit_passed is False:
        blockers.append(f"audit-season failed ({season_audit_errors} error finding(s))")
    if voice_confused_pairs:
        blockers.append(f"probe-voice flagged {len(voice_confused_pairs)} confused speaker pair(s)")

    reasons: list[str] = []
    if blockers:
        readiness = "needs_revision"
        revise_recommendation = "recommended"
        reasons.extend(blockers)
        if coverage_passed is False and coverage_consensus:
            reasons.append(f"coverage-panel consensus is {coverage_consensus}")
    elif coverage_passed is False:
        readiness = "optional_polish"
        revise_recommendation = "optional"
        passing_bits: list[str] = []
        if physics_passed is True:
            passing_bits.append(f"verify-physics passed ({total_scenes} scenes)" if total_scenes is not None else "verify-physics passed")
        if producible is True:
            passing_bits.append(f"breakdown producible ({on_camera_cast_count} on-camera cast)" if on_camera_cast_count is not None else "breakdown producible")
        if season_audit_passed is True:
            passing_bits.append("audit-season passed (0 errors)")
        prefix = ", ".join(passing_bits) + "; " if passing_bits else ""
        reasons.append(
            f"{prefix}only coverage-panel consensus is below target ({coverage_consensus or 'below threshold'}), so revise is optional."
        )
    else:
        readiness = "ready_for_production"
        revise_recommendation = "skip"
        passing_bits = []
        if physics_passed is True:
            passing_bits.append(f"verify-physics passed ({total_scenes} scenes)" if total_scenes is not None else "verify-physics passed")
        if producible is True:
            passing_bits.append(f"breakdown producible ({on_camera_cast_count} on-camera cast)" if on_camera_cast_count is not None else "breakdown producible")
        if season_audit_passed is True:
            passing_bits.append("audit-season passed (0 errors)")
        if coverage_passed is True:
            passing_bits.append(f"coverage-panel passed ({coverage_consensus})")
        reasons.append(", ".join(passing_bits) if passing_bits else "No hard-gate blockers reported.")

    # --- Standing sets / Overlord decision ---
    set_generation_needed = bool(eff_set_spec_count > 0 or unmatched_locations or legacy_sets)
    if not set_generation_needed:
        tier_pairs = []
        for info in matched_set_tiers.values():
            if not isinstance(info, dict):
                continue
            sid = str(info.get("set_id") or "").strip()
            tier = str(info.get("readiness_tier") or "catalog").strip()
            if sid:
                tier_pairs.append(f"{sid} ({tier})")
        tier_pairs = sorted(set(tier_pairs))
        if tier_pairs:
            early_note = ""
            if early_overlord_sets:
                early_names = ", ".join(str(x) for x in early_overlord_sets)
                early_note = f" Optional $0 upgrade: re-finalize early_overlord set(s) ({early_names}) with finalize.py --re-finalize."
            set_generation_note = (
                f"Skip Overlord set generation and sync-set-ids: overlord_set_specs.json is empty and all "
                f"{len(tier_pairs)} standing set(s) are ready in {catalog_path}: {', '.join(tier_pairs)}.{early_note}"
            )
        else:
            set_generation_note = (
                "Skip Overlord set generation and sync-set-ids: overlord_set_specs.json is empty."
            )
    else:
        targets = set_spec_names or unmatched_locations or legacy_sets
        target_str = f" ({', '.join(str(t) for t in targets)})" if targets else ""
        set_generation_note = (
            f"Run Overlord set generation for {max(eff_set_spec_count, len(targets))} set(s){target_str}, "
            "then run sync-set-ids before Director."
        )

    # --- Resolve exact CLI routing flags for copy-pastable commands ---
    rt = routing if isinstance(routing, dict) else {}
    rt_cov = rt.get("coverage") if isinstance(rt.get("coverage"), dict) else {}

    eff_drafting_family = (
        (drafting_family or "").strip()
        or str((cov or {}).get("drafting_family") or "").strip()
        or str(rt_cov.get("drafting_family") or "").strip()
        or None
    )

    eff_judges: list[str] = []
    if coverage_judges:
        eff_judges = [j.strip() for j in coverage_judges if j and j.strip()]
    if not eff_judges:
        for j in rt_cov.get("judges") or []:
            if isinstance(j, dict) and j.get("spec"):
                eff_judges.append(str(j["spec"]).strip())
    if not eff_judges and cov is not None:
        for memo in cov.get("memos") or []:
            if not isinstance(memo, dict):
                continue
            fam = str(memo.get("judge_family") or "").strip()
            mdl = str(memo.get("model") or "").strip()
            if mdl and ":" in mdl:
                eff_judges.append(mdl)
            elif fam and mdl:
                prov = fam.split(":", 1)[0]
                eff_judges.append(f"{prov}:{mdl}")
            elif fam:
                eff_judges.append(fam)

    def _routing_spec(role: str) -> str | None:
        node = rt.get(role)
        if isinstance(node, dict):
            spec = str(node.get("spec") or "").strip()
            if spec and spec != "(disabled)":
                return spec
        return None

    eff_revise_model = (
        (revise_model or "").strip()
        or _routing_spec("plan")
        or _routing_spec("showrunner")
        or _routing_spec("draft")
        or None
    )

    revise_cmd = _resolve_revise_command(
        proj_display,
        revise_model=eff_revise_model,
        drafting_family=eff_drafting_family,
        coverage_judges=eff_judges,
    )

    # --- Ordered copy-pastable commands ---
    recommended_commands: list[dict[str, Any]] = []
    if revise_recommendation == "recommended":
        recommended_commands.append(
            {
                "step": "revise",
                "optional": False,
                "reason": "Address blocking hard-gate failures before production handoff.",
                "command": revise_cmd,
            }
        )

    if set_generation_needed:
        recommended_commands.append(
            {
                "step": "generate_sets",
                "optional": False,
                "reason": "Build or upgrade missing/legacy standing sets in Blender.",
                "command": (
                    f"./blender/sets/generator/.venv/bin/python blender/sets/generator/main.py "
                    f"--set-spec {proj_display}/exports/overlord_set_specs.json --auto-complete"
                ),
            }
        )
        recommended_commands.append(
            {
                "step": "sync_set_ids",
                "optional": False,
                "reason": "Write finalized Overlord set IDs back into entities.json, NSS exports, and manifest.",
                "command": (
                    f"python3 -m scripts.feature_writer.cli sync-set-ids {proj_display} "
                    f"--set-spec {proj_display}/exports/overlord_set_specs.json"
                ),
            }
        )

    exp = exports if isinstance(exports, dict) else {}
    ep_nss_list = exp.get("episode_nss") if isinstance(exp.get("episode_nss"), list) else []
    ep01_nss = (
        _display_path(ep_nss_list[0])
        if ep_nss_list
        else f"{proj_display}/exports/episodes/ep01.nss.md"
    )

    if is_limited_series:
        recommended_commands.append(
            {
                "step": "table_read",
                "optional": True,
                "reason": "Optional audio table read of Episode 1 before Director.",
                "command": f"python3 -m scripts.feature_writer.cli table-read {proj_display} --episode 1 --tts",
            }
        )
        recommended_commands.append(
            {
                "step": "director_shotlist",
                "optional": False,
                "reason": "Start Shots Director Stage 1 on Episode 1 (locks shared series vault).",
                "command": (
                    f"npx tsx src/cli.ts director shotlist -i {ep01_nss} "
                    f"--movie-id {slug}_ep01 --provider gemini"
                ),
            }
        )
    else:
        recommended_commands.append(
            {
                "step": "table_read",
                "optional": True,
                "reason": "Optional audio table read before Director.",
                "command": f"python3 -m scripts.feature_writer.cli table-read {proj_display} --tts",
            }
        )
        scene01_nss = f"{proj_display}/exports/scene_001.nss.md"
        recommended_commands.append(
            {
                "step": "export_nss",
                "optional": False,
                "reason": "Export scene 1 to NSS v0.2 before Director shotlist.",
                "command": (
                    f"python3 -m scripts.feature_writer.cli export-nss {proj_display} "
                    f"--scene 1 -o {scene01_nss} --catalog {catalog_path}"
                ),
            }
        )
        recommended_commands.append(
            {
                "step": "director_shotlist",
                "optional": False,
                "reason": "Start Shots Director Stage 1 on scene 1.",
                "command": (
                    f"npx tsx src/cli.ts director shotlist -i {scene01_nss} "
                    f"--movie-id {slug}_s001 --provider gemini"
                ),
            }
        )

    if revise_recommendation == "optional":
        recommended_commands.append(
            {
                "step": "revise",
                "optional": True,
                "reason": f"Optional polish pass to lift coverage-panel consensus above {coverage_consensus or 'current verdict'}.",
                "command": revise_cmd,
            }
        )

    return {
        "readiness": readiness,
        "revise_recommendation": revise_recommendation,
        "reasons": reasons,
        "revise_command": revise_cmd,
        "set_generation_needed": set_generation_needed,
        "set_generation_note": set_generation_note,
        "gates": {
            "physics_passed": physics_passed,
            "total_scenes": total_scenes,
            "total_pages": total_pages,
            "empirical_runtime_min": empirical_runtime_min,
            "physics_issue_codes": physics_issue_codes,
            "producible": producible,
            "on_camera_cast_count": on_camera_cast_count,
            "unique_locations": unique_locations,
            "breakdown_error_codes": breakdown_error_codes,
            "season_audit_passed": season_audit_passed,
            "season_audit_errors": season_audit_errors,
            "season_audit_warnings": season_audit_warnings,
            "voice_confused_pairs": voice_confused_pairs,
            "voice_differentiability": voice_differentiability,
            "coverage_passed": coverage_passed,
            "coverage_consensus": coverage_consensus,
            "coverage_verdicts": coverage_verdicts,
            "sets_needing_overlord": eff_set_spec_count,
            "matched_set_tiers": matched_set_tiers,
            "unmatched_locations": unmatched_locations,
            "legacy_sets": legacy_sets,
            "early_overlord_sets": early_overlord_sets,
        },
        "recommended_commands": recommended_commands,
    }


def format_next_steps_log(summary: dict[str, Any]) -> str:
    """Format a compact multi-line human-readable Next Steps summary for stderr logs."""
    gates = summary.get("gates") if isinstance(summary.get("gates"), dict) else {}
    gate_parts: list[str] = []
    if gates.get("physics_passed") is not None:
        sc = gates.get("total_scenes")
        suffix = f", {sc} scenes" if sc is not None else ""
        gate_parts.append(f"verify-physics={gates['physics_passed']}{suffix}")
    if gates.get("producible") is not None:
        cast = gates.get("on_camera_cast_count")
        suffix = f", {cast} on-camera cast" if cast is not None else ""
        gate_parts.append(f"breakdown.producible={gates['producible']}{suffix}")
    if gates.get("season_audit_passed") is not None:
        errs = gates.get("season_audit_errors", 0)
        gate_parts.append(f"audit-season={gates['season_audit_passed']} ({errs} errors)")
    if gates.get("coverage_consensus"):
        verdicts = gates.get("coverage_verdicts") or {}
        if verdicts:
            v_str = ", ".join(f"{k}={v}" for k, v in verdicts.items())
            gate_parts.append(f"coverage={gates['coverage_consensus']} [{v_str}]")
        else:
            gate_parts.append(f"coverage={gates['coverage_consensus']}")

    lines = [
        f"=== NEXT STEPS ({summary.get('readiness', 'unknown')}) ===",
    ]
    if gate_parts:
        lines.append("Gates: " + " | ".join(gate_parts))
    reasons = summary.get("reasons") or []
    rec = summary.get("revise_recommendation", "skip")
    lines.append(f"Revise: {rec.upper()} — {' '.join(str(r) for r in reasons)}")
    if summary.get("set_generation_note"):
        lines.append(f"Sets: {summary['set_generation_note']}")
    cmds = summary.get("recommended_commands") or []
    if cmds:
        lines.append("Suggested commands:")
        for idx, item in enumerate(cmds, start=1):
            opt = " (optional)" if item.get("optional") else ""
            lines.append(f"  {idx}. [{item.get('step', 'cmd')}]{opt}: {item.get('command', '')}")
    return "\n".join(lines)
