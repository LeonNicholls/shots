"""Regression tests for the 'fbi_wiretap_bunker_window' Project Overlord run findings.

Covers: spec-authoritative layout prompts (no command-position/visitor override), time-of-day
lighting-state prompts and helpers, wall-fixture asset rejection for tabletop props, hero-prop slot
checking, deterministic blocking findings, and verifier retry/skip behaviour.

Run: blender/sets/generator/.venv/bin/python -m unittest test_set_build_fixes   (from blender/sets/generator)
"""

import asyncio
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

GENERATOR_DIR = os.path.dirname(os.path.abspath(__file__))
if GENERATOR_DIR not in sys.path:
    sys.path.insert(0, GENERATOR_DIR)

from location_layouts import resolve_location_layout, format_layout_instructions_for_prompt
from hero_prop_slots import build_slot_expectations, evaluate_slot_expectations, parse_position
import verify_scene as verify_scene_module
from verify_scene import VerificationResult, apply_deterministic_findings, verify_scene
from main import format_set_spec_prompt, is_wall_mounted_asset, normalize_set_spec_dimensions
from system_prompt import get_system_prompt_with_archetypes
from validate_archetype_compliance import validate_compliance

LIGHTING_STATES = [
    {"id": "dusk_amber", "window_kelvin": 3200, "exterior": "dusk"},
    {"id": "blue_hour", "window_kelvin": 6500, "exterior": "dusk"},
    {"id": "sodium_night", "window_kelvin": 2100, "exterior": "night"},
]

# Compiled `output/set_spec.json` shape for the Second Bell set (cli.ts compile-set-spec).
SECOND_BELL_SPEC = {
    "set_id": "fbi_wiretap_bunker_window",
    "slug": "INT. FBI LISTENING POST - DUSK TO NIGHT",
    "description": "A cramped covert FBI wiretap listening post with a north window and venetian blinds.",
    "dimensions_m": [6.0, 6.0, 3.0],
    "walls": {"north": "Tall exterior window with venetian blinds", "south": "Steel fire door"},
    "zones": [
        {"id": "console_zone", "posture": "seated", "furniture": "console_table", "facing": "north", "wall": "north", "role": "primary_workstation"},
        {"id": "window_zone", "posture": "standing", "furniture": "venetian_blind_window", "facing": "north", "wall": "north", "role": "window_observation"},
        {"id": "corkboard_zone", "posture": "standing", "furniture": "surveillance_corkboard", "facing": "west", "wall": "west", "role": "evidence_board"},
        {"id": "threshold_zone", "posture": "standing", "furniture": "steel_fire_door", "facing": "south", "wall": "south", "role": "entrance"},
    ],
    "hero_props": [
        {"id": "WAVEFORM_MONITOR", "prompt": "dual-channel waveform monitor", "placement": {"type": "surface", "zone": "console_zone", "surface": "center"}, "role": "solving_clue"},
        {"id": "SPEAKERPHONE", "prompt": "matte-black tactical desktop speakerphone", "placement": {"type": "surface", "zone": "console_zone", "surface": "left"}, "role": "hero"},
        {"id": "MUTE_SWITCH_BOX", "prompt": "A brushed aluminum inline microphone mute switch box with a heavy toggle switch and an illuminated amber 'MIC MUTE' indicator lamp.", "placement": {"type": "surface", "zone": "console_zone", "surface": "right"}, "role": "hero"},
        {"id": "ACOUSTIC_LOG_PAD", "prompt": "yellow legal pad on a clipboard", "placement": {"type": "surface", "zone": "console_zone", "surface": "front_right"}, "role": "solving_clue"},
        {"id": "GREASE_PENCIL", "prompt": "crimson grease pencil", "placement": {"type": "held", "character": "DANA"}, "role": "hero"},
        {"id": "MIXING_CONSOLE", "prompt": "12-channel mixing console", "placement": {"type": "surface", "zone": "console_zone", "surface": "center_rear"}, "role": "hero"},
    ],
    "lighting": {"key": "window light", "fill": "monitor glow", "contrast": "5:1"},
    "lighting_states": LIGHTING_STATES,
    "compatible_archetypes": ["monologue_solo"],
    "cinematic_trope": "fbi_wiretap_listening_post",
    "lighting_preset": "fbi_listening_post",
}

# Built console props from the 15:22 run (operator seated facing SOUTH, against the spec's NORTH).
BUILT_POSITIONS_MIRRORED = {
    "WAVEFORM_MONITOR": (0.00, 0.99),
    "MIXING_CONSOLE": (-0.60, 1.23),
    "SPEAKERPHONE": (0.52, 1.23),
    "MUTE_SWITCH_BOX": (-0.52, 0.79),
    "ACOUSTIC_LOG_PAD": (0.50, 0.85),
}
# The same props laid out as the spec asks for an actor facing north (left = west, rear = north).
BUILT_POSITIONS_PER_SPEC = {
    "WAVEFORM_MONITOR": (0.00, 1.00),
    "MIXING_CONSOLE": (0.00, 1.30),
    "SPEAKERPHONE": (-0.55, 1.05),
    "MUTE_SWITCH_BOX": (0.55, 1.05),
    "ACOUSTIC_LOG_PAD": (0.50, 0.75),
}


class TestSpecAuthoritativeLayoutPrompt(unittest.TestCase):
    """Fix 2: the listening-post blueprint must not override the spec's zones with Command Position + visitors."""

    def setUp(self):
        self.blueprint = resolve_location_layout("fbi_wiretap_bunker_window", SECOND_BELL_SPEC["slug"])
        self.assertIsNotNone(self.blueprint)

    def test_spec_zones_override_canonical_seating(self):
        text = format_layout_instructions_for_prompt(self.blueprint, spec_zones=SECOND_BELL_SPEC["zones"])
        self.assertIn("SPEC ZONES ARE AUTHORITATIVE", text)
        self.assertIn("{console_zone}: the seated actor faces NORTH", text)
        self.assertIn("NO VISITOR SEATING", text)
        self.assertNotIn("Visitor/Guest Seating", text)
        self.assertNotIn("Command Position / Layout Rule", text)
        self.assertNotIn("visitor_chair_w_zone", text)

    def test_spec_with_visitor_zone_keeps_visitor_rules(self):
        zones = SECOND_BELL_SPEC["zones"] + [{"id": "visitor_chair_zone", "posture": "seated", "facing": "south", "role": "visitor"}]
        text = format_layout_instructions_for_prompt(self.blueprint, spec_zones=zones)
        self.assertNotIn("NO VISITOR SEATING", text)
        self.assertIn("Visitor/Guest Seating", text)

    def test_without_spec_zones_blueprint_rules_apply(self):
        text = format_layout_instructions_for_prompt(self.blueprint)
        self.assertIn("Command Position / Layout Rule", text)
        self.assertNotIn("SPEC ZONES ARE AUTHORITATIVE", text)

    def test_full_set_spec_prompt_has_no_visitor_or_command_position(self):
        prompt = format_set_spec_prompt(SECOND_BELL_SPEC)
        self.assertIn("NO VISITOR SEATING", prompt)
        self.assertNotIn("Command Position / Layout Rule", prompt)


class TestLightingStatesPrompt(unittest.TestCase):
    """Fix 3: the agent is asked for one switchable rig per time-of-day state."""

    def test_set_spec_prompt_requests_time_of_day_rigs(self):
        prompt = format_set_spec_prompt(SECOND_BELL_SPEC)
        self.assertIn("TIME-OF-DAY LIGHTING STATES (3, in story order)", prompt)
        self.assertIn("setup_time_of_day_lighting(", prompt)
        for state in LIGHTING_STATES:
            self.assertIn(state["id"], prompt)

    def test_no_states_no_section(self):
        spec = {k: v for k, v in SECOND_BELL_SPEC.items() if k != "lighting_states"}
        self.assertNotIn("TIME-OF-DAY LIGHTING STATES", format_set_spec_prompt(spec))


class TestLightingStateHelpers(unittest.TestCase):
    """Fix 3: pure helpers in scene_lib (imported with bpy/mathutils stubbed)."""

    @classmethod
    def setUpClass(cls):
        with mock.patch.dict(sys.modules, {"bpy": types.ModuleType("bpy"), "mathutils": types.ModuleType("mathutils")}):
            sys.modules.pop("scene_lib", None)
            import scene_lib
            cls.scene_lib = scene_lib
        sys.modules.pop("scene_lib", None)

    def test_kelvin_to_rgb_warm_vs_neutral(self):
        r, g, b = self.scene_lib.kelvin_to_rgb(2100)
        self.assertEqual(r, 1.0)
        self.assertLess(b, 0.2)  # sodium is strongly orange
        r6, g6, b6 = self.scene_lib.kelvin_to_rgb(6500)
        self.assertGreater(b6, 0.95)

    def test_resolve_lighting_state(self):
        resolve = self.scene_lib.resolve_lighting_state
        self.assertEqual(resolve("blue_hour", LIGHTING_STATES)["id"], "blue_hour")
        self.assertEqual(resolve("NIGHT", LIGHTING_STATES)["id"], "sodium_night")
        self.assertEqual(resolve("DAY", LIGHTING_STATES)["id"], "dusk_amber")  # no 'day' state: first state
        self.assertIsNone(resolve("unknown_state", LIGHTING_STATES))
        self.assertIsNone(resolve("NIGHT", []))


class TestWallFixtureAssetRejection(unittest.TestCase):
    """Fix 4: a desk mute box must not be built from a wall switch plate."""

    def test_is_wall_mounted_asset(self):
        self.assertTrue(is_wall_mounted_asset({"filename": "light_switch.glb", "tags": ["light", "prop", "switch"]}))
        self.assertTrue(is_wall_mounted_asset({"filename": "electrical_breaker_box.glb", "tags": ["box", "wall"]}))
        self.assertFalse(is_wall_mounted_asset({"filename": "office_phone.glb", "tags": ["desk", "phone"]}))

    def test_surface_mute_box_gets_no_wall_plate_asset(self):
        prompt = format_set_spec_prompt(SECOND_BELL_SPEC)
        mute_section = prompt.split("$MUTE_SWITCH_BOX", 1)[1].split("\n- $", 1)[0]
        self.assertIn("NO TABLETOP CATALOG ASSET", mute_section)
        self.assertNotIn("import_glb_asset('light_switch.glb'", mute_section)


class TestHeroPropSlots(unittest.TestCase):
    """Fix 5: surface props must sit where the spec says, from the zone actor's point of view."""

    def test_parse_position(self):
        self.assertEqual(parse_position("center_rear"), ("center", "rear"))
        self.assertEqual(parse_position("front_right"), ("right", "front"))
        self.assertEqual(parse_position("console_table"), (None, None))

    def test_expectations_skip_held_props_and_furniture_names(self):
        names = {e.blender_name for e in build_slot_expectations(SECOND_BELL_SPEC)}
        self.assertEqual(names, {"WAVEFORM_MONITOR", "SPEAKERPHONE", "MUTE_SWITCH_BOX", "ACOUSTIC_LOG_PAD", "MIXING_CONSOLE"})
        raw_writer_spec = {**SECOND_BELL_SPEC, "hero_props": [
            {"id": "$SPEAKERPHONE", "placement_type": "surface", "zone": "console_zone", "surface": "console_table"},
        ]}
        self.assertEqual(build_slot_expectations(raw_writer_spec), [])

    def test_mirrored_build_is_flagged(self):
        warnings = evaluate_slot_expectations(build_slot_expectations(SECOND_BELL_SPEC), BUILT_POSITIONS_MIRRORED)
        flagged = {w.split()[1] for w in warnings}
        self.assertEqual(flagged, {"$MIXING_CONSOLE", "$SPEAKERPHONE", "$MUTE_SWITCH_BOX"})
        self.assertTrue(all(w.startswith("HERO_PROP_SLOT_WARNING") for w in warnings))

    def test_build_matching_spec_passes(self):
        self.assertEqual(evaluate_slot_expectations(build_slot_expectations(SECOND_BELL_SPEC), BUILT_POSITIONS_PER_SPEC), [])

    def test_too_few_props_in_zone_is_not_judged(self):
        positions = {k: v for k, v in BUILT_POSITIONS_MIRRORED.items() if k in ("SPEAKERPHONE", "MUTE_SWITCH_BOX")}
        self.assertEqual(evaluate_slot_expectations(build_slot_expectations(SECOND_BELL_SPEC), positions), [])


class TestDeterministicFindings(unittest.TestCase):
    """Fixes 4, 5 & 8: blocking audit warnings fail a phase the image verifier passed."""

    def test_blocking_warning_fails_result_without_mutating_input(self):
        original = VerificationResult(passed=True, checks=[{"category": "PALETTE_MOOD", "status": "WARN", "details": "blown out"}], summary="ok")
        warnings = [
            "LIGHT_PROXIMITY_BLOWOUT_WARNING: Light 'Console_MuteAmber_Glow' (4.5W) is 0.030m from 'MUTE_SWITCH_BOX'",
            "PROP_OVERHANG_WARNING: Prop 'Prop_CONFESSION_SHEET' overhangs edge of 'Interrogation_Table' by 0.171m",
            "MATERIAL_COLLISION_WARNING: not blocking",
        ]
        merged = apply_deterministic_findings(original, warnings)
        self.assertFalse(merged.passed)
        self.assertIn("Console_MuteAmber_Glow", merged.issues_for_agent)
        self.assertIn("Prop_CONFESSION_SHEET", merged.issues_for_agent)
        self.assertNotIn("MATERIAL_COLLISION_WARNING", merged.issues_for_agent)
        self.assertTrue(original.passed)
        self.assertEqual(len(original.checks), 1)

    def test_non_blocking_warnings_leave_result_unchanged(self):
        original = VerificationResult(passed=True, summary="ok")
        self.assertIs(apply_deterministic_findings(original, ["MATERIAL_COLLISION_WARNING: x"]), original)


class TestVerifierRetry(unittest.TestCase):
    """Fix 6: transient verifier errors are retried; a final failure is marked as skipped, not verified."""

    def setUp(self):
        from PIL import Image as PILImage
        self.tmp = tempfile.TemporaryDirectory()
        self.render = os.path.join(self.tmp.name, "render.png")
        PILImage.new("RGB", (8, 8)).save(self.render)

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, side_effects):
        client = mock.MagicMock()
        client.models.generate_content.side_effect = side_effects
        with mock.patch("google.genai.Client", return_value=client), \
                mock.patch.object(verify_scene_module, "backoff_delay_s", return_value=0.0):
            result = asyncio.run(verify_scene("spec", self.render, "", "", "fake-key", current_phase="1a"))
        return result, client

    def test_transient_errors_are_retried(self):
        ok = mock.MagicMock()
        ok.text = '{"checks": [], "summary": "Phase 1a (Shell & Major Assets) ok", "passed": true}'
        result, client = self._run([Exception("503 UNAVAILABLE deadline expired"), ok])
        self.assertEqual(client.models.generate_content.call_count, 2)
        self.assertTrue(result.passed)
        self.assertFalse(result.skipped)

    def test_exhausted_retries_mark_result_skipped(self):
        errors = [Exception("503 UNAVAILABLE")] * verify_scene_module.MAX_VERIFY_ATTEMPTS
        result, client = self._run(errors)
        self.assertEqual(client.models.generate_content.call_count, verify_scene_module.MAX_VERIFY_ATTEMPTS)
        self.assertTrue(result.skipped)

    def test_non_transient_error_is_not_retried(self):
        result, client = self._run([ValueError("invalid api key")])
        self.assertEqual(client.models.generate_content.call_count, 1)
        self.assertTrue(result.skipped)

    def test_backoff_grows_exponentially_with_jitter(self):
        for attempt in (1, 2, 3):
            delay = verify_scene_module.backoff_delay_s(attempt, base_s=2.0)
            self.assertGreaterEqual(delay, 2.0 * 2 ** (attempt - 1) * 0.5)
            self.assertLessEqual(delay, 2.0 * 2 ** (attempt - 1))

    def test_empty_message_timeout_errors_are_retried(self):
        import httpx

        ok = mock.MagicMock()
        ok.text = '{"checks": [], "summary": "Phase 1a (Shell & Major Assets) ok", "passed": true}'
        result, client = self._run([httpx.ReadTimeout(""), asyncio.TimeoutError(), ok])
        self.assertEqual(client.models.generate_content.call_count, 3)
        self.assertTrue(result.passed)
        self.assertFalse(result.skipped)

    def test_client_http_timeout_ms_and_stalled_call_wait_for_timeout(self):
        import threading

        self.assertGreaterEqual(verify_scene_module.VERIFY_TIMEOUT_S, 60)

        ok = mock.MagicMock()
        ok.text = '{"checks": [], "summary": "Phase 1a (Shell & Major Assets) ok", "passed": true}'

        stop_evt = threading.Event()
        calls = {"n": 0}

        def _stalled_then_ok(*_args, **_kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                stop_evt.wait(0.25)
            return ok

        client = mock.MagicMock()
        client.models.generate_content.side_effect = _stalled_then_ok

        try:
            with mock.patch("google.genai.Client", return_value=client) as mock_client_cls, \
                    mock.patch.object(verify_scene_module, "VERIFY_TIMEOUT_S", 0.03), \
                    mock.patch.object(verify_scene_module, "VERIFY_ASYNC_GRACE_S", 0.02), \
                    mock.patch.object(verify_scene_module, "backoff_delay_s", return_value=0.0):
                result = asyncio.run(verify_scene("spec", self.render, "", "", "fake-key", current_phase="1a"))
        finally:
            stop_evt.set()

        self.assertTrue(result.passed)
        self.assertFalse(result.skipped)
        self.assertEqual(client.models.generate_content.call_count, 2)
        self.assertEqual(mock_client_cls.call_args.kwargs["http_options"]["timeout"], 30)


class TestAuthoritativeSetSpecDimensions(unittest.TestCase):
    """P0 Step 2: explicit SetSpec dimensions_m stay authoritative over archetype union maxima."""

    def setUp(self):
        self.manifest = {
            "interrogation_room_2p": {
                "description": "Tight 2-person interrogation",
                "room_size_m": [3.0, 3.5, 2.7],
                "zone_requirements": [
                    {"slot_id": "ACTOR_A", "posture": "seated", "zone_tags": ["single_seated"]}
                ],
            },
            "restaurant_2p_table": {
                "description": "Large dining room",
                "room_size_m": [8.0, 8.0, 3.0],
                "zone_requirements": [
                    {"slot_id": "ACTOR_A", "posture": "seated", "zone_tags": ["single_seated"]}
                ],
            },
        }

    def test_preserves_explicit_dimensions_and_clamps_zone_hints(self):
        spec = {
            "set_id": "customs_holding_room",
            "dimensions_m": [4.2, 4.8, 2.9],
            "zones": [
                {"id": "door_zone", "posture": "standing", "position_hint": [3.5, -3.5, 0.0]},
            ],
        }
        out = normalize_set_spec_dimensions(spec, ["restaurant_2p_table"], self.manifest)
        self.assertEqual(out["dimensions_m"], [4.2, 4.8, 2.9])
        self.assertTrue(out.get("explicit_dimensions"))
        self.assertLessEqual(abs(out["zones"][0]["position_hint"][0]), 4.2 / 2.0 - 0.35 + 1e-6)
        self.assertLessEqual(abs(out["zones"][0]["position_hint"][1]), 4.8 / 2.0 - 0.35 + 1e-6)

    def test_inflate_flag_expands_to_archetype_minimums(self):
        spec = {"set_id": "customs_holding_room", "dimensions_m": [4.2, 4.8, 2.7]}
        out = normalize_set_spec_dimensions(
            spec, ["restaurant_2p_table"], self.manifest, inflate_to_archetypes=True
        )
        self.assertEqual(out["dimensions_m"], [8.0, 8.0, 3.0])

    def test_system_prompt_uses_authoritative_dims(self):
        prompt = get_system_prompt_with_archetypes(
            ["restaurant_2p_table"], self.manifest, authoritative_dims=[4.2, 4.8, 2.9]
        )
        self.assertIn("Authoritative SetSpec Room Sizing", prompt)
        self.assertIn("Width (X): 4.2m", prompt)
        self.assertNotIn("Width (X): at least 8.0m", prompt)

    def test_compliance_allows_smaller_explicit_dims_with_warning(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            manifest_path = os.path.join(tmp, "manifest.json")
            set_path = os.path.join(tmp, "set.metadata.json")
            with open(manifest_path, "w", encoding="utf-8") as f:
                json.dump(self.manifest, f)
            set_payload = {
                "set_id": "customs_holding_room",
                "dimensions_m": [4.2, 4.8, 2.9],
                "compatible_archetypes": ["restaurant_2p_table"],
                "action_zones": [{"name": "detective_seat_zone", "archetype_tags": ["single_seated"]}],
            }
            with open(set_path, "w", encoding="utf-8") as f:
                json.dump(set_payload, f)

            failed = validate_compliance(set_path, manifest_path, ["restaurant_2p_table"], explicit_dimensions=False)
            self.assertFalse(failed["passed"])

            passed = validate_compliance(set_path, manifest_path, ["restaurant_2p_table"], explicit_dimensions=True)
            self.assertTrue(passed["passed"])
            self.assertIn("Warning", passed["report"])


class _Vec3:
    """Minimal pure-Python 3D vector matching mathutils.Vector for headless unit tests."""

    def __init__(self, coords=(0.0, 0.0, 0.0)):
        c = list(coords)
        self.x, self.y, self.z = float(c[0]), float(c[1]), float(c[2])

    def __iter__(self):
        yield self.x
        yield self.y
        yield self.z

    def copy(self):
        return _Vec3((self.x, self.y, self.z))

    def __add__(self, other):
        return _Vec3((self.x + other.x, self.y + other.y, self.z + other.z))

    def __sub__(self, other):
        return _Vec3((self.x - other.x, self.y - other.y, self.z - other.z))

    def __neg__(self):
        return _Vec3((-self.x, -self.y, -self.z))

    def __mul__(self, scalar):
        return _Vec3((self.x * scalar, self.y * scalar, self.z * scalar))

    def __truediv__(self, scalar):
        return _Vec3((self.x / scalar, self.y / scalar, self.z / scalar))

    @property
    def length(self):
        import math
        return math.sqrt(self.x ** 2 + self.y ** 2 + self.z ** 2)

    def normalized(self):
        ln = self.length
        return _Vec3((self.x / ln, self.y / ln, self.z / ln)) if ln > 1e-9 else _Vec3()

    def dot(self, other):
        return self.x * other.x + self.y * other.y + self.z * other.z

    def to_track_quat(self, *_args):
        m = mock.MagicMock()
        m.to_euler.return_value = (0.0, 0.0, 0.0)
        return m


class _MatIdentity:
    def __init__(self, translation=None, rot_fn=None):
        self.translation = translation or _Vec3()
        self._rot_fn = rot_fn or (lambda v: _Vec3(v))

    def __matmul__(self, v):
        return self._rot_fn(v)

    def to_3x3(self):
        return _MatIdentity(rot_fn=self._rot_fn)


class TestMetadataAndCameraRigFixes(unittest.TestCase):
    """P0 Steps 3 & 4: clean action-zone extraction, mirror backdrop guards, and conversational camera rigs."""

    def _make_empty(self, name, loc, props=None):
        import types as _types
        props = dict(props or {})
        obj = _types.SimpleNamespace(
            name=name,
            type="EMPTY",
            location=_Vec3(loc),
            matrix_world=_MatIdentity(translation=_Vec3(loc)),
            parent=None,
            users_collection=[],
            get=lambda k, default=None: props.get(k, default),
            __getitem__=lambda _self, k: props[k],
            __contains__=lambda _self, k: k in props,
        )
        return obj

    def test_camera_rigs_pair_detective_and_suspect_without_back_corner_theft(self):
        import camera_rigs
        import types as _types

        floor_box = [(-2.1, -2.4, 0.0), (2.1, 2.4, 0.0)]
        floor_obj = _types.SimpleNamespace(
            name="Floor",
            type="MESH",
            bound_box=floor_box,
            matrix_world=_MatIdentity(),
        )
        zones_objs = [
            self._make_empty("back_corner_zone", (-1.6, 1.8, 0.0), {"is_action_zone": True, "facing_deg": 180.0}),
            self._make_empty("Baffle_East_1_Anchor", (2.0, 0.5, 1.4), {}),
            self._make_empty("detective_seat_zone", (0.0, 1.05, 0.0), {"is_action_zone": True, "facing_deg": 180.0, "archetype_tags": '["single_seated"]'}),
            self._make_empty("door_zone", (1.6, -1.8, 0.0), {"is_action_zone": True, "facing_deg": 0.0}),
            self._make_empty("standing_over_table_zone", (0.85, 0.85, 0.0), {"is_action_zone": True, "facing_deg": 180.0}),
            self._make_empty("suspect_seat_zone", (0.0, -1.05, 0.0), {"is_action_zone": True, "facing_deg": 0.0, "archetype_tags": '["single_seated"]'}),
        ]

        class _FakeCamObj:
            def __init__(self, name, cam_data):
                self.name = name
                self.type = "CAMERA"
                self.data = cam_data
                self.location = _Vec3()
                self.rotation_euler = (0.0, 0.0, 0.0)
                self._props = {}

            def get(self, k, default=None):
                return self._props.get(k, default)

            def __setitem__(self, k, v):
                self._props[k] = v

            def __getitem__(self, k):
                return self._props[k]

        def _new_cam_obj(name, cam_data):
            return _FakeCamObj(name, cam_data)

        class _ObjList(list):
            def get(self, name):
                for item in self:
                    if item.name == name:
                        return item
                return None

            def new(self, name, cam_data):
                return _new_cam_obj(name, cam_data)

            def remove(self, item, do_unlink=True):
                super().remove(item)

        obj_list = _ObjList([floor_obj] + zones_objs)
        cam_coll = _types.SimpleNamespace(name="05_Camera", objects=_types.SimpleNamespace(link=lambda o: obj_list.append(o)))

        fake_bpy = _types.SimpleNamespace(
            context=_types.SimpleNamespace(
                view_layer=_types.SimpleNamespace(update=lambda: None),
                scene=_types.SimpleNamespace(collection=_types.SimpleNamespace(children=_types.SimpleNamespace(link=lambda _c: None))),
            ),
            data=_types.SimpleNamespace(
                filepath="",
                collections=_types.SimpleNamespace(get=lambda n: cam_coll if n == "05_Camera" else None, new=lambda n: cam_coll),
                objects=obj_list,
                cameras=_types.SimpleNamespace(
                    new=lambda n: _types.SimpleNamespace(name=n, lens=50.0, sensor_width=36.0, sensor_height=24.0, users=1),
                    remove=lambda _c: None,
                ),
            ),
        )
        fake_mathutils = _types.SimpleNamespace(Vector=_Vec3)

        with mock.patch.object(camera_rigs, "bpy", fake_bpy), \
                mock.patch.object(camera_rigs, "mathutils", fake_mathutils, create=True), \
                mock.patch.object(camera_rigs, "Vector", _Vec3):
            created = camera_rigs.generate_action_zone_camera_kits()

        cam_names = [c["name"] for c in created]
        self.assertIn("CAM_detective_seat_to_suspect_seat_OTS", cam_names)
        self.assertIn("CAM_suspect_seat_to_detective_seat_OTS", cam_names)
        self.assertIn("CAM_detective_seat_suspect_seat_two_shot", cam_names)
        self.assertIn("CAM_standing_over_table_to_suspect_seat_OTS", cam_names)
        self.assertNotIn("CAM_back_corner_to_detective_seat_OTS", cam_names)
        self.assertFalse(any("Baffle" in n for n in cam_names))

        # Check wall margin (>= 0.35m from +/-2.1 X and +/-2.4 Y)
        for o in obj_list:
            if o.type == "CAMERA":
                self.assertLessEqual(abs(o.location.x), 2.1 - 0.35 + 1e-6)
                self.assertLessEqual(abs(o.location.y), 2.4 - 0.35 + 1e-6)

    def test_camera_rigs_get_room_bounds_ignores_exterior_corridor_pocket_floor(self):
        import camera_rigs
        import types as _types

        corridor_floor = _types.SimpleNamespace(
            name="Corridor_Pocket_Floor",
            type="MESH",
            users_collection=[_types.SimpleNamespace(name="07_Exterior")],
            bound_box=[(3.40, -0.80, -0.10), (4.50, 0.80, 0.0)],
            matrix_world=_MatIdentity(),
            get=lambda _k, default=None: default,
        )
        main_floor = _types.SimpleNamespace(
            name="Floor",
            type="MESH",
            users_collection=[_types.SimpleNamespace(name="01_Shell")],
            bound_box=[(-3.20, -3.88, -0.10), (3.20, 3.88, 0.0)],
            matrix_world=_MatIdentity(),
            get=lambda _k, default=None: default,
        )
        ceiling = _types.SimpleNamespace(
            name="Ceiling",
            type="MESH",
            users_collection=[_types.SimpleNamespace(name="01_Shell")],
            bound_box=[(-3.20, -3.88, 3.18), (3.20, 3.88, 3.28)],
            matrix_world=_MatIdentity(),
            get=lambda _k, default=None: default,
        )
        fake_bpy = _types.SimpleNamespace(
            data=_types.SimpleNamespace(objects=[corridor_floor, main_floor, ceiling]),
        )
        fake_mathutils = _types.SimpleNamespace(Vector=_Vec3)

        with mock.patch.object(camera_rigs, "bpy", fake_bpy), mock.patch.object(
            camera_rigs, "mathutils", fake_mathutils, create=True
        ):
            bounds = camera_rigs.get_room_bounds(margin=0.35)

        self.assertAlmostEqual(bounds[0], -2.85, places=4)
        self.assertAlmostEqual(bounds[1], 2.85, places=4)
        self.assertAlmostEqual(bounds[2], -3.53, places=4)
        self.assertAlmostEqual(bounds[3], 3.53, places=4)

    def test_backdrop_analyzer_flags_two_way_mirror_as_non_exterior_window(self):
        import backdrop_analyzer
        import types as _types

        mirror_hit_obj = _types.SimpleNamespace(name="North_Two_Way_Mirror_Glass")
        cam_mat = _MatIdentity(
            translation=_Vec3((0.0, -1.0, 1.3)),
            rot_fn=lambda v: _Vec3((v.x, -v.z, v.y)),
        )
        cam_obj = _types.SimpleNamespace(
            name="CAM_detective_seat_CU",
            type="CAMERA",
            data=_types.SimpleNamespace(lens=50.0, sensor_width=36.0, sensor_height=24.0),
            matrix_world=cam_mat,
        )
        fake_scene = _types.SimpleNamespace(
            ray_cast=lambda *_a, **_kw: (True, _Vec3((0.0, 2.4, 1.4)), _Vec3((0.0, -1.0, 0.0)), 0, mirror_hit_obj, None)
        )
        fake_bpy = _types.SimpleNamespace(
            context=_types.SimpleNamespace(evaluated_depsgraph_get=lambda: None, scene=fake_scene),
            data=_types.SimpleNamespace(objects=[cam_obj]),
        )
        with mock.patch.object(backdrop_analyzer, "bpy", fake_bpy), \
                mock.patch.object(backdrop_analyzer, "Vector", _Vec3):
            res = backdrop_analyzer.analyze_camera_backdrops()

        bd = res["CAM_detective_seat_CU"]
        self.assertEqual(bd["background_wall"], "North")
        self.assertFalse(bd["has_window"])
        self.assertFalse(bd["has_exterior_window"])
        self.assertTrue(bd["has_observation_mirror"])
        self.assertTrue(any("SOLID WINDOWLESS" in g for g in bd["hallucination_guards"]))
        self.assertTrue(any("TWO-WAY OBSERVATION MIRROR" in g for g in bd["hallucination_guards"]))


class TestCyclesViewportAndInterrogationPrompt(unittest.TestCase):
    """P1 Steps 6 & 7: Cycles-Fast default engine selection, held vs dynamic props, and interrogation prompt guards."""

    def test_resolve_default_render_engine_phases(self):
        from tools import resolve_default_render_engine

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SHOTS_RENDER_ENGINE", None)
            self.assertEqual(resolve_default_render_engine("phase1a_render.png"), "EEVEE")
            self.assertEqual(resolve_default_render_engine("phase2_arch.png"), "EEVEE")
            self.assertEqual(resolve_default_render_engine("phase3_lighting.png"), "CYCLES_FAST")
            self.assertEqual(resolve_default_render_engine("phase4_pbr.png"), "CYCLES_FAST")
            self.assertEqual(resolve_default_render_engine("final_render.png"), "CYCLES")
            self.assertEqual(resolve_default_render_engine("phase3_lighting.png", engine="eevee"), "EEVEE")

    def test_customs_holding_prompt_separates_held_and_dynamic_props_and_blocks_windows(self):
        holding_spec = {
            "set_id": "customs_holding_room",
            "layout_blueprint": "police_interrogation_room",
            "slug": "INT. CUSTOMS HOLDING ROOM - NIGHT",
            "description": "A windowless airport customs detention room with painted cinderblock and a two-way observation mirror.",
            "dimensions_m": [6.4, 7.76, 3.18],
            "explicit_dimensions": True,
            "walls": {
                "north": "Two-way observation mirror in steel bezel",
                "south": "Heavy commercial steel security door with wire-glass vision lite",
            },
            "zones": [
                {"id": "detective_seat_zone", "posture": "seated", "facing": "north"},
                {"id": "suspect_seat_zone", "posture": "seated", "facing": "south"},
            ],
            "hero_props": [
                {
                    "id": "SIGNING_PEN",
                    "prompt": "heavy black ballpoint pen",
                    "placement": {"type": "held", "character": "BEN"},
                    "role": "hero",
                },
                {
                    "id": "CONFESSION_SHEET",
                    "prompt": "printed customs voluntary statement waiver form",
                    "placement": {"type": "surface", "zone": "suspect_seat_zone", "surface": "center"},
                    "role": "solving_clue",
                },
                {
                    "id": "TOURBILLON_POUCH",
                    "prompt": "velvet watch pouch with orange custody tag",
                    "placement": {"type": "surface", "zone": "detective_seat_zone", "surface": "right"},
                    "clue": True,
                },
            ],
            "lighting": {"key": "overhead recessed fluorescent troffer", "contrast": "4:1"},
        }
        prompt = format_set_spec_prompt(holding_spec)

        pen_section = prompt.split("$SIGNING_PEN", 1)[1].split("\n- $", 1)[0]
        self.assertIn("HELD BY CHARACTER — DO NOT MODEL IN SET", pen_section)
        self.assertNotIn("MANDATORY CATALOG ASSET", pen_section)

        sheet_section = prompt.split("$CONFESSION_SHEET", 1)[1].split("\n- $", 1)[0]
        self.assertIn("generate_document_texture", sheet_section)
        self.assertIn("register_dynamic_prop('CONFESSION_SHEET'", sheet_section)

        pouch_section = prompt.split("$TOURBILLON_POUCH", 1)[1].split("\n\n", 1)[0]
        self.assertIn("register_dynamic_prop('TOURBILLON_POUCH'", pouch_section)

        self.assertIn("add_interrogation_table", prompt)
        self.assertIn("add_institutional_metal_chair", prompt)
        self.assertIn("door_style='commercial_steel'", prompt)
        self.assertIn("two_way_mirror_mat", prompt)
        self.assertIn("WINDOWLESS INTERIOR ROOM: Do NOT build exterior windows", prompt)


class TestPolishPassFixes(unittest.TestCase):
    """P1.1 polish regressions uncovered by the live customs_holding_room build."""

    def test_previs_strips_held_props_from_reference_spec(self):
        import previs

        raw_spec = {
            "set_id": "customs_holding_room",
            "layout_blueprint": "police_interrogation_room",
            "hero_props": [
                {"id": "CONFESSION_SHEET", "placement": {"type": "surface", "zone": "suspect_seat_zone"}},
                {"id": "SIGNING_PEN", "placement": {"type": "held", "character": "BEN"}},
                {"id": "COFFEE_CUP", "placement": {"type": "held", "character": "PRIYA"}},
                {"id": "LEATHER_SATCHEL", "placement": {"type": "floor", "zone": "detective_seat_zone"}},
            ],
        }
        filtered_spec, excluded_held = previs.prepare_set_spec_for_previs(raw_spec)
        kept_ids = [hp["id"] for hp in filtered_spec["hero_props"]]
        self.assertEqual(kept_ids, ["CONFESSION_SHEET", "LEATHER_SATCHEL"])
        self.assertEqual(excluded_held, ["SIGNING_PEN", "COFFEE_CUP"])
        # Input spec must not be mutated
        self.assertEqual(len(raw_spec["hero_props"]), 4)

    def test_hero_prop_without_clue_or_role_still_registers_as_dynamic_prop(self):
        spec = {
            "set_id": "customs_holding_room",
            "dimensions_m": [6.4, 7.76, 3.18],
            "zones": [{"id": "suspect_seat_zone", "posture": "seated", "facing": "north"}],
            "hero_props": [
                {
                    "id": "CONFESSION_SHEET",
                    "prompt": "Single white legal-size institutional voluntary statement form.",
                    "placement": {"type": "surface", "zone": "suspect_seat_zone", "surface": "center"},
                },
                {
                    "id": "WAVEFORM_MONITOR",
                    "prompt": "Dual-channel rackmount monitor.",
                    "placement": {"type": "surface", "zone": "suspect_seat_zone", "surface": "rear"},
                },
            ],
        }
        prompt = format_set_spec_prompt(spec)
        sheet_section = prompt.split("$CONFESSION_SHEET", 1)[1].split("\n- $", 1)[0]
        self.assertIn("register_dynamic_prop('CONFESSION_SHEET'", sheet_section)
        self.assertNotIn("white_dresser.glb", sheet_section)
        mon_section = prompt.split("$WAVEFORM_MONITOR", 1)[1]
        self.assertNotIn("register_dynamic_prop('WAVEFORM_MONITOR'", mon_section)

    def test_light_proximity_ignores_luminaire_cage_and_backside_of_spot(self):
        from main import evaluate_light_proximity_warnings

        lights = [
            {
                "name": "Cinematic_Interrogation_Cone",
                "type": "SPOT",
                "energy": 145.0,
                "loc": (0.14, 0.0, 2.16),
                "forward": (0.0, 0.0, -1.0),
                "spot_size_rad": 0.98,
            },
            {
                "name": "Console_MuteAmber_Glow",
                "type": "POINT",
                "energy": 4.5,
                "loc": (0.55, 1.05, 0.78),
                "forward": (0.0, 0.0, -1.0),
                "spot_size_rad": 3.14159,
            },
        ]
        boxes = [
            {
                "name": "Conduit_CageRibBot_4",
                "bounds": (0.13, 0.15, -0.095, 0.095, 2.29, 2.30),
                "collections": ["03_Lighting"],
                "visible_shadow": False,
            },
            {
                "name": "MUTE_SWITCH_BOX",
                "bounds": (0.50, 0.60, 1.00, 1.10, 0.72, 0.75),
                "collections": ["04_Furniture"],
                "visible_shadow": True,
            },
        ]
        warnings = evaluate_light_proximity_warnings(lights, boxes)
        self.assertEqual(len(warnings), 1)
        self.assertIn("Console_MuteAmber_Glow", warnings[0])
        self.assertIn("MUTE_SWITCH_BOX", warnings[0])

    def test_backdrop_analyzer_resolves_parent_semantic_names_and_filters_gltf_noise(self):
        import backdrop_analyzer
        import types as _types

        pouch_root = _types.SimpleNamespace(name="Prop_TOURBILLON_POUCH", parent=None, get=lambda k, d=None: "TOURBILLON_POUCH" if k == "prop_id" else d)
        sleeve_child = _types.SimpleNamespace(name="Vinyl_Sleeve_Trim", parent=pouch_root, get=lambda k, d=None: d)

        door_root = _types.SimpleNamespace(name="Door_East_Security", parent=None, get=lambda k, d=None: d)
        door_slab = _types.SimpleNamespace(name="Door_East_Security_SteelSlab_Bottom", parent=door_root, get=lambda k, d=None: d)

        gltf_noise = _types.SimpleNamespace(name="defaultmaterial", parent=None, get=lambda k, d=None: d)
        prim_box = _types.SimpleNamespace(name="Box", parent=None, get=lambda k, d=None: d)

        self.assertEqual(backdrop_analyzer.resolve_semantic_feature_name(sleeve_child), "tourbillon_pouch")
        self.assertEqual(backdrop_analyzer.resolve_semantic_feature_name(door_slab), "door_east_security")
        self.assertEqual(backdrop_analyzer.resolve_semantic_feature_name(gltf_noise), "")
        self.assertEqual(backdrop_analyzer.resolve_semantic_feature_name(prim_box), "")

    def test_finalize_grounds_wall_features_on_set_spec_walls(self):
        import finalize

        spec_walls = {
            "north": "stained sage-green wall with horizontal two-way observation mirror",
            "south": "acoustic dampening panels above vintage cast-iron floor radiator",
            "east": "reinforced commercial steel security door with illuminated exit sign",
            "west": "charcoal acoustic dampening panels, electrical breaker box, and custody filing cabinet",
        }
        client = mock.MagicMock()
        resp = mock.MagicMock()
        resp.text = (
            '{"lighting_style":"harsh institutional fluorescent","lighting_preset":"cool_fluorescent_overhead",'
            '"summary":"s","description":"d","keywords":["interrogation"],"compatible_archetypes":["interrogation_room_2p"],'
            '"wall_features":{"north":"Two-way mirror","south":"Radiator and baffles","east":"Steel door","west":""}}'
        )
        client.models.generate_content.return_value = resp
        with mock.patch("google.genai.Client", return_value=client):
            meta = finalize.generate_cinematic_metadata("Customs interrogation box", "fake-key", spec_walls=spec_walls)

        sent_prompt = client.models.generate_content.call_args.kwargs["contents"]
        self.assertIn("vintage cast-iron floor radiator", sent_prompt)
        self.assertIn("NEVER copy fixtures from one cardinal wall onto another", sent_prompt)
        self.assertEqual(
            meta["wall_features"]["west"],
            "charcoal acoustic dampening panels, electrical breaker box, and custody filing cabinet",
        )

    def test_single_turn_verify_scene_and_finalize_disable_cache_writes_only_on_gemini4(self):
        import tempfile
        from PIL import Image
        import finalize
        import verify_scene as verify_scene_module

        with tempfile.TemporaryDirectory() as tmp:
            render_path = os.path.join(tmp, "render.png")
            img = Image.new("RGB", (64, 64), (40, 50, 60))
            for x in range(16, 48):
                for y in range(16, 48):
                    img.putpixel((x, y), (200, 210, 220))
            img.save(render_path)

            ok = mock.MagicMock()
            ok.text = '{"checks": [], "summary": "Phase 1a ok", "passed": true}'
            v_client = mock.MagicMock()
            v_client.models.generate_content.return_value = ok

            with mock.patch("google.genai.Client", return_value=v_client), \
                    mock.patch.dict(os.environ, {"GEMINI_THINKING_MODEL": "gemini-4-neon", "OVERLORD_DECISION_VERIFY": "0"}):
                res4 = asyncio.run(verify_scene_module.verify_scene("spec", render_path, "", "", "fake-key", current_phase="1a"))
            self.assertTrue(res4.passed)
            cfg4 = v_client.models.generate_content.call_args.kwargs["config"]
            self.assertEqual(cfg4.http_options.extra_body, {"cacheControl": {"mode": "OFF"}})

            with mock.patch("google.genai.Client", return_value=v_client), \
                    mock.patch.dict(os.environ, {"GEMINI_THINKING_MODEL": "gemini-helium", "OVERLORD_DECISION_VERIFY": "0"}):
                res3 = asyncio.run(verify_scene_module.verify_scene("spec", render_path, "", "", "fake-key", current_phase="1a"))
            self.assertTrue(res3.passed)
            cfg3 = v_client.models.generate_content.call_args.kwargs["config"]
            self.assertIsNone(cfg3.http_options)

        f_client = mock.MagicMock()
        f_resp = mock.MagicMock()
        f_resp.text = (
            '{"lighting_style":"neutral","lighting_preset":"cool_fluorescent_overhead",'
            '"summary":"s","description":"d","keywords":["room"],"compatible_archetypes":[],"wall_features":{}}'
        )
        f_client.models.generate_content.return_value = f_resp
        with mock.patch("google.genai.Client", return_value=f_client):
            finalize.generate_cinematic_metadata("room", "fake-key", model_name="gemini-helium")
            f_cfg4 = f_client.models.generate_content.call_args.kwargs["config"]
            self.assertEqual(f_cfg4.http_options.extra_body, {"cacheControl": {"mode": "OFF"}})

            finalize.generate_cinematic_metadata("room", "fake-key", model_name="gemini-helium")
            f_cfg3 = f_client.models.generate_content.call_args.kwargs["config"]
            self.assertIsNone(f_cfg3.http_options)


class PhaseP2PerformanceAndFinalizerTests(unittest.TestCase):
    def test_library_pbr_texture_copies_directly_without_make_seamless(self):
        import tools
        from PIL import Image

        with tempfile.TemporaryDirectory() as sdir:
            tool_map = {t.__name__: t for t in tools.create_tools(sdir, "blender")}
            gen_tex = tool_map["generate_diffusion_texture"]
            with mock.patch("comfyui_client.make_seamless") as mock_seamless, mock.patch(
                "comfyui_client.generate_texture"
            ) as mock_gen:
                rel = gen_tex("institutional green wall_paint finish", "holding_wall", seamless=True)

            self.assertEqual(rel, "textures/holding_wall_diffuse.png")
            mock_seamless.assert_not_called()
            mock_gen.assert_not_called()
            for suffix in ("diffuse", "normal", "roughness"):
                out_p = os.path.join(sdir, "textures", f"holding_wall_{suffix}.png")
                self.assertTrue(os.path.isfile(out_p), f"Missing copied library map: {out_p}")
                with Image.open(out_p) as im:
                    self.assertGreater(im.size[0], 0)

    def test_diffusion_texture_populates_and_hits_content_addressed_cache(self):
        import tools
        from PIL import Image

        def _fake_gen_tex(prompt, output_path, width=1024, height=1024):
            Image.new("RGB", (32, 32), color=(90, 110, 95)).save(output_path, "PNG")

        def _fake_seamless(in_path, out_path):
            import shutil as _sh
            _sh.copyfile(in_path, out_path)

        with tempfile.TemporaryDirectory() as cache_dir, tempfile.TemporaryDirectory() as sdir1, tempfile.TemporaryDirectory() as sdir2:
            with mock.patch.dict(os.environ, {"OVERLORD_TEXTURE_CACHE_DIR": cache_dir}):
                with mock.patch("comfyui_client.generate_texture", side_effect=_fake_gen_tex) as mock_gen, mock.patch(
                    "comfyui_client.make_seamless", side_effect=_fake_seamless
                ) as mock_seam:
                    t1 = {t.__name__: t for t in tools.create_tools(sdir1, "blender")}
                    rel1 = t1["generate_diffusion_texture"]("aged terrazzo mineral speckle", "terrazzo_a", seamless=True)
                    self.assertEqual(rel1, "textures/terrazzo_a_diffuse.png")
                    maps1 = t1["generate_material_maps"](rel1)
                    self.assertIn("MAPS_SUCCESS", maps1)
                    self.assertEqual(mock_gen.call_count, 1)
                    self.assertEqual(mock_seam.call_count, 1)

                    # Second session with identical prompt hits disk cache -> 0 new ComfyUI calls
                    t2 = {t.__name__: t for t in tools.create_tools(sdir2, "blender")}
                    rel2 = t2["generate_diffusion_texture"]("aged terrazzo mineral speckle", "terrazzo_b", seamless=True)
                    self.assertEqual(rel2, "textures/terrazzo_b_diffuse.png")
                    self.assertEqual(mock_gen.call_count, 1)
                    self.assertEqual(mock_seam.call_count, 1)
                    self.assertTrue(os.path.isfile(os.path.join(sdir2, "textures", "terrazzo_b_normal.png")))
                    self.assertTrue(os.path.isfile(os.path.join(sdir2, "textures", "terrazzo_b_roughness.png")))

    def test_per_turn_render_cap_blocks_second_render_and_resets_next_turn(self):
        import tools

        with tempfile.TemporaryDirectory() as sdir:
            with open(os.path.join(sdir, "session_scene.blend"), "wb") as bf:
                bf.write(b"BLENDER")
            tmap = {t.__name__: t for t in tools.create_tools(sdir, "blender")}
            render_fn = tmap["render_viewport"]

            def _fake_blender_render(cmd, **kwargs):
                out_png = cmd[cmd.index("--") + 1]
                with open(out_png, "wb") as pf:
                    pf.write(b"\x89PNG\r\n")
                return mock.MagicMock(returncode=0, stdout="ok")

            tools.reset_session_turn_state(sdir)
            with mock.patch("subprocess.run", side_effect=_fake_blender_render) as mock_run:
                r1 = render_fn("", "phase1_a.png", "EEVEE")
                self.assertIn("RENDER_SUCCESS", r1)
                self.assertEqual(mock_run.call_count, 1)

                r2 = render_fn("", "phase1_b.png", "EEVEE")
                self.assertIn("RENDER_CAP_REACHED", r2)
                self.assertEqual(mock_run.call_count, 1)

                # Next turn resets the cap
                tools.reset_session_turn_state(sdir)
                r3 = render_fn("", "phase2_a.png", "EEVEE")
                self.assertIn("RENDER_SUCCESS", r3)
                self.assertEqual(mock_run.call_count, 2)

    def test_finalize_set_runs_single_blender_subprocess_and_composites_contact_sheet(self):
        import json
        import finalize
        from PIL import Image

        with tempfile.TemporaryDirectory() as tmp_ws, tempfile.TemporaryDirectory() as sdir:
            with open(os.path.join(sdir, "session_scene.blend"), "wb") as bf:
                bf.write(b"BLENDER")
            with open(os.path.join(sdir, "set_spec.json"), "w", encoding="utf-8") as sf:
                json.dump(
                    {
                        "set_id": "unit_test_holding_room",
                        "dimensions_m": [4.5, 5.2, 2.9],
                        "zones": [{"id": "suspect_seat_zone", "posture": "seated", "facing": "north"}],
                    },
                    sf,
                )

            def _fake_single_pass(cmd, **kwargs):
                extra = cmd[cmd.index("--") + 1 :]
                if len(extra) >= 2 and extra[1]:
                    panel_dir = extra[1]
                    panels = []
                    for idx in range(6):
                        p_png = os.path.join(panel_dir, f"panel_{idx}.png")
                        Image.new("RGB", (640, 360), color=(30 + idx * 20, 50, 60)).save(p_png, "PNG")
                        panels.append({"index": idx, "camera": f"CAM_{idx}", "lens_mm": 35.0, "path": p_png})
                    with open(os.path.join(panel_dir, "panels.json"), "w", encoding="utf-8") as pf:
                        json.dump(panels, pf)
                meta_json = json.dumps(
                    {
                        "dimensions_m": [4.5, 5.2, 2.9],
                        "action_zones": [
                            {
                                "name": "suspect_seat_zone",
                                "blender_name": "suspect_seat_zone",
                                "aliases": ["suspect_seat_zone"],
                                "archetype_tags": ["single_seated"],
                                "facing_deg": 0.0,
                                "location": [0.0, -0.8, 0.0],
                            }
                        ],
                        "hero_props": [],
                        "cameras": ["CAM_master_wide", "CAM_master_reverse"],
                        "camera_descriptors": [{"name": "CAM_master_wide", "type": "MASTER", "lens_mm": 24.0}],
                        "camera_backdrops": {},
                    }
                )
                return mock.MagicMock(returncode=0, stdout=f"METADATA_START\n{meta_json}\nMETADATA_END\n", stderr="")

            with mock.patch.object(finalize, "workspace_dir", tmp_ws), mock.patch(
                "subprocess.run", side_effect=_fake_single_pass
            ) as mock_sub:
                out_json = finalize.finalize_set(
                    "unit_test_holding_room",
                    sdir,
                    "Institutional customs holding room",
                    api_key=None,
                    target_archetypes=["interrogation_room_2p"],
                    render_coverage_sheet=True,
                )

            self.assertEqual(mock_sub.call_count, 1)
            self.assertTrue(os.path.isfile(out_json))
            sheet_path = os.path.join(sdir, "coverage_contact_sheet.png")
            self.assertTrue(os.path.isfile(sheet_path))
            with Image.open(sheet_path) as sheet_im:
                self.assertEqual(sheet_im.size, (1920, 720))

    def test_classify_set_readiness_and_refinalize_existing_set(self):
        import importlib.util
        import json
        import finalize

        ws_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
        cat_script = os.path.join(ws_root, "blender", "generate_set_catalog.py")
        spec = importlib.util.spec_from_file_location("generate_set_catalog", cat_script)
        cat_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cat_mod)

        # Tier classification checks without workspace file IO
        legacy = cat_mod.classify_set_readiness({"set_id": "warehouse", "action_zones": [{"name": "z1"}]})
        self.assertEqual(legacy["readiness_tier"], "legacy_procedural")

        early = cat_mod.classify_set_readiness(
            {
                "set_id": "diner",
                "blend_path": "blender/sets/diner.blend",
                "cameras": [{"name": "CAM_1"}],
                "camera_backdrops": {},
                "action_zones": [{"name": "z1"}],
            }
        )
        self.assertEqual(early["readiness_tier"], "early_overlord")

        refinalized = cat_mod.classify_set_readiness(
            {
                "set_id": "diner",
                "blend_path": "blender/sets/diner.blend",
                "cameras": [{"name": "CAM_1"}],
                "camera_backdrops": {"CAM_1": {"background_wall": "North"}},
                "action_zones": [{"name": "z1", "location": [0, 0, 0], "facing_deg": 0.0}],
                "dynamic_props": [{"prop_id": "MUG"}],
                "refinalized_from_legacy": True,
            }
        )
        self.assertEqual(refinalized["readiness_tier"], "early_overlord")

        modern = cat_mod.classify_set_readiness(
            {
                "set_id": "authority_hq_audit_floor",
                "blend_path": "blender/sets/authority_hq_audit_floor.blend",
                "cameras": [{"name": "CAM_1"}],
                "camera_backdrops": {"CAM_1": {"background_wall": "North"}},
                "action_zones": [{"name": "z1", "location": [0, 0, 0], "facing_deg": 0.0, "chair_object": "Chair"}],
                "dynamic_props": [{"prop_id": "FILE"}],
            }
        )
        self.assertEqual(modern["readiness_tier"], "modern")

        # Re-finalize dry-run and mocked execution on an isolated temp directory
        with tempfile.TemporaryDirectory() as tmp_sets, tempfile.TemporaryDirectory() as tmp_bk:
            blend_p = os.path.join(tmp_sets, "mock_diner.blend")
            json_p = os.path.join(tmp_sets, "mock_diner.json")
            with open(blend_p, "wb") as bf:
                bf.write(b"FAKE_BLEND")
            with open(json_p, "w", encoding="utf-8") as jf:
                json.dump(
                    {
                        "set_id": "mock_diner",
                        "blend_path": blend_p,
                        "summary": "Retro chrome diner",
                        "description": "Original curated description",
                        "keywords": ["diner", "retro"],
                        "lighting_style": "warm tungsten",
                        "lighting_preset": "warm_indoors",
                        "compatible_archetypes": ["restaurant_2p_table"],
                        "wall_features": {"north": "glass windows", "south": "kitchen pass", "east": "booths", "west": "counter"},
                        "action_zones": [{"name": "booth_N_zone"}],
                        "cameras": [{"name": "CAM_old"}],
                    },
                    jf,
                )

            dry = finalize.refinalize_existing_set("mock_diner", sets_dir=tmp_sets, backup_dir=tmp_bk, dry_run=True)
            self.assertTrue(dry["dry_run"])
            self.assertEqual(dry["current_tier"], "early_overlord")
            self.assertEqual(os.listdir(tmp_bk), [])

            fake_phys = {
                "dimensions_m": [9.4, 8.4, 3.4],
                "action_zones": [
                    {
                        "name": "booth_N_zone",
                        "blender_name": "booth_N_zone",
                        "aliases": ["booth_N_zone"],
                        "archetype_tags": ["single_seated"],
                        "facing_deg": 180.0,
                        "location": [1.0, 2.0, 0.0],
                    }
                ],
                "hero_props": [],
                "camera_descriptors": [{"name": "CAM_booth_N_CU", "type": "CU", "lens_mm": 65.0}],
                "camera_backdrops": {"CAM_booth_N_CU": {"background_wall": "North", "has_window": True}},
            }
            with mock.patch.object(finalize, "finalize_blend_in_single_pass", return_value=fake_phys) as mock_pass:
                res = finalize.refinalize_existing_set("mock_diner", sets_dir=tmp_sets, backup_dir=tmp_bk, dry_run=False)

            self.assertEqual(mock_pass.call_count, 1)
            self.assertTrue(res["refinalized_from_legacy"])
            self.assertEqual(res["camera_backdrops_count"], 1)
            self.assertTrue(any(fn.endswith(".blend") for fn in os.listdir(tmp_bk)))
            self.assertTrue(any(fn.endswith(".json") for fn in os.listdir(tmp_bk)))

            updated = json.loads(open(json_p, encoding="utf-8").read())
            self.assertEqual(updated["summary"], "Retro chrome diner")
            self.assertEqual(updated["description"], "Original curated description")
            self.assertEqual(updated["camera_backdrops"]["CAM_booth_N_CU"]["background_wall"], "North")
            self.assertTrue(updated["refinalized_from_legacy"])

    def test_lighting_preset_fallback_and_multi_episode_prop_budgeting(self):
        import importlib
        fake_bpy = types.ModuleType("bpy")
        fake_mathutils = types.ModuleType("mathutils")
        with mock.patch.dict(sys.modules, {"bpy": fake_bpy, "mathutils": fake_mathutils}):
            scene_lib = importlib.import_module("scene_lib")
            self.assertEqual(
                scene_lib.resolve_lighting_preset("warm_amber_luxury_night"),
                ("luxury_warm_night", True),
            )
            self.assertEqual(
                scene_lib.resolve_lighting_preset("moody_walnut_desk_lamp"),
                ("moody_desk_lamp", True),
            )
            self.assertEqual(
                scene_lib.resolve_lighting_preset("vintage_brass_elevator"),
                ("elevator_brass_dim", True),
            )
            self.assertEqual(
                scene_lib.resolve_lighting_preset("oak_booth_alcove_night"),
                ("intimate_dining_booth", True),
            )
            for legacy in (
                "hospital_clinical",
                "domestic_warm",
                "courtroom_institutional",
                "warehouse_industrial",
                "neutral_daylight",
                "fbi_listening_post",
                "emergency_dispatch",
                "interrogation_box",
                "noir_diner",
            ):
                resolved, _ = scene_lib.resolve_lighting_preset(legacy)
                self.assertEqual(resolved, legacy)

        import previs
        merged_spec = {
            "set_id": "penthouse_salon",
            "merged_episode_count": 6,
            "dimensions_m": [7.5, 6.0, 3.2],
            "zones": [{"id": "supper_table_zone", "posture": "seated", "furniture": "dining table with chairs"}],
            "hero_props": [
                {"id": "SPEAKERPHONE", "prompt": "black speakerphone unit on sideboard", "placement": {"type": "surface", "zone": "supper_table_zone"}, "episode_appearances": 1},
                {"id": "ESCROW_DEED", "prompt": "formal legal document", "placement": {"type": "surface", "zone": "supper_table_zone"}, "series_persists": True, "episode_appearances": 4},
                {"id": "TRAY", "prompt": "polished silver serving tray", "placement": {"type": "surface", "zone": "supper_table_zone"}, "episode_appearances": 3},
                {"id": "FOUNTAIN_PEN", "prompt": "black fountain pen", "placement": {"type": "surface", "zone": "supper_table_zone"}, "series_persists": True, "episode_appearances": 2},
                {"id": "PHOTO_CL", "prompt": "framed photograph in silver frame", "placement": {"type": "surface", "zone": "supper_table_zone"}, "episode_appearances": 2},
                {"id": "MAGNIFYING_GLASS", "prompt": "brass magnifying glass", "placement": {"type": "surface", "zone": "supper_table_zone"}, "episode_appearances": 2},
                {"id": "LEDGER", "prompt": "bound leather ledger", "placement": {"type": "surface", "zone": "supper_table_zone"}, "episode_appearances": 3},
                {"id": "WINE_GLASS", "prompt": "crystal champagne flute", "placement": {"type": "surface", "zone": "supper_table_zone"}, "episode_appearances": 2},
                {"id": "EP5_USB_DRIVE", "prompt": "brushed steel USB drive", "placement": {"type": "surface", "zone": "supper_table_zone"}, "episode_appearances": 1},
                {"id": "EP6_TEASPOON", "prompt": "silver teaspoon", "placement": {"type": "surface", "zone": "supper_table_zone"}, "episode_appearances": 1},
                {"id": "VELVET_SALVER", "prompt": "small velvet salver", "placement": {"type": "held", "character": "SIMONE"}, "episode_appearances": 1},
            ],
        }
        filtered, excluded = previs.prepare_set_spec_for_previs(merged_spec)
        kept_ids = {p["id"] for p in filtered["hero_props"]}
        self.assertEqual(excluded, ["VELVET_SALVER"])
        self.assertLessEqual(len(filtered["hero_props"]), 8)
        self.assertIn("SPEAKERPHONE", kept_ids)
        self.assertIn("ESCROW_DEED", kept_ids)
        self.assertNotIn("EP5_USB_DRIVE", kept_ids)
        self.assertNotIn("EP6_TEASPOON", kept_ids)

        prompt_text = format_set_spec_prompt(merged_spec)
        self.assertIn("OMITTED 2 EPISODE-EPHEMERAL PROP(S)", prompt_text)
        self.assertIn("$EP5_USB_DRIVE", prompt_text)
        self.assertIn("serving_tray.glb", prompt_text)
        self.assertIn("wine_glass.glb", prompt_text)
        self.assertIn("ledger.glb", prompt_text)
        self.assertIn("magnifying_glass.glb", prompt_text)
        self.assertIn("picture_frame.glb", prompt_text)
        self.assertIn("fountain_pen.glb", prompt_text)


if __name__ == "__main__":
    unittest.main()


