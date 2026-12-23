"""Unit tests for deterministic Overlord set_id syncing."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from scripts.feature_writer.cli import main as cli_main
from scripts.feature_writer.fountain.set_id_sync import sync_project_set_ids


def _build_fixture(
    root: Path,
    *,
    with_set_spec: bool = True,
    create_blends: bool = True,
) -> tuple[Path, Path, Path, Path]:
    proj = root / "proj"
    (proj / "state").mkdir(parents=True)
    (proj / "exports" / "episodes").mkdir(parents=True)
    sets_dir = root / "sets"
    sets_dir.mkdir(parents=True)
    catalog_path = root / "standing_sets_catalog.json"

    if create_blends:
        (sets_dir / "penthouse_suite_1010_anniversary_salon.blend").write_bytes(b"blend1")
        (sets_dir / "concierge_night_manager_back_office.blend").write_bytes(b"blend2")
        # Backup copy with spaces/parens should never be picked up as a slugified ID
        (sets_dir / "penthouse_suite_1010_anniversary_salon (Copy).blend").write_bytes(b"copy")

    catalog_path.write_text(
        json.dumps(
            {
                "sets": {
                    "hotel_room": {"set_id": "hotel_room"},
                    "executive_office": {"set_id": "executive_office"},
                }
            }
        ),
        encoding="utf-8",
    )

    entities = {
        "characters": {"char_hannah": {"name": "Hannah"}},
        "locations": {
            "anniversary_suite": {
                "loc_id": "anniversary_suite",
                "canonical_name": "Penthouse Suite 1010 — Anniversary Salon",
                "nss_set_id": "hotel_room",
            },
            "concierge_back_office": {
                "loc_id": "concierge_back_office",
                "canonical_name": "Concierge & Night Manager Back Office",
                "nss_set_id": "executive_office",
            },
        },
        # Prop intentionally shares a loc_id-like key to verify props are untouched.
        "props": {
            "service_elevator": {
                "prop_id": "service_elevator",
                "name": "Wine bottle",
                "nss_set_id": "elevator",
            }
        },
    }
    (proj / "state" / "entities.json").write_text(json.dumps(entities, indent=2) + "\n", encoding="utf-8")

    nss_text = (
        "Title: Test Ep 1\n"
        "Format: NoosphereScreenplay v0.2\n\n"
        "/*== CAST ==\n"
        "@HANNAH\n"
        "  age: 42\n\n"
        "== PROPS ==\n"
        "$DEED: A deed.\n"
        "  set_id: should_not_touch_in_props\n\n"
        "== ZONES ==\n"
        "{table_zone}\n"
        "  posture: seated\n\n"
        "== SETS ==\n"
        "#PENTHOUSE_SUITE_1010_ANNIVERSARY_SALON\n"
        "  slug: INT. Penthouse Suite 1010 — Anniversary Salon - NIGHT\n"
        "  set_id: hotel_room\n"
        "  desc: Rainy suite.\n\n"
        "#CONCIERGE_NIGHT_MANAGER_BACK_OFFICE\n"
        "  slug: INT. Concierge & Night Manager Back Office - NIGHT\n"
        "  set_id: executive_office\n"
        "  desc: Moody office.\n\n"
        "== SERIES ==\n"
        "  series_id: test_series\n"
        "  episode: 1\n\n"
        "==*/\n\n"
        "#PENTHOUSE_SUITE_1010_ANNIVERSARY_SALON\n\n"
        ">> ep01_ch01_beat_1\n"
        "  blocking:\n"
        "    @HANNAH: {table_zone} seated\n"
        "HANNAH\n"
        "The manifest literally says set_id: hotel_room right here.\n"
    )
    (proj / "exports" / "episodes" / "ep01.nss.md").write_text(nss_text, encoding="utf-8")

    manifest = {
        "title": "Test Series",
        "asset_summary": {
            "standing_sets": [
                {
                    "loc_id": "anniversary_suite",
                    "canonical_name": "Penthouse Suite 1010 — Anniversary Salon",
                    "set_id": "hotel_room",
                    "in_catalog": True,
                },
                {
                    "loc_id": "concierge_back_office",
                    "canonical_name": "Concierge & Night Manager Back Office",
                    "set_id": "executive_office",
                    "in_catalog": True,
                },
            ]
        },
    }
    (proj / "exports" / "season_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    set_spec_path = root / "set_spec.json"
    if with_set_spec:
        set_spec_path.write_text(
            json.dumps(
                {
                    "set_id": "penthouse_suite_1010_anniversary_salon",
                    "layout_blueprint": "hotel_room",
                    "sets": [
                        {
                            "set_id": "penthouse_suite_1010_anniversary_salon",
                            "layout_blueprint": "hotel_room",
                            "slug": "INT. Penthouse Suite 1010 — Anniversary Salon - NIGHT",
                        },
                        {
                            "set_id": "concierge_night_manager_back_office",
                            "layout_blueprint": "executive_office",
                            "slug": "INT. Concierge & Night Manager Back Office - NIGHT",
                        },
                    ],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    return proj, set_spec_path, sets_dir, catalog_path


class TestSyncSetIds(unittest.TestCase):
    def test_sync_with_set_spec_updates_entities_nss_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj, spec_path, sets_dir, cat_path = _build_fixture(Path(tmp))
            ep_path = proj / "exports" / "episodes" / "ep01.nss.md"
            original_body = ep_path.read_text(encoding="utf-8").split("==*/\n", 1)[1]

            res = sync_project_set_ids(
                proj,
                set_spec_paths=[spec_path],
                sets_dir=sets_dir,
                catalog_path=cat_path,
            )

            self.assertEqual(len(res["entities_updated"]), 2)
            self.assertEqual(res["nss_replacements"], 2)
            self.assertEqual(len(res["manifest_updated"]), 2)
            self.assertEqual(res["skipped_unbuilt"], [])
            self.assertEqual(res["warnings"], [])

            entities = json.loads((proj / "state" / "entities.json").read_text(encoding="utf-8"))
            self.assertEqual(
                entities["locations"]["anniversary_suite"]["nss_set_id"],
                "penthouse_suite_1010_anniversary_salon",
            )
            self.assertEqual(
                entities["locations"]["concierge_back_office"]["nss_set_id"],
                "concierge_night_manager_back_office",
            )
            # Props must never be touched.
            self.assertEqual(entities["props"]["service_elevator"]["nss_set_id"], "elevator")

            updated_nss = ep_path.read_text(encoding="utf-8")
            self.assertIn("  set_id: penthouse_suite_1010_anniversary_salon\n", updated_nss)
            self.assertIn("  set_id: concierge_night_manager_back_office\n", updated_nss)
            self.assertIn("  set_id: should_not_touch_in_props\n", updated_nss)
            # Body and enrichment lines must be byte-identical.
            updated_body = updated_nss.split("==*/\n", 1)[1]
            self.assertEqual(updated_body, original_body)

            manifest = json.loads((proj / "exports" / "season_manifest.json").read_text(encoding="utf-8"))
            s0, s1 = manifest["asset_summary"]["standing_sets"]
            self.assertEqual(s0["set_id"], "penthouse_suite_1010_anniversary_salon")
            self.assertTrue(s0["in_catalog"])
            self.assertEqual(s1["set_id"], "concierge_night_manager_back_office")
            self.assertTrue(s1["in_catalog"])

    def test_sync_without_set_spec_auto_matches_disk_blends(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj, _, sets_dir, cat_path = _build_fixture(Path(tmp), with_set_spec=False)
            res = sync_project_set_ids(proj, sets_dir=sets_dir, catalog_path=cat_path)
            self.assertEqual(len(res["entities_updated"]), 2)
            self.assertEqual(res["nss_replacements"], 2)
            self.assertEqual(len(res["manifest_updated"]), 2)
            self.assertEqual(res["skipped_unbuilt"], [])

    def test_dry_run_makes_no_writes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj, spec_path, sets_dir, cat_path = _build_fixture(Path(tmp))
            entities_before = (proj / "state" / "entities.json").read_text(encoding="utf-8")
            nss_before = (proj / "exports" / "episodes" / "ep01.nss.md").read_text(encoding="utf-8")
            manifest_before = (proj / "exports" / "season_manifest.json").read_text(encoding="utf-8")

            res = sync_project_set_ids(
                proj,
                set_spec_paths=[spec_path],
                sets_dir=sets_dir,
                catalog_path=cat_path,
                dry_run=True,
            )

            self.assertTrue(res["dry_run"])
            self.assertEqual(len(res["entities_updated"]), 2)
            self.assertEqual(res["nss_replacements"], 2)
            self.assertEqual(len(res["manifest_updated"]), 2)
            self.assertEqual((proj / "state" / "entities.json").read_text(encoding="utf-8"), entities_before)
            self.assertEqual((proj / "exports" / "episodes" / "ep01.nss.md").read_text(encoding="utf-8"), nss_before)
            self.assertEqual((proj / "exports" / "season_manifest.json").read_text(encoding="utf-8"), manifest_before)

    def test_unbuilt_set_id_skipped_unless_allow_unbuilt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj, spec_path, sets_dir, cat_path = _build_fixture(Path(tmp), create_blends=False)
            res_default = sync_project_set_ids(
                proj,
                set_spec_paths=[spec_path],
                sets_dir=sets_dir,
                catalog_path=cat_path,
            )
            self.assertEqual(res_default["entities_updated"], [])
            self.assertEqual(res_default["nss_replacements"], 0)
            self.assertEqual(res_default["manifest_updated"], [])
            self.assertGreaterEqual(len(res_default["skipped_unbuilt"]), 2)
            entities_after = json.loads((proj / "state" / "entities.json").read_text(encoding="utf-8"))
            self.assertEqual(entities_after["locations"]["anniversary_suite"]["nss_set_id"], "hotel_room")

            res_allowed = sync_project_set_ids(
                proj,
                set_spec_paths=[spec_path],
                sets_dir=sets_dir,
                catalog_path=cat_path,
                allow_unbuilt=True,
            )
            self.assertEqual(res_allowed["skipped_unbuilt"], [])
            self.assertEqual(len(res_allowed["entities_updated"]), 2)
            self.assertEqual(res_allowed["nss_replacements"], 2)
            self.assertEqual(len(res_allowed["manifest_updated"]), 2)

    def test_idempotent_second_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj, spec_path, sets_dir, cat_path = _build_fixture(Path(tmp))
            first = sync_project_set_ids(
                proj, set_spec_paths=[spec_path], sets_dir=sets_dir, catalog_path=cat_path
            )
            self.assertEqual(first["nss_replacements"], 2)
            second = sync_project_set_ids(
                proj, set_spec_paths=[spec_path], sets_dir=sets_dir, catalog_path=cat_path
            )
            self.assertEqual(second["entities_updated"], [])
            self.assertEqual(second["nss_files_updated"], [])
            self.assertEqual(second["nss_replacements"], 0)
            self.assertEqual(second["manifest_updated"], [])

    def test_cli_sync_set_ids_subcommand(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj, spec_path, sets_dir, cat_path = _build_fixture(Path(tmp))
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli_main(
                    [
                        "sync-set-ids",
                        str(proj),
                        "--set-spec",
                        str(spec_path),
                        "--sets-dir",
                        str(sets_dir),
                        "--catalog",
                        str(cat_path),
                        "--dry-run",
                    ]
                )
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["dry_run"])
            self.assertEqual(len(payload["entities_updated"]), 2)
            self.assertEqual(payload["nss_replacements"], 2)
            self.assertEqual(len(payload["manifest_updated"]), 2)


if __name__ == "__main__":
    unittest.main()
