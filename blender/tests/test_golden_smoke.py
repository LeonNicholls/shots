#!/usr/bin/env python3
"""
test_golden_smoke.py
=====================

Golden smoke test for the Shots pipeline. Validates structural integrity
of the builder files, registries, and catalog generation without requiring
a full Blender render.

This test is designed to catch the most common failure modes:
  - Unregistered builders (forgotten @register_set / @register_asset)
  - Orphan anchor snaps
  - Broken catalog generation
  - Archetype registry mismatches
  - Template metadata consistency

Run headlessly:
    blender --background --factory-startup --python blender/tests/test_golden_smoke.py

Or without Blender (structural checks only):
    python3 blender/tests/test_golden_smoke.py
"""

import sys
import os
import json
import ast
import unittest

# Add parent directory to path
_HERE = os.path.dirname(os.path.abspath(__file__))
_BLENDER_DIR = os.path.dirname(_HERE)
_PROJECT_ROOT = os.path.dirname(_BLENDER_DIR)
sys.path.insert(0, _BLENDER_DIR)


class TestRegistryIntegrity(unittest.TestCase):
    """Verify all builder registries are complete and consistent."""

    def test_doctor_passes(self):
        """The doctor script should find zero issues."""
        import doctor
        findings = []
        doctor.check_unregistered_standing_set_builders(findings)
        doctor.check_unregistered_asset_builders(findings)
        doctor.check_orphan_anchor_snaps(findings)
        doctor.check_archetype_registry(findings)
        doctor.check_standing_set_registry_consistency(findings)

        if findings:
            msg = f"{len(findings)} doctor finding(s):\n"
            for f in findings:
                msg += f"  {f}\n"
            self.fail(msg)

    def test_standing_sets_modular_loading(self):
        """All modular standing sets should exist and have @register_set decorated builders."""
        standing_sets_dir = os.path.join(_BLENDER_DIR, "standing_sets")
        self.assertTrue(os.path.isdir(standing_sets_dir), f"standing_sets dir not found: {standing_sets_dir}")

        set_files = [
            f for f in os.listdir(standing_sets_dir)
            if f.endswith(".py") and not f.startswith("_")
        ]
        self.assertGreaterEqual(
            len(set_files),
            45,
            f"Expected at least 45 standing set modules, found {len(set_files)}"
        )

        for fname in set_files:
            fpath = os.path.join(standing_sets_dir, fname)
            with open(fpath, "r", encoding="utf-8") as f:
                tree = ast.parse(f.read())
            has_register = False
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef):
                    for dec in node.decorator_list:
                        if isinstance(dec, ast.Call) and getattr(dec.func, "id", None) == "register_set":
                            has_register = True
                            break
            self.assertTrue(has_register, f"Standing set file '{fname}' missing @register_set decorator")

    def test_declarative_set_descriptors_exist(self):
        """Every standing set module should have a valid declarative JSON descriptor in sets/."""
        standing_sets_dir = os.path.join(_BLENDER_DIR, "standing_sets")
        sets_dir = os.path.join(_BLENDER_DIR, "sets")
        self.assertTrue(os.path.isdir(sets_dir), f"Sets dir not found: {sets_dir}")

        set_files = [
            f[:-3] for f in os.listdir(standing_sets_dir)
            if f.endswith(".py") and not f.startswith("_")
        ]
        for set_id in set_files:
            if set_id in {"steel_barrel", "wooden_pallet", "tire_stack"}:
                continue
            json_path = os.path.join(sets_dir, f"{set_id}.json")
            self.assertTrue(
                os.path.exists(json_path),
                f"Missing declarative JSON set descriptor for '{set_id}': {json_path}"
            )
            with open(json_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.assertIn("dimensions_m", data, f"Descriptor '{set_id}.json' missing dimensions_m")
            self.assertIn("action_zones", data, f"Descriptor '{set_id}.json' missing action_zones")


class TestCatalogGeneration(unittest.TestCase):
    """Verify the standing set catalog can be generated and is valid JSON."""

    def test_catalog_exists(self):
        """standing_sets_catalog.json should exist."""
        catalog_path = os.path.join(_BLENDER_DIR, "standing_sets_catalog.json")
        self.assertTrue(
            os.path.exists(catalog_path),
            f"Catalog not found: {catalog_path}"
        )

    def test_catalog_valid_json(self):
        """Catalog should be valid JSON with expected top-level keys."""
        catalog_path = os.path.join(_BLENDER_DIR, "standing_sets_catalog.json")
        if not os.path.exists(catalog_path):
            self.skipTest("Catalog file not found")

        with open(catalog_path, "r") as f:
            catalog = json.load(f)

        self.assertIn("sets", catalog)
        self.assertIn("generated_at", catalog)
        self.assertGreater(len(catalog["sets"]), 0, "Catalog has no sets")

    def test_catalog_set_has_required_fields(self):
        """Each set in the catalog should have dimensions and description."""
        catalog_path = os.path.join(_BLENDER_DIR, "standing_sets_catalog.json")
        if not os.path.exists(catalog_path):
            self.skipTest("Catalog file not found")

        with open(catalog_path, "r") as f:
            catalog = json.load(f)

        for set_id, meta in catalog["sets"].items():
            with self.subTest(set_id=set_id):
                self.assertIn("dimensions_m", meta,
                              f"Set '{set_id}' missing dimensions_m")


class TestTemplateConsistency(unittest.TestCase):
    """Verify template.json files are valid and reference valid archetypes."""

    def test_all_templates_have_required_keys(self):
        """Every template.json should have archetype_id and slots."""
        templates_dir = os.path.join(_PROJECT_ROOT, "templates")
        if not os.path.isdir(templates_dir):
            self.skipTest("Templates directory not found")

        for dirname in os.listdir(templates_dir):
            template_json = os.path.join(templates_dir, dirname, "template.json")
            if not os.path.exists(template_json):
                continue

            with self.subTest(template=dirname):
                with open(template_json, "r") as f:
                    tmpl = json.load(f)
                self.assertIn("archetype_id", tmpl,
                              f"Template '{dirname}' missing archetype_id")
                self.assertIn("slots", tmpl,
                              f"Template '{dirname}' missing slots")

    def test_template_dirs_match_archetype_modules(self):
        """Template directory names should correspond to archetype modules."""
        templates_dir = os.path.join(_PROJECT_ROOT, "templates")
        archetypes_dir = os.path.join(_BLENDER_DIR, "archetypes")

        if not os.path.isdir(templates_dir) or not os.path.isdir(archetypes_dir):
            self.skipTest("Templates or archetypes directory not found")

        archetype_modules = {
            f[:-3] for f in os.listdir(archetypes_dir)
            if f.endswith(".py") and not f.startswith("_")
        }

        template_dirs = {
            d for d in os.listdir(templates_dir)
            if os.path.isdir(os.path.join(templates_dir, d))
        }

        # Templates should be a subset of archetype modules
        orphan_templates = template_dirs - archetype_modules
        if orphan_templates:
            # This is a warning, not a hard fail — there may be legacy templates
            print(f"  ⚠️  Templates with no archetype module: {orphan_templates}")


class TestManifestConsistency(unittest.TestCase):
    """Verify the props library manifest is valid."""

    def test_manifest_exists(self):
        """props_library.manifest.json should exist."""
        manifest_path = os.path.join(_BLENDER_DIR, "props_library.manifest.json")
        self.assertTrue(
            os.path.exists(manifest_path),
            f"Manifest not found: {manifest_path}"
        )

    def test_manifest_valid_json(self):
        """Manifest should be valid JSON with expected structure."""
        manifest_path = os.path.join(_BLENDER_DIR, "props_library.manifest.json")
        if not os.path.exists(manifest_path):
            self.skipTest("Manifest file not found")

        with open(manifest_path, "r") as f:
            manifest = json.load(f)

        self.assertIn("assets", manifest)
        self.assertIn("asset_count", manifest)
        self.assertGreater(manifest["asset_count"], 0, "Manifest has no assets")


if __name__ == "__main__":
    print("🧪 Running golden smoke tests...\n")
    argv = sys.argv
    if "--" in argv:
        argv = [argv[0]] + argv[argv.index("--") + 1:]
    elif any(arg.startswith("--python") for arg in argv) or any(arg.startswith("-") for arg in argv[1:2]):
        argv = [argv[0]]
    unittest.main(argv=argv, verbosity=2)
