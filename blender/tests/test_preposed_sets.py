import sys
import os
import unittest
import json
import tempfile
from mathutils import Vector

# Add parent directory to path to locate beat_schema
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from beat_schema import Beat, BeatActorState, ResolvedBeatActor, _load_set_catalog_entry

class TestPreposedSets(unittest.TestCase):
    def setUp(self):
        # Create a temporary standing sets catalog JSON file
        self.temp_dir = tempfile.TemporaryDirectory()
        self.catalog_path = os.path.join(self.temp_dir.name, "standing_sets_catalog.json")
        
        # Build mock catalog data with a preposed set
        self.catalog_data = {
            "sets": {
                "mock_preposed_set": {
                    "set_id": "mock_preposed_set",
                    "set_type": "preposed",
                    "description": "Mock preposed mannequin set for testing",
                    "dimensions_m": [5.0, 5.0, 3.0],
                    "wall_features": {},
                    "lighting_style": "Cinematic",
                    "preposed_actors": {
                        "ACTOR_A": {
                            "role_hint": "patient",
                            "positions": {
                                "in_bed": {
                                    "label": "Lying down in bed",
                                    "location": [1.0, 2.0, 0.5],
                                    "yaw_deg": 90.0,
                                    "posture": "lying_propped",
                                    "is_default": True
                                }
                            }
                        },
                        "ACTOR_B": {
                            "role_hint": "visitor",
                            "positions": {
                                "doorway": {
                                    "label": "Standing at doorway",
                                    "location": [-2.0, 0.0, 0.0],
                                    "yaw_deg": 180.0,
                                    "posture": "standing"
                                },
                                "bedside": {
                                    "label": "Standing by the bedside",
                                    "location": [0.5, 1.8, 0.0],
                                    "yaw_deg": 0.0,
                                    "posture": "standing"
                                }
                            }
                        }
                    }
                }
            }
        }
        
        with open(self.catalog_path, "w") as f:
            json.dump(self.catalog_data, f)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_load_set_catalog_entry(self):
        entry = _load_set_catalog_entry(self.catalog_path, "mock_preposed_set")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["set_type"], "preposed")
        self.assertIn("preposed_actors", entry)

    def test_resolve_positions_preposed_exact(self):
        beat = Beat(
            beat_id="beat_1",
            description="Ben enters, Arthur is in bed",
            actors=[
                BeatActorState(actor_id="ARTHUR", zone="in_bed"),
                BeatActorState(actor_id="BEN", zone="doorway")
            ]
        )
        
        binding = {
            "standing_set_id": "mock_preposed_set",
            "slots": {
                "ACTOR_A": {"character_id": "ARTHUR"},
                "ACTOR_B": {"character_id": "BEN"}
            }
        }
        
        resolved = beat.resolve_positions(None, binding=binding, catalog_path=self.catalog_path)
        self.assertEqual(len(resolved), 2)
        
        # Arthur: slot ACTOR_A
        arthur_res = next(r for r in resolved if r.actor_id == "ARTHUR")
        self.assertEqual(arthur_res.position, Vector((1.0, 2.0, 0.5)))
        self.assertEqual(arthur_res.yaw_deg, 90.0)
        self.assertEqual(arthur_res.posture, "lying_propped")
        
        # Ben: slot ACTOR_B
        ben_res = next(r for r in resolved if r.actor_id == "BEN")
        self.assertEqual(ben_res.position, Vector((-2.0, 0.0, 0.0)))
        self.assertEqual(ben_res.yaw_deg, 180.0)
        self.assertEqual(ben_res.posture, "standing")

    def test_resolve_positions_preposed_case_insensitive_and_prefix(self):
        beat = Beat(
            beat_id="beat_1",
            description="Ben enters, Arthur is in bed",
            actors=[
                BeatActorState(actor_id="ARTHUR", zone="room.IN_BED"),
                BeatActorState(actor_id="BEN", zone="doorway_zone")
            ]
        )
        
        binding = {
            "standing_set_id": "mock_preposed_set",
            "slots": {
                "ACTOR_A": {"character_id": "ARTHUR"},
                "ACTOR_B": {"character_id": "BEN"}
            }
        }
        
        resolved = beat.resolve_positions(None, binding=binding, catalog_path=self.catalog_path)
        self.assertEqual(len(resolved), 2)
        
        # Arthur: slot ACTOR_A (matched room.IN_BED -> in_bed case-insensitively)
        arthur_res = next(r for r in resolved if r.actor_id == "ARTHUR")
        self.assertEqual(arthur_res.position, Vector((1.0, 2.0, 0.5)))
        
        # Ben: slot ACTOR_B (matched doorway_zone -> doorway suffix-stripped)
        ben_res = next(r for r in resolved if r.actor_id == "BEN")
        self.assertEqual(ben_res.position, Vector((-2.0, 0.0, 0.0)))

    def test_resolve_positions_preposed_fallback_default(self):
        beat = Beat(
            beat_id="beat_1",
            description="Arthur is somewhere, Ben is at bedside",
            actors=[
                # Arthur zone is empty/invalid, should fallback to default (in_bed)
                BeatActorState(actor_id="ARTHUR", zone=""),
                BeatActorState(actor_id="BEN", zone="bedside")
            ]
        )
        
        binding = {
            "standing_set_id": "mock_preposed_set",
            "slots": {
                "ACTOR_A": {"character_id": "ARTHUR"},
                "ACTOR_B": {"character_id": "BEN"}
            }
        }
        
        resolved = beat.resolve_positions(None, binding=binding, catalog_path=self.catalog_path)
        self.assertEqual(len(resolved), 2)
        
        arthur_res = next(r for r in resolved if r.actor_id == "ARTHUR")
        self.assertEqual(arthur_res.position, Vector((1.0, 2.0, 0.5))) # Default position
        
        ben_res = next(r for r in resolved if r.actor_id == "BEN")
        self.assertEqual(ben_res.position, Vector((0.5, 1.8, 0.0))) # Bedside position

if __name__ == "__main__":
    unittest.main()
