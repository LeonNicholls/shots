"""Deterministic Fountain screenplay parser and canonical serializer."""

from __future__ import annotations

import re
from typing import Any

from .ast_types import (
    ActionBlock,
    DialogueBlock,
    DialogueLine,
    FountainDocument,
    PageBreak,
    SceneNode,
    SectionHeading,
    Slugline,
    Synopsis,
    TitlePage,
    Transition,
)

_BONEYARD_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_NOTE_RE = re.compile(r"\[\[(.*?)\]\]", re.DOTALL)
_TITLE_KEY_RE = re.compile(r"^([A-Za-z][A-Za-z0-9 _-]{0,40}):\s*(.*)$")
_SCENE_HEADING_PREFIX_RE = re.compile(
    r"^(INT\.\/EXT\.|INT\/EXT\.|INT\/EXT|I\/E\.|I\/E|INT\.|EXT\.|EST\.|INT\s|EXT\s)\s*(.+)$",
    re.IGNORECASE,
)
_SCENE_NUMBER_RE = re.compile(r"\s*#([^#]+)#\s*$")
_EP_CH_SID_RE = re.compile(r"^E(\d+)[_-]C(\d+)$", re.IGNORECASE)
_TRANSITION_WORD_RE = re.compile(r"^[A-Z0-9 .'\-()]+TO:\s*$")
_NAMED_TRANSITIONS = {"FADE IN:", "FADE OUT.", "FADE TO BLACK.", "CUT TO BLACK.", "IRIS IN:", "IRIS OUT."}
_CENTERED_RE = re.compile(r"^>\s*(.*?)\s*<\s*$")
_CUE_EXT_RE = re.compile(r"\s*\(([^()]+)\)\s*$")
_FLASHBACK_RE = re.compile(r"\bFLASHBACKS?\b|\bFLASH\s+BACK\b", re.IGNORECASE)


def _strip_boneyards_preserve_lines(text: str) -> str:
    def _repl(match: re.Match[str]) -> str:
        return "\n" * match.group(0).count("\n")

    return _BONEYARD_RE.sub(_repl, text)


def _extract_notes(text: str) -> tuple[str, list[str]]:
    notes: list[str] = []

    def _repl(match: re.Match[str]) -> str:
        note = " ".join(match.group(1).strip().split())
        if note:
            notes.append(note)
        return ""

    cleaned = _NOTE_RE.sub(_repl, text)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()
    return cleaned, notes


def _parse_title_page(lines: list[str]) -> tuple[TitlePage, int]:
    """Parse optional Fountain title page, returning (TitlePage, body_start_idx)."""
    fields: dict[str, list[str]] = {}
    current_key: str | None = None
    idx = 0
    n = len(lines)

    while idx < n:
        raw = lines[idx]
        stripped = raw.strip()
        if not stripped:
            if fields:
                idx += 1
                break
            idx += 1
            continue

        # A standalone uppercase transition like "FADE IN:" on line 1 is body, not title page.
        if stripped.upper() in _NAMED_TRANSITIONS or _SCENE_HEADING_PREFIX_RE.match(stripped):
            return TitlePage(), 0

        if current_key and (raw.startswith("   ") or raw.startswith("\t")):
            fields[current_key].append(stripped)
            idx += 1
            continue

        m = _TITLE_KEY_RE.match(raw)
        if m and not m.group(1).isupper():
            key = m.group(1).strip()
            val = m.group(2).strip()
            current_key = key
            fields[key] = [val] if val else []
            idx += 1
            continue

        if not fields:
            return TitlePage(), 0
        break

    if not fields:
        return TitlePage(), 0
    return TitlePage(fields=fields), idx


def _parse_slugline(line: str, notes: list[str]) -> Slugline | None:
    stripped = line.strip()
    if not stripped:
        return None

    is_forced = False
    work = stripped
    if work.startswith(".") and not work.startswith(".."):
        is_forced = True
        work = work[1:].strip()
    else:
        if not _SCENE_HEADING_PREFIX_RE.match(work):
            return None

    cleaned_work, inline_notes = _extract_notes(work)
    all_notes = list(notes) + inline_notes

    scene_number: str | None = None
    m_num = _SCENE_NUMBER_RE.search(cleaned_work)
    if m_num:
        scene_number = m_num.group(1).strip()
        cleaned_work = cleaned_work[: m_num.start()].strip()

    int_ext = ""
    rest = cleaned_work
    m_prefix = _SCENE_HEADING_PREFIX_RE.match(cleaned_work)
    if m_prefix:
        int_ext = m_prefix.group(1).strip().upper().rstrip(".")
        if int_ext in {"INT", "EXT", "EST"}:
            int_ext = f"{int_ext}."
        elif int_ext in {"INT/EXT", "INT./EXT", "I/E"}:
            int_ext = "INT./EXT."
        rest = m_prefix.group(2).strip()

    rest_clean = rest.rstrip("- ").strip()
    location = rest_clean
    time_of_day = ""
    for sep in (" - ", " -- ", " – "):
        if sep in rest_clean:
            parts = rest_clean.rsplit(sep, 1)
            location = parts[0].strip()
            time_of_day = parts[1].strip()
            break

    is_flashback = bool(
        _FLASHBACK_RE.search(stripped) or any(_FLASHBACK_RE.search(n) for n in all_notes)
    )
    return Slugline(
        raw=cleaned_work,
        int_ext=int_ext,
        location=location,
        time_of_day=time_of_day,
        scene_number=scene_number,
        notes=all_notes,
        is_forced=is_forced,
        is_flashback=is_flashback,
    )


def _is_transition(stripped: str, prev_blank: bool, next_blank: bool) -> tuple[bool, bool]:
    if not stripped:
        return False, False
    if _CENTERED_RE.match(stripped):
        return False, False
    if stripped.startswith(">"):
        return True, True
    if stripped.upper() in _NAMED_TRANSITIONS:
        return True, False
    if prev_blank and next_blank and _TRANSITION_WORD_RE.match(stripped) and stripped == stripped.upper():
        return True, False
    return False, False


def _looks_like_character_cue(stripped: str) -> tuple[bool, str, str, str | None, bool]:
    """Return (is_cue_syntax, character, raw, extension, dual)."""
    if not stripped:
        return False, "", "", None, False
    if stripped.startswith((".", "#", "=", ">", "[[")):
        return False, "", "", None, False

    raw = stripped
    work = stripped
    dual = False
    if work.endswith("^"):
        dual = True
        work = work[:-1].strip()

    forced = False
    if work.startswith("@"):
        forced = True
        work = work[1:].strip()

    extensions: list[str] = []
    while True:
        m_ext = _CUE_EXT_RE.search(work)
        if not m_ext:
            break
        extensions.insert(0, m_ext.group(1).strip())
        work = work[: m_ext.start()].strip()
    extension: str | None = ", ".join(extensions) if extensions else None

    if not work:
        return False, "", "", None, False
    if not forced:
        if not any("A" <= ch <= "Z" for ch in work):
            return False, "", "", None, False
        if work != work.upper():
            return False, "", "", None, False
        if work.endswith((":", "!", "?", ";")) or work.startswith("("):
            return False, "", "", None, False
        if ":" in work or ";" in work or "|" in work or "=" in work:
            return False, "", "", None, False
        if any(sep in work for sep in ("—", "–", " -- ", " - ")):
            return False, "", "", None, False
        words = work.split()
        if len(work) > 45 or len(words) > 6:
            return False, "", "", None, False
        if work.endswith(".") and len(words) >= 4:
            return False, "", "", None, False

    return True, work, raw, extension, dual


def parse_fountain(text: str, source_path: str | None = None) -> FountainDocument:
    """Parse a Fountain screenplay into a structured FountainDocument AST."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    no_boneyards = _strip_boneyards_preserve_lines(normalized)
    raw_lines = no_boneyards.split("\n")

    title_page, body_idx = _parse_title_page(raw_lines)

    scenes: list[SceneNode] = []
    current_scene = SceneNode(
        scene_index=0,
        scene_id="S000",
        slugline=None,
        elements=[],
        line_start=body_idx + 1,
        line_end=body_idx + 1,
    )

    def _flush_scene(end_line: int) -> None:
        if current_scene.slugline is not None or current_scene.elements:
            current_scene.line_end = max(current_scene.line_start, end_line)
            scenes.append(current_scene)

    n = len(raw_lines)
    i = body_idx
    scene_counter = 0

    while i < n:
        line = raw_lines[i]
        stripped = line.strip()
        line_no = i + 1

        if not stripped:
            i += 1
            continue

        prev_blank = i == body_idx or not raw_lines[i - 1].strip()
        next_blank = (i + 1 >= n) or not raw_lines[i + 1].strip()

        # Page break
        if stripped == "===":
            current_scene.elements.append(PageBreak(line_no=line_no))
            i += 1
            continue

        # Section heading (# Act I)
        if stripped.startswith("#"):
            level = len(stripped) - len(stripped.lstrip("#"))
            heading_text = stripped[level:].strip()
            current_scene.elements.append(SectionHeading(level=level, text=heading_text, line_no=line_no))
            i += 1
            continue

        # Synopsis (= summary)
        if stripped.startswith("=") and not stripped.startswith("=="):
            current_scene.elements.append(Synopsis(text=stripped[1:].strip(), line_no=line_no))
            i += 1
            continue

        # Scene heading
        slug = _parse_slugline(stripped, notes=[]) if prev_blank else None
        if slug is not None:
            _flush_scene(line_no - 1)
            scene_counter += 1
            sid = f"S{scene_counter:03d}"
            current_scene = SceneNode(
                scene_index=scene_counter,
                scene_id=sid,
                slugline=slug,
                elements=[],
                line_start=line_no,
                line_end=line_no,
                notes=list(slug.notes),
            )
            i += 1
            continue

        # Centered action >...<
        m_center = _CENTERED_RE.match(stripped)
        if m_center:
            clean_txt, notes = _extract_notes(m_center.group(1))
            current_scene.elements.append(
                ActionBlock(text=clean_txt, line_start=line_no, line_end=line_no, is_centered=True, notes=notes)
            )
            i += 1
            continue

        # Transition
        is_trans, is_forced_trans = _is_transition(stripped, prev_blank=prev_blank, next_blank=next_blank)
        if is_trans:
            trans_text = stripped[1:].strip() if is_forced_trans else stripped
            current_scene.elements.append(Transition(text=trans_text, is_forced=is_forced_trans, line_no=line_no))
            i += 1
            continue

        # Character cue + dialogue block (must have non-blank line right after cue)
        is_cue, char_name, char_raw, ext, dual = _looks_like_character_cue(stripped)
        if is_cue and prev_blank and not next_blank:
            next_stripped = raw_lines[i + 1].strip()
            if _parse_slugline(next_stripped, []) is None and not _is_transition(next_stripped, False, False)[0]:
                d_lines: list[DialogueLine] = []
                d_notes: list[str] = []
                start_ln = line_no
                j = i + 1
                while j < n:
                    dl_raw = raw_lines[j]
                    dl_stripped = dl_raw.strip()
                    if not dl_stripped:
                        # Tolerate single blank line right after a parenthetical if dialogue follows.
                        if (
                            d_lines
                            and d_lines[-1].is_parenthetical
                            and j + 1 < n
                            and raw_lines[j + 1].strip()
                        ):
                            peek = raw_lines[j + 1].strip()
                            peek_is_cue = _looks_like_character_cue(peek)[0]
                            peek_is_slug = _parse_slugline(peek, []) is not None
                            peek_is_trans = _is_transition(peek, True, (j + 2 >= n or not raw_lines[j + 2].strip()))[0]
                            if not peek_is_cue and not peek_is_slug and not peek_is_trans:
                                j += 1
                                continue
                        break
                    clean_dl, dl_notes = _extract_notes(dl_stripped)
                    d_notes.extend(dl_notes)
                    if clean_dl:
                        is_paren = clean_dl.startswith("(") and clean_dl.endswith(")")
                        d_lines.append(DialogueLine(text=clean_dl, is_parenthetical=is_paren))
                    j += 1

                if d_lines:
                    current_scene.elements.append(
                        DialogueBlock(
                            character=char_name,
                            character_raw=char_raw,
                            extension=ext,
                            lines=d_lines,
                            dual=dual,
                            line_start=start_ln,
                            line_end=j,
                            notes=d_notes,
                        )
                    )
                    i = j
                    continue

        # Action paragraph (merge contiguous non-blank non-special lines)
        action_parts: list[str] = []
        action_notes: list[str] = []
        start_ln = line_no
        j = i
        while j < n:
            al_raw = raw_lines[j]
            al_stripped = al_raw.strip()
            if not al_stripped:
                break
            if j > i and (
                _CENTERED_RE.match(al_stripped)
                or al_stripped == "==="
                or al_stripped.startswith("#")
                or _is_transition(al_stripped, False, (j + 1 >= n or not raw_lines[j + 1].strip()))[0]
            ):
                break
            clean_al, al_notes = _extract_notes(al_stripped)
            action_notes.extend(al_notes)
            if clean_al:
                action_parts.append(clean_al)
            elif al_notes:
                current_scene.notes.extend(al_notes)
            j += 1

        if action_parts:
            current_scene.elements.append(
                ActionBlock(
                    text=" ".join(action_parts),
                    line_start=start_ln,
                    line_end=j,
                    is_centered=False,
                    notes=action_notes,
                )
            )
        i = j

    _flush_scene(n)
    return FountainDocument(title_page=title_page, scenes=scenes, source_path=source_path)


def serialize_scene(scene: SceneNode) -> str:
    """Serialize a single SceneNode back to canonical Fountain text."""
    out: list[str] = []
    if scene.slugline is not None:
        slug_str = scene.slugline.raw
        if scene.slugline.is_forced and not slug_str.startswith("."):
            slug_str = f".{slug_str}"
        if scene.slugline.scene_number:
            slug_str = f"{slug_str} #{scene.slugline.scene_number}#"
        if scene.slugline.notes:
            slug_str = f"{slug_str} " + " ".join(f"[[{note}]]" for note in scene.slugline.notes)
        out.append(slug_str)
        out.append("")

    for el in scene.elements:
        if isinstance(el, ActionBlock):
            txt = f"> {el.text} <" if el.is_centered else el.text
            if el.notes:
                txt = f"{txt} " + " ".join(f"[[{n}]]" for n in el.notes)
            out.append(txt)
            out.append("")
        elif isinstance(el, DialogueBlock):
            cue = el.character_raw or (
                f"{el.character} ({el.extension})" if el.extension else el.character
            )
            if el.dual and not cue.endswith("^"):
                cue = f"{cue} ^"
            out.append(cue)
            for ln in el.lines:
                out.append(ln.text)
            out.append("")
        elif isinstance(el, Transition):
            out.append(f"> {el.text}" if el.is_forced else el.text)
            out.append("")
        elif isinstance(el, SectionHeading):
            out.append(f"{'#' * max(1, el.level)} {el.text}")
            out.append("")
        elif isinstance(el, Synopsis):
            out.append(f"= {el.text}")
            out.append("")
        elif isinstance(el, PageBreak):
            out.append("===")
            out.append("")

    return "\n".join(out).rstrip() + "\n"


def serialize_fountain(doc: FountainDocument) -> str:
    """Serialize a full FountainDocument into canonical Fountain plain text."""
    parts: list[str] = []
    if doc.title_page.fields:
        tp_lines: list[str] = []
        for key, vals in doc.title_page.fields.items():
            if not vals:
                tp_lines.append(f"{key}:")
            elif len(vals) == 1:
                tp_lines.append(f"{key}: {vals[0]}")
            else:
                tp_lines.append(f"{key}:")
                for v in vals:
                    tp_lines.append(f"    {v}")
        parts.append("\n".join(tp_lines))

    for scene in doc.scenes:
        rendered = serialize_scene(scene).rstrip()
        if rendered:
            parts.append(rendered)

    return "\n\n".join(parts).rstrip() + "\n"


def map_scenes_to_episodes(
    doc: FountainDocument,
    *,
    beat_cards: list[Any] | None = None,
    chapters_per_episode: int = 5,
    project_dir: Any | None = None,
) -> list[tuple[int, str, SceneNode, Any | None]]:
    """Map non-empty scenes in ``doc`` to ``(ep_num, chapter_key, SceneNode, BeatCard|None)``.

    When ``script/scenes/E##_C##.fountain`` files exist on disk (resolved via ``project_dir``
    or ``doc.source_path``), sub-scenes created by internal ``CONTINUOUS`` headings or brief
    codas inside one chapter file stay grouped in their assigned episode instead of shifting
    downstream episode boundaries.
    """
    from pathlib import Path

    non_empty_scenes = [sc for sc in doc.scenes if not (sc.slugline is None and not sc.elements)]
    card_by_sid = {
        str(getattr(c, "scene_id", "")): c
        for c in (beat_cards or [])
        if getattr(c, "scene_id", "")
    }
    ch_per_ep = max(1, int(chapters_per_episode or 5))

    scenes_dir: Path | None = None
    if project_dir is not None:
        scenes_dir = Path(project_dir) / "script" / "scenes"
    elif doc.source_path:
        scenes_dir = Path(doc.source_path).parent / "scenes"

    if scenes_dir is not None and scenes_dir.is_dir():
        file_slots: list[tuple[int, str, Any | None]] = []
        for s_file in sorted(scenes_dir.glob("*.fountain")):
            content = s_file.read_text(encoding="utf-8").strip()
            if not content:
                continue
            sub_doc = parse_fountain(content, source_path=str(s_file))
            sub_non_empty = [sc for sc in sub_doc.scenes if not (sc.slugline is None and not sc.elements)]
            n_sub = len(sub_non_empty)
            if n_sub == 0:
                continue
            file_sid = s_file.stem
            card = card_by_sid.get(file_sid)
            ep_num = 0
            if card is not None:
                ep_num = int(getattr(card, "episode_num", None) or getattr(card, "sequence_num", 0) or 0)
            if ep_num <= 0:
                m_ec = _EP_CH_SID_RE.match(file_sid)
                if m_ec:
                    ep_num = int(m_ec.group(1))
            for _ in range(n_sub):
                file_slots.append((ep_num, file_sid, card))
        if len(file_slots) == len(non_empty_scenes) and all(ep > 0 for ep, _, _ in file_slots):
            return [
                (ep, ch_key, sc, card)
                for (ep, ch_key, card), sc in zip(file_slots, non_empty_scenes)
            ]

    out: list[tuple[int, str, SceneNode, Any | None]] = []
    for pos, sc in enumerate(non_empty_scenes):
        card = card_by_sid.get(sc.scene_id)
        if card is None and beat_cards and pos < len(beat_cards):
            card = beat_cards[pos]
        ep_num = (
            int(getattr(card, "episode_num", None) or getattr(card, "sequence_num", 0) or 0)
            if card is not None
            else (pos // ch_per_ep) + 1
        )
        if ep_num <= 0:
            ep_num = (pos // ch_per_ep) + 1
        ch_key = str(getattr(card, "scene_id", "") or sc.scene_id)
        out.append((ep_num, ch_key, sc, card))
    return out
