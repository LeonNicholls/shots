"""Lossless Final Draft XML (.fdx) exporter, validator, and importer."""

from __future__ import annotations

import xml.etree.ElementTree as ET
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
from .paginator import PaginationReport
from .parser import _parse_slugline

VALID_FDX_PARAGRAPH_TYPES = {
    "Scene Heading",
    "Action",
    "Character",
    "Parenthetical",
    "Dialogue",
    "Transition",
    "Shot",
    "General",
}


def _append_paragraph(
    parent: ET.Element,
    p_type: str,
    text: str,
    *,
    attrs: dict[str, str] | None = None,
    notes: list[str] | None = None,
) -> ET.Element:
    p_attrs = {"Type": p_type}
    if attrs:
        p_attrs.update(attrs)
    p = ET.SubElement(parent, "Paragraph", p_attrs)
    t = ET.SubElement(p, "Text")
    t.text = text
    for note in notes or []:
        sn = ET.SubElement(p, "ScriptNote")
        snp = ET.SubElement(sn, "Paragraph")
        snt = ET.SubElement(snp, "Text")
        snt.text = note
    return p


def _append_dialogue_paragraphs(parent: ET.Element, blk: DialogueBlock) -> None:
    cue = blk.character_raw or (
        f"{blk.character} ({blk.extension})" if blk.extension else blk.character
    )
    if cue.endswith("^"):
        cue = cue[:-1].strip()
    _append_paragraph(parent, "Character", cue, notes=blk.notes)
    for ln in blk.lines:
        p_type = "Parenthetical" if ln.is_parenthetical else "Dialogue"
        _append_paragraph(parent, p_type, ln.text)


def build_episode_document(
    doc: FountainDocument,
    scene_indices: list[int],
    *,
    episode_num: int,
    episode_title: str = "",
) -> FountainDocument:
    """Slice a multi-scene FountainDocument down to a standalone episode document."""
    base_title = doc.title_page.get_first("Title", "UNTITLED SERIES")
    ep_label = f"{base_title} - Episode {episode_num:02d}"
    if episode_title.strip():
        ep_label = f"{ep_label}: {episode_title.strip()}"
    new_fields = {k: list(v) for k, v in doc.title_page.fields.items()}
    new_fields["Title"] = [ep_label]
    scene_by_idx = {s.scene_index: s for s in doc.scenes}
    sliced_scenes: list[SceneNode] = []
    for new_idx, orig_idx in enumerate(scene_indices, start=1):
        sc = scene_by_idx.get(orig_idx)
        if sc is None:
            continue
        sliced_scenes.append(
            SceneNode(
                scene_index=new_idx,
                scene_id=sc.scene_id,
                slugline=sc.slugline,
                elements=list(sc.elements),
                line_start=sc.line_start,
                line_end=sc.line_end,
                notes=list(sc.notes),
            )
        )
    return FountainDocument(title_page=TitlePage(fields=new_fields), scenes=sliced_scenes)


def export_fdx(
    doc: FountainDocument,
    pagination: PaginationReport | None = None,
    watermark: str | None = None,
) -> str:
    """Export a FountainDocument to valid Final Draft XML (.fdx)."""
    root = ET.Element(
        "FinalDraft",
        {"DocumentType": "Script", "Template": "No", "Version": "5"},
    )
    content = ET.SubElement(root, "Content")

    page_splits: dict[tuple[str, str], list[int]] = {}
    if pagination:
        for marker in pagination.dialogue_splits:
            page_splits.setdefault((marker.scene_id, marker.character), []).append(marker.page_number)

    for scene in doc.scenes:
        if scene.slugline is not None:
            attrs: dict[str, str] = {}
            if scene.slugline.scene_number:
                attrs["Number"] = scene.slugline.scene_number
            if scene.slugline.is_forced:
                attrs["Forced"] = "Yes"
            if scene.slugline.is_flashback:
                attrs["Flashback"] = "Yes"
            slug_notes = list(scene.slugline.notes)
            _append_paragraph(content, "Scene Heading", scene.slugline.raw, attrs=attrs, notes=slug_notes)

        pending_dialogue_group: list[DialogueBlock] = []

        def _flush_pending_dialogue() -> None:
            nonlocal pending_dialogue_group
            if not pending_dialogue_group:
                return
            if len(pending_dialogue_group) == 1:
                _append_dialogue_paragraphs(content, pending_dialogue_group[0])
            else:
                wrapper = ET.SubElement(content, "Paragraph")
                dd = ET.SubElement(wrapper, "DualDialogue")
                for d_blk in pending_dialogue_group:
                    _append_dialogue_paragraphs(dd, d_blk)
            pending_dialogue_group = []

        for el in scene.elements:
            if isinstance(el, DialogueBlock):
                if el.dual and pending_dialogue_group:
                    pending_dialogue_group.append(el)
                    _flush_pending_dialogue()
                else:
                    _flush_pending_dialogue()
                    pending_dialogue_group.append(el)
                continue

            _flush_pending_dialogue()
            if isinstance(el, ActionBlock):
                attrs = {"Alignment": "Center"} if el.is_centered else None
                _append_paragraph(content, "Action", el.text, attrs=attrs, notes=el.notes)
            elif isinstance(el, Transition):
                attrs = {"Forced": "Yes"} if el.is_forced else None
                _append_paragraph(content, "Transition", el.text, attrs=attrs)
            elif isinstance(el, SectionHeading):
                _append_paragraph(
                    content,
                    "General",
                    el.text,
                    attrs={"FountainKind": "section", "Level": str(el.level)},
                )
            elif isinstance(el, Synopsis):
                _append_paragraph(
                    content,
                    "General",
                    el.text,
                    attrs={"FountainKind": "synopsis"},
                )
            elif isinstance(el, PageBreak):
                _append_paragraph(
                    content,
                    "General",
                    "===",
                    attrs={"FountainKind": "page_break"},
                )

        _flush_pending_dialogue()

    if doc.title_page.fields:
        tp = ET.SubElement(root, "TitlePage")
        tp_content = ET.SubElement(tp, "Content")
        for key, vals in doc.title_page.fields.items():
            if not vals:
                _append_paragraph(tp_content, "General", "", attrs={"TitleKey": key})
            else:
                for idx, val in enumerate(vals):
                    _append_paragraph(
                        tp_content,
                        "General",
                        val,
                        attrs={"TitleKey": key, "ValueIndex": str(idx)},
                    )

    if watermark:
        hf = ET.SubElement(root, "HeaderAndFooter", {"HeaderVisible": "Yes", "FooterVisible": "No"})
        hdr = ET.SubElement(hf, "Header")
        _append_paragraph(hdr, "General", watermark)

    if page_splits:
        meta = ET.SubElement(root, "PaginationMetadata")
        for (sid, char), pages in sorted(page_splits.items()):
            ET.SubElement(
                meta,
                "DialogueSplit",
                {"SceneId": sid, "Character": char, "Pages": ",".join(str(p) for p in pages)},
            )

    ET.indent(root, space="  ")
    return '<?xml version="1.0" encoding="UTF-8" standalone="no" ?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def validate_fdx_xml(xml_str: str) -> list[str]:
    """Validate structural invariants of an exported Final Draft XML document."""
    errors: list[str] = []
    try:
        root = ET.fromstring(xml_str)
    except ET.ParseError as exc:
        return [f"XML parse error: {exc}"]

    if root.tag != "FinalDraft":
        errors.append(f"Root tag must be 'FinalDraft', got {root.tag!r}")
        return errors

    content = root.find("Content")
    if content is None:
        errors.append("Missing <Content> element")
        return errors

    for idx, p in enumerate(content.findall("Paragraph"), start=1):
        dd = p.find("DualDialogue")
        if dd is not None:
            sub_ps = dd.findall("Paragraph")
            if not sub_ps:
                errors.append(f"Paragraph {idx}: empty <DualDialogue>")
            for sp in sub_ps:
                pt = sp.attrib.get("Type")
                if pt not in VALID_FDX_PARAGRAPH_TYPES:
                    errors.append(f"Paragraph {idx} DualDialogue: invalid Type {pt!r}")
            continue
        p_type = p.attrib.get("Type")
        if p_type not in VALID_FDX_PARAGRAPH_TYPES:
            errors.append(f"Paragraph {idx}: invalid Type {p_type!r}")
        if p.find("Text") is None:
            errors.append(f"Paragraph {idx}: missing <Text> child")

    return errors


def _read_paragraph_text_and_notes(p: ET.Element) -> tuple[str, list[str]]:
    texts = [t.text or "" for t in p.findall("Text")]
    notes: list[str] = []
    for sn in p.findall("ScriptNote"):
        for snp in sn.findall("Paragraph"):
            for snt in snp.findall("Text"):
                if snt.text and snt.text.strip():
                    notes.append(snt.text.strip())
    return "".join(texts), notes


def import_fdx(xml_str: str, source_path: str | None = None) -> FountainDocument:
    """Import a Final Draft XML (.fdx) document back into a FountainDocument AST."""
    root = ET.fromstring(xml_str)
    title_fields: dict[str, list[str]] = {}
    tp_content = root.find("TitlePage/Content")
    if tp_content is not None:
        for p in tp_content.findall("Paragraph"):
            key = p.attrib.get("TitleKey")
            txt, _ = _read_paragraph_text_and_notes(p)
            if key:
                vals = title_fields.setdefault(key, [])
                if txt or vals:
                    vals.append(txt)

    scenes: list[SceneNode] = []
    current_scene = SceneNode(scene_index=0, scene_id="S000", slugline=None, elements=[])
    scene_counter = 0

    def _flush() -> None:
        if current_scene.slugline is not None or current_scene.elements:
            scenes.append(current_scene)

    def _consume_dialogue_sequence(paragraphs: list[ET.Element], start_idx: int, dual: bool) -> tuple[DialogueBlock, int]:
        cue_p = paragraphs[start_idx]
        cue_txt, cue_notes = _read_paragraph_text_and_notes(cue_p)
        ext: str | None = None
        char_name = cue_txt.strip()
        if "(" in char_name and char_name.endswith(")"):
            idx_l = char_name.rfind("(")
            ext = char_name[idx_l + 1 : -1].strip()
            char_name = char_name[:idx_l].strip()

        lines: list[DialogueLine] = []
        j = start_idx + 1
        while j < len(paragraphs):
            pt = paragraphs[j].attrib.get("Type")
            if pt not in {"Parenthetical", "Dialogue"}:
                break
            lt, _ = _read_paragraph_text_and_notes(paragraphs[j])
            lines.append(DialogueLine(text=lt, is_parenthetical=(pt == "Parenthetical")))
            j += 1

        blk = DialogueBlock(
            character=char_name,
            character_raw=f"{cue_txt.strip()} ^" if dual else cue_txt.strip(),
            extension=ext,
            lines=lines,
            dual=dual,
            notes=cue_notes,
        )
        return blk, j

    content = root.find("Content")
    paragraphs = list(content.findall("Paragraph")) if content is not None else []
    idx = 0
    while idx < len(paragraphs):
        p = paragraphs[idx]
        dd = p.find("DualDialogue")
        if dd is not None:
            dd_ps = list(dd.findall("Paragraph"))
            d_idx = 0
            speaker_num = 0
            while d_idx < len(dd_ps):
                if dd_ps[d_idx].attrib.get("Type") == "Character":
                    blk, d_idx = _consume_dialogue_sequence(dd_ps, d_idx, dual=(speaker_num > 0))
                    current_scene.elements.append(blk)
                    speaker_num += 1
                else:
                    d_idx += 1
            idx += 1
            continue

        p_type = p.attrib.get("Type", "Action")
        txt, notes = _read_paragraph_text_and_notes(p)

        if p_type == "Scene Heading":
            _flush()
            scene_counter += 1
            slug = _parse_slugline(txt, notes=notes)
            if slug is None:
                slug = Slugline(raw=txt, location=txt, notes=notes, is_forced=True)
            if p.attrib.get("Number"):
                slug.scene_number = p.attrib["Number"]
            if p.attrib.get("Forced") == "Yes":
                slug.is_forced = True
            if p.attrib.get("Flashback") == "Yes":
                slug.is_flashback = True
            current_scene = SceneNode(
                scene_index=scene_counter,
                scene_id=f"S{scene_counter:03d}",
                slugline=slug,
                elements=[],
                notes=list(notes),
            )
            idx += 1
        elif p_type == "Character":
            blk, idx = _consume_dialogue_sequence(paragraphs, idx, dual=False)
            current_scene.elements.append(blk)
        elif p_type == "Action":
            current_scene.elements.append(
                ActionBlock(text=txt, is_centered=(p.attrib.get("Alignment") == "Center"), notes=notes)
            )
            idx += 1
        elif p_type == "Transition":
            current_scene.elements.append(
                Transition(text=txt, is_forced=(p.attrib.get("Forced") == "Yes"))
            )
            idx += 1
        elif p_type == "General":
            f_kind = p.attrib.get("FountainKind")
            if f_kind == "section":
                current_scene.elements.append(
                    SectionHeading(level=int(p.attrib.get("Level") or 1), text=txt)
                )
            elif f_kind == "synopsis":
                current_scene.elements.append(Synopsis(text=txt))
            elif f_kind == "page_break":
                current_scene.elements.append(PageBreak())
            else:
                current_scene.elements.append(ActionBlock(text=txt, notes=notes))
            idx += 1
        else:
            current_scene.elements.append(ActionBlock(text=txt, notes=notes))
            idx += 1

    _flush()
    return FountainDocument(title_page=TitlePage(fields=title_fields), scenes=scenes, source_path=source_path)
