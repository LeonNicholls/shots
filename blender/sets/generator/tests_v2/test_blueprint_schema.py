"""Offline unit tests for blueprint_schema.py."""

import os
import sys
import unittest

_GEN_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _GEN_DIR not in sys.path:
    sys.path.insert(0, _GEN_DIR)

from blueprint_schema import (  # noqa: E402
    apply_patches,
    blueprint_json_schema,
    parse_blueprint,
    review_verdict_json_schema,
    validate_blueprint_completeness,
)


def _sample_blueprint_dict() -> dict:
    return {
        "set_id": "test_office",
        "room": {
            "dimensions_m": [6.0, 7.0, 3.0],
            "ceiling_type": "flat",
            "alcoves": [
                {"id": "reading_nook", "wall": "north", "offset_along_m": 0.0, "width_m": 2.2, "depth_m": 1.1}
            ],
        },
        "openings": [
            {"id": "entry_door", "kind": "door", "wall": "south", "offset_along_m": 1.8, "width_m": 0.95, "height_m": 2.15}
        ],
        "architecture_modules": [
            {"id": "north_shelf", "kind": "builtin_shelving", "wall": "west", "offset_along_m": 0.0, "width_m": 1.8, "depth_m": 0.45, "height_m": 2.1}
        ],
        "placements": [
            {
                "id": "main_desk",
                "label": "Executive Desk",
                "role": "furniture",
                "asset_id": "executive_desk.glb",
                "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 1.5, "facing": "south"},
            },
            {
                "id": "desk_lamp",
                "label": "Desk Lamp",
                "role": "hero_prop",
                "asset_id": "desk_lamp.glb",
                "anchor": {"mode": "on_surface", "parent_id": "main_desk", "region": "back_left"},
                "is_movable_prop": True,
                "prop_id": "PROP_LAMP",
            },
        ],
        "action_zones": [
            {
                "id": "exec_zone",
                "posture": "seated",
                "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 2.3},
                "facing": "south",
            }
        ],
        "lighting": {
            "preset": "office_day",
            "time_of_day": "day",
            "contrast_ratio": "balanced",
            "practicals": [{"id": "lamp_glow", "kind": "lamp", "anchor_placement_id": "desk_lamp"}],
        },
    }


def _has_ref(obj) -> bool:
    if isinstance(obj, dict):
        if "$ref" in obj or "$defs" in obj:
            return True
        return any(_has_ref(v) for v in obj.values())
    if isinstance(obj, list):
        return any(_has_ref(v) for v in obj)
    return False


class TestBlueprintSchema(unittest.TestCase):
    def test_parse_valid_blueprint(self) -> None:
        bp, errs = parse_blueprint(_sample_blueprint_dict())
        self.assertIsNotNone(bp)
        self.assertEqual(errs, [])
        assert bp is not None
        self.assertEqual(bp.set_id, "test_office")
        self.assertEqual(len(bp.room.alcoves), 1)
        self.assertEqual(bp.placements[1].prop_id, "PROP_LAMP")
        self.assertTrue(bp.placements[1].is_movable_prop)

    def test_rejects_invalid_dimensions_and_duplicate_ids(self) -> None:
        bad = _sample_blueprint_dict()
        bad["room"]["dimensions_m"] = [0.8, 1.0, 1.2]
        bad["placements"].append(dict(bad["placements"][0]))
        bp, errs = parse_blueprint(bad)
        self.assertIsNone(bp)
        self.assertTrue(any("dimensions_m" in e for e in errs))
        self.assertTrue(any("Duplicate placement id" in e for e in errs))

    def test_apply_patches_add_update_remove(self) -> None:
        bp, _ = parse_blueprint(_sample_blueprint_dict())
        assert bp is not None
        patches = [
            {"op": "update", "section": "room", "value": {"ceiling_type": "drop_tile", "palette": {"wall_rgb": [0.5, 0.5, 0.5]}}},
            {"op": "add", "section": "openings", "value": {"id": "east_win", "kind": "window", "wall": "east", "width_m": 2.4}},
            {"op": "update", "section": "placements", "target_id": "main_desk", "value": {"anchor": {"x_m": 0.4}}},
            {"op": "remove", "section": "placements", "target_id": "desk_lamp"},
            {"op": "update", "section": "lighting", "value": {"time_of_day": "night", "contrast_ratio": "dramatic_3_to_1"}},
        ]
        patched, notes = apply_patches(bp, patches)
        self.assertEqual(patched.room.ceiling_type, "drop_tile")
        self.assertEqual(patched.room.palette.wall_rgb, [0.5, 0.5, 0.5])
        self.assertEqual(len(patched.openings), 2)
        self.assertEqual(len(patched.placements), 1)
        self.assertEqual(patched.placements[0].anchor.x_m, 0.4)
        self.assertEqual(patched.lighting.time_of_day, "night")
        self.assertGreaterEqual(len(notes), 5)

    def test_schemas_are_flat_and_ref_free(self) -> None:
        for schema_fn in (blueprint_json_schema, review_verdict_json_schema):
            schema = schema_fn()
            self.assertEqual(schema["type"], "object")
            self.assertFalse(_has_ref(schema))
        bp_schema = blueprint_json_schema()
        self.assertEqual(bp_schema["properties"]["placements"]["minItems"], 1)
        rev_schema = review_verdict_json_schema()
        val_props = rev_schema["properties"]["patches"]["items"]["properties"]["value"]["properties"]
        self.assertIn("kind", val_props)
        self.assertIn("wall", val_props)
        self.assertIn("anchor", val_props)

    def test_apply_patches_guards_duplicates_empty_alcove_and_inference(self) -> None:
        raw = _sample_blueprint_dict()
        raw["openings"].append({"id": "win_n", "kind": "window", "wall": "north", "width_m": 2.0})
        bp, _ = parse_blueprint(raw)
        assert bp is not None
        patches = [
            # Empty malformed add should be skipped
            {"op": "add", "section": "architecture_modules", "target_id": "bad_empty", "value": {}},
            # Infer kind='fireplace' and wall='east' from id
            {"op": "add", "section": "architecture_modules", "target_id": "fireplace_east", "value": {"width_m": 2.0, "notes": "Marble fireplace hearth"}},
            # Duplicate add merges rather than duplicating
            {"op": "add", "section": "architecture_modules", "target_id": "fireplace_east", "value": {"height_m": 1.4, "wall": "east"}},
            # Archway on north wall (already has reading_nook alcove) is skipped
            {"op": "add", "section": "openings", "target_id": "arch_n", "value": {"kind": "archway", "wall": "north", "width_m": 2.0}},
            # Removing last window when SetSpec mentions windows is skipped
            {"op": "remove", "section": "openings", "target_id": "win_n"},
        ]
        patched, _notes = apply_patches(bp, patches, set_spec={"walls": {"north": "Large rain-streaked window"}})
        mods = {m.id: m for m in patched.architecture_modules}
        self.assertNotIn("bad_empty", mods)
        self.assertEqual(len([m for m in patched.architecture_modules if m.id == "fireplace_east"]), 1)
        self.assertEqual(mods["fireplace_east"].kind, "fireplace")
        self.assertEqual(mods["fireplace_east"].wall, "east")
        self.assertEqual(mods["fireplace_east"].height_m, 1.4)
        self.assertFalse(any(o.id == "arch_n" for o in patched.openings))
        self.assertTrue(any(o.id == "win_n" for o in patched.openings))

    def test_apply_patches_semantic_singleton_dedup(self) -> None:
        raw = _sample_blueprint_dict()
        raw["placements"].append(
            {
                "id": "arch_east_fireplace",
                "label": "Marble fireplace hearth",
                "role": "wall_fixture",
                "asset_id": None,
                "anchor": {"mode": "wall", "wall": "east", "offset_along_m": 0.0},
            }
        )
        bp, _ = parse_blueprint(raw)
        assert bp is not None
        patches = [
            # Adding entry_doors on south merges with existing entry_door
            {"op": "add", "section": "openings", "target_id": "entry_doors", "value": {"kind": "door", "wall": "south", "offset_along_m": 1.6, "width_m": 1.4}},
            # Adding fireplace_module on east removes redundant proxy placement and deduplicates
            {"op": "add", "section": "architecture_modules", "target_id": "fireplace_module", "value": {"kind": "fireplace", "wall": "east", "width_m": 1.6}},
            {"op": "add", "section": "architecture_modules", "target_id": "fireplace_other", "value": {"kind": "fireplace", "wall": "east", "width_m": 1.8}},
        ]
        patched, _notes = apply_patches(bp, patches)
        south_doors = [o for o in patched.openings if o.wall == "south" and o.kind == "door"]
        self.assertEqual(len(south_doors), 1)
        self.assertEqual(south_doors[0].width_m, 1.4)
        east_fps = [m for m in patched.architecture_modules if m.wall == "east" and m.kind == "fireplace"]
        self.assertEqual(len(east_fps), 1)
        self.assertFalse(any(p.id == "arch_east_fireplace" for p in patched.placements))

    def test_apply_patches_blocks_alcove_in_arch_doors_in_placements_and_duplicate_mirrors(self) -> None:
        raw = _sample_blueprint_dict()
        raw["placements"].append(
            {
                "id": "mirror_south",
                "label": "Gilt-framed mirror",
                "role": "wall_fixture",
                "asset_id": "mirror.glb",
                "anchor": {"mode": "wall", "wall": "south", "offset_along_m": 0.5},
            }
        )
        bp, _ = parse_blueprint(raw)
        assert bp is not None
        patches = [
            # Alcove patch aimed at architecture_modules on wall already containing reading_nook -> skipped (NOT builtin_shelving)
            {"op": "add", "section": "architecture_modules", "target_id": "dining_alcove_north", "value": {"kind": "alcove", "wall": "north", "width_m": 2.4, "depth_m": 1.2}},
            # Alcove patch aimed at architecture_modules on fresh west wall -> redirected to room.alcoves
            {"op": "add", "section": "architecture_modules", "target_id": "dining_alcove_west", "value": {"kind": "alcove", "wall": "west", "width_m": 2.4, "depth_m": 1.2}},
            # Structural door aimed at placements -> skipped
            {"op": "add", "section": "placements", "target_id": "mahogany_doors_south", "value": {"label": "Double mahogany entry doors", "role": "furniture", "anchor": {"mode": "wall", "wall": "south"}}},
            # Duplicate mirror on south wall -> merged into mirror_south
            {"op": "add", "section": "placements", "target_id": "mirror_south_revised", "value": {"label": "Revised gilt mirror", "role": "wall_fixture", "anchor": {"mode": "wall", "wall": "south", "offset_along_m": 1.0}}},
        ]
        patched, notes = apply_patches(bp, patches)
        self.assertFalse(any(m.id in ("dining_alcove_north", "dining_alcove_west") for m in patched.architecture_modules))
        self.assertTrue(any(a.id == "dining_alcove_west" and a.wall == "west" for a in patched.room.alcoves))
        self.assertFalse(any(p.id == "mahogany_doors_south" for p in patched.placements))
        south_mirrors = [p for p in patched.placements if "mirror" in p.id]
        self.assertEqual(len(south_mirrors), 1)
        self.assertEqual(south_mirrors[0].id, "mirror_south")
        self.assertEqual(south_mirrors[0].anchor.offset_along_m, 1.0)
        self.assertTrue(any("Redirected alcove patch" in n for n in notes))

    def test_validate_blueprint_completeness_flags_empty_placements_and_dangling_refs(self) -> None:
        empty_raw = _sample_blueprint_dict()
        empty_raw["placements"] = []
        empty_raw["action_zones"] = [
            {
                "id": "host_zone",
                "posture": "seated",
                "anchor": {"mode": "relative_to", "target_id": "missing_hearth", "relation": "in_front_of"},
                "facing": "north",
                "chair_id": "missing_chair",
                "surface_id": "missing_desk",
            }
        ]
        empty_bp, errs = parse_blueprint(empty_raw)
        self.assertEqual(errs, [])
        assert empty_bp is not None
        comp_errs = validate_blueprint_completeness(empty_bp, set_spec={"zones": [{"id": "host_zone", "posture": "seated"}]})
        joined = "\n".join(comp_errs)
        self.assertIn("placements is empty", joined)
        self.assertIn("missing_chair", joined)
        self.assertIn("missing_desk", joined)
        self.assertIn("missing_hearth", joined)

        complete_raw = _sample_blueprint_dict()
        complete_raw["action_zones"] = [
            {
                "id": "exec_zone",
                "posture": "seated",
                "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 1.0},
                "facing": "south",
                "chair_id": None,
                "surface_id": "main_desk",
            }
        ]
        complete_bp, errs2 = parse_blueprint(complete_raw)
        self.assertEqual(errs2, [])
        assert complete_bp is not None
        self.assertEqual(validate_blueprint_completeness(complete_bp), [])

    def test_apply_patches_protects_required_doors_blocks_balcony_module_and_ignores_unknown_asset_id(self) -> None:
        from catalog_index import CatalogIndex

        cat = CatalogIndex.from_file()
        raw = _sample_blueprint_dict()
        raw["openings"].append(
            {"id": "pocket_door_west", "kind": "door", "wall": "west", "offset_along_m": 2.0, "width_m": 0.9, "height_m": 2.2}
        )
        raw["placements"].append(
            {
                "id": "dining_table",
                "label": "Dining table with white linen",
                "role": "furniture",
                "asset_id": "ikea_table.glb",
                "anchor": {"mode": "floor", "x_m": -2.0, "y_m": 0.0},
            }
        )
        bp, _ = parse_blueprint(raw)
        assert bp is not None
        spec = {
            "walls": {
                "south": "Double mahogany entry doors",
                "west": "Dining alcove plus pocket door to bedroom",
            }
        }
        patches = [
            # Destructive door removals required by SetSpec.walls -> skipped
            {"op": "remove", "section": "openings", "target_id": "entry_door"},
            {"op": "remove", "section": "openings", "target_id": "pocket_door_west"},
            # Non-module balcony aimed at architecture_modules -> skipped
            {"op": "add", "section": "architecture_modules", "target_id": "balcony_north", "value": {"kind": "french_balcony", "wall": "north", "width_m": 4.0}},
            # Duplicate add + update trying to clobber valid asset_id with hallucinated filename -> preserves ikea_table.glb
            {"op": "add", "section": "placements", "target_id": "dining_table", "value": {"role": "furniture", "asset_id": "large_dining_table.glb", "anchor": {"mode": "floor", "x_m": -2.2, "y_m": 0.0}}},
            {"op": "update", "section": "placements", "target_id": "dining_table", "value": {"asset_id": "nonexistent_dining_table.glb"}},
        ]
        patched, notes = apply_patches(bp, patches, set_spec=spec, catalog=cat)
        op_ids = {o.id for o in patched.openings}
        self.assertIn("entry_door", op_ids)
        self.assertIn("pocket_door_west", op_ids)
        self.assertFalse(any(m.id == "balcony_north" for m in patched.architecture_modules))
        dt = next(p for p in patched.placements if p.id == "dining_table")
        self.assertEqual(dt.asset_id, "ikea_table.glb")
        self.assertTrue(any("Ignored unknown asset_id" in n for n in notes))

    def test_ceiling_type_alias_normalization(self) -> None:
        raw_beams = _sample_blueprint_dict()
        raw_beams["room"]["ceiling_type"] = "exposed_timber_beams"
        bp_beams, errs_b = parse_blueprint(raw_beams)
        self.assertEqual(errs_b, [])
        assert bp_beams is not None
        self.assertEqual(bp_beams.room.ceiling_type, "beams")

        raw_coffer = _sample_blueprint_dict()
        raw_coffer["room"]["ceiling_type"] = "coffered_tray"
        bp_coffer, errs_c = parse_blueprint(raw_coffer)
        self.assertEqual(errs_c, [])
        assert bp_coffer is not None
        self.assertEqual(bp_coffer.room.ceiling_type, "coffered")

    def test_hulls_open_walls_and_wings_schema(self) -> None:
        raw_ext = _sample_blueprint_dict()
        raw_ext["room"]["enclosure_type"] = "rooftop"
        raw_ext["room"]["ceiling_type"] = "open_sky"
        raw_ext["room"]["open_walls"] = ["south", "east", "invalid_wall", "south"]
        raw_ext["room"]["parapet_height_m"] = 0.95
        bp_ext, errs_ext = parse_blueprint(raw_ext)
        self.assertEqual(errs_ext, [])
        assert bp_ext is not None
        self.assertEqual(bp_ext.room.enclosure_type, "open_air")
        self.assertEqual(bp_ext.room.ceiling_type, "open_sky")
        self.assertEqual(bp_ext.room.open_walls, ["south", "east"])
        self.assertAlmostEqual(bp_ext.room.parapet_height_m, 0.95, places=2)

        raw_wing = _sample_blueprint_dict()
        raw_wing["room"]["enclosure_type"] = "l_shaped"
        raw_wing["room"]["wings"] = [
            {
                "id": "study_wing",
                "wall": "east",
                "offset_along_m": 0.5,
                "width_m": 3.4,
                "depth_m": 2.8,
                "partition_mode": "doorway",
                "door_width_m": 1.1,
            }
        ]
        bp_w, errs_w = parse_blueprint(raw_wing)
        self.assertEqual(errs_w, [])
        assert bp_w is not None
        self.assertEqual(bp_w.room.enclosure_type, "l_shape")
        self.assertEqual(len(bp_w.room.wings), 1)
        self.assertEqual(bp_w.room.wings[0].partition_mode, "doorway")
        self.assertAlmostEqual(bp_w.room.wings[0].door_width_m, 1.1, places=2)

        import json

        schema = blueprint_json_schema()
        room_props = schema["properties"]["room"]["properties"]
        self.assertIn("enclosure_type", room_props)
        self.assertIn("open_walls", room_props)
        self.assertIn("parapet_height_m", room_props)
        self.assertIn("wings", room_props)
        self.assertNotIn("$ref", json.dumps(schema))

    def test_validate_blueprint_completeness_requires_spec_fireplace(self) -> None:
        raw = _sample_blueprint_dict()
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        spec_fp = {"walls": {"east": "Marble fireplace hearth beside built-in credenza"}}
        comp_errs = validate_blueprint_completeness(bp, set_spec=spec_fp)
        self.assertTrue(any("fireplace" in e.lower() for e in comp_errs))

        raw_with_fp = _sample_blueprint_dict()
        raw_with_fp["architecture_modules"].append(
            {"id": "fireplace_east", "kind": "fireplace", "wall": "east", "offset_along_m": 0.0, "width_m": 1.4, "depth_m": 0.4, "height_m": 1.2}
        )
        bp2, errs2 = parse_blueprint(raw_with_fp)
        self.assertEqual(errs2, [])
        assert bp2 is not None
        self.assertEqual(validate_blueprint_completeness(bp2, set_spec=spec_fp), [])

    def test_completeness_flags_empty_relative_target_and_armchair_hearth_not_fireplace_and_bar_dedup(self) -> None:
        raw = _sample_blueprint_dict()
        raw["placements"].append(
            {
                "id": "chair_s1",
                "label": "Dining Chair",
                "role": "furniture",
                "asset_id": "dark_wood_chair.glb",
                "anchor": {"mode": "relative_to", "target_id": "", "relation": "around", "distance_m": 0.4},
            }
        )
        raw["placements"].append(
            {
                "id": "armchair_hearth",
                "label": "Upholstered hearth armchair",
                "role": "furniture",
                "asset_id": "leather_armchair.glb",
                "anchor": {"mode": "floor", "x_m": 1.5, "y_m": -1.2},
            }
        )
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        comp_errs = validate_blueprint_completeness(bp, set_spec={"walls": {"east": "Marble fireplace hearth beside credenza"}})
        joined = "\n".join(comp_errs)
        self.assertIn("chair_s1", joined)
        self.assertIn("target_id", joined)
        self.assertIn("fireplace", joined.lower())

        # apply_patches adding bar_counter on east strips duplicate wall bar_credenza placement & reparents props
        bar_raw = _sample_blueprint_dict()
        bar_raw["placements"].extend(
            [
                {
                    "id": "bar_credenza",
                    "label": "Walnut wet bar credenza",
                    "role": "furniture",
                    "asset_id": "white_dresser2.glb",
                    "anchor": {"mode": "wall", "wall": "east", "offset_along_m": 1.0},
                },
                {
                    "id": "cufflink_case_prop",
                    "label": "Cufflink case",
                    "role": "hero_prop",
                    "asset_id": None,
                    "anchor": {"mode": "on_surface", "parent_id": "bar_credenza", "region": "center"},
                },
            ]
        )
        bp_bar, _ = parse_blueprint(bar_raw)
        assert bp_bar is not None
        patched, notes = apply_patches(
            bp_bar,
            [{"op": "add", "section": "architecture_modules", "target_id": "bar_credenza", "value": {"kind": "bar_counter", "wall": "east", "offset_along_m": 1.0, "width_m": 1.8}}],
        )
        self.assertFalse(any(p.id == "bar_credenza" for p in patched.placements))
        self.assertTrue(any(m.id == "bar_credenza" and m.kind == "bar_counter" for m in patched.architecture_modules))
        prop = next(p for p in patched.placements if p.id == "cufflink_case_prop")
        self.assertEqual(prop.anchor.parent_id, "bar_credenza")
        self.assertTrue(any("covered by bar_counter" in n for n in notes))

    def test_apply_patches_relocates_misplaced_pocket_door_across_walls(self) -> None:
        raw = _sample_blueprint_dict()
        raw["openings"].append(
            {"id": "door_east_pocket", "kind": "door", "wall": "east", "offset_along_m": 2.2, "width_m": 1.0, "height_m": 2.4}
        )
        bp, _ = parse_blueprint(raw)
        assert bp is not None
        spec = {
            "walls": {
                "east": "Marble fireplace and credenza",
                "west": "Dining alcove and pocket door",
            }
        }
        patches = [
            {"op": "add", "section": "openings", "value": {"id": "door_west_alcove", "kind": "door", "wall": "west", "offset_along_m": -2.0, "width_m": 1.0, "height_m": 2.4, "notes": "Private pocket door to bedroom alcove"}},
        ]
        patched, _notes = apply_patches(bp, patches, set_spec=spec)
        pocket_doors = [o for o in patched.openings if "pocket" in o.id or o.wall in ("east", "west")]
        self.assertEqual(len(pocket_doors), 1)
        self.assertEqual(pocket_doors[0].wall, "west")
        self.assertEqual(pocket_doors[0].offset_along_m, -2.0)

    def test_rgb_255_normalization_in_palette_and_material_tint(self) -> None:
        raw = _sample_blueprint_dict()
        raw["room"].setdefault("palette", {})["wall_rgb"] = [245.0, 245.0, 245.0]
        raw["placements"][0]["material_tint"] = [245.0, 245.0, 245.0]
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        self.assertEqual(bp.room.palette.wall_rgb, [0.9608, 0.9608, 0.9608])
        self.assertEqual(bp.placements[0].material_tint, [0.9608, 0.9608, 0.9608])

    def test_optional_fireplace_or_window_completeness(self) -> None:
        raw = _sample_blueprint_dict()
        raw["openings"].append({"id": "win_n", "kind": "window", "wall": "north", "width_m": 2.4, "height_m": 1.6})
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None

        opt_spec = {"walls": {"north": "Rusted_metal_warm with fireplace or window"}}
        self.assertEqual(validate_blueprint_completeness(bp, set_spec=opt_spec), [])

        req_spec = {"walls": {"east": "Veined marble fireplace hearth"}}
        req_errs = validate_blueprint_completeness(bp, set_spec=req_spec)
        self.assertTrue(any("fireplace" in e for e in req_errs), req_errs)

    def test_booth_banquette_module_accepted_as_chair_id_in_completeness(self) -> None:
        raw = _sample_blueprint_dict()
        raw["architecture_modules"] = [
            {
                "id": "booth_w2_bench_s",
                "kind": "booth_banquette",
                "wall": "south",
                "offset_along_m": -3.0,
                "width_m": 1.15,
                "depth_m": 0.45,
                "height_m": 0.95,
            }
        ]
        raw["action_zones"].append(
            {
                "id": "booth_w2_s_zone",
                "posture": "seated",
                "facing": "north",
                "chair_id": "booth_w2_bench_s",
                "anchor": {"mode": "floor", "x_m": -3.0, "y_m": -3.2},
            }
        )
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        self.assertEqual(validate_blueprint_completeness(bp), [])

        raw["action_zones"].append(
            {
                "id": "missing_chair_zone",
                "posture": "seated",
                "facing": "north",
                "chair_id": "nonexistent_chair",
                "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 0.0},
            }
        )
        bp_bad, errs_bad = parse_blueprint(raw)
        self.assertEqual(errs_bad, [])
        assert bp_bad is not None
        comp_errs = validate_blueprint_completeness(bp_bad)
        self.assertTrue(any("nonexistent_chair" in e for e in comp_errs), comp_errs)

    def test_apply_patches_skips_fixture_and_duplicate_wainscoting(self) -> None:
        raw = _sample_blueprint_dict()
        raw["architecture_modules"] = [
            {
                "id": "west_wainscoting",
                "kind": "wainscoting",
                "wall": "west",
                "width_m": 6.0,
                "depth_m": 0.15,
                "height_m": 1.0,
                "facing": "east",
            }
        ]
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        orig_alcoves = len(bp.room.alcoves)
        patched_bp, notes = apply_patches(
            bp,
            [
                {
                    "op": "add",
                    "section": "architecture_modules",
                    "value": {
                        "id": "south_foyer_mirror",
                        "kind": "mirror",
                        "wall": "south",
                        "width_m": 0.9,
                        "depth_m": 0.1,
                        "height_m": 1.4,
                    },
                },
                {
                    "op": "add",
                    "section": "architecture_modules",
                    "value": {
                        "id": "west_dining_alcove_wainscoting",
                        "kind": "wainscoting",
                        "wall": "west",
                        "width_m": 2.2,
                        "depth_m": 0.15,
                        "height_m": 1.0,
                    },
                },
            ],
        )
        self.assertEqual(len(patched_bp.room.alcoves), orig_alcoves)
        self.assertEqual(len(patched_bp.architecture_modules), 1)
        self.assertTrue(any("non-module fixture patch 'south_foyer_mirror'" in n for n in notes), notes)
        self.assertTrue(any("duplicate wainscoting 'west_dining_alcove_wainscoting'" in n for n in notes), notes)

    def test_practical_light_intensity_scales_normalized_and_enforces_watt_floors(self) -> None:
        from blueprint_schema import PracticalLightSpec

        lamp_norm = PracticalLightSpec.from_dict({"id": "bankers_lamp", "kind": "lamp", "intensity": 1.0})
        self.assertAlmostEqual(lamp_norm.intensity, 45.0)

        lamp_low = PracticalLightSpec.from_dict({"id": "desk_lamp", "kind": "lamp", "intensity": 5.0})
        self.assertAlmostEqual(lamp_low.intensity, 25.0)

        pendant_low = PracticalLightSpec.from_dict({"id": "ceiling_pendant", "kind": "pendant", "intensity": 5.0})
        self.assertAlmostEqual(pendant_low.intensity, 45.0)

        telltale = PracticalLightSpec.from_dict({"id": "switchboard_telltale", "kind": "lamp", "intensity": 5.0})
        self.assertAlmostEqual(telltale.intensity, 5.0)

        telltale_norm = PracticalLightSpec.from_dict({"id": "panel_indicator", "kind": "lamp", "intensity": 0.5})
        self.assertAlmostEqual(telltale_norm.intensity, 6.0)


if __name__ == "__main__":
    unittest.main()
