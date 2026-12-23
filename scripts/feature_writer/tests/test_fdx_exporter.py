"""Tests for lossless Final Draft XML (.fdx) export, validation, and import."""

from __future__ import annotations

import unittest
import xml.etree.ElementTree as ET

from scripts.feature_writer.fountain.ast_types import DialogueBlock
from scripts.feature_writer.fountain.fdx_exporter import export_fdx, import_fdx, validate_fdx_xml
from scripts.feature_writer.fountain.paginator import paginate_document
from scripts.feature_writer.fountain.parser import parse_fountain


class TestFdxExporter(unittest.TestCase):
    def test_fdx_export_validate_and_roundtrip(self) -> None:
        src = (
            "Title: GLASS HOUSE\n"
            "Author: Test Writer\n\n"
            "# ACT I\n\n"
            "= Opening confrontation.\n\n"
            "INT. GLASS OFFICE - NIGHT #4A# [[KEY SCENE]]\n\n"
            "Rain lashes the east window.\n\n"
            "ELENA (V.O.)\n"
            "(calm)\n"
            "We never signed that.\n\n"
            "MARCUS ^\n"
            "Look at page four.\n\n"
            "CUT TO:\n"
        )
        doc = parse_fountain(src)
        pag = paginate_document(doc)
        xml_str = export_fdx(doc, pagination=pag, watermark="DRAFT PREVIEW")
        self.assertEqual(validate_fdx_xml(xml_str), [])

        root = ET.fromstring(xml_str)
        self.assertIsNotNone(root.find(".//DualDialogue"))
        self.assertIsNotNone(root.find(".//ScriptNote"))
        self.assertIsNotNone(root.find("./HeaderAndFooter/Header"))

        restored = import_fdx(xml_str)
        self.assertEqual(restored.title_page.get_first("Title"), "GLASS HOUSE")
        self.assertEqual(len(restored.scenes), len(doc.scenes))
        orig_dialogues = [e for e in doc.scenes[1].elements if isinstance(e, DialogueBlock)]
        rest_dialogues = [e for e in restored.scenes[1].elements if isinstance(e, DialogueBlock)]
        self.assertEqual([d.character for d in rest_dialogues], [d.character for d in orig_dialogues])
        self.assertTrue(rest_dialogues[1].dual)
        self.assertEqual(restored.scenes[1].slugline.scene_number, "4A")  # type: ignore[union-attr]
        self.assertIn("KEY SCENE", restored.scenes[1].slugline.notes)  # type: ignore[union-attr]


if __name__ == "__main__":
    unittest.main()
