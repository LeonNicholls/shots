"""ConStory-Bench 5-Category Continuity Auditor (timeline, character, factual, world, style)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ..engine.schemas import BeatCard
from ..engine.writer_agent import detect_somatic_cliches
from ..fountain.ast_types import DialogueBlock, FountainDocument
from ..fountain.paginator import paginate_document
from ..fountain.parser import parse_fountain
from ..runtime.router import ModelRouter, ModelTier, PromptPacket
from ..state.kg_ops import StoryKG
from ..state.schemas import WorldState
from .exhibit_ledger import audit_honorific_address_consistency, audit_text_exhibit_claims
from .line_producer import normalize_location_key
from .voice_subtext_probe import lint_scene_dialogue_craft

CONSTORY_CATEGORIES = ("timeline", "character", "factual", "world", "style")


@dataclass
class ContinuityDefect:
    scene_id: str
    category: str
    code: str
    severity: str
    recommended_scope: int
    message: str
    quoted_text: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "scene_id": self.scene_id,
            "category": self.category,
            "code": self.code,
            "severity": self.severity,
            "recommended_scope": self.recommended_scope,
            "message": self.message,
            "quoted_text": self.quoted_text,
        }


@dataclass
class ContinuityAuditReport:
    passed: bool
    scene_id: str
    defects: list[ContinuityDefect] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "scene_id": self.scene_id,
            "defects": [d.to_dict() for d in self.defects],
        }


class ContinuityAuditor:
    """Audits scenes across the 5 ConStory-Bench contradiction categories."""

    def __init__(self, router: ModelRouter | None = None) -> None:
        self.router = router

    def audit_scene(
        self,
        scene_id: str,
        scene_fountain: str,
        world_state: WorldState,
        story_kg: StoryKG,
        full_doc: FountainDocument | None = None,
        *,
        use_llm: bool = False,
        scene_id_to_index: dict[str, int] | None = None,
        beat_card: BeatCard | None = None,
        spine: dict[str, Any] | None = None,
    ) -> ContinuityAuditReport:
        defects: list[ContinuityDefect] = []
        scene_doc = parse_fountain(scene_fountain)

        # 1. Character & Factual deterministic checks via StoryKG (always inspect candidate scene_doc too)
        seen_kg_issues: set[tuple[str, str]] = set()
        docs_to_check = [scene_doc] if full_doc is None else [scene_doc, full_doc]
        for target_doc in docs_to_check:
            idx_map = (
                {scene_id: scene_doc.scenes[-1].scene_index}
                if target_doc is scene_doc and scene_doc.scenes
                else (None if target_doc is scene_doc else scene_id_to_index)
            )
            for issue in story_kg.audit_deterministic_contradictions(
                world_state.entities, doc=target_doc, scene_id_to_index=idx_map
            ):
                iss_sid = str(issue.get("scene_id") or scene_id)
                if target_doc is scene_doc:
                    iss_sid = scene_id
                key = (str(issue["code"]), iss_sid)
                if key in seen_kg_issues:
                    continue
                seen_kg_issues.add(key)
                if iss_sid == scene_id or full_doc is not None:
                    defects.append(
                        ContinuityDefect(
                            scene_id=iss_sid,
                            category=str(issue.get("category") or "character"),
                            code=str(issue["code"]),
                            severity="error",
                            recommended_scope=3,
                            message=str(issue["message"]),
                        )
                    )

        # 2. Factual: destroyed prop referenced in scene prose
        for pid, prop in world_state.entities.props.items():
            if prop.state.lower() == "destroyed":
                pat = re.compile(rf"\b{re.escape(prop.name)}\b", re.IGNORECASE)
                m = pat.search(scene_fountain)
                if m:
                    defects.append(
                        ContinuityDefect(
                            scene_id=scene_id,
                            category="factual",
                            code="CONT_DESTROYED_PROP_USED",
                            severity="error",
                            recommended_scope=2,
                            message=f"Destroyed prop '{prop.name}' ({pid}) appears intact in {scene_id}.",
                            quoted_text=m.group(0),
                        )
                    )

        # 2b. Voice-only characters must carry an off-screen cue extension
        if scene_doc.scenes:
            for sc in scene_doc.scenes:
                for el in sc.elements:
                    if isinstance(el, DialogueBlock):
                        resolved_cid = world_state.entities.resolve_alias(el.character)
                        ch_rec = world_state.entities.characters.get(resolved_cid)
                        if ch_rec is not None and ch_rec.presence in {"voice_only", "voiceover"}:
                            if not (el.extension or "").strip():
                                defects.append(
                                    ContinuityDefect(
                                        scene_id=scene_id,
                                        category="character",
                                        code="CONT_VOICE_ONLY_ON_CAMERA",
                                        severity="error",
                                        recommended_scope=1,
                                        message=f"Voice-only character '{el.character}' lacks an (O.S.) or (V.O.) extension.",
                                        quoted_text=el.character_raw,
                                    )
                                )

        # 2c. Script Coordinator canonical exhibit & proper-noun sheet check
        if spine is not None:
            for ex_iss in audit_text_exhibit_claims(scene_fountain, spine, scene_id=scene_id):
                defects.append(
                    ContinuityDefect(
                        scene_id=scene_id,
                        category="factual",
                        code=ex_iss.code,
                        severity=ex_iss.severity,
                        recommended_scope=1,
                        message=ex_iss.message,
                        quoted_text=ex_iss.quoted_text,
                    )
                )
        for h_iss in audit_honorific_address_consistency(
            {scene_id: scene_fountain}, list(world_state.entities.characters.values())
        ):
            defects.append(
                ContinuityDefect(
                    scene_id=scene_id,
                    category="character",
                    code=h_iss.code,
                    severity="warn",
                    recommended_scope=1,
                    message=h_iss.message,
                    quoted_text=h_iss.quoted_text,
                )
            )

        # 3. World: unknown location if EntityLedger.locations is populated
        if world_state.entities.locations and scene_doc.scenes:
            sc = next((s for s in scene_doc.scenes if s.slugline is not None), None)
            if sc and sc.slugline and sc.slugline.location:
                loc_key = normalize_location_key(sc.slugline.location)
                known_keys = {
                    normalize_location_key(loc.canonical_name)
                    for loc in world_state.entities.locations.values()
                }
                for loc in world_state.entities.locations.values():
                    known_keys.update(normalize_location_key(a) for a in loc.aliases)
                if loc_key not in known_keys:
                    defects.append(
                        ContinuityDefect(
                            scene_id=scene_id,
                            category="world",
                            code="CONT_UNREGISTERED_LOCATION",
                            severity="warn",
                            recommended_scope=2,
                            message=f"Location '{loc_key}' in {scene_id} is absent from locked world rules.",
                            quoted_text=sc.slugline.raw,
                        )
                    )

        # 4. Style: somatic clichés and dense action paragraphs
        cliches = detect_somatic_cliches(scene_fountain)
        for hit in cliches:
            defects.append(
                ContinuityDefect(
                    scene_id=scene_id,
                    category="style",
                    code="CONT_SOMATIC_CLICHE",
                    severity="error",
                    recommended_scope=1,
                    message=f"Somatic emotion cliche '{hit}' detected; convey through dramatic behavior instead.",
                    quoted_text=hit,
                )
            )

        pag = paginate_document(scene_doc)
        if pag.dense_action_count > 0:
            defects.append(
                ContinuityDefect(
                    scene_id=scene_id,
                    category="style",
                    code="CONT_DENSE_ACTION",
                    severity="warn",
                    recommended_scope=1,
                    message=f"{pag.dense_action_count} action paragraph(s) exceed 4 Courier lines.",
                )
            )

        p_chars = list(beat_card.participating_chars) if beat_card is not None and beat_card.participating_chars else None
        for issue in lint_scene_dialogue_craft(scene_doc, scene_id=scene_id, participating_chars=p_chars):
            defects.append(
                ContinuityDefect(
                    scene_id=scene_id,
                    category="style",
                    code=str(issue["code"]),
                    severity=str(issue.get("severity") or "warn"),
                    recommended_scope=int(issue.get("recommended_scope") or 1),
                    message=str(issue.get("message") or "Dialogue craft defect"),
                    quoted_text=str(issue.get("quoted_text") or ""),
                )
            )

        # 5. Optional Tier 3 semantic ConStory check across all 5 categories
        if use_llm and self.router is not None:
            facts_summary = "\n".join(f"- {f.fact_id}: {f.summary}" for f in world_state.entities.facts.values())
            resp = self.router.call(
                PromptPacket(
                    stable_prefix=(
                        "SYSTEM: ConStory-Bench 5-category continuity auditor "
                        "(timeline, character, factual, world, style). Return JSON: {defects: [...]}."
                    ),
                    dynamic_suffix=(
                        f"Scene ID: {scene_id}\nEstablished Facts:\n{facts_summary}\n"
                        f"Scene Text:\n{scene_fountain}"
                    ),
                    purpose="continuity_audit",
                    tier=ModelTier.FAST.value,
                    response_json=True,
                    temperature=0.0,
                    metadata={"scene_id": scene_id},
                )
            )
            for item in ((resp.raw_json or {}).get("defects") or []):
                cat = str(item.get("category") or "factual")
                if cat not in CONSTORY_CATEGORIES:
                    cat = "factual"
                defects.append(
                    ContinuityDefect(
                        scene_id=scene_id,
                        category=cat,
                        code=str(item.get("code") or "CONT_LLM_FLAG"),
                        severity=str(item.get("severity") or "error"),
                        recommended_scope=int(item.get("recommended_scope") or 2),
                        message=str(item.get("message") or "Continuity violation"),
                        quoted_text=str(item.get("quoted_text") or ""),
                    )
                )

        passed = not any(d.severity == "error" for d in defects)
        return ContinuityAuditReport(passed=passed, scene_id=scene_id, defects=defects)
