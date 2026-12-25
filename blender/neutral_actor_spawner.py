"""
neutral_actor_spawner.py
========================

Spawns realistic neutral human models (sitting/standing) for named characters
in Blender scenes, deriving snap points (hips, head, eye, mouth, hands)
from skeletal bone positions at runtime.
"""

import bpy
import os
import math
from mathutils import Vector

# Cache loaded templates: posture -> list of hidden template root objects
_neutral_cache = {}


def load_shots_pose_library():
    """Load blender/pose_library/ under a non-colliding module name.

    Blender 5.x ships a built-in core addon named `pose_library` that shadows
    `from pose_library import ...` inside headless Blender sessions.
    """
    import importlib.util
    import sys

    mod_name = "shots_pose_library"
    existing = sys.modules.get(mod_name)
    if existing is not None:
        return existing
    pkg_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pose_library")
    init_py = os.path.join(pkg_dir, "__init__.py")
    if not os.path.isfile(init_py):
        raise ImportError(f"Missing shots pose library package at {init_py}")
    spec = importlib.util.spec_from_file_location(
        mod_name,
        init_py,
        submodule_search_locations=[pkg_dir],
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not create module spec for {init_py}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod

def _append_from_blend(blend_path, collection_name="Collection"):
    """Appends collection from blend file. Returns list of imported root objects (unlinked from scene collection)."""
    if not os.path.exists(blend_path):
        print(f"  ⚠️ [neutral-spawner] Blend file not found: {blend_path}")
        return None

    before_objs = set(bpy.data.objects)
    temp_coll = bpy.data.collections.new("TEMP_IMPORT")
    try:
        with bpy.data.libraries.load(blend_path, link=False) as (data_from, data_to):
            if collection_name in data_from.collections:
                data_to.collections = [collection_name]
            else:
                print(f"  ⚠️ [neutral-spawner] Collection '{collection_name}' not found in {blend_path}")
                bpy.data.collections.remove(temp_coll)
                return None

        for coll in data_to.collections:
            if coll is not None:
                temp_coll.children.link(coll)
    except Exception as e:
        print(f"  ⚠️ [neutral-spawner] Blend append failed: {e}")
        bpy.data.collections.remove(temp_coll)
        return None

    new_objs = set(bpy.data.objects) - before_objs
    if not new_objs:
        bpy.data.collections.remove(temp_coll)
        return None

    # Zero out object rotation on all imported template armatures
    for o in new_objs:
        if o.type == 'ARMATURE':
            o.rotation_euler = (0, 0, 0)
            o.rotation_quaternion = (1, 0, 0, 0)

    imported_roots = [o for o in new_objs if o.parent is None]
    # Remove temp collection so template objects remain in data unlinked from scene
    bpy.data.collections.remove(temp_coll)
    return imported_roots

def _get_or_create_actors_collection():
    coll_name = "08_Actors"
    coll = bpy.data.collections.get(coll_name)
    if not coll:
        coll = bpy.data.collections.new(coll_name)
        if coll_name not in bpy.context.scene.collection.children:
            try:
                bpy.context.scene.collection.children.link(coll)
            except Exception:
                pass
    return coll

def _duplicate_hierarchy(src_roots):
    """Duplicates src roots and their child hierarchies, deep-copying armature data and aligning armature rotations."""
    obj_map = {}
    dup_roots = []
    actors_coll = _get_or_create_actors_collection()
    
    def duplicate_tree(src):
        dup = src.copy()
        if dup.data:
            if src.type in ('ARMATURE', 'MESH'):
                dup.data = src.data.copy()
        if dup.type == 'ARMATURE':
            dup.rotation_euler = (0, 0, 0)
            dup.rotation_quaternion = (1, 0, 0, 0)
        if not any(c in dup.users_collection for c in [actors_coll]):
            actors_coll.objects.link(dup)
        obj_map[src] = dup
        for child in src.children:
            duplicate_tree(child)

    for src in src_roots:
        duplicate_tree(src)
        dup_roots.append(obj_map[src])

    for src, dup in obj_map.items():
        if src.parent is not None and src.parent in obj_map:
            dup.parent = obj_map[src.parent]

    for src, dup in obj_map.items():
        for mod in dup.modifiers:
            if mod.type == 'ARMATURE' and mod.object in obj_map:
                mod.object = obj_map[mod.object]

        if dup.type == 'ARMATURE':
            for pb in dup.pose.bones:
                for c in list(pb.constraints):
                    target_obj = getattr(c, "target", None)
                    if target_obj:
                        if target_obj in obj_map:
                            c.target = obj_map[target_obj]
                        elif target_obj in obj_map.values():
                            pass  # Already mapped to duplicated object hierarchy
                        else:
                            # Remove stale constraint targeting external template armatures
                            pb.constraints.remove(c)

    return dup_roots

def spawn_neutral_actor(instance_name, posture, location, yaw_deg=0.0, humans_dir=None, at_table=False, description=None, character_id=None, mannequin_color=None, pose_id=None, pose_layer="auto"):
    """
    Spawns a neutral MakeHuman model (sitting/standing) and sets up identity-based coloring
    and snap points.
    
    Args:
        instance_name: Unique object name (e.g. "ACTOR_A").
        posture: "sitting", "seated", "standing", "lying", or "kneeling".
        location: Vector or tuple (x, y, z) representing seat or standing position.
        yaw_deg: Yaw rotation in degrees.
        humans_dir: Path to directory containing the .blend files.
        at_table: When True and posture is seated, uses the table-optimized model
            (hands raised to rest on table surface). Matches the "optimized_for"
            tag in human_models.json.
        description: Optional screenplay description or shot details for pose matching.
        character_id: Optional character name (e.g. "SARAH").
        mannequin_color: Optional identity color (e.g. "red").
        pose_id: Optional pose preset ID from `blender/pose_library/presets/`.
        pose_layer: Pose application layer ("auto", "full_body", or "upper_body").
    """
    global _neutral_cache

    if humans_dir is None:
        # Resolve path relative to this script
        blender_dir = os.path.dirname(os.path.abspath(__file__))
        humans_dir = os.path.join(blender_dir, "humans")
    else:
        humans_dir = os.path.abspath(humans_dir)

    # Normalize posture name
    posture = posture.lower()
    
    # Determine base category
    if posture in ["sitting", "seated"]:
        base_posture = "seated"
        is_seated = True
        # Default to sitting_neutral (arms resting naturally on upper thighs/lap) rather than
        # sitting_neutral_table (whose outstretched horizontal forearms hover in mid-air above standard desks/tables).
        default_model_id = "sitting_neutral"
    elif posture in ["standing", "walking", "walk", "stride"]:
        base_posture = "standing"
        is_seated = False
        default_model_id = "standing_neutral_01"
    elif posture in ["lying", "lying_propped", "lay"]:
        base_posture = "lying"
        is_seated = False
        default_model_id = "lying_neutral_03" if posture == "lying_propped" else "lying_neutral_01"
    elif posture in ["kneeling", "kneel", "crouching", "crouch"]:
        base_posture = "standing"
        is_seated = False
        default_model_id = "standing_neutral_01"
        if not pose_id:
            pose_id = "kneeling_one_knee_down"
    else:
        # Fallback to standing if unrecognized
        base_posture = "standing"
        is_seated = False
        default_model_id = "standing_neutral_01"

    # Look up model entry from human_models.json for hip_z and filename
    registry_path = os.path.join(humans_dir, "human_models.json")
    model_entry = None
    model_id = default_model_id

    if os.path.exists(registry_path):
        import json
        with open(registry_path, "r") as f:
            registry = json.load(f)

        # 1. Filter candidates by base posture (word-boundary matching to
        #    avoid 'stand' matching 'standard' in sitting model descriptions)
        import re as _re
        def _has_word(word, text):
            """True if `word` appears as a whole word in `text`."""
            return bool(_re.search(r'\b' + _re.escape(word) + r'(?:ing|s)?\b', text))

        candidates = []
        for entry in registry.get("neutral", []):
            eid = entry["id"].lower()
            desc_val = entry.get("description", "").lower()
            if base_posture == "seated":
                if "sitting" in eid or "seated" in eid or _has_word("sit", desc_val) or _has_word("seated", desc_val):
                    candidates.append(entry)
            elif base_posture == "standing":
                if "standing" in eid or "walking" in eid or _has_word("standing", desc_val) or _has_word("walking", desc_val):
                    candidates.append(entry)
            elif base_posture == "lying":
                if "lying" in eid or _has_word("lay", desc_val) or _has_word("lying", desc_val):
                    candidates.append(entry)

        # 2. Score candidates if description is provided
        best_score = -1
        matched_entry = None

        if description and candidates:
            desc_lower = description.lower()
            
            # Map of manual high-priority keywords for each model to ensure very accurate mapping
            # Format: (weight, list of keywords)
            keywords_map = {
                "sitting_neutral": (25, ["natural", "upright", "thighs", "relax", "seated", "sitting", "chair", "desk", "table"]),
                "sitting_neutral_table": (25, ["arms resting on table", "hands on table", "arms on table"]),
                "standing_neutral_01": (25, ["upright", "side", "together", "attention", "straight"]),
                "standing_neutral_02": (25, ["weight-shift", "contrapposto", "relaxed", "casual", "shift", "leaning"]),
                "standing_neutral_03": (25, ["phone", "read", "scroll", "device", "mobile", "cell"]),
                "standing_neutral_04": (15, ["door", "enter", "exit", "open", "handle", "grip", "gateway"]),
                "standing_neutral_05": (25, ["shock", "surprise", "gasp", "scare", "fright", "raise hand"]),
                "standing_neutral_06": (25, ["aggression", "command", "point", "angry", "threat", "order", "shout"]),
                "standing_neutral_07": (25, ["defeat", "sorrow", "sad", "slump", "bowed", "depress", "grief", "cry"]),
                "lying_neutral_01": (25, ["side", "together", "straight"]),
                "lying_neutral_02": (25, ["across chest", "legs apart", "spread"]),
                "lying_neutral_03": (25, ["pillow", "prop", "recline", "tilt back"]),
                "walking_neutral_01": (25, ["walk", "stride", "step", "stride", "motion", "transit"])
            }

            for cand in candidates:
                cand_id = cand["id"]
                cand_desc = cand.get("description", "").lower()
                score = 0
                
                # Check manual keywords (highest weight) using whole-word boundary matching
                # so short words (e.g. "eat", "bar") never substring-match "featured", "sweater", or "baritone".
                if cand_id in keywords_map:
                    weight, kw_list = keywords_map[cand_id]
                    for kw in kw_list:
                        if " " in kw or "-" in kw:
                            if kw in desc_lower:
                                score += weight
                        elif _has_word(kw, desc_lower):
                            score += weight
                
                # Check general word overlap
                import re
                words_cand = set(re.findall(r'\b\w{3,}\b', cand_desc))
                words_desc = set(re.findall(r'\b\w{3,}\b', desc_lower))
                
                # Exclude common stop words
                stop_words = {"mannequin", "standard", "with", "the", "and", "for", "this", "that", "under", "over"}
                words_cand = words_cand - stop_words
                words_desc = words_desc - stop_words
                
                # Perform substring matching for word variants (e.g. shock/shocked, walk/walking)
                overlap_count = 0
                for wc in words_cand:
                    for wd in words_desc:
                        if wc == wd or (len(wc) >= 4 and wc in wd) or (len(wd) >= 4 and wd in wc):
                            overlap_count += 1
                            break
                score += overlap_count * 2
                
                if cand_id == "sitting_neutral":
                    score += 10
                
                if score > best_score:
                    best_score = score
                    matched_entry = cand

            if matched_entry and best_score > 0:
                model_id = matched_entry["id"]
                print(f"  🎯 [neutral-spawner] Matched description to '{model_id}' (score {best_score}) using query: '{description}'")

        # Find the model_entry in the registry
        for entry in registry.get("neutral", []):
            if entry["id"] == model_id:
                model_entry = entry
                break

    if model_entry:
        model_file = model_entry["file"]
        hip_z = model_entry.get("hip_z", 0.85 if is_seated else 0.0)
    else:
        # Fallback if registry lookup fails
        model_file = f"{model_id}.blend"
        hip_z = 0.85 if is_seated else 0.0

    # Check if cached objects are still valid
    if model_file in _neutral_cache:
        valid_roots = []
        for r in _neutral_cache[model_file]:
            try:
                _ = r.name
                if r.name in bpy.data.objects:
                    valid_roots.append(r)
            except Exception:
                pass
        if not valid_roots:
            del _neutral_cache[model_file]

    # Load into template cache if not already loaded
    if model_file not in _neutral_cache:
        blend_path = os.path.join(humans_dir, model_file)
        imported_roots = _append_from_blend(blend_path, "Collection")
        if not imported_roots:
            raise RuntimeError(f"Failed to load neutral model template: {blend_path}")

        # Hide template objects
        for r in imported_roots:
            r.hide_viewport = True
            r.hide_render = True
            for child in r.children_recursive:
                child.hide_viewport = True
                child.hide_render = True
        _neutral_cache[model_file] = imported_roots

    # Duplicate from template cache
    obj_roots = _duplicate_hierarchy(_neutral_cache[model_file])

    for r in obj_roots:
        r.hide_viewport = False
        r.hide_render = False
        for child in r.children_recursive:
            if "bone_shape" in child.name:
                child.hide_viewport = True
                child.hide_render = True
            else:
                child.hide_viewport = False
                child.hide_render = False

    # Find armature object or fallback mesh object in duplicate hierarchy
    armature_obj = None
    mesh_obj = None
    for r in obj_roots:
        if r.type == 'ARMATURE':
            armature_obj = r
        elif r.type == 'MESH' and not mesh_obj:
            mesh_obj = r
        for child in r.children_recursive:
            if child.type == 'ARMATURE' and not armature_obj:
                armature_obj = child
            elif child.type == 'MESH' and not mesh_obj:
                mesh_obj = child

    if not armature_obj and not mesh_obj:
        raise RuntimeError("No armature or mesh found in neutral model!")

    # Create parent Empty root object
    root = bpy.data.objects.new(instance_name, None)
    root.empty_display_type = "PLAIN_AXES"
    root.empty_display_size = 0.1
    actors_coll = _get_or_create_actors_collection()
    actors_coll.objects.link(root)

    # Parent all root objects under wrapper empty
    for obj_root in obj_roots:
        obj_root.parent = root
        # Rotate the child armature/mesh by 180 degrees so that the neutral model locally faces +Y
        obj_root.rotation_euler = (0, 0, math.radians(180))

    # Rename duplicated objects from generic "Human.NNN" to character-based names
    for obj_root in obj_roots:
        for obj in [obj_root] + list(obj_root.children_recursive):
            if obj.type == 'ARMATURE':
                obj.name = f"{instance_name}.rig"
                if obj.data:
                    obj.data.name = f"{instance_name}.rig"
            elif obj.type == 'MESH':
                obj.name = f"{instance_name}.mesh"
                if obj.data:
                    obj.data.name = f"{instance_name}.mesh"
            elif obj.type == 'EMPTY' and "bone_shape" in obj.name:
                # Preserve the shape suffix (arrow, circle, sphere)
                suffix = obj.name.rsplit("bone_shape_", 1)[-1].split(".")[0]
                obj.name = f"{instance_name}.bone_shape_{suffix}"

    # Store custom properties on root
    root["is_neutral_actor"] = True
    root["posture"] = posture
    root["default_posture"] = posture
    root["hip_z_override"] = hip_z
    if character_id:
        root["character_id"] = character_id
    if mannequin_color:
        root["mannequin_color"] = mannequin_color
        try:
            from render_scene import _get_or_create_id_material_by_name
            mat = _get_or_create_id_material_by_name(mannequin_color)
            for r in obj_roots:
                for obj in [r] + list(r.children_recursive):
                    if obj.type == 'MESH':
                        if obj.data.materials:
                            obj.data.materials[0] = mat
                        else:
                            obj.data.materials.append(mat)
        except Exception as e:
            print(f"  ⚠️ Could not apply mannequin color material: {e}")

    # Position the root: seated models are offset so hip height aligns with seat Z
    loc_z = location[2] if hasattr(location, "__getitem__") else location.z
    if pose_id and armature_obj and armature_obj.pose:
        try:
            _pose_lib = load_shots_pose_library()
            applied_preset = _pose_lib.apply_pose_by_id(armature_obj, pose_id, layer=pose_layer)
            root["pose_id"] = pose_id
            if (
                is_seated
                and applied_preset.get("layer") == "full_body"
                and applied_preset.get("seat_height_m") is not None
            ):
                hip_z = float(applied_preset["seat_height_m"])
                root["hip_z_override"] = hip_z
        except Exception as e:
            print(f"  ⚠️ [neutral-spawner] Could not apply pose preset '{pose_id}': {e}")

    if is_seated:
        z_offset = loc_z - hip_z
    else:
        z_offset = loc_z

    root.location = Vector((location[0], location[1], z_offset))
    root.rotation_euler = (0, 0, math.radians(yaw_deg))

    # Force dependency update so bone/mesh matrices are computed in world space
    bpy.context.view_layer.update()

    # Define snap points to inject
    # format: snap_name -> (bone_name_or_None, world_pos)
    snaps_to_create = {}

    if armature_obj and armature_obj.pose:
        def get_bone_world_head(bone_name):
            pb = armature_obj.pose.bones.get(bone_name)
            if pb:
                return armature_obj.matrix_world @ pb.head
            return None

        def get_bone_world_tail(bone_name):
            pb = armature_obj.pose.bones.get(bone_name)
            if pb:
                return armature_obj.matrix_world @ pb.tail
            return None

        hips_pos = get_bone_world_head("root")
        if hips_pos:
            snaps_to_create["hips"] = ("root", hips_pos)

        head_pos = get_bone_world_tail("head")
        if head_pos:
            snaps_to_create["head"] = ("head", head_pos)

        eye_l = get_bone_world_head("eye.L")
        eye_r = get_bone_world_head("eye.R")
        if eye_l and eye_r:
            eye_pos = 0.5 * (eye_l + eye_r)
            snaps_to_create["eye"] = ("head", eye_pos)

        jaw_head = get_bone_world_head("jaw")
        jaw_tail = get_bone_world_tail("jaw")
        if jaw_head and jaw_tail:
            mouth_pos = 0.3 * jaw_head + 0.7 * jaw_tail
            snaps_to_create["mouth"] = ("head", mouth_pos)

        hand_l_pos = get_bone_world_tail("wrist.L")
        if hand_l_pos:
            snaps_to_create["hand_l"] = ("wrist.L", hand_l_pos)
        hand_r_pos = get_bone_world_tail("wrist.R")
        if hand_r_pos:
            snaps_to_create["hand_r"] = ("wrist.R", hand_r_pos)
    elif mesh_obj:
        world_verts = [mesh_obj.matrix_world @ v.co for v in mesh_obj.data.vertices]
        min_z = min(v.z for v in world_verts)
        max_z = max(v.z for v in world_verts)
        min_x = min(v.x for v in world_verts)
        max_x = max(v.x for v in world_verts)
        min_y = min(v.y for v in world_verts)
        max_y = max(v.y for v in world_verts)
        center_x = (min_x + max_x) / 2.0
        center_y = (min_y + max_y) / 2.0

        snaps_to_create["hips"] = (None, Vector((center_x, center_y, min_z + (max_z - min_z) * 0.55)))
        snaps_to_create["head"] = (None, Vector((center_x, center_y, max_z - 0.08)))
        snaps_to_create["eye"] = (None, Vector((center_x, center_y + 0.1, max_z - 0.12)))
        snaps_to_create["mouth"] = (None, Vector((center_x, center_y + 0.1, max_z - 0.18)))
        snaps_to_create["hand_l"] = (None, Vector((min_x, center_y, min_z + (max_z - min_z) * 0.5)))
        snaps_to_create["hand_r"] = (None, Vector((max_x, center_y, min_z + (max_z - min_z) * 0.5)))

    # Inject the snap empties and parent them to their target bone or root
    actors_coll = _get_or_create_actors_collection()
    for snap_name, (bone_name, world_pos) in snaps_to_create.items():
        empty = bpy.data.objects.new(snap_name, None)
        empty.empty_display_type = "PLAIN_AXES"
        empty.empty_display_size = 0.05
        empty["snap_name"] = snap_name
        actors_coll.objects.link(empty)

        empty.location = world_pos

        if armature_obj and bone_name and armature_obj.pose and bone_name in armature_obj.pose.bones:
            empty.parent = armature_obj
            empty.parent_type = 'BONE'
            empty.parent_bone = bone_name
            empty.matrix_world.translation = world_pos
        else:
            empty.parent = root
            empty.matrix_world.translation = world_pos

    # Final viewport update
    bpy.context.view_layer.update()
    return root
