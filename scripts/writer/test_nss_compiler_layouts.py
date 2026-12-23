"""Unit tests for location layout-aware zone facing resolution in nss_compiler.py."""

import unittest
import os
import sys

WRITER_DIR = os.path.dirname(os.path.abspath(__file__))
if WRITER_DIR not in sys.path:
    sys.path.insert(0, WRITER_DIR)

from nss_compiler import resolve_zone_facing


class TestNSSCompilerLayouts(unittest.TestCase):
    """Verifies that resolve_zone_facing derives realistic cardinal facings matching location blueprints."""

    def test_executive_and_captain_office_facings(self):
        # In an office with entrance door on south:
        # Captain/Host at desk must face south (toward door and visitors)
        self.assertEqual(
            resolve_zone_facing("captain_at_desk_zone", "seated", set_id="police_captain_office"),
            "south"
        )
        self.assertEqual(
            resolve_zone_facing("host_at_desk_zone", "seated", set_id="executive_office"),
            "south"
        )

        # Visitor chairs must face north (toward host and desk), NOT east/west on the flanks
        self.assertEqual(
            resolve_zone_facing("visitor_chair_w_zone", "seated", set_id="police_captain_office"),
            "north"
        )
        self.assertEqual(
            resolve_zone_facing("visitor_chair_e_zone", "seated", set_id="police_captain_office"),
            "north"
        )
        self.assertEqual(
            resolve_zone_facing("before_desk_standing_zone", "standing", set_id="police_captain_office"),
            "north"
        )

        # Entrance door faces into the room (north)
        self.assertEqual(
            resolve_zone_facing("door_threshold_zone", "standing", set_id="police_captain_office"),
            "north"
        )

    def test_dining_room_facings(self):
        # In a dining room:
        # Head faces south, foot faces north
        self.assertEqual(
            resolve_zone_facing("head_seat_zone", "seated", set_id="house_dining_room"),
            "south"
        )
        self.assertEqual(
            resolve_zone_facing("foot_seat_zone", "seated", set_id="house_dining_room"),
            "north"
        )
        # Long-edge chairs face across the table (west faces east, east faces west)
        self.assertEqual(
            resolve_zone_facing("table_seat_w_zone", "seated", set_id="house_dining_room"),
            "east"
        )
        self.assertEqual(
            resolve_zone_facing("table_seat_e_zone", "seated", set_id="house_dining_room"),
            "west"
        )

    def test_interrogation_room_facings(self):
        # In an interrogation room:
        # Suspect faces north (toward observation mirror)
        self.assertEqual(
            resolve_zone_facing("suspect_seat_zone", "seated", set_id="police_interrogation_room"),
            "north"
        )
        # Interrogator faces south (toward suspect, back to mirror)
        self.assertEqual(
            resolve_zone_facing("interrogator_seat_zone", "seated", set_id="police_interrogation_room"),
            "south"
        )

    def test_auto_normalization_of_flawed_explicit_facings(self):
        # If an LLM hallucinated 'north' for captain_at_desk_zone in an office,
        # it should be normalized to 'south' (facing the door/visitors)
        self.assertEqual(
            resolve_zone_facing("captain_at_desk_zone", "seated", set_id="police_captain_office", explicit_facing="north"),
            "south"
        )
        # If an LLM hallucinated 'east' or 'west' for visitor chairs flanking an office desk,
        # they should be normalized to 'north' (facing host across desk)
        self.assertEqual(
            resolve_zone_facing("visitor_chair_w_zone", "seated", set_id="police_captain_office", explicit_facing="east"),
            "north"
        )
        self.assertEqual(
            resolve_zone_facing("visitor_chair_e_zone", "seated", set_id="police_captain_office", explicit_facing="west"),
            "north"
        )

    def test_face_to_face_archetype_actor_pairs_oppose_each_other(self):
        # Regression (Dead Tape on Trunk 14): ACTOR_A and ACTOR_B on office_desk_2p previously both faced north
        actor_a = {
            "name": "ACTOR_A_office_desk_2p_zone",
            "archetype_tags": ["single_seated", "two_shot_seated", "at_desk", "face_to_face_OTS_2P"],
        }
        actor_b = {
            "name": "ACTOR_B_office_desk_2p_zone",
            "archetype_tags": ["single_seated", "two_shot_seated", "at_desk", "face_to_face_OTS_2P"],
        }
        self.assertEqual(resolve_zone_facing(actor_a, "seated", set_id="fbi_listening_post"), "south")
        self.assertEqual(resolve_zone_facing(actor_b, "seated", set_id="fbi_listening_post"), "north")

        # Console desk operator opposes visitor chairs across the desk
        self.assertEqual(resolve_zone_facing("console_desk_zone", "seated", set_id="fbi_listening_post"), "south")
        self.assertEqual(resolve_zone_facing("visitor_chair_w_zone", "seated", set_id="fbi_listening_post"), "north")

        # Side-by-side couch/bench archetypes remain co-directional
        self.assertEqual(resolve_zone_facing("ACTOR_A_couch_2p_zone", "seated", set_id="apartment_loft"), "north")
        self.assertEqual(resolve_zone_facing("ACTOR_B_couch_2p_zone", "seated", set_id="apartment_loft"), "north")

    def test_bedroom_bed_main_faces_south_away_from_headboard(self):
        self.assertEqual(
            resolve_zone_facing("bed_main", "seated", set_id="suburban_primary_bedroom"),
            "south",
        )
        self.assertEqual(
            resolve_zone_facing("bed_main", "seated", set_id="suburban_primary_bedroom", explicit_facing="north"),
            "south",
        )

    def test_orbital_capsule_and_wall_fixture_facings(self):
        for zid, posture in [
            ("instrument_panel_zone", "standing"),
            ("viewport_observation_zone", "standing"),
            ("surface_desk_zone", "standing"),
            ("pilot_couch_zone", "seated"),
            ("co_pilot_couch_zone", "seated"),
        ]:
            self.assertEqual(
                resolve_zone_facing(zid, posture, set_id="orbital_space_capsule"),
                "north",
            )
            self.assertEqual(
                resolve_zone_facing(zid, posture, set_id="orbital_space_capsule", explicit_facing="south" if posture == "standing" else "north"),
                "north",
            )

        custom_walls = {
            "north": "Wide panoramic radar console",
            "south": "Steel entrance door",
            "east": "Plain metal bulkhead",
            "west": "Plain metal bulkhead",
        }
        self.assertEqual(
            resolve_zone_facing("radar_console_zone", "standing", set_id="sub_control_deck", walls=custom_walls),
            "north",
        )
        self.assertEqual(
            resolve_zone_facing("radar_console_zone", "standing", set_id="sub_control_deck", explicit_facing="south", walls=custom_walls),
            "north",
        )
        self.assertEqual(
            resolve_zone_facing("door_threshold_zone", "standing", set_id="sub_control_deck", explicit_facing="north", walls=custom_walls),
            "north",
        )


if __name__ == "__main__":
    unittest.main()

