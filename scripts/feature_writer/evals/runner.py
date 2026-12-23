"""Deterministic golden eval runner (zero LLM calls)."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..fountain.paginator import paginate_document
from ..fountain.parser import parse_fountain
from ..state.schemas import BudgetCharter
from ..verify.line_producer import analyze_producibility
from ..verify.physics_linter import lint_screenplay_physics
from .manifest_schema import GoldenManifest

logger = logging.getLogger("feature_writer.evals")


def run_golden_eval(
    manifest_path: str | Path,
    repo_root: str | Path | None = None,
    out_dir: str | Path | None = None,
    catalog_path: str | Path | None = None,
) -> dict[str, Any]:
    """Evaluate all Fountain entries in a GoldenManifest using Phase 1 deterministic analyzers."""
    m_path = Path(manifest_path).resolve()
    root = Path(repo_root).resolve() if repo_root else m_path.parents[3]
    manifest = GoldenManifest.load(m_path)
    cat_path = Path(catalog_path).resolve() if catalog_path else (root / "blender" / "standing_sets_catalog.json")

    total_entries = len(manifest.entries)
    results: list[dict[str, Any]] = []
    for idx, entry in enumerate(manifest.entries, start=1):
        logger.info("[eval %d/%d] Evaluating %s (%s / %s)...", idx, total_entries, entry.script_id, entry.genre, entry.budget_tier)
        script_path = Path(entry.path)
        if not script_path.is_absolute():
            script_path = root / script_path
        text = script_path.read_text(encoding="utf-8")
        doc = parse_fountain(text, source_path=str(script_path))
        pag = paginate_document(doc)
        charter = BudgetCharter.for_preset(genre=entry.genre, tier=entry.budget_tier)
        phys = lint_screenplay_physics(doc, pagination=pag, charter=charter)
        lp = analyze_producibility(
            doc,
            pagination=pag,
            charter=charter,
            standing_sets_catalog_path=cat_path if cat_path.exists() else None,
        )

        runtime_err = (
            round(phys.empirical_runtime_min - entry.known_runtime_min, 1)
            if entry.known_runtime_min is not None
            else None
        )
        results.append(
            {
                "script_id": entry.script_id,
                "genre": entry.genre,
                "budget_tier": entry.budget_tier,
                "human_tier": entry.human_tier,
                "known_runtime_min": entry.known_runtime_min,
                "runtime_error_min": runtime_err,
                "characters_detected": len(doc.all_characters()),
                "physics": phys.to_dict(),
                "line_producer": {
                    "producible": lp.producible,
                    "unique_locations": lp.unique_locations,
                    "total_shoot_days": lp.total_shoot_days,
                    "night_scene_count": lp.night_scene_count,
                    "ext_scene_count": lp.ext_scene_count,
                    "turnaround_warning_count": len(lp.turnaround_warnings),
                    "standing_set_coverage": lp.standing_set_coverage,
                    "issues": lp.issues,
                },
            }
        )

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "manifest": str(m_path),
        "entry_count": len(results),
        "results": results,
    }

    if out_dir is not None:
        od = Path(out_dir)
        od.mkdir(parents=True, exist_ok=True)
        (od / "eval_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        md_lines = [
            "# Feature Writer Golden Evaluation Report",
            "",
            "| Script | Genre | Pages | Scenes | Follows Runtime (min) | Known (min) | Unique Locs | Shoot Days | Flashbacks |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for r in results:
            ph = r["physics"]
            lp_r = r["line_producer"]
            known = str(r["known_runtime_min"]) if r["known_runtime_min"] is not None else "-"
            md_lines.append(
                f"| {r['script_id']} | {r['genre']} | {ph['total_pages']} | {ph['total_scenes']} | "
                f"{ph['empirical_runtime_min']} | {known} | {lp_r['unique_locations']} | "
                f"{lp_r['total_shoot_days']} | {ph['flashback_count']} |"
            )
        (od / "eval_report.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    return report
