"""Unit tests for location_layouts.py blueprint resolution, prompt formatting, and set_spec normalization."""

import unittest
import os
import sys

GENERATOR_DIR = os.path.dirname(os.path.abspath(__file__))
if GENERATOR_DIR not in sys.path:
    sys.path.insert(0, GENERATOR_DIR)

from location_layouts import (
    load_location_layouts,
    resolve_location_layout,
    format_layout_instructions_for_prompt,
    audit_and_normalize_set_spec
)


class TestLocationLayouts(unittest.TestCase):

    def test_load_location_layouts(self):
        layouts = load_location_layouts()
        self.assertIsInstance(layouts, dict)
        self.assertGreaterEqual(len(layouts), 10)
        self.assertIn("executive_office", layouts)
        self.assertIn("interrogation_room", layouts)
        self.assertIn("hospital_patient_room", layouts)
        self.assertIn("dining_room", layouts)

    def test_resolve_location_layout_by_id_and_alias(self):
        # By ID
        bp = resolve_location_layout("executive_office")
        self.assertIsNotNone(bp)
        self.assertEqual(bp["location_type"], "executive_office")

        # By alias
        bp_alias = resolve_location_layout("police_captain_office")
        self.assertIsNotNone(bp_alias)
        self.assertEqual(bp_alias["location_type"], "executive_office")

        # By slug
        bp_slug = resolve_location_layout("", slug="INT. POLICE INTERROGATION ROOM - NIGHT")
        self.assertIsNotNone(bp_slug)
        self.assertEqual(bp_slug["location_type"], "interrogation_room")

    def test_audit_and_normalize_office_antipatterns(self):
        flawed_spec = {
            "set_id": "police_captain_office",
            "slug": "INT. POLICE CAPTAIN'S OFFICE - NIGHT",
            "zones": [
                {
                    "id": "captain_at_desk_zone",
                    "posture": "seated",
                    "furniture": "captain at desk zone area",
                    "facing": "north"
                },
                {
                    "id": "visitor_chair_w_zone",
                    "posture": "seated",
                    "furniture": "visitor chair w zone area",
                    "facing": "east"
                },
                {
                    "id": "visitor_chair_e_zone",
                    "posture": "seated",
                    "furniture": "visitor chair e zone area",
                    "facing": "west"
                },
                {
                    "id": "before_desk_standing_zone",
                    "posture": "standing",
                    "furniture": "before desk standing zone area",
                    "facing": "south"
                },
                {
                    "id": "door_threshold_zone",
                    "posture": "standing",
                    "furniture": "door threshold zone area",
                    "facing": "north"
                }
            ]
        }

        # Normalization run
        normalized, warnings = audit_and_normalize_set_spec(flawed_spec, strict=False)
        self.assertTrue(len(warnings) > 0)

        zone_dict = {z["id"]: z for z in normalized["zones"]}
        # Captain chair normalized to South (Command Position facing entrance)
        self.assertEqual(zone_dict["captain_at_desk_zone"]["facing"], "south")
        # Visitor chairs normalized to North (facing host across desk, NOT on side flanks)
        self.assertEqual(zone_dict["visitor_chair_w_zone"]["facing"], "north")
        self.assertEqual(zone_dict["visitor_chair_e_zone"]["facing"], "north")
        # Standing before desk faces North (toward host/desk)
        self.assertEqual(zone_dict["before_desk_standing_zone"]["facing"], "north")
        # Door threshold faces into room (North)
        self.assertEqual(zone_dict["door_threshold_zone"]["facing"], "north")

    def test_strict_mode_does_not_mutate(self):
        flawed_spec = {
            "set_id": "police_captain_office",
            "zones": [
                {"id": "captain_at_desk_zone", "facing": "north", "posture": "seated"}
            ]
        }
        res, warnings = audit_and_normalize_set_spec(flawed_spec, strict=True)
        self.assertTrue(len(warnings) > 0)
        self.assertEqual(res["zones"][0]["facing"], "north")

    def test_prompt_formatting(self):
        bp = resolve_location_layout("executive_office")
        prompt_txt = format_layout_instructions_for_prompt(bp)
        self.assertIn("CANONICAL LOCATION LAYOUT", prompt_txt)
        self.assertIn("Command Position", prompt_txt)
        self.assertIn("Never place visitor chairs on side flanks", prompt_txt)

    def test_audit_and_normalize_orbital_capsule_zones(self):
        capsule_spec = {
            "set_id": "orbital_command_capsule",
            "slug": "INT. ORBITAL COMMAND CAPSULE - CONTINUOUS",
            "walls": {
                "north": "Active telemetry flight console topped by a reinforced observation porthole",
                "south": "Hermetic access hatch bulkhead",
                "east": "Curved hull with life-support racks",
                "west": "Curved hull with avionics conduits",
            },
            "zones": [
                {"id": "pilot_couch_zone", "posture": "seated", "facing": "north"},
                {"id": "co_pilot_couch_zone", "posture": "seated", "facing": "north"},
                {"id": "instrument_panel_zone", "posture": "standing", "facing": "south"},
                {"id": "viewport_observation_zone", "posture": "standing", "facing": "south"},
                {"id": "surface_desk_zone", "posture": "standing", "facing": "south"},
            ],
        }
        normalized, warnings = audit_and_normalize_set_spec(capsule_spec, strict=False)
        self.assertTrue(len(warnings) >= 3)
        by_id = {z["id"]: z["facing"] for z in normalized["zones"]}
        self.assertEqual(by_id["pilot_couch_zone"], "north")
        self.assertEqual(by_id["co_pilot_couch_zone"], "north")
        self.assertEqual(by_id["instrument_panel_zone"], "north")
        self.assertEqual(by_id["viewport_observation_zone"], "north")
        self.assertEqual(by_id["surface_desk_zone"], "north")

    def test_wall_fixture_facing_audit_for_custom_set(self):
        custom_spec = {
            "set_id": "sub_control_deck",
            "walls": {
                "north": "Wide panoramic radar console",
                "south": "Steel entrance door",
                "east": "Plain riveted steel bulkhead",
                "west": "Plain riveted steel bulkhead",
            },
            "zones": [
                {"id": "radar_console_zone", "posture": "standing", "facing": "south"},
                {"id": "door_threshold_zone", "posture": "standing", "facing": "north"},
            ],
        }
        normalized, warnings = audit_and_normalize_set_spec(custom_spec, strict=False)
        by_id = {z["id"]: z["facing"] for z in normalized["zones"]}
        self.assertEqual(by_id["radar_console_zone"], "north")
        self.assertEqual(by_id["door_threshold_zone"], "north")
        self.assertEqual(len(warnings), 1)
        self.assertIn("WALL_FIXTURE_FACING_AUDIT", warnings[0])


if __name__ == "__main__":
    unittest.main()

