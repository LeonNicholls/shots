"""Genre x Budget-Tier x Narrative-Stage Partitioned ACE Bullet Playbooks."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_SAFE_SEGMENT_RE = re.compile(r"[^a-z0-9_]+")
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _norm_segment(raw: str) -> str:
    cleaned = _SAFE_SEGMENT_RE.sub("_", raw.strip().lower()).strip("_")
    if not cleaned:
        raise ValueError(f"Invalid playbook namespace segment: {raw!r}")
    return cleaned


def _text_hash(text: str) -> str:
    norm = " ".join(text.strip().lower().split())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


@dataclass
class PlaybookBullet:
    bullet_id: str
    text: str
    lesson_type: str
    bit_shift: float
    evidence_ids: list[str] = field(default_factory=list)
    added_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "bullet_id": self.bullet_id,
            "text": self.text,
            "lesson_type": self.lesson_type,
            "bit_shift": round(self.bit_shift, 4),
            "evidence_ids": list(self.evidence_ids),
            "added_at": self.added_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PlaybookBullet":
        return cls(
            bullet_id=str(data["bullet_id"]),
            text=str(data["text"]),
            lesson_type=str(data.get("lesson_type") or "failure_correction"),
            bit_shift=float(data.get("bit_shift") or 0.0),
            evidence_ids=[str(e) for e in (data.get("evidence_ids") or [])],
            added_at=str(data.get("added_at") or ""),
        )


class ACEPlaybookCurator:
    """Maintains deduplicated, itemized bullet playbooks strictly sharded by metadata namespace."""

    def __init__(self, playbooks_dir: str | Path) -> None:
        self.root = Path(playbooks_dir).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _shard_path(self, genre: str, budget_tier: str, narrative_stage: str) -> Path:
        g = _norm_segment(genre)
        t = _norm_segment(budget_tier)
        s = _norm_segment(narrative_stage)
        return self.root / g / t / f"{s}.json"

    def _load_shard(self, path: Path) -> dict[str, Any]:
        if not path.exists():
            return {"bullets": []}
        return json.loads(path.read_text(encoding="utf-8"))

    def admit_bullet(
        self,
        genre: str,
        budget_tier: str,
        narrative_stage: str,
        bullet: PlaybookBullet,
    ) -> bool:
        """Append bullet to its exact metadata shard if not already present (deduplicated)."""
        shard_path = self._shard_path(genre, budget_tier, narrative_stage)
        data = self._load_shard(shard_path)
        existing = [PlaybookBullet.from_dict(b) for b in (data.get("bullets") or [])]

        new_hash = _text_hash(bullet.text)
        if any(_text_hash(b.text) == new_hash for b in existing):
            return False

        existing.append(bullet)
        shard_path.parent.mkdir(parents=True, exist_ok=True)
        shard_path.write_text(
            json.dumps(
                {
                    "namespace": {
                        "genre": _norm_segment(genre),
                        "budget_tier": _norm_segment(budget_tier),
                        "narrative_stage": _norm_segment(narrative_stage),
                    },
                    "bullets": [b.to_dict() for b in existing],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        return True

    def retrieve(
        self,
        genre: str,
        budget_tier: str,
        narrative_stage: str,
        *,
        query: str = "",
        top_k: int = 8,
    ) -> list[PlaybookBullet]:
        """Metadata-first retrieval: reads ONLY the exact namespace shard (zero cross-genre leakage)."""
        shard_path = self._shard_path(genre, budget_tier, narrative_stage)
        if not shard_path.exists():
            return []
        bullets = [PlaybookBullet.from_dict(b) for b in (self._load_shard(shard_path).get("bullets") or [])]
        if not query.strip():
            return sorted(bullets, key=lambda b: (-b.bit_shift, b.bullet_id))[:top_k]

        q_tokens = set(_TOKEN_RE.findall(query.lower()))

        def _score(b: PlaybookBullet) -> tuple[int, float, str]:
            b_tokens = set(_TOKEN_RE.findall(b.text.lower()))
            overlap = len(q_tokens & b_tokens)
            return (-overlap, -b.bit_shift, b.bullet_id)

        return sorted(bullets, key=_score)[:top_k]

    def render_for_prefix(
        self,
        genre: str,
        budget_tier: str,
        narrative_stage: str,
        *,
        top_k: int = 8,
    ) -> str:
        """Render an immutable, timestamp-free playbook block for frozen prompt prefixes."""
        bullets = self.retrieve(genre, budget_tier, narrative_stage, top_k=top_k)
        if not bullets:
            return ""
        lines = [f"PLAYBOOK ({_norm_segment(genre)}/{_norm_segment(budget_tier)}/{_norm_segment(narrative_stage)}):"]
        for b in bullets:
            lines.append(f"- [{b.lesson_type}] {b.text}")
        return "\n".join(lines)
