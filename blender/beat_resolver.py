"""
beat_resolver.py
================

Handles runtime beat resolution and application in Blender.
Positions active posture variants, hides non-active ones, calculates facing rotations,
and performs collision sweeps to displace background extras from active zones.
"""

from __future__ import annotations
import math
from typing import Optional, Any
import bpy
from mathutils import Vector
from beat_schema import Beat, BeatActorState, ResolvedBeatActor
from archetype_helpers import place_seated_on_furniture, yaw_to_face

def resolve_beat(shot: dict, beats: list[dict], set_root: bpy.types.Object, binding: dict = None, slot_to_obj_name: dict = None, catalog_path: str = None) -> Optional[list[ResolvedBeatActor]]:
    """Looks up shot["beat"], finds the matching Beat, and resolves its actor positions.

    Returns a list of ResolvedBeatActor or None.
    """
    beat_id = shot.get("beat")
    if not beat_id:
        return None

    # Find matching beat dict
    beat_dict = next((b for b in beats if b.get("beat_id") == beat_id), None)
    if not beat_dict:
        print(f"  ⚠️  Beat '{beat_id}' referenced by shot '{shot.get('shot_id')}' not found in beats.")
        return None

    # Hydrate Beat object
    beat = Beat.from_dict(beat_dict)

    # Resolve positions using set_root
    return beat.resolve_positions(set_root, binding=binding, slot_to_obj_name=slot_to_obj_name, catalog_path=catalog_path)


def apply_beat(resolved_actors: list[ResolvedBeatActor],
               posture_variants_meta: dict,
               slot_to_obj_name: dict,
               slot_to_character: dict,
               set_root: bpy.types.Object,
               hidden_states: list,
               transform_states: list,
               set_visibility_fn,
               binding: dict = None,
               is_preposed_set: bool = False,
               catalog_path: str = None,
               preloaded_actors: dict = None) -> dict:
    """Reposition and show/hide actor variants based on resolved beat actor states.

    resolved_actors: list of ResolvedBeatActor from resolve_beat()
    posture_variants_meta: standard posture_variants dictionary from template
    slot_to_obj_name: slot_id -> character_id mapping (step 5 dict)
    slot_to_character: slot_id -> character_id mapping (step 5 dict)
    set_root: the spawned standing set object root
    hidden_states: list to append visibility states to (for teardown)
    transform_states: list to append transform states to (for teardown)
    set_visibility_fn: the visibility setter helper from render_scene.py
    preloaded_actors: optional dict of actor_id -> bpy.types.Object to seed
        active_actor_objects with. Used by previs where all actors exist in the
        scene permanently, enabling cross-beat face resolution.
    """
    # 1. Map actor screenplay ID (e.g. SARAH) to slot_id (e.g. ACTOR_LAWYER)
    char_to_slot = {char_id: slot_id for slot_id, char_id in slot_to_character.items()}

    # Track the active variant object for each actor so we can resolve facing afterward
    active_actor_objects = dict(preloaded_actors) if preloaded_actors else {}

    preposed_actors = {}
    if is_preposed_set and binding and "standing_set_id" in binding:
        from beat_schema import _load_set_catalog_entry
        meta = _load_set_catalog_entry(catalog_path, binding["standing_set_id"])
        if meta:
            preposed_actors = meta.get("preposed_actors", {})

    # Hide characters that are not active in this beat
    active_actor_ids = {ra.actor_id for ra in resolved_actors}
    for slot_id, char_id in slot_to_character.items():
        if char_id not in active_actor_ids and slot_id not in active_actor_ids:
            # Hide all posture variants of this character
            all_variant_names = [char_id]
            if is_preposed_set and preposed_actors:
                all_variant_names = []
                for slot_name, actor_info in preposed_actors.items():
                    if slot_name == slot_id:
                        for pos_name, pos_info in actor_info.get("positions", {}).items():
                            b_obj = pos_info.get("blend_object")
                            if b_obj:
                                v_name = b_obj.replace(slot_id, char_id)
                                all_variant_names.append(v_name)
            else:
                variants = posture_variants_meta.get(slot_id, {})
                if variants:
                    all_variant_names = []
                    for p_name, v_data in variants.items():
                        base_name = v_data.get("object_name", slot_id)
                        suffix = base_name[len(slot_id):]
                        v_obj_name = char_id + suffix
                        all_variant_names.append(v_obj_name)
            for v_name in all_variant_names:
                v_obj = bpy.data.objects.get(v_name)
                if v_obj:
                    set_visibility_fn(v_obj, True, True, hidden_states)

    # First pass: place and show the active variants, hide non-active variants
    for resolved_actor in resolved_actors:
        actor_id = resolved_actor.actor_id # e.g. SARAH
        target_posture = resolved_actor.posture # e.g. standing / seated

        slot_id = char_to_slot.get(actor_id)
        if not slot_id:
            # Fallback: maybe actor_id is already slot_id
            slot_id = actor_id
            char_id = slot_to_character.get(slot_id, actor_id)
        else:
            char_id = actor_id

        # Look up all variants for this actor slot
        variants = {} if is_preposed_set else posture_variants_meta.get(slot_id, {})

        # Identify active variant name and all variant names
        active_obj_name = char_id
        all_variant_names = [char_id]

        if is_preposed_set and preposed_actors:
            all_variant_names = []
            active_blend_obj = slot_id  # default fallback
            for slot_name, actor_info in preposed_actors.items():
                if slot_name == slot_id:
                    # Clean the zone name to match catalog position keys
                    zone_clean = resolved_actor.zone
                    if zone_clean.endswith("_zone"):
                        zone_clean = zone_clean[:-5]
                    if zone_clean.startswith("room."):
                        zone_clean = zone_clean[5:]
                    
                    pos_data = actor_info.get("positions", {}).get(zone_clean) or actor_info.get("positions", {}).get(resolved_actor.zone)
                    if not pos_data:
                        # Try case insensitive match
                        for p_name, p_val in actor_info.get("positions", {}).items():
                            if p_name.lower() == zone_clean.lower() or p_name.lower() == resolved_actor.zone.lower():
                                pos_data = p_val
                                break
                    if not pos_data:
                        # Fallback to default position
                        pos_data = next((p for p in actor_info.get("positions", {}).values() if p.get("is_default")), None)
                        if pos_data is None and actor_info.get("positions"):
                            pos_data = list(actor_info.get("positions").values())[0]
                    if pos_data:
                        active_blend_obj = pos_data.get("blend_object", slot_id)
                    
                    for pos_name, p_val in actor_info.get("positions", {}).items():
                        b_obj = p_val.get("blend_object")
                        if b_obj:
                            v_name = b_obj.replace(slot_id, char_id)
                            all_variant_names.append(v_name)
            active_obj_name = active_blend_obj.replace(slot_id, char_id)
        elif variants:
            # Reset all_variant_names from the metadata
            all_variant_names = []
            active_variant_found = False
            for p_name, v_data in variants.items():
                base_name = v_data.get("object_name", slot_id)
                suffix = base_name[len(slot_id):]
                v_obj_name = char_id + suffix
                all_variant_names.append(v_obj_name)

                # Check if this variant matches the posture
                if p_name == target_posture:
                    active_obj_name = v_obj_name
                    active_variant_found = True

            # If the target posture wasn't found in variants, fallback
            if not active_variant_found:
                # Soft-matching fallback
                standing_likes = {"standing", "crouching", "leaning", "walk", "run"}
                seated_likes = {"seated", "sitting", "seated_at_table", "seated_at_bar"}
                
                fallback_posture = None
                if target_posture in standing_likes:
                    for p in ["standing"] + list(standing_likes):
                        if p in variants:
                            fallback_posture = p
                            break
                elif target_posture in seated_likes:
                    for p in ["seated_at_table", "seated", "seated_at_bar"] + list(seated_likes):
                        if p in variants:
                            fallback_posture = p
                            break
                
                if fallback_posture is None and variants:
                    fallback_posture = list(variants.keys())[0]

                if fallback_posture in variants:
                    v_data = variants[fallback_posture]
                    base_name = v_data.get("object_name", slot_id)
                    suffix = base_name[len(slot_id):]
                    active_obj_name = char_id + suffix
                    active_variant_found = True
                    print(f"  ℹ️  Soft-matched target posture '{target_posture}' to variant posture '{fallback_posture}' for '{slot_id}'.")
                else:
                    print(f"  ⚠️  Posture '{target_posture}' not defined for '{slot_id}' in variants. Falling back.")
        else:
            # No template-defined variants. Check if preloaded_actors has
            # posture-suffixed variants for this character (previs mode).
            if preloaded_actors:
                all_variant_names = []
                active_variant_found = False
                for key in preloaded_actors:
                    # Match keys like "DR_VALENTINE", "DR_VALENTINE_seated", "DR_VALENTINE_crouching"
                    # Exclude child mesh/rig/bone_shape objects so they are not treated as posture variants
                    if (key == char_id or key.startswith(char_id + "_")) and not any(key.endswith(ext) for ext in [".mesh", ".rig", ".bone_shape_arrow", ".bone_shape_circle", ".bone_shape_sphere"]):
                        all_variant_names.append(key)
                        # Check if this key's posture suffix matches target_posture
                        suffix = key[len(char_id):]
                        if suffix:
                            variant_posture = suffix.lstrip("_")
                            if variant_posture == target_posture:
                                active_obj_name = key
                                active_variant_found = True
                
                # Deduplicate while preserving order
                seen = set()
                deduped = []
                for v in all_variant_names:
                    if v not in seen:
                        seen.add(v)
                        deduped.append(v)
                all_variant_names = deduped
                
                if not active_variant_found:
                    # Soft match: for "seated" try "seated" suffix, for "standing" use bare char_id
                    standing_likes = {"standing", "walk", "run", "leaning"}
                    seated_likes = {"seated", "sitting", "crouching"}
                    if target_posture in standing_likes:
                        active_obj_name = char_id
                    elif target_posture in seated_likes:
                        # Try exact suffix match
                        for v in all_variant_names:
                            if v != char_id and target_posture in v:
                                active_obj_name = v
                                active_variant_found = True
                                break
                    if not active_variant_found:
                        active_obj_name = char_id  # fallback to base
            else:
                # No variants and no preloaded actors, object name is just char_id
                active_obj_name = char_id

        # Show the active variant
        active_obj = bpy.data.objects.get(active_obj_name)
        if not active_obj:
            active_obj = bpy.data.objects.get(char_id) or bpy.data.objects.get(actor_id)
            if active_obj:
                active_obj_name = active_obj.name
        if active_obj:
            active_actor_objects[actor_id] = active_obj
            if char_id:
                active_actor_objects[char_id] = active_obj
            if slot_id:
                active_actor_objects[slot_id] = active_obj

            set_visibility_fn(active_obj, False, False, hidden_states)

            # Save transform state for restoration
            transform_states.append({
                "obj": active_obj,
                "location": active_obj.location.copy(),
                "rotation_euler": active_obj.rotation_euler.copy()
            })

            # Reposition active variant at resolved_actor.position
            target_posture = resolved_actor.posture or ""
            seated_postures = {"seated", "sitting", "crouching"}
            if target_posture in seated_postures:
                # Seated characters need hip-Z compensation: the mannequin mesh
                # has hips ~0.8m above the root in local space, so direct
                # placement at the zone Z would float the character.
                # place_seated_on_furniture calculates the correct root Z so
                # the hips snap lands on the seat surface.
                active_obj.location = (resolved_actor.position.x, resolved_actor.position.y, active_obj.location.z)
                bpy.context.view_layer.update()
                place_seated_on_furniture(active_obj, resolved_actor.position, fallback_lift_z=0.0)
            else:
                active_obj.location = (resolved_actor.position.x, resolved_actor.position.y, resolved_actor.position.z)

            # Hide all other variants of this actor and co-locate them
            # with the active variant so keyframes track the character's
            # logical position (prevents interpolation jumps when unhiding)
            for v_name in all_variant_names:
                if v_name != active_obj_name:
                    v_obj = bpy.data.objects.get(v_name)
                    if v_obj:
                        set_visibility_fn(v_obj, True, True, hidden_states)
                        v_obj.location = active_obj.location.copy()

            bpy.context.view_layer.update()
        else:
            print(f"  ❌ Active variant object '{active_obj_name}' for actor '{actor_id}' not found in scene.")

    # Second pass: compute and apply yaw rotation (facing) for active variants
    for resolved_actor in resolved_actors:
        actor_id = resolved_actor.actor_id
        active_obj = active_actor_objects.get(actor_id)
        if not active_obj:
            continue
        # For seated or lying actors, keep the spawned/default yaw to avoid turning sideways on furniture/beds
        target_posture = resolved_actor.posture or "standing"
        if target_posture.startswith("seated") or "lying" in target_posture:
            active_obj.rotation_euler = (0.0, 0.0, math.radians(resolved_actor.yaw_deg))
            continue

        face_target = resolved_actor.face
        yaw_deg = resolved_actor.yaw_deg

        if face_target:
            # Try to resolve 2D target coordinates
            target_xy = None

            # 1. Is it another actor in the beat?
            if face_target in active_actor_objects:
                other_obj = active_actor_objects[face_target]
                target_xy = (other_obj.location.x, other_obj.location.y)
            # 2. Is it a zone name in the set?
            else:
                # Normalize zone name
                zone_name = face_target
                if zone_name.startswith("room."):
                    zone_name = zone_name[len("room."):]

                # Lookup the zone empty
                beat_helper = Beat(beat_id=resolved_actor.beat_id, description="")
                zone_obj = beat_helper._find_zone_object(set_root, zone_name)
                if zone_obj:
                    pos = zone_obj.matrix_world.translation
                    target_xy = (pos.x, pos.y)

            # Compute and set the yaw if we resolved a target
            if target_xy is not None:
                # If target is too close to actor (e.g. self-zone target), keep default yaw
                dx = target_xy[0] - active_obj.location.x
                dy = target_xy[1] - active_obj.location.y
                dist = (dx**2 + dy**2)**0.5
                if dist >= 0.05:
                    yaw_deg = yaw_to_face((active_obj.location.x, active_obj.location.y), target_xy)
                else:
                    print(f"  ℹ️  Face target '{face_target}' is at same location as actor '{actor_id}' (dist {dist:.3f}m), keeping default yaw {yaw_deg:.1f}")
            else:
                print(f"  ⚠️  Could not resolve face target '{face_target}' for actor '{actor_id}', using default yaw.")

        # Set rotation euler
        active_obj.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))

    bpy.context.view_layer.update()
    return active_actor_objects


def displace_background_extras(resolved_actors: list[ResolvedBeatActor],
                              hidden_states: list,
                              set_visibility_fn):
    """Hides background extras that collide with the active actors' resolved positions."""
    for resolved_actor in resolved_actors:
        actor_pos = resolved_actor.position

        # Scan scene for background extras
        for obj in bpy.context.scene.collection.objects:
            if obj.name.startswith("BG_EXTRA_") or obj.get("is_extra"):
                # 2D distance check
                extra_pos = obj.location
                dist = ((actor_pos.x - extra_pos.x) ** 2 + (actor_pos.y - extra_pos.y) ** 2) ** 0.5
                if dist < 0.5: # 0.5m radius collision sweep
                    print(f"  👻 [beat-resolver] Displaced background extra '{obj.name}' (collides with active actor '{resolved_actor.actor_id}')")
                    set_visibility_fn(obj, True, True, hidden_states)
