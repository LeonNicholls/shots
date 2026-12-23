"""Tests for NSS v0.2 and Project Overlord exporter bridge."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.feature_writer.cli import main as cli_main
from scripts.feature_writer.engine.architect import ShowrunnerArchitect
from scripts.feature_writer.fountain.nss_exporter import (
    _format_zone_dicts,
    _sanitize_prop_prompt,
    _should_place_held,
    consolidate_world_locations,
    consolidate_world_props,
    export_episode_to_nss,
    export_overlord_set_specs,
    export_scene_to_nss,
)
from scripts.feature_writer.fountain.parser import parse_fountain
from scripts.feature_writer.runtime.router import MockProvider, ModelRouter
from scripts.feature_writer.runtime.store import ProjectStore
from scripts.feature_writer.state.schemas import (
    BudgetCharter,
    CharacterRecord,
    EntityLedger,
    LocationRecord,
    PropRecord,
    WorldState,
)

REPO_ROOT = Path(__file__).resolve().parents[3]


class TestNssExporter(unittest.TestCase):
    def test_exported_nss_passes_real_typescript_linter_draft_mode(self) -> None:
        src = (
            "Title: BRIDGE CHECK\n"
            "Author: Test Writer\n\n"
            "INT. COURTROOM - DAY\n\n"
            "KAFFEE steps to the bench holding $100 notes.\n\n"
            "KAFFEE\n"
            "Your Honor, objection.\n\n"
            "JUDGE\n"
            "Sustained.\n"
        )
        doc = parse_fountain(src)
        ws = WorldState(
            entities=EntityLedger(
                characters={
                    "KAFFEE": CharacterRecord(
                        char_id="KAFFEE",
                        name="Daniel Kaffee",
                        nss_dna="30s male Navy lieutenant in crisp white dress uniform, neutral expression",
                    ),
                    "JUDGE": CharacterRecord(
                        char_id="JUDGE",
                        name="Judge Randolph",
                        nss_dna="50s male judge in black judicial robe behind bench, neutral expression",
                    ),
                },
                locations={
                    "COURTROOM": LocationRecord(
                        loc_id="COURTROOM",
                        canonical_name="COURTROOM",
                        description="Military courtroom with wood paneling and witness stand",
                        nss_set_id="courtroom",
                        nss_zones=["defense_table_zone", "judge_bench_zone"],
                    ),
                    "SALT_MINE": LocationRecord(
                        loc_id="SALT_MINE",
                        canonical_name="UNDERGROUND SALT MINE",
                        description="Cavernous subterranean salt mine tunnel lit by helmet lamps",
                    ),
                },
                props={
                    "LOGBOOK": PropRecord(
                        prop_id="LOGBOOK",
                        name="flight logbook",
                        owner_char_id="KAFFEE",
                        location_id="COURTROOM",
                        nss_prompt="worn leatherbound flight logbook with stamped pages",
                        nss_hero=True,
                    )
                },
            )
        )

        nss_text = export_scene_to_nss(
            doc,
            scene_index=1,
            world_state=ws,
            catalog_path=REPO_ROOT / "blender" / "standing_sets_catalog.json",
        )
        with tempfile.TemporaryDirectory() as tmp:
            nss_path = Path(tmp) / "scene1.nss.md"
            nss_path.write_text(nss_text, encoding="utf-8")
            proc = subprocess.run(
                ["npx", "tsx", "scripts/generator/cli.ts", "lint", str(nss_path), "--draft"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                proc.returncode,
                0,
                msg=f"NSS linter failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}\nNSS:\n{nss_text}",
            )

        specs = export_overlord_set_specs(
            ws, doc=doc, catalog_path=REPO_ROOT / "blender" / "standing_sets_catalog.json"
        )
        set_ids = [s["set_id"] for s in specs]
        # COURTROOM matches standing_sets_catalog.json so only SALT_MINE needs Overlord synthesis
        self.assertNotIn("courtroom", set_ids)
        self.assertIn("underground_salt_mine", set_ids)
        mine = next(s for s in specs if s["set_id"] == "underground_salt_mine")
        self.assertEqual(mine["compatible_archetypes"], ["interior_standing_2p"])
        self.assertTrue(isinstance(mine["zones"], list) and isinstance(mine["zones"][0], dict))

    def test_entity_ledger_resolves_char_prefix_aliases_and_location_variants(self) -> None:
        ledger = EntityLedger(
            characters={
                "CHAR_MARA": CharacterRecord(char_id="CHAR_MARA", name="Mara Vance", aliases=[]),
                "CHAR_ARTHUR": CharacterRecord(char_id="CHAR_ARTHUR", name="Arthur Pendelton", aliases=[]),
            },
            locations={
                "LOC_01": LocationRecord(
                    loc_id="LOC_01",
                    canonical_name="AUTHORITY HQ - AUDIT FLOOR",
                    description="Open-plan fluorescent compliance office with grey cubicles.",
                ),
                "LOC_05": LocationRecord(
                    loc_id="LOC_05",
                    canonical_name="AUTHORITY HQ - LOBBY & SECURITY DESK",
                    description="Granite lobby with turnstiles and guard desk.",
                ),
            },
        )
        self.assertEqual(ledger.resolve_alias("MARA"), "CHAR_MARA")
        self.assertEqual(ledger.resolve_alias("Arthur"), "CHAR_ARTHUR")
        self.assertEqual(
            ledger.resolve_location("INT. HALDANE MUNICIPAL UTILITY AUTHORITY - COMPLIANCE FLOOR - MORNING"),
            "LOC_01",
        )
        self.assertEqual(ledger.resolve_location("LOC_COMPLIANCE_FLOOR"), "LOC_01")
        self.assertEqual(ledger.resolve_location("INT. AUTHORITY LOBBY - SECURITY DESK - NIGHT"), "LOC_05")
        # Distinct location name with only generic 'authority' overlap should not falsely collide
        self.assertIsNone(ledger.resolve_location("INT. AUTHORITY CAFETERIA - DAY"))

        # apply_diff should fold variant location updates into LOC_01 rather than creating duplicates
        ledger.apply_diff(
            "S002",
            {
                "locations": {
                    "LOC_AUDIT_FLOOR": {"canonical_name": "HALDANE UTILITY AUTHORITY - COMPLIANCE FLOOR"},
                },
                "characters": {
                    "MARA": {"current_location_id": "LOC_COMPLIANCE_FLOOR"},
                },
            },
        )
        self.assertEqual(set(ledger.locations.keys()), {"LOC_01", "LOC_05"})
        self.assertEqual(ledger.characters["CHAR_MARA"].current_location_id, "LOC_01")

    def test_architect_populates_nss_visual_and_spatial_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "proj"
            ProjectStore.init_project(proj, slug="nss_arch_test", genre="thriller", budget_tier="low_indie")
            router = ModelRouter(provider=MockProvider())
            arch = ShowrunnerArchitect(router, proj)
            charter = arch.generate_charter("An auditor uncovers a forged midnight log.")
            world = arch.generate_world_rules(charter)
            arch.generate_character_dossiers(charter, world)

            ws = WorldState.load(proj)
            vault = ws.entities.locations["ARCHIVE_VAULT"]
            self.assertEqual(vault.nss_size_m, [8.0, 9.0, 3.0])
            self.assertIn("north", vault.nss_walls)
            self.assertIn("terminal_desk_zone", vault.nss_zones)

            mara = ws.entities.characters["MARA"]
            self.assertIn("auditor", mara.nss_dna)
            self.assertIn("Mara Vance", mara.aliases)
            self.assertTrue(mara.wardrobe_default)
            self.assertTrue(mara.voice_profile)

    def test_consolidate_and_cli_enrich_backfill_on_legacy_project(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "legacy_proj"
            ProjectStore.init_project(proj, slug="legacy", genre="thriller", budget_tier="low_indie", title="Legacy Test")
            (proj / "plan").mkdir(parents=True, exist_ok=True)
            (proj / "plan" / "02_world_rules.json").write_text(
                json.dumps(
                    {
                        "locations": [
                            {
                                "loc_id": "LOC_01",
                                "canonical_name": "AUTHORITY HQ - AUDIT FLOOR",
                                "int_ext": "INT.",
                                "description": "Fluorescent open-plan audit floor with grey cubicles.",
                            },
                            {
                                "loc_id": "LOC_02",
                                "canonical_name": "AUTHORITY HQ - BASEMENT ARCHIVE",
                                "int_ext": "INT.",
                                "description": "Windowless sub-basement vault with server racks.",
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            ws = WorldState(
                charter=BudgetCharter.for_preset("thriller", "low_indie"),
                entities=EntityLedger(
                    characters={
                        "CHAR_MARA": CharacterRecord(char_id="CHAR_MARA", name="Mara Vance"),
                        "CHAR_ARTHUR": CharacterRecord(char_id="CHAR_ARTHUR", name="Arthur Pendelton"),
                    },
                    locations={
                        "LOC_01": LocationRecord(
                            loc_id="LOC_01",
                            canonical_name="AUTHORITY HQ - AUDIT FLOOR",
                            description="Fluorescent open-plan audit floor with grey cubicles.",
                        ),
                        "LOC_02": LocationRecord(
                            loc_id="LOC_02",
                            canonical_name="AUTHORITY HQ - BASEMENT ARCHIVE",
                            description="Windowless sub-basement vault with server racks.",
                        ),
                        # Phantom duplicate spawned by Phase B StateUpdater
                        "LOC_COMPLIANCE_FLOOR": LocationRecord(
                            loc_id="LOC_COMPLIANCE_FLOOR",
                            canonical_name="LOC_COMPLIANCE_FLOOR",
                        ),
                    },
                    props={
                        "PROP_KEYCARD": PropRecord(
                            prop_id="PROP_KEYCARD",
                            name="keycard",
                            location_id="LOC_COMPLIANCE_FLOOR",
                        )
                    },
                ),
            )
            ws.save(proj)
            script_txt = (
                "Title: Legacy Test\nAuthor: Test\n\n"
                "INT. HALDANE MUNICIPAL UTILITY AUTHORITY - COMPLIANCE FLOOR - MORNING\n\n"
                "MARA drops a keycard beside ARTHUR at the desk.\n\n"
                "MARA\nCheck page four.\n\n"
                "ARTHUR\nNot yet.\n\n"
                "INT. UNMATCHED CAFETERIA ANNEX - DAY\n\n"
                "MARA pours tea.\n\n"
                "MARA\nTomorrow.\n"
            )
            (proj / "script" / "full_script.fountain").write_text(script_txt, encoding="utf-8")

            canonical, remap = consolidate_world_locations(ws, planned_loc_ids={"LOC_01", "LOC_02"})
            self.assertEqual(set(canonical.keys()), {"LOC_01", "LOC_02"})
            self.assertEqual(remap["LOC_COMPLIANCE_FLOOR"], "LOC_01")

            specs_out = Path(tmp) / "set_specs.json"
            nss_out = Path(tmp) / "scene_001.nss.md"
            empty_catalog = Path(tmp) / "empty_catalog.json"
            empty_catalog.write_text(json.dumps({"sets": {}}), encoding="utf-8")

            rc_specs = cli_main(
                [
                    "export-set-specs",
                    str(proj),
                    "-o",
                    str(specs_out),
                    "--catalog",
                    str(empty_catalog),
                    "--enrich",
                    "--mock",
                ]
            )
            self.assertEqual(rc_specs, 0)
            specs_payload = json.loads(specs_out.read_text(encoding="utf-8"))
            self.assertIn("sets", specs_payload)
            self.assertEqual(len(specs_payload["sets"]), 2)
            self.assertEqual(specs_payload["sets"][0]["compatible_archetypes"], ["interior_standing_2p"])
            self.assertGreaterEqual(len(specs_payload["sets"][0]["zones"]), 2)

            rc_nss = cli_main(
                [
                    "export-nss",
                    str(proj),
                    "--scene",
                    "1",
                    "-o",
                    str(nss_out),
                    "--catalog",
                    str(REPO_ROOT / "blender" / "standing_sets_catalog.json"),
                    "--enrich",
                    "--mock",
                ]
            )
            self.assertEqual(rc_nss, 0)
            nss_text = nss_out.read_text(encoding="utf-8")
            self.assertIn("desk_zone", nss_text)
            self.assertIn("doorway_zone", nss_text)
            self.assertNotIn("window_zone", nss_text)
            self.assertIn("$KEYCARD", nss_text)
            self.assertNotIn("LEDGER_PACKET", nss_text)
            self.assertIn("primary desk or table setup at desk zone", nss_text)
            self.assertNotIn("wall: center", nss_text)
            self.assertIn("blocking:", nss_text)
            self.assertIn("wardrobe_default:", nss_text)
            self.assertNotIn("grounded feature character in neutral wardrobe", nss_text)

            proc = subprocess.run(
                ["npx", "tsx", "scripts/generator/cli.ts", "lint", str(nss_out), "--draft"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                proc.returncode,
                0,
                msg=f"Enriched NSS linter failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}\nNSS:\n{nss_text}",
            )
            self.assertNotIn("W001", proc.stdout)
            self.assertNotIn("W006", proc.stdout)

    def test_export_overlord_set_specs_skips_unvisited_unplanned_state_diff_locations(self) -> None:
        ws = WorldState(
            entities=EntityLedger(
                characters={
                    "MIRIAM": CharacterRecord(char_id="MIRIAM", name="Miriam Graves"),
                },
                locations={
                    "LOC-01": LocationRecord(
                        loc_id="LOC-01",
                        canonical_name="POLICE CAPTAIN'S OFFICE",
                        nss_set_id="police_captain_office",
                    ),
                    "LOC-02": LocationRecord(
                        loc_id="LOC-02",
                        canonical_name="RAFAEL'S DINER",
                        nss_set_id="diner",
                    ),
                    "alley": LocationRecord(
                        loc_id="alley",
                        canonical_name="alley",
                        description="Depicted in Miriam's Polaroid (referenced imagery only)",
                    ),
                },
            )
        )
        doc = parse_fountain(
            "INT. POLICE CAPTAIN'S OFFICE - DAY\n\nMIRIAM\nLog it.\n\n"
            "INT. RAFAEL'S DINER - NIGHT\n\nMIRIAM\nCheck the clock.\n"
        )
        specs = export_overlord_set_specs(
            ws,
            doc=doc,
            catalog_path=REPO_ROOT / "blender" / "standing_sets_catalog.json",
            planned_loc_ids={"LOC-01", "LOC-02"},
        )
        self.assertEqual(specs, [])

        # Planned unmatched set is still emitted cleanly
        ws.entities.locations["LOC-04"] = LocationRecord(
            loc_id="LOC-04",
            canonical_name="UNDERGROUND SALT VAULT",
            description="Subterranean evidence vault.",
        )
        specs_with_planned = export_overlord_set_specs(
            ws,
            doc=doc,
            catalog_path=REPO_ROOT / "blender" / "standing_sets_catalog.json",
            planned_loc_ids={"LOC-01", "LOC-02", "LOC-04"},
        )
        self.assertEqual([s["loc_id"] for s in specs_with_planned], ["LOC-04"])

    def test_export_overlord_set_specs_upgrade_below_tier_policy(self) -> None:
        from scripts.feature_writer.verify.line_producer import _match_catalog_set

        cat_path = REPO_ROOT / "blender" / "standing_sets_catalog.json"
        cat = json.loads(cat_path.read_text(encoding="utf-8"))
        # Sublocation prefix collision guard: BASEMENT ARCHIVE must not falsely match authority_hq_audit_floor
        self.assertNotEqual(
            _match_catalog_set("AUTHORITY HQ - BASEMENT ARCHIVE", cat["sets"]),
            "authority_hq_audit_floor",
        )

        ws = WorldState(
            entities=EntityLedger(
                locations={
                    "LOC_1": LocationRecord(
                        loc_id="LOC_1",
                        canonical_name="POLICE INTERROGATION ROOM",
                        nss_set_id="police_interrogation_room",
                    ),
                    "LOC_2": LocationRecord(
                        loc_id="LOC_2",
                        canonical_name="AUTHORITY HQ - AUDIT FLOOR",
                        nss_set_id="authority_hq_audit_floor",
                    ),
                    "LOC_3": LocationRecord(
                        loc_id="LOC_3",
                        canonical_name="COURTROOM",
                        nss_set_id="courtroom_main",
                    ),
                    "LOC_4": LocationRecord(
                        loc_id="LOC_4",
                        canonical_name="WAREHOUSE",
                        nss_set_id="warehouse",
                    ),
                    "LOC_5": LocationRecord(
                        loc_id="LOC_5",
                        canonical_name="UNDERGROUND SALT MINE",
                        description="Carved subterranean salt chamber.",
                    ),
                }
            )
        )
        planned = {"LOC_1", "LOC_2", "LOC_3", "LOC_4", "LOC_5"}

        # Default upgrade_below_tier="early_overlord": upgrades Tier-3 warehouse + bespoke salt mine
        specs_default = export_overlord_set_specs(
            ws, catalog_path=cat_path, planned_loc_ids=planned
        )
        by_id_def = {s["set_id"]: s for s in specs_default}
        self.assertEqual(set(by_id_def.keys()), {"warehouse", "underground_salt_mine"})
        self.assertTrue(by_id_def["warehouse"]["upgrade_existing_set"])
        self.assertEqual(by_id_def["warehouse"]["previous_tier"], "legacy_procedural")
        self.assertNotIn("upgrade_existing_set", by_id_def["underground_salt_mine"])

        # upgrade_below_tier="none": only bespoke sets
        specs_none = export_overlord_set_specs(
            ws, catalog_path=cat_path, planned_loc_ids=planned, upgrade_below_tier="none"
        )
        self.assertEqual([s["set_id"] for s in specs_none], ["underground_salt_mine"])

        # upgrade_below_tier="modern": upgrades Tier-2 courtroom_main + Tier-3 warehouse + bespoke
        specs_mod = export_overlord_set_specs(
            ws, catalog_path=cat_path, planned_loc_ids=planned, upgrade_below_tier="modern"
        )
        by_id_mod = {s["set_id"]: s for s in specs_mod}
        self.assertEqual(set(by_id_mod.keys()), {"courtroom_main", "warehouse", "underground_salt_mine"})
        self.assertEqual(by_id_mod["courtroom_main"]["previous_tier"], "early_overlord")
        self.assertTrue(by_id_mod["courtroom_main"]["upgrade_existing_set"])

    def test_prop_consolidation_inferred_zones_multi_zone_blocking_and_isolation(self) -> None:
        ws = WorldState(
            entities=EntityLedger(
                characters={
                    "CHAR_HANNAH": CharacterRecord(
                        char_id="CHAR_HANNAH",
                        name="Hannah Halvorsen",
                        nss_dna="40s woman in ivory evening dress, neutral expression",
                    ),
                    "CHAR_TOMAS": CharacterRecord(
                        char_id="CHAR_TOMAS",
                        name="Tomas Farrell",
                        nss_dna="30s man in charcoal three-piece suit, neutral expression",
                    ),
                    "CHAR_SIMONE": CharacterRecord(
                        char_id="CHAR_SIMONE",
                        name="Simone Lombardi",
                        nss_dna="70s woman in burgundy concierge blazer, neutral expression",
                    ),
                },
                locations={
                    "anniversary_suite": LocationRecord(
                        loc_id="anniversary_suite",
                        canonical_name="Penthouse Suite 1010",
                        description="Luxury penthouse suite salon with dining table and fireplace.",
                        nss_set_id="hotel_room",
                        nss_zones=["supper_table_zone", "credenza_phone_zone"],
                    ),
                    "concierge_back_office": LocationRecord(
                        loc_id="concierge_back_office",
                        canonical_name="Concierge Back Office",
                        description="Dark walnut back office with switchboard console and desk.",
                        nss_set_id="executive_office",
                        nss_zones=["desk_forensics_zone", "switchboard_console_zone"],
                    ),
                },
                props={
                    "prop_speakerphone": PropRecord(
                        prop_id="prop_speakerphone",
                        name="Suite Speakerphone",
                        owner_char_id="CHAR_HANNAH",
                        location_id="anniversary_suite",
                        nss_prompt="A black speakerphone unit with a blinking red light, sitting on a side table.",
                        nss_hero=True,
                    ),
                    "prop_ledger_book_iv": PropRecord(
                        prop_id="prop_ledger_book_iv",
                        name="Switchboard Call Log Ledger Book IV",
                        owner_char_id="CHAR_SIMONE",
                        location_id="concierge_back_office",
                        nss_prompt="Leather-bound ledger open on desk beside brass loupe.",
                        is_chekhov=True,
                    ),
                    "BOOK_IV": PropRecord(
                        prop_id="BOOK_IV",
                        name="Book IV",
                        location_id="concierge_back_office",
                        nss_prompt="Short stub.",
                    ),
                    "anniversary_suite": PropRecord(
                        prop_id="anniversary_suite",
                        name="REF-1010-A",
                        location_id="anniversary_suite",
                        nss_prompt="Cream receipt folio on a table.",
                    ),
                },
            )
        )
        # 1) consolidate_world_props collapses BOOK_IV and re-keys colliding prop_id anniversary_suite
        c_props, _ = consolidate_world_props(ws)
        self.assertNotIn("anniversary_suite", c_props)
        self.assertIn("prop_ref_1010_a", c_props)
        self.assertNotIn("BOOK_IV", c_props)
        self.assertIn("prop_ledger_book_iv", c_props)

        # 2) _format_zone_dicts infers concrete postures & furniture (no boilerplate)
        z_dicts = _format_zone_dicts(["supper_table_zone", "switchboard_console_zone"])
        self.assertEqual(z_dicts[0]["posture"], "seated")
        self.assertEqual(z_dicts[0]["furniture"], "dining table with chairs")
        self.assertEqual(z_dicts[1]["posture"], "standing")
        self.assertEqual(z_dicts[1]["furniture"], "vintage switchboard console along wall")

        # 3) export_overlord_set_specs isolates nss_hero props by location
        specs = export_overlord_set_specs(
            ws,
            catalog_path=REPO_ROOT / "blender" / "standing_sets_catalog.json",
            upgrade_below_tier="modern",
        )
        office_spec = next(s for s in specs if s["set_id"] == "executive_office")
        office_prop_ids = {p["id"] for p in office_spec["hero_props"]}
        self.assertIn("prop_ledger_book_iv", office_prop_ids)
        self.assertNotIn("prop_speakerphone", office_prop_ids)

        # 4) Unenriched episode NSS keeps multi-zone blocking, deduplicates focus prop,
        #    routes desk/table props to surface({zone}), and passes cli.ts lint --draft without W006
        script_txt = (
            "Title: Test Multi-Zone\nAuthor: Test\n\n"
            "INT. PENTHOUSE SUITE 1010 - NIGHT\n\n"
            "HANNAH checks the suite speakerphone while TOMAS sits by the supper table.\n\n"
            "HANNAH\nListen.\n\n"
            "TOMAS\nWe're out of time.\n\n"
            "INT. CONCIERGE BACK OFFICE - NIGHT\n\n"
            "SIMONE opens Switchboard Call Log Ledger Book IV on the desk.\n\n"
            "SIMONE\nHere it is.\n"
        )
        doc = parse_fountain(script_txt)
        from scripts.feature_writer.engine.schemas import BeatCard

        cards = [
            BeatCard(
                scene_id="S001",
                sequence_num=1,
                slugline="INT. PENTHOUSE SUITE 1010 - NIGHT",
                entering_value="tense",
                exiting_value="cornered",
                hero_prop_focus="brass_suite_speakerphone",
            ),
            BeatCard(
                scene_id="S002",
                sequence_num=1,
                slugline="INT. CONCIERGE BACK OFFICE - NIGHT",
                entering_value="curious",
                exiting_value="alarmed",
                hero_prop_focus="",
            ),
        ]
        nss_text = export_episode_to_nss(
            doc,
            [1, 2],
            world_state=ws,
            catalog_path=REPO_ROOT / "blender" / "standing_sets_catalog.json",
            episode_num=1,
            beat_cards=cards,
        )
        self.assertIn("posture: seated", nss_text)
        self.assertIn("{credenza_phone_zone}", nss_text)
        self.assertIn("{supper_table_zone}", nss_text)
        self.assertNotIn("primary staging area for", nss_text)
        self.assertNotIn("$ANNIVERSARY_SUITE", nss_text)
        self.assertNotIn("$BRASS_SUITE_SPEAKERPHONE", nss_text)
        # Stationary desk/table props must be placed on surface({zone}), not held(@CHAR)
        self.assertNotIn("placement: held(@SIMONE_LOMBARDI)", nss_text)
        self.assertNotIn("placement: held(@HANNAH_HALVORSEN)", nss_text)

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "ep01.nss.md"
            p.write_text(nss_text, encoding="utf-8")
            proc = subprocess.run(
                ["npx", "tsx", "scripts/generator/cli.ts", "lint", str(p), "--draft"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=f"Linter failed:\n{proc.stdout}\n{proc.stderr}")
            self.assertNotIn("W006", proc.stdout)

    def test_surface_placement_prompt_localization_and_episode_zone_rotation(self) -> None:
        self.assertFalse(
            _should_place_held("Polished silver champagne key on soft cloth", "Silver champagne key")
        )
        self.assertTrue(
            _should_place_held(
                "A brass-handled magnifying glass gliding over ledger columns",
                "Brass magnifying glass",
            )
        )
        sanitized = _sanitize_prop_prompt(
            "A bound ledger with initials and routing marks, referenced but not physically present in the elevator.",
            other_loc_nouns={"elevator", "cabin"},
        )
        self.assertEqual(sanitized, "A bound ledger with initials and routing marks.")

        ws = WorldState(
            entities=EntityLedger(
                characters={"CHAR_SIMONE": CharacterRecord("CHAR_SIMONE", "Simone Lombardi")},
                locations={
                    "anniversary_suite": LocationRecord(
                        loc_id="anniversary_suite",
                        canonical_name="Penthouse Suite 1010 — Anniversary Salon",
                        description="Penthouse suite salon with marble hearth and supper table.",
                        nss_set_id="hotel_room",
                        nss_zones=["supper_table_zone", "credenza_phone_zone"],
                    ),
                    "concierge_back_office": LocationRecord(
                        loc_id="concierge_back_office",
                        canonical_name="Concierge & Night Manager Back Office",
                        description="Dark walnut office with switchboard console and tea cart.",
                        nss_set_id="executive_office",
                        nss_zones=[
                            "desk_forensics_zone",
                            "switchboard_console_zone",
                            "ledger_archive_zone",
                            "tea_cart_zone",
                            "doorway_zone",
                        ],
                    ),
                    "service_elevator": LocationRecord(
                        loc_id="service_elevator",
                        canonical_name="Vintage Brass Elevator Cabin",
                        description="Compact wood elevator cabin.",
                        nss_set_id="elevator",
                        nss_zones=["control_panel_zone", "cabin_center_zone"],
                    ),
                },
                props={
                    "prop_escrow_deed": PropRecord(
                        prop_id="prop_escrow_deed",
                        name="Anniversary Escrow Deed",
                        location_id="service_elevator",
                        nss_prompt=(
                            "A cream ivory envelope, slightly worn at the corners, held flat against a woman's hip in a dim cherrywood elevator."
                        ),
                    ),
                    "prop_anniversary_escrow_deed": PropRecord(
                        prop_id="prop_anniversary_escrow_deed",
                        name="prop_anniversary_escrow_deed",
                        location_id="anniversary_suite",
                        nss_prompt=(
                            "A formal legal document titled 'Anniversary Escrow Deed' on thick cream paper, sliding across a lacquered table."
                        ),
                    ),
                },
            )
        )

        # In anniversary_suite, the exporter selects the suite-specific prompt rather than the elevator tail
        suite_doc = parse_fountain(
            "Title: Suite\nAuthor: Test\n\n"
            "INT. PENTHOUSE SUITE 1010 - NIGHT\n\n"
            "SIMONE slides the Anniversary Escrow Deed across the table.\n\n"
            "SIMONE\nRead it.\n"
        )
        suite_nss = export_scene_to_nss(
            suite_doc,
            1,
            world_state=ws,
            catalog_path=REPO_ROOT / "blender" / "standing_sets_catalog.json",
        )
        self.assertIn("sliding across a lacquered table", suite_nss)
        self.assertNotIn("dim cherrywood elevator", suite_nss)

        # Across episodes 1..5, unenriched single-actor office scenes rotate through all 5 zones
        office_doc = parse_fountain(
            "Title: Office\nAuthor: Test\n\n"
            "INT. CONCIERGE BACK OFFICE - NIGHT\n\n"
            "SIMONE inspects the switchboard.\n\n"
            "SIMONE\nLocked.\n"
        )
        ep_texts = [
            export_episode_to_nss(
                office_doc,
                [1],
                world_state=ws,
                catalog_path=REPO_ROOT / "blender" / "standing_sets_catalog.json",
                episode_num=ep,
            )
            for ep in range(1, 6)
        ]
        for expected_zone in (
            "desk_forensics_zone",
            "switchboard_console_zone",
            "ledger_archive_zone",
            "tea_cart_zone",
            "doorway_zone",
        ):
            self.assertTrue(
                any(expected_zone in txt for txt in ep_texts),
                msg=f"Expected {expected_zone} to be covered across episodes 1..5",
            )

        # Limited-series episode export emits == SERIES ==, scope: series, and series_persists: true
        series_doc = parse_fountain(
            "Title: Glass House\nAuthor: Test\n\n"
            "INT. PENTHOUSE SUITE 1010 - NIGHT\n\n"
            "SIMONE slides the Anniversary Escrow Deed across the table.\n\n"
            "SIMONE\nLocked.\n\n"
            "INT. CONCIERGE BACK OFFICE - NIGHT\n\n"
            "SIMONE waits by the switchboard.\n\n"
            "SIMONE\nWait.\n"
        )
        ep1_series_nss = export_episode_to_nss(
            series_doc,
            [1],
            world_state=ws,
            catalog_path=REPO_ROOT / "blender" / "standing_sets_catalog.json",
            episode_num=1,
            series_id="glass_house",
            series_prop_ids={"ESCROW_DEED"},
            recurring_cast_ids={"SIMONE"},
        )
        self.assertIn("== SERIES ==", ep1_series_nss)
        self.assertIn("series_id: glass_house", ep1_series_nss)
        self.assertIn("scope: series", ep1_series_nss)
        self.assertIn("recurring_cast: [@SIMONE]", ep1_series_nss)
        self.assertIn("series_persists: true", ep1_series_nss)
        self.assertIn("series_persists: [$ESCROW_DEED]", ep1_series_nss)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "series_ep01.nss.md"
            p.write_text(ep1_series_nss, encoding="utf-8")
            proc = subprocess.run(
                ["npx", "tsx", "scripts/generator/cli.ts", "lint", str(p), "--draft"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=f"Linter failed:\n{proc.stdout}\n{proc.stderr}")
            self.assertNotIn("W006", proc.stdout)

    def test_scene_local_vo_excluded_from_blocking_and_axis_emitted(self) -> None:
        doc = parse_fountain(
            "Title: Phone Call Test\nAuthor: Test\n\n"
            "INT. PENTHOUSE SUITE 1010 - NIGHT\n\n"
            "HANNAH checks the champagne flute while BENNETT stares at the door.\n\n"
            "HANNAH\nWait.\n\n"
            "BENNETT\nSit down.\n\n"
            "INT. CONCIERGE BACK OFFICE - NIGHT\n\n"
            "The back office is empty. SIMONE lifts the handset.\n\n"
            "SIMONE\nConcierge desk.\n\n"
            "HANNAH (V.O.)\nConfirm the elevator lock.\n"
        )
        ws = WorldState(
            entities=EntityLedger(
                characters={
                    "HANNAH": CharacterRecord(
                        char_id="HANNAH",
                        name="Hannah",
                        presence="on_camera",
                        nss_dna="40s woman in ivory dress, neutral expression",
                    ),
                    "BENNETT": CharacterRecord(
                        char_id="BENNETT",
                        name="Bennett",
                        presence="on_camera",
                        nss_dna="40s man in midnight blue tuxedo, neutral expression",
                    ),
                    "SIMONE": CharacterRecord(
                        char_id="SIMONE",
                        name="Simone",
                        presence="on_camera",
                        nss_dna="70s woman in burgundy blazer, neutral expression",
                    ),
                },
                locations={
                    "suite": LocationRecord(
                        loc_id="suite",
                        canonical_name="Penthouse Suite 1010",
                        description="Luxury suite with dining table and credenza.",
                        nss_set_id="hotel_room",
                        nss_zones=["supper_table_zone", "credenza_phone_zone"],
                    ),
                    "office": LocationRecord(
                        loc_id="office",
                        canonical_name="Concierge Back Office",
                        description="Dark walnut back office with switchboard console.",
                        nss_set_id="executive_office",
                        nss_zones=["desk_forensics_zone", "switchboard_console_zone"],
                    ),
                },
            )
        )
        nss_text = export_episode_to_nss(
            doc,
            [1, 2],
            world_state=ws,
            catalog_path=REPO_ROOT / "blender" / "standing_sets_catalog.json",
            episode_num=1,
        )
        # Multi-actor Scene 1 emits explicit axis without spaces around <->
        self.assertIn("axis: HANNAH<->BENNETT | a_side: south", nss_text)
        # Scene 2 only blocks SIMONE (HANNAH is V.O.-only and absent from Scene 2 action)
        scene2 = nss_text.split(">> ep01_ch02_beat_1", 1)[1]
        blocking_part = scene2.split("The back office is empty", 1)[0]
        self.assertIn("@SIMONE:", blocking_part)
        self.assertNotIn("@HANNAH:", blocking_part)
        self.assertIn("HANNAH (V.O.)", scene2)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "vo_axis.nss.md"
            p.write_text(nss_text, encoding="utf-8")
            proc = subprocess.run(
                ["npx", "tsx", "scripts/generator/cli.ts", "lint", str(p), "--draft"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=f"Linter failed:\n{proc.stdout}\n{proc.stderr}")

    def test_silent_actor_blocking_set_zone_consistency_and_material_prop_guard(self) -> None:
        doc = parse_fountain(
            "Title: Compliments Regression\nAuthor: Test\n\n"
            "INT. GRAND ANNIVERSARY PENTHOUSE SUITE - NIGHT\n\n"
            "A starched linen trolley holds a folded linen napkin.\n\n"
            "TOMAS FARRELL, 40s, accepts a flute with a trembling hand.\n\n"
            "A recording plays: Hannah's voice fills the suite.\n\n"
            "SIMONE LOMBARDI\nWould you like fresh ice?\n\n"
            "INT. PENTHOUSE PRIVATE STUDY & BUSINESS SUITE - NIGHT\n\n"
            "SIMONE checks the offline terminal.\n\n"
            "SIMONE LOMBARDI\nLocked.\n\n"
            "INT. THE VELVET SUPPER ALCOVE - NIGHT\n\n"
            "SIMONE places the cup on the booth table.\n\n"
            "SIMONE LOMBARDI\nQuiet tonight.\n"
        )
        ws = WorldState(
            entities=EntityLedger(
                characters={
                    "CHAR_SIMONE": CharacterRecord(
                        char_id="CHAR_SIMONE",
                        name="Simone Lombardi",
                        aliases=["SIMONE", "SIMONE LOMBARDI"],
                        presence="on_camera",
                        nss_dna="70s woman in charcoal concierge jacket, steady expression",
                    ),
                    "CHAR_TOMAS": CharacterRecord(
                        char_id="CHAR_TOMAS",
                        name="Tomas Farrell",
                        aliases=["TOMAS", "TOMAS FARRELL"],
                        presence="on_camera",
                        nss_dna="40s man in charcoal suit and glasses, watchful expression",
                    ),
                    "CHAR_HANNAH": CharacterRecord(
                        char_id="CHAR_HANNAH",
                        name="Hannah Halvorsen",
                        aliases=["HANNAH", "HANNAH HALVORSEN"],
                        presence="on_camera",
                        nss_dna="40s woman in ivory silk gown, composed expression",
                    ),
                },
                locations={
                    "hotel_room": LocationRecord(
                        loc_id="hotel_room",
                        canonical_name="Grand Anniversary Penthouse Suite",
                        description="Luxury penthouse suite salon.",
                        nss_set_id="penthouse_suite_1010_anniversary_salon",
                        nss_zones=["supper_table_zone", "service_foyer_zone"],
                    ),
                    "executive_office": LocationRecord(
                        loc_id="executive_office",
                        canonical_name="Penthouse Private Study & Business Suite",
                        description="Dark walnut private study with executive desk.",
                        nss_set_id="penthouse_suite_1010_anniversary_salon",
                        nss_zones=[
                            "armchair_w_zone",
                            "at_window_zone",
                            "before_desk_standing_zone",
                            "captain_at_desk_zone",
                        ],
                    ),
                    "restaurant_booth": LocationRecord(
                        loc_id="restaurant_booth",
                        canonical_name="The Velvet Supper Alcove",
                        description="The Velvet Supper Alcove, Booth Four under a low lamp",
                        nss_set_id="restaurant_booth",
                        nss_zones=["booth_table_zone", "booth_seat_north_zone", "booth_seat_south_zone"],
                    ),
                },
            )
        )
        enrichments = {
            1: {
                "zones": [],
                "props": [
                    {
                        "prop_id": "LINEN_NAPKIN",
                        "text_match": "linen",
                        "prompt": "white linen napkin",
                        "placement": "surface({supper_table_zone})",
                    }
                ],
                "beats": [
                    {
                        "beat_id": "beat_1",
                        "start_element_index": 0,
                        "blocking": [
                            {"character": "SIMONE_LOMBARDI", "zone": "supper_table_zone", "posture": "standing"}
                        ],
                    }
                ],
            }
        }
        nss_text = export_episode_to_nss(
            doc,
            [1, 2, 3],
            world_state=ws,
            catalog_path=REPO_ROOT / "blender" / "standing_sets_catalog.json",
            episode_num=1,
            scene_enrichments=enrichments,
        )
        # 1) Silent on-camera Tomas IS included in beat_1 blocking, while "Hannah's voice" is NOT
        beat1 = nss_text.split(">> ep01_ch01_beat_1", 1)[1].split("#PENTHOUSE_PRIVATE_STUDY_BUSINESS_SUITE", 1)[0]
        blocking1 = beat1.split("A $LINEN_NAPKIN", 1)[0]
        self.assertIn("@SIMONE_LOMBARDI:", blocking1)
        self.assertIn("@TOMAS_FARRELL:", blocking1)
        self.assertNotIn("@HANNAH_HALVORSEN:", blocking1)
        # 2) Bare material modifier "linen" must NOT corrupt "linen trolley", while "linen napkin" tags cleanly
        self.assertIn("starched linen trolley", nss_text)
        self.assertNotIn("$LINEN_NAPKIN trolley", nss_text)
        self.assertIn("$LINEN_NAPKIN", beat1)
        # 3) Set-ID consistency guard restores executive_office and upgrades legacy restaurant_booth
        study_block = nss_text.split("#PENTHOUSE_PRIVATE_STUDY_BUSINESS_SUITE", 1)[1].split("\n\n", 1)[0]
        self.assertIn("set_id: executive_office", study_block)
        alcove_block = nss_text.split("#THE_VELVET_SUPPER_ALCOVE", 1)[1].split("\n\n", 1)[0]
        self.assertIn("set_id: the_oak_room_private_alcove_booth", alcove_block)
        self.assertIn("alcove_curtain_entry_zone", alcove_block)
        # 4) Verify rendered NSS passes generator linter cleanly
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "regress.nss.md"
            p.write_text(nss_text, encoding="utf-8")
            proc = subprocess.run(
                ["npx", "tsx", "scripts/generator/cli.ts", "lint", str(p), "--draft"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=f"Linter failed:\n{proc.stdout}\n{proc.stderr}")


if __name__ == "__main__":
    unittest.main()
