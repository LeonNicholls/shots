import sys
import os
import unittest
import bpy
from mathutils import Vector

# Add parent directory to path to locate beat_resolver and other modules
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from beat_schema import Beat, BeatActorState, ResolvedBeatActor
from beat_resolver import resolve_beat, apply_beat, displace_background_extras

def set_visibility(obj, hide_viewport, hide_render, hidden_states=None):
    if not obj: return
    if hidden_states is not None:
        hidden_states.append({
            "obj": obj,
            "hide_viewport": obj.hide_viewport,
            "hide_render": obj.hide_render
        })
    obj.hide_viewport = hide_viewport
    obj.hide_render = hide_render

class TestBeatResolver(unittest.TestCase):
    def setUp(self):
        # Clear existing objects in the scene
        for obj in list(bpy.context.scene.collection.objects):
            bpy.context.scene.collection.objects.unlink(obj)
            bpy.data.objects.remove(obj)

    def test_beat_resolver_flow(self):
        # 1. Create a mock standing set root empty
        set_root = bpy.data.objects.new("courtroom_main", None)
        bpy.context.scene.collection.objects.link(set_root)

        # 2. Create an action zone empty as a child of set_root
        zone_empty = bpy.data.objects.new("courtroom_main__lectern_zone", None)
        zone_empty["snap_name"] = "lectern_zone"
        zone_empty["facing_deg"] = 180.0
        zone_empty.location = (1.5, 2.5, 0.0)
        zone_empty.parent = set_root
        bpy.context.scene.collection.objects.link(zone_empty)

        # 3. Create posture variant objects for an actor
        # Let's say slot ACTOR_LAWYER is bound to character SARAH
        # Seated variant is SARAH
        obj_seated = bpy.data.objects.new("SARAH", None)
        obj_seated.location = (-1.0, 0.0, 0.5)
        bpy.context.scene.collection.objects.link(obj_seated)

        # Standing variant is SARAH__standing
        obj_standing = bpy.data.objects.new("SARAH__standing", None)
        obj_standing.location = (-1.0, 0.0, 0.0)
        obj_standing.hide_render = True
        obj_standing.hide_viewport = True
        bpy.context.scene.collection.objects.link(obj_standing)

        # 4. Create a background extra within collision radius (e.g. at (1.6, 2.6, 0.0) — distance ~0.14m from zone)
        bg_extra = bpy.data.objects.new("BG_EXTRA_test", None)
        bg_extra.location = (1.6, 2.6, 0.0)
        bg_extra.hide_render = False
        bg_extra.hide_viewport = False
        bpy.context.scene.collection.objects.link(bg_extra)

        bpy.context.view_layer.update()

        # 5. Define data structures matching binding context
        shot = {
            "shot_id": "shot_01",
            "beat": "beat_01_lectern"
        }

        beats = [
            {
                "beat_id": "beat_01_lectern",
                "description": "Sarah stands at the lectern",
                "actors": [
                    {
                        "id": "SARAH",
                        "zone": "lectern_zone",
                        "posture": "standing",
                        "face": "room.center"
                    }
                ]
            }
        ]

        posture_variants_meta = {
            "ACTOR_LAWYER": {
                "seated_at_table": {
                    "object_name": "ACTOR_LAWYER"
                },
                "standing": {
                    "object_name": "ACTOR_LAWYER__standing"
                }
            }
        }

        slot_to_obj_name = {
            "ACTOR_LAWYER": "SARAH"
        }

        slot_to_character = {
            "ACTOR_LAWYER": "SARAH"
        }

        # 6. Resolve the beat
        resolved_actors = resolve_beat(shot, beats, set_root)
        self.assertIsNotNone(resolved_actors)
        self.assertEqual(len(resolved_actors), 1)
        self.assertEqual(resolved_actors[0].actor_id, "SARAH")
        self.assertEqual(resolved_actors[0].position, Vector((1.5, 2.5, 0.0)))
        self.assertEqual(resolved_actors[0].yaw_deg, 180.0)

        # 7. Apply the beat
        hidden_states = []
        transform_states = []
        active_actor_objects = apply_beat(
            resolved_actors,
            posture_variants_meta,
            slot_to_obj_name,
            slot_to_character,
            set_root,
            hidden_states,
            transform_states,
            set_visibility
        )

        self.assertIn("SARAH", active_actor_objects)
        self.assertEqual(active_actor_objects["SARAH"], obj_standing)

        # Verify that the active variant (standing) was shown and moved to the zone
        self.assertFalse(obj_standing.hide_render)
        self.assertFalse(obj_standing.hide_viewport)
        self.assertEqual(obj_standing.location, Vector((1.5, 2.5, 0.0)))

        # Verify that the inactive variant (seated) was hidden
        self.assertTrue(obj_seated.hide_render)
        self.assertTrue(obj_seated.hide_viewport)

        # 8. Run background extra displacement
        displace_background_extras(resolved_actors, hidden_states, set_visibility)

        # Verify that the colliding background extra was hidden
        self.assertTrue(bg_extra.hide_render)
        self.assertTrue(bg_extra.hide_viewport)

    def test_inactive_actors_hidden(self):
        # 1. Setup mock set root
        set_root = bpy.data.objects.new("courtroom_main", None)
        bpy.context.scene.collection.objects.link(set_root)

        # 2. Setup characters in scene
        # Active actor: LEO (ACTOR_A)
        # Inactive actor: SARAH (ACTOR_B)
        obj_leo = bpy.data.objects.new("LEO", None)
        obj_leo.hide_render = False
        obj_leo.hide_viewport = False
        bpy.context.scene.collection.objects.link(obj_leo)

        obj_sarah = bpy.data.objects.new("SARAH", None)
        obj_sarah.hide_render = False
        obj_sarah.hide_viewport = False
        bpy.context.scene.collection.objects.link(obj_sarah)

        obj_sarah_standing = bpy.data.objects.new("SARAH__standing", None)
        obj_sarah_standing.hide_render = False
        obj_sarah_standing.hide_viewport = False
        bpy.context.scene.collection.objects.link(obj_sarah_standing)

        bpy.context.view_layer.update()

        # Beat only has LEO
        resolved_actors = [
            ResolvedBeatActor(
                actor_id="LEO",
                posture="standing",
                position=Vector((0.0, 0.0, 0.0)),
                yaw_deg=0.0,
                face=None,
                beat_id="beat_01",
                zone="some_zone"
            )
        ]

        posture_variants_meta = {
            "ACTOR_A": {
                "standing": {
                    "object_name": "ACTOR_A"
                }
            },
            "ACTOR_B": {
                "seated": {
                    "object_name": "ACTOR_B"
                },
                "standing": {
                    "object_name": "ACTOR_B__standing"
                }
            }
        }

        slot_to_obj_name = {
            "ACTOR_A": "LEO",
            "ACTOR_B": "SARAH"
        }

        slot_to_character = {
            "ACTOR_A": "LEO",
            "ACTOR_B": "SARAH"
        }

        hidden_states = []
        transform_states = []
        apply_beat(
            resolved_actors,
            posture_variants_meta,
            slot_to_obj_name,
            slot_to_character,
            set_root,
            hidden_states,
            transform_states,
            set_visibility
        )

        # LEO is active: should not be hidden
        self.assertFalse(obj_leo.hide_render)
        self.assertFalse(obj_leo.hide_viewport)

        # SARAH is inactive: both her base and standing posture variant should be hidden
        self.assertTrue(obj_sarah.hide_render)
        self.assertTrue(obj_sarah.hide_viewport)
        self.assertTrue(obj_sarah_standing.hide_render)
        self.assertTrue(obj_sarah_standing.hide_viewport)

if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
