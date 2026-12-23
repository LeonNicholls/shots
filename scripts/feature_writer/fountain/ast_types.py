"""Typed Fountain Abstract Syntax Tree (AST) dataclasses."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class TitlePage:
    fields: dict[str, list[str]] = field(default_factory=dict)

    def get_first(self, key: str, default: str = "") -> str:
        for k, vals in self.fields.items():
            if k.lower() == key.lower() and vals:
                return vals[0]
        return default

    def to_dict(self) -> dict[str, Any]:
        return {"fields": {k: list(v) for k, v in self.fields.items()}}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TitlePage":
        return cls(fields={str(k): [str(x) for x in v] for k, v in (data.get("fields") or {}).items()})


@dataclass
class Slugline:
    raw: str
    int_ext: str = ""
    location: str = ""
    time_of_day: str = ""
    scene_number: str | None = None
    notes: list[str] = field(default_factory=list)
    is_forced: bool = False
    is_flashback: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "raw": self.raw,
            "int_ext": self.int_ext,
            "location": self.location,
            "time_of_day": self.time_of_day,
            "scene_number": self.scene_number,
            "notes": list(self.notes),
            "is_forced": self.is_forced,
            "is_flashback": self.is_flashback,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Slugline":
        return cls(
            raw=str(data.get("raw") or ""),
            int_ext=str(data.get("int_ext") or ""),
            location=str(data.get("location") or ""),
            time_of_day=str(data.get("time_of_day") or ""),
            scene_number=data.get("scene_number"),
            notes=[str(n) for n in (data.get("notes") or [])],
            is_forced=bool(data.get("is_forced", False)),
            is_flashback=bool(data.get("is_flashback", False)),
        )


@dataclass
class ActionBlock:
    text: str
    line_start: int = 0
    line_end: int = 0
    is_centered: bool = False
    notes: list[str] = field(default_factory=list)

    @property
    def kind(self) -> str:
        return "action"

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "text": self.text,
            "line_start": self.line_start,
            "line_end": self.line_end,
            "is_centered": self.is_centered,
            "notes": list(self.notes),
        }


@dataclass
class DialogueLine:
    text: str
    is_parenthetical: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {"text": self.text, "is_parenthetical": self.is_parenthetical}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DialogueLine":
        return cls(text=str(data.get("text") or ""), is_parenthetical=bool(data.get("is_parenthetical", False)))


@dataclass
class DialogueBlock:
    character: str
    character_raw: str
    extension: str | None = None
    lines: list[DialogueLine] = field(default_factory=list)
    dual: bool = False
    line_start: int = 0
    line_end: int = 0
    notes: list[str] = field(default_factory=list)

    @property
    def kind(self) -> str:
        return "dialogue"

    @property
    def spoken_text(self) -> str:
        return " ".join(ln.text.strip() for ln in self.lines if not ln.is_parenthetical and ln.text.strip())

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "character": self.character,
            "character_raw": self.character_raw,
            "extension": self.extension,
            "lines": [ln.to_dict() for ln in self.lines],
            "dual": self.dual,
            "line_start": self.line_start,
            "line_end": self.line_end,
            "notes": list(self.notes),
        }


@dataclass
class Transition:
    text: str
    is_forced: bool = False
    line_no: int = 0

    @property
    def kind(self) -> str:
        return "transition"

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "text": self.text, "is_forced": self.is_forced, "line_no": self.line_no}


@dataclass
class SectionHeading:
    level: int
    text: str
    line_no: int = 0

    @property
    def kind(self) -> str:
        return "section"

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "level": self.level, "text": self.text, "line_no": self.line_no}


@dataclass
class Synopsis:
    text: str
    line_no: int = 0

    @property
    def kind(self) -> str:
        return "synopsis"

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "text": self.text, "line_no": self.line_no}


@dataclass
class PageBreak:
    line_no: int = 0

    @property
    def kind(self) -> str:
        return "page_break"

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "line_no": self.line_no}


def element_from_dict(data: dict[str, Any]) -> Any:
    kind = data.get("kind")
    if kind == "action":
        return ActionBlock(
            text=str(data.get("text") or ""),
            line_start=int(data.get("line_start") or 0),
            line_end=int(data.get("line_end") or 0),
            is_centered=bool(data.get("is_centered", False)),
            notes=[str(n) for n in (data.get("notes") or [])],
        )
    if kind == "dialogue":
        return DialogueBlock(
            character=str(data.get("character") or ""),
            character_raw=str(data.get("character_raw") or ""),
            extension=data.get("extension"),
            lines=[DialogueLine.from_dict(ln) for ln in (data.get("lines") or [])],
            dual=bool(data.get("dual", False)),
            line_start=int(data.get("line_start") or 0),
            line_end=int(data.get("line_end") or 0),
            notes=[str(n) for n in (data.get("notes") or [])],
        )
    if kind == "transition":
        return Transition(
            text=str(data.get("text") or ""),
            is_forced=bool(data.get("is_forced", False)),
            line_no=int(data.get("line_no") or 0),
        )
    if kind == "section":
        return SectionHeading(
            level=int(data.get("level") or 1),
            text=str(data.get("text") or ""),
            line_no=int(data.get("line_no") or 0),
        )
    if kind == "synopsis":
        return Synopsis(text=str(data.get("text") or ""), line_no=int(data.get("line_no") or 0))
    if kind == "page_break":
        return PageBreak(line_no=int(data.get("line_no") or 0))
    raise ValueError(f"Unknown Fountain element kind: {kind!r}")


@dataclass
class SceneNode:
    scene_index: int
    scene_id: str
    slugline: Slugline | None
    elements: list[Any] = field(default_factory=list)
    line_start: int = 0
    line_end: int = 0
    notes: list[str] = field(default_factory=list)

    def speaking_characters(self) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for el in self.elements:
            if isinstance(el, DialogueBlock) and el.character and el.character not in seen:
                seen.add(el.character)
                out.append(el.character)
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            "scene_index": self.scene_index,
            "scene_id": self.scene_id,
            "slugline": self.slugline.to_dict() if self.slugline else None,
            "elements": [el.to_dict() for el in self.elements],
            "line_start": self.line_start,
            "line_end": self.line_end,
            "notes": list(self.notes),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SceneNode":
        slug_raw = data.get("slugline")
        return cls(
            scene_index=int(data.get("scene_index") or 0),
            scene_id=str(data.get("scene_id") or ""),
            slugline=Slugline.from_dict(slug_raw) if slug_raw else None,
            elements=[element_from_dict(el) for el in (data.get("elements") or [])],
            line_start=int(data.get("line_start") or 0),
            line_end=int(data.get("line_end") or 0),
            notes=[str(n) for n in (data.get("notes") or [])],
        )


@dataclass
class FountainDocument:
    title_page: TitlePage = field(default_factory=TitlePage)
    scenes: list[SceneNode] = field(default_factory=list)
    source_path: str | None = None

    def all_characters(self) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for scene in self.scenes:
            for ch in scene.speaking_characters():
                if ch not in seen:
                    seen.add(ch)
                    out.append(ch)
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            "title_page": self.title_page.to_dict(),
            "scenes": [s.to_dict() for s in self.scenes],
            "source_path": self.source_path,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FountainDocument":
        return cls(
            title_page=TitlePage.from_dict(data.get("title_page") or {}),
            scenes=[SceneNode.from_dict(s) for s in (data.get("scenes") or [])],
            source_path=data.get("source_path"),
        )
