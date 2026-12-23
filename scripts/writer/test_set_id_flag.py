"""Unit tests for --set-id CLI parameter and constraint enforcement in scripts/writer/main.py."""

import unittest
import os
import sys

WRITER_DIR = os.path.dirname(os.path.abspath(__file__))
if WRITER_DIR not in sys.path:
    sys.path.insert(0, WRITER_DIR)

import argparse
from main import validate_and_format_set_constraint, build_parser


class TestSetIdFlag(unittest.TestCase):
    """Verifies that --set-id enforces location selection, validates against the catalog, and formats prompt constraints."""

    def setUp(self):
        self.mock_catalog = {
            "fbi_listening_post": {
                "set_id": "fbi_listening_post",
                "summary": "Subterranean covert FBI listening post equipped with surveillance audio monitors.",
                "dimensions_m": [6.0, 7.0, 3.0],
                "action_zones": [
                    {"name": "console_desk_zone", "archetype_tags": ["single_seated"]},
                    {"name": "vault_door_zone", "archetype_tags": ["single_standing"]},
                    {"name": "corkboard_zone", "archetype_tags": ["single_standing"]}
                ]
            },
            "interrogation_room": {
                "set_id": "interrogation_room",
                "summary": "Bare institutional interrogation box.",
                "dimensions_m": [4.0, 5.0, 2.8],
                "action_zones": [
                    {"name": "table_zone", "archetype_tags": ["two_shot_seated"]}
                ]
            }
        }

    def test_parser_set_id_argument(self):
        parser = build_parser()
        args = parser.parse_args(["--genre", "open_line", "--set-id", "fbi_listening_post"])
        self.assertEqual(args.set_id, "fbi_listening_post")
        self.assertEqual(args.genre, "open_line")

    def test_parser_set_id_default_none(self):
        parser = build_parser()
        args = parser.parse_args(["--genre", "open_line"])
        self.assertIsNone(args.set_id)

    def test_valid_set_id_builds_constraint(self):
        prompt, matches = validate_and_format_set_constraint("fbi_listening_post", self.mock_catalog)
        self.assertEqual(matches, [])
        self.assertIn("[MANDATORY LOCATION CONSTRAINT]", prompt)
        self.assertIn("fbi_listening_post", prompt)
        self.assertIn("console_desk_zone", prompt)
        self.assertIn("6.0x7.0x3.0m", prompt)
        self.assertIn("setting.exists_in_catalog = true", prompt)

    def test_invalid_set_id_returns_close_matches(self):
        prompt, matches = validate_and_format_set_constraint("fbi_listening_pos", self.mock_catalog)
        self.assertEqual(prompt, "")
        self.assertIn("fbi_listening_post", matches)

    def test_unknown_set_id_empty_matches(self):
        prompt, matches = validate_and_format_set_constraint("space_capsule_pod_99", self.mock_catalog)
        self.assertEqual(prompt, "")
        self.assertEqual(matches, [])

    def test_set_constraint_prioritizes_semantic_zones_over_rig_and_camera_anchors(self):
        noisy_catalog = {
            "fbi_listening_post": {
                "set_id": "fbi_listening_post",
                "summary": "Subterranean covert listening post.",
                "dimensions_m": [6.0, 7.0, 3.0],
                "wall_features": {"north": "vault door", "south": "baffles", "east": "racks", "west": "corkboard"},
                "action_zones": [
                    {"name": "Acoustic_Baffle_South_Anchor_zone", "archetype_tags": ["standing_actor"]},
                    {"name": "Acoustic_Baffle_West_Anchor_zone", "archetype_tags": ["standing_actor"]},
                    {"name": "ACTOR_A_office_desk_2p_zone", "archetype_tags": ["single_seated", "face_to_face_OTS_2P"]},
                    {"name": "ACTOR_B_office_desk_2p_zone", "archetype_tags": ["single_seated", "face_to_face_OTS_2P"]},
                    {"name": "anchor_cam_CAM_master_diagonal_zone", "archetype_tags": ["standing_actor"]},
                    {"name": "anchor_target_CAM_master_wide_zone", "archetype_tags": ["standing_actor"]},
                    {"name": "at_window_zone", "archetype_tags": ["single_standing"]},
                    {"name": "Troffer_Overhead_East_Anchor_zone", "archetype_tags": ["standing_actor"]},
                    {"name": "console_desk_zone", "archetype_tags": ["single_seated"]},
                    {"name": "corkboard_zone", "archetype_tags": ["single_standing"]},
                    {"name": "vault_door_zone", "archetype_tags": ["single_standing"]},
                    {"name": "visitor_chair_w_zone", "archetype_tags": ["single_seated"]},
                ],
            }
        }
        prompt, _ = validate_and_format_set_constraint("fbi_listening_post", noisy_catalog)
        self.assertIn("console_desk_zone", prompt)
        self.assertIn("corkboard_zone", prompt)
        self.assertIn("vault_door_zone", prompt)
        self.assertIn("visitor_chair_w_zone", prompt)
        self.assertNotIn("anchor_cam_CAM_master_diagonal_zone", prompt)
        self.assertNotIn("Troffer_Overhead_East_Anchor_zone", prompt)
        self.assertNotIn("Acoustic_Baffle_South_Anchor_zone", prompt)
        self.assertNotIn("at_window_zone", prompt)


if __name__ == "__main__":
    unittest.main()
