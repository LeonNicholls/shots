"""Shared seated-zone seating: each character seated in a multi-chair zone gets their own chair for the whole movie.

Regression for the_salted_crock: VESNA and QUENTIN were both placed at the appraiser_counter_zone anchor
(the table centre) because same-zone de-collision only existed for standing actors.

Run: python3 -m unittest tests/python/test_shared_zone_seating.py
"""

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "blender"))

import director_setup as ds  # noqa: E402  (imports without bpy; pure helpers only)


def _beat(bid, actors, actor_a="VESNA", a_side="north"):
    return bid, {"beat_id": bid, "axis_of_action": {"actor_a": actor_a, "a_side": a_side}}, actors


def _build(beats):
    beat_ids = [b[0] for b in beats]
    states = {b[0]: b[1] for b in beats}
    actor_map = {}
    for bid, _, actors in beats:
        for aid, info in actors.items():
            actor_map[(aid, bid)] = info
    return beat_ids, actor_map, states


SALTED_CROCK_BEATS = [
    _beat("part1_aperitif_pour", {
        "VESNA": {"zone": "appraiser_counter_zone", "posture": "seated"},
        "QUENTIN": {"zone": "appraisal_floor_surface_zone", "posture": "standing"},
    }),
    _beat("part1_house_rule", {
        "VESNA": {"zone": "appraiser_counter_zone", "posture": "seated"},
        "QUENTIN": {"zone": "appraiser_counter_zone", "posture": "seated"},
    }),
    _beat("part2_standing_confrontation", {
        "VESNA": {"zone": "appraisal_floor_surface_zone", "posture": "standing"},
        "QUENTIN": {"zone": "appraiser_counter_zone", "posture": "seated"},
    }),
]


class TestCollectSeatedZoneOwners(unittest.TestCase):
    def test_both_characters_own_the_shared_counter_zone(self):
        owners = ds.collect_seated_zone_owners(*_build(SALTED_CROCK_BEATS))
        self.assertEqual(set(owners["appraiser_counter_zone"]), {"VESNA", "QUENTIN"})
        self.assertNotIn("appraisal_floor_surface_zone", owners)  # standing-only zones are not seat zones

    def test_owner_order_follows_axis_of_first_co_seated_beat(self):
        # a_side north: actor_a (VESNA) goes to the higher coordinate, i.e. AFTER the partner.
        owners = ds.collect_seated_zone_owners(*_build(SALTED_CROCK_BEATS))
        self.assertEqual(owners["appraiser_counter_zone"], ["QUENTIN", "VESNA"])
        south = [_beat(b[0], b[2], a_side="south") for b in SALTED_CROCK_BEATS]
        self.assertEqual(ds.collect_seated_zone_owners(*_build(south))["appraiser_counter_zone"], ["VESNA", "QUENTIN"])

    def test_unknown_zones_ignored(self):
        beats = [_beat("b1", {"VESNA": {"zone": "unknown", "posture": "seated"}})]
        self.assertEqual(ds.collect_seated_zone_owners(*_build(beats)), {})

    def test_non_simultaneous_solo_seated_actors_do_not_trigger_multi_owner_spreading(self):
        beats = [
            _beat("ch01", {"HANNAH": {"zone": "supper_table_zone", "posture": "seated"}}),
            _beat("ch03", {"TOMAS": {"zone": "supper_table_zone", "posture": "seated"}}),
            _beat("ch04", {"BENNETT": {"zone": "supper_table_zone", "posture": "seated"}}),
        ]
        owners = ds.collect_seated_zone_owners(*_build(beats))
        self.assertNotIn("supper_table_zone", owners)


class TestAssignSharedZoneSeats(unittest.TestCase):
    CHAIRS = [(0.86, -1.46), (-0.86, -1.46), (-2.85, -3.20), (2.85, -3.20)]

    def test_each_owner_gets_a_distinct_nearest_chair_ordered_along_lateral_axis(self):
        seats = ds.assign_shared_zone_seats(["QUENTIN", "VESNA"], self.CHAIRS, (0.0, -1.35))
        self.assertEqual(seats, {"QUENTIN": (-0.86, -1.46), "VESNA": (0.86, -1.46)})
        self.assertNotEqual(seats["QUENTIN"], seats["VESNA"])

    def test_single_owner_gets_nearest_chair(self):
        self.assertEqual(ds.assign_shared_zone_seats(["QUENTIN"], self.CHAIRS, (-0.5, -1.35)), {"QUENTIN": (-0.86, -1.46)})

    def test_returns_none_when_fewer_chairs_than_owners(self):
        self.assertIsNone(ds.assign_shared_zone_seats(["A", "B", "C"], [(0.0, 0.0), (1.0, 0.0)], (0.5, 0.0)))

    def test_deterministic_regardless_of_chair_input_order(self):
        a = ds.assign_shared_zone_seats(["QUENTIN", "VESNA"], self.CHAIRS, (0.0, -1.35))
        b = ds.assign_shared_zone_seats(["QUENTIN", "VESNA"], list(reversed(self.CHAIRS)), (0.0, -1.35))
        self.assertEqual(a, b)


class TestOrderActorsByAxis(unittest.TestCase):
    def test_actor_a_on_south_or_west_side_comes_first(self):
        self.assertEqual(ds.order_actors_by_axis(["Q", "V"], {"actor_a": "V", "a_side": "south"}), ["V", "Q"])
        self.assertEqual(ds.order_actors_by_axis(["Q", "V"], {"actor_a": "V", "a_side": "west"}), ["V", "Q"])

    def test_actor_a_on_north_or_east_side_comes_last(self):
        self.assertEqual(ds.order_actors_by_axis(["V", "Q"], {"actor_a": "V", "a_side": "north"}), ["Q", "V"])

    def test_missing_axis_defaults_to_south_and_name_order(self):
        self.assertEqual(ds.order_actors_by_axis(["Z", "A"], {}), ["A", "Z"])


class TestSharedBenchAndBedSeating(unittest.TestCase):
    def test_bed_owners_keep_stable_lateral_slots_across_all_beats(self):
        beats = [
            _beat("hidden_draft", {
                "ELENA": {"zone": "doorway_zone", "posture": "standing"},
                "DANIEL": {"zone": "bed_main", "posture": "seated"},
            }, actor_a="ELENA", a_side="south"),
            _beat("sternum_pressure", {
                "ELENA": {"zone": "bed_main", "posture": "seated"},
                "DANIEL": {"zone": "bed_main", "posture": "seated"},
            }, actor_a="ELENA", a_side="south"),
            _beat("zero_slack", {
                "ELENA": {"zone": "bed_east_side", "posture": "standing"},
                "DANIEL": {"zone": "bed_main", "posture": "seated"},
            }, actor_a="ELENA", a_side="south"),
        ]
        owners = ds.collect_seated_zone_owners(*_build(beats))["bed_main"]
        self.assertEqual(owners, ["ELENA", "DANIEL"])

        bed_seat = {
            "xy": (0.0, 0.321),
            "yaw_deg": 180.0,
            "lat_axis": (1.0, 0.0),
            "box": {"x_min": -0.807, "x_max": 0.807, "y_min": 0.191, "y_max": 2.210},
        }
        elena_xy = ds.resolve_shared_bench_seat_xy(owners, "ELENA", (0.0, 0.321), bed_seat=bed_seat)
        daniel_xy = ds.resolve_shared_bench_seat_xy(owners, "DANIEL", (0.0, 0.321), bed_seat=bed_seat)
        self.assertAlmostEqual(elena_xy[0], -0.325, places=3)
        self.assertAlmostEqual(elena_xy[1], 0.321, places=3)
        self.assertAlmostEqual(daniel_xy[0], 0.325, places=3)
        self.assertAlmostEqual(daniel_xy[1], 0.321, places=3)
        self.assertAlmostEqual(math.hypot(daniel_xy[0] - elena_xy[0], daniel_xy[1] - elena_xy[1]), 0.65, places=3)

    def test_walk_path_routes_around_seated_actor_legs_on_bed_edge(self):
        bed_box = {
            "name": "Queen_Bed",
            "kind": "chair",
            "x_min": -0.807,
            "x_max": 0.807,
            "y_min": 0.191,
            "y_max": 2.210,
        }
        daniel_box = ds.build_actor_obstacle_box("DANIEL", (0.325, 0.321), posture="sitting", yaw_deg=180.0)
        path = ds.plan_walk_path(
            (-0.325, -0.13),
            (1.20, 0.95),
            [bed_box, daniel_box],
            (-2.08, 2.08, -2.08, 2.08),
        )
        for i in range(21):
            px, py = ds.sample_path(path, i / 20.0)[0]
            self.assertGreaterEqual(math.hypot(px - 0.325, py - 0.321), 0.55)
            self.assertGreaterEqual(math.hypot(px - 0.325, py - (-0.05)), 0.35)


if __name__ == "__main__":
    unittest.main()
