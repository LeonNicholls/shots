import sys
import os
import unittest
from mathutils import Vector

# Add parent directory to path to locate beat_schema
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from beat_schema import Beat, BeatActorState, ResolvedBeatActor

class MockObject:
    def __init__(self, name, translation, snap_name=None, facing_deg=0.0):
        self.name = name
        class MatrixWorld:
            def __init__(self, trans):
                self.translation = Vector(trans)
        self.matrix_world = MatrixWorld(translation)
        self.properties = {}
        if snap_name:
            self.properties["snap_name"] = snap_name
        self.properties["facing_deg"] = facing_deg
        self.children_recursive = []

    def get(self, prop_name, default=None):
        return self.properties.get(prop_name, default)

class TestBeatSchema(unittest.TestCase):
    def test_actor_state_parsing(self):
        d = {
            "id": "SARAH",
            "zone": "door_entry_zone",
            "posture": "standing",
            "face": "clerk_at_counter_zone"
        }
        state = BeatActorState.from_dict(d)
        self.assertEqual(state.actor_id, "SARAH")
        self.assertEqual(state.zone, "door_entry_zone")
        self.assertEqual(state.posture, "standing")
        self.assertEqual(state.face, "clerk_at_counter_zone")
        self.assertIsNone(state.position_xyz)

    def test_beat_parsing(self):
        d = {
            "beat_id": "beat_01",
            "description": "Sarah enters the store",
            "actors": [
                {
                    "id": "SARAH",
                    "zone": "door_entry_zone",
                    "posture": "standing",
                    "face": "clerk_at_counter_zone"
                }
            ]
        }
        beat = Beat.from_dict(d)
        self.assertEqual(beat.beat_id, "beat_01")
        self.assertEqual(beat.description, "Sarah enters the store")
        self.assertEqual(len(beat.actors), 1)
        self.assertEqual(beat.actors[0].actor_id, "SARAH")

    def test_resolve_positions_explicit(self):
        beat = Beat(
            beat_id="beat_01",
            description="Sarah",
            actors=[
                BeatActorState(
                    actor_id="SARAH",
                    position_xyz=[1.0, 2.0, 3.0]
                )
            ]
        )
        resolved = beat.resolve_positions(None)
        self.assertEqual(len(resolved), 1)
        self.assertEqual(resolved[0].actor_id, "SARAH")
        self.assertEqual(resolved[0].position, Vector((1.0, 2.0, 3.0)))
        self.assertEqual(resolved[0].yaw_deg, 0.0)

    def test_resolve_positions_zone(self):
        # Setup mock set root and zone empty
        mock_root = MockObject("set_root", (0, 0, 0))
        mock_zone = MockObject("convenience_store__door_entry_zone", (3.0, -3.5, 0.0), snap_name="door_entry_zone", facing_deg=45.0)
        mock_root.children_recursive.append(mock_zone)

        beat = Beat(
            beat_id="beat_01",
            description="Sarah",
            actors=[
                BeatActorState(
                    actor_id="SARAH",
                    zone="door_entry_zone"
                )
            ]
        )
        resolved = beat.resolve_positions(mock_root)
        self.assertEqual(len(resolved), 1)
        self.assertEqual(resolved[0].actor_id, "SARAH")
        self.assertEqual(resolved[0].position, Vector((3.0, -3.5, 0.0)))
        self.assertEqual(resolved[0].yaw_deg, 45.0)

    def test_resolve_positions_fallback_hero_prop(self):
        from unittest.mock import patch, MagicMock
        # Setup mock set root (no zone matching 'rusted_forklift_zone')
        mock_root = MockObject("set_root", (0, 0, 0))
        mock_prop = MockObject("PROP_HERO_PROP_1", (1.0, 2.0, 0.0))
        
        mock_bpy = MagicMock()
        mock_bpy.data.objects.get.return_value = mock_prop
        
        with patch("beat_schema.bpy", mock_bpy):
            beat = Beat(
                beat_id="beat_01",
                description="Arthur stands next to the forklift",
                actors=[
                    BeatActorState(
                        actor_id="ARTHUR",
                        zone="rusted_forklift_zone"
                    )
                ]
            )
            binding = {
                "slots": {
                    "HERO_PROP_1": {
                        "asset": "rusted_forklift"
                    }
                }
            }
            slot_to_obj_name = {
                "HERO_PROP_1": "PROP_HERO_PROP_1"
            }
            resolved = beat.resolve_positions(mock_root, binding=binding, slot_to_obj_name=slot_to_obj_name)
            
            self.assertEqual(len(resolved), 1)
            self.assertEqual(resolved[0].actor_id, "ARTHUR")
            self.assertEqual(resolved[0].position, Vector((1.0, 1.4, 0.0)))

    def test_resolve_positions_deconfliction(self):
        mock_root = MockObject("set_root", (0, 0, 0))
        mock_zone = MockObject("convenience_store__center_floor", (-1.5, -2.0, 0.0), snap_name="center_floor", facing_deg=0.0)
        mock_root.children_recursive.append(mock_zone)

        beat = Beat(
            beat_id="beat_01",
            description="Both actors at the center floor",
            actors=[
                BeatActorState(
                    actor_id="ARTHUR",
                    zone="center_floor"
                ),
                BeatActorState(
                    actor_id="BEN",
                    zone="center_floor"
                )
            ]
        )
        resolved = beat.resolve_positions(mock_root)
        self.assertEqual(len(resolved), 2)
        # ARTHUR should be offset to the left (-0.3 along X since facing is 0, so right vector is (1,0))
        self.assertAlmostEqual(resolved[0].position.x, -1.8)
        self.assertAlmostEqual(resolved[0].position.y, -2.0)
        # BEN should be offset to the right (+0.3 along X)
        self.assertAlmostEqual(resolved[1].position.x, -1.2)
        self.assertAlmostEqual(resolved[1].position.y, -2.0)

    def test_resolve_positions_zone_assignments_fallback(self):
        mock_root = MockObject("set_root", (0, 0, 0))
        mock_zone = MockObject("character_1_zone", (5.0, -5.0, 0.0), snap_name="character_1_zone", facing_deg=90.0)
        mock_root.children_recursive.append(mock_zone)

        beat = Beat(
            beat_id="beat_01",
            description="Leo in the ballroom",
            actors=[
                BeatActorState(
                    actor_id="LEO",
                    zone="center_ballroom_zone"
                )
            ]
        )
        binding = {
            "slots": {
                "ACTOR_A": {
                    "character_id": "LEO"
                }
            },
            "zone_assignments": {
                "ACTOR_A": "character_1_zone"
            }
        }
        resolved = beat.resolve_positions(mock_root, binding=binding)
        self.assertEqual(len(resolved), 1)
        self.assertEqual(resolved[0].actor_id, "LEO")
        self.assertEqual(resolved[0].position, Vector((5.0, -5.0, 0.0)))
        self.assertEqual(resolved[0].yaw_deg, 90.0)

    def test_resolve_positions_no_zone_assigned_fallback(self):
        mock_root = MockObject("set_root", (0, 0, 0))
        mock_zone = MockObject("character_1_zone", (5.0, -5.0, 0.0), snap_name="character_1_zone", facing_deg=90.0)
        mock_root.children_recursive.append(mock_zone)

        beat = Beat(
            beat_id="beat_01",
            description="Leo in the ballroom",
            actors=[
                BeatActorState(
                    actor_id="LEO",
                    zone=""
                )
            ]
        )
        binding = {
            "slots": {
                "ACTOR_A": {
                    "character_id": "LEO"
                }
            },
            "zone_assignments": {
                "ACTOR_A": "character_1_zone"
            }
        }
        resolved = beat.resolve_positions(mock_root, binding=binding)
        self.assertEqual(len(resolved), 1)
        self.assertEqual(resolved[0].actor_id, "LEO")
        self.assertEqual(resolved[0].position, Vector((5.0, -5.0, 0.0)))
        self.assertEqual(resolved[0].yaw_deg, 90.0)

if __name__ == "__main__":
    # Filter out Blender specific command line options for unittest
    unittest.main(argv=[sys.argv[0]])

