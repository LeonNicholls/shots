"""Phase 2 Fast Loop: MUSE 3-Scope Intra-Script Revision & Git/DAG Backtracking."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..engine.actor_sandbox import CharacterActorSandbox
from ..engine.schemas import BeatCard, ImprovTranscript
from ..engine.writer_agent import (
    ScreenplayWriterAgent,
    _strip_markdown_fences,
    normalize_scene_fountain,
)
from ..runtime.router import ModelRouter, ModelTier, PromptPacket
from ..runtime.store import ProjectStore
from ..state.kg_ops import CausalPlotDAG
from ..state.schemas import WorldState
from ..verify.continuity_audit import ContinuityDefect


class FastRevisionEngine:
    """Escalates scene defects minimally across Scope 1 (line), Scope 2 (sandbox), Scope 3 (Git+DAG)."""

    def __init__(
        self,
        router: ModelRouter,
        store: ProjectStore,
        sandbox: CharacterActorSandbox,
        writer: ScreenplayWriterAgent,
    ) -> None:
        self.router = router
        self.store = store
        self.sandbox = sandbox
        self.writer = writer

    @staticmethod
    def select_scope(defects: list[ContinuityDefect]) -> int:
        errors = [d for d in defects if d.severity == "error"]
        if errors:
            return max(1, min(3, max(d.recommended_scope for d in errors)))
        if defects:
            return max(1, min(3, max(d.recommended_scope for d in defects)))
        return 1

    def revise_scope_1_line_polish(
        self,
        scene_id: str,
        scene_fountain: str,
        defects: list[ContinuityDefect],
        stable_prefix: str,
        *,
        target_band: tuple[float, float] | None = None,
        preserve_slugline: str = "",
        world_state: WorldState | None = None,
        continuity_context: list[tuple[str, str]] | None = None,
        total_page_pressure: str = "",
    ) -> str:
        """Scope 1: Surgical in-place line polish citing exact defects, partner/neighbor context, and quoted text."""
        defect_lines = "\n".join(
            f"- [{d.category}/{d.code}] {d.message}" + (f" (quoted: {d.quoted_text!r})" if d.quoted_text else "")
            for d in defects
        )
        band_note = (
            f"Keep final scene length strictly within {target_band[0]:.2f}-{target_band[1]:.2f} pages "
            "(12pt Courier).\n"
            if target_band is not None
            else ""
        )
        pressure_note = f"{total_page_pressure.strip()}\n" if total_page_pressure.strip() else ""
        slug_note = f"PRESERVE EXACT SLUGLINE: {preserve_slugline}\n" if preserve_slugline else ""
        ctx_entries = [
            (str(label).strip(), str(excerpt).strip())
            for label, excerpt in (continuity_context or [])
            if str(label).strip() and str(excerpt).strip()
        ]
        ctx_block = ""
        if ctx_entries:
            rendered_ctx = "\n\n".join(f"--- {label} ---\n{excerpt}" for label, excerpt in ctx_entries)
            ctx_block = (
                "READ-ONLY CONTINUITY CONTEXT (DO NOT REWRITE THESE SCENES; ALIGN FACTS, TIMESTAMPS, TALLIES, RULES, AND SETUP/PAYOFFS WITH THEM):\n"
                f"{rendered_ctx}\n\n"
            )
        resp = self.router.call(
            PromptPacket(
                stable_prefix=stable_prefix,
                dynamic_suffix=(
                    f"SCOPE 1 LINE POLISH for {scene_id}.\n"
                    f"{slug_note}"
                    f"{band_note}"
                    f"{pressure_note}"
                    "- Preserve every character's distinct voice_fingerprint, canonical rule_ledger mechanics, and exact forensic clock timestamps.\n"
                    "- SCENE-BOUNDARY DISCIPLINE: NEVER duplicate a physical action, reveal, prop destruction, or transmission that already occurs in PREVIOUS SCENE or NEXT SCENE, and NEVER pull a climax beat out of NEXT SCENE unless this scene's defect explicitly instructs moving it.\n"
                    "- Return ONLY valid Fountain scene text (no commentary, no markdown fences).\n"
                    f"Fix ONLY these defects in place:\n{defect_lines}\n\n"
                    f"{ctx_block}"
                    f"ORIGINAL SCENE:\n{scene_fountain}"
                ),
                purpose="line_polish",
                tier=ModelTier.WORKHORSE.value,
                temperature=0.4,
                max_output_tokens=6144,
                thinking_budget=1024,
                metadata={
                    "scene_id": scene_id,
                    "defects": [d.code for d in defects],
                    "original_scene": scene_fountain,
                    "context_labels": [label for label, _ in ctx_entries],
                },
            )
        )
        cleaned = _strip_markdown_fences(resp.text).rstrip() + "\n"
        if world_state is not None:
            cleaned = normalize_scene_fountain(cleaned, world_state)
        return cleaned

    def revise_scope_2_sandbox_reblock(
        self,
        beat_card: BeatCard,
        defects: list[ContinuityDefect],
        world_state: WorldState,
        stable_prefix: str,
        *,
        project_dir: Path | None = None,
    ) -> tuple[ImprovTranscript, str]:
        """Scope 2: Re-run Character-Actor sandbox with added negative constraints and re-draft."""
        constraints = [
            f"AVOID [{d.category}/{d.code}]: {d.message}" for d in defects
        ]
        transcript = self.sandbox.improvise_scene(
            beat_card,
            world_state,
            extra_constraints=constraints,
        )
        fountain = self.writer.draft_scene(
            beat_card,
            transcript,
            world_state,
            stable_prefix,
            extra_constraints=constraints,
            project_dir=project_dir,
        )
        return transcript, fountain

    def revise_scope_3_git_dag_backtrack(
        self,
        run_id: str,
        parent_commit_sha: str,
        culprit_event_id: str,
        patch_summary: str,
        dag: CausalPlotDAG,
        *,
        backup_branch: str | None = None,
    ) -> dict[str, Any]:
        """Scope 3: Roll Git back to parent sequence, patch CausalPlotDAG, return affected scenes."""
        rb = self.store.rollback_to_commit(parent_commit_sha, run_id=run_id, backup_branch=backup_branch)
        if culprit_event_id not in dag.nodes:
            raise KeyError(f"Unknown event_id in CausalPlotDAG: {culprit_event_id}")
        dag.nodes[culprit_event_id].summary = patch_summary
        dag_path = self.store.project_dir / "state" / "plot_dag.json"
        dag_path.write_text(json.dumps(dag.to_dict(), indent=2) + "\n", encoding="utf-8")
        affected = dag.downstream_affected_scenes(culprit_event_id)
        return {
            "rollback": rb,
            "patched_event_id": culprit_event_id,
            "affected_scenes": affected,
        }
