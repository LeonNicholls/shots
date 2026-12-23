"""Phase B State Updater Agent: Tier 3 extraction + transactional continuity-gated commit."""

from __future__ import annotations

import copy
import json
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..fountain.parser import _parse_slugline, parse_fountain
from ..runtime.router import ModelRouter, ModelTier, PromptPacket
from ..runtime.store import ProjectStore
from ..state.kg_ops import StoryKG
from ..state.schemas import KGEdge, WorldState, normalize_character_status, normalize_kg_family
from .schemas import BeatCard

logger = logging.getLogger("feature_writer.state_updater")

if TYPE_CHECKING:
    from ..verify.continuity_audit import ContinuityAuditReport, ContinuityAuditor


def _coerce_entity_map(raw: Any, id_keys: tuple[str, ...], prefix: str) -> dict[str, dict[str, Any]]:
    """Coerce an LLM dict-or-list collection of entity patches into {id: patch_dict}."""
    if isinstance(raw, dict):
        return {str(k): dict(v) for k, v in raw.items() if isinstance(v, dict)}
    if isinstance(raw, list):
        out: dict[str, dict[str, Any]] = {}
        for idx, item in enumerate(raw, start=1):
            if not isinstance(item, dict):
                continue
            eid = ""
            for k in id_keys:
                val = str(item.get(k) or "").strip()
                if val:
                    eid = val
                    break
            if not eid:
                eid = f"{prefix}_{idx}"
            out[eid] = dict(item)
        return out
    return {}


def _normalize_state_diff(diff: dict[str, Any], scene_id: str) -> dict[str, Any]:
    """Normalize LLM-returned StateDiff (list/dict shapes, status/family enums, edge keys)."""
    chars = _coerce_entity_map(diff.get("characters"), ("char_id", "id", "name"), "CHAR")
    for patch in chars.values():
        if "status" in patch and patch["status"] is not None:
            patch["status"] = normalize_character_status(str(patch["status"]))

    locs = _coerce_entity_map(diff.get("locations"), ("loc_id", "id", "canonical_name", "name"), "LOC")
    props = _coerce_entity_map(diff.get("props"), ("prop_id", "id", "name"), "PROP")
    facts = _coerce_entity_map(diff.get("facts"), ("fact_id", "id"), "FACT")

    kg_edges: list[dict[str, Any]] = []
    raw_edges = diff.get("kg_edges")
    if isinstance(raw_edges, list):
        for raw_edge in raw_edges:
            if not isinstance(raw_edge, dict):
                continue
            src = str(raw_edge.get("source_id") or raw_edge.get("source") or "").strip()
            tgt = str(raw_edge.get("target_id") or raw_edge.get("target") or "").strip()
            rel = str(raw_edge.get("relation") or "").strip()
            if not (src and tgt and rel):
                continue
            kg_edges.append(
                {
                    **raw_edge,
                    "source_id": src,
                    "target_id": tgt,
                    "family": normalize_kg_family(raw_edge.get("family")),
                    "relation": rel,
                    "scene_id": str(raw_edge.get("scene_id") or scene_id),
                }
            )

    return {
        "characters": chars,
        "locations": locs,
        "props": props,
        "facts": facts,
        "kg_edges": kg_edges,
    }


def _deterministic_fallback_state_diff(beat_card: BeatCard, world_state: WorldState) -> dict[str, Any]:
    """Build a minimal location-tracking StateDiff when LLM JSON extraction fails."""
    chars_diff: dict[str, Any] = {}
    parsed = _parse_slugline(beat_card.slugline or "", notes=[])
    resolved_lid = (
        world_state.entities.resolve_location(parsed.location)
        if (parsed and parsed.location)
        else None
    )
    if resolved_lid:
        for cid in beat_card.participating_chars:
            ch = world_state.entities.characters.get(cid)
            if ch is not None and ch.presence == "on_camera" and ch.status != "dead":
                chars_diff[cid] = {
                    "status": ch.status,
                    "current_location_id": resolved_lid,
                }
    return {
        "characters": chars_diff,
        "locations": {},
        "props": {},
        "facts": {},
        "kg_edges": [],
    }


class StateUpdaterAgent:
    """Extracts typed StateDiffs on Tier 3 and commits to Layer 1 only after continuity pass."""

    def __init__(self, router: ModelRouter, *, fallback_router: ModelRouter | None = None) -> None:
        self.router = router
        self.fallback_router = fallback_router

    def extract_state_diff(
        self,
        scene_id: str,
        scene_fountain: str,
        beat_card: BeatCard,
        world_state: WorldState,
    ) -> dict[str, Any]:
        canonical_chars = {
            cid: f"{ch.name} ({ch.presence}, status={ch.status})"
            for cid, ch in sorted(world_state.entities.characters.items())
        }
        locs = world_state.entities.locations
        canonical_locs = {
            lid: loc.canonical_name
            for lid, loc in sorted(locs.items())
            if loc.description.strip() or loc.canonical_name != lid
        } or {lid: loc.canonical_name for lid, loc in sorted(locs.items())}

        pkt = PromptPacket(
            stable_prefix=(
                "SYSTEM: Extract deterministic typed StateDiff from a screenplay scene.\n"
                "- `characters`, `locations`, `props`, and `facts` MUST be JSON objects keyed by canonical ID "
                "(e.g. {\"MARA\": {\"status\": \"alive\", \"current_location_id\": \"LOC_01\"}}), NEVER arrays.\n"
                "- Always reuse existing IDs from Known Characters and Known Locations; NEVER invent new LOC_* IDs for sub-areas of an existing location.\n"
                "- NEVER repurpose an existing character ID for a different person or an unnamed victim/corpse (create a distinct ID like VICTIM_01 if needed, or omit background mentions).\n"
                "- For `props`, link `owner_char_id` (from Known Characters) and `location_id` (from Known Locations) and include a concise, location-agnostic physical `nss_prompt` describing the object itself (never mention specific rooms or 'not physically present').\n"
                "- Character `status` MUST be one of: alive | dead | missing | incapacitated.\n"
                "- `kg_edges` MUST be a JSON array of {source_id, target_id, family, relation} where `family` is "
                "one of: Event-Role | Social | Inter-Event | Spatiotemporal | Object-related | Semantic.\n"
                "Return JSON: {\"characters\": {...}, \"locations\": {...}, \"props\": {...}, \"facts\": {...}, \"kg_edges\": [...]}."
            ),
            dynamic_suffix=(
                f"Scene ID: {scene_id}\n"
                f"Known Characters: {json.dumps(canonical_chars)}\n"
                f"Known Locations: {json.dumps(canonical_locs)}\n"
                f"Expected Mutations: {beat_card.expected_state_mutations}\n"
                f"Scene Fountain:\n{scene_fountain}"
            ),
            purpose="state_diff",
            tier=ModelTier.FAST.value,
            response_json=True,
            temperature=0.0,
            metadata={"scene_id": scene_id},
        )
        try:
            resp = self.router.call(pkt)
        except ValueError as exc:
            fb_router = self.fallback_router or self.router
            fast_sig = (self.router.provider.name, self.router.tier_models.get(ModelTier.FAST.value))
            wh_sig = (fb_router.provider.name, fb_router.tier_models.get(ModelTier.WORKHORSE.value))
            if wh_sig != fast_sig:
                logger.warning(
                    "[state_diff] %s failed on FAST (%s/%s): %s; escalating to WORKHORSE (%s/%s)",
                    scene_id,
                    fast_sig[0],
                    fast_sig[1],
                    exc,
                    wh_sig[0],
                    wh_sig[1],
                )
                try:
                    resp = fb_router.call(
                        PromptPacket(
                            stable_prefix=pkt.stable_prefix,
                            dynamic_suffix=pkt.dynamic_suffix,
                            purpose=pkt.purpose,
                            tier=ModelTier.WORKHORSE.value,
                            response_json=pkt.response_json,
                            temperature=0.1,
                            max_output_tokens=pkt.max_output_tokens,
                            metadata=pkt.metadata,
                        )
                    )
                except ValueError as fb_exc:
                    logger.warning(
                        "[state_diff] %s failed on WORKHORSE escalation (%s); using deterministic fallback.",
                        scene_id,
                        fb_exc,
                    )
                    return _deterministic_fallback_state_diff(beat_card, world_state)
            else:
                logger.warning("[state_diff] %s failed (%s); using deterministic fallback.", scene_id, exc)
                return _deterministic_fallback_state_diff(beat_card, world_state)
        return dict(resp.raw_json or {})

    def commit_transactional_diff(
        self,
        project_dir: Path,
        store: ProjectStore,
        run_id: str,
        scene_id: str,
        scene_fountain: str,
        diff: dict[str, Any],
        world_state: WorldState,
        story_kg: StoryKG,
        auditor: "ContinuityAuditor",
        *,
        use_llm_audit: bool = False,
        beat_card: BeatCard | None = None,
        spine: dict[str, Any] | None = None,
    ) -> tuple[bool, "ContinuityAuditReport", str | None]:
        """Apply diff on deep copies, run ConStory audit, and commit only if passed."""
        cand_ws = copy.deepcopy(world_state)
        cand_kg = copy.deepcopy(story_kg)

        previously_not_dead = {
            cid for cid, ch in cand_ws.entities.characters.items() if ch.status != "dead"
        }
        pre_existing_ids = set(cand_ws.entities.characters.keys())

        normalized_diff = _normalize_state_diff(diff, scene_id)
        cand_ws.entities.apply_diff(scene_id, normalized_diff)
        for edge_dict in normalized_diff["kg_edges"]:
            cand_kg.add_edge(KGEdge.from_dict(edge_dict))
        cand_kg.normalize_before_merge(cand_ws.entities)

        existing_death_sources = {
            cand_ws.entities.resolve_alias(e.source_id)
            for e in cand_kg.edges
            if e.relation in {"died", "killed", "dies_in"}
        }
        for cid, ch in cand_ws.entities.characters.items():
            if (
                ch.status == "dead"
                and (cid in previously_not_dead or cid not in pre_existing_ids)
                and cid not in existing_death_sources
            ):
                cand_kg.add_edge(
                    KGEdge(
                        source_id=cid,
                        target_id=scene_id,
                        family="Event-Role",
                        relation="dies_in",
                        scene_id=scene_id,
                    )
                )

        full_path = project_dir / "script" / "full_script.fountain"
        full_doc = (
            parse_fountain(full_path.read_text(encoding="utf-8"), source_path=str(full_path))
            if full_path.exists()
            else parse_fountain(scene_fountain)
        )
        scene_id_to_index: dict[str, int] = {}
        scenes_dir = project_dir / "script" / "scenes"
        if full_path.exists() and scenes_dir.exists():
            running_idx = 0
            for s_file in sorted(scenes_dir.glob("*.fountain")):
                s_doc = parse_fountain(s_file.read_text(encoding="utf-8"), source_path=str(s_file))
                headed_count = sum(1 for s in s_doc.scenes if s.slugline is not None)
                if headed_count > 0:
                    scene_id_to_index[s_file.stem] = running_idx + headed_count
                    running_idx += headed_count

        report = auditor.audit_scene(
            scene_id=scene_id,
            scene_fountain=scene_fountain,
            world_state=cand_ws,
            story_kg=cand_kg,
            full_doc=full_doc,
            use_llm=use_llm_audit,
            scene_id_to_index=scene_id_to_index or None,
            beat_card=beat_card,
            spine=spine,
        )
        if not report.passed:
            return False, report, None

        # Persist validated copies and commit atomically
        world_state.entities = cand_ws.entities
        world_state.obligations = cand_ws.obligations
        story_kg.edges = cand_kg.edges

        world_state.save(project_dir)
        (project_dir / "state" / "story_kg.json").write_text(
            json.dumps(story_kg.to_dict(), indent=2) + "\n", encoding="utf-8"
        )
        commit_sha = store.commit_step(
            run_id=run_id,
            step_id=f"scene_{scene_id}",
            phase="phase_b_draft",
            message=f"Draft and verify {scene_id}",
            payload={"scene_id": scene_id, "diff_keys": list(diff.keys())},
        )
        return True, report, commit_sha
