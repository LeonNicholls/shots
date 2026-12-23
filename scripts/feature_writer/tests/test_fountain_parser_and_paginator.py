"""Tests for Fountain AST parser, serializer, and 12pt Courier paginator."""

from __future__ import annotations

import unittest
from pathlib import Path

from scripts.feature_writer.fountain.ast_types import ActionBlock, DialogueBlock, Transition
from scripts.feature_writer.fountain.paginator import paginate_document
from scripts.feature_writer.fountain.parser import parse_fountain, serialize_fountain

REPO_ROOT = Path(__file__).resolve().parents[3]


class TestFountainParserAndPaginator(unittest.TestCase):
    def test_synthetic_edge_cases(self) -> None:
        src = (
            "Title: THE TEST SCRIPT\n"
            "Contact:\n"
            "    123 Studio Way\n"
            "    Burbank, CA\n\n"
            "> FADE IN:\n\n"
            "/* ignored boneyard comment\n"
            "with second line */\n"
            "INT. COURTROOM - NIGHT #12# [[STORYLINE FLASHBACKS]]\n\n"
            "A MAN\n\n"
            "He steps inside quietly.\n\n"
            "DOWNEY (V.O.)\n"
            "(quietly)\n\n"
            "You're lucky it's us.\n\n"
            "KAFFEE\n"
            "Did you order it?\n\n"
            "JESSEP ^\n"
            "You can't handle it.\n\n"
            "CUT TO:\n\n"
            ".HALLWAY OUTSIDE\n\n"
            "Silence.\n"
        )
        doc = parse_fountain(src)
        self.assertEqual(doc.title_page.get_first("Title"), "THE TEST SCRIPT")
        self.assertEqual(len(doc.title_page.fields["Contact"]), 2)
        # Scene 0 prelude + Scene 1 courtroom + Scene 2 forced hallway
        self.assertEqual(len(doc.scenes), 3)
        self.assertTrue(isinstance(doc.scenes[0].elements[0], Transition))

        s1 = doc.scenes[1]
        self.assertIsNotNone(s1.slugline)
        assert s1.slugline is not None
        self.assertEqual(s1.slugline.scene_number, "12")
        self.assertTrue(s1.slugline.is_flashback)
        # "A MAN" followed by blank line must stay ActionBlock, NOT DialogueBlock
        self.assertIsInstance(s1.elements[0], ActionBlock)
        self.assertEqual(s1.elements[0].text, "A MAN")
        # DOWNEY dialogue block absorbed line after blank parenthetical
        dialogues = [e for e in s1.elements if isinstance(e, DialogueBlock)]
        self.assertEqual([d.character for d in dialogues], ["DOWNEY", "KAFFEE", "JESSEP"])
        self.assertEqual(dialogues[0].extension, "V.O.")
        self.assertIn("You're lucky it's us.", dialogues[0].spoken_text)
        self.assertTrue(dialogues[2].dual)

        s2 = doc.scenes[2]
        assert s2.slugline is not None
        self.assertTrue(s2.slugline.is_forced)

        # Canonical round-trip preserves scene count and characters
        rt = parse_fountain(serialize_fountain(doc))
        self.assertEqual(len(rt.scenes), len(doc.scenes))
        self.assertEqual(rt.all_characters(), doc.all_characters())

    def test_pagination_dialogue_split_and_eighths(self) -> None:
        speech_lines = "\n".join(
            f"Sentence number {i} pushes the monologue carefully past the page break boundary."
            for i in range(1, 20)
        )
        body_actions = "\n\n".join(f"Action line {i}." for i in range(20))
        src = (
            "INT. ARCHIVE ROOM - DAY\n\n"
            f"{body_actions}\n\n"
            "ARCHIVIST\n"
            f"{speech_lines}\n"
        )
        doc = parse_fountain(src)
        pag = paginate_document(doc)
        self.assertGreaterEqual(pag.total_pages, 2)
        self.assertGreaterEqual(pag.scene_stats[0].eighths, 8)
        self.assertTrue(any(m.top_marker == "(MORE)" for m in pag.dialogue_splits))

    def test_real_workspace_features(self) -> None:
        expected_ranges = [
            ("scripts/AFewGoodMen.fountain", 85, 195),
            ("scripts/BigFish.fountain", 75, 195),
            ("scripts/ButchCassidyAndTheSundanceKid.fountain", 80, 195),
        ]
        for rel_path, min_pg, max_pg in expected_ranges:
            fpath = REPO_ROOT / rel_path
            doc = parse_fountain(fpath.read_text(encoding="utf-8"), source_path=str(fpath))
            pag = paginate_document(doc)
            self.assertGreaterEqual(pag.total_pages, min_pg, msg=f"{rel_path} pages={pag.total_pages}")
            self.assertLessEqual(pag.total_pages, max_pg, msg=f"{rel_path} pages={pag.total_pages}")
            self.assertGreater(len(doc.scenes), 30, msg=f"{rel_path} scenes={len(doc.scenes)}")
            self.assertGreater(len(doc.all_characters()), 10, msg=f"{rel_path} chars")

            rt = parse_fountain(serialize_fountain(doc))
            self.assertEqual(len(rt.scenes), len(doc.scenes), msg=f"{rel_path} round-trip scenes")

    def test_chained_character_cue_extensions_preserve_clean_character_name(self) -> None:
        src = (
            "INT. PRECINCT - DAY\n\n"
            "CHR-07 (V.O.) (CONT'D)\n"
            "Item three requires a name.\n\n"
            "MARA (V.O.)\n"
            "Single extension unchanged.\n"
        )
        doc = parse_fountain(src)
        cues = [el for sc in doc.scenes for el in sc.elements if hasattr(el, "character")]
        self.assertEqual(len(cues), 2)
        self.assertEqual(cues[0].character, "CHR-07")
        self.assertEqual(cues[0].extension, "V.O., CONT'D")
        self.assertEqual(cues[1].character, "MARA")
        self.assertEqual(cues[1].extension, "V.O.")


if __name__ == "__main__":
    unittest.main()
