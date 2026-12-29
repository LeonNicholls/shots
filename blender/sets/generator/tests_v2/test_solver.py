"""Offline unit tests for solver.py spatial constraint resolution and auto-repair."""

import os
import sys
import unittest

_GEN_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _GEN_DIR not in sys.path:
    sys.path.insert(0, _GEN_DIR)

from blueprint_schema import parse_blueprint  # noqa: E402
from catalog_index import CatalogIndex  # noqa: E402
from solver import infer_semantic_material_params, solve_blueprint  # noqa: E402


class TestSolver(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = CatalogIndex.from_file()

    def test_wall_collision_resolution_and_alcove_clamping(self) -> None:
        raw = {
            "set_id": "wall_pack_test",
            "room": {
                "dimensions_m": [6.0, 6.0, 3.0],
                "ceiling_type": "flat",
                "alcoves": [
                    {"id": "bay_n", "wall": "north", "offset_along_m": 0.0, "width_m": 9.0, "depth_m": 1.2}
                ],
            },
            "openings": [
                {"id": "door_s", "kind": "door", "wall": "south", "offset_along_m": 0.0, "width_m": 1.0, "height_m": 2.15}
            ],
            "placements": [
                {
                    "id": "shelf_1",
                    "label": "Bookshelf 1",
                    "role": "furniture",
                    "asset_id": None,
                    "proxy_dims_m": [1.4, 0.4, 2.0],
                    "anchor": {"mode": "wall", "wall": "west", "offset_along_m": 0.0},
                },
                {
                    "id": "shelf_2",
                    "label": "Bookshelf 2",
                    "role": "furniture",
                    "asset_id": None,
                    "proxy_dims_m": [1.4, 0.4, 2.0],
                    "anchor": {"mode": "wall", "wall": "west", "offset_along_m": 0.0},
                },
            ],
            "action_zones": [],
            "lighting": {"preset": "office_day", "time_of_day": "day", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertIsNotNone(res.solved)
        assert res.solved is not None
        # Alcove width clamped inside 6m room
        self.assertLessEqual(res.solved.alcoves[0].width_m, 5.5)
        # Shelves separated along west wall (Y axis) by >= width + 0.15m
        s1, s2 = res.solved.placements[0], res.solved.placements[1]
        self.assertGreaterEqual(abs(s1.location_xyz[1] - s2.location_xyz[1]), 1.54)

    def test_relative_desk_chair_surface_clamp_light_clamp_and_zone_synthesis(self) -> None:
        raw = {
            "set_id": "exec_solver_test",
            "room": {"dimensions_m": [7.0, 8.0, 3.0], "ceiling_type": "flat"},
            "openings": [
                {"id": "door_e", "kind": "door", "wall": "east", "offset_along_m": -2.5, "width_m": 1.0, "height_m": 2.15}
            ],
            "placements": [
                {
                    "id": "desk_lamp",
                    "label": "Lamp",
                    "role": "hero_prop",
                    "asset_id": "nonexistent_lamp_xyz.glb",
                    "proxy_dims_m": [0.25, 0.25, 0.4],
                    "anchor": {"mode": "on_surface", "parent_id": "exec_desk", "region": "center", "offset_xy": [4.0, -4.0]},
                },
                {
                    "id": "exec_chair",
                    "label": "Exec Chair",
                    "role": "furniture",
                    "asset_id": "office_chair.glb",
                    "anchor": {"mode": "relative_to", "target_id": "exec_desk", "relation": "behind", "distance_m": 0.45, "facing": "toward_target"},
                },
                {
                    "id": "exec_desk",
                    "label": "Exec Desk",
                    "role": "furniture",
                    "asset_id": "executive_desk.glb",
                    "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 2.2, "facing": "south"},
                },
                {
                    "id": "blocked_table",
                    "label": "Side Table",
                    "role": "furniture",
                    "asset_id": None,
                    "proxy_dims_m": [0.6, 0.6, 0.6],
                    "anchor": {"mode": "floor", "x_m": 3.1, "y_m": -2.5, "facing": "west"},
                },
            ],
            "action_zones": [
                {
                    "id": "exec_at_desk_zone",
                    "posture": "seated",
                    "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 0.0},
                    "facing": "south",
                    "chair_id": "exec_chair",
                    "surface_id": "exec_desk",
                }
            ],
            "lighting": {
                "preset": "office_day",
                "time_of_day": "day",
                "contrast_ratio": "balanced",
                "practicals": [{"id": "oob_light", "kind": "lamp", "x_m": 99.0, "y_m": -50.0, "z_m": 12.0}],
            },
        }
        set_spec = {
            "set_id": "exec_solver_test",
            "zones": [
                {"id": "exec_at_desk_zone", "posture": "seated", "facing": "south"},
                {"id": "door_entry_zone", "posture": "standing", "facing": "north", "wall": "south"},
            ],
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        res = solve_blueprint(bp, set_spec=set_spec, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None

        by_id = {p.id: p for p in res.solved.placements}
        desk = by_id["exec_desk"]
        chair = by_id["exec_chair"]
        lamp = by_id["desk_lamp"]
        # Chair should sit north of south-facing desk (y > desk.y) and face south (compass 180)
        self.assertGreater(chair.location_xyz[1], desk.location_xyz[1])
        self.assertEqual(chair.compass_deg, 180.0)
        # Lamp resolved as primitive_proxy and clamped inside desk top bounds
        self.assertEqual(lamp.resolution_mode, "primitive_proxy")
        self.assertLess(abs(lamp.surface_offset_xy[0]), desk.dims_m[0] * 0.5)
        self.assertLess(abs(lamp.surface_offset_xy[1]), desk.dims_m[1] * 0.5)
        # Out-of-bounds practical light clamped inside [-3.5, 3.5] x [-4.0, 4.0] x [0.35, 3.0]
        pl = res.solved.practicals[0]
        self.assertLessEqual(pl.location_xyz[0], 3.25)
        self.assertGreaterEqual(pl.location_xyz[1], -3.75)
        self.assertLessEqual(pl.location_xyz[2], 2.82)
        # Missing SetSpec zone auto-synthesized
        zids = {z.id for z in res.solved.action_zones}
        self.assertEqual(zids, {"exec_at_desk_zone", "door_entry_zone"})
        exec_zone = next(z for z in res.solved.action_zones if z.id == "exec_at_desk_zone")
        self.assertEqual(exec_zone.chair_object, "exec_chair")
        self.assertEqual(exec_zone.surface_object, "exec_desk")
        self.assertIsNotNone(exec_zone.seat_pan_z)

    def test_cycle_detection_auto_breaks_generic_cycle(self) -> None:
        raw = {
            "set_id": "cycle_test",
            "room": {"dimensions_m": [5.0, 5.0, 3.0], "ceiling_type": "flat"},
            "openings": [],
            "placements": [
                {"id": "a", "label": "A", "role": "furniture", "anchor": {"mode": "relative_to", "target_id": "b"}},
                {"id": "b", "label": "B", "role": "furniture", "anchor": {"mode": "relative_to", "target_id": "a"}},
            ],
            "action_zones": [],
            "lighting": {"preset": "office_day", "time_of_day": "day", "contrast_ratio": "balanced"},
        }
        bp, _ = parse_blueprint(raw)
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        self.assertIsNotNone(res.solved)
        assert res.solved is not None
        self.assertTrue(any("a -> b -> a" in msg for msg in res.auto_fixes), res.auto_fixes)
        by_id = {p.id: p for p in res.solved.placements}
        self.assertTrue(any(by_id[k].anchor_mode == "floor" for k in ("a", "b")))

    def test_overlap_separation_chair_facing_and_giant_glb_scale_guard(self) -> None:
        raw = {
            "set_id": "overlap_and_scale_test",
            "room": {"dimensions_m": [7.5, 6.0, 3.2], "ceiling_type": "flat"},
            "openings": [],
            "placements": [
                {
                    "id": "hearth_armchair_a",
                    "label": "Armchair A",
                    "role": "furniture",
                    "asset_id": "leather_armchair.glb",
                    "anchor": {"mode": "floor", "x_m": 2.2, "y_m": -0.2, "facing": "east"},
                },
                {
                    "id": "hearth_armchair_b",
                    "label": "Armchair B",
                    "role": "furniture",
                    "asset_id": "leather_armchair.glb",
                    "anchor": {"mode": "floor", "x_m": 2.2, "y_m": 0.4, "facing": "east"},
                },
                {
                    "id": "dining_table",
                    "label": "Penthouse dining table",
                    "role": "furniture",
                    "asset_id": None,
                    "target_dims_m": [2.4, 1.2, 0.76],
                    "anchor": {"mode": "floor", "x_m": -1.8, "y_m": 1.2, "facing": "east"},
                },
                {
                    "id": "chair_1",
                    "label": "Dining chair",
                    "role": "furniture",
                    "asset_id": None,
                    "target_dims_m": [0.5, 0.5, 0.9],
                    "anchor": {"mode": "relative_to", "target_id": "dining_table", "relation": "in_front_of", "distance_m": 0.35, "facing": "south"},
                },
                {
                    "id": "giant_coffee_table",
                    "label": "Coffee table",
                    "role": "furniture",
                    "asset_id": "dark_coffee_table.glb",
                    "anchor": {"mode": "floor", "x_m": 0.0, "y_m": -1.5, "facing": "north"},
                },
            ],
            "action_zones": [],
            "lighting": {"preset": "luxury_warm_night", "time_of_day": "night", "contrast_ratio": "dramatic_3_to_1"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertIsNotNone(res.solved)
        assert res.solved is not None
        by_id = {p.id: p for p in res.solved.placements}

        # Armchairs separated by >= ox/od + 0.10m
        a = by_id["hearth_armchair_a"]
        b = by_id["hearth_armchair_b"]
        dy = abs(a.location_xyz[1] - b.location_xyz[1])
        self.assertGreaterEqual(dy, 1.0)
        self.assertTrue(any("Separated overlapping" in f for f in res.auto_fixes))

        # Dining table & chair auto-matched to real GLBs, and chair faces West (270) toward table at East (+X)
        self.assertEqual(by_id["dining_table"].asset_id, "ikea_table.glb")
        self.assertEqual(by_id["chair_1"].asset_id, "dark_wood_chair.glb")
        self.assertEqual(by_id["chair_1"].compass_deg, 270.0)
        self.assertEqual(by_id["chair_1"].yaw_deg, 270.0)

        # Giant 11.8m dark_coffee_table.glb clamped to sane <= 1.6m max dim
        self.assertLessEqual(max(by_id["giant_coffee_table"].dims_m), 1.6)

    def test_wall_practical_light_preserves_wall_anchor_mode(self) -> None:
        raw = {
            "set_id": "sconce_mode_test",
            "room": {"dimensions_m": [6.0, 6.0, 3.0], "ceiling_type": "flat"},
            "openings": [],
            "placements": [
                {
                    "id": "alcove_sconce",
                    "label": "Wall Sconce",
                    "role": "practical_light",
                    "asset_id": None,
                    "proxy_dims_m": [0.15, 0.12, 0.30],
                    "anchor": {"mode": "wall", "wall": "west", "offset_along_m": 0.5, "z_from_floor_m": 1.8},
                }
            ],
            "action_zones": [],
            "lighting": {"preset": "luxury_warm_night", "time_of_day": "night", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertIsNotNone(res.solved)
        assert res.solved is not None
        self.assertEqual(res.solved.placements[0].anchor_mode, "wall")

    def test_window_drapes_split_wainscot_exempt_and_static_obstacle_separation(self) -> None:
        raw = {
            "set_id": "v1_guards_test",
            "room": {"dimensions_m": [7.5, 6.0, 3.2], "ceiling_type": "flat"},
            "openings": [
                {"id": "north_win", "kind": "window", "wall": "north", "offset_along_m": 0.0, "width_m": 4.6, "height_m": 2.2, "sill_z_m": 0.4}
            ],
            "architecture_modules": [
                {"id": "fp_east", "kind": "fireplace", "wall": "east", "offset_along_m": 0.0, "width_m": 1.4, "depth_m": 0.5, "height_m": 1.2}
            ],
            "placements": [
                # Full-wall wainscoting must NOT block East wall intervals
                {"id": "wainscoting_east", "label": "Walnut Wainscoting East", "role": "wall_fixture", "asset_id": None, "proxy_dims_m": [6.0, 0.04, 1.1], "anchor": {"mode": "wall", "wall": "east", "offset_along_m": 0.0}},
                # Duplicate proxy fireplace on East wall must be dropped
                {"id": "arch_east_fireplace", "label": "Marble fireplace hearth", "role": "wall_fixture", "asset_id": None, "proxy_dims_m": [1.4, 0.5, 1.2], "anchor": {"mode": "wall", "wall": "east", "offset_along_m": -1.6}},
                # Bookcase on East wall must pack cleanly without overlapping fireplace
                {"id": "bookcase_east", "label": "Bookcase", "role": "furniture", "asset_id": "book_case.glb", "target_dims_m": [1.2, 0.36, 2.2], "anchor": {"mode": "wall", "wall": "east", "offset_along_m": -2.0}},
                # Solid 5m drapery over north_win must split into _left and _right panels
                {"id": "arch_draperies_north", "label": "Emerald velvet drapes", "role": "wall_fixture", "asset_id": None, "proxy_dims_m": [5.0, 0.08, 3.0], "anchor": {"mode": "wall", "wall": "north", "offset_along_m": 0.0}},
                # Armchair placed colliding into fp_east must be pushed clear of static arch obstacle
                {"id": "armchair_1", "label": "Hearth armchair", "role": "furniture", "asset_id": "leather_armchair.glb", "target_dims_m": [0.9, 0.85, 0.82], "anchor": {"mode": "floor", "x_m": 3.4, "y_m": 0.0, "facing": "west"}},
                # Wall-mode dining table + chair placed overlapping table must separate
                {"id": "dining_table", "label": "Dining table", "role": "furniture", "asset_id": "ikea_table.glb", "target_dims_m": [1.8, 1.0, 0.76], "anchor": {"mode": "wall", "wall": "west", "offset_along_m": -1.8}},
                {"id": "dining_chair_bad", "label": "Dining chair", "role": "furniture", "asset_id": "dark_wood_chair.glb", "target_dims_m": [0.48, 0.52, 0.92], "anchor": {"mode": "floor", "x_m": -3.1, "y_m": -1.8, "facing": "west"}},
            ],
            "action_zones": [],
            "lighting": {"preset": "luxury_warm_night", "time_of_day": "night", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertIsNotNone(res.solved)
        assert res.solved is not None
        by_id = {p.id: p for p in res.solved.placements}

        # Duplicate fireplace dropped; drapery split into 2 narrow flanking panels
        self.assertNotIn("arch_east_fireplace", by_id)
        self.assertNotIn("arch_draperies_north", by_id)
        self.assertIn("arch_draperies_north_left", by_id)
        self.assertIn("arch_draperies_north_right", by_id)
        self.assertLessEqual(by_id["arch_draperies_north_left"].dims_m[0], 0.40)
        self.assertLessEqual(by_id["arch_draperies_north_right"].dims_m[0], 0.40)

        # Bookcase stays on East wall disjoint from fp_east (|y_book - y_fp| >= 0.6 + 0.7 + 0.15)
        fp = res.solved.architecture_modules[0]
        bc = by_id["bookcase_east"]
        self.assertGreaterEqual(abs(bc.location_xyz[1] - fp.location_xyz[1]), 1.44)

        # Armchair pushed clear of fp_east static obstacle (x <= 3.75 - 0.5 - 0.425)
        ac = by_id["armchair_1"]
        self.assertLess(ac.location_xyz[0], fp.location_xyz[0] - fp.dims_m[1] * 0.5 - ac.dims_m[1] * 0.5 + 0.05)

        # Floor chair separated from wall-mode dining_table
        dt = by_id["dining_table"]
        dc = by_id["dining_chair_bad"]
        ov_x = (dt.dims_m[1] * 0.5 + dc.dims_m[0] * 0.5) - abs(dt.location_xyz[0] - dc.location_xyz[0])
        ov_y = (dt.dims_m[0] * 0.5 + dc.dims_m[1] * 0.5) - abs(dt.location_xyz[1] - dc.location_xyz[1])
        self.assertTrue(ov_x <= 0.01 or ov_y <= 0.01)

    def test_semantic_materials_and_wet_glass_detection(self) -> None:
        pal = {"accent_rgb": [0.0, 0.35, 0.28], "trim_rgb": [0.42, 0.32, 0.20]}
        fp_rgb, fp_rough, fp_metal = infer_semantic_material_params("fireplace", "marble_hearth", pal)
        self.assertGreater(fp_rgb[0], 0.7)
        self.assertLess(fp_rough, 0.4)
        self.assertEqual(fp_metal, 0.0)
        # Generic fireplace without marble keyword should still avoid emerald accent_rgb
        fp2_rgb, _r2, _m2 = infer_semantic_material_params("fireplace", "fireplace_module", pal)
        self.assertGreater(fp2_rgb[0], 0.65)
        brass_rgb, brass_r, brass_m = infer_semantic_material_params("", "Brass magnifying glass", pal)
        self.assertGreater(brass_m, 0.5)
        self.assertLess(brass_r, 0.35)
        self.assertGreater(brass_rgb[0], brass_rgb[2])

        raw = {
            "set_id": "wet_glass_test",
            "room": {"dimensions_m": [6.0, 6.0, 3.0], "ceiling_type": "flat"},
            "openings": [
                {"id": "rain_win", "kind": "window", "wall": "north", "width_m": 2.4, "height_m": 2.0, "backdrop_description": "Heavy rain downpour at night"},
                {"id": "dry_win", "kind": "window", "wall": "east", "width_m": 1.5, "height_m": 1.5, "backdrop_description": "Clear sunny courtyard"},
            ],
            "placements": [],
            "action_zones": [],
            "lighting": {"preset": "luxury_warm_night", "time_of_day": "night", "contrast_ratio": "dramatic_3_to_1"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        res = solve_blueprint(bp, catalog=self.catalog)
        assert res.solved is not None
        ops = {op.id: op for op in res.solved.openings}
        self.assertTrue(ops["rain_win"].wet_glass)
        self.assertFalse(ops["dry_win"].wet_glass)

    def test_surface_2d_packing_and_small_proxy_caps(self) -> None:
        props = [
            {
                "id": f"doc_folio_{i}",
                "label": f"Escrow document {i}",
                "role": "hero_prop",
                "asset_id": None,
                "proxy_dims_m": [0.9, 0.8, 0.4],
                "anchor": {"mode": "on_surface", "parent_id": "dining_table", "region": "center"},
            }
            for i in range(8)
        ]
        raw = {
            "set_id": "surface_pack_test",
            "room": {"dimensions_m": [6.0, 6.0, 3.0], "ceiling_type": "flat"},
            "openings": [{"id": "door_s", "kind": "door", "wall": "south", "offset_along_m": 0.0, "width_m": 0.95, "height_m": 2.15}],
            "placements": [
                {"id": "dining_table", "label": "Dining Table", "role": "furniture", "asset_id": "ikea_table.glb", "target_dims_m": [1.8, 1.0, 0.76], "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 0.0, "facing": "south"}},
                *props,
            ],
            "action_zones": [],
            "lighting": {"preset": "office_day", "time_of_day": "day", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        res = solve_blueprint(bp, catalog=self.catalog)
        assert res.solved is not None
        children = [p for p in res.solved.placements if p.surface_parent_id == "dining_table"]
        self.assertEqual(len(children), 8)
        for c in children:
            self.assertLessEqual(c.dims_m[0], 0.321)
            self.assertLessEqual(c.dims_m[2], 0.051)
            self.assertLess(abs(c.surface_offset_xy[0]), 0.90)
            self.assertLess(abs(c.surface_offset_xy[1]), 0.50)
        for i in range(len(children)):
            a = children[i]
            for j in range(i + 1, len(children)):
                b = children[j]
                ov_x = (a.dims_m[0] * 0.5 + b.dims_m[0] * 0.5) - abs(a.surface_offset_xy[0] - b.surface_offset_xy[0])
                ov_y = (a.dims_m[1] * 0.5 + b.dims_m[1] * 0.5) - abs(a.surface_offset_xy[1] - b.surface_offset_xy[1])
                self.assertTrue(ov_x <= 0.005 or ov_y <= 0.005, f"{a.id} overlapped {b.id}")

    def test_seating_ergonomics_fixes_back_to_back_lounge_and_dining_chair(self) -> None:
        raw = {
            "set_id": "seating_ergo_test",
            "room": {"dimensions_m": [7.0, 6.0, 3.2], "ceiling_type": "flat"},
            "openings": [{"id": "door_s", "kind": "door", "wall": "south", "offset_along_m": 0.0, "width_m": 0.95, "height_m": 2.15}],
            "architecture_modules": [
                {"id": "fp_east", "kind": "fireplace", "wall": "east", "offset_along_m": 0.0, "width_m": 1.4, "depth_m": 0.5, "height_m": 1.2}
            ],
            "placements": [
                {"id": "armchair_a", "label": "Armchair A", "role": "furniture", "asset_id": "leather_armchair.glb", "anchor": {"mode": "floor", "x_m": 1.6, "y_m": 0.0, "facing": "west"}},
                {"id": "armchair_b", "label": "Armchair B", "role": "furniture", "asset_id": "leather_armchair.glb", "anchor": {"mode": "floor", "x_m": 2.4, "y_m": 0.0, "facing": "east"}},
                {"id": "dining_table", "label": "Dining Table", "role": "furniture", "asset_id": "ikea_table.glb", "target_dims_m": [1.6, 0.9, 0.76], "anchor": {"mode": "floor", "x_m": -1.5, "y_m": 0.5, "facing": "south"}},
                {"id": "dining_chair_bad", "label": "Dining Chair", "role": "furniture", "asset_id": "dark_wood_chair.glb", "anchor": {"mode": "relative_to", "target_id": "dining_table", "relation": "in_front_of", "distance_m": 0.4, "facing": "south"}},
            ],
            "action_zones": [],
            "lighting": {"preset": "luxury_warm_night", "time_of_day": "night", "contrast_ratio": "dramatic_3_to_1"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        res = solve_blueprint(bp, catalog=self.catalog)
        assert res.solved is not None
        by_id = {p.id: p for p in res.solved.placements}
        # Armchair A faced west (270) away from fireplace while back-to-back with B; should turn east (90) toward hearth
        self.assertEqual(by_id["armchair_a"].compass_deg, 90.0)
        # Dining chair was south of table facing south (away); should turn north (0) toward table
        self.assertEqual(by_id["dining_chair_bad"].compass_deg, 0.0)

    def test_walkability_bfs_slot_expectations_and_tod_normalization(self) -> None:
        raw = {
            "set_id": "walk_slot_tod_test",
            "room": {"dimensions_m": [5.0, 5.0, 3.0], "ceiling_type": "flat"},
            "openings": [{"id": "door_s", "kind": "door", "wall": "south", "offset_along_m": 0.0, "width_m": 0.95, "height_m": 2.15}],
            "placements": [
                {"id": "table_center", "label": "Dining Table", "role": "furniture", "asset_id": "ikea_table.glb", "target_dims_m": [1.6, 0.9, 0.76], "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 0.0, "facing": "south"}},
                # Place all 3 props on the WRONG side of actor facing north (right prop placed left)
                {"id": "PROP_L", "label": "Left prop", "role": "hero_prop", "asset_id": None, "proxy_dims_m": [0.15, 0.15, 0.04], "anchor": {"mode": "on_surface", "parent_id": "table_center", "region": "right"}},
                {"id": "PROP_R", "label": "Right prop", "role": "hero_prop", "asset_id": None, "proxy_dims_m": [0.15, 0.15, 0.04], "anchor": {"mode": "on_surface", "parent_id": "table_center", "region": "left"}},
                {"id": "PROP_C", "label": "Center prop", "role": "hero_prop", "asset_id": None, "proxy_dims_m": [0.15, 0.15, 0.04], "anchor": {"mode": "on_surface", "parent_id": "table_center", "region": "center"}},
            ],
            "action_zones": [
                {"id": "host_zone", "posture": "standing", "facing": "north", "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 1.7}}
            ],
            "lighting": {"preset": "luxury_warm_night", "time_of_day": "night", "contrast_ratio": "dramatic_3_to_1", "lighting_states": ["day", "night"]},
        }
        set_spec = {
            "set_id": "walk_slot_tod_test",
            "zones": [{"id": "host_zone", "posture": "standing", "facing": "north"}],
            "hero_props": [
                {"id": "$PROP_L", "placement": {"type": "surface", "zone": "host_zone", "surface": "front_left"}},
                {"id": "$PROP_R", "placement": {"type": "surface", "zone": "host_zone", "surface": "front_right"}},
                {"id": "$PROP_C", "placement": {"type": "surface", "zone": "host_zone", "surface": "center"}},
            ],
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        res = solve_blueprint(bp, set_spec=set_spec, catalog=self.catalog)
        assert res.solved is not None
        self.assertTrue(any("HERO_PROP_SLOT_WARNING" in w for w in res.warnings))
        tod_cfgs = res.solved.lighting.get("lighting_state_configs") or []
        self.assertEqual([c["id"] for c in tod_cfgs], ["day", "night"])
        self.assertEqual(tod_cfgs[1]["exterior"], "night")

        # Blocked room test: massive 4.8m wide counter cutting room in half should emit WALKABILITY_WARNING
        blocked_raw = {
            "set_id": "blocked_walk_test",
            "room": {"dimensions_m": [5.0, 6.0, 3.0], "ceiling_type": "flat"},
            "openings": [{"id": "door_s", "kind": "door", "wall": "south", "offset_along_m": 0.0, "width_m": 0.95, "height_m": 2.15}],
            "architecture_modules": [
                {"id": "bar_wall", "kind": "bar_counter", "wall": None, "x_m": 0.0, "y_m": 0.0, "width_m": 4.9, "depth_m": 0.8, "height_m": 1.0, "facing": "south"}
            ],
            "placements": [],
            "action_zones": [{"id": "far_zone", "posture": "standing", "facing": "south", "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 2.1}}],
            "lighting": {"preset": "office_day", "time_of_day": "day", "contrast_ratio": "balanced"},
        }
        bp2, errs2 = parse_blueprint(blocked_raw)
        self.assertEqual(errs2, [])
        res2 = solve_blueprint(bp2, catalog=self.catalog)
        self.assertTrue(any("WALKABILITY_WARNING" in w for w in res2.warnings))

    def test_dual_band_wall_dressing_paired_sconces_and_eye_level_heights(self) -> None:
        raw = {
            "set_id": "wall_dressing_test",
            "room": {"dimensions_m": [6.0, 6.0, 3.2], "ceiling_type": "flat"},
            "openings": [{"id": "door_s", "kind": "door", "wall": "south", "offset_along_m": 0.0, "width_m": 0.95, "height_m": 2.15}],
            "architecture_modules": [
                {"id": "fp_east", "kind": "fireplace", "wall": "east", "offset_along_m": 0.0, "width_m": 1.4, "depth_m": 0.5, "height_m": 1.2}
            ],
            "placements": [
                {"id": "credenza_west", "label": "Walnut credenza sideboard", "role": "furniture", "asset_id": "white_dresser2.glb", "target_dims_m": [1.8, 0.55, 0.85], "anchor": {"mode": "wall", "wall": "west", "offset_along_m": 0.0}},
                {"id": "mirror_west", "label": "Gilt-framed mirror", "role": "wall_fixture", "asset_id": None, "proxy_dims_m": [1.1, 0.05, 0.9], "anchor": {"mode": "wall", "wall": "west", "offset_along_m": 0.0, "z_from_floor_m": 0.0}},
                {"id": "sconce_e1", "label": "Brass wall sconce 1", "role": "practical_light", "asset_id": None, "proxy_dims_m": [0.16, 0.14, 0.30], "anchor": {"mode": "wall", "wall": "east", "offset_along_m": -2.2, "z_from_floor_m": 0.0}},
                {"id": "sconce_e2", "label": "Brass wall sconce 2", "role": "practical_light", "asset_id": None, "proxy_dims_m": [0.16, 0.14, 0.30], "anchor": {"mode": "wall", "wall": "east", "offset_along_m": 2.2, "z_from_floor_m": 0.0}},
            ],
            "action_zones": [],
            "lighting": {"preset": "domestic_warm", "time_of_day": "night", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        res = solve_blueprint(bp, catalog=self.catalog)
        assert res.solved is not None
        by_id = {p.id: p for p in res.solved.placements}
        # Mirror stays on west wall (X < 0) cleanly above credenza (+0.10m above 0.85m = >= 0.95m)
        mir = by_id["mirror_west"]
        self.assertLess(mir.location_xyz[0], -2.5)
        self.assertGreaterEqual(mir.desired_bottom_z, 0.95)
        # Paired sconces flank fireplace symmetrically along Y on east wall at standard eye-level height
        s1, s2 = by_id["sconce_e1"], by_id["sconce_e2"]
        self.assertGreater(s1.location_xyz[0], 2.5)
        self.assertGreater(s2.location_xyz[0], 2.5)
        self.assertAlmostEqual(s1.location_xyz[1], -s2.location_xyz[1], places=2)
        self.assertGreaterEqual(s1.desired_bottom_z, 1.45)

    def test_aspect_ratio_guard_bedroom_priors_lu_grouping_and_rugs(self) -> None:
        raw = {
            "set_id": "priors_and_rugs_test",
            "room": {"dimensions_m": [8.0, 7.0, 3.2], "ceiling_type": "flat"},
            "openings": [
                {"id": "door_s", "kind": "door", "wall": "south", "offset_along_m": -2.5, "width_m": 0.95, "height_m": 2.15},
                {"id": "win_n", "kind": "window", "wall": "north", "offset_along_m": 0.0, "width_m": 3.5, "height_m": 2.0, "sill_z_m": 0.7},
            ],
            "architecture_modules": [
                {"id": "fp_east", "kind": "fireplace", "wall": "east", "offset_along_m": 0.0, "width_m": 1.4, "depth_m": 0.5, "height_m": 1.2}
            ],
            "placements": [
                # Distorted chair aspect ratio (4x width stretch)
                {"id": "dining_table", "label": "Dining Table", "role": "furniture", "asset_id": "ikea_table.glb", "target_dims_m": [1.8, 1.0, 0.76], "anchor": {"mode": "floor", "x_m": -2.0, "y_m": 1.5, "facing": "south"}},
                {"id": "stretched_chair", "label": "Dining Chair", "role": "furniture", "asset_id": "dark_wood_chair.glb", "target_dims_m": [2.4, 0.45, 0.85], "anchor": {"mode": "floor", "x_m": -2.0, "y_m": 0.3, "facing": "north"}},
                # Sofa + armchair directly in sofa->fireplace sightline
                {"id": "sofa_1", "label": "Salon sofa", "role": "furniture", "asset_id": "white_couch.glb", "anchor": {"mode": "floor", "x_m": 1.0, "y_m": 0.0, "facing": "east"}},
                {"id": "chair_block", "label": "Lounge armchair", "role": "furniture", "asset_id": "leather_armchair.glb", "target_dims_m": [0.9, 0.85, 0.82], "anchor": {"mode": "floor", "x_m": 2.2, "y_m": 0.0, "facing": "east"}},
                # Bed blocking north window + unaligned nightstands
                {"id": "bed_main", "label": "Double bed", "role": "furniture", "asset_id": "bed.glb", "target_dims_m": [1.6, 2.1, 1.1], "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 2.3, "facing": "south"}},
                {"id": "ns_1", "label": "Nightstand 1", "role": "furniture", "asset_id": "wood_side_table.glb", "anchor": {"mode": "floor", "x_m": -3.0, "y_m": -2.5, "facing": "east"}},
                {"id": "ns_2", "label": "Nightstand 2", "role": "furniture", "asset_id": "wood_side_table.glb", "anchor": {"mode": "floor", "x_m": -3.0, "y_m": -1.5, "facing": "east"}},
            ],
            "action_zones": [],
            "lighting": {"preset": "domestic_warm", "time_of_day": "day", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        res = solve_blueprint(bp, catalog=self.catalog)
        assert res.solved is not None
        by_id = {p.id: p for p in res.solved.placements}
        # Aspect-ratio guard prevents 4x stretch on chair
        sc = by_id["stretched_chair"]
        self.assertLessEqual(max(sc.scale_xyz) / min(sc.scale_xyz), 3.1)
        # Chair blocking sofa->fireplace axis moves laterally off Y=0 corridor
        self.assertGreaterEqual(abs(by_id["chair_block"].location_xyz[1]), 0.85)
        # Bed moved off north window wall
        self.assertLess(by_id["bed_main"].location_xyz[1], 1.8)
        # Area rugs synthesized for lounge & dining clusters
        rug_ids = {r["id"] for r in res.solved.rugs}
        self.assertIn("rug_lounge", rug_ids)
        self.assertIn("rug_dining", rug_ids)

    def test_category_scale_guard_practical_proxy_caps_shadow_dedup_and_floor_lamp_sep(self) -> None:
        raw = {
            "set_id": "qwen4_fixes_test",
            "room": {"dimensions_m": [7.5, 6.0, 3.2], "ceiling_type": "flat"},
            "openings": [{"id": "door_s", "kind": "door", "wall": "south", "offset_along_m": 2.0, "width_m": 1.2, "height_m": 2.2}],
            "placements": [
                # Duplicate dining table: proxy + restaurant_table.glb (should consolidate & remap restaurant_table -> ikea_table)
                {"id": "dining_table", "label": "Main dining table", "role": "furniture", "asset_id": None, "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 0.0}},
                {"id": "dining_table_surface", "label": "Dining table (catalog)", "role": "furniture", "asset_id": "restaurant_table.glb", "target_dims_m": [1.8, 1.1, 0.76], "anchor": {"mode": "floor", "x_m": -2.0, "y_m": 0.5}},
                # Shadow mirror pair: proxy + mirror.glb
                {"id": "entry_mirror", "label": "Gilt-framed wall mirror", "role": "wall_fixture", "asset_id": None, "proxy_dims_m": [0.9, 0.06, 1.4], "anchor": {"mode": "wall", "wall": "west", "offset_along_m": 0.0}},
                {"id": "entry_mirror_asset", "label": "Gilt-framed wall mirror", "role": "wall_fixture", "asset_id": "mirror.glb", "target_dims_m": [0.9, 0.06, 1.4], "anchor": {"mode": "wall", "wall": "west", "offset_along_m": -0.5}},
                # Shadow standing lamp pair + armchair overlapping standing lamp
                {"id": "standing_lamp_corner", "label": "Standing lamp near window", "role": "practical_light", "asset_id": None, "anchor": {"mode": "floor", "x_m": 2.2, "y_m": 2.0}},
                {"id": "standing_lamp_asset", "label": "Standing lamp", "role": "practical_light", "asset_id": "standing_lamp.glb", "anchor": {"mode": "floor", "x_m": 2.2, "y_m": 2.0}},
                {"id": "armchair_1", "label": "Leather armchair", "role": "furniture", "asset_id": "leather_armchair.glb", "anchor": {"mode": "floor", "x_m": 2.2, "y_m": 2.0}},
                # Practical proxy with missing GLB & no proxy_dims_m on dining_table -> must NOT be 0.9x0.6x0.75
                {"id": "brass_lamp_proxy", "label": "Small brass table light", "role": "practical_light", "asset_id": "nonexistent_lamp_99.glb", "anchor": {"mode": "on_surface", "parent_id": "dining_table", "region": "center"}},
            ],
            "action_zones": [
                {"id": "supper_zone", "posture": "seated", "facing": "east", "anchor": {"mode": "floor", "x_m": -2.6, "y_m": 0.5}, "surface_id": "dining_table"}
            ],
            "lighting": {"preset": "luxury_warm_night", "time_of_day": "night", "contrast_ratio": "dramatic_3_to_1"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        res = solve_blueprint(bp, set_spec={"set_id": "penthouse_salon", "slug": "INT. PENTHOUSE SALON - NIGHT"}, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None
        by_id = {p.id: p for p in res.solved.placements}

        # Shadow duplicates dropped cleanly
        self.assertNotIn("dining_table", by_id)
        self.assertIn("dining_table_surface", by_id)
        self.assertEqual(by_id["dining_table_surface"].asset_id, "ikea_table.glb")
        self.assertNotIn("entry_mirror", by_id)
        self.assertIn("entry_mirror_asset", by_id)
        self.assertNotIn("standing_lamp_corner", by_id)
        self.assertIn("standing_lamp_asset", by_id)

        # Child + action zone reparented from dropped dining_table -> dining_table_surface
        self.assertEqual(by_id["brass_lamp_proxy"].surface_parent_id, "dining_table_surface")
        self.assertEqual(res.solved.action_zones[0].surface_object, "dining_table_surface")

        # Practical proxy without proxy_dims_m stays tabletop-sized
        self.assertLessEqual(by_id["brass_lamp_proxy"].dims_m[0], 0.32)
        self.assertLessEqual(by_id["brass_lamp_proxy"].dims_m[2], 0.45)

        # Oversized leather_armchair.glb (1.903m native) normalized <= 0.98m
        ac = by_id["armchair_1"]
        self.assertLessEqual(max(ac.dims_m), 0.98)

        # Floor-standing lamp separated from armchair
        sl = by_id["standing_lamp_asset"]
        ov_x = (ac.dims_m[0] * 0.5 + sl.dims_m[0] * 0.5) - abs(ac.location_xyz[0] - sl.location_xyz[0])
        ov_y = (ac.dims_m[1] * 0.5 + sl.dims_m[1] * 0.5) - abs(ac.location_xyz[1] - sl.location_xyz[1])
        self.assertTrue(ov_x <= 0.01 or ov_y <= 0.01)

    def test_solver_drops_bogus_alcove_and_door_shrinks_wall_credenza_and_normalizes_mirror(self) -> None:
        raw = {
            "set_id": "credenza_mirror_cleanup_test",
            "room": {
                "dimensions_m": [7.5, 6.0, 3.2],
                "ceiling_type": "flat",
                "alcoves": [{"id": "dining_alcove", "wall": "west", "offset_along_m": 0.0, "width_m": 2.6, "depth_m": 1.3}],
            },
            "openings": [{"id": "door_s", "kind": "door", "wall": "south", "offset_along_m": -1.5, "width_m": 1.4, "height_m": 2.2}],
            "architecture_modules": [
                {"id": "fireplace_east", "kind": "fireplace", "wall": "east", "offset_along_m": 0.0, "width_m": 1.5, "depth_m": 0.5, "height_m": 1.2},
                # Bogus alcove mistakenly encoded as builtin_shelving on west wall
                {"id": "dining_alcove_west", "kind": "builtin_shelving", "wall": "west", "offset_along_m": 0.0, "width_m": 2.6, "depth_m": 1.4, "height_m": 3.2},
            ],
            "placements": [
                # Bogus door proxies in placements (both un-asseted and hallucinated GLB)
                {"id": "mahogany_doors_south", "label": "Double mahogany entry doors", "role": "furniture", "asset_id": "mahogany_door_set.glb", "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 0.0}},
                {"id": "mahogany_doors_south_null", "label": "Double mahogany entry doors", "role": "furniture", "asset_id": None, "anchor": {"mode": "floor", "x_m": 0.5, "y_m": 0.0}},
                # 2.4m built-in credenza on 6.0m east wall beside centered 1.5m fireplace -> should shrink to <= 1.75m and stay on wall!
                {"id": "credenza_bar", "label": "Built-in wet bar credenza", "role": "furniture", "asset_id": "white_dresser2.glb", "target_dims_m": [2.4, 0.5, 0.9], "anchor": {"mode": "wall", "wall": "east", "offset_along_m": -1.6}},
                # Native mirror.glb (1.6m) without target_dims_m -> normalized <= 1.15m
                {"id": "mirror_s", "label": "Wall mirror", "role": "wall_fixture", "asset_id": "mirror.glb", "anchor": {"mode": "wall", "wall": "south", "offset_along_m": 1.5}},
            ],
            "action_zones": [],
            "lighting": {"preset": "luxury_warm_night", "time_of_day": "night", "contrast_ratio": "dramatic_3_to_1"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        res = solve_blueprint(bp, catalog=self.catalog)
        assert res.solved is not None
        self.assertFalse(any(m.id == "dining_alcove_west" for m in res.solved.architecture_modules))
        by_id = {p.id: p for p in res.solved.placements}
        self.assertNotIn("mahogany_doors_south", by_id)
        cred = by_id["credenza_bar"]
        self.assertEqual(cred.anchor_mode, "wall")
        self.assertGreater(cred.location_xyz[0], 3.3)
        self.assertLessEqual(cred.dims_m[0], 1.75)
        self.assertLessEqual(max(by_id["mirror_s"].dims_m), 1.15)

    def test_wall_arch_module_shrink_disjoint_and_night_lighting_state_inheritance(self) -> None:
        raw = {
            "set_id": "arch_shrink_tod_test",
            "room": {"dimensions_m": [7.5, 6.0, 3.2], "ceiling_type": "flat"},
            "openings": [
                {"id": "door_s", "kind": "door", "wall": "south", "offset_along_m": 2.0, "width_m": 1.2, "height_m": 2.2}
            ],
            "architecture_modules": [
                {"id": "fireplace_main", "kind": "fireplace", "wall": "east", "offset_along_m": 0.0, "width_m": 1.5, "depth_m": 0.6, "height_m": 1.2},
                {"id": "wet_bar_credenza", "kind": "bar_counter", "wall": "east", "offset_along_m": 0.0, "width_m": 2.5, "depth_m": 0.6, "height_m": 1.2},
            ],
            "placements": [
                {"id": "table_1", "label": "Dining Table", "role": "furniture", "asset_id": "ikea_table.glb", "anchor": {"mode": "floor", "x_m": -1.5, "y_m": 0.0}}
            ],
            "action_zones": [],
            "lighting": {
                "preset": "warm_amber_luxury_night",
                "time_of_day": "night",
                "contrast_ratio": "dramatic_3_to_1",
                "lighting_states": ["lights_up_dinner", "candle_only", "rain_window_moonlight", "lamp_warm", "morning_sun"],
            },
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        self.assertEqual(res.warnings, [])
        assert res.solved is not None
        mods = {m.id: m for m in res.solved.architecture_modules}
        fp = mods["fireplace_main"]
        bar = mods["wet_bar_credenza"]
        self.assertLessEqual(bar.dims_m[0], 1.85)
        self.assertGreaterEqual(abs(bar.location_xyz[1] - fp.location_xyz[1]), 1.6)

        tod_by_id = {c["id"]: c for c in res.solved.lighting["lighting_state_configs"]}
        self.assertEqual(tod_by_id["lights_up_dinner"]["exterior"], "night")
        self.assertEqual(tod_by_id["candle_only"]["exterior"], "night")
        self.assertEqual(tod_by_id["rain_window_moonlight"]["exterior"], "night")
        self.assertEqual(tod_by_id["lamp_warm"]["exterior"], "night")
        self.assertEqual(tod_by_id["morning_sun"]["exterior"], "day")

    def test_extreme_scale_mismatch_hero_prop_glb_falls_back_to_proxy(self) -> None:
        raw = {
            "set_id": "hero_scale_guard_test",
            "room": {"dimensions_m": [6.5, 6.0, 3.0], "ceiling_type": "flat"},
            "openings": [{"id": "door_s", "kind": "door", "wall": "south", "offset_along_m": 0.0, "width_m": 1.0, "height_m": 2.2}],
            "placements": [
                {
                    "id": "tea_trolley_prop",
                    "label": "Silver tea trolley",
                    "role": "hero_prop",
                    "asset_id": "cloth_napkins.glb",
                    "target_dims_m": [0.6, 0.4, 0.85],
                    "anchor": {"mode": "floor", "x_m": -0.5, "y_m": -1.5, "facing": "east"},
                }
            ],
            "action_zones": [],
            "lighting": {"preset": "domestic_warm", "time_of_day": "night", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        self.assertEqual(res.warnings, [])
        assert res.solved is not None
        by_id = {p.id: p for p in res.solved.placements}
        trolley = by_id["tea_trolley_prop"]
        self.assertIsNone(trolley.asset_id)
        self.assertEqual(trolley.resolution_mode, "primitive_proxy")
        self.assertEqual(trolley.dims_m, [0.6, 0.4, 0.85])
        self.assertEqual(trolley.scale_xyz, [1.0, 1.0, 1.0])
        self.assertTrue(any("Rejected mismatched GLB 'cloth_napkins.glb'" in f for f in res.auto_fixes))

    def test_foyer_door_converted_to_alcove_and_paired_curtains_not_double_split(self) -> None:
        raw = {
            "set_id": "foyer_curtain_test",
            "room": {"dimensions_m": [7.5, 6.0, 3.2], "ceiling_type": "flat"},
            "openings": [
                {"id": "french_windows_north", "kind": "window", "wall": "north", "offset_along_m": 0.0, "width_m": 3.6, "height_m": 2.8},
                {"id": "entry_double_door_south", "kind": "door", "wall": "south", "offset_along_m": 1.5, "width_m": 1.8, "height_m": 2.4, "door_style": "double"},
                {"id": "service_foyer_south", "kind": "door", "wall": "south", "offset_along_m": -0.5, "width_m": 0.9, "height_m": 2.4},
            ],
            "placements": [
                {"id": "curtain_left", "label": "Velvet curtain left", "role": "furniture", "asset_id": None, "proxy_dims_m": [0.6, 0.1, 2.8], "anchor": {"mode": "wall", "wall": "north", "offset_along_m": -1.6}},
                {"id": "curtain_right", "label": "Velvet curtain right", "role": "furniture", "asset_id": None, "proxy_dims_m": [0.6, 0.1, 2.8], "anchor": {"mode": "wall", "wall": "north", "offset_along_m": 1.6}},
            ],
            "action_zones": [],
            "lighting": {"preset": "warm_amber_luxury_night", "time_of_day": "night", "contrast_ratio": "dramatic_3_to_1"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        self.assertEqual(res.warnings, [])
        assert res.solved is not None
        south_doors = [o for o in res.solved.openings if o.wall == "south" and o.kind == "door"]
        self.assertEqual(len(south_doors), 1)
        self.assertEqual(south_doors[0].id, "entry_double_door_south")
        self.assertTrue(any(a.id == "service_foyer_south" and a.wall == "south" for a in res.solved.alcoves))
        drapes = {p.id: p for p in res.solved.placements if "curtain" in p.id}
        self.assertEqual(set(drapes.keys()), {"curtain_left", "curtain_right"})
        self.assertLess(drapes["curtain_left"].location_xyz[0], -1.5)
        self.assertGreater(drapes["curtain_right"].location_xyz[0], 1.5)

    def test_explicit_oversized_armchair_capped_bar_placement_deduped_and_tabletop_doc_normalized(self) -> None:
        raw = {
            "set_id": "caps_bar_doc_test",
            "room": {"dimensions_m": [7.5, 6.0, 3.2], "ceiling_type": "flat"},
            "openings": [{"id": "door_s", "kind": "door", "wall": "south", "offset_along_m": -1.5, "width_m": 1.4, "height_m": 2.2}],
            "architecture_modules": [
                {"id": "wet_bar_module", "kind": "bar_counter", "wall": "east", "offset_along_m": 1.0, "width_m": 1.8, "depth_m": 0.55, "height_m": 0.95},
            ],
            "placements": [
                {"id": "dining_table_main", "label": "Dining Table", "role": "furniture", "asset_id": "ikea_table.glb", "target_dims_m": [1.8, 1.1, 0.76], "anchor": {"mode": "floor", "x_m": -1.2, "y_m": 0.0}},
                # Explicit target_dims_m copying oversized 1.90m native catalog dims -> capped <= 0.98m
                {"id": "armchair_hearth", "label": "Leather armchair", "role": "furniture", "asset_id": "leather_armchair.glb", "target_dims_m": [1.9, 1.73, 1.57], "anchor": {"mode": "floor", "x_m": 1.5, "y_m": -1.0, "facing": "east"}},
                # Native documents.glb (0.79m) on table without target_dims_m -> normalized <= 0.38m
                {"id": "document_ref_1010", "label": "Formal document", "role": "hero_prop", "asset_id": "documents.glb", "anchor": {"mode": "on_surface", "parent_id": "dining_table_main", "region": "center"}},
                # Duplicate credenza on east wall alongside wet_bar_module -> dropped, child reparented
                {"id": "credenza_marble", "label": "Marble credenza bar", "role": "furniture", "asset_id": "white_dresser2.glb", "anchor": {"mode": "wall", "wall": "east", "offset_along_m": 1.0}},
                {"id": "phone_on_credenza", "label": "Speakerphone", "role": "hero_prop", "asset_id": "office_phone2.glb", "anchor": {"mode": "on_surface", "parent_id": "credenza_marble", "region": "center"}},
            ],
            "action_zones": [],
            "lighting": {"preset": "luxury_warm_night", "time_of_day": "night", "contrast_ratio": "dramatic_3_to_1"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        self.assertEqual(res.warnings, [])
        assert res.solved is not None
        by_id = {p.id: p for p in res.solved.placements}
        self.assertLessEqual(max(by_id["armchair_hearth"].dims_m), 0.98)
        self.assertLessEqual(max(by_id["document_ref_1010"].dims_m), 0.38)
        self.assertNotIn("credenza_marble", by_id)
        self.assertEqual(by_id["phone_on_credenza"].surface_parent_id, "wet_bar_module")

    def test_nonzero_pivot_top_surface_z_and_proxy_fireplace_promotion(self) -> None:
        raw = {
            "set_id": "pivot_and_fp_promo_test",
            "room": {"dimensions_m": [7.5, 6.0, 3.2], "ceiling_type": "flat"},
            "openings": [{"id": "door_s", "kind": "door", "wall": "south", "offset_along_m": 0.0, "width_m": 1.2, "height_m": 2.2}],
            "placements": [
                # Bookcase has non-zero bottom_z_offset (-0.335m); top_surface_z must be desired_bottom_z + dims_m[2]
                {"id": "tall_bookcase", "label": "Tall Bookcase", "role": "furniture", "asset_id": "book_case.glb", "anchor": {"mode": "wall", "wall": "west", "offset_along_m": 0.0}},
                {"id": "clock_top", "label": "Mantel Clock", "role": "hero_prop", "asset_id": None, "proxy_dims_m": [0.2, 0.1, 0.2], "anchor": {"mode": "on_surface", "parent_id": "tall_bookcase", "region": "center"}},
                # Wall-anchored proxy fireplace placement -> promoted to sculpted fireplace architecture_module
                {"id": "fireplace_main", "label": "Marble fireplace hearth", "role": "wall_fixture", "asset_id": None, "proxy_dims_m": [1.5, 0.6, 1.2], "anchor": {"mode": "wall", "wall": "east", "offset_along_m": 1.2}},
            ],
            "action_zones": [],
            "lighting": {"preset": "luxury_warm_night", "time_of_day": "night", "contrast_ratio": "dramatic_3_to_1"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        self.assertEqual(res.warnings, [])
        assert res.solved is not None
        by_id = {p.id: p for p in res.solved.placements}
        bk = by_id["tall_bookcase"]
        self.assertAlmostEqual(bk.top_surface_z, round(bk.dims_m[2], 3), places=3)
        self.assertAlmostEqual(by_id["clock_top"].desired_bottom_z, bk.top_surface_z, places=3)
        self.assertNotIn("fireplace_main", by_id)
        self.assertTrue(any(m.id == "fireplace_main" and m.kind == "fireplace" and m.wall == "east" for m in res.solved.architecture_modules))

    def test_wall_offset_floor_anchor_and_misplaced_pocket_door_cleanup(self) -> None:
        raw = {
            "set_id": "wall_offset_pocket_test",
            "room": {"dimensions_m": [7.5, 6.0, 3.2], "ceiling_type": "flat"},
            "openings": [
                {"id": "door_south_main", "kind": "door", "wall": "south", "offset_along_m": 0.0, "width_m": 1.8, "height_m": 2.4},
                {"id": "door_east_pocket", "kind": "door", "wall": "east", "offset_along_m": 2.2, "width_m": 1.0, "height_m": 2.4},
                {"id": "door_west_alcove", "kind": "door", "wall": "west", "offset_along_m": -2.0, "width_m": 1.0, "height_m": 2.4},
            ],
            "architecture_modules": [
                {"id": "marble_hearth_east", "kind": "fireplace", "wall": "east", "offset_along_m": -1.0, "width_m": 1.6, "depth_m": 0.6, "height_m": 1.4},
            ],
            "placements": [
                # mode=floor with wall + offset_along_m + gap_from_wall_m and omitted x_m/y_m -> resolves in front of east fireplace facing east
                {"id": "hearth_chair_1", "label": "Hearth Chair 1", "role": "furniture", "asset_id": "dark_wood_chair.glb", "anchor": {"mode": "floor", "wall": "east", "offset_along_m": -1.0, "gap_from_wall_m": 1.5}},
            ],
            "action_zones": [],
            "lighting": {"preset": "luxury_warm_night", "time_of_day": "night", "contrast_ratio": "dramatic_3_to_1"},
        }
        spec = {
            "walls": {
                "east": "Marble fireplace and credenza",
                "west": "Dining alcove and pocket door",
                "south": "Double mahogany entry doors",
            }
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, set_spec=spec, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None
        op_ids = {o.id for o in res.solved.openings}
        self.assertNotIn("door_east_pocket", op_ids)
        self.assertIn("door_west_alcove", op_ids)
        chair = next(p for p in res.solved.placements if p.id == "hearth_chair_1")
        self.assertGreater(chair.location_xyz[0], 2.0)
        self.assertAlmostEqual(chair.location_xyz[1], -1.0, delta=0.25)
        self.assertEqual(chair.compass_deg, 90.0)

    def test_resolve_surface_style_spec_mappings(self) -> None:
        from solver import resolve_surface_style_spec

        cases = [
            ("painted", "wall", "flat", 0.82, 0.0),
            ("hardwood", "floor", "wood_planks", 0.46, 0.0),
            ("parquet", "floor", "wood_planks", 0.46, 0.0),
            ("wood_panel", "wall", "wood_planks", 0.54, 0.0),
            ("tile", "floor", "tile", 0.34, 0.0),
            ("exposed_brick", "wall", "brick", 0.84, 0.0),
            ("polished_marble", "floor", "stone_noise", 0.24, 0.0),
            ("raw_concrete", "floor", "stone_noise", 0.78, 0.0),
            ("plush_carpet", "floor", "stone_noise", 0.90, 0.0),
            ("brushed_steel", "wall", "flat", 0.38, 0.55),
        ]
        for style, surface, exp_shader, exp_rough, exp_metal in cases:
            spec = resolve_surface_style_spec(style, surface)
            self.assertEqual(spec["shader"], exp_shader, f"{style}/{surface}")
            self.assertAlmostEqual(spec["roughness"], exp_rough, places=2, msg=f"{style}/{surface}")
            self.assertAlmostEqual(spec["metallic"], exp_metal, places=2, msg=f"{style}/{surface}")

    def test_open_air_and_vehicle_tube_auto_inference_and_open_wall_guards(self) -> None:
        raw_roof = {
            "set_id": "rooftop_terrace",
            "room": {"dimensions_m": [8.0, 8.0, 3.0], "ceiling_type": "flat"},
            "openings": [{"id": "south_door", "kind": "door", "wall": "south", "width_m": 1.0, "height_m": 2.2}],
            "architecture_modules": [],
            "placements": [
                {"id": "cafe_tbl", "label": "Outdoor table", "role": "furniture", "asset_id": "oak_table.glb", "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 0.0}},
            ],
            "action_zones": [{"id": "lookout_zone", "posture": "standing", "anchor": {"mode": "floor", "x_m": 1.2, "y_m": 0.0}, "facing": "north"}],
            "lighting": {"preset": "daylight", "time_of_day": "day", "contrast_ratio": "balanced"},
        }
        bp_roof, errs_r = parse_blueprint(raw_roof)
        self.assertEqual(errs_r, [])
        assert bp_roof is not None
        res_r = solve_blueprint(bp_roof, set_spec={"set_id": "rooftop_terrace", "slug": "EXT. ROOFTOP TERRACE - DAY"}, catalog=self.catalog)
        self.assertEqual(res_r.hard_errors, [])
        assert res_r.solved is not None
        self.assertEqual(res_r.solved.enclosure_type, "open_air")
        self.assertEqual(res_r.solved.ceiling_type, "open_sky")
        self.assertEqual(set(res_r.solved.open_walls), {"north", "south", "east", "west"})
        self.assertGreaterEqual(res_r.solved.parapet_height_m, 0.95)
        self.assertEqual(res_r.solved.openings, [])

        raw_plane = {
            "set_id": "airplane_cabin",
            "room": {"dimensions_m": [3.6, 8.5, 2.4], "ceiling_type": "flat"},
            "openings": [],
            "architecture_modules": [],
            "placements": [],
            "action_zones": [],
            "lighting": {"preset": "day", "time_of_day": "day", "contrast_ratio": "balanced"},
        }
        bp_p, errs_p = parse_blueprint(raw_plane)
        self.assertEqual(errs_p, [])
        assert bp_p is not None
        res_p = solve_blueprint(bp_p, set_spec={"set_id": "airplane_cabin", "cinematic_trope": "transit_cabin"}, catalog=self.catalog)
        self.assertEqual(res_p.hard_errors, [])
        assert res_p.solved is not None
        self.assertEqual(res_p.solved.enclosure_type, "vehicle_tube")
        self.assertEqual(res_p.solved.ceiling_type, "vaulted_tube")

    def test_l_shape_wing_allows_furniture_and_zones_inside_wing(self) -> None:
        raw = {
            "set_id": "suite_with_wing",
            "room": {
                "dimensions_m": [6.0, 6.0, 3.0],
                "ceiling_type": "flat",
                "enclosure_type": "l_shape",
                "wings": [
                    {
                        "id": "study_alcove_wing",
                        "wall": "east",
                        "offset_along_m": 0.0,
                        "width_m": 3.4,
                        "depth_m": 3.0,
                        "partition_mode": "doorway",
                        "door_width_m": 1.1,
                    }
                ],
            },
            "openings": [{"id": "door_south", "kind": "door", "wall": "south", "offset_along_m": 0.0, "width_m": 0.95, "height_m": 2.2}],
            "architecture_modules": [],
            "placements": [
                {"id": "wing_desk", "label": "Study desk", "role": "furniture", "asset_id": "executive_desk.glb", "anchor": {"mode": "floor", "x_m": 4.5, "y_m": 0.0, "facing": "west"}},
            ],
            "action_zones": [
                {"id": "wing_zone", "posture": "standing", "anchor": {"mode": "floor", "x_m": 4.2, "y_m": 0.8}, "facing": "west"},
            ],
            "lighting": {"preset": "office_day", "time_of_day": "day", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        self.assertEqual(res.warnings, [])
        assert res.solved is not None
        self.assertEqual(len(res.solved.wings), 1)
        self.assertEqual(res.solved.wings[0].bounds_xy, [3.0, 6.0, -1.7, 1.7])
        desk = next(p for p in res.solved.placements if p.id == "wing_desk")
        self.assertGreater(desk.location_xyz[0], 3.5)
        zone = next(z for z in res.solved.action_zones if z.id == "wing_zone")
        self.assertGreater(zone.location_xyz[0], 3.2)

    def test_dining_table_is_not_capped_as_side_table_by_asset_filename(self) -> None:
        raw = {
            "set_id": "dining_cap_test",
            "room": {"dimensions_m": [7.5, 6.0, 3.2], "ceiling_type": "flat"},
            "openings": [{"id": "door_s", "kind": "door", "wall": "south", "width_m": 0.95, "height_m": 2.2}],
            "architecture_modules": [],
            "placements": [
                {
                    "id": "supper_table",
                    "label": "Formal Supper Dining Table",
                    "role": "furniture",
                    "asset_id": "wood_side_table.glb",
                    "target_dims_m": [2.1, 1.0, 0.76],
                    "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 0.0, "facing": "north"},
                }
            ],
            "action_zones": [],
            "lighting": {"preset": "warm_tungsten", "time_of_day": "night", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None
        tbl = next(p for p in res.solved.placements if p.id == "supper_table")
        self.assertEqual(tbl.asset_id, "ikea_table.glb")
        self.assertGreaterEqual(max(tbl.dims_m), 1.8)
        self.assertGreaterEqual(tbl.dims_m[2], 0.70)

    def test_exterior_french_balcony_door_converted_to_window_and_supper_table_not_desk(self) -> None:
        raw = {
            "set_id": "balcony_door_supper_test",
            "room": {"dimensions_m": [7.5, 6.0, 3.2], "ceiling_type": "flat"},
            "openings": [
                {
                    "id": "north_french_balcony_doors",
                    "kind": "door",
                    "wall": "north",
                    "offset_along_m": 0.0,
                    "width_m": 2.4,
                    "height_m": 2.6,
                    "door_style": "glass",
                    "backdrop_description": "Rain-swept penthouse city skyline terrace",
                },
                {
                    "id": "bedroom_pocket_door",
                    "kind": "door",
                    "wall": "west",
                    "offset_along_m": 1.6,
                    "width_m": 1.0,
                    "height_m": 2.2,
                    "door_style": "pocket",
                },
            ],
            "architecture_modules": [],
            "placements": [
                {
                    "id": "supper_table",
                    "label": "Formal Supper Table",
                    "role": "furniture",
                    "asset_id": "dark_wood_desk.glb",
                    "target_dims_m": [2.0, 1.0, 0.76],
                    "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 0.0, "facing": "north"},
                }
            ],
            "action_zones": [],
            "lighting": {"preset": "warm_tungsten", "time_of_day": "night", "contrast_ratio": "dramatic_3_to_1"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        spec = {
            "walls": {
                "north": "Floor-to-ceiling French balcony windows overlooking rain-swept city skyline",
                "west": "Pocket door leading to private bedroom suite",
            }
        }
        res = solve_blueprint(bp, set_spec=spec, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None

        north_op = next(o for o in res.solved.openings if o.id == "north_french_balcony_doors")
        self.assertEqual(north_op.kind, "window")
        self.assertGreaterEqual(north_op.sill_z_m, 0.04)

        west_op = next(o for o in res.solved.openings if o.id == "bedroom_pocket_door")
        self.assertEqual(west_op.kind, "door")

        tbl = next(p for p in res.solved.placements if p.id == "supper_table")
        self.assertEqual(tbl.asset_id, "ikea_table.glb")
        self.assertFalse(tbl.is_desk)

    def test_ceiling_mount_guard_arch_promotion_and_on_surface_wall_fixture_cap(self) -> None:
        raw = {
            "set_id": "ceiling_arch_promo_test",
            "room": {"dimensions_m": [8.0, 8.0, 3.2], "ceiling_type": "flat"},
            "openings": [{"id": "door_s", "kind": "door", "wall": "south", "width_m": 1.0, "height_m": 2.2}],
            "architecture_modules": [],
            "placements": [
                {
                    "id": "exec_desk",
                    "label": "Executive Desk",
                    "role": "furniture",
                    "asset_id": "executive_desk.glb",
                    "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 1.5, "facing": "south"},
                },
                {
                    "id": "desk_widget",
                    "label": "Mystery Desk Emblem",
                    "role": "wall_fixture",
                    "asset_id": None,
                    "anchor": {"mode": "on_surface", "parent_id": "exec_desk", "region": "center"},
                },
                {
                    "id": "pendant_1",
                    "label": "Pendant Light Booth W",
                    "role": "practical_light",
                    "asset_id": None,
                    "proxy_shape": "cylinder",
                    "proxy_dims_m": [0.3, 0.3, 0.2],
                    "anchor": {"mode": "floor", "x_m": -2.0, "y_m": -2.0},
                },
                {
                    "id": "flut_light_1",
                    "label": "Ceiling Fluorescent Panel 1",
                    "role": "practical_light",
                    "asset_id": None,
                    "anchor": {"mode": "floor", "x_m": -1.2, "y_m": 0.2},
                },
                {
                    "id": "half_wall_divider",
                    "label": "Bedroom Half-Wall",
                    "role": "furniture",
                    "asset_id": None,
                    "proxy_dims_m": [2.4, 0.15, 1.4],
                    "anchor": {"mode": "floor", "x_m": -2.2, "y_m": -0.5, "facing": "east"},
                },
                {
                    "id": "counter",
                    "label": "Main Counter",
                    "role": "furniture",
                    "asset_id": None,
                    "proxy_dims_m": [3.2, 0.55, 1.0],
                    "anchor": {"mode": "floor", "x_m": 1.8, "y_m": 2.4, "facing": "south"},
                },
                {
                    "id": "booth_w1",
                    "label": "Booth Bench W1",
                    "role": "furniture",
                    "asset_id": None,
                    "proxy_dims_m": [1.2, 0.55, 1.1],
                    "anchor": {"mode": "floor", "x_m": -2.5, "y_m": -2.8, "facing": "north"},
                },
            ],
            "action_zones": [],
            "lighting": {"preset": "office_day", "time_of_day": "day", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None

        by_id = {p.id: p for p in res.solved.placements}
        self.assertEqual(by_id["pendant_1"].anchor_mode, "ceiling")
        self.assertGreaterEqual(by_id["pendant_1"].desired_bottom_z, 2.0)
        self.assertEqual(by_id["flut_light_1"].anchor_mode, "ceiling")
        self.assertGreaterEqual(by_id["flut_light_1"].desired_bottom_z, 2.0)
        self.assertEqual(by_id["flut_light_1"].asset_id, "ceiling_fluorescent_tubes.glb")
        self.assertLessEqual(max(by_id["desk_widget"].dims_m), 0.40)

        arch_by_id = {m.id: m for m in res.solved.architecture_modules}
        self.assertEqual(arch_by_id["half_wall_divider"].kind, "partition_wall")
        self.assertEqual(arch_by_id["counter"].kind, "bar_counter")
        self.assertEqual(arch_by_id["booth_w1"].kind, "booth_banquette")
        self.assertNotIn("half_wall_divider", by_id)
        self.assertNotIn("counter", by_id)
        self.assertNotIn("booth_w1", by_id)

    def test_slender_pole_cap_and_freestanding_wall_offset_counter(self) -> None:
        raw = {
            "set_id": "pole_and_counter_test",
            "room": {"dimensions_m": [8.0, 8.0, 3.0], "ceiling_type": "flat"},
            "openings": [{"id": "door_s", "kind": "door", "wall": "south", "width_m": 1.0, "height_m": 2.2}],
            "architecture_modules": [],
            "placements": [
                {
                    "id": "iv_pole_1",
                    "label": "IV Pole with Bag",
                    "role": "furniture",
                    "asset_id": None,
                    "proxy_shape": "cylinder",
                    "proxy_dims_m": [0.3, 0.3, 1.8],
                    "anchor": {"mode": "floor", "x_m": 1.0, "y_m": 1.0},
                },
                {
                    "id": "counter",
                    "label": "Main Diner Counter",
                    "role": "furniture",
                    "asset_id": None,
                    "proxy_dims_m": [4.0, 0.55, 1.0],
                    "anchor": {"mode": "wall", "wall": "north", "offset_along_m": 0.0, "gap_from_wall_m": 1.2},
                },
            ],
            "action_zones": [],
            "lighting": {"preset": "day", "time_of_day": "day", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None

        pole = next(p for p in res.solved.placements if p.id == "iv_pole_1")
        self.assertLessEqual(pole.dims_m[0], 0.12)
        self.assertLessEqual(pole.dims_m[1], 0.12)

        cnt = next(m for m in res.solved.architecture_modules if m.id == "counter")
        self.assertEqual(cnt.kind, "bar_counter")
        self.assertIsNone(cnt.wall)
        self.assertLess(cnt.location_xyz[1], 3.0)

    def test_on_surface_caddy_not_promoted_door_glb_dropped_and_bogus_mirror_shelf_dropped(self) -> None:
        raw = {
            "set_id": "diner_interrogation_guards_test",
            "room": {"dimensions_m": [8.0, 8.0, 3.0], "ceiling_type": "flat"},
            "openings": [{"id": "front_door", "kind": "door", "wall": "south", "width_m": 1.0, "height_m": 2.2}],
            "architecture_modules": [
                {
                    "id": "observation_mirror_north",
                    "kind": "builtin_shelving",
                    "wall": "north",
                    "offset_along_m": 0.0,
                    "width_m": 2.0,
                    "depth_m": 0.4,
                    "height_m": 2.0,
                    "notes": "Two-way observation mirror window",
                }
            ],
            "placements": [
                {
                    "id": "booth_table_w2",
                    "label": "Booth Table W2",
                    "role": "furniture",
                    "asset_id": "ikea_table.glb",
                    "anchor": {"mode": "floor", "x_m": -1.5, "y_m": -1.5, "facing": "north"},
                },
                {
                    "id": "condiment_caddy_W2",
                    "label": "Booth W2 Condiment Caddy",
                    "role": "hero_prop",
                    "asset_id": None,
                    "proxy_dims_m": [0.18, 0.14, 0.16],
                    "anchor": {"mode": "on_surface", "parent_id": "booth_table_w2", "region": "center"},
                },
                {
                    "id": "entrance_door_prop",
                    "label": "Entrance Door",
                    "role": "furniture",
                    "asset_id": "exterior_door.glb",
                    "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 0.0, "facing": "north"},
                },
            ],
            "action_zones": [],
            "lighting": {"preset": "day", "time_of_day": "day", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None

        arch_ids = {m.id for m in res.solved.architecture_modules}
        self.assertNotIn("condiment_caddy_W2", arch_ids)
        self.assertNotIn("observation_mirror_north", arch_ids)

        pl_ids = {p.id for p in res.solved.placements}
        self.assertIn("condiment_caddy_W2", pl_ids)
        self.assertNotIn("entrance_door_prop", pl_ids)

    def test_on_surface_furniture_role_props_not_upscaled_to_165m(self) -> None:
        raw = {
            "set_id": "on_surface_role_furniture_test",
            "room": {"dimensions_m": [7.0, 7.0, 3.0], "ceiling_type": "flat"},
            "openings": [{"id": "door_s", "kind": "door", "wall": "south", "width_m": 1.0, "height_m": 2.2}],
            "architecture_modules": [],
            "placements": [
                {
                    "id": "executive_desk",
                    "label": "Executive Desk",
                    "role": "furniture",
                    "asset_id": "executive_desk.glb",
                    "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 2.0, "facing": "south"},
                },
                {
                    "id": "desk_clock",
                    "label": "Desk Clock",
                    "role": "furniture",
                    "asset_id": "desk_clock.glb",
                    "anchor": {"mode": "on_surface", "parent_id": "executive_desk", "region": "left"},
                },
                {
                    "id": "desk_phone",
                    "label": "Office Telephone",
                    "role": "furniture",
                    "asset_id": "office_phone2.glb",
                    "anchor": {"mode": "on_surface", "parent_id": "executive_desk", "region": "right"},
                },
                {
                    "id": "desk_legal_pad",
                    "label": "Legal Pad",
                    "role": "furniture",
                    "asset_id": "legal_pad.glb",
                    "anchor": {"mode": "on_surface", "parent_id": "executive_desk", "region": "front"},
                },
                {
                    "id": "coffee_table_books",
                    "label": "Book Stack",
                    "role": "furniture",
                    "asset_id": "book_stack.glb",
                    "anchor": {"mode": "on_surface", "parent_id": "executive_desk", "region": "back"},
                },
            ],
            "action_zones": [],
            "lighting": {"preset": "day", "time_of_day": "day", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None

        by_id = {p.id: p for p in res.solved.placements}
        for pid in ("desk_clock", "desk_phone", "desk_legal_pad", "coffee_table_books"):
            self.assertLessEqual(max(by_id[pid].dims_m), 0.45, (pid, by_id[pid].dims_m))

    def test_circular_anchor_dependency_is_broken_cleanly(self) -> None:
        raw = {
            "set_id": "cycle_break_test",
            "room": {"dimensions_m": [9.0, 7.5, 3.0], "ceiling_type": "flat"},
            "openings": [{"id": "door_s", "kind": "door", "wall": "south", "width_m": 1.0, "height_m": 2.2}],
            "architecture_modules": [],
            "placements": [
                {
                    "id": "table_w_chair_n",
                    "label": "Diner Chair North",
                    "role": "furniture",
                    "asset_id": "dark_wood_chair.glb",
                    "anchor": {"mode": "relative_to", "target_id": "table_w", "relation": "behind", "distance_m": 0.65},
                },
                {
                    "id": "table_w",
                    "label": "West Formica Dining Table",
                    "role": "furniture",
                    "asset_id": "ikea_table.glb",
                    "anchor": {"mode": "relative_to", "target_id": "table_w_chair_n", "relation": "in_front_of", "distance_m": 0.65},
                },
                {
                    "id": "self_chair",
                    "label": "Diner Chair Self",
                    "role": "furniture",
                    "asset_id": "dark_wood_chair.glb",
                    "anchor": {"mode": "relative_to", "target_id": "self_chair", "relation": "left_of", "distance_m": 0.5},
                },
            ],
            "action_zones": [],
            "lighting": {"preset": "day", "time_of_day": "day", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None
        self.assertTrue(
            any("table_w_chair_n -> table_w -> table_w_chair_n" in msg and "table_w" in msg for msg in res.auto_fixes),
            res.auto_fixes,
        )
        self.assertTrue(
            any("self_chair -> self_chair" in msg for msg in res.auto_fixes),
            res.auto_fixes,
        )
        by_id = {p.id: p for p in res.solved.placements}
        self.assertEqual(by_id["table_w"].anchor_mode, "floor")

    def test_command_position_door_selector_prefers_entrance_over_window_backdrop(self) -> None:
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch

        def _fake_obj(name: str, x: float, y: float, z: float = 0.0, obj_type: str = "EMPTY"):
            vec = SimpleNamespace(x=x, y=y, z=z)
            return SimpleNamespace(
                name=name,
                type=obj_type,
                matrix_world=SimpleNamespace(to_translation=lambda v=vec: v),
            )

        with patch.dict("sys.modules", {"bpy": MagicMock(), "mathutils": MagicMock()}):
            import importlib
            import scene_lib as sl_mod
            importlib.reload(sl_mod)
            objs = [
                _fake_obj("Backdrop_private_suite_door", 2.4, 5.4, 1.1),
                _fake_obj("Door_private_suite_door", 2.4, 4.0, 0.0),
                _fake_obj("Door_entrance_door", 3.5, -3.0, 0.0),
                _fake_obj("Window_private_suite_door", 2.4, 4.0, 0.0),
            ]
            chosen = sl_mod._find_command_position_door_loc(objs)
            self.assertIsNotNone(chosen)
            self.assertAlmostEqual(chosen.x, 3.5, places=3)
            self.assertAlmostEqual(chosen.y, -3.0, places=3)

            # Without entrance keyword, non-private Door_* beats private door and backdrop
            objs_no_kw = [
                _fake_obj("Backdrop_private_suite_door", 2.4, 5.4, 1.1),
                _fake_obj("Door_private_suite_door", 2.4, 4.0, 0.0),
                _fake_obj("Door_hallway", -3.0, -2.5, 0.0),
            ]
            chosen2 = sl_mod._find_command_position_door_loc(objs_no_kw)
            self.assertIsNotNone(chosen2)
            self.assertAlmostEqual(chosen2.x, -3.0, places=3)

    def test_sofa_keeps_full_width_and_remaps_armchair_asset(self) -> None:
        raw = {
            "set_id": "sofa_scale_test",
            "room": {"dimensions_m": [7.0, 8.0, 3.0], "ceiling_type": "flat"},
            "openings": [{"id": "door_s", "kind": "door", "wall": "south", "width_m": 1.0, "height_m": 2.2}],
            "architecture_modules": [],
            "placements": [
                {
                    "id": "sofa",
                    "label": "Modern Neutral Seating",
                    "role": "furniture",
                    "asset_id": "leather_armchair.glb",
                    "target_dims_m": [2.0, 0.9, 0.85],
                    "anchor": {"mode": "floor", "x_m": 0.0, "y_m": -2.5, "facing": "north"},
                },
            ],
            "action_zones": [],
            "lighting": {"preset": "day", "time_of_day": "day", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None
        sofa_p = next(p for p in res.solved.placements if p.id == "sofa")
        self.assertEqual(sofa_p.asset_id, "white_couch.glb")
        self.assertGreaterEqual(sofa_p.dims_m[0], 1.7, sofa_p.dims_m)

    def test_window_blinds_snap_to_window_and_drop_when_no_windows(self) -> None:
        raw_with_win = {
            "set_id": "blinds_snap_test",
            "room": {"dimensions_m": [4.5, 4.5, 2.8], "ceiling_type": "flat"},
            "openings": [
                {"id": "door_e", "kind": "door", "wall": "east", "offset_along_m": 0.0, "width_m": 1.0, "height_m": 2.2},
                {"id": "north_window", "kind": "window", "wall": "north", "offset_along_m": 0.2, "width_m": 1.8, "height_m": 1.4, "sill_z_m": 0.9},
            ],
            "architecture_modules": [],
            "placements": [
                {
                    "id": "north_window_blinds",
                    "label": "Venetian Window Blinds",
                    "role": "wall_fixture",
                    "asset_id": "window_blinds.glb",
                    "target_dims_m": [1.96, 0.04, 1.34],
                    "anchor": {"mode": "wall", "wall": "north", "offset_along_m": 0.0, "z_from_floor_m": 0.9},
                },
            ],
            "action_zones": [],
            "lighting": {"preset": "day", "time_of_day": "day", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw_with_win)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None
        blinds = next(p for p in res.solved.placements if p.id == "north_window_blinds")
        # Stays on north wall centered at north_window (offset 0.2, compass 180) and clamped to window width <= 1.8m
        self.assertAlmostEqual(blinds.location_xyz[0], 0.2, places=2)
        self.assertGreater(blinds.location_xyz[1], 2.0)
        self.assertEqual(blinds.compass_deg, 180.0)
        self.assertLessEqual(blinds.dims_m[0], 1.801)
        self.assertFalse(any("Relocated wall item 'north_window_blinds'" in f for f in res.auto_fixes), res.auto_fixes)

        raw_no_win = {
            "set_id": "blinds_drop_test",
            "room": {"dimensions_m": [4.5, 4.5, 2.8], "ceiling_type": "flat"},
            "openings": [
                {"id": "door_e", "kind": "door", "wall": "east", "offset_along_m": 0.0, "width_m": 1.0, "height_m": 2.2},
            ],
            "architecture_modules": [],
            "placements": raw_with_win["placements"],
            "action_zones": [],
            "lighting": {"preset": "day", "time_of_day": "day", "contrast_ratio": "balanced"},
        }
        bp2, errs2 = parse_blueprint(raw_no_win)
        self.assertEqual(errs2, [])
        assert bp2 is not None
        res2 = solve_blueprint(bp2, catalog=self.catalog)
        self.assertEqual(res2.hard_errors, [])
        assert res2.solved is not None
        self.assertNotIn("north_window_blinds", {p.id for p in res2.solved.placements})

    def test_diner_preserves_multi_tables_chairs_and_relative_booth_benches(self) -> None:
        raw = {
            "set_id": "diner",
            "room": {"dimensions_m": [9.0, 7.5, 3.0], "ceiling_type": "drop_tile"},
            "openings": [{"id": "south_door", "kind": "door", "wall": "south", "width_m": 1.0, "height_m": 2.15}],
            "architecture_modules": [],
            "placements": [
                {
                    "id": "table_w",
                    "label": "West Formica Dining Table",
                    "role": "furniture",
                    "asset_id": "ikea_table.glb",
                    "target_dims_m": [1.1, 0.9, 0.76],
                    "anchor": {"mode": "floor", "x_m": -1.4, "y_m": -0.3, "facing": "north"},
                },
                {
                    "id": "table_e",
                    "label": "East Formica Dining Table",
                    "role": "furniture",
                    "asset_id": "ikea_table.glb",
                    "target_dims_m": [1.1, 0.9, 0.76],
                    "anchor": {"mode": "floor", "x_m": 1.4, "y_m": -0.3, "facing": "north"},
                },
                {
                    "id": "table_w_chair_n",
                    "label": "West Table North Chair",
                    "role": "furniture",
                    "asset_id": "ikea_chair.glb",
                    "anchor": {"mode": "relative_to", "target_id": "table_w", "relation": "behind", "distance_m": 0.45},
                },
                {
                    "id": "booth_w2_table",
                    "label": "Southwest Booth Table",
                    "role": "furniture",
                    "asset_id": "ikea_table.glb",
                    "target_dims_m": [1.1, 0.7, 0.76],
                    "anchor": {"mode": "wall", "wall": "south", "offset_along_m": -2.8, "gap_from_wall_m": 0.7},
                },
                {
                    "id": "booth_w2_bench_n",
                    "label": "Southwest Booth North Bench",
                    "role": "furniture",
                    "asset_id": None,
                    "proxy_dims_m": [1.14, 0.48, 0.96],
                    "anchor": {"mode": "relative_to", "target_id": "booth_w2_table", "relation": "behind", "distance_m": 0.35},
                },
            ],
            "action_zones": [],
            "lighting": {"preset": "day", "time_of_day": "day", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None
        pl_ids = {p.id for p in res.solved.placements}
        self.assertIn("table_w", pl_ids)
        self.assertIn("table_e", pl_ids)
        self.assertIn("table_w_chair_n", pl_ids)
        self.assertIn("booth_w2_table", pl_ids)
        self.assertIn("booth_w2_bench_n", pl_ids)
        arch_ids = {m.id for m in res.solved.architecture_modules}
        self.assertNotIn("booth_w2_bench_n", arch_ids)
        bench = next(p for p in res.solved.placements if p.id == "booth_w2_bench_n")
        booth_tbl = next(p for p in res.solved.placements if p.id == "booth_w2_table")
        self.assertLess(abs(bench.location_xyz[0] - booth_tbl.location_xyz[0]), 0.8)
        self.assertGreater(abs(bench.location_xyz[1] - 0.0), 1.0)

    def test_flat_floor_rug_is_not_pushed_away_from_sofa_and_coffee_table(self) -> None:
        raw = {
            "set_id": "rug_overlap_test",
            "room": {"dimensions_m": [7.0, 8.0, 3.0], "ceiling_type": "flat"},
            "openings": [{"id": "door_e", "kind": "door", "wall": "east", "offset_along_m": -2.5, "width_m": 1.0, "height_m": 2.2}],
            "architecture_modules": [],
            "placements": [
                {
                    "id": "lounge_sofa",
                    "label": "Lounge Sofa",
                    "role": "furniture",
                    "asset_id": "white_couch.glb",
                    "anchor": {"mode": "floor", "x_m": 0.0, "y_m": -3.0, "facing": "north"},
                },
                {
                    "id": "coffee_table",
                    "label": "Coffee Table",
                    "role": "furniture",
                    "asset_id": "coffee_table.glb",
                    "anchor": {"mode": "floor", "x_m": 0.0, "y_m": -1.8, "facing": "south"},
                },
                {
                    "id": "lounge_rug",
                    "label": "Woven Lounge Area Rug",
                    "role": "furniture",
                    "asset_id": None,
                    "proxy_dims_m": [3.2, 2.3, 0.04],
                    "anchor": {"mode": "floor", "x_m": 0.0, "y_m": -2.3, "facing": "north"},
                },
            ],
            "action_zones": [],
            "lighting": {"preset": "day", "time_of_day": "day", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None
        rug = next(p for p in res.solved.placements if p.id == "lounge_rug")
        self.assertAlmostEqual(rug.location_xyz[0], 0.0, places=2)
        self.assertAlmostEqual(rug.location_xyz[1], -2.3, places=2)
        self.assertFalse(any("lounge_rug" in f and "Separated" in f for f in res.auto_fixes), res.auto_fixes)

    def test_reviewer_compacts_large_blueprint_payload_over_50_percent(self) -> None:
        import json
        import reviewer

        placements = []
        for i in range(15):
            placements.append({
                "id": f"chair_{i}",
                "label": f"Diner Chair {i}",
                "role": "furniture",
                "asset_id": "ikea_chair.glb",
                "anchor": {"mode": "floor", "x_m": -2.0 + (i % 5), "y_m": -1.0 + (i // 5), "facing": "north"},
            })
        for i in range(30):
            placements.append({
                "id": f"mug_{i}",
                "label": f"Ceramic Mug {i}",
                "role": "dynamic_prop",
                "asset_id": "ceramic_mug.glb",
                "anchor": {"mode": "on_surface", "parent_id": f"table_{i % 6}", "region": "center"},
            })
        zones = [
            {"id": f"zone_{i}", "posture": "seated", "facing": "north", "chair_id": f"chair_{i % 15}", "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 0.0}}
            for i in range(25)
        ]
        bp, errs = parse_blueprint({
            "set_id": "diner_compact_test",
            "room": {"dimensions_m": [9.0, 7.5, 3.0], "ceiling_type": "drop_tile"},
            "openings": [{"id": "door_s", "kind": "door", "wall": "south", "width_m": 1.0, "height_m": 2.15}],
            "placements": placements,
            "action_zones": zones,
            "lighting": {"preset": "day", "time_of_day": "day", "contrast_ratio": "balanced"},
        })
        self.assertEqual(errs, [])
        assert bp is not None
        raw_str = json.dumps(bp.to_dict(), indent=2)
        compact_dict = reviewer._compact_blueprint_for_review(bp.to_dict())
        compact_str = json.dumps(compact_dict, separators=(",", ":"))
        self.assertLess(len(compact_str), len(raw_str) * 0.5)
        mug_entry = next(p for p in compact_dict["placements"] if p["id"] == "mug_0")
        self.assertEqual(mug_entry, {"id": "mug_0", "label": "Ceramic Mug 0", "on": "table_0"})
        chair_entry = next(p for p in compact_dict["placements"] if p["id"] == "chair_0")
        self.assertNotIn("parent_id", chair_entry["anchor"])

    def test_duplicate_window_blinds_collapsed_to_single_full_width_blind(self) -> None:
        raw = {
            "set_id": "dup_blinds_test",
            "room": {"dimensions_m": [4.0, 4.5, 2.8], "ceiling_type": "drop_tile"},
            "openings": [
                {"id": "east_door", "kind": "door", "wall": "east", "offset_along_m": -1.0, "width_m": 1.0, "height_m": 2.15},
                {"id": "north_window", "kind": "window", "wall": "north", "offset_along_m": 0.0, "width_m": 2.0, "height_m": 1.4, "sill_z_m": 0.9},
            ],
            "architecture_modules": [],
            "placements": [
                {
                    "id": "window_blinds_left",
                    "label": "Horizontal aluminium venetian blinds left panel",
                    "role": "wall_fixture",
                    "asset_id": "window_blinds.glb",
                    "target_dims_m": [1.0, 0.04, 1.3],
                    "anchor": {"mode": "wall", "wall": "north", "offset_along_m": -0.5, "z_from_floor_m": 0.9},
                },
                {
                    "id": "window_blinds_right",
                    "label": "Horizontal aluminium venetian blinds right panel",
                    "role": "wall_fixture",
                    "asset_id": "window_blinds.glb",
                    "target_dims_m": [1.0, 0.04, 1.3],
                    "anchor": {"mode": "wall", "wall": "north", "offset_along_m": 0.5, "z_from_floor_m": 0.9},
                },
            ],
            "action_zones": [],
            "lighting": {"preset": "day", "time_of_day": "day", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None
        blinds = [p for p in res.solved.placements if "blinds" in p.id]
        self.assertEqual(len(blinds), 1)
        self.assertEqual(blinds[0].id, "window_blinds_left")
        self.assertAlmostEqual(blinds[0].dims_m[0], 2.0, places=2)
        self.assertTrue(any("Dropped duplicate window blind 'window_blinds_right'" in f for f in res.auto_fixes), res.auto_fixes)

    def test_duplicate_dining_table_consolidation_drops_redundant_chairs(self) -> None:
        raw = {
            "set_id": "dup_table_chair_cleanup",
            "room": {"dimensions_m": [7.5, 6.0, 3.2], "ceiling_type": "flat"},
            "openings": [
                {"id": "south_door", "kind": "door", "wall": "south", "offset_along_m": 0.0, "width_m": 1.0, "height_m": 2.15},
            ],
            "architecture_modules": [],
            "placements": [
                {
                    "id": "supper_table",
                    "label": "Dining table",
                    "role": "furniture",
                    "asset_id": "white_desk.glb",
                    "target_dims_m": [1.6, 0.95, 0.76],
                    "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 0.0, "facing": "south"},
                },
                {
                    "id": "supper_chair_n",
                    "label": "Dining chair north",
                    "role": "furniture",
                    "asset_id": "ikea_chair.glb",
                    "anchor": {"mode": "relative_to", "target_id": "supper_table", "relation": "behind", "distance_m": 0.3, "facing": "toward_target"},
                },
                {
                    "id": "supper_chair_s",
                    "label": "Dining chair south",
                    "role": "furniture",
                    "asset_id": "ikea_chair.glb",
                    "anchor": {"mode": "relative_to", "target_id": "supper_table", "relation": "in_front_of", "distance_m": 0.3, "facing": "toward_target"},
                },
                {
                    "id": "alcove_table",
                    "label": "Second dining table",
                    "role": "furniture",
                    "asset_id": "white_dining_table.glb",
                    "target_dims_m": [1.4, 0.9, 0.76],
                    "anchor": {"mode": "floor", "x_m": -2.0, "y_m": 1.0, "facing": "east"},
                },
                {
                    "id": "alcove_chair_1",
                    "label": "Alcove chair 1",
                    "role": "furniture",
                    "asset_id": "ikea_chair.glb",
                    "anchor": {"mode": "relative_to", "target_id": "alcove_table", "relation": "in_front_of", "distance_m": 0.3, "facing": "toward_target"},
                },
                {
                    "id": "alcove_chair_2",
                    "label": "Alcove chair 2",
                    "role": "furniture",
                    "asset_id": "ikea_chair.glb",
                    "anchor": {"mode": "relative_to", "target_id": "alcove_table", "relation": "behind", "distance_m": 0.3, "facing": "toward_target"},
                },
                {
                    "id": "alcove_vase",
                    "label": "Tabletop vase",
                    "role": "hero_prop",
                    "proxy_dims_m": [0.16, 0.16, 0.24],
                    "anchor": {"mode": "on_surface", "parent_id": "alcove_table", "region": "center"},
                },
            ],
            "action_zones": [
                {
                    "id": "alcove_zone",
                    "posture": "seated",
                    "facing": "south",
                    "chair_id": "alcove_chair_1",
                    "surface_id": "alcove_table",
                    "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 0.0},
                },
            ],
            "lighting": {"preset": "warm_indoors", "time_of_day": "night", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None
        ids = {p.id for p in res.solved.placements}
        self.assertIn("supper_table", ids)
        self.assertNotIn("alcove_table", ids)
        self.assertNotIn("alcove_chair_1", ids)
        self.assertNotIn("alcove_chair_2", ids)
        self.assertIn("supper_chair_n", ids)
        self.assertIn("supper_chair_s", ids)
        self.assertIn("alcove_vase", ids)
        vase = next(p for p in res.solved.placements if p.id == "alcove_vase")
        self.assertEqual(vase.anchor_mode, "on_surface")
        self.assertEqual(vase.surface_parent_id, "supper_table")
        zone = res.solved.action_zones[0]
        self.assertEqual(zone.chair_object, "supper_chair_n")
        self.assertEqual(zone.surface_object, "supper_table")
        self.assertTrue(any("Dropped 2 redundant chair(s)" in f for f in res.auto_fixes), res.auto_fixes)

    def test_drapes_never_relocate_to_windowless_wall_and_respect_cap(self) -> None:
        raw = {
            "set_id": "drape_cap_test",
            "room": {"dimensions_m": [7.5, 6.0, 3.2], "ceiling_type": "flat"},
            "openings": [
                {"id": "south_door", "kind": "door", "wall": "south", "offset_along_m": 0.0, "width_m": 1.0, "height_m": 2.15},
                {"id": "north_win", "kind": "window", "wall": "north", "offset_along_m": 0.0, "width_m": 3.0, "height_m": 2.2, "sill_z_m": 0.2},
            ],
            "architecture_modules": [],
            "placements": [
                {
                    "id": "drape_n_left",
                    "label": "Emerald velvet drape left",
                    "role": "wall_fixture",
                    "proxy_dims_m": [0.42, 0.16, 2.95],
                    "anchor": {"mode": "wall", "wall": "north", "offset_along_m": -1.8},
                },
                {
                    "id": "drape_n_right",
                    "label": "Emerald velvet drape right",
                    "role": "wall_fixture",
                    "proxy_dims_m": [0.42, 0.16, 2.95],
                    "anchor": {"mode": "wall", "wall": "north", "offset_along_m": 1.8},
                },
                {
                    "id": "drape_n_extra",
                    "label": "Emerald velvet drape extra",
                    "role": "wall_fixture",
                    "proxy_dims_m": [0.42, 0.16, 2.95],
                    "anchor": {"mode": "wall", "wall": "north", "offset_along_m": 0.0},
                },
                {
                    "id": "drape_south_stray",
                    "label": "Stray drape on south wall",
                    "role": "wall_fixture",
                    "proxy_dims_m": [0.42, 0.16, 2.95],
                    "anchor": {"mode": "wall", "wall": "south", "offset_along_m": 2.0},
                },
            ],
            "action_zones": [],
            "lighting": {"preset": "warm_indoors", "time_of_day": "night", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None
        drapes = [p for p in res.solved.placements if "drape" in p.id]
        self.assertEqual(len(drapes), 2, [d.id for d in drapes])
        self.assertTrue(all(d.location_xyz[1] > 0.0 for d in drapes), drapes)
        self.assertTrue(any("Dropped excess drapery 'drape_n_extra'" in f for f in res.auto_fixes), res.auto_fixes)
        self.assertTrue(any("Dropped stray drapery 'drape_south_stray'" in f for f in res.auto_fixes), res.auto_fixes)

    def test_drape_blocked_by_fireplace_does_not_slide_across_wall_and_fallback_painting_reserves_interval(self) -> None:
        raw = {
            "set_id": "east_wall_bounds_test",
            "room": {"dimensions_m": [7.5, 6.0, 3.2], "ceiling_type": "flat"},
            "openings": [
                {"id": "south_door", "kind": "door", "wall": "south", "offset_along_m": 0.0, "width_m": 1.0, "height_m": 2.15},
                {"id": "east_side_window", "kind": "window", "wall": "east", "offset_along_m": 2.15, "width_m": 1.0, "height_m": 2.3, "sill_z_m": 0.2},
            ],
            "architecture_modules": [
                {"id": "marble_hearth", "kind": "fireplace", "wall": "east", "offset_along_m": 0.6, "width_m": 1.6, "depth_m": 0.45, "height_m": 1.45, "facing": "west"},
            ],
            "placements": [
                {
                    "id": "drape_east_window",
                    "label": "Emerald velvet drape",
                    "role": "wall_fixture",
                    "proxy_dims_m": [0.45, 0.2, 3.05],
                    "anchor": {"mode": "wall", "wall": "east", "offset_along_m": 1.55},
                },
                {
                    "id": "credenza_painting",
                    "label": "Framed Oil Painting Above Credenza",
                    "role": "wall_fixture",
                    "asset_id": "picture_frame.glb",
                    "target_dims_m": [0.95, 0.05, 0.72],
                    "anchor": {"mode": "wall", "wall": "east", "offset_along_m": -1.45, "z_from_floor_m": 1.45},
                },
                {
                    "id": "sconce_east_credenza",
                    "label": "Warm Brass Picture Sconce East",
                    "role": "practical_light",
                    "proxy_dims_m": [0.16, 0.18, 0.34],
                    "anchor": {"mode": "wall", "wall": "east", "offset_along_m": -1.40, "z_from_floor_m": 1.65},
                },
            ],
            "action_zones": [],
            "lighting": {"preset": "warm_indoors", "time_of_day": "night", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None
        # Drapes must stay near the east window (y >= 1.0) or be dropped, never sliding past the hearth to y < 0
        for p in res.solved.placements:
            if "drape" in p.id:
                self.assertGreaterEqual(p.location_xyz[1], 0.9, f"Drape drifted too far: {p.id} -> {p.location_xyz}")
        # If both painting and sconce remain on the east wall, their Y spans must not overlap
        painting = next((p for p in res.solved.placements if p.id == "credenza_painting"), None)
        sconce = next((p for p in res.solved.placements if p.id == "sconce_east_credenza"), None)
        if painting and sconce and painting.location_xyz[0] > 3.0 and sconce.location_xyz[0] > 3.0:
            p_span = painting.dims_m[0] * 0.5
            s_span = sconce.dims_m[0] * 0.5
            self.assertGreaterEqual(
                abs(painting.location_xyz[1] - sconce.location_xyz[1]),
                p_span + s_span - 1e-3,
                f"Painting {painting.location_xyz} overlaps sconce {sconce.location_xyz}",
            )

    def test_flat_rug_does_not_block_walkability_or_get_nudged(self) -> None:
        raw = {
            "set_id": "rug_walkability_test",
            "room": {"dimensions_m": [6.0, 5.2, 3.0], "ceiling_type": "flat"},
            "openings": [
                {"id": "south_door", "kind": "door", "wall": "south", "offset_along_m": 0.0, "width_m": 1.0, "height_m": 2.1},
            ],
            "architecture_modules": [],
            "placements": [
                {
                    "id": "persian_area_rug",
                    "label": "Large Vintage Persian Area Rug",
                    "role": "furniture",
                    "proxy_dims_m": [4.6, 3.8, 0.04],
                    "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 0.1},
                },
                {
                    "id": "north_credenza",
                    "label": "Walnut Credenza",
                    "role": "furniture",
                    "proxy_dims_m": [1.8, 0.45, 0.9],
                    "anchor": {"mode": "wall", "wall": "north", "offset_along_m": 0.0},
                },
            ],
            "action_zones": [
                {
                    "id": "archive_zone",
                    "posture": "standing",
                    "facing": "north",
                    "surface_id": "north_credenza",
                    "anchor": {"mode": "relative_to", "target_id": "north_credenza", "relation": "in_front_of", "distance_m": 0.75},
                },
            ],
            "lighting": {"preset": "warm_indoors", "time_of_day": "night", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None
        self.assertFalse(any("WALKABILITY_WARNING" in w for w in res.warnings), res.warnings)
        self.assertFalse(any("Nudged 'persian_area_rug'" in f for f in res.auto_fixes), res.auto_fixes)
        rug = next(p for p in res.solved.placements if p.id == "persian_area_rug")
        self.assertAlmostEqual(rug.location_xyz[0], 0.0, places=2)
        self.assertAlmostEqual(rug.location_xyz[1], 0.1, places=2)

    def test_switchboard_stack_light_switch_height_zone_flip_and_chair_binding(self) -> None:
        raw = {
            "set_id": "concierge_regressions_test",
            "room": {"dimensions_m": [6.0, 5.2, 3.0], "ceiling_type": "flat"},
            "openings": [
                {"id": "south_door", "kind": "door", "wall": "south", "offset_along_m": 0.0, "width_m": 1.0, "height_m": 2.1},
            ],
            "architecture_modules": [],
            "placements": [
                {
                    "id": "executive_desk",
                    "label": "Executive Walnut Desk",
                    "role": "furniture",
                    "proxy_dims_m": [1.8, 0.9, 0.78],
                    "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 0.25, "facing": "south"},
                },
                {
                    "id": "desk_operator_chair",
                    "label": "Swivel Leather Office Chair",
                    "role": "furniture",
                    "proxy_dims_m": [0.65, 0.65, 1.0],
                    "anchor": {"mode": "relative_to", "target_id": "executive_desk", "relation": "behind", "distance_m": 0.35},
                },
                {
                    "id": "west_reading_chair",
                    "label": "Tufted Leather Reading Armchair",
                    "role": "furniture",
                    "proxy_dims_m": [0.7, 0.75, 0.86],
                    "anchor": {"mode": "wall", "wall": "west", "offset_along_m": -1.8},
                },
                {
                    "id": "silver_tea_cart",
                    "label": "Rolling Silver Tea Cart",
                    "role": "furniture",
                    "proxy_dims_m": [0.76, 0.44, 0.78],
                    "anchor": {"mode": "floor", "x_m": -2.2, "y_m": -1.28, "facing": "west"},
                },
                {
                    "id": "switchboard_console",
                    "label": "Vintage Brass Switchboard Console",
                    "role": "furniture",
                    "proxy_dims_m": [1.32, 0.45, 0.08],
                    "anchor": {"mode": "wall", "wall": "east", "offset_along_m": -0.22, "z_from_floor_m": 0.96},
                },
                {
                    "id": "switchboard_brass_panel",
                    "label": "Tall Brass Switchboard Plug Panel",
                    "role": "wall_fixture",
                    "proxy_dims_m": [1.32, 0.12, 1.06],
                    "anchor": {"mode": "wall", "wall": "east", "offset_along_m": -0.22, "z_from_floor_m": 1.04},
                },
                {
                    "id": "staff_portrait_1",
                    "label": "Framed Staff Portrait",
                    "role": "wall_fixture",
                    "proxy_dims_m": [0.42, 0.04, 0.54],
                    "anchor": {"mode": "wall", "wall": "east", "offset_along_m": 1.65, "z_from_floor_m": 1.48},
                },
                {
                    "id": "east_light_switch",
                    "label": "Vintage Brass Toggle Wall Light Switch",
                    "role": "wall_fixture",
                    "proxy_dims_m": [0.10, 0.04, 0.14],
                    "anchor": {"mode": "wall", "wall": "east", "offset_along_m": -1.5, "z_from_floor_m": 1.25},
                },
            ],
            "action_zones": [
                {
                    "id": "desk_forensics_zone",
                    "posture": "seated",
                    "facing": "south",
                    "chair_id": "desk_operator_chair",
                    "surface_id": "executive_desk",
                    "anchor": {"mode": "relative_to", "target_id": "executive_desk", "relation": "behind", "distance_m": 0.8},
                },
                {
                    "id": "tea_cart_zone",
                    "posture": "standing",
                    "facing": "south",
                    "surface_id": "silver_tea_cart",
                    "anchor": {"mode": "relative_to", "target_id": "silver_tea_cart", "relation": "right_of", "distance_m": 0.75},
                },
            ],
            "lighting": {"preset": "moody_walnut_desk_lamp", "time_of_day": "night", "contrast_ratio": "dramatic_3_to_1"},
        }
        spec = {"compatible_archetypes": ["office_desk_2p", "interior_standing_3p"]}
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, set_spec=spec, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None

        # Switchboard console and upper brass panel stay vertically aligned on East wall
        console = next(p for p in res.solved.placements if p.id == "switchboard_console")
        panel = next(p for p in res.solved.placements if p.id == "switchboard_brass_panel")
        portrait = next(p for p in res.solved.placements if p.id == "staff_portrait_1")
        self.assertAlmostEqual(console.location_xyz[1], panel.location_xyz[1], delta=0.05)
        self.assertGreater(abs(panel.location_xyz[1] - portrait.location_xyz[1]), 0.6)

        # Light switch must NOT be reclassified/raised as a sconce
        lswitch = next(p for p in res.solved.placements if p.id == "east_light_switch")
        self.assertAlmostEqual(lswitch.location_xyz[2], 1.25, delta=0.05)
        self.assertFalse(any("wall sconce 'east_light_switch'" in f for f in res.auto_fixes), res.auto_fixes)

        # Tea cart zone should honor relation and flip inward clear of the west wall
        tea_zone = next(z for z in res.solved.action_zones if z.id == "tea_cart_zone")
        self.assertGreater(tea_zone.location_xyz[0], -2.65, tea_zone.location_xyz)

        # Unbound reading chair auto-bound to satisfy office_desk_2p's 2 seated slots
        seated_zones = [z for z in res.solved.action_zones if z.posture == "seated"]
        self.assertGreaterEqual(len(seated_zones), 2, seated_zones)
        self.assertTrue(any(z.chair_object == "west_reading_chair" for z in seated_zones), seated_zones)

    def test_floating_wall_shelf_grounds_as_console_and_blinds_allow_tall_aspect(self) -> None:
        raw = {
            "set_id": "ledge_and_blinds_test",
            "room": {"dimensions_m": [6.0, 5.2, 3.0], "ceiling_type": "flat"},
            "openings": [
                {"id": "south_door", "kind": "door", "wall": "south", "offset_along_m": 0.0, "width_m": 1.0, "height_m": 2.15},
                {"id": "west_blind_window", "kind": "window", "wall": "west", "offset_along_m": 1.25, "width_m": 0.95, "height_m": 1.85, "sill_z_m": 0.8},
            ],
            "architecture_modules": [
                {"id": "north_ledger_bookshelves", "kind": "builtin_shelving", "wall": "north", "offset_along_m": 0.0, "width_m": 5.4, "depth_m": 0.38, "height_m": 2.75},
            ],
            "placements": [
                {
                    "id": "ledger_display_ledge",
                    "label": "Open Ledger Archive Ledge",
                    "role": "furniture",
                    "proxy_dims_m": [1.45, 0.42, 0.05],
                    "anchor": {"mode": "wall", "wall": "north", "offset_along_m": 0.0, "z_from_floor_m": 0.92},
                },
                {
                    "id": "west_window_blinds",
                    "label": "Slatted Wooden Window Blinds",
                    "role": "wall_fixture",
                    "asset_id": "window_blinds.glb",
                    "target_dims_m": [0.95, 0.04, 1.82],
                    "anchor": {"mode": "wall", "wall": "west", "offset_along_m": 1.25, "z_from_floor_m": 0.8},
                },
            ],
            "action_zones": [],
            "lighting": {"preset": "warm_indoors", "time_of_day": "night", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None

        ledge = next(p for p in res.solved.placements if p.id == "ledger_display_ledge")
        self.assertEqual(ledge.anchor_mode, "floor")
        self.assertAlmostEqual(ledge.location_xyz[2], 0.0, places=3)
        self.assertAlmostEqual(ledge.dims_m[2], 0.97, delta=0.02)

        blinds = next(p for p in res.solved.placements if p.id == "west_window_blinds")
        self.assertEqual(blinds.asset_id, "window_blinds.glb")
        self.assertNotEqual(blinds.resolution_mode, "primitive_proxy")

    def test_ceiling_dome_auto_mounts_and_alcove_recesses_switchboard_not_foyer(self) -> None:
        raw = {
            "set_id": "ceiling_dome_and_alcove_test",
            "room": {
                "dimensions_m": [6.0, 5.2, 3.0],
                "ceiling_type": "coffered",
                "alcoves": [
                    {"id": "switchboard_alcove", "wall": "east", "offset_along_m": 0.0, "width_m": 1.42, "depth_m": 0.5, "height_m": 2.28},
                    {"id": "foyer_alcove", "wall": "south", "offset_along_m": 0.0, "width_m": 1.4, "depth_m": 0.8, "height_m": 2.4},
                ],
            },
            "openings": [
                {"id": "main_door", "kind": "door", "wall": "south", "offset_along_m": 1.8, "width_m": 1.0, "height_m": 2.1},
            ],
            "architecture_modules": [],
            "placements": [
                {
                    "id": "ceiling_dome_light",
                    "label": "Flush-Mount Brass Dome Ceiling Fixture",
                    "role": "practical_light",
                    "proxy_dims_m": [0.42, 0.42, 0.16],
                    "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 0.2},
                },
                {
                    "id": "switchboard_console",
                    "label": "Vintage Switchboard Console",
                    "role": "furniture",
                    "proxy_dims_m": [1.26, 0.36, 1.02],
                    "anchor": {"mode": "wall", "wall": "east", "offset_along_m": 0.0, "z_from_floor_m": 0.0},
                },
                {
                    "id": "switchboard_patch_panel",
                    "label": "Brass Switchboard Patch Panel",
                    "role": "wall_fixture",
                    "proxy_dims_m": [1.18, 0.08, 0.72],
                    "anchor": {"mode": "wall", "wall": "east", "offset_along_m": 0.0, "z_from_floor_m": 1.06},
                },
                {
                    "id": "foyer_bench",
                    "label": "Small Foyer Bench",
                    "role": "furniture",
                    "proxy_dims_m": [1.0, 0.4, 0.5],
                    "anchor": {"mode": "wall", "wall": "south", "offset_along_m": 0.0, "z_from_floor_m": 0.0},
                },
            ],
            "action_zones": [],
            "lighting": {"preset": "moody_walnut_desk_lamp", "time_of_day": "night", "contrast_ratio": "dramatic_3_to_1"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None

        dome = next(p for p in res.solved.placements if p.id == "ceiling_dome_light")
        self.assertEqual(dome.anchor_mode, "ceiling")
        self.assertGreaterEqual(dome.location_xyz[2], 2.5)

        console = next(p for p in res.solved.placements if p.id == "switchboard_console")
        panel = next(p for p in res.solved.placements if p.id == "switchboard_patch_panel")
        self.assertGreater(console.location_xyz[0], 3.0, console.location_xyz)
        self.assertAlmostEqual(console.location_xyz[1], 0.0, delta=0.05)
        self.assertGreater(panel.location_xyz[0], 3.0, panel.location_xyz)
        self.assertAlmostEqual(panel.location_xyz[1], 0.0, delta=0.05)

        # Pass-through foyer_alcove must NOT recess foyer_bench outside south wall (-2.6)
        bench = next(p for p in res.solved.placements if p.id == "foyer_bench")
        self.assertGreater(bench.location_xyz[1], -2.6, bench.location_xyz)

    def test_ceiling_cove_mounts_high_and_wainscoting_capped_with_handrail_clearance(self) -> None:
        raw = {
            "set_id": "elevator_regressions_test",
            "room": {"dimensions_m": [2.2, 2.0, 2.5], "ceiling_type": "coffered"},
            "openings": [
                {"id": "elevator_doors", "kind": "door", "wall": "south", "offset_along_m": 0.0, "width_m": 1.04, "height_m": 2.18},
            ],
            "architecture_modules": [
                {"id": "wainscot_north", "kind": "wainscoting", "wall": "north", "offset_along_m": 0.0, "width_m": 2.16, "depth_m": 0.15, "height_m": 2.36},
                {"id": "wainscot_east", "kind": "wainscoting", "wall": "east", "offset_along_m": 0.0, "width_m": 1.96, "depth_m": 0.15, "height_m": 2.36},
            ],
            "placements": [
                {
                    "id": "ceiling_cove_light",
                    "label": "Recessed Frosted-Glass Ceiling Cove Light",
                    "role": "practical_light",
                    "proxy_dims_m": [1.32, 1.16, 0.06],
                    "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 0.0},
                },
                {
                    "id": "handrail_east",
                    "label": "Continuous Brass Handrail East",
                    "role": "wall_fixture",
                    "proxy_dims_m": [1.6, 0.06, 0.045],
                    "anchor": {"mode": "wall", "wall": "east", "offset_along_m": 0.0, "z_from_floor_m": 0.88},
                },
            ],
            "action_zones": [],
            "lighting": {
                "preset": "warm_luxury",
                "time_of_day": "night",
                "contrast_ratio": "dramatic_3_to_1",
                "practicals": [
                    {
                        "id": "cove_ceiling_main",
                        "kind": "lamp",
                        "anchor_placement_id": "ceiling_cove_light",
                        "color_temp_k": 3200,
                        "intensity": 110.0,
                    },
                ],
            },
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None

        cove = next(p for p in res.solved.placements if p.id == "ceiling_cove_light")
        self.assertEqual(cove.anchor_mode, "ceiling")
        self.assertGreaterEqual(cove.location_xyz[2], 2.0)

        cove_pl = next(pl for pl in res.solved.practicals if pl.id == "cove_ceiling_main")
        self.assertLess(cove_pl.location_xyz[2], cove.location_xyz[2])
        self.assertGreaterEqual(cove_pl.location_xyz[2], 2.0)

        wn = next(m for m in res.solved.architecture_modules if m.id == "wainscot_north")
        self.assertLessEqual(wn.dims_m[1], 0.035)
        self.assertLessEqual(wn.dims_m[2], 1.125)

        hr = next(p for p in res.solved.placements if p.id == "handrail_east")
        # East wall inner face is 1.1; wainscot protrudes 0.035 (to 1.065); handrail half-depth is 0.03 -> center <= 1.035
        self.assertLessEqual(hr.location_xyz[0], 1.1 - 0.035 - 0.03 + 0.005, hr.location_xyz)

    def test_draped_service_table_is_not_dropped_as_stray_drapery(self) -> None:
        raw = {
            "set_id": "draped_table_regression_test",
            "room": {"dimensions_m": [2.2, 2.0, 2.5], "ceiling_type": "coffered"},
            "openings": [
                {"id": "elevator_doors", "kind": "door", "wall": "south", "offset_along_m": 0.0, "width_m": 0.96, "height_m": 2.15},
            ],
            "architecture_modules": [],
            "placements": [
                {
                    "id": "service_table",
                    "label": "Draped linen service table",
                    "role": "furniture",
                    "proxy_dims_m": [0.65, 0.35, 0.72],
                    "anchor": {"mode": "wall", "wall": "east", "offset_along_m": 0.0, "z_from_floor_m": 0.0},
                },
                {
                    "id": "tray_prop",
                    "label": "Polished Silver Serving Tray",
                    "role": "hero_prop",
                    "proxy_dims_m": [0.42, 0.32, 0.03],
                    "anchor": {"mode": "on_surface", "parent_id": "service_table", "region": "center"},
                },
                {
                    "id": "stray_drapes",
                    "label": "Velvet window drapes",
                    "role": "wall_fixture",
                    "proxy_dims_m": [0.4, 0.12, 2.0],
                    "anchor": {"mode": "wall", "wall": "east", "offset_along_m": 0.5},
                },
            ],
            "action_zones": [],
            "lighting": {"preset": "warm_luxury", "time_of_day": "night", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        self.assertEqual(res.warnings, [])
        assert res.solved is not None

        ids = {p.id for p in res.solved.placements}
        self.assertIn("service_table", ids)
        self.assertNotIn("stray_drapes", ids)
        tray = next(p for p in res.solved.placements if p.id == "tray_prop")
        self.assertEqual(tray.surface_parent_id, "service_table")
        self.assertGreater(tray.location_xyz[2], 0.5)

    def test_on_surface_mislabeled_furniture_props_resolve_to_prop_assets(self) -> None:
        raw = {
            "set_id": "exec_surface_regression",
            "room": {"dimensions_m": [6.5, 7.0, 3.0], "ceiling_type": "flat"},
            "openings": [{"id": "door_s", "kind": "door", "wall": "south", "offset_along_m": 0.0}],
            "placements": [
                {
                    "id": "executive_desk",
                    "label": "Executive Desk",
                    "role": "furniture",
                    "asset_id": "executive_desk.glb",
                    "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 1.6, "facing": "south"},
                },
                {
                    "id": "coffee_table",
                    "label": "Coffee Table",
                    "role": "furniture",
                    "asset_id": "coffee_table.glb",
                    "anchor": {"mode": "floor", "x_m": 0.0, "y_m": -1.2, "facing": "north"},
                },
                {
                    "id": "desk_phone",
                    "label": "Desk Phone",
                    "role": "furniture",
                    "anchor": {"mode": "on_surface", "parent_id": "executive_desk", "region": "center"},
                },
                {
                    "id": "desk_clock_prop",
                    "label": "Desk Clock",
                    "role": "furniture",
                    "anchor": {"mode": "on_surface", "parent_id": "executive_desk", "region": "left"},
                },
                {
                    "id": "coffee_table_books",
                    "label": "Coffee Table Books",
                    "role": "furniture",
                    "anchor": {"mode": "on_surface", "parent_id": "coffee_table", "region": "center"},
                },
            ],
            "action_zones": [],
            "lighting": {"preset": "warm_indoors", "time_of_day": "day", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None
        by_id = {p.id: p for p in res.solved.placements}
        self.assertEqual(by_id["desk_phone"].asset_id, "office_phone2.glb")
        self.assertEqual(by_id["desk_clock_prop"].asset_id, "desk_clock.glb")
        self.assertEqual(by_id["coffee_table_books"].asset_id, "book_stack.glb")

    def test_rectangular_table_rotates_90_to_preserve_long_axis(self) -> None:
        raw = {
            "set_id": "boardroom_table_orient",
            "room": {"dimensions_m": [7.5, 8.5, 3.2], "ceiling_type": "flat"},
            "openings": [{"id": "door_s", "kind": "door", "wall": "south", "offset_along_m": 1.8}],
            "placements": [
                {
                    "id": "conference_table",
                    "label": "Walnut Conference Table",
                    "role": "furniture",
                    "asset_id": "wooden_table.glb",
                    "target_dims_m": [1.4, 4.2, 0.75],
                    "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 0.0, "facing": "south"},
                }
            ],
            "action_zones": [],
            "lighting": {"preset": "office_day", "time_of_day": "day", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None
        tbl = res.solved.placements[0]
        self.assertEqual(tbl.asset_id, "wooden_table.glb")
        # Local dims swapped to align native X-long wooden_table.glb with N-S target, rotated +90 deg
        self.assertAlmostEqual(tbl.dims_m[0], 4.2, places=2)
        self.assertAlmostEqual(tbl.dims_m[1], 1.4, places=2)
        self.assertEqual(tbl.compass_deg % 180.0, 90.0)
        self.assertTrue(any("Rotated rectangular table 'conference_table'" in f for f in res.auto_fixes))

    def test_is_desk_strict_word_boundary_and_exclusions(self) -> None:
        raw = {
            "set_id": "is_desk_strict_test",
            "room": {"dimensions_m": [7.0, 7.5, 3.0], "ceiling_type": "flat"},
            "openings": [{"id": "door_s", "kind": "door", "wall": "south", "offset_along_m": 1.8}],
            "placements": [
                {
                    "id": "executive_desk",
                    "label": "Executive Desk",
                    "role": "furniture",
                    "asset_id": "executive_desk.glb",
                    "anchor": {"mode": "floor", "x_m": 0.0, "y_m": 1.8, "facing": "south"},
                },
                {
                    "id": "operator_console",
                    "label": "Wide dark CCTV operator console desk",
                    "role": "furniture",
                    "asset_id": "computer_desk.glb",
                    "anchor": {"mode": "floor", "x_m": -1.8, "y_m": -1.0, "facing": "south"},
                },
                {
                    "id": "review_chair",
                    "label": "Rolling mesh swivel chair at review desk",
                    "role": "furniture",
                    "asset_id": "office_chair.glb",
                    "anchor": {"mode": "relative_to", "target_id": "executive_desk", "relation": "in_front_of", "distance_m": 0.45},
                },
                {
                    "id": "handheld_radio",
                    "label": "Two-way radio in small desktop charging cradle",
                    "role": "hero_prop",
                    "asset_id": "walkie_talkie.glb",
                    "anchor": {"mode": "on_surface", "parent_id": "executive_desk", "region": "left"},
                },
                {
                    "id": "review_monitor",
                    "label": "Secondary desktop LCD review monitor",
                    "role": "dynamic_prop",
                    "asset_id": "desktop_monitor.glb",
                    "anchor": {"mode": "on_surface", "parent_id": "executive_desk", "region": "right"},
                },
            ],
            "action_zones": [],
            "lighting": {"preset": "office_day", "time_of_day": "day", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None
        by_id = {p.id: p for p in res.solved.placements}
        self.assertTrue(by_id["executive_desk"].is_desk)
        self.assertFalse(by_id["operator_console"].is_desk)
        self.assertFalse(by_id["review_chair"].is_desk)
        self.assertFalse(by_id["handheld_radio"].is_desk)
        self.assertFalse(by_id["review_monitor"].is_desk)

    def test_exhaust_hood_stays_on_cookline_wall_and_uses_stainless_material(self) -> None:
        raw = {
            "set_id": "kitchen_hood_z_test",
            "room": {"dimensions_m": [7.5, 7.5, 3.2], "ceiling_type": "flat"},
            "openings": [{"id": "service_doors", "kind": "door", "wall": "south", "offset_along_m": 2.0}],
            "placements": [
                {
                    "id": "commercial_range_w",
                    "label": "Commercial Gas Range West",
                    "role": "furniture",
                    "asset_id": "range_gas_oven.glb",
                    "target_dims_m": [1.6, 0.85, 1.35],
                    "anchor": {"mode": "wall", "wall": "north", "offset_along_m": -0.95, "z_from_floor_m": 0.0},
                },
                {
                    "id": "commercial_range_e",
                    "label": "Commercial Gas Range East",
                    "role": "furniture",
                    "asset_id": "range_gas_oven.glb",
                    "target_dims_m": [1.6, 0.85, 1.35],
                    "anchor": {"mode": "wall", "wall": "north", "offset_along_m": 0.95, "z_from_floor_m": 0.0},
                },
                {
                    "id": "exhaust_hood",
                    "label": "Wide Sloped Stainless Exhaust Hood",
                    "role": "wall_fixture",
                    "asset_id": None,
                    "proxy_dims_m": [3.8, 1.1, 0.76],
                    "anchor": {"mode": "wall", "wall": "north", "offset_along_m": 0.0, "z_from_floor_m": 1.98},
                },
            ],
            "action_zones": [],
            "lighting": {"preset": "fluorescent_office", "time_of_day": "night", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None
        by_id = {p.id: p for p in res.solved.placements}
        hood = by_id["exhaust_hood"]
        # Must remain mounted on the north wall (+Y) directly above the ranges
        self.assertGreater(hood.location_xyz[1], 2.5)
        self.assertEqual(hood.compass_deg, 180.0)
        self.assertAlmostEqual(hood.desired_bottom_z, 1.98, places=2)
        rgb, rough, metallic = infer_semantic_material_params("", "Wide Sloped Stainless Exhaust Hood", role="wall_fixture")
        self.assertGreaterEqual(metallic, 0.8)
        self.assertLessEqual(rough, 0.35)
        self.assertTrue(len(rgb) == 3)

    def test_wall_anchored_bunk_bed_auto_aligned_lengthwise(self) -> None:
        raw = {
            "set_id": "prison_bunk_align_test",
            "room": {"dimensions_m": [3.0, 3.5, 2.8], "ceiling_type": "flat"},
            "openings": [{"id": "south_bars_opening", "kind": "archway", "wall": "south", "offset_along_m": 0.0, "width_m": 2.6, "height_m": 2.66}],
            "placements": [
                {
                    "id": "bunk_bed",
                    "label": "Steel Double Bunk Bed Frame",
                    "role": "furniture",
                    "asset_id": None,
                    "proxy_dims_m": [0.90, 2.00, 1.72],
                    "anchor": {"mode": "wall", "wall": "east", "offset_along_m": 0.5, "gap_from_wall_m": 0.02, "facing": "west"},
                },
            ],
            "action_zones": [],
            "lighting": {"preset": "interrogation_box", "time_of_day": "day", "contrast_ratio": "dramatic_3_to_1"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None
        by_id = {p.id: p for p in res.solved.placements}
        bunk = by_id["bunk_bed"]
        self.assertEqual(bunk.dims_m[0], 2.0)
        self.assertEqual(bunk.dims_m[1], 0.9)
        self.assertGreater(bunk.location_xyz[0], 0.95)
        self.assertTrue(any("Aligned wall-anchored bunk 'bunk_bed'" in f for f in res.auto_fixes))

    def test_high_back_office_chair_not_crushed_to_90cm(self) -> None:
        raw = {
            "set_id": "office_chair_cap_test",
            "room": {"dimensions_m": [6.0, 6.0, 3.0], "ceiling_type": "flat"},
            "openings": [{"id": "door_s", "kind": "door", "wall": "south", "offset_along_m": 0.0}],
            "placements": [
                {
                    "id": "officer_chair",
                    "label": "Desk officer swivel chair",
                    "role": "furniture",
                    "asset_id": "office_chair.glb",
                    "target_dims_m": [0.66, 0.66, 1.20],
                    "anchor": {"mode": "floor", "x_m": -1.0, "y_m": 0.5, "facing": "south"},
                },
                {
                    "id": "huge_office_chair",
                    "label": "Oversized executive chair",
                    "role": "furniture",
                    "asset_id": "office_chair.glb",
                    "target_dims_m": [0.90, 0.90, 1.60],
                    "anchor": {"mode": "floor", "x_m": 1.0, "y_m": 0.5, "facing": "south"},
                },
            ],
            "action_zones": [],
            "lighting": {"preset": "office_day", "time_of_day": "day", "contrast_ratio": "balanced"},
        }
        bp, errs = parse_blueprint(raw)
        self.assertEqual(errs, [])
        assert bp is not None
        res = solve_blueprint(bp, catalog=self.catalog)
        self.assertEqual(res.hard_errors, [])
        assert res.solved is not None
        by_id = {p.id: p for p in res.solved.placements}
        self.assertAlmostEqual(by_id["officer_chair"].dims_m[2], 1.20, places=2)
        self.assertAlmostEqual(by_id["huge_office_chair"].dims_m[2], 1.18, places=2)
        self.assertTrue(any("Capped oversized furniture 'huge_office_chair'" in f and "1.18m" in f for f in res.auto_fixes))


if __name__ == "__main__":
    unittest.main()
