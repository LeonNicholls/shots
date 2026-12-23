"""Staged Dual Human-Reader Coverage Ingestion & Corroborated Defect Filter."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .coverage_panel import STUDIO_VERDICTS, VERDICT_RANK


@dataclass
class HumanDefect:
    category: str
    code: str
    scene_id: str
    description: str
    severity: str = "major"

    def fingerprint(self) -> tuple[str, str, str]:
        return (
            self.category.strip().lower(),
            self.code.strip().upper(),
            self.scene_id.strip().upper() or "GLOBAL",
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "code": self.code,
            "scene_id": self.scene_id,
            "description": self.description,
            "severity": self.severity,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "HumanDefect":
        return cls(
            category=str(data.get("category") or "structure"),
            code=str(data.get("code") or "HUMAN_DEFECT"),
            scene_id=str(data.get("scene_id") or "GLOBAL"),
            description=str(data.get("description") or ""),
            severity=str(data.get("severity") or "major"),
        )


@dataclass
class HumanCoverageReport:
    reader_id: str
    vendor: str
    draft_version: str
    verdict: str
    defects: list[HumanDefect] = field(default_factory=list)
    notes: str = ""

    def validate(self) -> None:
        if not self.reader_id.strip():
            raise ValueError("HumanCoverageReport.reader_id must be non-empty.")
        if self.verdict not in VERDICT_RANK:
            raise ValueError(f"Invalid human verdict {self.verdict!r}; expected {STUDIO_VERDICTS}")

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        return {
            "reader_id": self.reader_id,
            "vendor": self.vendor,
            "draft_version": self.draft_version,
            "verdict": self.verdict,
            "defects": [d.to_dict() for d in self.defects],
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "HumanCoverageReport":
        rep = cls(
            reader_id=str(data["reader_id"]),
            vendor=str(data.get("vendor") or "independent"),
            draft_version=str(data.get("draft_version") or "draft_3"),
            verdict=str(data["verdict"]),
            defects=[HumanDefect.from_dict(d) for d in (data.get("defects") or [])],
            notes=str(data.get("notes") or ""),
        )
        rep.validate()
        return rep

    @classmethod
    def load(cls, path: str | Path) -> "HumanCoverageReport":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def triangulate_human_coverage(reports: list[HumanCoverageReport]) -> dict[str, Any]:
    """Filter single-reader noise by admitting only defects corroborated by >= 2 readers."""
    if len(reports) < 2:
        raise ValueError("Dual-reader triangulation requires at least 2 HumanCoverageReport inputs.")
    for r in reports:
        r.validate()

    distinct_readers = {r.reader_id.strip() for r in reports}
    if len(distinct_readers) < 2:
        raise ValueError("Dual-reader triangulation requires at least 2 distinct reader_ids.")

    ranks = [VERDICT_RANK[r.verdict] for r in reports]
    verdict_spread = max(ranks) - min(ranks)
    high_variance = verdict_spread >= 2

    grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
    for rep in reports:
        for defect in rep.defects:
            fp = defect.fingerprint()
            bucket = grouped.setdefault(
                fp,
                {
                    "category": fp[0],
                    "code": fp[1],
                    "scene_id": fp[2],
                    "severity": defect.severity,
                    "descriptions": [],
                    "flagged_by_readers": set(),
                },
            )
            bucket["flagged_by_readers"].add(rep.reader_id)
            if defect.description:
                bucket["descriptions"].append(defect.description)

    admitted: list[dict[str, Any]] = []
    uncorroborated: list[dict[str, Any]] = []
    for _, item in sorted(grouped.items()):
        readers = sorted(item["flagged_by_readers"])
        record = {
            "category": item["category"],
            "code": item["code"],
            "scene_id": item["scene_id"],
            "severity": item["severity"],
            "descriptions": item["descriptions"],
            "flagged_by_readers": readers,
            "corroboration_count": len(readers),
        }
        if len(readers) >= 2:
            admitted.append(record)
        else:
            uncorroborated.append(record)

    avg_rank = round(sum(ranks) / len(ranks))
    return {
        "reader_count": len(distinct_readers),
        "vendors": sorted({r.vendor for r in reports}),
        "verdicts": {r.reader_id: r.verdict for r in reports},
        "consensus_verdict": STUDIO_VERDICTS[avg_rank],
        "verdict_spread": verdict_spread,
        "high_reader_variance": high_variance,
        "admitted_defects": admitted,
        "uncorroborated_defects": uncorroborated,
    }
