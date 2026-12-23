#!/usr/bin/env python3
"""
test_generate_catalog.py
========================
Tests for generate_catalog.py non-destructive merge logic, manual edit preservation,
and dimension updates.
"""

import os
import sys
import json
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_BLENDER_DIR = os.path.dirname(_HERE)
_ASSETS_DIR = os.path.join(_BLENDER_DIR, "assets")
sys.path.insert(0, _ASSETS_DIR)

from generate_catalog import classify_asset, merge_entry, load_existing_catalog


class TestCatalogMergeLogic(unittest.TestCase):
    """Verify that manual edits in asset_catalog.json are strictly preserved."""

    def test_classify_asset_default(self):
        cat, tags = classify_asset("car1.glb", "light green pickup car")
        self.assertEqual(cat, "vehicle")
        self.assertIn("car", tags)
        self.assertIn("vehicle", tags)

        cat_chair, tags_chair = classify_asset("chair_wood.glb", "wooden office chair")
        self.assertEqual(cat_chair, "seating")
        self.assertIn("seating", tags_chair)

    def test_merge_existing_entry_preserves_manual_edits(self):
        """Manual edits to category, tags, description, and custom fields must NOT be overwritten."""
        existing = {
            "filename": "car1.glb",
            "description": "Customized 1970s green pickup truck",
            "category": "vintage_vehicle",
            "tags": ["1970s", "custom_tag", "vintage"],
            "dimensions_m": [1.0, 1.0, 1.0],
            "custom_field": "keep_this_data",
        }
        new_dimensions = [2.068, 1.698, 5.18]

        merged, is_preserved = merge_entry(
            existing_entry=existing,
            filename="car1.glb",
            description="default description from txt",
            dimensions=new_dimensions,
        )

        self.assertTrue(is_preserved)
        # Category must remain the manual edit
        self.assertEqual(merged["category"], "vintage_vehicle")
        # Tags must remain the manual edit
        self.assertEqual(merged["tags"], ["1970s", "custom_tag", "vintage"])
        # Description must remain the manual edit
        self.assertEqual(merged["description"], "Customized 1970s green pickup truck")
        # Custom field must be preserved
        self.assertEqual(merged["custom_field"], "keep_this_data")
        # Dimensions must be updated from GLB
        self.assertEqual(merged["dimensions_m"], new_dimensions)

    def test_merge_new_asset_derives_defaults(self):
        """New assets without prior catalog entries should derive category and tags automatically."""
        new_dimensions = [0.85, 0.90, 0.95]
        merged, is_preserved = merge_entry(
            existing_entry=None,
            filename="leather_armchair.glb",
            description="brown leather armchair",
            dimensions=new_dimensions,
        )

        self.assertFalse(is_preserved)
        self.assertEqual(merged["filename"], "leather_armchair.glb")
        self.assertEqual(merged["category"], "seating")
        self.assertIn("seating", merged["tags"])
        self.assertEqual(merged["dimensions_m"], new_dimensions)

    def test_merge_fallback_for_empty_fields(self):
        """If an existing entry has empty category or tags, safe defaults should be populated."""
        existing = {
            "filename": "standing_lamp.glb",
            "description": "tall brass lamp",
            "category": "",
            "tags": [],
            "dimensions_m": [0.0, 0.0, 0.0],
        }
        new_dimensions = [0.4, 0.4, 1.6]
        merged, is_preserved = merge_entry(
            existing_entry=existing,
            filename="standing_lamp.glb",
            description="tall brass lamp",
            dimensions=new_dimensions,
        )

        self.assertTrue(is_preserved)
        self.assertEqual(merged["category"], "lighting")
        self.assertIn("lighting", merged["tags"])
        self.assertEqual(merged["dimensions_m"], new_dimensions)

    def test_load_existing_catalog_json(self):
        """Test loading a catalog file."""
        sample_catalog = {
            "assets": [
                {
                    "filename": "Test1.glb",
                    "description": "Test item 1",
                    "category": "decor",
                    "tags": ["decor", "test"],
                    "dimensions_m": [0.1, 0.2, 0.3],
                }
            ]
        }
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as tf:
            json.dump(sample_catalog, tf)
            temp_path = tf.name

        try:
            loaded = load_existing_catalog(temp_path)
            self.assertIn("test1.glb", loaded)
            self.assertEqual(loaded["test1.glb"]["category"], "decor")
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    def test_full_roundtrip_merge(self):
        """Simulate catalog update where existing entries keep manual edits and new entries are added."""
        existing_catalog = {
            "custom_chair.glb": {
                "filename": "custom_chair.glb",
                "description": "a royal golden throne",
                "category": "throne",
                "tags": ["royal", "gold"],
                "dimensions_m": [1.0, 1.0, 2.0],
                "custom_prop": True,
            }
        }

        # New and existing entries to process
        entries_to_process = [
            ("custom_chair.glb", "description in txt should be ignored because existing description exists"),
            ("new_table.glb", "wooden coffee table"),
            ("new_table.glb", "duplicate line should be deduplicated"),
        ]

        # Simulated dimensions extracted from GLB files
        mock_glb_dimensions = {
            "custom_chair.glb": [1.12, 1.05, 2.21],
            "new_table.glb": [1.20, 0.60, 0.45],
        }

        catalog_entries = []
        processed_filenames = set()
        preserved_count = 0
        new_count = 0

        for filename, description in entries_to_process:
            file_lower = filename.lower()
            if file_lower in processed_filenames:
                continue
            processed_filenames.add(file_lower)

            dimensions = mock_glb_dimensions[filename]
            existing_entry = existing_catalog.get(file_lower)
            merged_entry, is_preserved = merge_entry(existing_entry, filename, description, dimensions)
            catalog_entries.append(merged_entry)
            if is_preserved:
                preserved_count += 1
            else:
                new_count += 1

        self.assertEqual(preserved_count, 1)
        self.assertEqual(new_count, 1)
        self.assertEqual(len(catalog_entries), 2)

        # Verify preserved entry
        chair_entry = next(e for e in catalog_entries if e["filename"] == "custom_chair.glb")
        self.assertEqual(chair_entry["category"], "throne")
        self.assertEqual(chair_entry["tags"], ["royal", "gold"])
        self.assertEqual(chair_entry["description"], "a royal golden throne")
        self.assertEqual(chair_entry["custom_prop"], True)
        self.assertEqual(chair_entry["dimensions_m"], [1.12, 1.05, 2.21])

        # Verify newly added entry
        table_entry = next(e for e in catalog_entries if e["filename"] == "new_table.glb")
        self.assertEqual(table_entry["category"], "table")
        self.assertIn("table", table_entry["tags"])
        self.assertIn("coffee", table_entry["tags"])
        self.assertEqual(table_entry["dimensions_m"], [1.20, 0.60, 0.45])


if __name__ == "__main__":
    unittest.main()
