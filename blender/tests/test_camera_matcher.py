import sys
import os
import unittest

# Add parent directory to path to locate camera_matcher
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from camera_matcher import (
    get_simplified_angle,
    get_simplified_height,
    get_use_for_score,
    parse_camera_subject,
    match_camera
)

class TestCameraMatcher(unittest.TestCase):
    def test_angle_simplification(self):
        self.assertEqual(get_simplified_angle("3q_frontal_left"), "3q")
        self.assertEqual(get_simplified_angle("profile_right"), "profile")
        self.assertEqual(get_simplified_angle("frontal_view"), "frontal")
        self.assertEqual(get_simplified_angle("ots_over_shoulder"), "ots")

    def test_height_simplification(self):
        self.assertEqual(get_simplified_height("high_angle"), "high")
        self.assertEqual(get_simplified_height("low_angle"), "low")
        self.assertEqual(get_simplified_height("eye_level"), "eye_level")

    def test_use_for_score(self):
        self.assertEqual(get_use_for_score(["dialogue_exchange", "reaction"], "mcu"), 0.8)
        self.assertEqual(get_use_for_score(["establishing"], "ws"), 0.8)
        # Direct match: shot type is in the tags list
        self.assertEqual(get_use_for_score(["mcu"], "mcu"), 1.0)
        # Non-matching
        self.assertEqual(get_use_for_score(["establishing"], "mcu"), 0.0)

    def test_parse_camera_subject(self):
        slots = {
            "ACTOR_LAWYER": "SARAH",
            "ACTOR_WITNESS": "JOHN",
            "ACTOR_A": "LEO",
            "ACTOR_B": "SARAH"
        }
        self.assertEqual(parse_camera_subject("CAM_witness_single", slots), "JOHN")
        self.assertEqual(parse_camera_subject("CAM_lawyer_single", slots), "SARAH")
        
        # OTS and behind checks
        self.assertEqual(parse_camera_subject("CAM_beat_03_at_counter_ots_a_over_b", slots), "LEO")
        self.assertEqual(parse_camera_subject("CAM_beat_03_at_counter_ots_b_over_a", slots), "SARAH")
        self.assertEqual(parse_camera_subject("CAM_beat_03_at_counter_behind_a", slots), "LEO")
        self.assertEqual(parse_camera_subject("CAM_beat_03_at_counter_behind_b", slots), "SARAH")

    def test_match_camera_selection(self):
        slots = {
            "ACTOR_A": "SARAH",
            "ACTOR_B": "JOHN"
        }
        cameras = [
            {"name": "CAM_a_mcu_clean", "type": "MCU", "use_for": ["isolation"]},
            {"name": "CAM_b_mcu_clean", "type": "MCU", "use_for": ["isolation"]},
            {"name": "CAM_master", "type": "WS", "use_for": ["establishing"]}
        ]
        
        # Test 1: Match MCU for SARAH (ACTOR_A)
        intent = {
            "shot_type": "MCU",
            "subject": "SARAH",
            "angle": "frontal",
            "height": "eye_level"
        }
        matched = match_camera(intent, cameras, slots)
        self.assertEqual(matched["name"], "CAM_a_mcu_clean")

        # Test 2: Match Wide Shot
        intent_ws = {
            "shot_type": "WS",
            "subject": None,
            "angle": "frontal",
            "height": "eye_level"
        }
        matched_ws = match_camera(intent_ws, cameras, slots)
        self.assertEqual(matched_ws["name"], "CAM_master")

        # Test 3: Fallback match between MS intent and MCU camera with profile angle
        intent_ms_profile = {
            "shot_type": "MS",
            "subject": "SARAH",
            "angle": "profile_right",
            "height": "eye_level"
        }
        cameras_with_profile = [
            {"name": "CAM_two_shot", "type": "MS", "use_for": ["dialogue_exchange"]},
            {"name": "CAM_a_profile", "type": "MCU", "use_for": ["profile"]}
        ]
        matched_ms_profile = match_camera(intent_ms_profile, cameras_with_profile, slots)
        self.assertEqual(matched_ms_profile["name"], "CAM_a_profile")

if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
