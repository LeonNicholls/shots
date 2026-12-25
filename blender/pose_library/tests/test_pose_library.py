"""Automated tests for blender/pose_library (Phases 0-3, 30-pose pilot)."""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

POSE_LIB_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = POSE_LIB_DIR.parent.parent
RIG_PROFILE_PATH = POSE_LIB_DIR / "rig_profile.json"
MANIFEST_PATH = POSE_LIB_DIR / "pilot_manifest.json"
EXTRACTED_DIR = POSE_LIB_DIR / "extracted"
PRESETS_DIR = POSE_LIB_DIR / "presets"
CATALOG_PATH = POSE_LIB_DIR / "pose_catalog.json"
BLENDER_BIN = Path("/home/leon/blender-5.3.0-linux-x64/blender")


def _load_json(path: Path) -> dict | list:
    return json.loads(path.read_text(encoding="utf-8"))


def test_pilot_manifest_integrity():
    manifest = _load_json(MANIFEST_PATH)
    assert isinstance(manifest, list)
    assert len(manifest) == 28
    ids = [e["pose_id"] for e in manifest]
    assert len(set(ids)) == 28, "Duplicate pose_id detected"
    assert "lying_curled_on_side" not in ids
    assert "kneeling_crouch_one_hand_down" not in ids
    for entry in manifest:
        assert entry["description"].strip(), f"Empty description on {entry['pose_id']}"
        assert entry["layer"] in ("full_body", "upper_body")
        assert entry["base_posture"] in ("standing", "sitting", "lying", "kneeling", "any")
        for vk in ("front", "three_quarter", "side"):
            img_path = REPO_ROOT / entry["views"][vk]
            assert img_path.is_file(), f"Missing image {img_path}"


def test_extracted_3d_skeletons_invariants_and_handedness():
    rig = _load_json(RIG_PROFILE_PATH)
    seg = rig["segments"]
    manifest = _load_json(MANIFEST_PATH)

    bone_pairs = [
        ("l_shoulder", "l_elbow", seg["upperarm_len"]),
        ("r_shoulder", "r_elbow", seg["upperarm_len"]),
        ("l_elbow", "l_wrist", seg["forearm_len"]),
        ("r_elbow", "r_wrist", seg["forearm_len"]),
        ("l_hip", "l_knee", seg["thigh_len"]),
        ("r_hip", "r_knee", seg["thigh_len"]),
        ("l_knee", "l_ankle", seg["shin_len"]),
        ("r_knee", "r_ankle", seg["shin_len"]),
    ]

    for entry in manifest:
        pid = entry["pose_id"]
        ext = _load_json(EXTRACTED_DIR / f"{pid}.3d.json")
        j3d = ext["joints_3d"]
        for name, coords in j3d.items():
            assert len(coords) == 3
            assert all(math.isfinite(c) for c in coords), f"Non-finite {name} in {pid}"

        for a, b, target_len in bone_pairs:
            d = float(np.linalg.norm(np.array(j3d[b]) - np.array(j3d[a])))
            rel_err = abs(d - target_len) / target_len
            assert rel_err <= 0.06, f"{pid} bone {a}-{b} length {d:.3f} vs {target_len:.3f} ({rel_err:.1%})"

    # Handedness spot-checks grounded in manifest descriptions:
    # 1. sitting_ankle_on_knee: "The right ankle rests on the left knee."
    ankle_pose = _load_json(EXTRACTED_DIR / "sitting_ankle_on_knee.3d.json")["joints_3d"]
    d_r_ankle_to_l_knee = float(np.linalg.norm(np.array(ankle_pose["r_ankle"]) - np.array(ankle_pose["l_knee"])))
    d_l_ankle_to_r_knee = float(np.linalg.norm(np.array(ankle_pose["l_ankle"]) - np.array(ankle_pose["r_knee"])))
    assert d_r_ankle_to_l_knee < d_l_ankle_to_r_knee, (
        f"Mirror flip in sitting_ankle_on_knee: r_ankle->l_knee={d_r_ankle_to_l_knee:.3f}m "
        f"vs l_ankle->r_knee={d_l_ankle_to_r_knee:.3f}m"
    )

    # 2. standing_pointing_forward: "The right arm extends fully toward the camera... left arm hangs down"
    point_pose = _load_json(EXTRACTED_DIR / "standing_pointing_forward.3d.json")["joints_3d"]
    # Character facing -Y -> raised/extended right wrist is higher (Z) and further forward (-Y) than left wrist
    assert point_pose["r_wrist"][2] > point_pose["l_wrist"][2] + 0.15, (
        f"Mirror flip in standing_pointing_forward: r_wrist.z={point_pose['r_wrist'][2]:.3f} "
        f"vs l_wrist.z={point_pose['l_wrist'][2]:.3f}"
    )

    # 3. upper_phone_to_ear: "The right hand is raised to the ear."
    phone_pose = _load_json(EXTRACTED_DIR / "upper_phone_to_ear.3d.json")["joints_3d"]
    assert phone_pose["r_wrist"][2] > phone_pose["l_wrist"][2] + 0.15, (
        f"Mirror flip in upper_phone_to_ear: r_wrist.z={phone_pose['r_wrist'][2]:.3f} "
        f"vs l_wrist.z={phone_pose['l_wrist'][2]:.3f}"
    )


def test_presets_schema_and_layer_isolation():
    manifest = _load_json(MANIFEST_PATH)
    leg_or_root = {"root", "spine05", "left_knee_ik", "left_foot_ik", "right_knee_ik", "right_foot_ik"}
    required_keys = {
        "schema_version", "pose_id", "stem", "category", "title", "description",
        "layer", "base_posture", "canonical_rig", "hip_z", "ground_offset_z",
        "bones", "ik_targets_arm", "ik_targets_chest", "hand_curl", "tags",
    }

    for entry in manifest:
        pid = entry["pose_id"]
        preset = _load_json(PRESETS_DIR / f"{pid}.json")
        assert required_keys.issubset(preset.keys()), f"Missing keys in {pid}"
        assert preset["schema_version"] == 1
        assert preset["canonical_rig"] == "standing_neutral_01.blend"
        assert preset["layer"] == entry["layer"]

        for bn, spec in preset["bones"].items():
            for field in ("loc", "rot_xyz"):
                if field in spec:
                    assert all(math.isfinite(x) for x in spec[field]), f"Non-finite {bn}.{field} in {pid}"

        if preset["layer"] == "upper_body":
            overlap = leg_or_root.intersection(preset["bones"].keys())
            assert not overlap, f"upper_body preset {pid} must not override {overlap}"

        fc = preset.get("finger_curls")
        assert fc and set(fc.keys()) >= {"left", "right"}, f"Missing finger_curls in {pid}"
        for side in ("left", "right"):
            assert len(fc[side]) == 5 and all(0.0 <= float(c) <= 1.0 for c in fc[side]), (
                f"Invalid finger_curls[{side}] in {pid}: {fc[side]}"
            )
        fs = preset.get("finger_spread")
        hs = preset.get("hand_style")
        assert fs and set(fs.keys()) >= {"left", "right"}, f"Missing finger_spread in {pid}"
        assert hs and set(hs.keys()) >= {"left", "right"}, f"Missing hand_style in {pid}"
        for side in ("left", "right"):
            assert 0.0 <= float(fs[side]) <= 1.0, f"Invalid finger_spread[{side}] in {pid}: {fs[side]}"
            assert isinstance(hs[side], str) and hs[side], f"Invalid hand_style[{side}] in {pid}"

    # Pointing gesture check: right index extended, middle/ring/pinky curled tightly
    pt_fc = _load_json(PRESETS_DIR / "standing_pointing_forward.json")["finger_curls"]["right"]
    assert pt_fc[1] < 0.25 and all(c > 0.65 for c in pt_fc[2:]), (
        f"standing_pointing_forward right finger curls invalid: {pt_fc}"
    )
    # Typing, hand-over-mouth, and adjusting-glasses checks
    typing_preset = _load_json(PRESETS_DIR / "sitting_typing_at_desk.json")
    assert typing_preset["hand_style"]["left"] == "typing"
    assert typing_preset["hand_style"]["right"] == "typing"
    mouth_preset = _load_json(PRESETS_DIR / "upper_hand_over_mouth.json")
    assert mouth_preset["finger_spread"]["right"] >= 0.9
    glasses_fc = _load_json(PRESETS_DIR / "upper_adjusting_glasses.json")["finger_curls"]["right"]
    assert glasses_fc[1] < 0.30 and all(c > 0.75 for c in glasses_fc[2:]), (
        f"upper_adjusting_glasses right finger curls invalid: {glasses_fc}"
    )


def test_catalog_and_contact_sheets():
    catalog = _load_json(CATALOG_PATH)
    pilot_manifest = _load_json(MANIFEST_PATH)
    assert catalog["schema_version"] == 1
    assert catalog["total_poses"] >= 100
    assert len(catalog["poses"]) == catalog["total_poses"]
    counts = catalog["counts"]
    assert counts["rejected"] == 0
    assert sum(counts.values()) == catalog["total_poses"]
    assert len(catalog["contact_sheets"]) >= 1
    for rel in catalog["contact_sheets"]:
        p = REPO_ROOT / rel
        assert p.is_file(), f"Missing contact sheet {p}"
        im = Image.open(p)
        assert im.size[0] >= 1000 and im.size[1] >= 500

    by_id = {e["pose_id"]: e for e in catalog["poses"]}
    for pilot_entry in pilot_manifest:
        assert pilot_entry["pose_id"] in by_id, f"Pilot pose missing from catalog: {pilot_entry['pose_id']}"

    for e in catalog["poses"]:
        preset_path = REPO_ROOT / e["preset_path"]
        assert preset_path.is_file(), f"Missing preset {preset_path}"
        preset = _load_json(preset_path)
        assert preset["schema_version"] == 1 and preset["pose_id"] == e["pose_id"]
        if e["qa_status"] == "verified":
            assert e["metrics"]["max_penetration_m"] < 0.020, (
                f"Verified pose {e['pose_id']} has excessive penetration: {e['metrics']['max_penetration_m']}"
            )
    for pid in ("standing_hand_on_chin", "standing_hands_clasped_in_front"):
        assert by_id[pid]["metrics"]["max_penetration_m"] < 0.020, (
            f"{pid} penetration too high: {by_id[pid]['metrics']['max_penetration_m']}"
        )
    for pid in ("upper_phone_to_ear", "standing_shrugging_shoulders"):
        assert by_id[pid]["metrics"]["max_wrist_bend_deg"] <= 55.0, (
            f"{pid} wrist bend too high: {by_id[pid]['metrics']['max_wrist_bend_deg']}"
        )


@pytest.mark.skipif(not BLENDER_BIN.is_file(), reason="Blender 5.3.0 not accessible in this environment")
def test_headless_blender_roundtrip():
    probe = [
        "standing_neutral_stance",
        "standing_arms_crossed",
        "sitting_ankle_on_knee",
        "sitting_typing_at_desk",
        "sitting_chin_on_hand",
        "sitting_elbows_on_knees",
        "upper_arms_folded",
        "upper_adjusting_glasses",
        "lying_flat_and_still",
        "kneeling_one_knee_down",
    ]
    expr = f"""
import bpy, json, sys
from pathlib import Path
from mathutils import Vector
sys.path.insert(0, {str(POSE_LIB_DIR)!r})
from pose_applier import apply_pose_preset, load_pose_preset, reset_mpfb_pose
import solve_mpfb_pose as S

def inner_palm(arm, side):
    w = arm.pose.bones[f'wrist.{{side}}'].head
    m2 = arm.pose.bones[f'metacarpal2.{{side}}'].tail
    m3 = arm.pose.bones[f'metacarpal3.{{side}}'].tail
    m4 = arm.pose.bones[f'metacarpal4.{{side}}'].tail
    vh = (m3 - w).normalized()
    va = (m2 - m4).normalized()
    return (vh.cross(va) if side == 'L' else va.cross(vh)).normalized()

bpy.ops.wm.open_mainfile(filepath={str(REPO_ROOT / 'blender/humans/standing_neutral_01.blend')!r})
arm = bpy.data.objects['Human.rig']
mesh = bpy.data.objects['Human']
vg_kind = S._classify_mesh_polygons(mesh, arm)
for pid in {probe!r}:
    preset = load_pose_preset(Path({str(PRESETS_DIR)!r}) / f'{{pid}}.json')
    reset_mpfb_pose(arm, layer='full_body')
    apply_pose_preset(arm, preset, layer='auto')
    # Ensure upper_body does not disturb root or leg IK bones
    if preset['layer'] == 'upper_body':
        assert arm.pose.bones['root'].location.length < 1e-6
        assert arm.pose.bones['left_foot_ik'].location.length < 1e-6
    for bn, tgt in preset['ik_targets_arm'].items():
        if bn.endswith('_hand_ik'):
            wrist_name = 'wrist.L' if bn.startswith('left') else 'wrist.R'
            err = (arm.pose.bones[wrist_name].head - Vector(tgt)).length
            assert err < 0.04, f'{{pid}} {{wrist_name}} err={{err:.4f}}'
        elif bn.endswith('_elbow_ik'):
            el_name = 'upperarm02.L' if bn.startswith('left') else 'upperarm02.R'
            err = (arm.pose.bones[el_name].tail - Vector(tgt)).length
            assert err < 0.04, f'{{pid}} {{el_name}} err={{err:.4f}}'
        elif preset['layer'] == 'full_body' and bn.endswith('_knee_ik'):
            kn_name = 'upperleg02.L' if bn.startswith('left') else 'upperleg02.R'
            err = (arm.pose.bones[kn_name].tail - Vector(tgt)).length
            assert err < 0.04, f'{{pid}} {{kn_name}} err={{err:.4f}}'
    if pid == 'sitting_chin_on_hand':
        pr = inner_palm(arm, 'R')
        assert pr.y > 0.30, f'sitting_chin_on_hand R palm not facing back into chin: {{pr}}'
    elif pid == 'sitting_elbows_on_knees':
        pl = inner_palm(arm, 'L')
        pr = inner_palm(arm, 'R')
        assert pl.x < -0.20 and pr.x > 0.20, f'sitting_elbows_on_knees palms not facing inward: L={{pl}} R={{pr}}'
    elif pid == 'lying_flat_and_still':
        zs = [arm.pose.bones[bn].head.z for bn in ('spine01', 'spine05', 'root', 'foot.L')]
        assert max(zs) - min(zs) < 0.08, f'lying_flat_and_still Z spread too high: {{zs}}'
    elif pid == 'sitting_ankle_on_knee':
        bb, _ = S._build_body_bvhtrees(mesh, vg_kind)
        for side in ('L', 'R'):
            tip = arm.pose.bones[f'finger3-3.{{side}}'].tail
            loc, _n, _i, dist = bb.find_nearest(tip)
            assert loc is not None and dist < 0.06, f'sitting_ankle_on_knee {{side}} fingertips too far from leg: {{dist:.4f}}'
    print('ROUNDTRIP_OK', pid)
"""
    res = subprocess.run(
        [str(BLENDER_BIN), "--background", "--python-expr", expr],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert res.returncode == 0, f"Blender roundtrip failed:\n{res.stdout}\n{res.stderr}"
    for pid in probe:
        assert f"ROUNDTRIP_OK {pid}" in res.stdout


@pytest.mark.skipif(not BLENDER_BIN.is_file(), reason="Blender 5.3.0 not accessible in this environment")
def test_headless_blender_phase4_integration(tmp_path):
    """Verify non-canonical sitting retargeting, spawner pose_id, timeline isolation, and director_setup.py."""
    expr = f"""
import bpy, json, sys
from pathlib import Path
from mathutils import Vector
sys.path.insert(0, {str(REPO_ROOT / 'blender')!r})
from neutral_actor_spawner import load_shots_pose_library, spawn_neutral_actor
_pl = load_shots_pose_library()
apply_pose_by_id = _pl.apply_pose_by_id
capture_baseline_pose = _pl.capture_baseline_pose
load_pose_preset = _pl.load_pose_preset
restore_baseline_pose = _pl.restore_baseline_pose

# 1. sitting_neutral.blend + upper_arms_folded (layer=upper_body) stays upright + restores cleanly
bpy.ops.wm.open_mainfile(filepath={str(REPO_ROOT / 'blender/humans/sitting_neutral.blend')!r})
arm = bpy.data.objects['Human.rig']
base_sp4 = arm.pose.bones['spine04'].rotation_euler.copy()
base_lh = arm.pose.bones['left_hand_ik'].head.copy()
apply_pose_by_id(arm, 'upper_arms_folded', layer='upper_body')
sp1 = arm.pose.bones['spine01'].head.copy()
lw = arm.pose.bones['wrist.L'].head.copy()
rw = arm.pose.bones['wrist.R'].head.copy()
assert sp1.y < 0.14, f'sitting upper_arms_folded reclined too far: spine01.y={{sp1.y:.3f}}'
assert lw.y < sp1.y - 0.12 and rw.y < sp1.y - 0.12, f'sitting upper_arms_folded wrists behind chest: sp1={{sp1.y:.3f}} lw={{lw.y:.3f}} rw={{rw.y:.3f}}'
restore_baseline_pose(arm, layer='full_body')
assert (Vector(arm.pose.bones['spine04'].rotation_euler) - Vector(base_sp4)).length < 1e-4
assert (arm.pose.bones['left_hand_ik'].head - base_lh).length < 1e-3
print('PHASE4_SITTING_UPPER_OK')

# 2. sitting_neutral.blend + sitting_ankle_on_knee (layer=full_body)
p_ank = apply_pose_by_id(arm, 'sitting_ankle_on_knee', layer='full_body')
assert 0.38 <= float(p_ank['seat_height_m']) <= 0.56, f'Bad seat_height_m: {{p_ank[\"seat_height_m\"]}}'
assert (arm.pose.bones['wrist.L'].head - Vector(p_ank['ik_targets_arm']['left_hand_ik'])).length < 0.04
assert (arm.pose.bones['wrist.R'].head - Vector(p_ank['ik_targets_arm']['right_hand_ik'])).length < 0.04
assert (arm.pose.bones['foot.R'].head - Vector(p_ank['ik_targets_arm']['right_foot_ik'])).length < 0.04
print('PHASE4_SITTING_FULL_OK')

# 3. spawn_neutral_actor(..., pose_id='standing_arms_crossed')
bpy.ops.wm.read_factory_settings(use_empty=True)
actor_root = spawn_neutral_actor(
    instance_name='Char_ALICE',
    posture='standing',
    location=(0.0, 0.0, 0.0),
    pose_id='standing_arms_crossed',
    character_id='ALICE',
    mannequin_color='red',
)
assert actor_root.get('pose_id') == 'standing_arms_crossed'
rig = next(c for c in actor_root.children_recursive if c.type == 'ARMATURE')
sp1_s = rig.pose.bones['spine01'].head
lw_s = rig.pose.bones['wrist.L'].head
rw_s = rig.pose.bones['wrist.R'].head
assert lw_s.x < 0.0 and rw_s.x > 0.0 and lw_s.y < sp1_s.y - 0.10, f'Spawned arms not crossed: lw={{lw_s}} rw={{rw_s}} sp1={{sp1_s}}'
print('PHASE4_SPAWNER_OK')

# 4. Multi-shot timeline isolation: posed -> baseline -> upper_phone_to_ear + head aim
bpy.ops.wm.open_mainfile(filepath={str(REPO_ROOT / 'blender/humans/standing_neutral_01.blend')!r})
arm2 = bpy.data.objects['Human.rig']
scene = bpy.context.scene
capture_baseline_pose(arm2)
base_lw_head = arm2.pose.bones['wrist.L'].head.copy()
apply_pose_by_id(arm2, 'standing_arms_crossed', frame=1, respect_head_aim=True)
apply_pose_by_id(arm2, 'standing_arms_crossed', frame=10, respect_head_aim=True)
restore_baseline_pose(arm2, layer='full_body', frame=11, respect_head_aim=True)
restore_baseline_pose(arm2, layer='full_body', frame=20, respect_head_aim=True)
apply_pose_by_id(arm2, 'upper_phone_to_ear', frame=21, respect_head_aim=True)
arm2.pose.bones['head'].rotation_mode = 'XYZ'
arm2.pose.bones['head'].rotation_euler = (0.0, 0.25, 0.0)
arm2.pose.bones['head'].keyframe_insert(data_path='rotation_euler', frame=21)
apply_pose_by_id(arm2, 'upper_phone_to_ear', frame=30, respect_head_aim=True)
scene.frame_set(15)
assert (arm2.pose.bones['wrist.L'].head - base_lw_head).length < 0.02, 'Pose bled into neutral frame 15'
scene.frame_set(25)
assert arm2.pose.bones['wrist.R'].head.z > arm2.pose.bones['spine01'].head.z + 0.10, 'Phone pose lost on frame 25'
assert abs(arm2.pose.bones['head'].rotation_euler.y - 0.25) < 0.05, 'Head aim clobbered on frame 25'
print('PHASE4_TIMELINE_OK')
"""
    res = subprocess.run(
        [str(BLENDER_BIN), "--background", "--python-exit-code", "1", "--python-expr", expr],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert res.returncode == 0, f"Phase 4 Blender integration failed:\n{res.stdout}\n{res.stderr}"
    for marker in ("PHASE4_SITTING_UPPER_OK", "PHASE4_SITTING_FULL_OK", "PHASE4_SPAWNER_OK", "PHASE4_TIMELINE_OK"):
        assert marker in res.stdout

    # 5. End-to-end director_setup.py smoke test writing strictly outside blender/sets & blender/humans
    out_dir = Path("/tmp/pose_phase4_smoke")
    out_dir.mkdir(parents=True, exist_ok=True)
    seq_path = out_dir / "director_sequence.json"
    staged_blend = out_dir / "boardroom_pose_smoke.blend"
    seq_payload = {
        "movie_id": "pose_phase4_smoke",
        "metadata": {"title": "Pose Smoke", "global_style": "naturalistic"},
        "characters": [
            {"id": "ALICE", "dna_prompt": "woman in blazer", "voice_ref_wav": "a.wav"},
            {"id": "BOB", "dna_prompt": "man in shirt", "voice_ref_wav": "b.wav"},
        ],
        "locations": [{"id": "loc1", "location_prompt": "conference boardroom"}],
        "scenes": [
            {
                "scene_id": "scene_01",
                "location_id": "loc1",
                "standing_set_id": "conference_boardroom",
                "beats": [
                    {"beat_id": "beat_1", "description": "Alice crosses her arms while Bob types."},
                    {"beat_id": "beat_2", "description": "Alice takes a phone call."},
                    {"beat_id": "beat_3", "description": "Both listen quietly."},
                ],
                "world_states": [
                    {
                        "beat_id": "beat_1",
                        "actors": {
                            "ALICE": {"character_id": "ALICE", "zone": "", "posture": "standing", "props_held": []},
                            "BOB": {"character_id": "BOB", "zone": "", "posture": "seated", "props_held": []},
                        },
                        "props": {},
                        "blocking_changed": False,
                    },
                    {
                        "beat_id": "beat_2",
                        "actors": {
                            "ALICE": {"character_id": "ALICE", "zone": "", "posture": "standing", "props_held": []},
                            "BOB": {"character_id": "BOB", "zone": "", "posture": "seated", "props_held": []},
                        },
                        "props": {},
                        "blocking_changed": False,
                    },
                    {
                        "beat_id": "beat_3",
                        "actors": {
                            "ALICE": {"character_id": "ALICE", "zone": "", "posture": "standing", "props_held": []},
                            "BOB": {"character_id": "BOB", "zone": "", "posture": "seated", "props_held": []},
                        },
                        "props": {},
                        "blocking_changed": False,
                    },
                ],
                "shots": [
                    {
                        "shot_id": "shot_001",
                        "beat": "beat_1",
                        "shot_type": "WS",
                        "subject": "ALICE",
                        "visual_details": "Alice stands with arms crossed while Bob types.",
                        "character_postures": {"ALICE": "standing", "BOB": "seated"},
                        "character_poses": {"ALICE": "standing_arms_crossed", "BOB": "sitting_typing_at_desk"},
                    },
                    {
                        "shot_id": "shot_002",
                        "beat": "beat_2",
                        "shot_type": "MCU",
                        "subject": "ALICE",
                        "visual_details": "Alice holds a phone to her ear.",
                        "character_postures": {"ALICE": "standing", "BOB": "seated"},
                        "character_poses": {"ALICE": "upper_phone_to_ear"},
                    },
                    {
                        "shot_id": "shot_003",
                        "beat": "beat_3",
                        "shot_type": "MS",
                        "subject": "BOB",
                        "visual_details": "Both pause and listen quietly.",
                        "character_postures": {"ALICE": "standing", "BOB": "seated"},
                    },
                ],
            }
        ],
    }
    seq_path.write_text(json.dumps(seq_payload, indent=2), encoding="utf-8")
    setup_res = subprocess.run(
        [
            str(BLENDER_BIN),
            "--background",
            "--python-exit-code",
            "1",
            "--python",
            str(REPO_ROOT / "blender/director_setup.py"),
            "--",
            "--sequence",
            str(seq_path),
            "--blend",
            str(REPO_ROOT / "blender/sets/conference_boardroom.blend"),
            "--out-dir",
            str(out_dir),
            "--save-as",
            str(staged_blend),
            "--skip-preview-renders",
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert setup_res.returncode == 0, f"director_setup.py smoke failed:\n{setup_res.stdout[-2500:]}\n{setup_res.stderr[-2500:]}"
    manifest = json.loads((out_dir / "setup_manifest.json").read_text(encoding="utf-8"))
    by_shot = {s["shot_id"]: s for s in manifest["shots_timeline"]}
    assert by_shot["shot_001"].get("character_poses") == {
        "ALICE": "standing_arms_crossed",
        "BOB": "sitting_typing_at_desk",
    }
    assert by_shot["shot_002"].get("character_poses") == {"ALICE": "upper_phone_to_ear"}
    assert "character_poses" not in by_shot["shot_003"]
    assert staged_blend.is_file()


def test_resolve_lying_surface_z_rules():
    """Verify lying furniture detection, explicit heights, and headboard rejection without Blender."""
    import sys

    blender_dir = str(REPO_ROOT / "blender")
    if blender_dir not in sys.path:
        sys.path.insert(0, blender_dir)
    import director_setup as ds

    class _Zone:
        def __init__(self, name, **props):
            self.name = name
            self._props = props

        def get(self, key, default=None):
            return self._props.get(key, default)

    # Non-bed zone returns floor_z unchanged (0.0 or raised platform)
    assert ds.resolve_lying_surface_z((0.0, 0.0, 0.0), _Zone("center_zone"), [], floor_z=0.0) == pytest.approx(0.0)
    assert ds.resolve_lying_surface_z((0.0, 0.0, 0.35), _Zone("stage_floor_zone"), [], floor_z=0.35) == pytest.approx(0.35)

    # Bed zone with explicit mattress_z / seat_pan_z
    assert ds.resolve_lying_surface_z((1.0, 1.0, 0.0), _Zone("bed_zone", mattress_z=0.54), [], floor_z=0.0) == pytest.approx(0.54)
    assert ds.resolve_lying_surface_z((1.0, 1.0, 0.0), _Zone("sofa_zone", seat_pan_z=0.46), [], floor_z=0.0) == pytest.approx(0.46)

    # Low obstacle box z_max <= 0.85 accepted
    low_sofa = [{"name": "VelvetSofa", "x_min": 0.5, "x_max": 2.5, "y_min": 0.5, "y_max": 1.4, "z_max": 0.54}]
    assert ds.resolve_lying_surface_z((1.0, 1.0, 0.0), _Zone("lounge_zone"), low_sofa, floor_z=0.0) == pytest.approx(0.54)

    # Tall headboard z_max = 1.25 rejected -> falls back to zone_loc.z (0.55) or default 0.52
    tall_bed = [{"name": "MasterBed", "x_min": 0.0, "x_max": 2.2, "y_min": 0.0, "y_max": 2.0, "z_max": 1.25}]
    assert ds.resolve_lying_surface_z((1.0, 1.0, 0.55), _Zone("bed_zone"), tall_bed, floor_z=0.0) == pytest.approx(0.55)
    assert ds.resolve_lying_surface_z((1.0, 1.0, 0.0), _Zone("bed_zone"), tall_bed, floor_z=0.0) == pytest.approx(0.52)


@pytest.mark.skipif(not BLENDER_BIN.is_file(), reason="Blender 5.3.0 not accessible in this environment")
def test_headless_blender_lying_eye_and_marker_pose_id():
    """Verify supine get_character_eye_loc() XY/Z accuracy and render_markers pose_id export."""
    expr = f"""
import bpy, math, sys
from mathutils import Vector
sys.path.insert(0, {str(REPO_ROOT / 'blender')!r})
import director_setup as ds
import render_markers as rm
from neutral_actor_spawner import spawn_neutral_actor

# 1. Supine eye loc stays near actual head (not clamped to hip XY or standing Z=2.13m)
bpy.ops.wm.read_factory_settings(use_empty=True)
actor = spawn_neutral_actor(
    instance_name='Char_HERO',
    posture='standing',
    location=(1.0, 2.0, 0.55),
    pose_id='lying_flat_and_still',
    character_id='HERO',
    mannequin_color='red',
)
actor['active_pose_id'] = 'lying_flat_and_still'
eye_with_prop = ds.get_character_eye_loc(actor, Vector((1.0, 2.0, 0.55)), 'standing')
xy_dist_1 = math.hypot(eye_with_prop.x - 1.0, eye_with_prop.y - 2.0)
assert xy_dist_1 > 0.45, f'Supine eye XY clamped with prop: {{eye_with_prop}} (dist={{xy_dist_1:.3f}})'
assert 0.60 <= eye_with_prop.z <= 0.90, f'Supine eye Z bad with prop: {{eye_with_prop.z:.3f}}'

# Simulate post-loop scrubbing where active_pose_id was overwritten/cleared
actor['active_pose_id'] = ''
eye_scrubbed = ds.get_character_eye_loc(actor, Vector((1.0, 2.0, 0.55)), 'standing')
xy_dist_2 = math.hypot(eye_scrubbed.x - 1.0, eye_scrubbed.y - 2.0)
assert xy_dist_2 > 0.45, f'Supine eye XY clamped when scrubbed: {{eye_scrubbed}} (dist={{xy_dist_2:.3f}})'
assert 0.60 <= eye_scrubbed.z <= 0.90, f'Supine eye Z bad when scrubbed: {{eye_scrubbed.z:.3f}}'
print('LYING_EYE_OK', round(xy_dist_1, 3), round(eye_with_prop.z, 3))

# 2. render_markers._build_characters_in_frame exports pose_id iff present
bpy.ops.object.camera_add(location=(1.0, -2.5, 1.4), rotation=(math.radians(82.0), 0.0, 0.0))
cam = bpy.context.active_object
chars_posed = rm._build_characters_in_frame(cam, shot_character_poses={{'HERO': 'standing_arms_crossed'}})
assert len(chars_posed) == 1, f'Expected 1 char, got {{chars_posed}}'
assert chars_posed[0].get('pose_id') == 'standing_arms_crossed', f'Missing pose_id: {{chars_posed[0]}}'

chars_unposed = rm._build_characters_in_frame(cam, shot_character_poses=None)
assert len(chars_unposed) == 1
assert 'pose_id' not in chars_unposed[0], f'Unexpected pose_id when unposed: {{chars_unposed[0]}}'
print('MARKER_POSE_ID_OK')
"""
    res = subprocess.run(
        [str(BLENDER_BIN), "--background", "--python-exit-code", "1", "--python-expr", expr],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert res.returncode == 0, f"Lying/marker Blender test failed:\n{res.stdout}\n{res.stderr}"
    assert "LYING_EYE_OK" in res.stdout
    assert "MARKER_POSE_ID_OK" in res.stdout


def test_narrative_p1_p4_defect_regressions():
    """Regression checks for the 15 p1-p4 visual defects and catalog-wide head/wrist invariants."""
    catalog = _load_json(CATALOG_PATH)
    by_id = {p["pose_id"]: p for p in catalog["poses"]}

    reported_15 = [
        "everyday_carrying_shopping_bags",
        "everyday_holding_backpack_strap",
        "everyday_picking_up_from_floor",
        "everyday_pulling_a_suitcase",
        "everyday_pushing_a_cart",
        "everyday_taking_a_selfie",
        "kneeling_folded_forward_on_knees",
        "kneeling_kneeling_arms_raised",
        "kneeling_kneeling_hands_pressed_together",
        "kneeling_kneeling_on_all_fours",
        "kneeling_kneeling_reaching_to_side",
        "kneeling_kneeling_shading_eyes",
        "kneeling_kneeling_twist_back",
        "kneeling_one_knee_chin_on_fist",
        "kneeling_one_knee_down",
    ]
    for pid in reported_15:
        assert pid in by_id, f"Reported pose missing from pose_catalog.json: {pid}"
        assert (PRESETS_DIR / f"{pid}.json").is_file(), f"Missing preset JSON for {pid}"

    # Zero inverted heads across all poses in pose_catalog.json
    bad_heads = []
    for pid in by_id:
        j = {k: np.array(v, dtype=np.float64) for k, v in _load_json(EXTRACTED_DIR / f"{pid}.3d.json")["joints_3d"].items()}
        sh_mid = 0.5 * (j["l_shoulder"] + j["r_shoulder"])
        torso_up = sh_mid - j["pelvis"]
        head_up = j["head"] - j["head_base"]
        dot = float(np.dot(head_up / np.linalg.norm(head_up), torso_up / np.linalg.norm(torso_up)))
        if dot < 0.25:
            bad_heads.append((pid, round(dot, 3)))
    assert not bad_heads, f"Inverted heads detected: {bad_heads}"

    # Forward torso bend invariants
    for pid in (
        "everyday_picking_up_from_floor",
        "everyday_pushing_a_cart",
        "kneeling_kneeling_on_all_fours",
        "kneeling_kneeling_reaching_to_side",
        "kneeling_folded_forward_on_knees",
    ):
        j = _load_json(EXTRACTED_DIR / f"{pid}.3d.json")["joints_3d"]
        assert j["chest"][1] < j["pelvis"][1] - 0.10, (
            f"{pid} torso is not bending forward: chest.y={j['chest'][1]:.3f}, pelvis.y={j['pelvis'][1]:.3f}"
        )

    # Natural knee hinge invariant (dot(cross(thigh, shin), pelvis_left) >= -0.025)
    for pid in (
        "kneeling_kneeling_arms_raised",
        "everyday_holding_backpack_strap",
        "everyday_picking_up_from_floor",
        "everyday_pushing_a_cart",
    ):
        j = {k: np.array(v, dtype=np.float64) for k, v in _load_json(EXTRACTED_DIR / f"{pid}.3d.json")["joints_3d"].items()}
        pelvis_left = j["l_hip"] - j["r_hip"]
        pelvis_left /= np.linalg.norm(pelvis_left)
        for s in ("l", "r"):
            thigh = j[f"{s}_knee"] - j[f"{s}_hip"]
            shin = j[f"{s}_ankle"] - j[f"{s}_knee"]
            hinge = float(np.dot(np.cross(thigh, shin), pelvis_left))
            assert hinge >= -0.025, f"{pid} {s}_knee hyperextended: hinge={hinge:.4f}"

    # Zero shoulder01 twist and <= 65 deg wrist twist across the entire catalog
    bad_shoulders = []
    high_twists = []
    for pid in by_id:
        pr = _load_json(PRESETS_DIR / f"{pid}.json")
        for bn in ("shoulder01.L", "shoulder01.R"):
            rot = (pr["bones"].get(bn) or {}).get("rot_xyz", [0.0, 0.0, 0.0])
            if max(abs(float(x)) for x in rot) > 1e-4:
                bad_shoulders.append((pid, bn, rot))
        twist = float(by_id[pid]["metrics"]["max_wrist_twist_deg"])
        if twist > 65.0:
            high_twists.append((pid, twist))
    assert not bad_shoulders, f"Non-zero shoulder01 twist found: {bad_shoulders[:5]}"
    assert not high_twists, f"High wrist twist (>65 deg) found: {high_twists[:5]}"

    # Single-view L/R swap recovery check on high_shelf
    assert float(by_id["everyday_reaching_a_high_shelf"]["metrics"]["reproj_rms_norm"]) <= 0.18

    # Shading eyes straight visor fingers & flush prayer palms checks
    shade = _load_json(PRESETS_DIR / "kneeling_kneeling_shading_eyes.json")
    assert all(c <= 0.12 for c in shade["finger_curls"]["right"]), shade["finger_curls"]["right"]
    assert shade["hand_style"]["right"] == "together", shade["hand_style"]
    prayer = _load_json(PRESETS_DIR / "kneeling_kneeling_hands_pressed_together.json")
    assert "palms_pressed_together" in (prayer.get("hand_hints") or {}).get("contacts", [])
    assert prayer["hand_style"]["left"] == "prayer" and prayer["hand_style"]["right"] == "prayer", prayer["hand_style"]
    wr_dist = float(np.linalg.norm(
        np.array(prayer["ik_targets_arm"]["left_hand_ik"]) - np.array(prayer["ik_targets_arm"]["right_hand_ik"])
    ))
    assert wr_dist <= 0.05, f"Prayer wrists drifted apart: {wr_dist:.4f}m"
    assert "unnatural_wrist" not in by_id["kneeling_kneeling_hands_pressed_together"]["qa_reasons"]

    # Chin-on-fist hand target stays near head_base in grounded space
    chin = _load_json(PRESETS_DIR / "kneeling_one_knee_chin_on_fist.json")
    chin_ext = _load_json(EXTRACTED_DIR / "kneeling_one_knee_chin_on_fist.3d.json")["joints_3d"]
    chin_hb = np.array(chin_ext["head_base"], dtype=np.float64) + np.array([0.0, 0.0, float(chin["ground_offset_z"])])
    assert float(np.linalg.norm(np.array(chin["ik_targets_arm"]["right_hand_ik"]) - chin_hb)) <= 0.23

    # Trailing heel lift on pushing_a_cart and flat planted front feet on one-knee poses
    cart = _load_json(PRESETS_DIR / "everyday_pushing_a_cart.json")
    l_z = float(cart["ik_targets_arm"]["left_foot_ik"][2])
    r_z = float(cart["ik_targets_arm"]["right_foot_ik"][2])
    assert abs(l_z - r_z) >= 0.03, f"Expected heel lift delta >= 0.03m on pushing_a_cart, got L={l_z:.3f} R={r_z:.3f}"

    for pid, foot_key in (
        ("kneeling_one_knee_down", "left_foot_ik"),
        ("kneeling_one_knee_chin_on_fist", "right_foot_ik"),
    ):
        preset = _load_json(PRESETS_DIR / f"{pid}.json")
        rx, ry, _rz = preset["bones"][foot_key]["rot_xyz"]
        assert abs(rx) <= 0.15 and abs(ry) <= 0.15, (
            f"{pid} planted {foot_key} not flat: rot_xyz={preset['bones'][foot_key]['rot_xyz']}"
        )

    # Wrist bend flag cleared on palms-flat kneeling poses
    for pid in (
        "kneeling_kneeling_leaning_back",
        "kneeling_kneeling_on_all_fours",
        "kneeling_kneeling_twist_back",
    ):
        assert "unnatural_wrist" not in by_id[pid]["qa_reasons"], f"{pid}: {by_id[pid]['qa_reasons']}"


def test_narrative_p5_p7_defect_regressions():
    """Regression checks for the 16 p5-p7 visual defects and kneeling_sitting_on_heels."""
    catalog = _load_json(CATALOG_PATH)
    by_id = {p["pose_id"]: p for p in catalog["poses"]}

    reported_16 = [
        "kneeling_sprinter_start_crouch",
        "kneeling_squat_hands_clasped",
        "kneeling_squat_heels_up",
        "kneeling_squat_hugging_shins",
        "kneeling_squat_reaching_forward",
        "lying_arms_behind_head",
        "lying_chin_on_hands",
        "lying_hugging_knees",
        "lying_knees_dropped_to_side",
        "lying_legs_up_the_wall",
        "lying_propped_on_both_elbows",
        "lying_propped_on_forearms",
        "lying_reading_on_stomach",
        "lying_side_with_top_knee_forward",
        "lying_starfish_spread",
        "sitting_back_turned_looking_over",
    ]
    for pid in reported_16:
        assert pid in by_id, f"Reported p5-p7 pose missing from pose_catalog.json: {pid}"
        assert (PRESETS_DIR / f"{pid}.json").is_file(), f"Missing preset JSON for {pid}"

    # Prayer hands on kneeling_squat_hands_clasped
    clasped = _load_json(PRESETS_DIR / "kneeling_squat_hands_clasped.json")
    assert clasped["hand_style"]["left"] == "prayer" and clasped["hand_style"]["right"] == "prayer"
    wr_dist = float(np.linalg.norm(
        np.array(clasped["ik_targets_arm"]["left_hand_ik"]) - np.array(clasped["ik_targets_arm"]["right_hand_ik"])
    ))
    assert wr_dist <= 0.05, f"kneeling_squat_hands_clasped wrists drifted apart: {wr_dist:.4f}m"

    # kneeling_sitting_on_heels restored to verified with instep-flat feet (not tucked toes)
    assert by_id["kneeling_sitting_on_heels"]["qa_status"] == "verified"
    sit_heels = _load_json(PRESETS_DIR / "kneeling_sitting_on_heels.json")
    for foot_key in ("left_foot_ik", "right_foot_ik"):
        ry = abs(float(sit_heels["bones"][foot_key]["rot_xyz"][1]))
        assert ry > 2.5, f"kneeling_sitting_on_heels {foot_key} flipped out of instep-flat: {sit_heels['bones'][foot_key]['rot_xyz']}"

    # kneeling_sprinter_start_crouch back toes tucked on floor
    sprinter = _load_json(PRESETS_DIR / "kneeling_sprinter_start_crouch.json")
    assert float(sprinter["ik_targets_arm"]["left_foot_ik"][2]) <= 0.25

    # kneeling_squat_hugging_shins forward-facing head (not flipped 180 deg)
    hug = _load_json(PRESETS_DIR / "kneeling_squat_hugging_shins.json")
    neck_head_y = sum(float(hug["bones"][bn]["rot_xyz"][1]) for bn in ("neck01", "neck02", "neck03", "head"))
    assert abs(neck_head_y) < 1.2, f"kneeling_squat_hugging_shins head yaw flipped: {neck_head_y:.3f}"

    # kneeling_squat_reaching_forward right foot aligned forward
    reach = _load_json(PRESETS_DIR / "kneeling_squat_reaching_forward.json")
    assert all(abs(float(v)) < 0.35 for v in reach["bones"]["right_foot_ik"]["rot_xyz"]), (
        f"kneeling_squat_reaching_forward right_foot_ik misaligned: {reach['bones']['right_foot_ik']['rot_xyz']}"
    )

    def _torso_frame(pid: str) -> tuple[dict[str, np.ndarray], np.ndarray, np.ndarray, np.ndarray]:
        j = {k: np.array(v, dtype=np.float64) for k, v in _load_json(EXTRACTED_DIR / f"{pid}.3d.json")["joints_3d"].items()}
        sh_l = j["l_shoulder"] - j["r_shoulder"]
        sh_l /= max(1e-8, float(np.linalg.norm(sh_l)))
        t_up = 0.5 * (j["l_shoulder"] + j["r_shoulder"]) - j["pelvis"]
        t_up /= max(1e-8, float(np.linalg.norm(t_up)))
        t_fwd = np.cross(sh_l, t_up)
        t_fwd /= max(1e-8, float(np.linalg.norm(t_fwd)))
        return j, sh_l, t_up, t_fwd

    # Supine poses face upward (+Z)
    for pid in (
        "lying_arms_behind_head",
        "lying_hugging_knees",
        "lying_knees_dropped_to_side",
        "lying_legs_up_the_wall",
        "lying_propped_on_both_elbows",
        "lying_starfish_spread",
    ):
        _j, _sh_l, _t_up, t_fwd = _torso_frame(pid)
        assert float(t_fwd[2]) > 0.25, f"{pid} not supine: torso_fwd.z={t_fwd[2]:.3f}"

    # Prone poses face downward (-Z)
    for pid in (
        "lying_chin_on_hands",
        "lying_propped_on_forearms",
        "lying_reading_on_stomach",
    ):
        _j, _sh_l, _t_up, t_fwd = _torso_frame(pid)
        assert float(t_fwd[2]) < -0.25, f"{pid} not prone: torso_fwd.z={t_fwd[2]:.3f}"

    # lying_chin_on_hands knees extend behind pelvis along -torso_up_h and head is upright
    jc, _sh_lc, t_upc, _t_fwdc = _torso_frame("lying_chin_on_hands")
    t_up_h = np.array([t_upc[0], t_upc[1], 0.0], dtype=np.float64)
    t_up_h /= max(1e-8, float(np.linalg.norm(t_up_h)))
    for s in ("l", "r"):
        proj = float(np.dot(jc[f"{s}_knee"] - jc["pelvis"], t_up_h))
        assert proj < -0.20, f"lying_chin_on_hands {s}_knee not behind pelvis: proj={proj:.3f}"
    assert float(jc["head"][2]) > float(jc["head_base"][2]), (
        f"lying_chin_on_hands head pitched down: head.z={jc['head'][2]:.3f}, head_base.z={jc['head_base'][2]:.3f}"
    )

    # lying_knees_dropped_to_side left knee stacked above right knee
    jk, _sh_lk, _t_upk, _t_fwdk = _torso_frame("lying_knees_dropped_to_side")
    assert float(jk["l_knee"][2]) > float(jk["r_knee"][2]) + 0.04

    # lying_side_with_top_knee_forward right-side lying with lowered left shoulder
    js, sh_ls, _t_ups, _t_fwds = _torso_frame("lying_side_with_top_knee_forward")
    assert float(sh_ls[2]) > 0.10, f"lying_side_with_top_knee_forward sh_left.z={sh_ls[2]:.3f}"
    assert float(js["l_shoulder"][2]) <= float(js["pelvis"][2]) + 0.22

    # sitting_back_turned_looking_over left hand resting on left thigh
    back_turned = _load_json(PRESETS_DIR / "sitting_back_turned_looking_over.json")
    assert "left_hand_on_thigh" in (back_turned.get("hand_hints") or {}).get("contacts", [])
    left_hand_z = float(back_turned["ik_targets_arm"]["left_hand_ik"][2]) + float(back_turned["ground_offset_z"])
    assert left_hand_z <= 0.72, f"sitting_back_turned_looking_over left hand too high: {left_hand_z:.3f}m"


def test_narrative_p7_p11_defect_regressions():
    """Regression checks for the 11 visual defects reported on p7 and p9-p11."""
    catalog = _load_json(CATALOG_PATH)
    by_id = {p["pose_id"]: p for p in catalog["poses"]}

    reported_11 = [
        "lying_starfish_spread",
        "sitting_leaning_on_armrest",
        "sitting_perched_on_edge",
        "sitting_seated_hands_behind_head",
        "sitting_sitting_sideways",
        "standing_arms_crossed",
        "standing_arms_outstretched_wide",
        "standing_arms_raised_in_v",
        "standing_bent_over_hands_on_knees",
        "standing_classic_contrapposto",
        "standing_fists_at_sides",
    ]
    for pid in reported_11:
        assert pid in by_id, f"Reported p7-p11 pose missing from pose_catalog.json: {pid}"
        assert (PRESETS_DIR / f"{pid}.json").is_file(), f"Missing preset JSON for {pid}"

    # lying_starfish_spread head aligned with supine body (no chin-on-chest tuck)
    sf = _load_json(PRESETS_DIR / "lying_starfish_spread.json")
    sf_nx = sum(float(sf["bones"][bn]["rot_xyz"][0]) for bn in ("neck01", "neck02", "neck03", "head"))
    assert abs(sf_nx) < 0.25, f"lying_starfish_spread neck+head rot_x too large: {sf_nx:.3f}"

    # sitting_leaning_on_armrest left hand cupped against left temple (not right_hand_to_temple)
    la = _load_json(PRESETS_DIR / "sitting_leaning_on_armrest.json")
    la_ext = _load_json(EXTRACTED_DIR / "sitting_leaning_on_armrest.3d.json")
    la_contacts = (la_ext.get("hand_hints") or {}).get("contacts", [])
    assert "left_hand_to_temple" in la_contacts and "right_hand_to_temple" not in la_contacts
    la_hb = np.array(la_ext["joints_3d"]["head_base"], dtype=np.float64) + np.array([0.0, 0.0, float(la["ground_offset_z"])])
    la_dist = float(np.linalg.norm(np.array(la["ik_targets_arm"]["left_hand_ik"], dtype=np.float64) - la_hb))
    assert la_dist <= 0.16, f"sitting_leaning_on_armrest left hand too far from head_base: {la_dist:.3f}m"

    # sitting_perched_on_edge thighs nearly parallel to floor
    pe = _load_json(PRESETS_DIR / "sitting_perched_on_edge.json")
    pe_ext = _load_json(EXTRACTED_DIR / "sitting_perched_on_edge.3d.json")["joints_3d"]
    pe_hip_z = 0.5 * (float(pe_ext["l_hip"][2]) + float(pe_ext["r_hip"][2])) + float(pe["ground_offset_z"])
    pe_kn_z = 0.5 * (float(pe["ik_targets_arm"]["left_knee_ik"][2]) + float(pe["ik_targets_arm"]["right_knee_ik"][2]))
    assert (pe_hip_z - pe_kn_z) <= 0.08, f"sitting_perched_on_edge thighs sloped too steeply: {pe_hip_z - pe_kn_z:.3f}m"

    # sitting_seated_hands_behind_head crossed right foot aligned with shin (not upturned)
    bh = _load_json(PRESETS_DIR / "sitting_seated_hands_behind_head.json")
    assert abs(float(bh["bones"]["right_foot_ik"]["rot_xyz"][1])) < 1.8

    # sitting_sitting_sideways left hand flat and parallel to seat
    sw = _load_json(PRESETS_DIR / "sitting_sitting_sideways.json")
    assert "left_hand_flat_on_seat" in (sw.get("hand_hints") or {}).get("contacts", [])
    assert sw["hand_style"]["left"] == "together"
    assert float(by_id["sitting_sitting_sideways"]["metrics"]["max_wrist_bend_deg"]) <= 60.0

    # standing_arms_crossed uniform right-hand finger curl
    ac = _load_json(PRESETS_DIR / "standing_arms_crossed.json")
    ac_r = ac["finger_curls"]["right"][1:]
    assert (max(ac_r) - min(ac_r)) <= 0.15, f"standing_arms_crossed right fingers uneven: {ac_r}"

    # standing_arms_outstretched_wide straight-on torso (zero twist)
    ow = _load_json(PRESETS_DIR / "standing_arms_outstretched_wide.json")
    assert abs(float(ow["bones"]["root"]["rot_xyz"][2])) < 0.12
    ow_sp_y = sum(float(ow["bones"][bn]["rot_xyz"][1]) for bn in ("spine05", "spine04", "spine03", "spine02", "spine01"))
    assert abs(ow_sp_y) < 0.12

    # standing_arms_raised_in_v head tilted back looking upward
    rv = _load_json(PRESETS_DIR / "standing_arms_raised_in_v.json")
    rv_nx = sum(float(rv["bones"][bn]["rot_xyz"][0]) for bn in ("neck01", "neck02", "neck03", "head"))
    assert rv_nx < -0.55, f"standing_arms_raised_in_v head not tilted back: {rv_nx:.3f}"

    # standing_bent_over_hands_on_knees both hands resting directly on kneecaps
    bk = _load_json(PRESETS_DIR / "standing_bent_over_hands_on_knees.json")
    for s in ("left", "right"):
        d = float(np.linalg.norm(
            np.array(bk["ik_targets_arm"][f"{s}_hand_ik"]) - np.array(bk["ik_targets_arm"][f"{s}_knee_ik"])
        ))
        assert d <= 0.14, f"standing_bent_over_hands_on_knees {s} hand off knee: {d:.3f}m"

    # standing_classic_contrapposto & standing_fists_at_sides left palm facing inward, low twist
    for pid in ("standing_classic_contrapposto", "standing_fists_at_sides"):
        pr = _load_json(PRESETS_DIR / f"{pid}.json")
        assert abs(float(pr["bones"]["left_hand_ik"]["rot_xyz"][1])) < 1.2
        assert float(by_id[pid]["metrics"]["max_wrist_twist_deg"]) <= 65.0


def test_narrative_p12_p13_defect_regressions():
    """Regression checks for the 8 visual defects reported on p12-p13."""
    catalog = _load_json(CATALOG_PATH)
    by_id = {p["pose_id"]: p for p in catalog["poses"]}

    reported_8 = [
        "standing_hands_behind_head",
        "standing_leaning_on_wall",
        "standing_looking_down",
        "standing_neutral_stance",
        "standing_on_tiptoes",
        "standing_one_hand_on_hip",
        "standing_overhead_stretch",
        "standing_palms_open_forward",
    ]
    for pid in reported_8:
        assert pid in by_id, f"Reported p12-p13 pose missing from pose_catalog.json: {pid}"
        assert (PRESETS_DIR / f"{pid}.json").is_file(), f"Missing preset JSON for {pid}"

    # standing_hands_behind_head symmetric elbow and wrist heights
    hbh = _load_json(PRESETS_DIR / "standing_hands_behind_head.json")["ik_targets_arm"]
    assert abs(float(hbh["left_elbow_ik"][2]) - float(hbh["right_elbow_ik"][2])) <= 0.015
    assert abs(float(hbh["left_hand_ik"][2]) - float(hbh["right_hand_ik"][2])) <= 0.015

    # standing_leaning_on_wall level straight-ahead gaze
    lw = _load_json(PRESETS_DIR / "standing_leaning_on_wall.json")["bones"]
    lw_nx = sum(float(lw[bn]["rot_xyz"][0]) for bn in ("neck01", "neck02", "neck03", "head"))
    assert abs(lw_nx) < 0.25, f"standing_leaning_on_wall head pitched: {lw_nx:.3f}"

    # standing_looking_down overlapping hands (no false hands_on_lap)
    ld = _load_json(PRESETS_DIR / "standing_looking_down.json")
    ld_contacts = (ld.get("hand_hints") or {}).get("contacts", [])
    assert "hands_on_lap" not in ld_contacts and "hands_clasped_in_front" in ld_contacts
    assert abs(float(ld["ik_targets_arm"]["left_hand_ik"][0]) - float(ld["ik_targets_arm"]["right_hand_ik"][0])) <= 0.15
    assert by_id["standing_looking_down"]["qa_status"] == "verified"

    # standing_neutral_stance vertical torso and dead-straight head
    ns = _load_json(PRESETS_DIR / "standing_neutral_stance.json")["bones"]
    assert abs(float(ns["root"]["rot_xyz"][0])) < 0.08
    ns_sp_x = sum(float(ns[bn]["rot_xyz"][0]) for bn in ("spine05", "spine04", "spine03", "spine02", "spine01"))
    assert abs(ns_sp_x) < 0.12
    ns_nh_y = sum(float(ns[bn]["rot_xyz"][1]) for bn in ("neck01", "neck02", "neck03", "head"))
    assert abs(ns_nh_y) < 0.12
    assert by_id["standing_neutral_stance"]["qa_status"] == "verified"

    # standing_on_tiptoes moderate chin lift and natural backward-bent right elbow
    tt = _load_json(PRESETS_DIR / "standing_on_tiptoes.json")
    tt_nh_x = sum(float(tt["bones"][bn]["rot_xyz"][0]) for bn in ("neck01", "neck02", "neck03", "head"))
    assert tt_nh_x > -0.50, f"standing_on_tiptoes head leaned too far back: {tt_nh_x:.3f}"
    tt_arm = tt["ik_targets_arm"]
    assert float(tt_arm["right_elbow_ik"][1]) > max(0.01, float(tt_arm["right_hand_ik"][1]) + 0.03)

    # standing_one_hand_on_hip upright posture and clean side IoU
    oh = _load_json(PRESETS_DIR / "standing_one_hand_on_hip.json")["bones"]
    assert abs(float(oh["root"]["rot_xyz"][0])) < 0.25
    assert float(by_id["standing_one_hand_on_hip"]["metrics"]["iou_side"]) >= 0.58

    # standing_overhead_stretch palms-up interlaced overhead hands
    ov = _load_json(PRESETS_DIR / "standing_overhead_stretch.json")
    assert "hands_interlaced_overhead" in (ov.get("hand_hints") or {}).get("contacts", [])
    assert (ov.get("hand_hints") or {}).get("palm_orientation") == {"left": "up", "right": "up"}
    assert abs(float(ov["ik_targets_arm"]["left_hand_ik"][0]) - float(ov["ik_targets_arm"]["right_hand_ik"][0])) <= 0.16
    assert float(by_id["standing_overhead_stretch"]["metrics"]["max_wrist_bend_deg"]) <= 60.0
    assert by_id["standing_overhead_stretch"]["qa_status"] == "verified"

    # standing_palms_open_forward upright extended wrists facing forward
    po_m = by_id["standing_palms_open_forward"]["metrics"]
    assert 40.0 <= float(po_m["max_wrist_bend_deg"]) <= 60.0
    assert by_id["standing_palms_open_forward"]["qa_status"] == "verified"


def test_narrative_p14_p15_defect_regressions():
    """Regression checks for the 12 p14-p15 visual defects plus upper_thumbs_up_half_body."""
    catalog = _load_json(CATALOG_PATH)
    by_id = {p["pose_id"]: p for p in catalog["poses"]}

    target_13 = [
        "standing_pointing_to_the_side",
        "standing_side_stretch",
        "standing_thumbs_up",
        "standing_walking_toward_camera",
        "standing_weight_on_one_leg",
        "standing_wide_power_stance",
        "upper_arms_folded",
        "upper_chin_on_crossed_arms",
        "upper_clapping_hands",
        "upper_finger_pointing_up",
        "upper_flexing_biceps",
        "upper_hand_on_chin_half_body",
        "upper_thumbs_up_half_body",
    ]
    for pid in target_13:
        assert pid in by_id, f"Missing pose in catalog: {pid}"
        entry = by_id[pid]
        assert entry["qa_status"] != "rejected", f"Pose rejected: {pid}"
        m = entry["metrics"]
        assert float(m["roundtrip_max_err_m"]) <= 0.0005, f"{pid} rt_err={m['roundtrip_max_err_m']}"
        assert float(m["max_wrist_twist_deg"]) <= 65.0, (
            f"{pid} max_wrist_twist_deg={m['max_wrist_twist_deg']}"
        )
        preset = _load_json(PRESETS_DIR / f"{pid}.json")
        for sh_bn in ("shoulder01.L", "shoulder01.R"):
            if sh_bn in preset["bones"]:
                assert all(abs(float(v)) < 1e-4 for v in preset["bones"][sh_bn]["rot_xyz"]), (
                    f"{pid} non-zero {sh_bn} twist: {preset['bones'][sh_bn]['rot_xyz']}"
                )

    # Side-aware pointing on standing_pointing_to_the_side & vertical pointing on upper_finger_pointing_up
    for pid in ("standing_pointing_to_the_side", "upper_finger_pointing_up"):
        p = _load_json(PRESETS_DIR / f"{pid}.json")
        assert (p.get("hand_style") or {}).get("right") == "pointing", f"{pid} missing right pointing style"
        assert float(p["finger_curls"]["right"][1]) <= 0.05, f"{pid} right index not straight"

    # standing_side_stretch left hand on thigh contact
    ss = _load_json(PRESETS_DIR / "standing_side_stretch.json")
    assert "left_hand_on_thigh" in (ss.get("hand_hints") or {}).get("contacts", [])

    # Both thumbs-up poses use thumbs_up style with extended thumb
    for pid in ("standing_thumbs_up", "upper_thumbs_up_half_body"):
        p = _load_json(PRESETS_DIR / f"{pid}.json")
        assert (p.get("hand_style") or {}).get("right") == "thumbs_up", f"{pid} missing thumbs_up style"
        assert float(p["finger_curls"]["right"][0]) == 0.0, f"{pid} right thumb not extended"

    # standing_walking_toward_camera low spine yaw twist
    wk = _load_json(PRESETS_DIR / "standing_walking_toward_camera.json")["bones"]
    sp_y = sum(float(wk[bn]["rot_xyz"][1]) for bn in ("spine05", "spine04", "spine03", "spine02", "spine01"))
    assert abs(sp_y) < 0.15, f"standing_walking_toward_camera spine yaw too large: {sp_y:.3f}"

    # standing_weight_on_one_leg lifted right ankle relative to planted left ankle
    wo = _load_json(PRESETS_DIR / "standing_weight_on_one_leg.json")["ik_targets_arm"]
    assert float(wo["right_foot_ik"][2]) - float(wo["left_foot_ik"][2]) >= 0.035

    # upper_flexing_biceps symmetric elbows & wrists
    fb = _load_json(PRESETS_DIR / "upper_flexing_biceps.json")["ik_targets_arm"]
    for j_l, j_r in (("left_elbow_ik", "right_elbow_ik"), ("left_hand_ik", "right_hand_ik")):
        assert abs(float(fb[j_l][1]) - float(fb[j_r][1])) < 0.015, f"Asymmetric {j_l}/{j_r} Y"
        assert abs(float(fb[j_l][2]) - float(fb[j_r][2])) < 0.015, f"Asymmetric {j_l}/{j_r} Z"

    # upper_chin_on_crossed_arms forward spine lean
    ca = _load_json(PRESETS_DIR / "upper_chin_on_crossed_arms.json")["bones"]
    ca_sp_x = sum(float(ca[bn]["rot_xyz"][0]) for bn in ("spine04", "spine03", "spine02", "spine01"))
    assert ca_sp_x > 0.35, f"upper_chin_on_crossed_arms spine pitch too shallow: {ca_sp_x:.3f}"

    # upper_clapping_hands clean contacts without false hands_on_lap + separated wrists
    cl = _load_json(PRESETS_DIR / "upper_clapping_hands.json")
    cl_contacts = (cl.get("hand_hints") or {}).get("contacts", [])
    assert "palms_pressed_together" in cl_contacts
    assert "hands_on_lap" not in cl_contacts
    assert float(cl["ik_targets_arm"]["left_hand_ik"][0]) - float(cl["ik_targets_arm"]["right_hand_ik"][0]) >= 0.05

    # upper_hand_on_chin_half_body chin contact hint
    hc = _load_json(PRESETS_DIR / "upper_hand_on_chin_half_body.json")
    assert "right_hand_to_chin" in (hc.get("hand_hints") or {}).get("contacts", [])


def test_narrative_p16_defect_regressions():
    """Regression checks for the 8 p16 visual defects plus shoulder-aligned standing_pointing_to_the_side."""
    catalog = _load_json(CATALOG_PATH)
    by_id = {p["pose_id"]: p for p in catalog["poses"]}

    p16_8 = [
        "upper_hand_on_heart",
        "upper_hand_over_mouth",
        "upper_hands_behind_head_half_body",
        "upper_hands_clasped_under_chin",
        "upper_hands_on_cheeks",
        "upper_heart_arms_overhead",
        "upper_holding_cup_both_hands",
        "upper_ok_sign",
    ]
    for pid in p16_8:
        assert pid in by_id, f"Missing pose in catalog: {pid}"
        entry = by_id[pid]
        assert entry["qa_status"] != "rejected", f"Pose rejected: {pid}"
        m = entry["metrics"]
        assert float(m["roundtrip_max_err_m"]) <= 0.0005, f"{pid} rt_err={m['roundtrip_max_err_m']}"
        assert float(m["max_wrist_twist_deg"]) <= 65.0, (
            f"{pid} max_wrist_twist_deg={m['max_wrist_twist_deg']}"
        )
        preset = _load_json(PRESETS_DIR / f"{pid}.json")
        for sh_bn in ("shoulder01.L", "shoulder01.R"):
            if sh_bn in preset["bones"]:
                assert all(abs(float(v)) < 1e-4 for v in preset["bones"][sh_bn]["rot_xyz"]), (
                    f"{pid} non-zero {sh_bn} twist: {preset['bones'][sh_bn]['rot_xyz']}"
                )

    # standing_pointing_to_the_side right arm aligned along shoulder line
    pt = _load_json(PRESETS_DIR / "standing_pointing_to_the_side.json")["ik_targets_arm"]
    assert abs(float(pt["right_hand_ik"][1]) - float(pt["right_elbow_ik"][1])) < 0.04

    # upper_hand_on_heart chest contact hint
    hh = _load_json(PRESETS_DIR / "upper_hand_on_heart.json")
    assert "right_hand_on_chest" in (hh.get("hand_hints") or {}).get("contacts", [])

    # upper_hand_over_mouth mouth contact hint and verified status
    hm = _load_json(PRESETS_DIR / "upper_hand_over_mouth.json")
    assert "right_hand_to_mouth" in (hm.get("hand_hints") or {}).get("contacts", [])
    assert by_id["upper_hand_over_mouth"]["qa_status"] == "verified"

    # upper_hands_clasped_under_chin hands brought tightly together
    uc = _load_json(PRESETS_DIR / "upper_hands_clasped_under_chin.json")["ik_targets_arm"]
    assert abs(float(uc["left_hand_ik"][0]) - float(uc["right_hand_ik"][0])) <= 0.10

    # upper_hands_on_cheeks zero penetrating samples
    ck_m = by_id["upper_hands_on_cheeks"]["metrics"]
    assert float(ck_m["max_penetration_m"]) <= 0.005
    assert int(ck_m["penetrating_samples"]) == 0

    # upper_heart_arms_overhead downward heart wrist flexion
    ht_m = by_id["upper_heart_arms_overhead"]["metrics"]
    assert 40.0 <= float(ht_m["max_wrist_bend_deg"]) <= 60.0

    # upper_holding_cup_both_hands cupped style and verified status
    cp = _load_json(PRESETS_DIR / "upper_holding_cup_both_hands.json")
    assert cp.get("hand_style") == {"left": "cupped", "right": "cupped"}
    assert by_id["upper_holding_cup_both_hands"]["qa_status"] == "verified"

    # upper_ok_sign ok_sign hand style on right hand
    ok = _load_json(PRESETS_DIR / "upper_ok_sign.json")
    assert (ok.get("hand_style") or {}).get("right") == "ok_sign"


def test_narrative_p17_p18_defect_regressions():
    """Regression checks for the 10 p17-p18 visual defects."""
    catalog = _load_json(CATALOG_PATH)
    by_id = {p["pose_id"]: p for p in catalog["poses"]}

    p17_p18 = [
        "upper_peace_sign",
        "upper_pointing_at_camera_half_body",
        "upper_profile_hand_on_neck",
        "upper_shh_finger_to_lips",
        "upper_shielding_eyes_half_body",
        "upper_standing_salute",
        "upper_thinking_finger_on_temple",
        "upper_thumbs_up_half_body",
        "upper_tucking_hair_behind_ear",
        "upper_waving_hello_half_body",
    ]
    for pid in p17_p18:
        assert pid in by_id, f"Missing pose in catalog: {pid}"
        entry = by_id[pid]
        assert entry["qa_status"] != "rejected", f"Pose rejected: {pid}"
        m = entry["metrics"]
        assert float(m["roundtrip_max_err_m"]) <= 0.0005, f"{pid} rt_err={m['roundtrip_max_err_m']}"
        assert float(m["max_wrist_twist_deg"]) <= 65.0, (
            f"{pid} max_wrist_twist_deg={m['max_wrist_twist_deg']}"
        )
        preset = _load_json(PRESETS_DIR / f"{pid}.json")
        for sh_bn in ("shoulder01.L", "shoulder01.R"):
            if sh_bn in preset["bones"]:
                assert all(abs(float(v)) < 1e-4 for v in preset["bones"][sh_bn]["rot_xyz"]), (
                    f"{pid} non-zero {sh_bn} twist: {preset['bones'][sh_bn]['rot_xyz']}"
                )

    # upper_peace_sign crisp vertical V sign style
    pc = _load_json(PRESETS_DIR / "upper_peace_sign.json")
    assert (pc.get("hand_style") or {}).get("right") == "peace"

    # upper_pointing_at_camera_half_body straight forward arm aligned with shoulder
    pt_arm = _load_json(PRESETS_DIR / "upper_pointing_at_camera_half_body.json")["ik_targets_arm"]
    assert float(pt_arm["right_hand_ik"][1]) < float(pt_arm["right_elbow_ik"][1]) - 0.18
    assert abs(float(pt_arm["right_hand_ik"][0]) - float(pt_arm["right_elbow_ik"][0])) < 0.02
    assert abs(float(pt_arm["right_hand_ik"][2]) - float(pt_arm["right_elbow_ik"][2])) < 0.02

    # upper_profile_hand_on_neck zero penetrating samples
    nk_m = by_id["upper_profile_hand_on_neck"]["metrics"]
    assert float(nk_m["max_penetration_m"]) <= 0.005
    assert int(nk_m["penetrating_samples"]) == 0

    # upper_shh_finger_to_lips contact hint, pointing style, and centered wrist over lips
    shh = _load_json(PRESETS_DIR / "upper_shh_finger_to_lips.json")
    assert "right_finger_to_lips" in (shh.get("hand_hints") or {}).get("contacts", [])
    assert (shh.get("hand_style") or {}).get("right") == "pointing"
    assert abs(float(shh["ik_targets_arm"]["right_hand_ik"][0])) <= 0.025

    # Flat thumb-aligned hand style for visor, salute, and wave
    for pid in (
        "upper_shielding_eyes_half_body",
        "upper_standing_salute",
        "upper_waving_hello_half_body",
    ):
        fp = _load_json(PRESETS_DIR / f"{pid}.json")
        assert (fp.get("hand_style") or {}).get("right") == "flat_aligned", f"{pid} style={fp.get('hand_style')}"

    # upper_thinking_finger_on_temple pointing style, temple contact, lowered wrist, and verified status
    th = _load_json(PRESETS_DIR / "upper_thinking_finger_on_temple.json")
    assert (th.get("hand_style") or {}).get("right") == "pointing"
    assert "right_hand_to_temple" in (th.get("hand_hints") or {}).get("contacts", [])
    assert float(th["ik_targets_arm"]["right_hand_ik"][2]) <= 1.40
    assert by_id["upper_thinking_finger_on_temple"]["qa_status"] == "verified"

    # upper_thumbs_up_half_body thumbs_up style (finger1-2/3 straightening applied procedurally) and leveled wrist
    tu = _load_json(PRESETS_DIR / "upper_thumbs_up_half_body.json")
    assert (tu.get("hand_style") or {}).get("right") == "thumbs_up"
    assert float(tu["ik_targets_arm"]["right_hand_ik"][2]) <= 1.15

    # upper_tucking_hair_behind_ear relaxed non-grip curls and elevated wrist
    hr = _load_json(PRESETS_DIR / "upper_tucking_hair_behind_ear.json")
    assert (hr.get("hand_style") or {}).get("right") == "together"
    assert all(float(c) <= 0.40 for c in hr["finger_curls"]["right"])
    assert float(hr["ik_targets_arm"]["right_hand_ik"][2]) >= 1.48


@pytest.mark.skipif(not BLENDER_BIN.is_file(), reason="Blender 5.3.0 not accessible in this environment")
def test_headless_blender_previs_pose_integration(tmp_path):
    """Verify previs_scene_builder applies shot.character_poses, restores neutral, and records pose_id."""
    out_dir = tmp_path / "previs_pose_out"
    out_dir.mkdir(parents=True, exist_ok=True)
    binding_path = tmp_path / "binding.json"
    binding_payload = {
        "scene_id": "previs_pose_scene",
        "standing_set_id": "conference_boardroom",
        "slots": {
            "ACTOR_A": {"character_id": "ALICE", "mannequin_color": "red"},
        },
        "beats": [
            {
                "beat_id": "b1",
                "description": "Alice stands with arms crossed.",
                "actors": [{"id": "ALICE", "zone": "", "posture": "standing"}],
            },
            {
                "beat_id": "b2",
                "description": "Alice relaxes.",
                "actors": [{"id": "ALICE", "zone": "", "posture": "standing"}],
            },
        ],
        "shots": [
            {
                "shot_id": "shot_001",
                "beat": "b1",
                "camera": "CAM_master",
                "subject": "ALICE",
                "character_poses": {"ALICE": "standing_arms_crossed"},
            },
            {
                "shot_id": "shot_002",
                "beat": "b2",
                "camera": "CAM_master",
                "subject": "ALICE",
            },
        ],
    }
    binding_path.write_text(json.dumps(binding_payload, indent=2), encoding="utf-8")

    expr = f"""
import bpy, json, sys
from pathlib import Path
sys.path.insert(0, {str(REPO_ROOT / 'blender')!r})
from previs_scene_builder import build_previs_scene

blend_out, manifest_out = build_previs_scene(
    binding_path={str(binding_path)!r},
    templates_dir={str(REPO_ROOT / 'blender/templates')!r},
    props_lib_path={str(REPO_ROOT / 'blender/props_library.blend')!r},
    out_dir={str(out_dir)!r},
    standing_set_id='conference_boardroom',
    standing_set_catalog_path={str(REPO_ROOT / 'blender/standing_sets_catalog.json')!r},
    frames_per_shot=10,
)
manifest = json.loads(Path(manifest_out).read_text(encoding='utf-8'))
s1, s2 = manifest['shots'][0], manifest['shots'][1]
b1 = next(a for a in s1['actor_blocking'] if a['character_id'] == 'ALICE')
b2 = next(a for a in s2['actor_blocking'] if a['character_id'] == 'ALICE')
assert b1.get('pose_id') == 'standing_arms_crossed', f'Expected standing_arms_crossed in shot_001: {{b1}}'
assert 'pose_id' not in b2, f'Expected neutral shot_002 without pose_id: {{b2}}'

scene = bpy.context.scene
actor = bpy.data.objects['ALICE']
rig = next(c for c in actor.children_recursive if c.type == 'ARMATURE')
scene.frame_set(1)
sp1_1 = rig.pose.bones['spine01'].head
lw_1 = rig.pose.bones['wrist.L'].head
rw_1 = rig.pose.bones['wrist.R'].head
assert lw_1.x < 0.0 and rw_1.x > 0.0 and lw_1.y < sp1_1.y - 0.08, f'Shot 1 arms not crossed: lw={{lw_1}} rw={{rw_1}} sp1={{sp1_1}}'
scene.frame_set(11)
lw_2 = rig.pose.bones['wrist.L'].head
assert lw_2.x > 0.05, f'Shot 2 did not restore neutral left arm: lw={{lw_2}}'
print('PREVIS_POSE_OK')
"""
    res = subprocess.run(
        [str(BLENDER_BIN), "--background", "--python-exit-code", "1", "--python-expr", expr],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert res.returncode == 0, f"Previs pose test failed:\n{res.stdout[-2500:]}\n{res.stderr[-2500:]}"
    assert "PREVIS_POSE_OK" in res.stdout
