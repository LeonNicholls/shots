"""Deterministic 12pt Courier screenplay paginator and eighths calculator."""

from __future__ import annotations

import textwrap
from dataclasses import dataclass, field
from typing import Any

from .ast_types import (
    ActionBlock,
    DialogueBlock,
    FountainDocument,
    PageBreak,
    SceneNode,
    Transition,
)

LINES_PER_PAGE = 55
ACTION_WIDTH = 60
SLUGLINE_WIDTH = 60
CHARACTER_WIDTH = 38
DIALOGUE_WIDTH = 35
PARENTHETICAL_WIDTH = 25
TRANSITION_WIDTH = 60


@dataclass
class DialogueSplitMarker:
    scene_id: str
    character: str
    page_number: int
    top_marker: str = "(MORE)"
    continuation_marker: str = "(CONT'D)"

    def to_dict(self) -> dict[str, Any]:
        return {
            "scene_id": self.scene_id,
            "character": self.character,
            "page_number": self.page_number,
            "top_marker": self.top_marker,
            "continuation_marker": self.continuation_marker,
        }


@dataclass
class ScenePageStats:
    scene_id: str
    scene_index: int
    page_start: int
    page_end: int
    line_count: int
    eighths: int
    page_weight: float
    action_lines: int
    dialogue_lines: int
    dialogue_words: int
    dense_action_blocks: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "scene_id": self.scene_id,
            "scene_index": self.scene_index,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "line_count": self.line_count,
            "eighths": self.eighths,
            "page_weight": round(self.page_weight, 3),
            "action_lines": self.action_lines,
            "dialogue_lines": self.dialogue_lines,
            "dialogue_words": self.dialogue_words,
            "dense_action_blocks": self.dense_action_blocks,
        }


@dataclass
class PaginationReport:
    total_pages: int
    total_lines: int
    total_eighths: int
    total_action_lines: int
    total_dialogue_lines: int
    total_dialogue_words: int
    dense_action_count: int
    character_word_shares: dict[str, int] = field(default_factory=dict)
    scene_stats: list[ScenePageStats] = field(default_factory=list)
    dialogue_splits: list[DialogueSplitMarker] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_pages": self.total_pages,
            "total_lines": self.total_lines,
            "total_eighths": self.total_eighths,
            "total_action_lines": self.total_action_lines,
            "total_dialogue_lines": self.total_dialogue_lines,
            "total_dialogue_words": self.total_dialogue_words,
            "dense_action_count": self.dense_action_count,
            "character_word_shares": dict(self.character_word_shares),
            "scene_stats": [s.to_dict() for s in self.scene_stats],
            "dialogue_splits": [m.to_dict() for m in self.dialogue_splits],
        }


def _wrap_count(text: str, width: int) -> int:
    if not text.strip():
        return 0
    lines = textwrap.wrap(text.strip(), width=width, break_long_words=True, break_on_hyphens=True)
    return max(1, len(lines))


def paginate_document(doc: FountainDocument) -> PaginationReport:
    """Paginate a FountainDocument at standard 12pt Courier density (55 lines/page)."""
    current_page = 1
    line_on_page = 0
    total_lines = 0
    total_action_lines = 0
    total_dialogue_lines = 0
    total_dialogue_words = 0
    dense_action_count = 0
    char_words: dict[str, int] = {}
    scene_stats: list[ScenePageStats] = []
    dialogue_splits: list[DialogueSplitMarker] = []

    def _advance(n_lines: int) -> None:
        nonlocal current_page, line_on_page, total_lines
        for _ in range(n_lines):
            if line_on_page >= LINES_PER_PAGE:
                current_page += 1
                line_on_page = 0
            line_on_page += 1
            total_lines += 1

    def _force_page_break() -> None:
        nonlocal current_page, line_on_page
        if line_on_page > 0:
            current_page += 1
            line_on_page = 0

    for scene in doc.scenes:
        scene_lines = 0
        scene_action_lines = 0
        scene_dialogue_lines = 0
        scene_dialogue_words = 0
        scene_dense_blocks = 0

        # Ensure slugline isn't orphaned on the very last line of a page
        if scene.slugline is not None and line_on_page >= LINES_PER_PAGE - 2:
            _force_page_break()

        page_start = current_page

        if scene.slugline is not None:
            slug_lines = _wrap_count(scene.slugline.raw, SLUGLINE_WIDTH) + 1
            _advance(slug_lines)
            scene_lines += slug_lines

        for el in scene.elements:
            if isinstance(el, PageBreak):
                _force_page_break()
            elif isinstance(el, ActionBlock):
                wrapped = _wrap_count(el.text, ACTION_WIDTH)
                if wrapped > 4:
                    scene_dense_blocks += 1
                    dense_action_count += 1
                block_lines = wrapped + 1  # trailing blank line
                _advance(block_lines)
                scene_lines += block_lines
                scene_action_lines += wrapped
                total_action_lines += wrapped
            elif isinstance(el, DialogueBlock):
                cue_lines = _wrap_count(el.character_raw or el.character, CHARACTER_WIDTH)
                body_wrapped: list[int] = []
                words_here = 0
                for dl in el.lines:
                    w = PARENTHETICAL_WIDTH if dl.is_parenthetical else DIALOGUE_WIDTH
                    cnt = _wrap_count(dl.text, w)
                    body_wrapped.append(cnt)
                    if not dl.is_parenthetical:
                        words_here += len(dl.text.split())

                # Avoid orphaned character cue at page bottom
                if line_on_page + cue_lines >= LINES_PER_PAGE:
                    _force_page_break()

                _advance(cue_lines)
                scene_lines += cue_lines

                for cnt in body_wrapped:
                    if line_on_page + cnt > LINES_PER_PAGE and cnt < LINES_PER_PAGE:
                        dialogue_splits.append(
                            DialogueSplitMarker(
                                scene_id=scene.scene_id,
                                character=el.character,
                                page_number=current_page,
                            )
                        )
                        _advance(1)  # (MORE)
                        _force_page_break()
                        _advance(1)  # CHAR (CONT'D)
                        scene_lines += 2
                    _advance(cnt)
                    scene_lines += cnt
                    scene_dialogue_lines += cnt
                    total_dialogue_lines += cnt

                _advance(1)  # trailing blank line
                scene_lines += 1
                scene_dialogue_words += words_here
                total_dialogue_words += words_here
                char_words[el.character] = char_words.get(el.character, 0) + words_here
            elif isinstance(el, Transition):
                t_lines = _wrap_count(el.text, TRANSITION_WIDTH) + 1
                _advance(t_lines)
                scene_lines += t_lines

        page_end = current_page
        eighths = max(1, round(scene_lines / (LINES_PER_PAGE / 8.0)))
        scene_stats.append(
            ScenePageStats(
                scene_id=scene.scene_id,
                scene_index=scene.scene_index,
                page_start=page_start,
                page_end=page_end,
                line_count=scene_lines,
                eighths=eighths,
                page_weight=eighths / 8.0,
                action_lines=scene_action_lines,
                dialogue_lines=scene_dialogue_lines,
                dialogue_words=scene_dialogue_words,
                dense_action_blocks=scene_dense_blocks,
            )
        )

    total_pages = current_page if total_lines > 0 else 0
    total_eighths = sum(s.eighths for s in scene_stats)
    return PaginationReport(
        total_pages=total_pages,
        total_lines=total_lines,
        total_eighths=total_eighths,
        total_action_lines=total_action_lines,
        total_dialogue_lines=total_dialogue_lines,
        total_dialogue_words=total_dialogue_words,
        dense_action_count=dense_action_count,
        character_word_shares=dict(sorted(char_words.items(), key=lambda kv: (-kv[1], kv[0]))),
        scene_stats=scene_stats,
        dialogue_splits=dialogue_splits,
    )
