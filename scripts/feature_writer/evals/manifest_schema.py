"""Golden benchmark manifest schema for held-out human screenplay calibration."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class GoldenEntry:
    script_id: str
    path: str
    genre: str
    budget_tier: str
    human_tier: str = "Recommend"
    license_status: str = "local_eval_only"
    known_runtime_min: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "script_id": self.script_id,
            "path": self.path,
            "genre": self.genre,
            "budget_tier": self.budget_tier,
            "human_tier": self.human_tier,
            "license_status": self.license_status,
            "known_runtime_min": self.known_runtime_min,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "GoldenEntry":
        return cls(
            script_id=str(data["script_id"]),
            path=str(data["path"]),
            genre=str(data.get("genre") or "drama"),
            budget_tier=str(data.get("budget_tier") or "studio"),
            human_tier=str(data.get("human_tier") or "Recommend"),
            license_status=str(data.get("license_status") or "local_eval_only"),
            known_runtime_min=(
                float(data["known_runtime_min"]) if data.get("known_runtime_min") is not None else None
            ),
        )


@dataclass
class GoldenManifest:
    version: int = 1
    entries: list[GoldenEntry] = field(default_factory=list)

    @classmethod
    def load(cls, path: str | Path) -> "GoldenManifest":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(
            version=int(data.get("version") or 1),
            entries=[GoldenEntry.from_dict(e) for e in (data.get("entries") or [])],
        )

    def to_dict(self) -> dict[str, Any]:
        return {"version": self.version, "entries": [e.to_dict() for e in self.entries]}
