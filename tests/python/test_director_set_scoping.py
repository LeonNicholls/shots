"""Unit tests for multi-set zone discovery, character scoping, and continuity beat merging.

Run: python3 -m unittest tests/python/test_director_set_scoping.py -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "blender"))

import director_setup as ds  # noqa: E402  (imports without bpy; pure helpers only)
import render_markers as rm  # noqa: E402  (imports without bpy; pure helpers only)


class _FakeObj:
    def __init__(self, name, obj_type="EMPTY", props=None):
        self.name = name
        self.type = obj_type
        self._props = dict(props or {})

    def get(self, key, default=None):
        return self._props.get(key, default)


class TestDiscoverSetZones(unittest.TestCase):
    def test_excludes_camera_and_target_anchors_and_generic_anchors_when_explicit_zones_exist(self):
        objs = [
            _FakeObj("Camera", obj_type="CAMERA"),
            _FakeObj("KeyLight", obj_type="LIGHT"),
            _FakeObj("host_spot_zone", props={"is_action_zone": True, "snap_name": "host_spot_zone"}),
            _FakeObj("side_table_zone", props={"is_action_zone": True}),
            _FakeObj("anchor_cam_CAM_master_diagonal"),
            _FakeObj("anchor_target_CAM_master_diagonal"),
            _FakeObj("anchor_cam_master_wide_zone", props={"snap_name": "anchor_cam_master_wide"}),
            _FakeObj("CAM_master_wide_FP"),
            _FakeObj("CAM_master_wide_FT.001"),
            _FakeObj("anchor_flagged_camera", props={"is_camera_anchor": True}),
            _FakeObj("anchor_misc_helper"),
        ]
        zones = ds.discover_set_zones(objects=objs)
        self.assertEqual(set(zones.keys()), {"host_spot_zone", "side_table_zone"})

    def test_discovers_legacy_zone_empties_when_no_explicit_zones_exist(self):
        objs = [
            _FakeObj("zone_entry"),
            _FakeObj("couch_zone"),
            _FakeObj("anchor_cam_establishing"),
            _FakeObj("anchor_target_establishing"),
            _FakeObj("anchor_stage_center"),
        ]
        zones = ds.discover_set_zones(objects=objs)
        self.assertEqual(set(zones.keys()), {"zone_entry", "couch_zone", "anchor_stage_center"})


class TestCollectActiveCharactersForSet(unittest.TestCase):
    ALL_CHARS = [
        {"id": "HOST"},
        {"id": "DANIEL"},
        {"id": "NORA"},
    ]

    def test_ignores_unprefixed_prose_mentions_when_structured_metadata_identifies_cast(self):
        shots = [
            {
                "shot_id": "shot_062",
                "subject": "HOST",
                "character_postures": {"HOST": "standing"},
                "visual_details": (
                    "Having observed Daniel Solis inherit Nora's ledger, "
                    "HOST delivers the closing moral epitaph."
                ),
            }
        ]
        world_states = [
            {"beat_id": "host_prologue", "actors": {"HOST": {"zone": "host_spot_zone"}}}
        ]
        active = ds.collect_active_characters_for_set(self.ALL_CHARS, shots, [], world_states)
        self.assertEqual([c["id"] for c in active], ["HOST"])

    def test_includes_explicit_at_prefixed_mentions_in_visual_details(self):
        shots = [
            {
                "shot_id": "shot_010",
                "subject": "HOST",
                "visual_details": "HOST glances toward @NORA in the doorway.",
            }
        ]
        active = ds.collect_active_characters_for_set(self.ALL_CHARS, shots, [])
        self.assertEqual([c["id"] for c in active], ["HOST", "NORA"])

    def test_falls_back_to_prose_when_no_structured_character_fields_exist(self):
        shots = [
            {
                "shot_id": "shot_legacy",
                "visual_details": "Daniel waits beside Nora at the bar.",
            }
        ]
        active = ds.collect_active_characters_for_set(self.ALL_CHARS, shots, [])
        self.assertEqual([c["id"] for c in active], ["DANIEL", "NORA"])


class TestMergeContinuityBeats(unittest.TestCase):
    def test_recovers_missing_tavern_beats_from_world_states_and_scopes_to_set(self):
        loaded = [
            {
                "beat_id": "host_prologue",
                "actors": {
                    "HOST": {"zone": "host_spot_zone", "posture": "standing"},
                },
            }
        ]
        tavern_world_states = [
            {
                "beat_id": "tavern_open",
                "actors": {
                    "DANIEL": {"zone": "bar_stool_west_zone", "posture": "seated"},
                    "NORA": {"zone": "bar_stool_east_zone", "posture": "seated"},
                },
            },
            {
                "beat_id": "paid_in_full",
                "actors": {
                    "DANIEL": {"zone": "bar_stool_west_zone", "posture": "seated"},
                    "NORA": {"zone": "tavern_door_zone", "posture": "standing"},
                },
            },
        ]
        merged = ds.merge_continuity_beats(
            loaded,
            tavern_world_states,
            matching_beat_ids={"tavern_open", "paid_in_full"},
            active_char_ids_upper={"DANIEL", "NORA"},
            is_multi_set_subset=True,
        )
        self.assertEqual([b["beat_id"] for b in merged], ["tavern_open", "paid_in_full"])
        self.assertEqual(merged[0]["actors"]["DANIEL"]["zone"], "bar_stool_west_zone")
        self.assertEqual(merged[0]["actors"]["NORA"]["zone"], "bar_stool_east_zone")


class TestGetCharacterEyeLoc(unittest.TestCase):
    class _Vec:
        def __init__(self, coords=(0.0, 0.0, 0.0)):
            if hasattr(coords, "x"):
                self.x, self.y, self.z = float(coords.x), float(coords.y), float(coords.z)
            else:
                self.x, self.y, self.z = float(coords[0]), float(coords[1]), float(coords[2])

        def copy(self):
            return TestGetCharacterEyeLoc._Vec((self.x, self.y, self.z))

        @property
        def length(self):
            return (self.x ** 2 + self.y ** 2 + self.z ** 2) ** 0.5

        def __add__(self, other):
            return TestGetCharacterEyeLoc._Vec((self.x + other.x, self.y + other.y, self.z + other.z))

        def __sub__(self, other):
            return TestGetCharacterEyeLoc._Vec((self.x - other.x, self.y - other.y, self.z - other.z))

        def __truediv__(self, scalar):
            return TestGetCharacterEyeLoc._Vec((self.x / scalar, self.y / scalar, self.z / scalar))

    class _Mat:
        def __init__(self, loc):
            self.translation = TestGetCharacterEyeLoc._Vec(loc)

        def __matmul__(self, pt):
            return TestGetCharacterEyeLoc._Vec((self.translation.x + pt.x, self.translation.y + pt.y, self.translation.z + pt.z))

    class _RigObj:
        def __init__(self, name, obj_type, loc, props=None, bones=None, children=None, hide_viewport=False):
            self.name = name
            self.type = obj_type
            self.matrix_world = TestGetCharacterEyeLoc._Mat(loc)
            self._props = dict(props or {})
            self.children_recursive = list(children or [])
            self.parent = None
            self.hide_viewport = hide_viewport
            if bones is not None:
                self.pose = type("_Pose", (), {"bones": bones})()
            else:
                self.pose = None

        def get(self, key, default=None):
            return self._props.get(key, default)

    def _run_with_fake_vec(self, fn):
        orig_vec = ds.Vector
        orig_bpy = ds.bpy
        try:
            ds.Vector = self._Vec
            fake_ctx = type("_Ctx", (), {"view_layer": None, "scene": None})()
            ds.bpy = type("_FakeBpy", (), {"context": fake_ctx})()
            return fn()
        finally:
            ds.Vector = orig_vec
            ds.bpy = orig_bpy

    def test_barstool_armature_eye_bones_not_clamped_to_chest(self):
        eye_l = type("_Bone", (), {"head": self._Vec((-0.03, 0.0, 1.56))})()
        eye_r = type("_Bone", (), {"head": self._Vec((0.03, 0.0, 1.56))})()
        arm = self._RigObj("Char_DANIEL_Rig", "ARMATURE", (-0.15, 0.60, 0.03), bones={"eye.L": eye_l, "eye.R": eye_r})
        root = self._RigObj("Char_DANIEL", "EMPTY", (-0.15, 0.60, 0.03), props={"posture": "sitting", "hip_z_override": 0.824}, children=[arm])
        eye = self._run_with_fake_vec(lambda: ds.get_character_eye_loc(root, self._Vec((-0.15, 0.60, 0.03)), "sitting"))
        self.assertAlmostEqual(eye.z, 1.59, places=3)

    def test_barstool_hidden_or_missing_armature_uses_hip_override(self):
        arm = self._RigObj("Char_NORA_Rig", "ARMATURE", (1.25, 0.60, 0.03), bones={})
        root = self._RigObj("Char_NORA", "EMPTY", (1.25, 0.60, 0.03), props={"posture": "sitting", "hip_z_override": 0.824}, children=[arm], hide_viewport=True)
        eye = self._run_with_fake_vec(lambda: ds.get_character_eye_loc(root, self._Vec((1.25, 0.60, 0.03)), "sitting"))
        self.assertAlmostEqual(eye.z, 1.594, places=3)

    def test_standard_chair_hidden_armature_uses_low_seat_eye_level(self):
        root = self._RigObj("Char_SUSPECT", "EMPTY", (0.0, 0.92, -0.37), props={"posture": "sitting", "hip_z_override": 0.83}, hide_viewport=True)
        eye = self._run_with_fake_vec(lambda: ds.get_character_eye_loc(root, self._Vec((0.0, 0.92, -0.37)), "sitting"))
        self.assertAlmostEqual(eye.z, 1.20, places=3)

    def test_unposed_standing_rig_passed_as_seated_clamps_to_1_20(self):
        eye_l = type("_Bone", (), {"head": self._Vec((-0.03, 0.0, 1.60))})()
        eye_r = type("_Bone", (), {"head": self._Vec((0.03, 0.0, 1.60))})()
        arm = self._RigObj("Char_TEST_Rig", "ARMATURE", (0.0, 0.0, 0.0), bones={"eye.L": eye_l, "eye.R": eye_r})
        root = self._RigObj("Char_TEST", "EMPTY", (0.0, 0.0, 0.0), props={"posture": "sitting"}, children=[arm])
        eye = self._run_with_fake_vec(lambda: ds.get_character_eye_loc(root, self._Vec((0.0, 0.0, 0.0)), "sitting"))
        self.assertAlmostEqual(eye.z, 1.20, places=3)


class TestActionZoneFaceLightingSafetyNet(unittest.TestCase):
    def _make_zone(self, name, loc, posture="standing", facing_deg=0.0, seat_pan_z=None):
        props = {"is_action_zone": True, "posture": posture, "facing_deg": facing_deg}
        if seat_pan_z is not None:
            props["seat_pan_z"] = seat_pan_z
        return type("_Zone", (), {
            "name": name,
            "location": loc,
            "_props": props,
            "get": lambda self, k, d=None: self._props.get(k, d),
        })()

    def _make_light(self, name, ltype, loc, energy, color=(1.0, 0.8, 0.55), rot=(0.0, 0.0, 0.0)):
        data = type("_LData", (), {
            "type": ltype,
            "energy": energy,
            "color": color,
            "spot_size": 1.4,
            "spot_blend": 0.3,
        })()
        return type("_Light", (), {
            "name": name,
            "type": "LIGHT",
            "data": data,
            "location": loc,
            "rotation_euler": rot,
            "hide_render": False,
            "visible_camera": True,
            "visible_glossy": True,
            "users_collection": (),
        })()

    def test_adds_fill_only_for_underlit_zones_and_preserves_well_lit_zones(self):
        import math
        lit_zone = self._make_zone("bar_stool_west_zone", (-0.15, 0.60, 0.0), posture="seated", facing_deg=0.0, seat_pan_z=0.854)
        dark_zone = self._make_zone("tavern_door_zone", (1.80, -2.72, 0.0), posture="standing", facing_deg=0.0)
        key_light = self._make_light(
            "BarTop_Bounce_West",
            "AREA",
            (-0.15, 1.04, 1.16),
            energy=45.0,
            rot=(math.radians(-135.0), 0.0, 0.0),
        )
        objs = [key_light]
        created = []

        def _fake_factory(name, loc, target_pt, energy, color):
            # Approximate aim: compute rx/rz toward target_pt from loc
            dx = target_pt[0] - loc[0]
            dy = target_pt[1] - loc[1]
            dz = target_pt[2] - loc[2]
            horiz = max(1e-4, math.hypot(dx, dy))
            # Point light/area directly toward target via POINT equivalence in mock by making AREA face horizontally
            rx = math.atan2(horiz, -dz)
            rz = math.atan2(-dx, dy)
            lobj = self._make_light(name, "AREA", loc, energy, color=color, rot=(rx, 0.0, rz))
            lobj.visible_camera = False
            lobj.visible_glossy = False
            created.append(lobj)
            return lobj

        res = ds.ensure_action_zone_face_lighting(
            [lit_zone, dark_zone],
            room_bounds=(-4.1, 4.1, -3.1, 3.1),
            objects=objs,
            light_factory=_fake_factory,
        )
        self.assertEqual(len(res), 1)
        self.assertEqual(created[0].name, "AutoZoneFaceFill_tavern_door_zone")
        self.assertFalse(created[0].visible_camera)
        self.assertFalse(created[0].visible_glossy)
        after_dark = ds.evaluate_zone_face_irradiance(dark_zone, objs + created)
        self.assertGreaterEqual(after_dark["face_irradiance"], 0.80)


class TestMultiSetFlashbackAndOffscreenHelpers(unittest.TestCase):
    def test_collect_active_characters_ignores_offscreen_vo_speaker(self):
        all_chars = [
            {"id": "TARIQ", "presence": "on_camera"},
            {"id": "MARCUS", "presence": "flashback_only"},
        ]
        shots = [
            {
                "shot_id": "shot_014",
                "beat": "archive_score_intro",
                "subject": "MARCUS",
                "character_postures": {"MARCUS": "standing"},
                "dialogue": {"speaker_id": "TARIQ", "text": "Eleven-fifteen.", "off_screen": True},
            }
        ]
        world_states = [
            {"beat_id": "archive_score_intro", "actors": {"MARCUS": {"zone": "door_zone", "posture": "standing"}}}
        ]
        active = ds.collect_active_characters_for_set(all_chars, shots, [], world_states)
        self.assertEqual([c["id"] for c in active], ["MARCUS"])

    def test_resolve_voice_only_chars_allows_flashback_only_in_active_multi_set(self):
        chars = [
            {"id": "TARIQ", "presence": "on_camera"},
            {"id": "MARCUS", "presence": "flashback_only"},
            {"id": "CALLER", "presence": "voice_only"},
        ]
        beats = [{"beat_id": "plan_step_one_archive", "actors": {"MARCUS": {"zone": "reading_desk_zone"}}}]
        shots = [{"shot_id": "shot_027", "subject": "MARCUS"}]

        # Single-set mode still excludes flashback_only
        self.assertEqual(
            ds.resolve_voice_only_chars(chars, continuity_beats=beats, shots=shots, is_multi_set_subset=False),
            {"MARCUS", "CALLER"},
        )
        # Active flashback set subset allows MARCUS to spawn
        self.assertEqual(
            ds.resolve_voice_only_chars(chars, continuity_beats=beats, shots=shots, is_multi_set_subset=True),
            {"CALLER"},
        )
        # Multi-set subset without MARCUS still excludes MARCUS
        self.assertEqual(
            ds.resolve_voice_only_chars(chars, continuity_beats=[], shots=[{"shot_id": "shot_001", "subject": "TARIQ"}], is_multi_set_subset=True),
            {"MARCUS", "CALLER"},
        )

    def test_merge_setup_qa_report_preserves_prior_set_warnings(self):
        first_report = {
            "movie_id": "test_movie",
            "blend_file": "/tmp/set1_staged.blend",
            "set_id": "set1",
            "summary": {
                "total_shots": 2,
                "passed_shots": 1,
                "auto_remediated_shots": 0,
                "warning_shots": 1,
                "preview_renders_count": 2,
                "previews_dir": "setup_previews",
            },
            "shots": [
                {"shot_id": "shot_001", "status": "PASS", "auto_remediated": False},
                {"shot_id": "shot_002", "status": "WARN", "auto_remediated": False},
            ],
        }
        merged = ds.merge_setup_qa_report(
            first_report,
            "set2",
            "/tmp/set2_staged.blend",
            [{"shot_id": "shot_003", "status": "PASS", "auto_remediated": False}],
            {
                "total_shots": 1,
                "passed_shots": 1,
                "auto_remediated_shots": 0,
                "warning_shots": 0,
                "preview_renders_count": 1,
                "previews_dir": "setup_previews",
            },
            movie_id="test_movie",
        )
        self.assertEqual(merged["summary"]["total_shots"], 3)
        self.assertEqual(merged["summary"]["warning_shots"], 1)
        self.assertEqual(merged["summary"]["passed_shots"], 2)
        self.assertEqual(merged["summary"]["preview_renders_count"], 3)
        self.assertEqual([s["set_id"] for s in merged["staged_sets"]], ["set1", "set2"])


class TestBeatPresenceCompoundSubjectAndPropScoping(unittest.TestCase):
    def test_is_actor_absent_from_beat_respects_explicit_actors_and_exemptions(self):
        beats = {
            "plan_step_two_eraser": {"actors": {"MARCUS": {"zone": "rewind_station_zone"}}},
            "recall_handover_truth": {"actors": {"MARCUS": {"zone": "threshold"}, "NADIA": {"zone": "threshold"}}},
            "preamble_beat": {"actors": {}},
        }
        self.assertTrue(ds.is_actor_absent_from_beat("NADIA", "plan_step_two_eraser", beats, shot_subj="room.center"))
        self.assertFalse(ds.is_actor_absent_from_beat("MARCUS", "plan_step_two_eraser", beats, shot_subj="room.center"))
        self.assertFalse(ds.is_actor_absent_from_beat("NADIA", "recall_handover_truth", beats, shot_subj="room.center"))
        # Empty preamble beat keeps actors visible
        self.assertFalse(ds.is_actor_absent_from_beat("NADIA", "preamble_beat", beats, shot_subj="room.center"))
        # Shot subject overrides absence, while ShotValidator-populated character_postures do not override explicit continuity_state
        self.assertFalse(ds.is_actor_absent_from_beat("NADIA", "plan_step_two_eraser", beats, shot_subj="NADIA"))
        self.assertTrue(ds.is_actor_absent_from_beat("NADIA", "plan_step_two_eraser", beats, shot_char_postures={"NADIA": "standing"}))

    def test_resolve_compound_char_subject(self):
        models = {"TARIQ": object(), "NADIA": object()}
        self.assertEqual(ds.resolve_compound_char_subject("TARIQ+NADIA", models), ["TARIQ", "NADIA"])
        self.assertEqual(ds.resolve_compound_char_subject("tariq & nadia", models), ["TARIQ", "NADIA"])
        self.assertEqual(ds.resolve_compound_char_subject("LEATHER_BRIEFCASE", models), [])
        self.assertEqual(ds.resolve_compound_char_subject("TARIQ+UNKNOWN_PROP", models), [])

    def test_filter_sequence_props_for_set_scopes_multi_set_only(self):
        seq_props = [
            {"id": "SILVER_RECORDER"},
            {"id": "PRESS_DOSSIER"},
            {"id": "BULK_ERASER"},
            {"id": "ARCHIVE_BOX"},
            {"id": "RED_TAMPER_SEAL", "is_motif": True},
        ]
        scenes = [
            {
                "standing_set_id": "briefing_room",
                "shots": [{"subject": "PRESS_DOSSIER"}],
            },
            {
                "standing_set_id": "media_lab",
                "shots": [{"subject": "SILVER_RECORDER"}],
            },
        ]
        scoped_lab = rm.filter_sequence_props_for_set(
            seq_props,
            "media_lab",
            scenes,
            scene_objects=[_FakeObj("Prop_BULK_ERASER", props={"prop_id": "BULK_ERASER"})],
            sidecar_prop_ids={"BULK_ERASER"},
        )
        self.assertEqual([p["id"] for p in scoped_lab], ["SILVER_RECORDER", "BULK_ERASER"])

        # Single-set sequence passes through all non-motif props
        single = rm.filter_sequence_props_for_set(seq_props, "media_lab", [scenes[1]], scene_objects=[], sidecar_prop_ids=set())
        self.assertEqual([p["id"] for p in single], ["SILVER_RECORDER", "PRESS_DOSSIER", "BULK_ERASER", "ARCHIVE_BOX"])

    def test_find_prop_object_rejects_generic_single_word_dressing_matches(self):
        objs = [
            _FakeObj("D1_Monitor", obj_type="MESH"),
            _FakeObj("box", obj_type="MESH"),
            _FakeObj("Tabletop_Leather_Notebook", obj_type="MESH"),
            _FakeObj("Caretaker_Fountain_Pen", obj_type="MESH"),
            _FakeObj("Caretaker_Field_Notepad", obj_type="MESH"),
            _FakeObj("Haws_Watering_Vessel_Body", obj_type="MESH"),
        ]
        for o in objs:
            o.children_recursive = []
            o.parent = None
        orig_bpy = rm.bpy
        try:
            rm.bpy = type("_FakeBpy", (), {"data": type("_Data", (), {"objects": objs})()})()
            self.assertIsNone(rm._find_prop_object("MONITOR_HEADPHONES"))
            self.assertIsNone(rm._find_prop_object("ARCHIVE_BOX"))
            self.assertIsNone(rm._find_prop_object("LEATHER_BRIEFCASE"))
            self.assertEqual(rm._find_prop_object("FOUNTAIN_PEN").name, "Caretaker_Fountain_Pen")
            self.assertEqual(rm._find_prop_object("CARETAKER_NOTEPAD").name, "Caretaker_Field_Notepad")
            self.assertEqual(rm._find_prop_object("WATERING_CAN").name, "Haws_Watering_Vessel_Body")
        finally:
            rm.bpy = orig_bpy


class TestStageElevationSeatedOrientationInsertAndAisleHelpers(unittest.TestCase):
    def test_resolve_standing_floor_z_preserves_stage_and_zeros_seat_pan_hint(self):
        raised_stage = _FakeObj("presenter_zone", props={"is_action_zone": True})
        chair_zone = _FakeObj("desk_zone", props={"chair_object": "Chair_1", "seat_pan_z": 0.48})
        self.assertAlmostEqual(ds.resolve_standing_floor_z(0.36, raised_stage), 0.36, places=4)
        self.assertAlmostEqual(ds.resolve_standing_floor_z(0.0, raised_stage), 0.0, places=4)
        self.assertAlmostEqual(ds.resolve_standing_floor_z(0.48, chair_zone), 0.0, places=4)

    def test_resolve_walk_waypoint_z_interpolates_headless_and_stays_flat_on_level(self):
        self.assertAlmostEqual(ds.resolve_walk_waypoint_z(0.0, 2.0, 0.0, 0.36, 0.0), 0.0, places=4)
        self.assertAlmostEqual(ds.resolve_walk_waypoint_z(0.0, 3.0, 0.0, 0.36, 0.5), 0.18, places=4)
        self.assertAlmostEqual(ds.resolve_walk_waypoint_z(0.0, 4.0, 0.0, 0.36, 1.0), 0.36, places=4)
        self.assertAlmostEqual(ds.resolve_walk_waypoint_z(0.0, 4.0, 0.36, 0.36, 0.5), 0.36, places=4)

    def test_resolve_zone_explicit_yaw_keeps_seated_3d_chair_orientation(self):
        b_actor = {"zone": "reading_desk_zone", "facing": "north"}
        # Seated at physical chair zone ignores contradictory compass "north" (0 deg) and keeps 180 deg
        self.assertAlmostEqual(
            ds.resolve_zone_explicit_yaw(
                b_actor,
                "reading_desk_zone",
                180.0,
                posture="sitting",
                zone_has_chair=True,
                zone_has_explicit_facing=True,
            ),
            180.0,
            places=2,
        )
        # Standing actor still honors explicit compass facing when no chair overrides
        self.assertAlmostEqual(
            ds.resolve_zone_explicit_yaw(
                b_actor,
                "west_aisle_browsing_zone",
                180.0,
                posture="standing",
                zone_has_chair=False,
                zone_has_explicit_facing=True,
            ),
            0.0,
            places=2,
        )

    def test_compute_contextual_insert_camera_oblique_elevated_and_alternating(self):
        import math
        cam_a, tgt_a, lens_a = ds.compute_contextual_insert_camera(
            (0.0, 3.6, 0.88),
            prop_size=(0.38, 0.30, 0.28),
            prop_to_room=(0.0, -1.0, 0.0),
            shot_type="INSERT",
            shot_index=0,
            room_bounds=(-3.5, 3.5, -3.5, 4.5),
        )
        cam_b, _tgt_b, _lens_b = ds.compute_contextual_insert_camera(
            (0.0, 3.6, 0.88),
            prop_size=(0.38, 0.30, 0.28),
            prop_to_room=(0.0, -1.0, 0.0),
            shot_type="CU",
            shot_index=1,
            room_bounds=(-3.5, 3.5, -3.5, 4.5),
        )
        self.assertEqual(lens_a, 50.0)
        self.assertGreater(cam_a[2] - tgt_a[2], 0.35)
        dist_a = math.sqrt(sum((cam_a[i] - tgt_a[i]) ** 2 for i in range(3)))
        self.assertGreater(dist_a, 1.10)
        # Oblique 3/4 view alternates X sides between consecutive shot indices
        self.assertGreater(abs(cam_a[0]), 0.30)
        self.assertLess(cam_a[0] * cam_b[0], 0.0)

    def test_generate_aisle_candidates_includes_open_aisle_in_front_of_actor(self):
        # Actor in west aisle x=-2.635, y=-0.9 facing south (0, -1, 0) -> candidates along x=-2.635, y < -0.9
        cands = ds.generate_aisle_and_hemisphere_candidates(
            subj_eye=(-2.635, -0.9, 1.55),
            subj_fwd=(0.0, -1.0, 0.0),
            stype="MS",
            cam_z=1.55,
            room_bounds=(-3.6, 3.6, -4.5, 4.5),
        )
        corridor_cands = [c for c in cands if abs(c[0] - (-2.635)) < 0.05 and c[1] < -2.0]
        self.assertGreater(len(corridor_cands), 0)

    def test_clamp_pullback_for_rear_clearance_respects_rear_shelving_and_open_space(self):
        self.assertAlmostEqual(ds.clamp_pullback_for_rear_clearance(0.16, 1.20), 0.16, places=4)
        self.assertAlmostEqual(
            ds.clamp_pullback_for_rear_clearance(0.16, 0.42, chair_rear_extent_m=0.32, safety_margin_m=0.05),
            0.05,
            places=4,
        )
        self.assertAlmostEqual(
            ds.clamp_pullback_for_rear_clearance(0.16, 0.30, chair_rear_extent_m=0.32, safety_margin_m=0.05),
            0.0,
            places=4,
        )
        self.assertAlmostEqual(ds.clamp_pullback_for_rear_clearance(0.16, None), 0.16, places=4)

    def test_is_handheld_prop_insert_distinguishes_palm_vs_podium(self):
        self.assertTrue(ds.is_handheld_prop_insert({
            "visual_details": "High-angle macro insert on the brushed-silver micro-cassette recorder resting in NADIA's open palm."
        }))
        self.assertTrue(ds.is_handheld_prop_insert({
            "visual_details": "High-angle tight insert on the brushed-silver micro-cassette voice recorder held in MARCUS's weathered hand."
        }))
        self.assertFalse(ds.is_handheld_prop_insert({
            "visual_details": "High-angle insert close-up on the speech cards resting flat on the varnished walnut podium beside the matte-black gooseneck microphone."
        }))

    def test_speech_cards_alias_includes_podium_notepad(self):
        self.assertIn("podium_notepad", ds.PROP_ALIASES.get("speech_cards", []))
        self.assertIn("podium_notepad", rm.PROP_ALIASES.get("speech_cards", []))

    def test_compute_contextual_insert_camera_elevates_for_flat_podium_prop(self):
        import math
        cam_p, tgt_p, _lens_p = ds.compute_contextual_insert_camera(
            (0.16, 3.35, 1.51),
            prop_size=(0.25, 0.32, 0.06),
            prop_to_room=(0.0, -1.0, 0.0),
            shot_type="INSERT",
            shot_index=0,
        )
        horiz_d = math.hypot(cam_p[0] - tgt_p[0], cam_p[1] - tgt_p[1])
        dz = cam_p[2] - tgt_p[2]
        pitch_deg = math.degrees(math.atan2(dz, max(1e-4, horiz_d)))
        self.assertGreaterEqual(pitch_deg, 32.0)
        self.assertGreater(dz, 0.25)

    def test_compute_offscreen_screen_edge_projects_2d_for_seated_behind_desk(self):
        # Verify camera-space projected 2D delta classifies top_left and top_right properly
        self.assertEqual(rm.compute_offscreen_screen_edge((-0.36, 0.50, -3.6), (0.0, 0.0, -3.0)), "top_left")
        self.assertEqual(rm.compute_offscreen_screen_edge((0.39, 0.41, -3.4), (0.0, 0.0, -3.0)), "top_right")
        self.assertEqual(rm.compute_offscreen_screen_edge((-0.40, 0.02, -3.0), (0.0, 0.0, -3.0)), "left")

        # Viewport-hidden seated actor uses keyframed location rather than stale matrix_world=(0,0,0)
        class _Vec3:
            def __init__(self, x, y, z):
                self.x, self.y, self.z = float(x), float(y), float(z)
                self.length = (self.x * self.x + self.y * self.y + self.z * self.z) ** 0.5

            def copy(self):
                return _Vec3(self.x, self.y, self.z)

        class _HiddenRoot:
            hide_viewport = True
            location = _Vec3(0.0, 3.83, -0.33)
            children_recursive = []
            type = "EMPTY"

        class _StaleTrans:
            class _MW:
                translation = _Vec3(0.0, 0.0, 0.0)
            matrix_world = _MW()

        orig_rm_vec = rm.Vector
        try:
            rm.Vector = lambda xyz: _Vec3(xyz[0], xyz[1], xyz[2])
            resolved = rm._resolve_actor_upper_torso_world_pos(_HiddenRoot(), _StaleTrans(), "sitting")
            self.assertAlmostEqual(resolved.x, 0.0, places=3)
            self.assertAlmostEqual(resolved.y, 3.83, places=3)
            self.assertAlmostEqual(resolved.z, 1.05, places=3)
        finally:
            rm.Vector = orig_rm_vec

    def test_find_unobstructed_camera_pose_prefers_clearing_all_multi_targets(self):
        class _FakeVec:
            def __init__(self, x, y=None, z=None):
                if y is None and z is None and hasattr(x, "__len__"):
                    self.x, self.y, self.z = float(x[0]), float(x[1]), float(x[2])
                else:
                    self.x, self.y, self.z = float(x), float(y), float(z)
                self.length = (self.x * self.x + self.y * self.y + self.z * self.z) ** 0.5

            def __sub__(self, other):
                return _FakeVec(self.x - other.x, self.y - other.y, self.z - other.z)

            def __add__(self, other):
                return _FakeVec(self.x + other.x, self.y + other.y, self.z + other.z)

            def __mul__(self, s):
                return _FakeVec(self.x * s, self.y * s, self.z * s)

            def __truediv__(self, s):
                return _FakeVec(self.x / s, self.y / s, self.z / s)

            def normalized(self):
                l = self.length or 1.0
                return _FakeVec(self.x / l, self.y / l, self.z / l)

        orig_vec = ds.Vector
        orig_gen = ds.generate_aisle_and_hemisphere_candidates
        orig_ray = ds.find_camera_to_target_obstruction
        orig_fit = ds.fit_camera_to_targets
        try:
            ds.Vector = _FakeVec
            # Candidate A (first/lower base_score=0.1) is blocked to partner p2; Candidate B (base_score=1.0) sees BOTH p1 and p2
            p1 = _FakeVec(0.0, 4.0, 1.8)
            p2 = _FakeVec(-2.4, 1.3, 1.0)
            ds.generate_aisle_and_hemisphere_candidates = lambda *a, **kw: [
                (-2.0, 4.8, 1.2, 0.1),
                (-1.2, 2.2, 1.5, 1.0),
            ]

            def fake_obs(scene_obj, depsgraph, cam_loc, target_pts, check_chest=True):
                if abs(cam_loc.x - (-2.0)) < 0.1 and any(abs(t.x - p2.x) < 0.1 for t in target_pts):
                    return ("Stage_Whiteboard", 1.5)
                return None

            ds.find_camera_to_target_obstruction = fake_obs
            ds.fit_camera_to_targets = lambda cam, ft, targets, lens, **kw: (cam, ft, lens)

            solved = ds.find_unobstructed_camera_pose(
                object(),
                object(),
                [p1, p2],
                p1,
                _FakeVec(0.0, -1.0, 0.0),
                is_multi_target=True,
            )
            self.assertIsNotNone(solved)
            self.assertAlmostEqual(solved[0].x, -1.2, places=3)
        finally:
            ds.Vector = orig_vec
            ds.generate_aisle_and_hemisphere_candidates = orig_gen
            ds.find_camera_to_target_obstruction = orig_ray
            ds.fit_camera_to_targets = orig_fit


if __name__ == "__main__":
    unittest.main()
