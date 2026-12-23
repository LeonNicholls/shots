"""
blender/courtroom_coverage.py
=============================

Programmatic courtroom assembly and dynamic camera coverage generator for courtroom_main.
Bypasses rigid archetype blend templates and calculates camera vectors mathematically at render-time.
"""

import bpy
import math
from mathutils import Vector
from archetype_helpers import (
    append_asset, make_proxy, snap_world,
    stand_actor, seat_actor, place_seated_on_furniture,
    actor_eye, actor_shoulder, actor_forward, actor_yaw_deg,
    lens_for_distance, get_mesh_children,
    make_organic_head_turn, apply_posture_lean, apply_viewport_materials,
    register_posture_variants
)
from archetypes._camera_kit import make_camera, USE_FOR

def get_obj_location(name: str, fallback: tuple) -> Vector:
    obj = bpy.data.objects.get(name)
    if obj:
        # If it's a mesh or empty, get its world position
        return obj.matrix_world.translation.copy()
    return Vector(fallback)

def hide_object_recursive(obj):
    if obj is None:
        return
    if not isinstance(obj, dict):
        if hasattr(obj, "hide_render"):
            obj.hide_render = True
            obj.hide_viewport = True
            if hasattr(obj, "children_recursive"):
                for child in obj.children_recursive:
                    child.hide_render = True
                    child.hide_viewport = True


def build_courtroom_coverage(props_lib: str, set_root, binding: dict) -> dict:
    """Dynamically spawns actors and computes coverage cameras based on real snapped coordinates."""
    print("  ⚖️  [courtroom-coverage] Programmatically assembling courtroom scene...")

    # Set up lighting preset metadata (cool naturalistic is the standard for courtroom)
    lighting_preset = "cool_naturalistic"
    from archetype_helpers import lighting_preset_meta
    lighting = lighting_preset_meta(lighting_preset)

    # Try to load the FBX human model registry for realistic background extras
    human_registry = None
    try:
        import os
        from human_spawner import HumanModelRegistry
        humans_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "humans")
        human_registry = HumanModelRegistry(humans_dir)
        print("  ⚖️  [courtroom-coverage] Using FBX human models for background extras")
    except Exception as e:
        print(f"  ⚖️  [courtroom-coverage] FBX registry unavailable ({e}), using procedural mannequins")

    # 1. Retrieve chair/zone snap positions from the spawned set
    judge_seat = get_obj_location("courtroom_main__judge_chair_seat", (0.0, 4.80, 0.60))
    witness_seat = get_obj_location("courtroom_main__witness_chair_seat", (-2.30, 3.50, 0.45))
    
    # Defense Table (Left, x < 0)
    lawyer_seated_pos = get_obj_location("courtroom_main__defense_chair_1_seat", (-1.05, 0.80, 0.45))
    def_seated_pos = get_obj_location("courtroom_main__defense_chair_0_seat", (-1.95, 0.80, 0.45))
    
    # Prosecution Table (Right, x > 0)
    opp_seated_pos = get_obj_location("courtroom_main__prosecution_chair_0_seat", (1.05, 0.80, 0.45))
    opp2_seated_pos = get_obj_location("courtroom_main__prosecution_chair_1_seat", (1.95, 0.80, 0.45))

    # Check if slots are swapped (Prosecutor Arthur Pendleton bound to ACTOR_LAWYER)
    is_swapped = False
    slots = binding.get("slots", {})
    actor_lawyer_char = slots.get("ACTOR_LAWYER", {}).get("character_id", "").upper()
    if "PENDLETON" in actor_lawyer_char:
        is_swapped = True
        print("  🔄 [courtroom-coverage] Swap detected: Prosecutor Arthur Pendleton is bound to ACTOR_LAWYER. Swapping default tables!")

    if is_swapped:
        # Swap seated positions of lawyers to keep them at their logically correct desks by default
        lawyer_seated_pos, opp_seated_pos = opp_seated_pos, lawyer_seated_pos

    # Standing locations based on swap status
    left_desk_pos = lawyer_seated_pos if not is_swapped else opp_seated_pos
    right_desk_pos = opp_seated_pos if not is_swapped else lawyer_seated_pos

    if is_swapped:
        lawyer_standing_loc = (right_desk_pos.x, right_desk_pos.y, 0.0)
        opp_standing_loc = (0.0, 0.5, 0.0)
    else:
        lawyer_standing_loc = (0.0, 0.5, 0.0)
        opp_standing_loc = (right_desk_pos.x, right_desk_pos.y, 0.0)

    # Lectern Zone Empty
    lectern_zone_empty = bpy.data.objects.get("courtroom_main__lectern_zone")
    lectern_stand_pos = lectern_zone_empty.matrix_world.translation.copy() if lectern_zone_empty else Vector((0.0, 2.40, 0.0))

    # 2. Spawning Actors
    actors = []
    actor_data = {}

    # --- ACTOR_JUDGE ---
    actor_judge = append_asset(props_lib, "character_seated_at_bar", "ACTOR_JUDGE", (judge_seat.x, judge_seat.y, 0))
    if actor_judge is None:
        actor_judge = make_proxy("ACTOR_JUDGE", (0.5, 0.5, 1.4), (judge_seat.x, judge_seat.y, 0.7))
    judge_data = seat_actor(actor_judge, judge_seat, face_target=(0.0, -3.0, 0.0), posture="seated_at_table")
    actor_data["ACTOR_JUDGE"] = judge_data
    actors.append({"id": "ACTOR_JUDGE", "asset_id": "character_seated_at_bar", "default_position": "judge_bench", "role_hint": "judge", "required": True, "posture": "seated_at_table"})

    # --- ACTOR_WITNESS ---
    actor_witness = append_asset(props_lib, "character_seated", "ACTOR_WITNESS", (witness_seat.x, witness_seat.y, 0))
    if actor_witness is None:
        actor_witness = make_proxy("ACTOR_WITNESS", (0.5, 0.5, 1.4), (witness_seat.x, witness_seat.y, 0.7))
    witness_data = seat_actor(actor_witness, witness_seat, face_target=(0.0, -3.0, 1.50), posture="seated")
    actor_data["ACTOR_WITNESS"] = witness_data
    actors.append({"id": "ACTOR_WITNESS", "asset_id": "character_seated", "default_position": "witness_stand", "role_hint": "witness", "required": True, "posture": "seated"})

    # --- ACTOR_LAWYER variants ---
    lawyer_variants = register_posture_variants(
        "ACTOR_LAWYER", props_lib,
        ["seated_at_table", "standing"],
        "seated_at_table",
        (lawyer_seated_pos.x, lawyer_seated_pos.y, 0)
    )
    actor_lawyer = bpy.data.objects.get("ACTOR_LAWYER")
    actor_lawyer_standing = bpy.data.objects.get("ACTOR_LAWYER__standing")
    if actor_lawyer_standing:
        actor_lawyer_standing.location = lawyer_standing_loc
    lawyer_data = seat_actor(actor_lawyer, lawyer_seated_pos, face_target=(0.0, 4.0, 1.50), posture="seated_at_table")
    actor_data["ACTOR_LAWYER"] = lawyer_data
    lawyer_standing_data = stand_actor(actor_lawyer_standing, location=lawyer_standing_loc, face_target=actor_witness, posture="standing")
    actor_data["ACTOR_LAWYER__standing"] = lawyer_standing_data
    actors.append({"id": "ACTOR_LAWYER", "asset_id": "character_seated_at_table", "default_position": "counsel_table_left", "role_hint": "defense_lawyer", "required": True, "posture": "seated_at_table"})

    # --- ACTOR_OPPOSING_COUNSEL variants ---
    opp_variants = register_posture_variants(
        "ACTOR_OPPOSING_COUNSEL", props_lib,
        ["seated_at_table", "standing"],
        "seated_at_table",
        (opp_seated_pos.x, opp_seated_pos.y, 0)
    )
    actor_opp = bpy.data.objects.get("ACTOR_OPPOSING_COUNSEL")
    actor_opp_standing = bpy.data.objects.get("ACTOR_OPPOSING_COUNSEL__standing")
    if actor_opp_standing:
        actor_opp_standing.location = opp_standing_loc
    opp_data = seat_actor(actor_opp, opp_seated_pos, face_target=(0.0, 4.0, 1.50), posture="seated_at_table")
    actor_data["ACTOR_OPPOSING_COUNSEL"] = opp_data
    opp_standing_data = stand_actor(actor_opp_standing, location=opp_standing_loc, face_target=actor_witness, posture="standing")
    actor_data["ACTOR_OPPOSING_COUNSEL__standing"] = opp_standing_data
    actors.append({"id": "ACTOR_OPPOSING_COUNSEL", "asset_id": "character_seated_at_table", "default_position": "counsel_table_right", "role_hint": "opposing_counsel", "required": False, "posture": "seated_at_table"})

    # --- ACTOR_DEFENDANT variants ---
    def_variants = register_posture_variants(
        "ACTOR_DEFENDANT", props_lib,
        ["seated_at_table", "standing"],
        "seated_at_table",
        (def_seated_pos.x, def_seated_pos.y, 0)
    )
    actor_def = bpy.data.objects.get("ACTOR_DEFENDANT")
    actor_def_standing = bpy.data.objects.get("ACTOR_DEFENDANT__standing")
    if actor_def_standing:
        actor_def_standing.location = (def_seated_pos.x, def_seated_pos.y, 0.0)
    def_data = seat_actor(actor_def, def_seated_pos, face_target=(0.0, 4.0, 1.50), posture="seated_at_table")
    actor_data["ACTOR_DEFENDANT"] = def_data
    def_standing_data = stand_actor(actor_def_standing, location=(def_seated_pos.x, def_seated_pos.y, 0.0), face_target=actor_witness, posture="standing")
    actor_data["ACTOR_DEFENDANT__standing"] = def_standing_data
    actors.append({"id": "ACTOR_DEFENDANT", "asset_id": "character_seated_at_table", "default_position": "counsel_table_left", "role_hint": "defendant", "required": False, "posture": "seated_at_table"})

    # --- ACTOR_LECTERN ---
    actor_lectern = append_asset(props_lib, "character_standing", "ACTOR_LECTERN", (lectern_stand_pos.x, lectern_stand_pos.y, 0))
    if actor_lectern is None:
        actor_lectern = make_proxy("ACTOR_LECTERN", (0.5, 0.5, 1.85), (lectern_stand_pos.x, lectern_stand_pos.y, 0.93))
    lectern_data = stand_actor(actor_lectern, location=(lectern_stand_pos.x, lectern_stand_pos.y, 0.0), face_target=(0.0, 4.0, 1.50), posture="standing")
    actor_data["ACTOR_LECTERN"] = lectern_data
    hide_object_recursive(actor_lectern)
    import random

    # --- JUROR CHAIRS & JURORS (1..6) ---
    for n in range(1, 7):
        row_name = "front" if n <= 3 else "back"
        col_idx = (n - 1) % 3
        chair_name = f"courtroom_main__jury_chair_{row_name}_{col_idx}_seat"
        juror_seat = get_obj_location(chair_name, (3.30 if row_name == "front" else 4.10, 1.70 + col_idx * 0.8, 0.45))
        
        actor_id = f"ACTOR_JUROR_{n:02d}"
        rng = random.Random(n + 100)
        
        # Try FBX human model first, fall back to procedural mannequin
        actor_juror = None
        used_fbx = False
        if human_registry and human_registry.seated_models:
            actor_juror = human_registry.spawn_seated(
                instance_name=actor_id,
                seat_location=juror_seat,
                yaw_deg=90,  # Jurors face west toward the well
                rng=rng,
            )
            if actor_juror:
                used_fbx = True
        
        if actor_juror is None:
            actor_juror = append_asset(props_lib, "character_seated", actor_id, (juror_seat.x, juror_seat.y, 0))
            if actor_juror is None:
                actor_juror = make_proxy(actor_id, (0.5, 0.5, 1.4), (juror_seat.x, juror_seat.y, 0.7))
        
        actor_juror["is_background_extra"] = True
        
        # Subtle scale variation — tight range keeps all jurors adult-sized
        scale_val = rng.uniform(0.95, 1.05)
        actor_juror.scale = (scale_val, scale_val, scale_val)
        
        # Procedural mannequins need colorization; FBX models have their own materials
        if not used_fbx:
            apply_viewport_materials(actor_juror, rng)

        if not used_fbx:
            jdata = seat_actor(actor_juror, juror_seat, face_target=(-2.30 + rng.uniform(-0.5, 0.5), 3.50, 1.50), posture="seated")
        else:
            # FBX models are already positioned by spawn_seated; provide compatible data
            jdata = {"eye": Vector((juror_seat.x, juror_seat.y, 1.38)), "shoulder_l": Vector((juror_seat.x - 0.20, juror_seat.y, 1.08)), "shoulder_r": Vector((juror_seat.x + 0.20, juror_seat.y, 1.08))}
        
        # Apply deterministic organic posture lean after seat_actor to avoid overrides
        apply_posture_lean(actor_juror, rng, max_tilt_deg=2.0)
        
        # Apply organic head turns and facial feature tracking
        make_organic_head_turn(actor_juror, rng, min_yaw_deg=-15, max_yaw_deg=15)
        
        actor_data[actor_id] = jdata
        actors.append({
            "id": actor_id,
            "asset_id": "character_seated",
            "default_position": f"jury_{row_name}_{col_idx}",
            "role_hint": "juror",
            "required": False,
            "posture": "seated"
        })

    # --- GALLERY SPECTATORS (5 spread across pews) ---
    # Stratified placement: one spectator per row, alternating sides and
    # inner/outer positions to guarantee visual spread. A 5th spectator
    # fills the remaining gap.
    #   Row 0 → West outer   (-3.50)
    #   Row 1 → East outer   (+3.50)
    #   Row 2 → East inner   (+1.50)
    #   Row 3 → West inner   (-1.50)
    #   Row 1 → West outer   (-3.50)  ← 5th fills front-mid gap
    chosen_seats = [
        (-3.50, -2.05, 'W', 0),
        ( 3.50, -3.05, 'E', 1),
        ( 1.50, -4.05, 'E', 2),
        (-1.50, -5.05, 'W', 3),
        (-3.50, -3.05, 'W', 1),
    ]

    for spec_idx, (x_pos, y_pos, side, row_i) in enumerate(chosen_seats, start=1):
        actor_id = f"ACTOR_SPECTATOR_{spec_idx:02d}"
        rng = random.Random(spec_idx)

        # Organic lateral shift along the pew; depth kept tight to prevent
        # models clipping through the pew backrest or sitting ahead of the seat.
        rand_x = rng.uniform(-0.40, 0.40)
        rand_y = rng.uniform(-0.03, 0.03)

        seat_pos = Vector((x_pos + rand_x, y_pos + rand_y, 0.45))

        # Gallery spectators face north (toward the well/bench, yaw=0)
        # Try FBX human model first, fall back to procedural mannequin
        actor_spec = None
        used_fbx = False
        if human_registry and human_registry.seated_models:
            actor_spec = human_registry.spawn_seated(
                instance_name=actor_id,
                seat_location=seat_pos,
                yaw_deg=0,  # Spectators face north toward the bench
                rng=rng,
            )
            if actor_spec:
                used_fbx = True

        if actor_spec is None:
            actor_spec = append_asset(props_lib, "character_seated", actor_id, (seat_pos.x, seat_pos.y, 0))
            if actor_spec is None:
                actor_spec = make_proxy(actor_id, (0.5, 0.5, 1.4), (seat_pos.x, seat_pos.y, 0.7))
        actor_spec["is_background_extra"] = True

        # Subtle scale variation — tight range keeps all spectators adult-sized
        scale_val = rng.uniform(0.95, 1.05)
        actor_spec.scale = (scale_val, scale_val, scale_val)

        # Procedural mannequins need colorization; FBX models have their own materials
        if not used_fbx:
            apply_viewport_materials(actor_spec, rng)

        if not used_fbx:
            # Much wider look target randomization for natural head turns
            look_target_x = seat_pos.x + rng.uniform(-1.0, 1.0)
            sdata = seat_actor(actor_spec, seat_pos, face_target=(look_target_x, 10.0, 1.50), posture="seated")
        else:
            # FBX models are already positioned by spawn_seated; provide compatible data
            sdata = {"eye": Vector((seat_pos.x, seat_pos.y, 1.38)), "shoulder_l": Vector((seat_pos.x - 0.20, seat_pos.y, 1.08)), "shoulder_r": Vector((seat_pos.x + 0.20, seat_pos.y, 1.08))}

        # Apply deterministic organic posture lean after seat_actor to avoid overrides
        apply_posture_lean(actor_spec, rng, max_tilt_deg=2.5)

        # Apply organic head turns and facial feature tracking
        make_organic_head_turn(actor_spec, rng, min_yaw_deg=-25, max_yaw_deg=25)

        actor_data[actor_id] = sdata
        actors.append({
            "id": actor_id,
            "asset_id": "character_seated",
            "default_position": f"gallery_{side}_row{row_i}",
            "role_hint": "spectator",
            "required": False,
            "posture": "seated"
        })

    # 3. Dynamic Camera Coverage Mathematics
    cameras = []

    judge_eye = judge_data["eye"]
    witness_eye = witness_data["eye"]
    lawyer_standing_eye = lawyer_standing_data["eye"]
    prosecutor_standing_eye = opp_standing_data["eye"]
    defendant_standing_eye = def_standing_data["eye"]
    lectern_eye = lectern_data["eye"]

    # --- Master / Wide establishing camera ---
    cam_master = make_camera(
        "CAM_master",
        location=(0.0, -5.50, 1.85),
        target=(0.0, 1.50, 1.40),
        lens_mm=28.0, shot_type="WS",
        use_for=USE_FOR["master"], hide=[], clean=False
    )
    cameras.append({"name": "CAM_master", "type": "WS", "use_for": USE_FOR["master"], "hide": [], "clean": False, "lens_mm": 28.0})

    # --- Master South-East (alternate corner master) ---
    cam_master_se = make_camera(
        "CAM_master_se",
        location=(3.8, -4.8, 2.0),
        target=(-0.5, 2.0, 1.40),
        lens_mm=24.0, shot_type="WS",
        use_for=USE_FOR["master"], hide=[], clean=False
    )
    cameras.append({"name": "CAM_master_se", "type": "WS", "use_for": USE_FOR["master"], "hide": [], "clean": False, "lens_mm": 24.0})

    # --- Master South-West (alternate corner master) ---
    cam_master_sw = make_camera(
        "CAM_master_sw",
        location=(-3.8, -4.8, 2.0),
        target=(0.5, 2.0, 1.40),
        lens_mm=24.0, shot_type="WS",
        use_for=USE_FOR["master"], hide=[], clean=False
    )
    cameras.append({"name": "CAM_master_sw", "type": "WS", "use_for": USE_FOR["master"], "hide": [], "clean": False, "lens_mm": 24.0})

    # --- Well Center Master (looking north down center aisle) ---
    cam_master_well_north = make_camera(
        "CAM_master_well_north",
        location=(0.0, -0.80, 1.80),
        target=(0.0, 3.00, 1.20),
        lens_mm=24.0, shot_type="WS",
        use_for=USE_FOR["master"], hide=[], clean=False
    )
    cameras.append({"name": "CAM_master_well_north", "type": "WS", "use_for": USE_FOR["master"], "hide": [], "clean": False, "lens_mm": 24.0})

    # --- Judge MCU / CU (low angle from well looking up at elevated bench) ---
    # Exclude background extras (jurors and spectators) from hide lists to preserve continuity
    judge_hide = [f"{aid}:render+shadow" for aid in actor_data if aid != "ACTOR_JUDGE" and not aid.startswith("ACTOR_JUROR_") and not aid.startswith("ACTOR_SPECTATOR_")]
    cam_judge_mcu = make_camera(
        "CAM_judge_mcu",
        location=(0.0, 1.0, 1.20),
        target=(judge_eye.x, judge_eye.y, judge_eye.z),
        lens_mm=65.0, shot_type="MCU",
        use_for=list(USE_FOR["mcu_clean"]) + ["authority", "ruling", "dialogue_exchange", "reaction"],
        hide=judge_hide, clean=True
    )
    cameras.append({"name": "CAM_judge_mcu", "type": "MCU", "use_for": list(USE_FOR["mcu_clean"]) + ["authority", "ruling", "dialogue_exchange", "reaction"], "hide": list(judge_hide), "clean": True, "lens_mm": 65.0})

    cam_judge_cu = make_camera(
        "CAM_judge_cu",
        location=(0.0, 1.0, 1.20),
        target=(judge_eye.x, judge_eye.y, judge_eye.z),
        lens_mm=100.0, shot_type="CU",
        use_for=list(USE_FOR["cu_clean"]) + ["authority", "ruling"],
        hide=judge_hide, clean=True
    )
    cameras.append({"name": "CAM_judge_cu", "type": "CU", "use_for": list(USE_FOR["cu_clean"]) + ["authority", "ruling"], "hide": list(judge_hide), "clean": True, "lens_mm": 100.0})

    # --- Witness MCU / CU (placed in well/lawyer area, eye level) ---
    # Exclude background extras (jurors and spectators) from hide lists to preserve continuity
    witness_hide = [f"{aid}:render+shadow" for aid in actor_data if aid != "ACTOR_WITNESS" and not aid.startswith("ACTOR_JUROR_") and not aid.startswith("ACTOR_SPECTATOR_")]
    cam_witness_mcu = make_camera(
        "CAM_witness_single",
        location=(0.0, 0.5, lawyer_standing_eye.z),
        target=(witness_eye.x, witness_eye.y, witness_eye.z - 0.10),
        lens_mm=85.0, shot_type="MCU",
        use_for=list(USE_FOR["mcu_clean"]) + ["interrogation_subject"],
        hide=witness_hide, clean=True
    )
    cameras.append({"name": "CAM_witness_single", "type": "MCU", "use_for": list(USE_FOR["mcu_clean"]) + ["interrogation_subject"], "hide": list(witness_hide), "clean": True, "lens_mm": 85.0})

    cam_witness_cu = make_camera(
        "CAM_witness_cu",
        location=(0.0, 0.5, lawyer_standing_eye.z),
        target=(witness_eye.x, witness_eye.y, witness_eye.z - 0.10),
        lens_mm=135.0, shot_type="CU",
        use_for=list(USE_FOR["cu_clean"]) + ["interrogation_subject"],
        hide=witness_hide, clean=True
    )
    cameras.append({"name": "CAM_witness_cu", "type": "CU", "use_for": list(USE_FOR["cu_clean"]) + ["interrogation_subject"], "hide": list(witness_hide), "clean": True, "lens_mm": 135.0})

    # Define dynamic semantic eye references
    pros_standing_eye = lawyer_standing_data["eye"] if is_swapped else opp_standing_data["eye"]
    def_standing_eye = opp_standing_data["eye"] if is_swapped else lawyer_standing_data["eye"]

    # Define camera position relative to witness for lawyer_single
    cam_lawyer_pos_x = (witness_eye.x + 0.0) / 2
    cam_lawyer_pos_y = (witness_eye.y + 0.5) / 2

    # --- Lawyer MCU / CU (witness POV, slight low-angle) ---
    # Exclude background extras (jurors and spectators) from hide lists to preserve continuity
    lawyer_hide_actor = "ACTOR_OPPOSING_COUNSEL" if is_swapped else "ACTOR_LAWYER"
    lawyer_hide = [f"{aid}:render+shadow" for aid in actor_data if aid != lawyer_hide_actor and not aid.startswith("ACTOR_JUROR_") and not aid.startswith("ACTOR_SPECTATOR_")]
    cam_lawyer_mcu = make_camera(
        "CAM_lawyer_single",
        location=(cam_lawyer_pos_x, cam_lawyer_pos_y, witness_eye.z),
        target=(def_standing_eye.x, def_standing_eye.y, def_standing_eye.z - 0.05),
        lens_mm=50.0, shot_type="MCU",
        use_for=list(USE_FOR["mcu_clean"]) + ["questioner"],
        hide=lawyer_hide, clean=True
    )
    cameras.append({"name": "CAM_lawyer_single", "type": "MCU", "use_for": list(USE_FOR["mcu_clean"]) + ["questioner"], "hide": list(lawyer_hide), "clean": True, "lens_mm": 50.0})

    cam_lawyer_cu = make_camera(
        "CAM_lawyer_cu",
        location=(cam_lawyer_pos_x, cam_lawyer_pos_y, witness_eye.z),
        target=(def_standing_eye.x, def_standing_eye.y, def_standing_eye.z - 0.05),
        lens_mm=85.0, shot_type="CU",
        use_for=list(USE_FOR["cu_clean"]) + ["questioner"],
        hide=lawyer_hide, clean=True
    )
    cameras.append({"name": "CAM_lawyer_cu", "type": "CU", "use_for": list(USE_FOR["cu_clean"]) + ["questioner"], "hide": list(lawyer_hide), "clean": True, "lens_mm": 85.0})

    # --- Over-the-Shoulder: Lawyer to Witness ---
    # Vector from defense lawyer standing in the well to witness
    lawyer_to_witness = (witness_eye - def_standing_eye)
    d_lw = lawyer_to_witness.length
    fwd_lw = lawyer_to_witness.normalized()
    # Position camera behind the defense lawyer
    behind_lw = def_standing_eye - fwd_lw * 0.85
    # Lateral offset perpendicular to facing direction (frame right)
    lat_lw = Vector((-fwd_lw.y, fwd_lw.x, 0)) * 0.45
    cam_ots_lw = make_camera(
        "CAM_ots_lawyer_to_witness",
        location=(behind_lw.x + lat_lw.x, behind_lw.y + lat_lw.y, def_standing_eye.z - 0.05),
        target=(witness_eye.x, witness_eye.y, witness_eye.z - 0.05),
        lens_mm=60.0, shot_type="MS",
        use_for=["ots", "interrogation", "dialogue_exchange"],
        hide=[], clean=False
    )
    cameras.append({"name": "CAM_ots_lawyer_to_witness", "type": "MS", "use_for": ["ots", "interrogation", "dialogue_exchange"], "hide": [], "clean": False, "lens_mm": 60.0})

    # --- Over-the-Shoulder: Witness to Lawyer ---
    witness_to_lawyer = (def_standing_eye - witness_eye)
    d_wl = witness_to_lawyer.length
    fwd_wl = witness_to_lawyer.normalized()
    behind_wl = witness_eye - fwd_wl * 0.85
    lat_wl = Vector((-fwd_wl.y, fwd_wl.x, 0)) * 0.45
    cam_ots_wl = make_camera(
        "CAM_ots_witness_to_lawyer",
        location=(behind_wl.x + lat_wl.x, behind_wl.y + lat_wl.y, witness_eye.z - 0.05),
        target=(def_standing_eye.x, def_standing_eye.y, def_standing_eye.z - 0.10),
        lens_mm=60.0, shot_type="MS",
        use_for=["ots", "interrogation", "dialogue_exchange"],
        hide=[], clean=False
    )
    cameras.append({"name": "CAM_ots_witness_to_lawyer", "type": "MS", "use_for": ["ots", "interrogation", "dialogue_exchange"], "hide": [], "clean": False, "lens_mm": 60.0})

    # Phase 2: Emit additional camera coverage via generate_coverage_for_pair
    from archetypes._camera_kit import generate_coverage_for_pair
    generate_coverage_for_pair(
        lawyer_standing_data if not is_swapped else opp_standing_data,
        witness_data,
        prefix="courtroom_active_lawyer_",
        cameras=cameras
    )

    # --- Prosecutor Standing MCU / CU (objections, pacing) ---
    # Exclude background extras (jurors and spectators) from hide lists to preserve continuity
    pros_hide_actor = "ACTOR_LAWYER" if is_swapped else "ACTOR_OPPOSING_COUNSEL"
    pros_standing_hide = [f"{aid}:render+shadow" for aid in actor_data if aid != pros_hide_actor and not aid.startswith("ACTOR_JUROR_") and not aid.startswith("ACTOR_SPECTATOR_")]
    cam_pros_standing_mcu = make_camera(
        "CAM_prosecutor_standing_mcu",
        location=(right_desk_pos.x - 0.20, 2.00, pros_standing_eye.z),
        target=(pros_standing_eye.x, pros_standing_eye.y, pros_standing_eye.z - 0.05),
        lens_mm=50.0, shot_type="MCU",
        use_for=list(USE_FOR["mcu_clean"]) + ["objection", "dialogue_exchange", "reaction"],
        hide=pros_standing_hide, clean=True
    )
    cameras.append({"name": "CAM_prosecutor_standing_mcu", "type": "MCU", "use_for": list(USE_FOR["mcu_clean"]) + ["objection", "dialogue_exchange", "reaction"], "hide": list(pros_standing_hide), "clean": True, "lens_mm": 50.0})

    cam_pros_standing_cu = make_camera(
        "CAM_prosecutor_standing_cu",
        location=(right_desk_pos.x - 0.20, 2.00, pros_standing_eye.z),
        target=(pros_standing_eye.x, pros_standing_eye.y, pros_standing_eye.z - 0.05),
        lens_mm=85.0, shot_type="CU",
        use_for=list(USE_FOR["cu_clean"]) + ["objection", "emotional_climax"],
        hide=pros_standing_hide, clean=True
    )
    cameras.append({"name": "CAM_prosecutor_standing_cu", "type": "CU", "use_for": list(USE_FOR["cu_clean"]) + ["objection", "emotional_climax"], "hide": list(pros_standing_hide), "clean": True, "lens_mm": 85.0})

    # --- Defendant Standing MCU / CU ---
    # Exclude background extras (jurors and spectators) from hide lists to preserve continuity
    def_standing_hide = [f"{aid}:render+shadow" for aid in actor_data if aid != "ACTOR_DEFENDANT" and not aid.startswith("ACTOR_JUROR_") and not aid.startswith("ACTOR_SPECTATOR_")]
    cam_def_standing_mcu = make_camera(
        "CAM_defendant_standing_mcu",
        location=(def_seated_pos.x + 0.20, 2.00, defendant_standing_eye.z),
        target=(defendant_standing_eye.x, defendant_standing_eye.y, defendant_standing_eye.z - 0.05),
        lens_mm=50.0, shot_type="MCU",
        use_for=list(USE_FOR["mcu_clean"]) + ["dialogue_exchange", "reaction"],
        hide=def_standing_hide, clean=True
    )
    cameras.append({"name": "CAM_defendant_standing_mcu", "type": "MCU", "use_for": list(USE_FOR["mcu_clean"]) + ["dialogue_exchange", "reaction"], "hide": list(def_standing_hide), "clean": True, "lens_mm": 50.0})

    cam_def_standing_cu = make_camera(
        "CAM_defendant_standing_cu",
        location=(def_seated_pos.x + 0.20, 2.00, defendant_standing_eye.z),
        target=(defendant_standing_eye.x, defendant_standing_eye.y, defendant_standing_eye.z - 0.05),
        lens_mm=85.0, shot_type="CU",
        use_for=list(USE_FOR["cu_clean"]) + ["emotional_climax", "revelation"],
        hide=def_standing_hide, clean=True
    )
    cameras.append({"name": "CAM_defendant_standing_cu", "type": "CU", "use_for": list(USE_FOR["cu_clean"]) + ["emotional_climax", "revelation"], "hide": list(def_standing_hide), "clean": True, "lens_mm": 85.0})

    # --- Prosecutor Seated Desk MCU / CU (right desk) ---
    cam_pros_desk_mcu = make_camera(
        "CAM_prosecutor_desk_mcu",
        location=(right_desk_pos.x * 0.85, 2.00, 1.25),
        target=(right_desk_pos.x, right_desk_pos.y, 1.20),
        lens_mm=50.0, shot_type="MCU",
        use_for=list(USE_FOR["mcu_clean"]) + ["dialogue_exchange"],
        hide=[], clean=False
    )
    cameras.append({"name": "CAM_prosecutor_desk_mcu", "type": "MCU", "use_for": list(USE_FOR["mcu_clean"]) + ["dialogue_exchange"], "hide": [], "clean": False, "lens_mm": 50.0})

    cam_pros_desk_cu = make_camera(
        "CAM_prosecutor_desk_cu",
        location=(right_desk_pos.x * 0.85, 2.00, 1.25),
        target=(right_desk_pos.x, right_desk_pos.y, 1.20),
        lens_mm=85.0, shot_type="CU",
        use_for=list(USE_FOR["cu_clean"]) + ["dialogue_exchange"],
        hide=[], clean=False
    )
    cameras.append({"name": "CAM_prosecutor_desk_cu", "type": "CU", "use_for": list(USE_FOR["cu_clean"]) + ["dialogue_exchange"], "hide": [], "clean": False, "lens_mm": 85.0})

    # --- Defense Lawyer Seated Desk MCU / CU (left desk, inner seat) ---
    cam_def_lawyer_mcu = make_camera(
        "CAM_defense_desk_mcu",
        location=(left_desk_pos.x * 1.4, 2.70, 1.25),
        target=(left_desk_pos.x, left_desk_pos.y, 1.20),
        lens_mm=35.0, shot_type="MCU",
        use_for=list(USE_FOR["mcu_clean"]) + ["dialogue_exchange"],
        hide=[], clean=False
    )
    cameras.append({"name": "CAM_defense_desk_mcu", "type": "MCU", "use_for": list(USE_FOR["mcu_clean"]) + ["dialogue_exchange"], "hide": [], "clean": False, "lens_mm": 35.0})

    cam_def_lawyer_cu = make_camera(
        "CAM_defense_desk_cu",
        location=(left_desk_pos.x * 1.4, 2.70, 1.25),
        target=(left_desk_pos.x, left_desk_pos.y, 1.20),
        lens_mm=50.0, shot_type="CU",
        use_for=list(USE_FOR["cu_clean"]) + ["dialogue_exchange"],
        hide=[], clean=False
    )
    cameras.append({"name": "CAM_defense_desk_cu", "type": "CU", "use_for": list(USE_FOR["cu_clean"]) + ["dialogue_exchange"], "hide": [], "clean": False, "lens_mm": 50.0})

    # --- Defendant Seated Desk MCU / CU (left desk, outer seat) ---
    cam_def_desk_mcu = make_camera(
        "CAM_defendant_desk_mcu",
        location=(-1.7, 2.00, 1.25),
        target=(def_seated_pos.x, def_seated_pos.y, 1.20),
        lens_mm=50.0, shot_type="MCU",
        use_for=list(USE_FOR["mcu_clean"]) + ["dialogue_exchange"],
        hide=[], clean=False
    )
    cameras.append({"name": "CAM_defendant_desk_mcu", "type": "MCU", "use_for": list(USE_FOR["mcu_clean"]) + ["dialogue_exchange"], "hide": [], "clean": False, "lens_mm": 50.0})

    cam_def_desk_cu = make_camera(
        "CAM_defendant_desk_cu",
        location=(-1.7, 2.00, 1.25),
        target=(def_seated_pos.x, def_seated_pos.y, 1.20),
        lens_mm=85.0, shot_type="CU",
        use_for=list(USE_FOR["cu_clean"]) + ["dialogue_exchange"],
        hide=[], clean=False
    )
    cameras.append({"name": "CAM_defendant_desk_cu", "type": "CU", "use_for": list(USE_FOR["cu_clean"]) + ["dialogue_exchange"], "hide": [], "clean": False, "lens_mm": 85.0})

    # --- Lectern Speaker MCU / CU (addressing court) ---
    # Exclude background extras (jurors and spectators) from hide lists to preserve continuity
    lectern_hide = [f"{aid}:render+shadow" for aid in actor_data if aid != "ACTOR_LECTERN" and not aid.startswith("ACTOR_JUROR_") and not aid.startswith("ACTOR_SPECTATOR_")]
    cam_lectern_mcu = make_camera(
        "CAM_lectern_mcu",
        location=(-1.5, 3.50, lectern_eye.z),
        target=(lectern_eye.x, lectern_eye.y, lectern_eye.z - 0.05),
        lens_mm=65.0, shot_type="MCU",
        use_for=list(USE_FOR["mcu_clean"]) + ["opening_statement", "closing_argument", "dialogue_exchange", "reaction"],
        hide=lectern_hide, clean=True
    )
    cameras.append({"name": "CAM_lectern_mcu", "type": "MCU", "use_for": list(USE_FOR["mcu_clean"]) + ["opening_statement", "closing_argument", "dialogue_exchange", "reaction"], "hide": list(lectern_hide), "clean": True, "lens_mm": 65.0})

    cam_lectern_cu = make_camera(
        "CAM_lectern_cu",
        location=(-1.5, 3.50, lectern_eye.z),
        target=(lectern_eye.x, lectern_eye.y, lectern_eye.z - 0.05),
        lens_mm=100.0, shot_type="CU",
        use_for=list(USE_FOR["cu_clean"]) + ["emotional_climax", "revelation", "opening_statement"],
        hide=lectern_hide, clean=True
    )
    cameras.append({"name": "CAM_lectern_cu", "type": "CU", "use_for": list(USE_FOR["cu_clean"]) + ["emotional_climax", "revelation", "opening_statement"], "hide": list(lectern_hide), "clean": True, "lens_mm": 100.0})

    # --- Jury panel / Audience reaction ---
    cam_jury = make_camera(
        "CAM_jury_panel",
        location=(0.5, 0.5, 1.55),
        target=(3.25, 2.90, 1.45),
        lens_mm=50.0, shot_type="MS",
        use_for=["jury_reaction", "audience_block", "establishing", "judgment"],
        hide=[], clean=False
    )
    cameras.append({"name": "CAM_jury_panel", "type": "MS", "use_for": ["jury_reaction", "audience_block", "establishing", "judgment"], "hide": [], "clean": False, "lens_mm": 50.0})

    # --- Gallery reaction ---
    cam_gallery = make_camera(
        "CAM_gallery_reaction",
        location=(0.0, 1.50, 1.55),
        target=(-2.20, -1.80, 0.45),
        lens_mm=35.0, shot_type="MS",
        use_for=["gallery_reaction", "audience_block"],
        hide=[], clean=False
    )
    cameras.append({"name": "CAM_gallery_reaction", "type": "MS", "use_for": ["gallery_reaction", "audience_block"], "hide": [], "clean": False, "lens_mm": 35.0})

    print(f"  ✅ [courtroom-coverage] Dynamic courtroom assembly complete. Generated {len(cameras)} cameras.")

    return {
        "archetype_id": "courtroom_main",
        "version": "1.0.0",
        "description": "Programmatic Dynamic Courtroom Staging & Camera Coverage System",
        "room": {"size_m": [9.0, 12.0, 3.6]},
        "slots": {
            "actors": actors,
            "hero_props": [],
            "fixed_props": []
        },
        "cameras": cameras,
        "lighting": lighting,
        "blocking_pattern": {
            "pattern_id": "face_to_face_seated_12p",
            "num_actors": 12,
            "arrangement": "face_to_face",
            "zone_requirements": []
        },
        "posture_variants": {
            "ACTOR_LAWYER": lawyer_variants,
            "ACTOR_OPPOSING_COUNSEL": opp_variants,
            "ACTOR_DEFENDANT": def_variants
        }
    }
