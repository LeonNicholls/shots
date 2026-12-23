import unittest
import sys
import math
from unittest.mock import MagicMock, patch

# Mock bpy and mathutils
try:
    import bpy
    from mathutils import Vector, Euler
except ImportError:
    sys.modules['bpy'] = MagicMock()
    sys.modules['mathutils'] = MagicMock()
    sys.modules['bmesh'] = MagicMock()
    
    class MockVector:
        def __init__(self, v):
            if isinstance(v, (list, tuple)):
                self.x, self.y, self.z = v
            elif hasattr(v, 'x'):
                self.x, self.y, self.z = v.x, v.y, v.z
            else:
                self.x, self.y, self.z = 0.0, 0.0, 0.0
            self.length = (self.x**2 + self.y**2 + self.z**2)**0.5
        def __add__(self, other): return MockVector((self.x + other.x, self.y + other.y, self.z + other.z))
        def __sub__(self, other): return MockVector((self.x - other.x, self.y - other.y, self.z - other.z))
        def __mul__(self, scalar): return MockVector((self.x * scalar, self.y * scalar, self.z * scalar))
        def __iter__(self): return iter((self.x, self.y, self.z))
        def __getitem__(self, i): return [self.x, self.y, self.z][i]
        def copy(self): return MockVector((self.x, self.y, self.z))
        def normalized(self): 
            l = self.length
            if l == 0: return MockVector((0,0,0))
            return MockVector((self.x/l, self.y/l, self.z/l))
        def normalize(self):
            l = self.length
            if l > 0:
                self.x /= l
                self.y /= l
                self.z /= l
                self.length = 1.0
        def cross(self, other):
            return MockVector((
                self.y * other.z - self.z * other.y,
                self.z * other.x - self.x * other.z,
                self.x * other.y - self.y * other.x,
            ))
        def __truediv__(self, scalar): return MockVector((self.x / scalar, self.y / scalar, self.z / scalar))
        def __neg__(self): return MockVector((-self.x, -self.y, -self.z))
        def dot(self, other):
            return self.x*other.x + self.y*other.y + self.z*other.z
        def to_track_quat(self, track, up):
            return MagicMock()
        def rotate(self, euler):
            angle = euler.z 
            cos_a = math.cos(angle)
            sin_a = math.sin(angle)
            nx = self.x * cos_a - self.y * sin_a
            ny = self.x * sin_a + self.y * cos_a
            self.x, self.y = nx, ny

    class MockEuler:
        def __init__(self, v, order='XYZ'):
            self.x, self.y, self.z = v
        def __iter__(self):
            return iter((self.x, self.y, self.z))
    
    sys.modules['mathutils'].Vector = MockVector
    sys.modules['mathutils'].Euler = MockEuler

from blender import scene_builder_v2 as sb2

class TestCameraTargeting(unittest.TestCase):
    def setUp(self):
        self.room = {
            "size_m": [10, 10, 4],
            "wall_anchors": {"north": [], "south": [], "east": [], "west": []},
            "loc_tag": "test room"
        }
        self.entity_world_data = {
            "MARK": {
                "position": sb2.Vector((0, 0, 0)),
                "yaw": 0.0,
                "asset": "character_male"
            },
            "SARAH": {
                "position": sb2.Vector((0, 1.5, 0)),
                "yaw": 180.0, # Facing South (towards MARK)
                "asset": "character_female"
            },
            "envelope_1": {
                "position": sb2.Vector((0, 1, 0.75)),
                "yaw": 0.0,
                "asset": "prop_envelope"
            }
        }

    def test_missing_defaults_fallback(self):
        """Test that INSERT shot uses correct macro distance (0.4m)."""
        shot = {
            "shot_id": "shot_4",
            "shot_type": "INSERT",
            "subject": "envelope_1"
        }
        with patch('blender.scene_builder_v2.resolve_anchor') as mock_resolve:
            mock_resolve.return_value = sb2.Vector((0, 1, 0.75))
            cam_pos, target_pos = sb2.get_camera_transform(shot, self.room, self.entity_world_data)
            
            distance = (cam_pos - target_pos).length
            self.assertAlmostEqual(distance, 0.4, places=1, msg="INSERT should use 0.4m distance")

    def test_target_anchor_honored(self):
        """Test that target_anchor is used as the look-at point."""
        shot = {
            "shot_id": "shot_4",
            "shot_type": "INSERT",
            "subject": "envelope_1",
            "target_anchor": "envelope_1.top"
        }
        
        def side_effect(anchor, *args, **kwargs):
            if anchor == "envelope_1.top":
                return sb2.Vector((0, 1, 0.8))
            return sb2.Vector((0, 1, 0.75))

        with patch('blender.scene_builder_v2.resolve_anchor', side_effect=side_effect):
            cam_pos, target_pos = sb2.get_camera_transform(shot, self.room, self.entity_world_data)
            self.assertEqual(target_pos.z, 0.8, "Should use target_anchor for camera target")

    def test_subject_yaw_contextual_for_props(self):
        """Test that INSERT uses contextual actor yaw for props."""
        shot = {
            "shot_id": "shot_4",
            "shot_type": "INSERT",
            "subject": "envelope_1",
            "angle": "profile_right",
            "dialogue": {"speaker_id": "MARK"}
        }
        
        with patch('blender.scene_builder_v2.resolve_anchor') as mock_resolve:
            mock_resolve.return_value = sb2.Vector((0, 1, 0.75))
            cam_pos, target_pos = sb2.get_camera_transform(shot, self.room, self.entity_world_data)
            
            self.assertAlmostEqual(cam_pos.x, 0.4)
            self.assertAlmostEqual(cam_pos.y, 1.0)

    def test_fallback_eye_height_honored_on_floor_return(self):
        """Test that fallback adds 1.45m bump when resolve_anchor returns floor pos."""
        def side_effect(anchor, room, entity_world_data, lib=None):
            return entity_world_data["MARK"]["position"].copy()

        with patch('blender.scene_builder_v2.resolve_anchor', side_effect=side_effect):
            cam_pos, target_pos = sb2.get_camera_transform({"subject": "MARK"}, self.room, self.entity_world_data)
            self.assertEqual(target_pos.z, 1.45, "Should fallback to 1.45m height even if resolve_anchor returns floor")

    def test_camera_occlusion_detected(self):
        """Test that camera occlusion by another actor is detected."""
        # Shot of SARAH (frontal).
        # SARAH is at (0, 1.5, 0) facing South. Frontal means camera is at (0, 1.5 - dist, height)
        # MARK is at (0, 0, 0).
        # If MCU distance is 1.8m, camera is at (0, -0.3, 1.45).
        # Line from (0, -0.3, 1.45) to (0, 1.5, 1.45) passes through (0, 0, 1.45).
        # MARK is at (0, 0, 0). His chest is at (0, 0, 0.9).
        # Distance from (0, 0, 0.9) to the ray should be small.
        
        shot = {
            "shot_id": "shot_occluded",
            "shot_type": "MCU",
            "subject": "SARAH",
            "angle": "frontal"
        }
        
        # Mock resolve_anchor for eye heights
        def side_effect(anchor, *args, **kwargs):
            if "SARAH" in anchor: return sb2.Vector((0, 1.5, 1.45))
            if "MARK" in anchor: return sb2.Vector((0, 0, 1.45))
            return sb2.Vector((0,0,0))
            
        with patch('blender.scene_builder_v2.resolve_anchor', side_effect=side_effect):
            cam_pos, target_pos = sb2.get_camera_transform(shot, self.room, self.entity_world_data)
            
            warning = sb2.check_camera_occlusion(shot, cam_pos, target_pos, self.entity_world_data)
            self.assertIsNotNone(warning)
            self.assertTrue("passes through MARK" in warning or "too close" in warning)

    def test_validate_staging_calls_occlusion_check(self):
        """Test that validate_staging correctly calls occlusion check and returns warnings."""
        shot = {
            "shot_id": "shot_occluded",
            "shot_type": "MCU",
            "subject": "SARAH",
            "angle": "frontal"
        }
        
        # Mock resolve_anchor for eye heights
        def side_effect(anchor, *args, **kwargs):
            if "SARAH" in anchor: return sb2.Vector((0, 1.5, 1.45))
            if "MARK" in anchor: return sb2.Vector((0, 0, 1.45))
            return sb2.Vector((0,0,0))
            
        with patch('blender.scene_builder_v2.resolve_anchor', side_effect=side_effect):
            errors = sb2.validate_staging(
                self.entity_world_data, 
                [{"id": "MARK", "asset": "character_male", "posture": "standing"}, 
                 {"id": "SARAH", "asset": "character_female", "posture": "standing"}],
                [], 
                [], 
                [shot], 
                self.room
            )
            
            # Should have the occlusion warning (either through or too close)
            self.assertTrue(any("passes through MARK" in e or "too close" in e for e in errors))
            # And no other critical errors if everything else is fine
            self.assertFalse(any("CRITICAL" in e for e in errors))

    def test_camera_occlusion_proximity(self):
        """Test that camera proximity to a non-subject actor triggers a warning."""
        # Shot of MARK. Camera is placed 0.5m away from SARAH.
        # SARAH is at (0, 1.5, 0). Occlusion point at (0, 1.5, 1.3).
        # Camera at (0, 1.0, 1.3) -> 0.5m away.
        
        shot = {
            "shot_id": "shot_too_close",
            "subject": "MARK"
        }
        cam_pos = sb2.Vector((0, 1.0, 1.3))
        target_pos = sb2.Vector((0, 0, 1.45))
        
        warning = sb2.check_camera_occlusion(shot, cam_pos, target_pos, self.entity_world_data)
        self.assertIsNotNone(warning)
        self.assertIn("too close", warning)
        self.assertIn("SARAH", warning)

    def test_look_at_up_axis_selection(self):
        """Test that look_at chooses correct orientation for horizontal and vertical shots."""
        obj = MagicMock()
        obj.location = sb2.Vector((0, 0, 10))
        obj.rotation_euler = sb2.Euler((0, 0, 0))
        
        # 1. Horizontal shot (looking North along Y)
        target_h = sb2.Vector((0, 15, 10)) # direction (0, 5, 0)
        with patch.object(sb2.Vector, 'to_track_quat') as mock_track:
            sb2.look_at(obj, target_h)
            # Should use 'Y' as local up (aligned with world Z)
            mock_track.assert_called_with("-Z", "Y")
            
        # 2. Vertical shot (looking Down along Z)
        target_v = sb2.Vector((0, 0, 0)) # direction (0, 0, -10)
        sb2.look_at(obj, target_v)
        # Should set rotation_euler to (0,0,0) explicitly
        self.assertEqual(tuple(obj.rotation_euler), (0.0, 0.0, 0.0))

        # 3. Vertical shot (looking Up along Z)
        target_up = sb2.Vector((0, 0, 20)) # direction (0, 0, 10)
        sb2.look_at(obj, target_up)
        # Should set rotation_euler to (pi,0,0) explicitly
        self.assertAlmostEqual(obj.rotation_euler.x, math.pi)
        self.assertAlmostEqual(obj.rotation_euler.y, 0.0)
        self.assertAlmostEqual(obj.rotation_euler.z, 0.0)

    def test_director_setup_insert_respects_prop_facing_dir(self):
        """Test that compute_cinematic_framing('INSERT') places the camera in the prop's functional front hemisphere."""
        from blender import director_setup as ds
        if ds.Vector is None:
            ds.Vector = sb2.Vector

        # SPECTRUM_ANALYZER on South console desk at (0.41, -1.085, 0.983) facing South (0, -1, 0)
        prop_pos = ds.Vector((0.41, -1.085, 0.983))
        partner_pos = ds.Vector((0.58, -2.01, 1.26))
        scene_center = ds.Vector((0.0, 0.0, 0.0))
        prop_size = ds.Vector((0.653, 0.25, 0.483))
        prop_fwd = ds.Vector((0.0, -1.0, 0.0))

        cam_loc, target_pos, _lens = ds.compute_cinematic_framing(
            "INSERT",
            prop_pos,
            partner_pos,
            scene_center,
            50.0,
            prop_size=prop_size,
            prop_fwd=prop_fwd,
        )
        # Camera must be on the South (-Y) front side of the monitor, never the North (+Y) back side
        self.assertLess(cam_loc.y, prop_pos.y - 0.5, "INSERT camera must be placed in front of directional prop (-Y), not behind it")

    def test_director_setup_tabletop_insert_uses_high_downward_angle(self):
        """Test that compute_cinematic_framing('INSERT') on a tabletop prop uses a high downward pitch (>=35 deg) so background chairs stay above the frustum."""
        from blender import director_setup as ds
        if ds.Vector is None:
            ds.Vector = sb2.Vector

        # FORECLOSURE_NOTICE on glass side table at (0.0, -0.75, 0.575) with chair behind at (0.0, 0.60, 0.0)
        prop_pos = ds.Vector((0.0, -0.75, 0.575))
        partner_pos = ds.Vector((0.0, 0.60, 1.24))
        scene_center = ds.Vector((0.0, 0.0, 0.0))
        prop_size = ds.Vector((0.22, 0.30, 0.04))
        prop_fwd = ds.Vector((0.0, -1.0, 0.0))

        cam_loc, target_pos, lens = ds.compute_cinematic_framing(
            "INSERT",
            prop_pos,
            partner_pos,
            scene_center,
            50.0,
            prop_size=prop_size,
            prop_fwd=prop_fwd,
        )
        horiz_dist = math.hypot(cam_loc.x - target_pos.x, cam_loc.y - target_pos.y)
        dz = cam_loc.z - target_pos.z
        pitch_deg = math.degrees(math.atan2(dz, horiz_dist))
        self.assertGreaterEqual(pitch_deg, 35.0, f"Tabletop INSERT must pitch down >=35 deg, got {pitch_deg:.1f} deg")
        self.assertGreaterEqual(lens, 70.0, f"Tabletop INSERT should use >=70mm lens, got {lens}mm")

        # Verify top edge of 16:9 frustum (sensor 36x20.25mm) hits tabletop plane well in front of chair (y=0.60)
        vert_half_fov_deg = math.degrees(math.atan((36.0 * 9.0 / 16.0 * 0.5) / lens))
        top_ray_pitch_deg = pitch_deg - vert_half_fov_deg
        table_intersect_y = target_pos.y + (dz / math.tan(math.radians(top_ray_pitch_deg)) - horiz_dist)
        self.assertLess(table_intersect_y, -0.20, f"Top edge of tabletop INSERT frustum should stay on table (< -0.20m), got y={table_intersect_y:.2f}m")

    def test_director_setup_fit_camera_respects_allow_backup_and_rack_bounds(self):
        """Test that fit_camera_to_targets does not back camera into perimeter server racks (|x| > 2.05) or when allow_backup=False."""
        from blender import director_setup as ds
        if ds.Vector is None:
            ds.Vector = sb2.Vector

        shifted_cam = ds.Vector((1.26, 0.19, 1.62))
        target_pos = ds.Vector((0.0, -0.15, 1.36))
        target_eyes = [ds.Vector((0.0, -0.15, 1.58)), ds.Vector((-1.50, 2.02, 1.58))]

        cam_loc, _ft, _lens = ds.fit_camera_to_targets(
            shifted_cam,
            target_pos,
            target_eyes,
            28.0,
            allow_backup=False,
        )
        self.assertAlmostEqual(cam_loc.x, 1.26, places=2)
        self.assertLessEqual(abs(cam_loc.x), 2.05)

    def test_director_setup_vertical_head_pitch_skips_voice_only_and_pitches_down_to_desk_prop(self):
        """Test that compute_vertical_head_pitch_deg ignores voice_only characters and pitches downward toward tabletop props."""
        from blender import director_setup as ds
        if ds.Vector is None:
            ds.Vector = sb2.Vector

        characters = [
            {"id": "DANA", "presence": "on_screen"},
            {"id": "VANCE", "presence": "voice_only"},
        ]
        voice_only_chars = {"VANCE"}
        dana_loc = ds.Vector((0.60, -2.05, -0.32))
        speakerphone_loc = ds.Vector((0.12, -1.16, 0.80))

        pitch_deg = ds.compute_vertical_head_pitch_deg(
            cid="DANA",
            self_posture="sitting",
            characters=characters,
            voice_only_chars=voice_only_chars,
            partner_posture_lookup=lambda _other: "standing",
            actor_loc=dana_loc,
            axis_b="$SPEAKERPHONE",
            prop_loc=speakerphone_loc,
        )
        # Must pitch downward (negative degrees), never +12.0 upward toward voice_only VANCE
        self.assertLessEqual(pitch_deg, -8.0)
        self.assertGreaterEqual(pitch_deg, -18.0)

    def test_director_setup_single_character_camera_angle_diversity(self):
        """Test that compute_cinematic_framing produces >= 28 deg horizontal separation between 3q_frontal and profile shots."""
        from blender import director_setup as ds
        if ds.Vector is None:
            ds.Vector = sb2.Vector

        subj_pos = ds.Vector((0.0, 0.90, 1.58))
        partner_pos = ds.Vector((0.0, -0.90, 1.24))
        scene_center = ds.Vector((0.0, 0.0, 0.0))

        cam_3q, _, _ = ds.compute_cinematic_framing(
            "MCU",
            subj_pos,
            partner_pos,
            scene_center,
            50.0,
            subject_yaw=180.0,
            subject_torso_yaw=180.0,
            camera_angle="3q_frontal_right",
            vertical_angle="eye_level",
            shot_index=6,
        )
        cam_prof, _, _ = ds.compute_cinematic_framing(
            "CU",
            subj_pos,
            partner_pos,
            scene_center,
            85.0,
            subject_yaw=180.0,
            subject_torso_yaw=180.0,
            camera_angle="profile_right",
            vertical_angle="low",
            shot_index=7,
        )
        ray_3q = ds.Vector((cam_3q.x - subj_pos.x, cam_3q.y - subj_pos.y, 0.0)).normalized()
        ray_prof = ds.Vector((cam_prof.x - subj_pos.x, cam_prof.y - subj_pos.y, 0.0)).normalized()
        dot_val = max(-1.0, min(1.0, ray_3q.dot(ray_prof)))
        horiz_sep_deg = math.degrees(math.acos(dot_val))
        self.assertGreaterEqual(horiz_sep_deg, 28.0)
        self.assertNotAlmostEqual(cam_3q.z, cam_prof.z, places=2)

    def test_director_setup_east_wall_ms_prefers_ew_corridor_and_keeps_eye_in_frame(self):
        """Regression for concierge_night_manager_back_office Scene 5 MS shots cropping Simone's head."""
        from blender import director_setup as ds
        if ds.Vector is None:
            ds.Vector = sb2.Vector

        rb = (-2.85, 2.85, -2.445, 2.445)
        eye = ds.Vector((2.12, -0.35, 1.56))
        sc = ds.Vector((0.0, 0.0, 1.56))
        cam, ft, fl = ds.compute_cinematic_framing(
            "MS",
            eye,
            sc,
            sc,
            50.0,
            subject_yaw=242.0,
            subject_torso_yaw=254.0,
            room_bounds=rb,
            camera_angle="3q_frontal_right",
        )
        dist = (cam - eye).length
        self.assertGreaterEqual(dist, 1.2)
        _nx, ny, _depth = ds._project_pinhole_ndc(
            (cam.x, cam.y, cam.z), (ft.x, ft.y, ft.z), (eye.x, eye.y, eye.z), fl
        )
        self.assertGreaterEqual(ny, 0.15)
        self.assertLessEqual(ny, 0.85)

    def test_director_setup_fit_camera_uses_room_corner_fallback_for_wide_four_actor_spread(self):
        """Regression for Penthouse WS shots cropping foyer/credenza actors off left/right edges."""
        from blender import director_setup as ds
        if ds.Vector is None:
            ds.Vector = sb2.Vector

        eyes = [
            ds.Vector((-1.74, -2.25, 1.56)),
            ds.Vector((-0.80, 1.15, 1.20)),
            ds.Vector((1.82, 1.95, 1.20)),
            ds.Vector((1.62, -1.45, 1.56)),
        ]
        cam, ft, fl = ds.fit_camera_to_targets(
            ds.Vector((0.0, -2.83, 1.65)),
            ds.Vector((0.0, 0.0, 1.20)),
            eyes,
            28.0,
            allow_backup=True,
            room_bounds=(-3.60, 3.60, -3.30, 3.30),
        )
        self.assertGreaterEqual(fl, 18.0)
        for pt in eyes:
            nx, ny, depth = ds._project_pinhole_ndc(
                (cam.x, cam.y, cam.z), (ft.x, ft.y, ft.z), (pt.x, pt.y, pt.z), fl
            )
            self.assertGreater(depth, 0.35)
            self.assertGreaterEqual(nx, 0.06)
            self.assertLessEqual(nx, 0.94)
            self.assertGreaterEqual(ny, 0.06)
            self.assertLessEqual(ny, 0.94)

    def test_director_setup_master_wide_frame0_clamps_inside_room_bounds(self):
        """Regression for Frame 0 location_ref camera placed outside south wall at hardcoded y=-3.65."""
        from blender import director_setup as ds
        if ds.Vector is None:
            ds.Vector = sb2.Vector

        # Back office without preset target/loc must stay inside min_ry = -2.445
        bo_loc, bo_tgt, bo_lens = ds.resolve_master_wide_frame0_pose(
            None, None, (-2.85, 2.85, -2.445, 2.445)
        )
        self.assertGreaterEqual(bo_loc.y, -2.40)
        self.assertLessEqual(bo_loc.y, 2.40)
        self.assertAlmostEqual(bo_lens, 24.0, places=2)
        self.assertGreater(bo_tgt.y, bo_loc.y)

        # Out-of-bounds preset (e.g. y=-3.65 in room min_ry=-3.30) must clamp strictly inside
        ph_loc, _ph_tgt, ph_lens = ds.resolve_master_wide_frame0_pose(
            ds.Vector((0.0, -3.65, 1.65)),
            ds.Vector((0.0, 0.25, 1.12)),
            (-3.60, 3.60, -3.30, 3.30),
            preset_lens=28.0,
        )
        self.assertGreaterEqual(ph_loc.y, -3.25)
        self.assertAlmostEqual(ph_lens, 28.0, places=2)

if __name__ == '__main__':
    unittest.main()
