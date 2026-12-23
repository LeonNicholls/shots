"""Causal Plot DAG (acyclic cycle-breaking) & STAGE-style Story Knowledge Graph."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import re
from typing import Any

from ..fountain.ast_types import DialogueBlock, FountainDocument
from .schemas import CausalEdge, EntityLedger, KGEdge, OpenObligationsLedger, PlotEventNode

_POSTHUMOUS_VOICE_EXT_RE = re.compile(
    r"\b(?:V\.?\s*O\.?|VOICE\s*OVER|TAPE|RECORDING|CASSETTE|VOICEMAIL|RADIO|PHONE|INTERCOM|SPEAKERPHONE)\b",
    re.IGNORECASE,
)
_OFF_SCREEN_EXT_RE = re.compile(
    r"\b(?:O\.?\s*S\.?|O\.?\s*C\.?|V\.?\s*O\.?|OFF[-\s]?SCREEN|VOICE\s*OVER|RADIO|PHONE|INTERCOM|TAPE|RECORDING|CASSETTE|SPEAKERPHONE)\b",
    re.IGNORECASE,
)


@dataclass
class CausalPlotDAG:
    """Directed Acyclic Graph of plot events with greedy cycle-breaking."""

    nodes: dict[str, PlotEventNode] = field(default_factory=dict)
    edges: list[CausalEdge] = field(default_factory=list)

    def add_node(self, node: PlotEventNode) -> None:
        self.nodes[node.event_id] = node

    def add_edge(self, edge: CausalEdge) -> None:
        edge.validate()
        self.edges.append(edge)

    def _adj(self) -> dict[str, list[CausalEdge]]:
        adj: dict[str, list[CausalEdge]] = {nid: [] for nid in self.nodes}
        for e in self.edges:
            adj.setdefault(e.source_event_id, []).append(e)
            adj.setdefault(e.target_event_id, [])
        return adj

    def find_cycles(self) -> list[list[CausalEdge]]:
        """Return simple cycles found via DFS back-edge detection."""
        adj = self._adj()
        color: dict[str, int] = {nid: 0 for nid in adj}  # 0=unvisited, 1=visiting, 2=done
        parent_edge: dict[str, CausalEdge | None] = {}
        cycles: list[list[CausalEdge]] = []

        def _dfs(u: str) -> None:
            color[u] = 1
            for edge in adj.get(u, []):
                v = edge.target_event_id
                if color.get(v, 0) == 1:
                    cyc = [edge]
                    cur = u
                    while cur != v and parent_edge.get(cur) is not None:
                        pe = parent_edge[cur]
                        assert pe is not None
                        cyc.append(pe)
                        cur = pe.source_event_id
                    cycles.append(list(reversed(cyc)))
                elif color.get(v, 0) == 0:
                    parent_edge[v] = edge
                    _dfs(v)
            color[u] = 2

        for nid in sorted(adj):
            if color[nid] == 0:
                parent_edge[nid] = None
                _dfs(nid)
        return cycles

    def enforce_acyclic(self) -> list[CausalEdge]:
        """Break cycles greedily by removing the lowest-confidence edge in each cycle."""
        removed: list[CausalEdge] = []
        while True:
            cycles = self.find_cycles()
            if not cycles:
                break
            cyc = cycles[0]
            weakest = min(cyc, key=lambda e: (e.confidence, e.source_event_id, e.target_event_id))
            self.edges.remove(weakest)
            removed.append(weakest)
        return removed

    def topological_order(self) -> list[str]:
        """Return topological node order; raises ValueError if cyclic."""
        indeg: dict[str, int] = {nid: 0 for nid in self.nodes}
        adj: dict[str, list[str]] = {nid: [] for nid in self.nodes}
        for e in self.edges:
            indeg.setdefault(e.source_event_id, 0)
            indeg[e.target_event_id] = indeg.get(e.target_event_id, 0) + 1
            adj.setdefault(e.source_event_id, []).append(e.target_event_id)

        q = deque(sorted(nid for nid, deg in indeg.items() if deg == 0))
        order: list[str] = []
        while q:
            u = q.popleft()
            order.append(u)
            for v in sorted(adj.get(u, [])):
                indeg[v] -= 1
                if indeg[v] == 0:
                    q.append(v)

        if len(order) != len(indeg):
            raise ValueError("CausalPlotDAG contains a cycle; run enforce_acyclic() first")
        return order

    def downstream_affected_scenes(self, event_id: str) -> list[str]:
        """Return unique scene IDs reachable downstream from event_id (in order)."""
        adj: dict[str, list[str]] = {}
        for e in self.edges:
            adj.setdefault(e.source_event_id, []).append(e.target_event_id)

        visited: set[str] = set()
        q = deque([event_id])
        scenes: list[str] = []
        seen_scenes: set[str] = set()
        while q:
            u = q.popleft()
            if u in visited:
                continue
            visited.add(u)
            node = self.nodes.get(u)
            if node and node.scene_id and node.scene_id not in seen_scenes:
                seen_scenes.add(node.scene_id)
                scenes.append(node.scene_id)
            for v in adj.get(u, []):
                if v not in visited:
                    q.append(v)
        return scenes

    def to_dict(self) -> dict[str, Any]:
        return {
            "nodes": {k: v.to_dict() for k, v in self.nodes.items()},
            "edges": [e.to_dict() for e in self.edges],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CausalPlotDAG":
        return cls(
            nodes={k: PlotEventNode.from_dict(v) for k, v in (data.get("nodes") or {}).items()},
            edges=[CausalEdge.from_dict(e) for e in (data.get("edges") or [])],
        )


@dataclass
class StoryKG:
    """Movie-level Knowledge Graph with normalize-before-merge and deterministic audits."""

    edges: list[KGEdge] = field(default_factory=list)

    def add_edge(self, edge: KGEdge) -> None:
        edge.validate()
        self.edges.append(edge)

    def normalize_before_merge(self, ledger: EntityLedger) -> int:
        """Canonicalize aliases across all edges and deduplicate identical relations."""
        seen: set[tuple[str, str, str, str, str]] = set()
        merged: list[KGEdge] = []
        dropped = 0
        for edge in self.edges:
            src = ledger.resolve_alias(edge.source_id)
            dst = ledger.resolve_alias(edge.target_id)
            key = (src, dst, edge.family, edge.relation, edge.scene_id)
            if key in seen:
                dropped += 1
                continue
            seen.add(key)
            merged.append(
                KGEdge(
                    source_id=src,
                    target_id=dst,
                    family=edge.family,
                    relation=edge.relation,
                    scene_id=edge.scene_id,
                    attributes=dict(edge.attributes),
                )
            )
        self.edges = merged
        return dropped

    def audit_deterministic_contradictions(
        self,
        ledger: EntityLedger,
        obligations: OpenObligationsLedger | None = None,
        doc: FountainDocument | None = None,
        *,
        scene_id_to_index: dict[str, int] | None = None,
    ) -> list[dict[str, Any]]:
        """Detect deterministic continuity bugs (dead character speaking/acting, unclosed Chekhovs)."""
        issues: list[dict[str, Any]] = []

        # Track scene order of death events from KG edges (Event-Role/Inter-Event 'died_in' or ledger status)
        death_scene_idx: dict[str, int] = {}
        if doc is not None:
            scene_idx_map = {s.scene_id: s.scene_index for s in doc.scenes}
            for s in doc.scenes:
                if s.slugline and s.slugline.scene_number:
                    scene_idx_map.setdefault(s.slugline.scene_number, s.scene_index)
            if scene_id_to_index:
                scene_idx_map.update(scene_id_to_index)
            for e in self.edges:
                if e.relation in {"died", "killed", "dies_in"} and e.scene_id in scene_idx_map:
                    cid = ledger.resolve_alias(e.source_id)
                    death_scene_idx[cid] = min(death_scene_idx.get(cid, 10**9), scene_idx_map[e.scene_id])

            for scene in doc.scenes:
                is_flashback = bool(scene.slugline and scene.slugline.is_flashback)
                if is_flashback:
                    continue
                flagged_cids: set[str] = set()
                for el in scene.elements:
                    if not isinstance(el, DialogueBlock):
                        continue
                    cid = ledger.resolve_alias(el.character)
                    if cid in flagged_cids:
                        continue
                    rec = ledger.characters.get(cid)
                    ext = (el.extension or "").strip()
                    if ext and _POSTHUMOUS_VOICE_EXT_RE.search(ext):
                        continue
                    if (
                        rec is not None
                        and rec.presence in {"voice_only", "voiceover"}
                        and ext
                        and _OFF_SCREEN_EXT_RE.search(ext)
                    ):
                        continue
                    # Check death prior to this scene OR ledger dead status if no death scene logged
                    if cid in death_scene_idx and scene.scene_index > death_scene_idx[cid]:
                        issues.append(
                            {
                                "code": "CONT_DEAD_CHARACTER_ACTIVE",
                                "category": "character",
                                "scene_id": scene.scene_id,
                                "entity_id": cid,
                                "message": f"{cid} speaks in {scene.scene_id} after dying in an earlier scene.",
                            }
                        )
                        flagged_cids.add(cid)
                    elif cid not in death_scene_idx and rec is not None and rec.status == "dead":
                        # Only flag if there is no scene-indexed death record and the script has no flashback flag
                        issues.append(
                            {
                                "code": "CONT_DEAD_CHARACTER_ACTIVE",
                                "category": "character",
                                "scene_id": scene.scene_id,
                                "entity_id": cid,
                                "message": f"{cid} is marked dead in EntityLedger yet speaks in {scene.scene_id}.",
                            }
                        )
                        flagged_cids.add(cid)

        if obligations is not None:
            for ob in obligations.open_items():
                if ob.kind == "chekhov":
                    issues.append(
                        {
                            "code": "CONT_UNCLOSED_CHEKHOV",
                            "category": "factual",
                            "scene_id": ob.planted_scene,
                            "entity_id": ob.obligation_id,
                            "message": f"Chekhov obligation '{ob.obligation_id}' planted in {ob.planted_scene} remains open.",
                        }
                    )

        return issues

    def to_dict(self) -> dict[str, Any]:
        return {"edges": [e.to_dict() for e in self.edges]}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "StoryKG":
        return cls(edges=[KGEdge.from_dict(e) for e in (data.get("edges") or [])])
