"""
render_scene.py
===============

Renderer for templated scenes. Loads an archetype, binds slots, 
applies perturbation, and batch-renders reference images.
"""

import bpy
import json
import os
import sys
import random
import math
import hashlib
from mathutils import Vector, Euler
from typing import List, Dict, Any, Optional, Tuple
import re

# Local modules
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from asset_loader import AssetLibrary
except ImportError:
    AssetLibrary = None

try:
    from blocking_pattern import BlockingPattern, build_match_prompt, parse_match_result
except ImportError:
    BlockingPattern = None

try:
    from archetypes import BUILDERS as ARCHETYPE_BUILDERS
except ImportError:
    ARCHETYPE_BUILDERS = {}

try:
    from archetype_helpers import reset_scene, set_skip_environment, place_seated_on_furniture, snap_world, yaw_to_face, get_mesh_children, make_camera, spawn_rigged_camera
except ImportError:
    reset_scene = None
    set_skip_environment = None
    place_seated_on_furniture = None
    snap_world = None
    yaw_to_face = None
    get_mesh_children = None

def get_or_create_depth_material():
    mat_name = "CineNodeDepthMaterial"
    if mat_name in bpy.data.materials:
        return bpy.data.materials[mat_name]
        
    mat = bpy.data.materials.new(mat_name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    nodes.clear()
    
    output = nodes.new('ShaderNodeOutputMaterial')
    emit = nodes.new('ShaderNodeEmission')
    cam_data = nodes.new('ShaderNodeCameraData')
    
    map_range = nodes.new('ShaderNodeMapRange')
    map_range.inputs[1].default_value = 0.1 
    map_range.inputs[2].default_value = 10.0 
    map_range.inputs[3].default_value = 1.0 
    map_range.inputs[4].default_value = 0.0 
    
    mat.node_tree.links.new(cam_data.outputs['View Distance'], map_range.inputs[0])
    mat.node_tree.links.new(map_range.outputs[0], emit.inputs[0])
    mat.node_tree.links.new(emit.outputs[0], output.inputs[0])
    
    return mat


def _get_mesh_children_local(obj):
    meshes = []
    if obj.type == 'MESH' and obj.data:
        meshes.append(obj)
    for child in obj.children:
        meshes.extend(_get_mesh_children_local(child))
    return meshes


def _is_hierarchy_hidden(obj, original_hide_render=None):
    curr = obj
    while curr:
        if original_hide_render and curr in original_hide_render:
            if original_hide_render[curr]:
                return True
        elif curr.hide_render:
            return True
        curr = curr.parent
    return False


def _get_or_create_id_material(color_name, base_col, pure_emission=False):
    """Create a colored material for character mannequins (BSDF shaded for standard/previs renders, Emission for flat ID pass)."""
    prefix = "CineNodeIdPass_EMISSION_" if pure_emission else "CineNodeIdPass_"
    mat_name = f"{prefix}{color_name.upper()}"
    if mat_name in bpy.data.materials:
        mat = bpy.data.materials[mat_name]
        mat.diffuse_color = base_col
        return mat
        
    mat = bpy.data.materials.new(mat_name)
    mat.diffuse_color = base_col
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    nodes.clear()
    
    output = nodes.new('ShaderNodeOutputMaterial')
    
    if pure_emission:
        emit = nodes.new('ShaderNodeEmission')
        if 'Color' in emit.inputs:
            emit.inputs['Color'].default_value = base_col
        else:
            emit.inputs[0].default_value = base_col
        if 'Strength' in emit.inputs:
            emit.inputs['Strength'].default_value = 1.0
        else:
            emit.inputs[1].default_value = 1.0
        mat.node_tree.links.new(emit.outputs[0], output.inputs[0])
    else:
        bsdf = nodes.new('ShaderNodeBsdfPrincipled')
        if 'Base Color' in bsdf.inputs:
            bsdf.inputs['Base Color'].default_value = base_col
        else:
            bsdf.inputs[0].default_value = base_col
        if 'Roughness' in bsdf.inputs:
            bsdf.inputs['Roughness'].default_value = 0.50
        mat.node_tree.links.new(bsdf.outputs[0], output.inputs[0])
        
    return mat


def _get_or_create_id_material_by_name(color_name, pure_emission=False):
    identity_colors = {
        "red": (1.0, 0.0, 0.0, 1.0),
        "green": (0.0, 0.8, 0.1, 1.0),
        "blue": (0.0, 0.1, 0.9, 1.0),
        "yellow": (1.0, 1.0, 0.0, 1.0),
        "purple": (0.5, 0.0, 0.5, 1.0),
        "cyan": (0.0, 1.0, 1.0, 1.0)
    }
    col = identity_colors.get(color_name.lower())
    if not col:
        col = (0.6, 0.6, 0.6, 1.0)
    return _get_or_create_id_material(color_name, col, pure_emission=pure_emission)


def _get_or_create_holdout_material():
    """Return a pure Holdout shader material so solid set geometry occludes actors in the ID pass."""
    mat_name = "__ID_PASS_HOLDOUT__"
    mat = bpy.data.materials.get(mat_name)
    if mat is not None:
        return mat
    mat = bpy.data.materials.new(mat_name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    holdout = nt.nodes.new("ShaderNodeHoldout")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(holdout.outputs["Holdout"], out.inputs["Surface"])
    return mat


def _is_transparent_occluder_mesh(obj):
    """Return True for glass/window/transparent meshes that should not occlude actors behind them."""
    name_lower = obj.name.lower()
    if any(tok in name_lower for tok in ("glass", "window_pane", "windshield", "transparent", "mirror_glass")):
        return True
    mats = getattr(obj.data, "materials", None)
    if not mats:
        return False
    has_material = False
    for mat in mats:
        if mat is None:
            continue
        has_material = True
        if not getattr(mat, "use_nodes", False) or not getattr(mat, "node_tree", None):
            return False
        mat_transparent = False
        for node in mat.node_tree.nodes:
            if node.type in ("BSDF_GLASS", "BSDF_TRANSPARENT"):
                mat_transparent = True
                break
            if node.type == "BSDF_PRINCIPLED":
                trans = node.inputs.get("Transmission Weight") or node.inputs.get("Transmission")
                alpha = node.inputs.get("Alpha")
                if (trans is not None and trans.default_value > 0.3) or (
                    alpha is not None and alpha.default_value < 0.8
                ):
                    mat_transparent = True
                    break
        if not mat_transparent:
            return False
    return has_material


def _render_id_pass(shot_dir, id_pass_fn, binding, slot_to_obj_name):
    """Renders a flat-shaded ID pass with pure emission mannequin colors and transparent holdout occlusion."""
    id_pass_path = os.path.join(shot_dir, id_pass_fn)
    
    # Save states
    original_engine = bpy.context.scene.render.engine
    original_film_transparent = bpy.context.scene.render.film_transparent
    original_color_mode = bpy.context.scene.render.image_settings.color_mode
    original_color_depth = bpy.context.scene.render.image_settings.color_depth
    original_filepath = bpy.context.scene.render.filepath
    original_material_override = bpy.context.scene.view_layers[0].material_override
    original_view_transform = bpy.context.scene.view_settings.view_transform
    
    original_hide_render = {}
    for obj in bpy.data.objects:
        original_hide_render[obj] = obj.hide_render

    # Find hero meshes and override materials
    hero_mesh_objects = set()
    original_mesh_materials = {}
    
    for slot_id, actor_data in binding["slots"].items():
        if not slot_id.startswith("ACTOR_"):
            continue
        char_id = actor_data.get("character_id", "")
        
        # Collect all objects representing this character slot or posture variant
        candidate_objs = []
        for obj in bpy.data.objects:
            role = obj.get("actor_role", "")
            c_id = obj.get("character_id", "")
            name = obj.name
            
            if role == slot_id or (c_id and (c_id == char_id or c_id.startswith(char_id + "_"))):
                candidate_objs.append(obj)
            elif name == slot_id or name == char_id or name.startswith(slot_id + "_") or (char_id and name.startswith(char_id + "_")):
                candidate_objs.append(obj)

        for actor_obj in candidate_objs:
            mannequin_color = actor_obj.get("mannequin_color", "")
            if not mannequin_color and actor_obj.parent:
                mannequin_color = actor_obj.parent.get("mannequin_color", "")
            if not mannequin_color:
                primary_name = slot_to_obj_name.get(slot_id, slot_id)
                primary_obj = bpy.data.objects.get(primary_name)
                if primary_obj:
                    mannequin_color = primary_obj.get("mannequin_color", "")
            
            if not mannequin_color:
                mannequin_color = actor_data.get("mannequin_color", "red")
                
            meshes = []
            if get_mesh_children:
                try:
                    meshes = get_mesh_children(actor_obj)
                except Exception as e:
                    meshes = _get_mesh_children_local(actor_obj)
            else:
                meshes = _get_mesh_children_local(actor_obj)
                
            id_mat = _get_or_create_id_material_by_name(mannequin_color, pure_emission=True)
            for m in meshes:
                hero_mesh_objects.add(m)
                if m.data and m.data not in original_mesh_materials:
                    original_mesh_materials[m.data] = list(m.data.materials)
                    m.data.materials.clear()
                    m.data.materials.append(id_mat)

    hero_mesh_data = {m.data for m in hero_mesh_objects if m.data}
    holdout_mat = _get_or_create_holdout_material()

    # Configure visibility: hero actors get emission ID colors, opaque set/furniture meshes get Holdout
    # so walls, dividers, and tables properly occlude mannequins in depth while keeping alpha=0.
    active_cam = bpy.context.scene.camera
    for obj in bpy.data.objects:
        if obj == active_cam:
            obj.hide_render = False
        elif obj in hero_mesh_objects:
            obj.hide_render = _is_hierarchy_hidden(obj, original_hide_render)
        elif (
            obj.type == 'MESH'
            and not _is_hierarchy_hidden(obj, original_hide_render)
            and obj.data
            and obj.data not in hero_mesh_data
            and not _is_transparent_occluder_mesh(obj)
        ):
            if obj.data not in original_mesh_materials:
                original_mesh_materials[obj.data] = list(obj.data.materials)
                obj.data.materials.clear()
                obj.data.materials.append(holdout_mat)
            obj.hide_render = False
        else:
            obj.hide_render = True

    # Configure render settings
    bpy.context.scene.render.engine = 'BLENDER_EEVEE'
    bpy.context.scene.render.film_transparent = True
    bpy.context.scene.render.image_settings.color_mode = 'RGBA'
    bpy.context.scene.render.image_settings.color_depth = '8'
    bpy.context.scene.render.filepath = id_pass_path
    bpy.context.scene.view_layers[0].material_override = None
    bpy.context.scene.view_settings.view_transform = 'Standard'

    print(f"  📸 Rendering ID Pass to {id_pass_path}...")
    try:
        bpy.ops.render.render(write_still=True)
    except Exception as e:
        print(f"  ❌ Error rendering ID pass: {e}")
    finally:
        # Restore materials
        for mesh_data, mats in original_mesh_materials.items():
            try:
                mesh_data.materials.clear()
                for mat in mats:
                    mesh_data.materials.append(mat)
            except Exception as e:
                print(f"  ⚠️ Error restoring materials for {mesh_data.name}: {e}")

        # Restore visibility
        for obj, hide in original_hide_render.items():
            try:
                obj.hide_render = hide
            except Exception:
                pass

        # Restore settings
        bpy.context.scene.render.engine = original_engine
        bpy.context.scene.render.film_transparent = original_film_transparent
        bpy.context.scene.render.image_settings.color_mode = original_color_mode
        bpy.context.scene.render.image_settings.color_depth = original_color_depth
        bpy.context.scene.render.filepath = original_filepath
        bpy.context.scene.view_layers[0].material_override = original_material_override
        bpy.context.scene.view_settings.view_transform = original_view_transform


# Character body-part name prefixes — these are the geometry pieces
# created by the asset_builders character functions (torso, pelvis,
# limbs, head, shoes) that ship without materials.
_CHARACTER_BODY_PREFIXES = (
    "torso", "pelvis", "neck", "head",
    "upper_arm_", "forearm_", "hand_",
    "thigh_", "shin_", "shoe_",
    "nose",
)


def _get_or_create_skin_material():
    """Warm skin-tone Principled BSDF for character mannequins."""
    mat_name = "CineNodeSkin"
    mat = bpy.data.materials.get(mat_name)
    if mat is not None:
        return mat

    mat = bpy.data.materials.new(mat_name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.82, 0.68, 0.55, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.70
        # Slight subsurface warmth for visual softness
        sss_input = bsdf.inputs.get("Subsurface Weight") or bsdf.inputs.get("Subsurface")
        if sss_input:
            sss_input.default_value = 0.15
    return mat


def _get_or_create_fallback_material():
    """Neutral mid-grey for any mesh object that has no material at all."""
    mat_name = "CineNodeFallback"
    mat = bpy.data.materials.get(mat_name)
    if mat is not None:
        return mat

    mat = bpy.data.materials.new(mat_name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.55, 0.55, 0.55, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.65
    return mat


def _ensure_scene_materials():
    """Walk all mesh objects and apply materials where missing.

    - Character body parts (torso, limbs, head, etc.) get a warm skin tone
    - Any other mesh with zero material slots gets a neutral fallback

    This is called once before rendering, after all geometry is in place.
    """
    skin_mat = _get_or_create_skin_material()
    fallback_mat = _get_or_create_fallback_material()
    skin_count = 0
    fallback_count = 0

    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue
        if not hasattr(obj.data, 'materials'):
            continue

        has_material = (len(obj.data.materials) > 0
                        and obj.data.materials[0] is not None)

        if has_material:
            continue

        # Check if this is a character body part
        obj_lower = obj.name.lower()
        is_body_part = any(obj_lower.startswith(p) or
                          ("." in obj_lower and
                           obj_lower.split(".", 1)[0].endswith(p.rstrip("_")))
                          for p in _CHARACTER_BODY_PREFIXES)

        if is_body_part:
            obj.data.materials.append(skin_mat)
            skin_count += 1
        else:
            obj.data.materials.append(fallback_mat)
            fallback_count += 1

    if skin_count or fallback_count:
        print(f"  🎨 Applied materials: {skin_count} skin, "
              f"{fallback_count} fallback")

    # Apply city skyline texture to window backdrops
    _apply_backdrop_textures()


# ---------------------------------------------------------------------------
# Window Backdrop Textures
# ---------------------------------------------------------------------------

# Resolve the textures directory relative to this script
_TEXTURES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "textures")


def _get_or_create_skyline_material():
    """Create an image-textured emissive material for window backdrops.

    Uses Generated UV coordinates (flat projection) so the texture maps
    correctly onto the backdrop plane without manual UV unwrapping.
    """
    mat_name = "CineNodeCitySkyline"
    mat = bpy.data.materials.get(mat_name)
    if mat is not None:
        return mat

    tex_path = os.path.join(_TEXTURES_DIR, "city_skyline_evening.jpg")
    if not os.path.exists(tex_path):
        print(f"  ⚠️  Skyline texture not found: {tex_path}")
        return None

    # Load image
    img = bpy.data.images.load(tex_path, check_existing=True)

    mat = bpy.data.materials.new(mat_name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links

    # Clear defaults
    for n in list(nodes):
        nodes.remove(n)

    # Build shader graph:
    #   TexCoord(Generated) -> Mapping -> ImageTexture -> Emission -> Output
    output = nodes.new("ShaderNodeOutputMaterial")
    output.location = (600, 0)

    emit = nodes.new("ShaderNodeEmission")
    emit.inputs["Strength"].default_value = 2.5
    emit.location = (400, 0)

    img_node = nodes.new("ShaderNodeTexImage")
    img_node.image = img
    img_node.projection = 'BOX'
    img_node.projection_blend = 0.2
    img_node.location = (0, 0)

    tex_coord = nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-400, 0)

    mapping = nodes.new("ShaderNodeMapping")
    mapping.location = (-200, 0)

    links.new(tex_coord.outputs["Generated"], mapping.inputs["Vector"])
    links.new(mapping.outputs["Vector"], img_node.inputs["Vector"])
    links.new(img_node.outputs["Color"], emit.inputs["Color"])
    links.new(emit.outputs["Emission"], output.inputs["Surface"])

    return mat


def _get_or_create_gas_station_material():
    """Create an image-textured emissive material for the gas station backdrop."""
    mat_name = "CineNodeGasStation"
    mat = bpy.data.materials.get(mat_name)
    if mat is not None:
        return mat

    tex_path = os.path.join(_TEXTURES_DIR, "gas_station_outside.jpg")
    if not os.path.exists(tex_path):
        print(f"  ⚠️  Gas station texture not found: {tex_path}")
        return None

    # Load image
    img = bpy.data.images.load(tex_path, check_existing=True)

    mat = bpy.data.materials.new(mat_name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links

    # Clear defaults
    for n in list(nodes):
        nodes.remove(n)

    # Build shader graph
    output = nodes.new("ShaderNodeOutputMaterial")
    output.location = (600, 0)

    emit = nodes.new("ShaderNodeEmission")
    emit.inputs["Strength"].default_value = 2.5
    emit.location = (400, 0)

    img_node = nodes.new("ShaderNodeTexImage")
    img_node.image = img
    img_node.projection = 'BOX'
    img_node.projection_blend = 0.2
    img_node.location = (0, 0)

    tex_coord = nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-400, 0)

    mapping = nodes.new("ShaderNodeMapping")
    mapping.location = (-200, 0)

    links.new(tex_coord.outputs["Generated"], mapping.inputs["Vector"])
    links.new(mapping.outputs["Vector"], img_node.inputs["Vector"])
    links.new(img_node.outputs["Color"], emit.inputs["Color"])
    links.new(emit.outputs["Emission"], output.inputs["Surface"])

    return mat


def _get_or_create_industrial_yard_material():
    """Create an image-textured emissive material for the warehouse door backdrops."""
    mat_name = "CineNodeIndustrialYard"
    mat = bpy.data.materials.get(mat_name)
    if mat is not None:
        return mat

    tex_path = os.path.join(_TEXTURES_DIR, "industrial_yard_exterior.jpg")
    if not os.path.exists(tex_path):
        print(f"  ⚠️  Industrial yard texture not found: {tex_path}")
        return None

    # Load image
    img = bpy.data.images.load(tex_path, check_existing=True)

    mat = bpy.data.materials.new(mat_name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links

    # Clear defaults
    for n in list(nodes):
        nodes.remove(n)

    # Build shader graph
    output = nodes.new("ShaderNodeOutputMaterial")
    output.location = (600, 0)

    emit = nodes.new("ShaderNodeEmission")
    emit.inputs["Strength"].default_value = 2.5
    emit.location = (400, 0)

    img_node = nodes.new("ShaderNodeTexImage")
    img_node.image = img
    img_node.projection = 'BOX'
    img_node.projection_blend = 0.2
    img_node.location = (0, 0)

    tex_coord = nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-400, 0)

    mapping = nodes.new("ShaderNodeMapping")
    mapping.location = (-200, 0)

    links.new(tex_coord.outputs["Generated"], mapping.inputs["Vector"])
    links.new(mapping.outputs["Vector"], img_node.inputs["Vector"])
    links.new(img_node.outputs["Color"], emit.inputs["Color"])
    links.new(emit.outputs["Emission"], output.inputs["Surface"])

    return mat


def _get_or_create_industrial_alley_material():
    """Create an image-textured emissive material for the warehouse service door backdrop."""
    mat_name = "CineNodeIndustrialAlley"
    mat = bpy.data.materials.get(mat_name)
    if mat is not None:
        return mat

    tex_path = os.path.join(_TEXTURES_DIR, "industrial_alley_exterior.jpg")
    if not os.path.exists(tex_path):
        print(f"  ⚠️  Industrial alley texture not found: {tex_path}")
        return None

    # Load image
    img = bpy.data.images.load(tex_path, check_existing=True)

    mat = bpy.data.materials.new(mat_name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links

    # Clear defaults
    for n in list(nodes):
        nodes.remove(n)

    # Build shader graph
    output = nodes.new("ShaderNodeOutputMaterial")
    output.location = (600, 0)

    emit = nodes.new("ShaderNodeEmission")
    emit.inputs["Strength"].default_value = 2.5
    emit.location = (400, 0)

    img_node = nodes.new("ShaderNodeTexImage")
    img_node.image = img
    img_node.projection = 'BOX'
    img_node.projection_blend = 0.2
    img_node.location = (0, 0)

    tex_coord = nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-400, 0)

    mapping = nodes.new("ShaderNodeMapping")
    mapping.location = (-200, 0)

    links.new(tex_coord.outputs["Generated"], mapping.inputs["Vector"])
    links.new(mapping.outputs["Vector"], img_node.inputs["Vector"])
    links.new(img_node.outputs["Color"], emit.inputs["Color"])
    links.new(emit.outputs["Emission"], output.inputs["Surface"])

    return mat


def _apply_backdrop_textures():
    """Replace EMISSIVE_DAYLIGHT_SKY on window/door backdrop objects with
    their respective image-textured materials.
    """
    skyline_mat = _get_or_create_skyline_material()
    gas_station_mat = _get_or_create_gas_station_material()
    industrial_yard_mat = _get_or_create_industrial_yard_material()
    industrial_alley_mat = _get_or_create_industrial_alley_material()

    daylight_mat = bpy.data.materials.get("EMISSIVE_DAYLIGHT_SKY")
    if daylight_mat is None:
        return

    count = 0
    has_exterior_backdrop = False
    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue
        if not hasattr(obj.data, 'materials'):
            continue

        name_lower = obj.name.lower()
        is_backdrop = ("backdrop" in name_lower or "backplane" in name_lower)
        if not is_backdrop:
            continue

        # Check if this object uses the daylight sky material
        for i, slot_mat in enumerate(obj.data.materials):
            if slot_mat == daylight_mat:
                if "gas_station" in name_lower or "convenience" in name_lower:
                    if gas_station_mat is not None:
                        obj.data.materials[i] = gas_station_mat
                        count += 1
                elif "service_door" in name_lower:
                    # Warehouse service door — narrow alley view
                    if industrial_alley_mat is not None:
                        obj.data.materials[i] = industrial_alley_mat
                        count += 1
                        has_exterior_backdrop = True
                elif "warehouse" in name_lower or "industrial" in name_lower:
                    # Warehouse roll-up door — wide yard view
                    if industrial_yard_mat is not None:
                        obj.data.materials[i] = industrial_yard_mat
                        count += 1
                        has_exterior_backdrop = True
                else:
                    if skyline_mat is not None:
                        obj.data.materials[i] = skyline_mat
                        count += 1

    if count:
        print(f"  🌃 Applied backdrop textures to {count} object(s)")

    # Set world background to match exterior soil color so any gaps
    # between walls and backdrop planes blend with the exterior
    # instead of showing the default grey environment.
    if has_exterior_backdrop:
        world = bpy.context.scene.world
        if world is None:
            world = bpy.data.worlds.new("World")
            bpy.context.scene.world = world
        world.use_nodes = True
        bg_node = world.node_tree.nodes.get("Background")
        if bg_node:
            # Muted brownish-grey matching the gravel/dirt in
            # the industrial yard backdrop images.
            bg_node.inputs["Color"].default_value = (0.25, 0.22, 0.18, 1.0)
            bg_node.inputs["Strength"].default_value = 1.0
        print("  🌍 Set world background to exterior soil color")



# ---------------------------------------------------------------------------
# Standing Set Compositing
# ---------------------------------------------------------------------------

# Object names emitted by archetype_helpers.build_room_shell() and
# archetype build() functions. These are the generic room shell pieces
# that get replaced by standing set geometry.
_ROOM_SHELL_NAMES = {
    "Floor", "Ceiling",
    "Wall_North", "Wall_South", "Wall_East", "Wall_West",
    "Ground",
}


def _remove_room_shell(fixed_prop_ids=None):
    """Delete the archetype's generic room shell and fixed props so the
    standing set's detailed geometry can replace them.

    The room shell (Floor, Ceiling, Wall_*) is always removed.
    Fixed props from the template (TABLE_01, CHAIR_A, etc.) are removed
    when ``fixed_prop_ids`` is provided, because the standing set supplies
    its own furniture.
    Archetype lights are also removed since the standing set has
    purpose-built lighting.
    """
    removed = []

    # Room shell
    for name in list(_ROOM_SHELL_NAMES):
        obj = bpy.data.objects.get(name)
        if obj:
            bpy.data.objects.remove(obj, do_unlink=True)
            removed.append(name)

    # Fixed props from the archetype template (tables, chairs, etc.)
    if fixed_prop_ids:
        for prop_id in fixed_prop_ids:
            obj = bpy.data.objects.get(prop_id)
            if obj:
                def delete_rec(o):
                    for child in list(o.children):
                        delete_rec(child)
                    bpy.data.objects.remove(o, do_unlink=True)
                delete_rec(obj)
                removed.append(prop_id)

    # Archetype lights — the standing set provides its own
    for obj in list(bpy.data.objects):
        if obj.type == 'LIGHT' and not obj.name.startswith("SET_"):
            name = obj.name
            bpy.data.objects.remove(obj, do_unlink=True)
            removed.append(name)

    # Clean up any remaining loose archetype props/furniture (e.g., wine bottles, glasses, cups, books)
    # to prevent them from leaking into standing sets. We keep only cameras, armatures,
    # and objects parented to armatures (representing characters' bodies/clothes).
    for obj in list(bpy.data.objects):
        if obj.name.startswith("SET_") or obj.name.startswith("PROP_SET_"):
            continue
        if obj.type == 'CAMERA':
            continue
        if obj.type == 'ARMATURE':
            continue
        
        # Check if parented to an armature (character body, clothes, primitive parts)
        p = obj.parent
        is_character_part = False
        while p:
            if p.type == 'ARMATURE':
                is_character_part = True
                break
            p = p.parent
        if is_character_part:
            continue
            
        # Keep actual actor objects (e.g. named ACTOR_A, ACTOR_B, or containing mannequin/primitive/human/rig)
        obj_name_lower = obj.name.lower()
        if obj.name.startswith("ACTOR_") or any(w in obj_name_lower for w in ["mannequin", "primitive", "human", "rig", "body", "head", "eye", "hair", "joint"]):
            continue
            
        # This is an archetype prop/furniture. Remove it.
        name = obj.name
        bpy.data.objects.remove(obj, do_unlink=True)
        removed.append(name)

    if removed:
        print(f"  🗑  Removed archetype geometry: {', '.join(removed)}")
    else:
        print("  ⚠️  No room shell objects found to remove")


def _inject_mannequin_snaps(armature_obj):
    # Check if snaps already exist
    existing_snaps = {c.get("snap_name") for c in armature_obj.children if c.get("snap_name")}
    required_snaps = {"hips", "head", "eye", "mouth", "hand_l", "hand_r"}
    if required_snaps.issubset(existing_snaps):
        return  # Snaps are already fully populated!
        
    print(f"  🔧 [preposed-snaps] Injecting snaps for armature: {armature_obj.name}")
    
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

    snaps_to_create = {}
    
    # Derive hips
    hips_pos = get_bone_world_head("root") or get_bone_world_head("hips") or get_bone_world_head("Hips")
    if hips_pos:
        snaps_to_create["hips"] = ("root" if "root" in armature_obj.pose.bones else ("hips" if "hips" in armature_obj.pose.bones else "Hips"), hips_pos)

    # Derive head
    head_pos = get_bone_world_tail("head") or get_bone_world_tail("Head")
    if head_pos:
        snaps_to_create["head"] = ("head" if "head" in armature_obj.pose.bones else "Head", head_pos)

    # Derive eye
    eye_l = get_bone_world_head("eye.L") or get_bone_world_head("LeftEye")
    eye_r = get_bone_world_head("eye.R") or get_bone_world_head("RightEye")
    if eye_l and eye_r:
        eye_pos = 0.5 * (eye_l + eye_r)
        snaps_to_create["eye"] = ("head" if "head" in armature_obj.pose.bones else "Head", eye_pos)
    else:
        # Fallback for eye: head bone tail
        if head_pos:
            snaps_to_create["eye"] = ("head" if "head" in armature_obj.pose.bones else "Head", head_pos)

    # Derive mouth
    jaw_head = get_bone_world_head("jaw") or get_bone_world_head("Jaw")
    jaw_tail = get_bone_world_tail("jaw") or get_bone_world_tail("Jaw")
    if jaw_head and jaw_tail:
        mouth_pos = 0.3 * jaw_head + 0.7 * jaw_tail
        snaps_to_create["mouth"] = ("head" if "head" in armature_obj.pose.bones else "Head", mouth_pos)

    # Derive hands
    hand_l_pos = get_bone_world_tail("wrist.L") or get_bone_world_tail("LeftHand")
    if hand_l_pos:
        snaps_to_create["hand_l"] = ("wrist.L" if "wrist.L" in armature_obj.pose.bones else "LeftHand", hand_l_pos)
    hand_r_pos = get_bone_world_tail("wrist.R") or get_bone_world_tail("RightHand")
    if hand_r_pos:
        snaps_to_create["hand_r"] = ("wrist.R" if "wrist.R" in armature_obj.pose.bones else "RightHand", hand_r_pos)

    for snap_name, (bone_name, world_pos) in snaps_to_create.items():
        if snap_name in existing_snaps:
            continue
        empty = bpy.data.objects.new(snap_name, None)
        empty.empty_display_type = "PLAIN_AXES"
        empty.empty_display_size = 0.05
        empty["snap_name"] = snap_name
        bpy.context.scene.collection.objects.link(empty)

        empty.location = world_pos
        empty.parent = armature_obj
        empty.parent_type = 'BONE'
        empty.parent_bone = bone_name

        empty.matrix_world.translation = world_pos

def _load_set_catalog_entry(catalog_path, set_id):
    """Load a single entry from the standing_sets_catalog.json,
    falling back to custom sets in the sets/ directory."""
    if catalog_path and os.path.exists(catalog_path):
        try:
            with open(catalog_path, 'r') as f:
                catalog = json.load(f)
            entry = catalog.get("sets", {}).get(set_id)
            if entry:
                return entry
        except Exception as e:
            print(f"  ⚠️  Failed to read catalog: {e}")

    # Fallback to custom sets directory
    if catalog_path:
        custom_path = os.path.join(os.path.dirname(catalog_path), 'sets', f'{set_id}.json')
        if os.path.exists(custom_path):
            try:
                with open(custom_path, 'r') as f:
                    entry = json.load(f)
                return entry
            except Exception as e:
                print(f"  ⚠️  Failed to read custom set file {custom_path}: {e}")
    return None


def _clamp_cameras_to_bounds(dims):
    """Ensure all cameras are within the standing set's bounding box,
    with a 0.3m margin from walls. This prevents cameras from ending up
    inside or behind walls after compositing.

    If a camera is clamped so close to its target that it becomes an extreme close-up
    (distance < 1.1m for non-close-up cameras), it is flipped to the opposite
    side of the target to find more space."""
    if not dims or dims[0] == 0 or dims[1] == 0:
        return

    from mathutils import Vector, Euler

    w, d, h = dims
    margin = 0.3
    x_min, x_max = -w / 2 + margin, w / 2 - margin
    y_min, y_max = -d / 2 + margin, d / 2 - margin
    z_min, z_max = 0.1, h - margin

    clamped = []
    for obj in bpy.data.objects:
        if obj.type != 'CAMERA':
            continue
        
        loc = obj.location.copy()
        
        # Calculate target point
        target_prop = obj.get("target")
        if target_prop:
            target = Vector(target_prop)
        else:
            # Fallback: project a point 2.0m along the camera's forward ray
            forward = obj.matrix_world.to_3x3() @ Vector((0.0, 0.0, -1.0))
            target = loc + forward * 2.0
            
        # 1. Clamp original location to boundaries
        new_x = max(x_min, min(x_max, loc.x))
        new_y = max(y_min, min(y_max, loc.y))
        new_z = max(z_min, min(z_max, loc.z))
        
        clamped_loc = Vector((new_x, new_y, new_z))
        clamped_dist = (clamped_loc - target).length
        
        # If clamping brings it too close to the target (less than 1.1m)
        # and the original distance was not already extremely close,
        # try to flip it to the opposite side of the target.
        orig_dist = (loc - target).length
        shot_type = (obj.get("shot_type") or "").upper()
        is_closeup = any(kw in shot_type for kw in ["CU", "ECU", "INSERT"])
        
        final_loc = clamped_loc
        
        if clamped_dist < 1.1 and not is_closeup and orig_dist > 1.2:
            # Calculate opposite position reflected across the target along the horizontal plane
            offset = loc - target
            opp_loc = target - offset
            opp_loc.z = max(z_min, min(z_max, opp_loc.z))
            
            # Clamp the opposite position to boundaries
            opp_new_x = max(x_min, min(x_max, opp_loc.x))
            opp_new_y = max(y_min, min(y_max, opp_loc.y))
            opp_new_z = max(z_min, min(z_max, opp_loc.z))
            
            opp_clamped_loc = Vector((opp_new_x, opp_new_y, opp_new_z))
            opp_clamped_dist = (opp_clamped_loc - target).length
            
            # If the opposite clamped position gives us more breathing room, use it!
            if opp_clamped_dist > clamped_dist and opp_clamped_dist > 1.1:
                final_loc = opp_clamped_loc
                print(f"  🔄 [camera-clamping] Flipped camera '{obj.name}' to opposite side of target to avoid wall collision. Distance increased from {clamped_dist:.2f}m to {opp_clamped_dist:.2f}m.")
                
        if final_loc != loc:
            obj.location = final_loc
            # Re-orient the camera to look at the target from the new position
            direction = target - final_loc
            if direction.length > 0.001:
                quat = direction.to_track_quat("-Z", "Y")
                obj.rotation_euler = quat.to_euler()
            clamped.append(obj.name)

    if clamped:
        print(f"  📐 Clamped cameras to set bounds: {', '.join(clamped)}")


def _hide_near_camera_objects(cam_obj, set_visibility_fn, hidden_states, threshold=0.85):
    """Finds standing set objects (gondolas, shelves, walls, etc.) that are too close
    to the camera and hides them to prevent foreground occlusion.
    """
    cam_loc = cam_obj.matrix_world.translation
    
    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue
        
        name_lower = obj.name.lower()
        is_proximity_blocker = ("gondola" in name_lower or 
                                "shelf" in name_lower or 
                                "wall" in name_lower or
                                "cabinet" in name_lower or
                                "partition" in name_lower or
                                "door" in name_lower or
                                "pillar" in name_lower or
                                "pipe" in name_lower or
                                "display" in name_lower or
                                "board" in name_lower or
                                "lottery" in name_lower or
                                "rack" in name_lower)
        
        is_actor = (obj.get("actor_role") or 
                    obj.name.startswith("ACTOR_") or 
                    "human" in name_lower)
                    
        if is_proximity_blocker and not is_actor:
            try:
                inv_matrix = obj.matrix_world.inverted()
                local_cam_loc = inv_matrix @ cam_loc
                
                # Find closest point on mesh
                success, loc, normal, face_index = obj.closest_point_on_mesh(local_cam_loc)
                if success:
                    # Transform closest point back to world space to measure distance
                    world_closest = obj.matrix_world @ loc
                    dist = (cam_loc - world_closest).length
                    if dist < threshold:
                        # Group-based prefix matching to prevent floating elements
                        group_prefix = None
                        for keyword in ["gondola_1", "gondola_2", "gondola_3", "gondola_4", "gondola_5", "cig_cabinet", "wshelf", "storage_door", "storefront_door"]:
                            if keyword in obj.name:
                                idx = obj.name.find(keyword)
                                group_prefix = obj.name[:idx + len(keyword)]
                                break

                        # Wall segment group matching (see _auto_hide_blockers)
                        if group_prefix is None:
                            import re
                            m = re.match(r'^(.*__wall_\w+?)_(back|rib_\d+)$', obj.name)
                            if m:
                                group_prefix = m.group(1)

                        # Pillar group matching (see _auto_hide_blockers)
                        if group_prefix is None:
                            m = re.match(r'^(.*__pillar(?:_side_\d+)?)(?:_base|_cap)?$', obj.name)
                            if m:
                                group_prefix = m.group(1)
                        
                        if group_prefix:
                            # Hide group
                            dressing_prefix = None
                            for keyword in ["gondola_1", "gondola_2", "gondola_3", "gondola_4", "gondola_5", "cig_cabinet"]:
                                if keyword in group_prefix:
                                    set_id_end = group_prefix.find("__")
                                    if set_id_end > 0:
                                        set_id = group_prefix[:set_id_end]
                                        dressing_prefix = f"DRESSING_{set_id}_{keyword}"
                                    break
                            for other_obj in bpy.data.objects:
                                if other_obj.name.startswith(group_prefix):
                                    set_visibility_fn(other_obj, True, True, hidden_states)
                                    print(f"  👻 [camera-proximity] Hidden group element {other_obj.name} because it is too close to camera ({dist:.2f}m)")
                                elif dressing_prefix and other_obj.name.startswith(dressing_prefix):
                                    set_visibility_fn(other_obj, True, True, hidden_states)
                                    print(f"  👻 [camera-proximity] Hidden dressing element {other_obj.name} because it is too close to camera ({dist:.2f}m)")
                        else:
                            set_visibility_fn(obj, True, True, hidden_states)
                            print(f"  👻 [camera-proximity] Hidden blocker {obj.name} because it is too close to camera ({dist:.2f}m)")
            except Exception as e:
                pass


def _auto_hide_blockers(cam_obj, target_objs, set_visibility_fn, hidden_states):
    """Automatically trace rays from camera to each target object's eye position,
    identifying and hiding standing set obstacles that block the line of sight.
    Handles group prefix matching to ensure shelves/panels do not float.
    """
    # Hide objects too close to camera
    _hide_near_camera_objects(cam_obj, set_visibility_fn, hidden_states)
    
    depsgraph = bpy.context.evaluated_depsgraph_get()
    
    for target_obj in target_objs:
        if not target_obj:
            continue
            
        # Define multiple test points on the character to catch body/chest/leg blockers
        test_points = []
        
        # 1. Eye position (primary)
        eye_pos = None
        for child in target_obj.children_recursive:
            if "eye" in child.name.lower():
                eye_pos = child.matrix_world.translation.copy()
                break
        if eye_pos is None:
            eye_pos = target_obj.matrix_world.translation.copy()
            eye_pos.z += 1.70  # fallback to standard eye height
        test_points.append(eye_pos)
        
        # 2. Chest position (roughly neck/chest height, clamped above actor base)
        actor_base_z = target_obj.matrix_world.translation.z
        chest_pos = eye_pos.copy()
        chest_pos.z = max(actor_base_z + 0.6, eye_pos.z - 0.40)
        test_points.append(chest_pos)
        
        # 3. Waist position (roughly waist/hips height, clamped above actor base)
        waist_pos = eye_pos.copy()
        waist_pos.z = max(actor_base_z + 0.2, eye_pos.z - 0.80)
        test_points.append(waist_pos)
        
        cam_loc = cam_obj.matrix_world.translation.copy()
        
        for target_pos in test_points:
            direction = target_pos - cam_loc
            dist = direction.length
            if dist < 0.01:
                continue
            direction.normalize()
            
            curr_origin = cam_loc.copy()
            remaining_dist = dist
            
            # Max iterations to avoid infinite loops if geometry behaves weirdly
            for _ in range(10):
                hit, loc, normal, index, hit_obj, matrix = bpy.context.scene.ray_cast(
                    depsgraph, curr_origin, direction, distance=remaining_dist
                )
                if not hit:
                    break
                    
                # Walk parent chain to see if we hit the target actor itself
                is_target = False
                curr = hit_obj
                while curr:
                    if curr == target_obj or curr.name in ["LEO", "SARAH"]:
                        is_target = True
                        break
                    curr = curr.parent
                    
                if is_target:
                    break
                    
                name_lower = hit_obj.name.lower()
                # Identify standing set geometry or furniture blockers
                is_set_obj = ("set_" in name_lower or 
                              "gondola" in name_lower or 
                              "shelf" in name_lower or 
                              "wall" in name_lower or
                              "cabinet" in name_lower or
                              "counter" in name_lower or
                              "partition" in name_lower or
                              "pillar" in name_lower or
                              "pipe" in name_lower or
                              "display" in name_lower or
                              "board" in name_lower or
                              "lottery" in name_lower or
                              "rack" in name_lower)
                
                # Do not hide main counters/bars/desks which are intentional territorial barriers
                if "counter" in name_lower and "wire_rack" not in name_lower:
                    is_set_obj = False
                              
                is_actor = (hit_obj.get("actor_role") or 
                            hit_obj.name.startswith("ACTOR_") or 
                            "human" in name_lower or 
                            hit_obj.type in ['LIGHT', 'CAMERA'])
                            
                if is_set_obj and not is_actor:
                    # Group-based prefix matching to prevent floating elements
                    group_prefix = None
                    for keyword in ["gondola_1", "gondola_2", "gondola_3", "gondola_4", "gondola_5", "cig_cabinet", "wshelf", "storage_door", "storefront_door", "counter_wire_rack", "donut_display_case", "slushie_machine", "coffee_brewer", "card_display_rack", "gumball_machine", "atm_machine"]:
                        if keyword in hit_obj.name:
                            idx = hit_obj.name.find(keyword)
                            group_prefix = hit_obj.name[:idx + len(keyword)]
                            break

                    # Wall segment group matching: corrugated walls have a
                    # shared prefix (e.g. "warehouse__wall_n") with suffixes
                    # "_back" and "_rib_00".._rib_NN". When the _back panel
                    # or any rib is a blocker, hide the entire wall segment.
                    if group_prefix is None:
                        import re
                        m = re.match(r'^(.*__wall_\w+?)_(back|rib_\d+)$', hit_obj.name)
                        if m:
                            group_prefix = m.group(1)

                    # Pillar group matching: pillar, pillar_base, pillar_cap
                    # share a prefix like "warehouse__pillar". Also handles
                    # numbered side pillars (pillar_side_0, pillar_side_1).
                    if group_prefix is None:
                        m = re.match(r'^(.*__pillar(?:_side_\d+)?)(?:_base|_cap)?$', hit_obj.name)
                        if m:
                            group_prefix = m.group(1)
                            
                    if group_prefix:
                        # Hide all objects belonging to this prefix group
                        # Derive a dressing prefix to also hide dressing facades
                        dressing_prefix = None
                        for keyword in ["gondola_1", "gondola_2", "gondola_3", "gondola_4", "gondola_5", "cig_cabinet"]:
                            if keyword in group_prefix:
                                # Find the set id from the group prefix (everything before "__")
                                set_id_end = group_prefix.find("__")
                                if set_id_end > 0:
                                    set_id = group_prefix[:set_id_end]
                                    dressing_prefix = f"DRESSING_{set_id}_{keyword}"
                                break
                        for other_obj in bpy.data.objects:
                            if other_obj.name.startswith(group_prefix):
                                set_visibility_fn(other_obj, True, True, hidden_states)
                                print(f"  👻 [auto-hide] Hidden group element {other_obj.name} for camera {cam_obj.name}")
                            elif dressing_prefix and other_obj.name.startswith(dressing_prefix):
                                set_visibility_fn(other_obj, True, True, hidden_states)
                                print(f"  👻 [auto-hide] Hidden dressing element {other_obj.name} for camera {cam_obj.name}")
                    else:
                        set_visibility_fn(hit_obj, True, True, hidden_states)
                        print(f"  👻 [auto-hide] Hidden blocker {hit_obj.name} for camera {cam_obj.name}")
                        
                    # Force view layer update so the raycast in the next iteration registers the change
                    bpy.context.view_layer.update()
                    depsgraph = bpy.context.evaluated_depsgraph_get()
                    
                    # Advance the raycast origin slightly past the hit point to continue checking
                    curr_origin = loc + direction * 0.01
                    remaining_dist = (target_pos - curr_origin).length
                else:
                    break


def _find_zone_position(set_root, zone_name):
    """Find an action zone's world position on a spawned standing set.

    Searches children of set_root for an Empty whose snap_name matches
    zone_name. Returns a Vector or None.
    """
    pos = AssetLibrary.snap_world(set_root, zone_name)
    if pos is not None:
        return pos

    # Try partial name matching (zone names may be prefixed with the set id)
    for child in set_root.children_recursive:
        sn = child.get("snap_name")
        if sn and zone_name in sn:
            return child.matrix_world.translation.copy()
        if zone_name in child.name:
            return child.matrix_world.translation.copy()

    return None


def _align_to_action_zone(set_root, alignment_zone, archetype_id=None, template_ref_z=0.0):
    """Translate archetype objects (actors, cameras, hero props) from
    origin to a standing set's action zone.

    The archetype builds everything around origin: the table at (0,0,0),
    actors at (0, ±0.75, 0), cameras at various offsets. After we remove
    the archetype's table and spawn the standing set, these objects need
    to move to the actual table location within the set.

    For paired seat zones (e.g. table_seat_N_zone + table_seat_S_zone),
    we compute the midpoint to match the archetype's table-center origin.
    """
    if not alignment_zone:
        # Try to auto-detect a table zone
        alignment_zone = _auto_detect_table_zone(set_root)
        if not alignment_zone:
            print("  ⚠️  No alignment zone specified or detected; "
                  "archetype objects remain at origin")
            return

    # Find the zone position
    zone_pos = _find_zone_position(set_root, alignment_zone)

    # For seat zones, try to find the paired seat and use the midpoint
    # (archetype focal point is the table center, not a specific seat)
    if zone_pos is not None:
        if alignment_zone.endswith(("_N_zone", "_S_zone", "_A_zone", "_B_zone")):
            # Derive the paired zone name
            if "_N_zone" in alignment_zone:
                pair_name = alignment_zone.replace("_N_zone", "_S_zone")
            elif "_S_zone" in alignment_zone:
                pair_name = alignment_zone.replace("_S_zone", "_N_zone")
            elif "_A_zone" in alignment_zone:
                pair_name = alignment_zone.replace("_A_zone", "_B_zone")
            else:
                pair_name = alignment_zone.replace("_B_zone", "_A_zone")

            pair_pos = _find_zone_position(set_root, pair_name)
            if pair_pos is not None:
                # Midpoint between the two seats = table center
                zone_pos = (zone_pos + pair_pos) / 2.0
                print(f"  📍 Using midpoint of {alignment_zone} + {pair_name} "
                      f"as focal point: ({zone_pos.x:.2f}, {zone_pos.y:.2f}, "
                      f"{zone_pos.z:.2f})")
        elif "clerk_at_counter" in alignment_zone or "customer_at_counter" in alignment_zone:
            # Find the other counter zone and use midpoint as counter focal point
            other_name = alignment_zone.replace("clerk_at_counter", "customer_at_counter") if "clerk_at_counter" in alignment_zone else alignment_zone.replace("customer_at_counter", "clerk_at_counter")
            pair_pos = _find_zone_position(set_root, other_name)
            if pair_pos is not None:
                zone_pos = (zone_pos + pair_pos) / 2.0
                print(f"  📍 Using midpoint of counter zones {alignment_zone} + {other_name} "
                      f"as counter focal point: ({zone_pos.x:.2f}, {zone_pos.y:.2f}, "
                      f"{zone_pos.z:.2f})")

    if zone_pos is None:
        print(f"  ⚠️  Action zone '{alignment_zone}' not found on set; "
              "archetype objects remain at origin")
        return

    # Find the target rotation of the zone
    target_yaw = 0.0
    zone_obj = None
    if alignment_zone:
        for child in set_root.children_recursive:
            sn = child.get("snap_name")
            if sn == alignment_zone or child.name == alignment_zone:
                zone_obj = child
                break
    if zone_obj is not None:
        facing_deg = zone_obj.get("facing_deg")
        if facing_deg is not None:
            # facing_deg is CW degrees from North (+Y). Convert to CCW radians:
            target_yaw = -math.radians(facing_deg)
        else:
            target_yaw = zone_obj.rotation_euler.z

    # The offset: archetype objects are at origin, zone is at zone_pos.
    # We translate in Z by the difference between the set's zone Z and the
    # template's reference Z height so that the archetype aligns with any
    # shifted floor levels or vertical structures.
    offset_z = 0.0
    if zone_pos is not None:
        offset_z = zone_pos.z - template_ref_z

    pivot = Vector((0.0, 0.0, 0.0))
    if archetype_id == "courtroom_witness_stand" and alignment_zone and "witness" in alignment_zone:
        # Deduct the local witness stand position (WITNESS_STAND_X = -2.5, WITNESS_STAND_Y = 2.2)
        # to align the archetype's witness stand with the set's witness stand
        pivot = Vector((-2.5, 2.2, 0.0))
        offset = Vector((zone_pos.x - (-2.5), zone_pos.y - 2.2, offset_z))
    else:
        offset = Vector((zone_pos.x, zone_pos.y, offset_z))

    if offset.length < 0.01 and abs(target_yaw) < 0.001:
        print(f"  📍 Action zone '{alignment_zone}' is at origin and has no rotation; no offset/rotation needed")
        return

    print(f"  📍 Aligning to zone '{alignment_zone}': offset "
          f"({offset.x:.2f}, {offset.y:.2f}, {offset.z:.2f}), rotation Z: {math.degrees(target_yaw):.1f}°")

    # Move all archetype objects (anything that isn't part of the standing set)
    set_children = set(set_root.children_recursive) | {set_root}
    for obj in bpy.data.objects:
        if obj in set_children:
            continue
        # Only move top-level objects (children follow via parenting)
        if obj.parent is None or obj.parent in set_children:
            # 1. Pivot-local position
            loc_local = obj.location - pivot
            
            # 2. Rotate local position and orientation around Z-axis by target_yaw
            if abs(target_yaw) > 0.001:
                loc_local.rotate(Euler((0, 0, target_yaw), 'XYZ'))
                # Proper world-space Z-rotation of orientation matrix to avoid Euler roll/pitch distortion
                rot_mat = Euler((0, 0, target_yaw), 'XYZ').to_matrix()
                obj.rotation_euler = (rot_mat @ obj.rotation_euler.to_matrix()).to_euler('XYZ')
                
            # 3. Translate by offset to the zone position (adding pivot back)
            obj.location = loc_local + pivot + offset


def _auto_detect_table_zone(set_root):
    """Try to find a table-related action zone on the set."""
    for child in set_root.children_recursive:
        sn = child.get("snap_name")
        if sn and child.get("is_action_zone"):
            # Prefer zones with "table" or "seat" in the name
            if "table" in sn.lower() or "seat" in sn.lower():
                return sn
    # Fall back to any action zone
    for child in set_root.children_recursive:
        sn = child.get("snap_name")
        if sn and child.get("is_action_zone"):
            return sn
    return None


def _composite_standing_set(set_id, lib, catalog_path=None,
                            fixed_prop_ids=None, alignment_zone=None,
                            archetype_id=None):
    """Replace the archetype room shell with standing set geometry.

    1. Remove the generic room shell (Floor, Ceiling, Wall_*)
    2. Remove archetype fixed props (tables, chairs, etc.) and lights
    3. Spawn the standing set from the props library at origin
    4. Align archetype objects (actors, cameras) to the target action zone
    5. Clamp cameras to stay within the set's walls
    6. Increase EEVEE shadow pool for standing set lighting
    7. Load and return catalog metadata for prompt enrichment

    Returns a dict with set metadata, or None on failure.
    """
    print(f"  🏛  Compositing standing set: {set_id}")

    # Find template reference Z height for vertical offset
    template_ref_z = 0.0
    if alignment_zone:
        is_seat_zone = any(w in alignment_zone.lower() for w in ["seat", "bench", "chair", "sofa", "couch"])
        is_table_zone = any(w in alignment_zone.lower() for w in ["table", "counter", "desk", "bar"])
        
        found = False
        for obj in bpy.data.objects:
            sn = obj.get("snap_name")
            if not sn:
                continue
            if is_seat_zone and any(w in sn.lower() for w in ["seat", "bench", "chair"]):
                template_ref_z = obj.matrix_world.translation.z
                found = True
                break
            elif is_table_zone and any(w in sn.lower() for w in ["table", "surface", "counter", "desk"]):
                template_ref_z = obj.matrix_world.translation.z
                found = True
                break
                
        if not found:
            if is_seat_zone:
                template_ref_z = 0.45
            elif is_table_zone:
                template_ref_z = 0.75
            else:
                template_ref_z = 0.0
                
    print(f"  📐 Detected template reference Z height: {template_ref_z:.3f}m")

    # 1. Remove room shell, fixed props, and archetype lights
    _remove_room_shell(fixed_prop_ids)

    # 2. Spawn the standing set from the props library
    try:
        set_root = lib.spawn(set_id, f"SET_{set_id}", (0, 0, 0), yaw_deg=0)
        print(f"  ✅ Spawned standing set: {set_id} ({set_root.name})")
    except Exception as e:
        print(f"  ❌ Failed to spawn standing set {set_id}: {e}")
        return None

    # Normalize pre-posed armatures and inject snaps
    meta = _load_set_catalog_entry(catalog_path, set_id)
    if meta and meta.get("set_type") == "preposed":

        # 1. Normalize armature/mesh names so the pipeline operates on armatures
        for child in list(set_root.children_recursive):
            if child.name.startswith("ACTOR_") and child.parent and child.parent.type == 'ARMATURE':
                armature = child.parent
                mesh = child
                slot_name = mesh.name
                
                orig_slot = slot_name
                if "." in orig_slot:
                    parts = orig_slot.rsplit(".", 1)
                    if len(parts) == 2 and parts[1].isdigit():
                        orig_slot = parts[0]
                
                print(f"  🔧 [preposed-normalize] Renaming parent armature '{armature.name}' of mesh '{slot_name}' -> '{orig_slot}'")
                mesh.name = orig_slot + "__mesh"
                armature.name = orig_slot

        # 2. Inject snaps for preposed actor mannequins
        for child in set_root.children_recursive:
            if child.type == 'ARMATURE' and child.name.startswith("ACTOR_"):
                _inject_mannequin_snaps(child)

    # 3. Align archetype objects to the standing set's action zone
    bpy.context.view_layer.update()  # Ensure world transforms are current
    _align_to_action_zone(set_root, alignment_zone, archetype_id=archetype_id, template_ref_z=template_ref_z)

    # 4. Load catalog metadata
    meta = _load_set_catalog_entry(catalog_path, set_id)

    # 5. Clamp cameras to standing set bounds (after alignment)
    if meta and meta.get("dimensions_m"):
        _clamp_cameras_to_bounds(meta["dimensions_m"])

    # 6. Increase EEVEE shadow pool to accommodate standing set lights
    if hasattr(bpy.context.scene, 'eevee'):
        bpy.context.scene.eevee.shadow_pool_size = '1024'

    # 7. Update the view layer so transforms are current
    bpy.context.view_layer.update()

    # 7.5. Promote master anchor snaps to real camera objects
    #      Anchor snaps whose key starts with "master_" are intended as
    #      standing-set-specific master camera views. We turn each
    #      cam/target pair into a real camera object in the scene so it
    #      can be selected for shots just like template cameras.
    cam_snaps = {}      # key -> (position, focal_length_or_None)
    target_snaps = {}   # key -> position
    for child in set_root.children_recursive:
        sn = child.get("snap_name")
        if not sn:
            continue
        if sn.startswith("anchor_cam_master_") or sn == "anchor_cam_master":
            key = sn[len("anchor_cam_"):]
            cam_snaps[key] = (
                child.matrix_world.translation.copy(),
                child.get("focal_length"),
            )
        elif sn.startswith("anchor_target_master_") or sn == "anchor_target_master":
            key = sn[len("anchor_target_"):]
            target_snaps[key] = child.matrix_world.translation.copy()

    promoted_cameras = []
    for key in cam_snaps:
        if key not in target_snaps:
            continue
        cam_pos, fl = cam_snaps[key]
        tgt_pos = target_snaps[key]
        lens = fl if fl is not None else 35.0
        cam_name = f"CAM_{key}"
        use_for_tags = ["establishing", "scene_master", "background_dressing"]
        cam_obj = make_camera(
            name=cam_name,
            location=cam_pos,
            target=tgt_pos,
            lens_mm=lens,
            shot_type="WIDE",
            use_for=use_for_tags,
            is_world_space=True
        )
        print(f"  📷 Promoted standing-set master camera: {cam_name} (lens={lens}mm)")

        # Set metadata so the camera participates in shot scoring
        use_for_tags = ["establishing", "scene_master", "background_dressing"]
        cam_obj["shot_type"] = "WIDE"
        cam_obj["use_for"] = ",".join(use_for_tags)
        cam_obj["hide_for_render"] = ""
        cam_obj["clean"] = False

        promoted_cameras.append({
            "name": cam_name, "type": "WIDE",
            "use_for": use_for_tags,
            "hide": [], "clean": False,
            "lens_mm": lens,
        })

    # Return metadata for embedding in per-shot JSON
    result = {
        "set_id": set_id,
        "summary": meta.get("summary", "") if meta else "",
        "description": meta.get("description", "") if meta else "",
        "wall_features": meta.get("wall_features", {}) if meta else {},
        "dimensions_m": meta.get("dimensions_m", [0, 0, 0]) if meta else [0, 0, 0],
        "lighting_style": meta.get("lighting_style", "") if meta else "",
    }
    if promoted_cameras:
        result["promoted_cameras"] = promoted_cameras
    return result


# ---------------------------------------------------------------------------
# Background Anchor Rendering
# ---------------------------------------------------------------------------

def _render_bg_anchors(set_root, out_dir):
    """Render background anchor images from the standing set's anchor
    camera snap points.  Returns {view_key: relative_path} for embedding
    in per-shot metadata.

    Only renders views that have both anchor_cam_<key> and
    anchor_target_<key> snaps on the standing set.
    """
    # Discover anchor snaps
    cam_snaps = {}      # key -> (position, focal_length_or_None)
    target_snaps = {}
    for child in set_root.children_recursive:
        sn = child.get("snap_name")
        if not sn:
            continue
        if sn.startswith("anchor_cam_"):
            key = sn[len("anchor_cam_"):]
            cam_snaps[key] = (
                child.matrix_world.translation.copy(),
                child.get("focal_length"),
            )
        elif sn.startswith("anchor_target_"):
            key = sn[len("anchor_target_"):]
            target_snaps[key] = child.matrix_world.translation.copy()

    views = {k: (cam_snaps[k][0], target_snaps[k], cam_snaps[k][1])
             for k in cam_snaps if k in target_snaps}

    if not views:
        return {}

    anchor_dir = os.path.join(out_dir, "bg_anchors")
    os.makedirs(anchor_dir, exist_ok=True)

    # Save current render settings we'll modify
    prev_transparent = bpy.context.scene.render.film_transparent
    prev_color_mode = bpy.context.scene.render.image_settings.color_mode
    prev_color_depth = bpy.context.scene.render.image_settings.color_depth
    prev_engine = bpy.context.scene.render.engine

    # Force EEVEE so materials/textures render properly.
    # This function runs before the main render loop configures the engine,
    # so without this the engine may be Workbench (flat/solid shading).
    bpy.context.scene.render.engine = 'BLENDER_EEVEE'
    bpy.context.scene.render.film_transparent = False
    bpy.context.scene.render.image_settings.color_mode = 'RGB'
    bpy.context.scene.render.image_settings.color_depth = '8'

    # EEVEE quality settings for anchor renders
    eevee = bpy.context.scene.eevee
    if hasattr(eevee, 'use_gtao'):
        eevee.use_gtao = True
    if hasattr(eevee, 'use_ssr'):
        eevee.use_ssr = True

    output_paths = {}
    prev_cam = bpy.context.scene.camera
    prev_override = bpy.context.scene.view_layers[0].material_override
    bpy.context.scene.view_layers[0].material_override = None

    # Hide all ACTOR objects so they don't appear in background anchors
    hidden_states = []
    def set_visibility(obj, hide_render, states_list):
        if not any(state["obj"] == obj for state in states_list):
            states_list.append({
                "obj": obj,
                "hide_render": obj.hide_render,
                "hide_viewport": obj.hide_viewport
            })
        if hide_render:
            obj.hide_render = True
            obj.hide_viewport = True
        for child in getattr(obj, "children_recursive", []):
            if not any(state["obj"] == child for state in states_list):
                states_list.append({
                    "obj": child,
                    "hide_render": child.hide_render,
                    "hide_viewport": child.hide_viewport
                })
            if hide_render:
                child.hide_render = True
                child.hide_viewport = True

    # Collect background extras so we can selectively show them for wall
    # views (but NOT the establishing view, which is a lighting reference).
    extra_objects = []
    for obj in bpy.context.scene.collection.objects:
        # After slot substitution (step 5), actors are renamed from ACTOR_A
        # to the character name (e.g. SARAH). Match by the 'actor_role'
        # custom property stamped during binding, falling back to name prefix
        # for pre-binding runs.
        is_actor = (obj.get("actor_role", "").startswith("ACTOR_") or
                    obj.name.startswith("ACTOR_"))
        if not is_actor:
            continue
        # Track extras separately — they will be shown for wall views only.
        if obj.get("is_background_extra", False):
            extra_objects.append(obj)
        set_visibility(obj, True, hidden_states)

    for view_key in sorted(views.keys()):
        cam_pos, target_pos, view_focal = views[view_key]

        # Output filename
        if view_key == "establishing":
            out_name = "establishing.png"
        elif view_key.startswith("wall_"):
            wall_dir = view_key[len("wall_"):]
            out_name = f"wall_{wall_dir}.png"
        else:
            out_name = f"{view_key}.png"

        out_path = os.path.join(anchor_dir, out_name)

        # Skip if already rendered
        if os.path.exists(out_path):
            rel_path = os.path.join("bg_anchors", out_name)
            output_paths[view_key] = rel_path
            continue

        # Create temporary camera (use per-view focal length if set)
        cam_data = bpy.data.cameras.new(f"ANCHOR_{view_key}_data")
        cam_data.lens = view_focal if view_focal is not None else 35.0
        cam_data.clip_start = 0.1
        cam_data.clip_end = 100.0

        cam_obj = bpy.data.objects.new(f"ANCHOR_{view_key}", cam_data)
        bpy.context.scene.collection.objects.link(cam_obj)
        cam_obj.location = cam_pos

        direction = target_pos - cam_pos
        if direction.length > 1e-6:
            cam_obj.rotation_euler = direction.to_track_quat(
                "-Z", "Y").to_euler()

        bpy.context.scene.camera = cam_obj
        bpy.context.view_layer.update()

        # Show background extras for wall views (not establishing).
        # Establishing is a lighting/furnishing reference — no people.
        show_extras = view_key.startswith("wall_")
        for extra_obj in extra_objects:
            extra_obj.hide_render = not show_extras
            extra_obj.hide_viewport = not show_extras
            for child in getattr(extra_obj, "children_recursive", []):
                child.hide_render = not show_extras
                child.hide_viewport = not show_extras

        # Render
        bpy.context.scene.render.filepath = out_path
        bpy.ops.render.render(write_still=True)

        rel_path = os.path.join("bg_anchors", out_name)
        output_paths[view_key] = rel_path
        print(f"  🖼  Anchor render: {view_key} -> {out_name}")

        # Remove temporary camera
        bpy.data.objects.remove(cam_obj, do_unlink=True)
        bpy.data.cameras.remove(cam_data)

    # Restore previous settings
    bpy.context.scene.camera = prev_cam
    bpy.context.scene.view_layers[0].material_override = prev_override
    bpy.context.scene.render.engine = prev_engine
    bpy.context.scene.render.film_transparent = prev_transparent
    bpy.context.scene.render.image_settings.color_mode = prev_color_mode
    bpy.context.scene.render.image_settings.color_depth = prev_color_depth

    # Restore actor visibility
    for state in reversed(hidden_states):
        state["obj"].hide_render = state["hide_render"]
        state["obj"].hide_viewport = state["hide_viewport"]

    if output_paths:
        import json
        manifest = {
            "set_id": getattr(set_root, "name", "unknown"),
            "views": {k: os.path.basename(v) for k, v in output_paths.items()}
        }
        # Store the establishing camera's facing direction so the orchestrator
        # can map cardinal wall features to screen-relative positions
        # (back of frame / left side / right side).
        if "establishing" in views:
            est_cam_pos, est_target_pos = views["establishing"]
            est_dir = est_target_pos - est_cam_pos
            est_yaw_rad = math.atan2(est_dir.x, est_dir.y)  # atan2(east, north)
            est_yaw_deg = math.degrees(est_yaw_rad) % 360
            # Determine cardinal facing
            if est_yaw_deg >= 315 or est_yaw_deg < 45:
                manifest["establishing_faces"] = "north"
            elif est_yaw_deg >= 45 and est_yaw_deg < 135:
                manifest["establishing_faces"] = "east"
            elif est_yaw_deg >= 135 and est_yaw_deg < 225:
                manifest["establishing_faces"] = "south"
            else:
                manifest["establishing_faces"] = "west"
        manifest_out = os.path.join(anchor_dir, "bg_anchors.json")
        with open(manifest_out, 'w') as f:
            json.dump(manifest, f, indent=2)
        print(f"  📷 Background anchors: {len(output_paths)} views rendered")

    return output_paths


def get_camera_fov_tans(cam_obj, video_type: str = "movie"):
    """Calculate the exact horizontal and vertical FOV tangents for a camera,
    correctly accounting for Blender's AUTO sensor fit behavior in both landscape
    and portrait modes.
    """
    import bpy
    cam_data = cam_obj.data
    focal_length = cam_data.lens
    
    # If in micro-drama mode and this is a wide/two-shot/master camera,
    # simulate the lens coercion (focal length / 1.7) that will be applied during rendering
    if video_type == "micro-drama":
        cam_name = cam_obj.name.lower()
        is_wide_or_two_shot = "two_shot" in cam_name or "master" in cam_name
        cam_type = cam_obj.get("shot_type")
        if cam_type and cam_type.upper() in ["WIDE", "WS", "EWS"]:
            is_wide_or_two_shot = True
            
        if is_wide_or_two_shot:
            # Match the exact lens coercion formula in the render loop:
            focal_length = max(15.0, focal_length / 1.7)
            
    sensor_width = cam_data.sensor_width
    
    aspect_ratio = 16.0 / 9.0
    if bpy.context.scene and hasattr(bpy.context.scene, "render"):
        rx = bpy.context.scene.render.resolution_x
        ry = bpy.context.scene.render.resolution_y
        if rx and ry:
            aspect_ratio = rx / ry
            
    # Under AUTO sensor fit:
    # - If landscape (rx >= ry): sensor width is fitted horizontally.
    # - If portrait (rx < ry): sensor width is fitted vertically.
    if aspect_ratio >= 1.0:
        tan_x = (sensor_width / 2.0) / focal_length
        tan_y = tan_x / aspect_ratio
    else:
        tan_y = (sensor_width / 2.0) / focal_length
        tan_x = tan_y * aspect_ratio
        
    return tan_x, tan_y


def _check_actor_visibility(cam_obj, binding, hidden_slot_ids,
                             slot_to_character, slot_to_obj_name,
                             require_head=False, video_type: str = "movie"):
    """Lightweight frustum check: how many expected actors are visible?

    Returns a list of character_ids that are within the camera's viewing
    frustum and not hidden. Uses the same projection math as
    _build_characters_in_frame but skips metadata construction.

    If require_head is True, only counts characters whose head region
    (Z+1.2 to Z+1.8) projects into the visible frame. This catches
    "feet shot" cameras where the body is in the frustum but the
    camera is aimed at the floor.

    This is cheap (~0.1ms per call) and suitable for pre-render validation
    to catch cameras that frame zero characters.
    """
    cam_mat_inv = cam_obj.matrix_world.inverted()
    tan_x, tan_y = get_camera_fov_tans(cam_obj, video_type=video_type)
    # Pad by 15% to match _build_characters_in_frame tolerances
    half_fov_tan = tan_x * 1.15
    half_fov_tan_y = tan_y * 1.15

    # Identify two-shot/group cameras
    cam_name = cam_obj.name.lower()
    cam_type_prop = str(cam_obj.get("shot_type") or "").lower()
    is_two_shot_or_group = any(kw in cam_name for kw in ["two_shot", "two-shot", "2shot", "group"]) or \
                            any(kw in cam_type_prop for kw in ["two_shot", "two-shot", "group"])

    visible = []

    for slot_id, actor_data in binding["slots"].items():
        if not slot_id.startswith("ACTOR_"):
            continue

        char_id = slot_to_character.get(slot_id)
        if not char_id:
            continue

        # Hidden actors are acoustically present but visually absent
        if slot_id in hidden_slot_ids or char_id in hidden_slot_ids:
            continue

        # Find active visible object for this character slot (handling posture variants)
        candidate_objs = []
        for obj in bpy.data.objects:
            role = obj.get("actor_role", "")
            c_id = obj.get("character_id", "")
            name = obj.name
            
            if role == slot_id or (c_id and c_id == char_id):
                candidate_objs.append(obj)
            elif name == slot_id or name == char_id or name.startswith(slot_id + "__") or (char_id and name.startswith(char_id + "__")):
                candidate_objs.append(obj)

        actor_obj = None
        for cand in candidate_objs:
            if not _is_hierarchy_hidden(cand):
                actor_obj = cand
                break
        
        if actor_obj is None:
            continue

        # Resolve eye position in world space
        eye_world = None
        if snap_world:
            eye_world = snap_world(actor_obj, "eye")
        if eye_world is None:
            posture = actor_obj.get("posture", "standing")
            actor_origin = actor_obj.matrix_world.translation.copy()
            if "lying" in posture:
                eye_world = actor_origin + Vector((0.0, 0.0, 0.10))
            elif "seated" in posture:
                eye_world = actor_origin + Vector((0.0, 0.0, 1.10))
            else:
                eye_world = actor_origin + Vector((0.0, 0.0, 1.65))

        # Use eye_world as the representative point for visibility checking
        actor_world_pos = eye_world
        actor_local = cam_mat_inv @ actor_world_pos
        # Camera looks down local -Z; visible objects have z_local < 0
        if actor_local.z >= 0:
            continue
        depth = abs(actor_local.z)

        # Horizontal frustum check (with actor width margin)
        max_visible_x = depth * half_fov_tan
        if abs(actor_local.x) - 0.25 > max_visible_x:
            continue

        # Get posture-appropriate height ranges relative to eye
        posture = actor_obj.get("posture", "standing")
        if "lying" in posture:
            h_min, h_max = -0.20, 0.25
        elif "seated" in posture:
            h_min, h_max = -0.40, 0.25
        else:
            h_min, h_max = -0.45, 0.25

        # Vertical frustum check for the head/torso region
        head_world = actor_world_pos + Vector((0.0, 0.0, h_max))
        head_local = cam_mat_inv @ head_world
        
        torso_world = actor_world_pos + Vector((0.0, 0.0, h_min))
        torso_local = cam_mat_inv @ torso_world
        
        max_visible_y = depth * half_fov_tan_y * 1.15

        if (torso_local.y + 0.2 < -max_visible_y and head_local.y + 0.2 < -max_visible_y) or \
           (torso_local.y - 0.2 > max_visible_y and head_local.y - 0.2 > max_visible_y):
            continue

        # Check bounding box minimum visible area (same as _build_characters_in_frame)
        exact_tan_x, exact_tan_y = get_camera_fov_tans(cam_obj, video_type=video_type)
        x_min = 0.5 + ((actor_local.x - 0.25) / (depth * exact_tan_x)) * 0.5
        x_max = 0.5 + ((actor_local.x + 0.25) / (depth * exact_tan_x)) * 0.5
        
        y_min_proj = 0.5 + (torso_local.y / (depth * exact_tan_y)) * 0.5
        y_max_proj = 0.5 + ((head_local.y + 0.1) / (depth * exact_tan_y)) * 0.5

        # In micro-drama mode, reject two-shot/group cameras if any required actor is cut off at the horizontal borders
        if video_type == "micro-drama" and is_two_shot_or_group:
            if x_min < 0.01 or x_max > 0.99:
                print(f"  ❌ [camera-validation] Rejecting two-shot/group camera '{cam_obj.name}' in micro-drama: "
                      f"actor '{char_id}' is cut off at horizontal edge (x_min={x_min:.4f}, x_max={x_max:.4f})")
                return []

        x_min_c = max(0.0, min(1.0, x_min))
        x_max_c = max(0.0, min(1.0, x_max))
        y_min_c = max(0.0, min(1.0, 1.0 - y_max_proj))
        y_max_c = max(0.0, min(1.0, 1.0 - y_min_proj))

        if (x_max_c - x_min_c) < 0.03 or (y_max_c - y_min_c) < 0.03:
            continue

        # Head visibility check: require that the head region projects into the visible frame
        if require_head:
            # Project shoulder (torso_world) and head (head_world) Y into screen space
            shoulder_proj = 0.5 + (torso_local.y / (depth * exact_tan_y)) * 0.5
            head_proj = 0.5 + (head_local.y / (depth * exact_tan_y)) * 0.5
            # Screen Y is inverted (0=top, 1=bottom)
            shoulder_screen = 1.0 - shoulder_proj
            head_screen = 1.0 - head_proj
            head_top = min(shoulder_screen, head_screen)
            head_bot = max(shoulder_screen, head_screen)
            # Head must have at least some overlap with the visible frame [0, 1]
            head_visible = head_top < 1.0 and head_bot > 0.0
            if not head_visible:
                continue

        visible.append(char_id)

    return visible


def _validate_camera_framing(cam_obj, cam_entry, cam_name,
                              shot, binding, template,
                              slot_to_character, slot_to_obj_name,
                              exempt_slots, standing_set_meta=None,
                              video_type: str = "movie"):
    """Validate that the selected camera frames at least one expected character.

    If the camera shows zero visible characters (and the shot expects at least
    one based on shot_blocking), tries alternate cameras from the template in
    order, then falls back to standing-set master cameras.

    Returns (cam_obj, cam_entry, cam_name, fallback_info) — either the
    original or a validated replacement. fallback_info is None when no
    fallback was needed, or a dict with original/replacement camera details.
    """
    # Count how many actors exist in the scene. If none, skip validation.
    actor_count = sum(1 for s in binding["slots"] if s.startswith("ACTOR_"))
    if actor_count == 0:
        return cam_obj, cam_entry, cam_name, None

    # Check if this is an insert shot or targets a prop/surface where no actor heads are required
    shot_type_str = ""
    subject_upper = ""
    if shot:
        cam_val = shot.get("camera")
        cam_shot_type = ""
        if isinstance(cam_val, dict):
            cam_shot_type = cam_val.get("shot_type") or ""
        shot_type_str = (shot.get("shot_type") or cam_shot_type or "").upper()
        subject_upper = (shot.get("subject") or "").upper()
    
    actor_names = {slot_to_character[s].upper() for s in binding["slots"] if s.startswith("ACTOR_") and slot_to_character.get(s)}
    is_actor_subject = any(act in subject_upper for act in actor_names) or any(s.upper() in subject_upper for s in binding["slots"] if s.startswith("ACTOR_"))
    is_zone_subject = "ZONE" in subject_upper or "AREA" in subject_upper or "ROOM" in subject_upper or "CENTER" in subject_upper or "MIDPOINT" in subject_upper
    
    is_insert_or_prop = (shot_type_str == "INSERT" or 
                         ("INSERT" in cam_name.upper()) or 
                         (shot and not is_actor_subject and not is_zone_subject))

    has_override = bool(shot and (shot.get("is_manual_override") or shot.get("camera_override")))
    if is_insert_or_prop or has_override:
        subj_name = shot.get('subject') if shot else ''
        reason = "human override" if has_override else "insert/prop shot"
        print(f"  ℹ️ [camera-validation] Preserving camera '{cam_name}' ({reason}). Skipping fallback validation.")
        return cam_obj, cam_entry, cam_name, None

    # Build hidden slot IDs for the current camera
    hidden_slot_ids = set()
    if cam_entry:
        for hs in cam_entry.get("hide", []):
            key = hs.split(":")[0]
            hidden_slot_ids.add(key)
            if key in slot_to_character.values():
                slot_id = next((s for s, c in slot_to_character.items() if c == key), None)
                if slot_id:
                    hidden_slot_ids.add(slot_id)
            elif key in slot_to_character:
                char_name = slot_to_character[key]
                if char_name:
                    hidden_slot_ids.add(char_name)
    # Subtract exempt slots (subject/speaker kept visible)
    hidden_slot_ids = hidden_slot_ids - exempt_slots

    visible = _check_actor_visibility(
        cam_obj, binding, hidden_slot_ids, slot_to_character, slot_to_obj_name,
        require_head=True, video_type=video_type)

    if visible:
        return cam_obj, cam_entry, cam_name, None
    print(f"  ⚠️ [camera-validation] Camera '{cam_name}' frames 0 characters "
          f"with head visible (of {actor_count} actors). Searching for fallback...")

    # Find the expected character subject ID if one is specified
    subject_char_id = None
    if subject_upper and slot_to_character:
        for slot_id, char_id in slot_to_character.items():
            if char_id and (char_id.upper() == subject_upper or slot_id.upper() == subject_upper):
                subject_char_id = char_id
                break

    # Determine if this is a wide, medium, two-shot, or master shot
    shot_type = ""
    if shot:
        cam_val = shot.get("camera")
        cam_shot_type = ""
        if isinstance(cam_val, dict):
            cam_shot_type = cam_val.get("shot_type") or ""
        shot_type = (shot.get("shot_type") or cam_shot_type or "").lower()
    
    # We also check if the camera name or type hints at a wide/medium/group shot
    is_wide_or_medium = any(kw in shot_type for kw in ["ms", "mws", "ws", "ews", "master", "two_shot", "two-shot", "group"]) or \
                        (cam_entry and cam_entry.get("type", "").lower() in ["ms", "mws", "ws", "ews", "wide"])

    original_cam_name = cam_name  # track for fallback reporting
    tried = {cam_name}

    def try_strategy_b(require_subject=False):
        if standing_set_meta:
            for master_cam in standing_set_meta.get("master_cameras", []):
                m_name = master_cam.get("name", "")
                if m_name in tried:
                    continue

                m_obj = bpy.data.objects.get(m_name)
                if not m_obj:
                    continue

                # Master cameras have no hide list — all actors visible
                m_visible = _check_actor_visibility(
                    m_obj, binding, set(), slot_to_character, slot_to_obj_name,
                    require_head=True, video_type=video_type)

                if m_visible:
                    # If subject is required, it must be visible
                    if require_subject and subject_char_id and subject_char_id not in m_visible:
                        continue
                        
                    if not require_subject:
                        tried.add(m_name)
                    # Convert standing-set master camera to a cam_entry dict
                    m_entry = {
                        "name": m_name,
                        "type": master_cam.get("type", "WIDE"),
                        "use_for": master_cam.get("use_for", ["establishing"]),
                        "lens_mm": master_cam.get("lens_mm", 28.0),
                        "hide": [],
                        "clean": False,
                    }
                    print(f"  🔄 [camera-validation] Fallback to standing-set master '{m_name}' "
                          f"(frames {m_visible})")
                    return m_obj, m_entry, m_name
        return None

    def try_strategy_a(require_subject=False):
        if not template:
            return None
        for alt_cam in template.get("cameras", []):
            alt_name = alt_cam.get("name", "")
            if alt_name in tried:
                continue

            alt_obj = bpy.data.objects.get(alt_name)
            if not alt_obj:
                continue

            # Build hidden set for this alternate camera
            alt_hidden = set()
            for hs in alt_cam.get("hide", []):
                key = hs.split(":")[0]
                alt_hidden.add(key)
                if key in slot_to_character.values():
                    s = next((s for s, c in slot_to_character.items() if c == key), None)
                    if s:
                        alt_hidden.add(s)
                elif key in slot_to_character:
                    cn = slot_to_character[key]
                    if cn:
                        alt_hidden.add(cn)
            alt_hidden = alt_hidden - exempt_slots

            alt_visible = _check_actor_visibility(
                alt_obj, binding, alt_hidden, slot_to_character, slot_to_obj_name,
                require_head=True, video_type=video_type)

            if alt_visible:
                # If subject is required, it must be visible
                if require_subject and subject_char_id and subject_char_id not in alt_visible:
                    continue
                    
                if not require_subject:
                    tried.add(alt_name)
                print(f"  🔄 [camera-validation] Fallback to archetype camera '{alt_name}' "
                      f"(frames {alt_visible})")
                return alt_obj, alt_cam, alt_name
        return None

    # Pass 1: Subject-Aware Fallback Search (if subject character is specified)
    if subject_char_id:
        if is_wide_or_medium:
            res = try_strategy_b(require_subject=True)
            if res:
                fb = {"original_camera": original_cam_name, "fallback_camera": res[2], "reason": "0 characters visible with head in frame"}
                return res[0], res[1], res[2], fb
            res = try_strategy_a(require_subject=True)
            if res:
                fb = {"original_camera": original_cam_name, "fallback_camera": res[2], "reason": "0 characters visible with head in frame"}
                return res[0], res[1], res[2], fb
        else:
            res = try_strategy_a(require_subject=True)
            if res:
                fb = {"original_camera": original_cam_name, "fallback_camera": res[2], "reason": "0 characters visible with head in frame"}
                return res[0], res[1], res[2], fb
            res = try_strategy_b(require_subject=True)
            if res:
                fb = {"original_camera": original_cam_name, "fallback_camera": res[2], "reason": "0 characters visible with head in frame"}
                return res[0], res[1], res[2], fb

    # Pass 2: Subject-Agnostic Fallback Search (or if Pass 1 failed to find any camera)
    if is_wide_or_medium:
        res = try_strategy_b(require_subject=False)
        if res:
            fb = {"original_camera": original_cam_name, "fallback_camera": res[2], "reason": "0 characters visible with head in frame"}
            return res[0], res[1], res[2], fb
        res = try_strategy_a(require_subject=False)
        if res:
            fb = {"original_camera": original_cam_name, "fallback_camera": res[2], "reason": "0 characters visible with head in frame"}
            return res[0], res[1], res[2], fb
    else:
        res = try_strategy_a(require_subject=False)
        if res:
            fb = {"original_camera": original_cam_name, "fallback_camera": res[2], "reason": "0 characters visible with head in frame"}
            return res[0], res[1], res[2], fb
        res = try_strategy_b(require_subject=False)
        if res:
            fb = {"original_camera": original_cam_name, "fallback_camera": res[2], "reason": "0 characters visible with head in frame"}
            return res[0], res[1], res[2], fb

    # All alternates failed — log warning and proceed with original
    print(f"  ❌ [camera-validation] No fallback camera found for '{cam_name}'. "
          f"Proceeding with original (0 visible characters).")
    fb = {"original_camera": original_cam_name, "fallback_camera": None, "reason": "all fallbacks exhausted", "exhausted": True}
    return cam_obj, cam_entry, cam_name, fb


def _dominant_background_wall(cam_obj, standing_set_meta=None):
    """Determine which cardinal wall(s) are visible in the camera's viewing frustum.

    Uses physical camera parameters (sensor width, lens focal length) and room dimensions
    to project each of the four walls into camera-local space, checking for intersection
    with the camera's horizontal viewing frustum.

    Returns a list of direction strings (e.g. ['south'], ['south', 'west']) ordered
    by dominance (which wall is closest to the camera center look ray).
    """
    import math
    from mathutils import Vector

    # 1. Retrieve set dimensions (defaulting to courtroom_main if not found)
    dim = None
    if standing_set_meta and "dimensions_m" in standing_set_meta:
        dim = standing_set_meta["dimensions_m"]
    if not dim or dim == [0, 0, 0]:
        dim = [9.0, 12.0, 3.6]
        
    w, l, h = dim[0], dim[1], dim[2]
    
    # Camera parameters
    cam_data = cam_obj.data
    focal_length = cam_data.lens
    sensor_width = cam_data.sensor_width
    
    # Horizontal FOV tan: half of sensor width / focal length
    # Use exact frustum for wall intersection
    tan_x, _ = get_camera_fov_tans(cam_obj)
    half_fov_tan = tan_x
    
    cam_mat_inv = cam_obj.matrix_world.inverted()
    z_cam = cam_obj.matrix_world.translation.z
    
    # Define the 4 wall segments in 3D world space at the camera's height
    walls = {
        'north': (Vector((-w/2.0,  l/2.0, z_cam)), Vector(( w/2.0,  l/2.0, z_cam))),
        'south': (Vector((-w/2.0, -l/2.0, z_cam)), Vector(( w/2.0, -l/2.0, z_cam))),
        'west':  (Vector((-w/2.0, -l/2.0, z_cam)), Vector((-w/2.0,  l/2.0, z_cam))),
        'east':  (Vector(( w/2.0, -l/2.0, z_cam)), Vector(( w/2.0,  l/2.0, z_cam))),
    }
    
    visible_walls = []
    
    for wall_name, (p1, p2) in walls.items():
        # Transform endpoints to camera-local space
        p1_local = cam_mat_inv @ p1
        p2_local = cam_mat_inv @ p2
        
        # Segment in the camera-local XZ plane (X is horizontal, Z is depth)
        x1, z1 = p1_local.x, p1_local.z
        x2, z2 = p2_local.x, p2_local.z
        
        # Check if segment intersects the camera frustum wedge (z < 0 and |x| <= -z * half_fov_tan)
        intersect = False
        
        # A point (x, z) is inside the wedge if z < 0 and |x| <= -z * half_fov_tan
        if z1 < 0 and abs(x1) <= -z1 * half_fov_tan:
            intersect = True
        elif z2 < 0 and abs(x2) <= -z2 * half_fov_tan:
            intersect = True
        else:
            # Check line segment intersection with the Left ray: x = z * half_fov_tan (z < 0)
            # x - z * half_fov_tan = 0
            k1 = half_fov_tan
            dx = x2 - x1
            dz = z2 - z1
            denom1 = dx - dz * k1
            if abs(denom1) > 1e-6:
                t1 = (z1 * k1 - x1) / denom1
                if 0 <= t1 <= 1:
                    z_int = z1 + t1 * dz
                    if z_int < 0:
                        intersect = True
            
            # Check line segment intersection with the Right ray: x = -z * half_fov_tan (z < 0)
            # x + z * half_fov_tan = 0
            if not intersect:
                k2 = -half_fov_tan
                denom2 = dx - dz * k2
                if abs(denom2) > 1e-6:
                    t2 = (z1 * k2 - x1) / denom2
                    if 0 <= t2 <= 1:
                        z_int = z1 + t2 * dz
                        if z_int < 0:
                            intersect = True
                            
        if intersect:
            visible_walls.append(wall_name)
            
    # For backward compatibility and order consistency, identify the dominant wall
    # intersected by the camera's center look ray (pointing down local -Z)
    look_vector = -cam_obj.matrix_world.col[2].to_3d().normalized()
    look_vector.z = 0 # project onto XY plane
    if look_vector.length > 1e-6:
        look_vector.normalize()
        
    cam_pos = cam_obj.matrix_world.translation
    min_t = float('inf')
    center_hit_wall = None
    
    for wall_name in visible_walls:
        # Check intersection of look ray with wall segment in 2D XY plane
        p1, p2 = walls[wall_name]
        v_x, v_y = look_vector.x, look_vector.y
        dp_x = p2.x - p1.x
        dp_y = p2.y - p1.y
        
        denom = v_x * dp_y - v_y * dp_x
        if abs(denom) > 1e-6:
            u = (v_x * (cam_pos.y - p1.y) - v_y * (cam_pos.x - p1.x)) / denom
            t = (dp_x * (cam_pos.y - p1.y) - dp_y * (cam_pos.x - p1.x)) / denom
            if 0 <= u <= 1 and t > 0:
                if t < min_t:
                    min_t = t
                    center_hit_wall = wall_name
                    
    # Reorder visible_walls so the center hit wall (dominant wall) is first
    if center_hit_wall and center_hit_wall in visible_walls:
        visible_walls.remove(center_hit_wall)
        visible_walls.insert(0, center_hit_wall)
        
    # If no walls intersected the center ray or visible_walls is empty, fallback to yaw cardinal
    if not visible_walls:
        yaw_deg = (-math.degrees(cam_obj.rotation_euler.z)) % 360
        cardinals = [
            (0,   'north'),
            (90,  'east'),
            (180, 'south'),
            (270, 'west'),
        ]
        best_dist = 999
        best_dir = 'north'
        for center, name in cardinals:
            dist = min(abs(yaw_deg - center), 360 - abs(yaw_deg - center))
            if dist < best_dist:
                best_dist = dist
                best_dir = name
        visible_walls = [best_dir]
        
    return visible_walls


# ---------------------------------------------------------------------------
# Per-Character Identity for Region-Conditioned Prompts
# ---------------------------------------------------------------------------

def _build_characters_in_frame(binding, cam_obj, cam_entry,
                                hidden_slot_ids, slot_to_character,
                                slot_to_obj_name, active_postures=None):
    """Build a list of character identity entries for visible actors.

    For each actor slot that is NOT hidden by the current camera's hide
    list AND is within the camera's viewing frustum, compute:
      - character_id:   script character name (e.g. "MARCUS")
      - actor_role:     archetype slot (e.g. "ACTOR_A")
      - role_in_shot:   dramatic function derived from camera name/type
      - screen_side:    "left", "right", or "center" relative to camera
      - facing_camera:  True if the actor faces toward the camera

    Returns a list of dicts sorted left-to-right on screen.
    """
    cam_type = cam_entry.get("type", "") if cam_entry else ""
    cam_name = cam_entry.get("name", "") if cam_entry else ""
    cam_clean = cam_entry.get("clean", False) if cam_entry else False

    # Pre-compute frustum culling parameters (same math as _build_furniture_in_frame)
    cam_mat_inv = cam_obj.matrix_world.inverted()
    tan_x, tan_y = get_camera_fov_tans(cam_obj)
    # Pad by 15% to avoid clipping characters partially visible at frame edges
    half_fov_tan = tan_x * 1.15
    half_fov_tan_y = tan_y * 1.15

    characters = []

    for slot_id, actor_data in binding["slots"].items():
        if not slot_id.startswith("ACTOR_"):
            continue

        char_id = slot_to_character.get(slot_id)
        if not char_id:
            continue

        # Hidden actors are acoustically present but visually absent
        is_hidden = slot_id in hidden_slot_ids or char_id in hidden_slot_ids
        if is_hidden:
            continue

        # Find the active visible object for this character slot (handling posture variants)
        candidate_objs = []
        for obj in bpy.data.objects:
            if obj.get("is_action_zone") or obj.get("snap_name"):
                continue
            role = obj.get("actor_role", "")
            c_id = obj.get("character_id", "")
            name = obj.name
            
            if role == slot_id or (c_id and (c_id == char_id or c_id.startswith(char_id + "_"))):
                candidate_objs.append(obj)
            elif name == char_id or (char_id and name.startswith(char_id + "_")):
                candidate_objs.append(obj)

        actor_obj = None
        for cand in candidate_objs:
            if not _is_hierarchy_hidden(cand) and (cand.type == 'MESH' or any(c.type == 'MESH' for c in cand.children_recursive)):
                actor_obj = cand
                break
        
        if actor_obj is None:
            continue

        # --- Frustum culling (mesh bounding box aware) ---
        mesh_objs = [c for c in actor_obj.children_recursive if c.type == 'MESH' and not _is_hierarchy_hidden(c)]
        if not mesh_objs and actor_obj.type == 'MESH':
            mesh_objs = [actor_obj]

        world_corners = []
        if mesh_objs:
            for m in mesh_objs:
                for corner in m.bound_box:
                    world_corners.append(m.matrix_world @ Vector(corner))
        else:
            world_corners = [actor_obj.matrix_world @ Vector(corner) for corner in actor_obj.bound_box]
        local_corners = [cam_mat_inv @ corner for corner in world_corners]

        in_front = [c for c in local_corners if c.z < -0.05]
        if not in_front:
            continue

        depth = abs(sum(c.z for c in in_front) / len(in_front))
        exact_half_fov_tan, exact_half_fov_tan_y = get_camera_fov_tans(cam_obj)

        screen_xs = []
        screen_ys = []
        for c in local_corners:
            if c.z >= 0:
                continue
            z_abs = abs(c.z)
            sx = 0.5 + (c.x / (z_abs * exact_half_fov_tan)) * 0.5
            sy = 0.5 + (c.y / (z_abs * exact_half_fov_tan_y)) * 0.5
            screen_xs.append(sx)
            screen_ys.append(sy)

        if not screen_xs or not screen_ys:
            continue

        x_min = min(screen_xs)
        x_max = max(screen_xs)
        y_min_proj = min(screen_ys)
        y_max_proj = max(screen_ys)

        box_ymin = 1.0 - y_max_proj
        box_ymax = 1.0 - y_min_proj

        x_min_clamped = max(0.0, min(1.0, x_min))
        x_max_clamped = max(0.0, min(1.0, x_max))
        y_min_clamped = max(0.0, min(1.0, box_ymin))
        y_max_clamped = max(0.0, min(1.0, box_ymax))

        visible_width = x_max_clamped - x_min_clamped
        visible_height = y_max_clamped - y_min_clamped

        if visible_width < 0.015 or visible_height < 0.015:
            continue

        box_2d = [
            round(x_min_clamped, 4),
            round(y_min_clamped, 4),
            round(x_max_clamped, 4),
            round(y_max_clamped, 4)
        ]

        actor_local_center = sum(local_corners, Vector((0.0, 0.0, 0.0))) / float(len(local_corners))

        # --- Screen side ---
        # The camera's local +X axis is its rightward direction. In the
        # rendered image this appears on the RIGHT side of the screen
        # (Blender renders are NOT mirrored — camera +X = screen right).
        if abs(actor_local_center.x) < 0.15:
            screen_side = "center"
        elif actor_local_center.x > 0:
            screen_side = "right"
        else:
            screen_side = "left"

        # Resolve true transform object (prefer child Armature or Mesh if actor_obj is an Empty)
        armature_obj = next((c for c in actor_obj.children_recursive if c.type == 'ARMATURE' and not _is_hierarchy_hidden(c)), None) if hasattr(actor_obj, 'children_recursive') else None
        mesh_primary = next((c for c in actor_obj.children_recursive if c.type == 'MESH' and not _is_hierarchy_hidden(c)), None) if hasattr(actor_obj, 'children_recursive') else None
        trans_obj = armature_obj or mesh_primary or actor_obj
        actor_fwd = None

        # 1. Check if shot_blocking defines face/gaze target for this character
        shot_id_val = cam_entry.get("shot_id") if isinstance(cam_entry, dict) else None
        shot_entry = next((s for s in binding.get("shots", []) if isinstance(s, dict) and s.get("shot_id") == shot_id_val), None) if isinstance(binding, dict) else None
        if shot_entry and "shot_blocking" in shot_entry:
            b_item = next((b for b in shot_entry["shot_blocking"] if b.get("id") == char_id or b.get("id") == slot_id), None)
            if b_item:
                target_id = b_item.get("face") or b_item.get("gaze")
                if target_id and target_id in slot_to_obj_name:
                    target_obj_name = slot_to_obj_name[target_id]
                    target_obj = bpy.data.objects.get(target_obj_name)
                    if target_obj:
                        actor_fwd = (target_obj.matrix_world.translation - trans_obj.matrix_world.translation).normalized()

        # 2. Fallback: actor mesh/armature faces -Y in local space
        if actor_fwd is None or actor_fwd.length < 0.001:
            actor_fwd = (trans_obj.matrix_world.to_3x3() @ Vector((0.0, -1.0, 0.0))).normalized()

        cam_dir = (cam_obj.matrix_world.translation - trans_obj.matrix_world.translation).normalized()
        cam_dir_xy = Vector((cam_dir.x, cam_dir.y, 0))
        if cam_dir_xy.length > 0.001:
            cam_dir_xy.normalize()
        actor_fwd_xy = Vector((actor_fwd.x, actor_fwd.y, 0))
        if actor_fwd_xy.length > 0.001:
            actor_fwd_xy.normalize()
            facing_camera = actor_fwd_xy.dot(cam_dir_xy) > 0.0
        else:
            facing_camera = actor_fwd.dot(cam_dir) > 0.0

        # --- Facing direction in camera space ---
        fwd_cam = cam_mat_inv.to_3x3() @ actor_fwd
        yaw_deg = math.degrees(math.atan2(fwd_cam.x, fwd_cam.z))
        if -22.5 <= yaw_deg <= 22.5:
            facing_direction = "frontal torso view (chest angled forward, eyes directed off-axis — NOT looking into the camera lens)"
        elif -67.5 <= yaw_deg < -22.5:
            facing_direction = "three-quarter front-left (angled 3/4 toward the left edge of the frame / to the character's own right, front chest and 3/4 face visible, looking off-camera left)"
        elif 22.5 < yaw_deg <= 67.5:
            facing_direction = "three-quarter front-right (angled 3/4 toward the right edge of the frame / to the character's own left, front chest and 3/4 face visible, looking off-camera right)"
        elif -112.5 <= yaw_deg < -67.5:
            facing_direction = "facing left (side profile)"
        elif 67.5 < yaw_deg <= 112.5:
            facing_direction = "facing right (side profile)"
        elif -157.5 <= yaw_deg < -112.5:
            facing_direction = "three-quarter back-left (facing back-left away from camera, rear 3/4 view)"
        elif 112.5 < yaw_deg <= 157.5:
            facing_direction = "three-quarter back-right (facing back-right away from camera, rear 3/4 view)"
        else:
            facing_direction = "facing backward (away from camera, back to camera)"

        # --- Role in shot ---
        # Derived from camera naming convention and type
        cam_lower = cam_name.lower()
        if "ots" in cam_lower:
            # OTS cameras: "CAM_ots_a_over_b" → a is subject, b is foreground
            # The slot letter in the camera name tells us who is who.
            slot_letter = slot_id.replace("ACTOR_", "").lower()
            if f"_ots_{slot_letter}_over_" in cam_lower:
                role = "subject"
            elif f"_over_{slot_letter}" in cam_lower:
                role = "ots_foreground"
            else:
                role = "subject"
        elif cam_type in ("CU", "MCU"):
            # Clean CU/MCU: the remaining actor is the subject
            role = "subject"
        elif cam_type in ("WS", "MS"):
            role = "ensemble"
        elif cam_type == "INSERT":
            role = "background"
        else:
            role = "subject"

        active_posture = active_postures.get(slot_id, actor_data.get("posture", "standing")) if active_postures else actor_data.get("posture", "standing")
        characters.append({
            "character_id": char_id,
            "actor_role": slot_id,
            "role_in_shot": role,
            "screen_side": screen_side,
            "facing_camera": facing_camera,
            "facing_direction": facing_direction,
            "bible_path": actor_data.get("bible_path", ""),
            "mannequin_color": actor_obj.get("mannequin_color", "") if hasattr(actor_obj, "get") else "",
            "posture": active_posture,
            "z_local": round(actor_local_center.z, 3),
            "box_2d": box_2d
        })

    # Sort left-to-right for stable ordering
    side_order = {"left": 0, "center": 1, "right": 2}
    characters.sort(key=lambda c: side_order.get(c["screen_side"], 1))

    return characters


def _build_offscreen_characters(binding, cam_obj, visible_char_ids, slot_to_character, slot_to_obj_name):
    """Determine relative camera-perspective directions (off-screen left/right/center) for characters not in frame."""
    import bpy
    from mathutils import Vector

    offscreen = []
    cam_mat_inv = cam_obj.matrix_world.inverted()
    exact_half_fov_tan, _ = get_camera_fov_tans(cam_obj)

    slots = binding.get("slots", {}) if isinstance(binding, dict) else {}
    for slot_id, slot_data in slots.items():
        char_id = slot_to_character.get(slot_id) or (slot_data.get("character_id") if isinstance(slot_data, dict) else None)
        if not char_id or char_id in visible_char_ids:
            continue

        target_name = slot_to_obj_name.get(slot_id) or slot_id
        cand_obj = None
        for obj in bpy.data.objects:
            role = obj.get("actor_role", "")
            c_id = obj.get("character_id", "")
            name = obj.name
            if role == slot_id or (c_id and c_id == char_id) or name == target_name or name.startswith(slot_id + "__"):
                if not _is_hierarchy_hidden(obj):
                    cand_obj = obj
                    break

        if not cand_obj:
            continue

        world_corners = [cand_obj.matrix_world @ Vector(corner) for corner in cand_obj.bound_box]
        local_corners = [cam_mat_inv @ corner for corner in world_corners]
        actor_local_center = sum(local_corners, Vector((0.0, 0.0, 0.0))) / float(len(local_corners))

        z_abs = abs(actor_local_center.z) if actor_local_center.z != 0 else 1.0
        sx = 0.5 + (actor_local_center.x / (z_abs * exact_half_fov_tan)) * 0.5

        if sx < 0.35:
            rel_dir = "off-screen left"
        elif sx > 0.65:
            rel_dir = "off-screen right"
        else:
            rel_dir = "towards camera lens"

        offscreen.append({
            "character_id": char_id,
            "actor_role": slot_id,
            "relative_direction": rel_dir,
            "screen_x": round(sx, 3)
        })

    return offscreen


def _count_background_extras_in_frame(cam_obj):
    """Count visible background extras (white mannequins) in the camera's frustum."""
    import bpy
    from mathutils import Vector

    cam_mat_inv = cam_obj.matrix_world.inverted()
    tan_x, _ = get_camera_fov_tans(cam_obj)
    half_fov_tan = tan_x * 1.15

    count = 0
    # Search all objects in the scene
    for obj in bpy.context.scene.objects:
        if not obj.get("is_background_extra", False):
            continue

        obj_world_pos = obj.matrix_world.translation.copy()
        obj_local = cam_mat_inv @ obj_world_pos
        if obj_local.z >= 0:
            continue
        depth = abs(obj_local.z)
        max_visible_x = depth * half_fov_tan
        if abs(obj_local.x) - 0.25 > max_visible_x:
            continue

        count += 1

    return count


def _build_hero_props_in_frame(cam_obj):
    """Return a list of HERO_PROP slot IDs whose spawned 3D objects
    (named ``PROP_HERO_PROP_N``) are within the camera frustum.

    Uses the same frustum math as ``_build_furniture_in_frame``:
    visible objects have negative z_local in camera space and their
    x_local falls within the horizontal half-FOV.
    """
    cam_mat_inv = cam_obj.matrix_world.inverted()
    tan_x, _ = get_camera_fov_tans(cam_obj)
    half_fov_tan = tan_x * 1.15  # 15% padding for partially visible objects

    visible = []
    for obj in bpy.data.objects:
        if not obj.name.startswith("PROP_HERO_PROP_"):
            continue
        if obj.hide_render:
            continue

        loc = obj.matrix_world.translation
        local = cam_mat_inv @ loc

        # Behind camera — not visible
        if local.z >= 0:
            continue

        # Outside horizontal FOV
        depth = abs(local.z)
        max_visible_x = depth * half_fov_tan
        if abs(local.x) > max_visible_x:
            continue

        # Derive slot ID: "PROP_HERO_PROP_1" -> "HERO_PROP_1"
        slot_id = obj.name[len("PROP_"):]
        visible.append(slot_id)

    return visible


def _build_furniture_in_frame(standing_set_id, cam_obj):
    """Build a list of projected furniture screen-side positions for this shot.

    Scans all scene objects prefixed with {standing_set_id}__ and projects them.
    Only includes objects within the camera's viewing frustum (in front of
    the camera and within the horizontal field of view).
    """
    if not standing_set_id:
        return []

    furniture = []
    prefix = f"{standing_set_id}__"

    # Suffixes/names of key furniture we want to track
    key_furniture_keywords = [
        "table", "bench", "desk", "lectern", "pew", "chair", "sofa", "couch",
        "bed", "podium", "bar", "counter", "filer", "cabinet", "wardrobe",
        "bookcase", "armchair", "stools", "booth", "partition"
    ]

    # Keep track of unique clean IDs to avoid listing duplicates (e.g. table top and table legs)
    seen_furniture_keys = set()

    cam_mat_inv = cam_obj.matrix_world.inverted()

    # Compute horizontal half-FOV tangent for frustum culling.
    # Camera looks down local -Z, so visible objects have negative z_local.
    tan_x, _ = get_camera_fov_tans(cam_obj)
    half_fov_tan = tan_x * 1.15

    for obj in bpy.data.objects:
        if not obj.name.startswith(prefix):
            continue

        # Extract clean suffix name (e.g. "table_W" from "courtroom_main__table_W")
        clean_name = obj.name[len(prefix):]

        # Check if the clean name contains any of our key keywords
        is_key = False
        for kw in key_furniture_keywords:
            if kw in clean_name.lower():
                is_key = True
                break

        if not is_key:
            continue

        # Group similar elements to avoid cluttering (e.g., table_W, table_W_top, table_W_legs -> table_W)
        base_name = clean_name
        for suffix in ["_top", "_base", "_front", "_back", "_legs", "_partition", "_seat", "_frame", "_inner", "_outer", "_S"]:
            if base_name.endswith(suffix):
                base_name = base_name[:-len(suffix)]

        # Skip duplicates
        if base_name in seen_furniture_keys:
            continue

        # Ensure object has a valid location
        if hasattr(obj, "location") and obj.location:
            # Project to camera local space
            loc = obj.matrix_world.translation
            actor_local = cam_mat_inv @ loc

            # Frustum culling: skip objects behind the camera.
            # Camera looks down -Z, so visible objects have z_local < 0.
            if actor_local.z >= 0:
                continue

            # Frustum culling: skip objects outside horizontal FOV.
            depth = abs(actor_local.z)
            max_visible_x = depth * half_fov_tan
            if abs(actor_local.x) > max_visible_x:
                continue

            if abs(actor_local.x) < 0.15:
                screen_side = "center"
            elif actor_local.x > 0:
                screen_side = "right"
            else:
                screen_side = "left"

            seen_furniture_keys.add(base_name)
            furniture.append({
                "id": base_name,
                "screen_side": screen_side,
                "x_local": round(actor_local.x, 3),
                "z_local": round(actor_local.z, 3)
            })

    # Sort left to right
    side_order = {"left": 0, "center": 1, "right": 2}
    furniture.sort(key=lambda f: (side_order.get(f["screen_side"], 1), f["x_local"]))

    return furniture


# ---------------------------------------------------------------------------

# Set-Aware Build — spawns standing set first, then runs archetype build()
# with zone assignments so no room shell or fixed props are created.
# ---------------------------------------------------------------------------

def _build_with_standing_set(archetype_id, standing_set_id, lib,
                              catalog_path, props_lib_path, binding):
    """Build a scene using a standing set + archetype blocking pattern.

    Instead of loading a pre-baked template .blend and then destructively
    removing its room shell, this function:

    1. Resets the Blender scene to empty
    2. Spawns the standing set geometry
    3. Looks up the archetype module's BLOCKING_PATTERN
    4. Finds action zone Empty objects on the set that match the pattern
    5. Calls the archetype's build() with zone_assignments so it skips
       environment geometry and places actors at zone positions
    6. Returns (template_data, standing_set_meta)

    Falls back to None if the archetype module is unavailable or has no
    BLOCKING_PATTERN, letting the caller use the legacy composite path.
    """
    if standing_set_id == "courtroom_main":
        print("  ⚖️  [courtroom-coverage] Bypassing pre-baked archetypes. Using beat-driven dynamic courtroom builder...")
        catalog_entry = _load_set_catalog_entry(catalog_path, standing_set_id)
        if catalog_entry is None:
            print(f"  ⚠️  Standing set '{standing_set_id}' not in catalog")
            return None

        # 1. Reset the scene
        if reset_scene:
            reset_scene()
        else:
            bpy.ops.wm.read_factory_settings(use_empty=True)

        # 2. Spawn the standing set
        try:
            set_root = lib.spawn(standing_set_id, f"SET_{standing_set_id}",
                                 (0, 0, 0), yaw_deg=0)
            print(f"  ✅ Spawned standing set: {standing_set_id}")
        except Exception as e:
            print(f"  ❌ Failed to spawn standing set: {e}")
            return None

        bpy.context.view_layer.update()

        # 3. Call the dynamic courtroom coverage builder
        import sys
        import os
        # Ensure blender directory is in Python path for import
        sys.path.append(os.path.dirname(os.path.abspath(__file__)))
        import courtroom_coverage

        template_data = courtroom_coverage.build_courtroom_coverage(
            props_lib_path, set_root, binding
        )

        # 4. Clamp cameras to set bounds
        dims = catalog_entry.get("dimensions_m")
        if dims:
            _clamp_cameras_to_bounds(dims)

        bpy.context.view_layer.update()
        return template_data, catalog_entry

    module = ARCHETYPE_BUILDERS.get(archetype_id)
    if module is None:
        print(f"  ⚠️  Archetype module '{archetype_id}' not in registry")
        return None

    pattern_dict = getattr(module, "BLOCKING_PATTERN", None)
    if pattern_dict is None or BlockingPattern is None:
        print(f"  ⚠️  No BLOCKING_PATTERN on '{archetype_id}', "
              "falling back to legacy composite")
        return None

    pattern = BlockingPattern.from_dict(pattern_dict)

    # Load catalog entry for zone metadata
    catalog_entry = _load_set_catalog_entry(catalog_path, standing_set_id)
    if catalog_entry is None:
        print(f"  ⚠️  Standing set '{standing_set_id}' not in catalog")
        return None

    # Pre-validate zone matching BEFORE resetting the scene.
    # reset_scene() destroys all cameras and geometry, so if zone matching
    # would fail, we must bail out while the scene is still intact.
    zones = catalog_entry.get("action_zones", [])
    if not zones:
        print(f"  ⚠️  No action zones on set '{standing_set_id}', "
              "falling back to legacy composite")
        return None

    # Quick-check: do the zone tags overlap with the pattern requirements?
    available_tags = set()
    for z in zones:
        available_tags.update(z.get("archetype_tags", []))
    required_tags = set()
    for req in pattern.zone_requirements:
        required_tags.update(req.zone_tags)
    if not available_tags & required_tags:
        print(f"  ⚠️  No zone match for pattern '{pattern.pattern_id}' "
              f"on set '{standing_set_id}' (no tag overlap)")
        return None

    # Fetch template default placeholder locations before resetting the scene
    template_pos_a = None
    template_pos_b = None
    t_obj_a = bpy.data.objects.get("ACTOR_A") or bpy.data.objects.get("ACTOR_1")
    t_obj_b = bpy.data.objects.get("ACTOR_B") or bpy.data.objects.get("ACTOR_2")
    if t_obj_a:
        template_pos_a = t_obj_a.location.copy()
    if t_obj_b:
        template_pos_b = t_obj_b.location.copy()

    import archetype_helpers
    archetype_helpers._TEMPLATE_POS_A = template_pos_a
    archetype_helpers._TEMPLATE_POS_B = template_pos_b

    # 1. Reset the scene (safe now — we've validated zones will match)
    if reset_scene:
        reset_scene()
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)

    # 2. Spawn the standing set
    try:
        set_root = lib.spawn(standing_set_id, f"SET_{standing_set_id}",
                             (0, 0, 0), yaw_deg=0)
        print(f"  ✅ Spawned standing set: {standing_set_id}")
    except Exception as e:
        print(f"  ❌ Failed to spawn standing set: {e}")
        return None

    bpy.context.view_layer.update()

    # 3. Match blocking pattern zones or align as a single unit for shared focal archetypes
    SHARED_FOCAL_ARCHETYPES = {
        "kitchen_counter_2p", "bar_counter_2p", "across_a_counter_2p",
        "group_around_object", "table_seated_3_to_6p", "restaurant_2p_table",
        "interview_table_2p", "interrogation_room_2p", "living_room_couch_2p_adjacent",
        "living_room_2p_seated_facing", "bedside_intimate", "bedside_visitor",
        "couple_in_bed", "bench_park_2p"
    }

    zone_assignments = None
    if archetype_id in SHARED_FOCAL_ARCHETYPES:
        # Try to align to the midpoint of the two assigned actor zones
        actor_zones = []
        if binding.get("zone_assignments"):
            for slot_id in ["ACTOR_A", "ACTOR_B", "ACTOR_1", "ACTOR_2"]:
                z_name = binding["zone_assignments"].get(slot_id)
                if z_name:
                    for child in set_root.children_recursive:
                        if child.get("is_action_zone") and (child.get("snap_name") == z_name or child.name == z_name or child.name.endswith("__" + z_name)):
                            actor_zones.append(child)
                            break
        
        alignment_zone_obj = None
        if len(actor_zones) >= 2:
            default_y_positive = True # Default to North (+Y)
            if template_pos_a is not None and template_pos_b is not None:
                default_vec = template_pos_b - template_pos_a
                if default_vec.y < -0.01:
                    default_y_positive = False
            
            pos_a = actor_zones[0].matrix_world.translation.copy()
            pos_b = actor_zones[1].matrix_world.translation.copy()
            mid_pos = (pos_a + pos_b) / 2.0
            
            # Target vector from A to B in standing set
            target_vec = pos_b - pos_a
            target_vec.z = 0.0
            
            # Align the host-to-guest vector.
            # If the archetype's default host-to-guest vector is North (+Y), we align archetype North to target_vec.
            # If the archetype's default host-to-guest vector is South (-Y), we align archetype North to -target_vec.
            if default_y_positive:
                vec = target_vec
            else:
                vec = -target_vec
                
            if vec.length > 0.01:
                import math
                yaw_rad = math.atan2(vec.y, vec.x)
                yaw_deg = (90.0 - math.degrees(yaw_rad)) % 360.0
            else:
                yaw_deg = actor_zones[0].get("facing_deg", 0.0)
                
            # Create a temporary Empty object for the midpoint alignment
            temp_name = f"TEMP_ALIGN_{archetype_id}"
            if temp_name in bpy.data.objects:
                bpy.data.objects.remove(bpy.data.objects[temp_name], do_unlink=True)
                
            temp_obj = bpy.data.objects.new(temp_name, None)
            bpy.context.scene.collection.objects.link(temp_obj)
            temp_obj.location = mid_pos
            temp_obj.rotation_euler = (0.0, 0.0, -math.radians(yaw_deg))
            temp_obj["facing_deg"] = yaw_deg
            temp_obj["is_action_zone"] = True
            if template_pos_a is not None and template_pos_b is not None:
                default_mid = (template_pos_a + template_pos_b) / 2.0
                temp_obj["default_mid"] = list(default_mid)
            temp_obj.parent = set_root
            bpy.context.view_layer.update()
            alignment_zone_obj = temp_obj
            print(f"  📍 [midpoint-alignment] Aligned shared focal archetype '{archetype_id}' to midpoint between '{actor_zones[0].name}' and '{actor_zones[1].name}' at {list(mid_pos)}")
        
        if not alignment_zone_obj:
            # Fallback to single-zone alignment
            alignment_zone_name = binding.get("standing_set_alignment_zone") or "center_floor"
            for child in set_root.children_recursive:
                if child.get("is_action_zone") and (child.get("snap_name") == alignment_zone_name or child.name == alignment_zone_name):
                    alignment_zone_obj = child
                    break
            if not alignment_zone_obj:
                for child in set_root.children_recursive:
                    if child.get("is_action_zone"):
                        alignment_zone_obj = child
                        break
        
        if alignment_zone_obj:
            print(f"  📍 [alignment] Aligning shared focal archetype '{archetype_id}' to zone '{alignment_zone_obj.name}' as a single unit using ACTOR_ACTOR.")
            zone_assignments = {"ACTOR_ACTOR": alignment_zone_obj}
            slots_assignments = _match_zones_deterministic(pattern, catalog_entry, set_root)
            if slots_assignments:
                zone_assignments.update(slots_assignments)
        else:
            print(f"  ⚠️  Could not find action zone '{alignment_zone_name}' for alignment of shared focal archetype '{archetype_id}'")

    if not zone_assignments:
        zone_assignments = _match_zones_deterministic(
            pattern, catalog_entry, set_root)

    if not zone_assignments:
        print(f"  ⚠️  No zone match for pattern '{pattern.pattern_id}' "
              f"on set '{standing_set_id}' (post-spawn)")
        # Scene is already reset — caller must reload the template blend
        return None

    if "ACTOR_ACTOR" not in zone_assignments:
        print(f"  📍 Zone assignments: "
              f"{', '.join(f'{k}→{v.name}' for k, v in zone_assignments.items())}")

    # 4. Call the archetype build() with zone assignments
    build_fn = getattr(module, "build", None)
    if build_fn is None:
        return None

    import archetype_helpers
    archetype_helpers._CURRENT_BINDING = binding

    # Pre-set zone assignments globally so seat_actor/stand_actor
    # can auto-resolve actors to zone positions even if the archetype
    # doesn't explicitly route through zone_assignments.
    if set_skip_environment:
        set_skip_environment(True, zone_assignments)

    # Check if build() accepts zone_assignments
    import inspect
    sig = inspect.signature(build_fn)
    if "zone_assignments" in sig.parameters:
        template_data = build_fn(props_lib_path,
                                 zone_assignments=zone_assignments)
    else:
        # Module not yet converted — fall back
        print(f"  ⚠️  build() for '{archetype_id}' doesn't accept "
              "zone_assignments, falling back to legacy composite")
        return None

    # Parent template cameras and lights to the alignment empty (temp_obj) so they move/rotate with the midpoint alignment
    temp_name = f"TEMP_ALIGN_{archetype_id}"
    temp_obj = bpy.data.objects.get(temp_name)
    if temp_obj:
        for obj in list(bpy.data.objects):
            if obj.parent is None and (obj.type == 'CAMERA' or obj.type == 'LIGHT' or obj.name.startswith("CAM_")):
                if obj != temp_obj and obj != set_root:
                    world_mat = obj.matrix_world.copy()
                    obj.parent = temp_obj
                    obj.matrix_world = world_mat

    # 5. Clamp cameras to set bounds
    dims = catalog_entry.get("dimensions_m")
    if dims:
        _clamp_cameras_to_bounds(dims)

    # 6. Increase EEVEE shadow pool
    if hasattr(bpy.context.scene, 'eevee'):
        bpy.context.scene.eevee.shadow_pool_size = '1024'

    bpy.context.view_layer.update()

    # 6b. Spawn background extras for public standing sets if configured in registry
    try:
        import sys
        import os
        # Ensure blender directory is in Python path for import
        blender_dir = os.path.dirname(os.path.abspath(__file__))
        sys.path.append(blender_dir)
        import set_populators
        humans_dir = os.path.join(blender_dir, "humans")
        set_populators.populate_background_extras(standing_set_id, lib, props_lib_path,
                                                  humans_dir=humans_dir)
        try:
            set_populators.populate_set_dressing(standing_set_id, set_root, props_lib_path, binding)
        except Exception as e:
            print(f"  ⚠️ Error populating set dressing: {e}")
    except Exception as e:
        print(f"  ⚠️ Error spawning background extras: {e}")

    # 7. Build standing set metadata for prompt enrichment
    standing_set_meta = {
        "set_id": standing_set_id,
        "summary": catalog_entry.get("summary", ""),
        "description": catalog_entry.get("description", ""),
        "wall_features": catalog_entry.get("wall_features", {}),
        "dimensions_m": catalog_entry.get("dimensions_m", [0, 0, 0]),
        "lighting_style": catalog_entry.get("lighting_style", ""),
    }

    # 7.5. Promote master anchor snaps to real camera objects
    #      (same logic as _composite_standing_set step 7.5)
    cam_snaps = {}      # key -> (position, focal_length_or_None)
    target_snaps = {}   # key -> position
    for child in set_root.children_recursive:
        sn = child.get("snap_name")
        if not sn:
            continue
        if sn.startswith("anchor_cam_master_") or sn == "anchor_cam_master":
            key = sn[len("anchor_cam_"):]
            cam_snaps[key] = (
                child.matrix_world.translation.copy(),
                child.get("focal_length"),
            )
        elif sn.startswith("anchor_target_master_") or sn == "anchor_target_master":
            key = sn[len("anchor_target_"):]
            target_snaps[key] = child.matrix_world.translation.copy()

    promoted_cameras = []
    for key in cam_snaps:
        if key not in target_snaps:
            continue
        cam_pos, fl = cam_snaps[key]
        tgt_pos = target_snaps[key]
        lens = fl if fl is not None else 35.0
        cam_name = f"CAM_{key}"
        use_for_tags = ["establishing", "scene_master", "background_dressing"]
        cam_obj = make_camera(
            name=cam_name,
            location=cam_pos,
            target=tgt_pos,
            lens_mm=lens,
            shot_type="WIDE",
            use_for=use_for_tags,
            is_world_space=True
        )
        print(f"  📷 Promoted standing-set master camera: {cam_name} (lens={lens}mm)")

        use_for_tags = ["establishing", "scene_master", "background_dressing"]
        cam_obj["shot_type"] = "WIDE"
        cam_obj["use_for"] = ",".join(use_for_tags)
        cam_obj["hide_for_render"] = ""
        cam_obj["clean"] = False

        promoted_cameras.append({
            "name": cam_name, "type": "WIDE",
            "use_for": use_for_tags,
            "hide": [], "clean": False,
            "lens_mm": lens,
        })

    if promoted_cameras:
        standing_set_meta["promoted_cameras"] = promoted_cameras

    return template_data, standing_set_meta


def _match_zones_deterministic(pattern, catalog_entry, set_root):
    """Match a blocking pattern's zone requirements against a standing
    set's action zones using tag intersection.

    For face_to_face arrangements, prefers zone pairs where actors
    face each other (facing_deg difference ≈ 180°).

    Returns {slot_id: zone_empty_object} or None.
    """
    zones = catalog_entry.get("action_zones", [])
    if not zones:
        return None

    # Build a map of zone_name -> zone_empty_object from the Blender scene
    zone_empties = {}
    for child in set_root.children_recursive:
        sn = child.get("snap_name")
        if sn and child.get("is_action_zone"):
            zone_empties[sn] = child

    # Score each zone for each requirement
    assignments = {}
    used_zones = set()

    for req in pattern.zone_requirements:
        best_zone = None
        best_score = -1

        for z in zones:
            zname = z["name"]
            if zname in used_zones:
                continue
            if zname not in zone_empties:
                continue

            # Score = number of overlapping tags
            ztags = set(z.get("archetype_tags", []))
            rtags = set(req.zone_tags)
            score = len(ztags & rtags)

            if score > best_score:
                best_score = score
                best_zone = zname

        if best_zone and best_score > 0:
            assignments[req.slot_id] = zone_empties[best_zone]
            used_zones.add(best_zone)

    # Validate: all requirements must be satisfied
    if len(assignments) != len(pattern.zone_requirements):
        return None

    return assignments


def _compute_shot_hash(shot_entry: dict, standing_set_id: str,
                       template_hash: str, render_engine: str,
                       video_type: str) -> str:
    """Deterministic hash of all inputs that affect a shot's render output.
    If any of these change, the shot needs re-rendering."""
    payload = json.dumps({
        "shot": shot_entry,
        "set": standing_set_id,
        "template": template_hash,
        "engine": render_engine,
        "video_type": video_type,
    }, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


def _check_render_cache(shot_dir: str, expected_hash: str) -> bool:
    """Check if a shot was already rendered with the same inputs.
    Returns True if the cache is valid (skip render), False otherwise."""
    meta_path = os.path.join(shot_dir, "metadata.json")
    if not os.path.exists(meta_path):
        return False
    try:
        with open(meta_path, 'r') as f:
            existing = json.load(f)
        return existing.get("render_hash") == expected_hash
    except (json.JSONDecodeError, OSError):
        return False


def render_scene(
    binding_path: str,
    templates_dir: str,
    props_lib_path: str,
    out_dir: str,
    standing_set_id: str = None,
    standing_set_catalog_path: str = None,
    render_engine: str = "EEVEE",
    video_type: str = "movie",
    force_render: bool = False,
    run_id: str = None,
    governance_dir: str = None,
    target_shot: str = None,
):
    print(f"🎬 Rendering scene from binding: {binding_path}")
    
    # 1. Load Binding
    with open(binding_path, 'r') as f:
        binding = json.load(f)
    
    scene_id = binding.get("scene_id", "scene_01")
    
    # Initialize python trail writer
    _trail_writer = None
    if governance_dir and run_id:
        try:
            # Ensure blender parent directory is in import path
            sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            from blender.governance.trail_writer import PythonTrailWriter
            _trail_writer = PythonTrailWriter(governance_dir)
        except Exception as e:
            print(f"⚠️ Failed to import PythonTrailWriter: {e}")

    # --- Dynamic slot-name normalization (replaces hardcoded _SLOT_TYPO_MAP) ---
    # Uses fuzzy matching against the template's known slot vocabulary.
    # The template is loaded later, so for now we normalize against the
    # binding's own slot IDs (catching internal inconsistencies between
    # slots dict and shot_blocking references).
    from difflib import get_close_matches
    
    def _normalize_slot_id(raw_id: str, valid_ids: list, cutoff: float = 0.8) -> str:
        """Resolve a potentially-misspelled slot ID against the known vocabulary.
        Returns the canonical ID, or the original if no close match."""
        if raw_id in valid_ids:
            return raw_id
        matches = get_close_matches(raw_id, valid_ids, n=1, cutoff=cutoff)
        if matches:
            canonical = matches[0]
            print(f"  🔧 [slot-normalize] Auto-corrected '{raw_id}' → '{canonical}'")
            if _trail_writer:
                _trail_writer.record(
                    run_id=run_id,
                    phase="block",
                    decision_type="typo_correction",
                    subject={"scene": int(scene_id.replace("scene_", "")) if "scene_" in scene_id else 0},
                    chosen=canonical,
                    alternatives=[{"id": raw_id, "rejected_because": "typo"}],
                    rule="slot_normalize"
                )
            return canonical
        return raw_id
    
    # Build vocabulary from the binding's slot keys
    slot_vocab = list(binding.get("slots", {}).keys())
    
    # Normalize slot keys in the top-level slots dict
    normalized_slots = {}
    for slot_id, slot_data in binding.get("slots", {}).items():
        canonical = _normalize_slot_id(slot_id, slot_vocab)
        normalized_slots[canonical] = slot_data
    binding["slots"] = normalized_slots
    slot_vocab = list(binding["slots"].keys())  # refresh vocab after normalization
    
    # Normalize references inside shot_blocking entries
    for shot_entry in binding.get("shots", []):
        for blocking_entry in shot_entry.get("shot_blocking", []):
            bid = blocking_entry.get("id", "")
            blocking_entry["id"] = _normalize_slot_id(bid, slot_vocab)
    
    scene_id = binding["scene_id"]
    archetype_id = binding["archetype_id"]
    
    # 2. Load Template Metadata
    template_dir = os.path.join(templates_dir, archetype_id)
    template_json_path = os.path.join(template_dir, "template.json")
    with open(template_json_path, 'r') as f:
        template = json.load(f)
    
    # Compute template hash for render caching
    _template_hash = hashlib.sha256(
        json.dumps(template, sort_keys=True).encode()
    ).hexdigest()[:16]
    
    # Load set metadata early to check if it is a preposed set
    is_preposed_set = False
    if standing_set_id:
        set_meta = _load_set_catalog_entry(standing_set_catalog_path, standing_set_id)
        if set_meta and set_meta.get("set_type") == "preposed":
            is_preposed_set = True
            print(f"  🎯 Detected pre-posed standing set: {standing_set_id}")
        
    # 3. Load Template .blend
    if archetype_id == "courtroom_main" or standing_set_id == "courtroom_main":
        print("  ⚖️  [courtroom-coverage] Bypassing legacy template .blend loading. Initializing empty scene...")
        bpy.ops.wm.read_factory_settings(use_empty=True)
    else:
        blend_path = os.path.join(template_dir, "scene.blend")
        if not os.path.exists(blend_path):
            raise FileNotFoundError(f"Template blend not found: {blend_path}")
        bpy.ops.wm.open_mainfile(filepath=blend_path)
        
    if is_preposed_set:
        # Clear the template scene of all meshes, armatures, lights, and non-essential empties
        # to prevent duplicate/overlapping furniture, characters, and walls.
        # We keep only cameras and HERO_PROP placeholders.
        to_delete_names = set()
        for obj in bpy.data.objects:
            if obj.type == 'CAMERA' or obj.name.startswith("CAM_") or obj.name.startswith("HERO_PROP_"):
                continue
            to_delete_names.add(obj.name)

        # Now delete them safely by name
        for name in to_delete_names:
            o = bpy.data.objects.get(name)
            if o:
                try:
                    bpy.data.objects.remove(o, do_unlink=True)
                except Exception as e:
                    print(f"  ⚠️ Error deleting template object {name}: {e}")
        print("  🧹 Cleared template scene of all character rigs, furniture, and structural meshes for pre-posed set")
    
    # 4. Load Asset Library
    lib = None
    if props_lib_path and os.path.exists(props_lib_path) and AssetLibrary:
        manifest_path = props_lib_path.replace(".blend", ".manifest.json")
        lib = AssetLibrary(props_lib_path, manifest_path=manifest_path if os.path.exists(manifest_path) else None)

    # 4b. Standing Set Compositing
    standing_set_meta = None
    set_aware_build = False
    if standing_set_id and lib:
        # Try the new set-aware path first: spawn set, then build()
        # with zone assignments (no destructive shell removal)
        result = _build_with_standing_set(
            archetype_id, standing_set_id, lib,
            standing_set_catalog_path, props_lib_path, binding,
        )
        if result is not None:
            template_data, standing_set_meta = result
            # Rebuild the template dict from live build output
            template = template_data
            set_aware_build = True
            # Inject standing-set-promoted cameras into the template's
            # camera list so they participate in shot scoring.
            if standing_set_meta and standing_set_meta.get("promoted_cameras"):
                template.setdefault("cameras", []).extend(
                    standing_set_meta["promoted_cameras"])
            print(f"  ✅ Set-aware build complete for {archetype_id} "
                  f"on {standing_set_id}")
        else:
            # Legacy fallback: composite standing set onto template.
            # The set-aware path may have reset the scene (destroying cameras).
            # Reload the template blend to restore the original scene state.
            bpy.ops.wm.open_mainfile(filepath=blend_path)
            
            if is_preposed_set:
                # Clear the template scene of all meshes, armatures, lights, and non-essential empties
                to_delete_names = set()
                for obj in bpy.data.objects:
                    if obj.type == 'CAMERA' or obj.name.startswith("CAM_") or obj.name.startswith("HERO_PROP_"):
                        continue
                    to_delete_names.add(obj.name)
                for name in to_delete_names:
                    o = bpy.data.objects.get(name)
                    if o:
                        try:
                            bpy.data.objects.remove(o, do_unlink=True)
                        except Exception as e:
                            print(f"  ⚠️ Error deleting template object {name}: {e}")
                print("  🧹 Cleared reloaded template scene of all character rigs, furniture, and structural meshes for pre-posed set")

            if props_lib_path and os.path.exists(props_lib_path) and AssetLibrary:
                manifest_path = props_lib_path.replace(".blend", ".manifest.json")
                lib = AssetLibrary(props_lib_path, manifest_path=manifest_path if os.path.exists(manifest_path) else None)

            # Legacy fallback: composite standing set onto template
            fixed_prop_ids = []
            for fp in template.get("slots", {}).get("fixed_props", []):
                fp_id = fp.get("id")
                if fp_id:
                    fixed_prop_ids.append(fp_id)

            alignment_zone = binding.get("standing_set_alignment_zone")

            standing_set_meta = _composite_standing_set(
                standing_set_id, lib, standing_set_catalog_path,
                fixed_prop_ids=fixed_prop_ids,
                alignment_zone=alignment_zone,
                archetype_id=template.get("archetype_id", ""),
            )

            # Inject standing-set-promoted cameras into the template's
            # camera list so they participate in shot scoring and are
            # selectable via binding.json camera names.
            if standing_set_meta and standing_set_meta.get("promoted_cameras"):
                template.setdefault("cameras", []).extend(
                    standing_set_meta["promoted_cameras"])

    # bg_anchor_paths will be populated after materials are applied (step 7b)
    bg_anchor_paths = {}  # {view_key: relative_path}

    # 5. Slot Substitution
    slot_to_obj_name = {}
    # Maps actor_role (ACTOR_A) -> character_id (MARCUS) for identity tracking
    slot_to_character = {}

    # Build character color index mapping for consistent colors across all scenes
    char_color_indices = {}
    try:
        movie_seq_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(binding_path))), "movie_sequence.json")
        global_characters = []
        if os.path.exists(movie_seq_path):
            with open(movie_seq_path, 'r') as f:
                movie_seq = json.load(f)
                global_characters = [c["id"] for c in movie_seq.get("characters", [])]
        
        if global_characters:
            global_characters = sorted(list(set(global_characters)))
            for idx, cid in enumerate(global_characters):
                char_color_indices[cid] = idx
        else:
            # Fallback to local characters in binding slots
            local_chars = set()
            for s_id, a_data in binding.get("slots", {}).items():
                if s_id.startswith("ACTOR_") and "character_id" in a_data:
                    local_chars.add(a_data["character_id"])
            local_chars = sorted(list(local_chars))
            for idx, cid in enumerate(local_chars):
                char_color_indices[cid] = idx
    except Exception as e:
        print(f"  ⚠️ Error setting up global character color map: {e}")
    
    # Helper to check if parent is under standing set
    def is_under_standing_set(o):
        curr = o.parent
        while curr:
            if curr.name.startswith("SET_"):
                return True
            curr = curr.parent
        return False

    # Actors
    for slot_id, actor_data in binding["slots"].items():
        if not slot_id.startswith("ACTOR_"): continue
        
        char_id = actor_data["character_id"]
        placeholders = []
        for obj in bpy.data.objects:
            is_match = False
            if obj.name == slot_id:
                is_match = True
            elif obj.name.startswith(slot_id + "__"):
                is_match = True
            elif obj.name.startswith(slot_id + "."):
                if not is_preposed_set:
                    is_match = True
            
            if is_match:
                if is_under_standing_set(obj) and not is_preposed_set:
                    continue
                placeholders.append(obj)

        if not placeholders:
            try:
                from archetype_helpers import append_asset
                props_lib = os.path.join(os.path.dirname(os.path.abspath(__file__)), "props_library.blend")
                dynamic_obj = append_asset(props_lib, "character_standing", char_id, (0, 0, 0))
                if dynamic_obj:
                    placeholders.append(dynamic_obj)
                    print(f"  👤 [dynamic-actor-spawn] Dynamically spawned mannequin placeholder object '{char_id}' (slot: {slot_id})")
            except Exception as e:
                print(f"  ⚠️ [dynamic-actor-spawn] Failed to dynamically spawn mannequin for {char_id}: {e}")

        for placeholder in placeholders:
            # Remove Blender duplicate suffix (e.g. .001) from placeholder name to get the true suffix
            orig_name = placeholder.name
            if "." in orig_name:
                parts = orig_name.rsplit(".", 1)
                if len(parts) == 2 and parts[1].isdigit():
                    orig_name = parts[0]
            
            suffix = orig_name[len(slot_id):]
            new_name = char_id + suffix
            
            existing = bpy.data.objects.get(new_name)
            if existing and existing != placeholder:
                existing.name = new_name + "_old"
                
            placeholder.name = new_name
            placeholder["character_id"] = char_id
            placeholder["actor_role"]   = slot_id
            placeholder["bible_path"]   = actor_data.get("bible_path", "")
            print(f"  👤 Bound {placeholder.name} -> {char_id} (slot: {slot_id})")
            
            # Retrieve global character index if available to maintain consistent identity color
            slot_index = char_color_indices.get(char_id)
            if slot_index is None:
                # Extract slot index for deterministic identity coloring fallback
                KNOWN_SLOTS = [
                    "ACTOR_A", "ACTOR_B", "ACTOR_C", "ACTOR_D", "ACTOR_E", "ACTOR_F", "ACTOR_G", "ACTOR_H",
                    "ACTOR_JUDGE", "ACTOR_WITNESS", "ACTOR_LAWYER", "ACTOR_OPPOSING_COUNSEL", "ACTOR_DEFENDANT",
                    "ACTOR_LECTERN", "ACTOR_CLERK", "ACTOR_BAILIFF"
                ]
                
                base_slot_id = slot_id.split("__")[0]
                if base_slot_id in KNOWN_SLOTS:
                    slot_index = KNOWN_SLOTS.index(base_slot_id)
                else:
                    suffix_part = base_slot_id[6:] if len(base_slot_id) > 6 else ""
                    if suffix_part.isdigit():
                        slot_index = int(suffix_part)
                    elif len(suffix_part) == 1 and 'A' <= suffix_part <= 'Z':
                        slot_index = ord(suffix_part) - ord('A')
                    else:
                        slot_index = sum(ord(c) for c in base_slot_id)

            # Apply deterministic styling and viewport colors to all bound cast variants
            mannequin_color = ""
            try:
                from archetype_helpers import apply_viewport_materials
                char_rng = random.Random(char_id)
                res = apply_viewport_materials(placeholder, char_rng, slot_index=slot_index)
                if res and isinstance(res, tuple):
                    mannequin_color = res[0]
            except Exception as e:
                print(f"  ⚠️ Failed to style hero actor {placeholder.name}: {e}")
            placeholder["mannequin_color"] = mannequin_color
            
        slot_to_obj_name[slot_id] = char_id
        slot_to_character[slot_id] = char_id
            
    def _find_prop_placeholder_in_set(set_root_obj, slot_id, asset_id, description_override=""):
        """Finds an empty marker or object in the set hierarchy matching a prop asset_id, slot_id, or description.
        Checks snap_name, object name, and custom property aliases."""
        if not asset_id:
            return None

        asset_lower = asset_id.lower().replace("_", "")
        keywords = [w.lower() for w in re.split(r'[_.\s]+', asset_id) if len(w) > 1]
        if description_override:
            desc_words = [w.lower() for w in re.split(r'[_.\s]+', description_override) if len(w) > 2]
            keywords.extend(desc_words[:5])

        best_match = None
        best_score = 0

        # Search set objects first, then all scene objects
        search_scope = list(set_root_obj.children_recursive) if set_root_obj else list(bpy.data.objects)

        for obj in search_scope:
            if obj.type in ['CAMERA', 'LIGHT']:
                continue
            if obj.name.startswith("PROP_"):
                continue

            # Extract identifiers
            snap_name = str(obj.get("snap_name", "")).strip().lower()
            obj_name = obj.name.strip().lower()
            aliases_str = str(obj.get("aliases", "")).strip().lower()

            # 1. Direct snap_name or name match (score 100)
            if snap_name and (snap_name == asset_id.lower() or snap_name.replace("_", "") == asset_lower):
                return obj
            if obj_name == asset_id.lower() or obj_name.replace("_", "") == asset_lower:
                return obj

            # 2. Check aliases list (score 90)
            if aliases_str:
                alias_list = [a.strip() for a in aliases_str.split(",") if a.strip()]
                if any(a == asset_id.lower() or a.replace(" ", "_") == asset_id.lower() or asset_id.lower() in a for a in alias_list):
                    return obj

            # 3. Fuzzy keyword scoring
            target_words = set(keywords)
            obj_words = set(re.split(r'[_.\s]+', snap_name + " " + obj_name + " " + aliases_str))
            overlap = len(target_words & obj_words)
            if overlap > best_score:
                best_score = overlap
                best_match = obj

        return best_match if best_score > 0 else None


    set_root_obj = None
    if standing_set_id:
        set_root_obj = bpy.data.objects.get(f"SET_{standing_set_id}")

    # Hero Props
    for slot_id, prop_data in binding["slots"].items():
        if slot_id.startswith("ACTOR__"): continue # typo fix
        if not slot_id.startswith("HERO_"): continue # more specific
        
        # Backward compatibility: old bindings use "HERO_PROP" (no suffix).
        # Remap to "HERO_PROP_1" for the Blender placeholder lookup.
        blender_slot = slot_id
        if slot_id == "HERO_PROP":
            blender_slot = "HERO_PROP_1"

        asset_id = prop_data.get("asset")
        if standing_set_id == "warehouse" and slot_id.startswith("HERO_PROP") and asset_id == "wooden_crate":
            print(f"  📦 Skipping {slot_id} spawning because warehouse set already has the open crate at the action zone.")
            placeholder = bpy.data.objects.get(blender_slot)
            if placeholder:
                placeholder.hide_render = True
                placeholder.hide_viewport = True
                for child in placeholder.children_recursive:
                    child.hide_render = True
                    child.hide_viewport = True
            continue

        placeholder = bpy.data.objects.get(blender_slot)
        if not placeholder and asset_id:
            placeholder = _find_prop_placeholder_in_set(set_root_obj, slot_id, asset_id, prop_data.get("description_override", ""))
            if placeholder:
                print(f"  📌 Found set empty marker '{placeholder.name}' for prop {slot_id} ({asset_id})")

        spawned = None
        
        if placeholder and asset_id and lib:
            yaw = float(placeholder.get("facing_deg", math.degrees(placeholder.rotation_euler.z)))
            spawned = lib.spawn(asset_id, f"PROP_{blender_slot}", placeholder.matrix_world.translation.copy(), yaw, prop_prompt=prop_data.get("description_override", ""))
            if spawned:
                if _trail_writer and (spawned.get("is_proxy") or (spawned.get("original_asset_id") == asset_id and asset_id not in lib.available)):
                    _trail_writer.record(
                        run_id=run_id,
                        phase="block",
                        decision_type="fallback",
                        subject={"scene": int(scene_id.replace("scene_", "")) if "scene_" in scene_id else 0},
                        chosen="crate_proxy",
                        alternatives=[{"id": asset_id, "rejected_because": "missing_asset"}],
                        rule="prop_fallback_proxy"
                    )
                spawned.parent = placeholder.parent
                
                # Special case: place clipboard on top of the warehouse crate if it's floating in the warehouse
                if standing_set_id == "warehouse" and asset_id == "clipboard":
                    crate_top = bpy.data.objects.get("warehouse__warehouse_crate_center_open_facade_T")
                    if crate_top:
                        bpy.context.view_layer.update()
                        world_pos = crate_top.matrix_world.translation.copy()
                        # Place it on top surface (crate height size/2 + a tiny offset)
                        world_pos.z += crate_top.dimensions.z / 2 + 0.005
                        if spawned.parent:
                            parent_inv = spawned.parent.matrix_world.inverted()
                            spawned.location = parent_inv @ world_pos
                            # Set local rotation to keep it flat in world space
                            parent_rot_inv = spawned.parent.matrix_world.to_euler()
                            parent_rot_inv.invert()
                            spawned.rotation_euler = parent_rot_inv
                        else:
                            spawned.location = world_pos
                            spawned.rotation_euler = (0, 0, 0)
                        print(f"  📌 Positioned clipboard on crate top facade in world space: {world_pos}")

                placeholder.hide_render = True
                placeholder.hide_viewport = True
                for child in placeholder.children_recursive:
                    child.hide_render = True
                    child.hide_viewport = True
                slot_to_obj_name[slot_id] = spawned.name
                print(f"  📦 Bound {slot_id} -> {asset_id} ({spawned.name})")

        elif not placeholder and asset_id and lib:
            # Overflow slot!
            # Find reference placeholder to copy location/parent/rotation from
            ref_placeholder = None
            ref_idx = -1
            for i in range(10):
                p = bpy.data.objects.get(f"HERO_PROP_{i}")
                if p:
                    ref_placeholder = p
                    ref_idx = i
                    break
            if not ref_placeholder:
                ref_placeholder = bpy.data.objects.get("ACTOR_A") or bpy.data.objects.get("ACTOR_B")
            
            # Compute position
            if ref_placeholder:
                loc = ref_placeholder.location.copy()
                rot = ref_placeholder.rotation_euler.copy()
                parent = ref_placeholder.parent
                
                # If the reference is a hero prop, stagger the position laterally
                if ref_placeholder.name.startswith("HERO_PROP_"):
                    try:
                        current_idx = int(slot_id.replace("HERO_PROP_", ""))
                    except ValueError:
                        current_idx = 3
                    diff = current_idx - ref_idx
                    # Stagger along X by 0.15m per index difference
                    loc.x += 0.15 * diff
                    # Add a tiny Z offset to avoid Z-fighting or clipping
                    loc.z += 0.001
                else:
                    # If reference is an actor, place it in front of them (e.g., table height Z=0.75)
                    loc.x += 0.3
                    loc.z = 0.75
            else:
                # Absolute fallback: center of table height
                loc = Vector((0, 0, 0.75))
                rot = Euler((0, 0, 0))
                parent = None

            # Spawn the overflow prop proxy/asset
            spawned = lib.spawn(asset_id, f"PROP_{blender_slot}", loc, math.degrees(rot.z), prop_prompt=prop_data.get("description_override", ""))
            if spawned:
                if _trail_writer and (spawned.get("is_proxy") or (spawned.get("original_asset_id") == asset_id and asset_id not in lib.available)):
                    _trail_writer.record(
                        run_id=run_id,
                        phase="block",
                        decision_type="fallback",
                        subject={"scene": int(scene_id.replace("scene_", "")) if "scene_" in scene_id else 0},
                        chosen="crate_proxy",
                        alternatives=[{"id": asset_id, "rejected_because": "missing_asset"}],
                        rule="prop_fallback_proxy"
                    )
                if parent:
                    spawned.parent = parent
                slot_to_obj_name[slot_id] = spawned.name
                print(f"  📦 Bound overflow {slot_id} -> {asset_id} ({spawned.name}) at staggered local position: {loc}")

                # Dynamically create CAM_insert_hero_N for the overflow prop
                slot_num_str = slot_id.replace("HERO_PROP_", "")
                camera_name = f"CAM_insert_hero_{slot_num_str}"
                
                # Create camera if it doesn't already exist in the scene
                if not bpy.data.objects.get(camera_name):
                    cam_loc = spawned.location + Vector((0, -0.35, 0.35))
                    tgt_loc = spawned.location
                    cam_obj = make_camera(
                        name=camera_name,
                        location=cam_loc,
                        target=tgt_loc,
                        lens_mm=85,
                        shot_type="INSERT",
                        use_for=["object_focus", "reveal"],
                        is_world_space=True
                    )
                    if parent:
                        cam_obj.parent = parent
                        ft_obj = bpy.data.objects.get(f"{camera_name}_FT")
                        if ft_obj:
                            ft_obj.parent = parent
                        fp_obj = bpy.data.objects.get(f"{camera_name}_FP")
                        if fp_obj:
                            fp_obj.parent = parent
                    print(f"  📷 Dynamically created camera {camera_name} looking at {spawned.name}")

    # Hide unbound hero prop placeholders so their default assets don't render
    bound_hero_slots = {k for k in binding["slots"] if k.startswith("HERO_")}
    # Also account for backward-compat remapping
    if "HERO_PROP" in bound_hero_slots:
        bound_hero_slots.add("HERO_PROP_1")
    for obj in bpy.data.objects:
        if obj.name.startswith("HERO_PROP_") and obj.name not in bound_hero_slots:
            if f"PROP_{obj.name}" not in slot_to_obj_name.values():
                obj.hide_render = True
                obj.hide_viewport = True
                for child in obj.children_recursive:
                    child.hide_render = True
                    child.hide_viewport = True
                print(f"  🙈 Hidden unbound placeholder {obj.name}")

    # Hide unbound actor placeholders so their default assets don't render
    bound_actor_slots = {k for k in binding["slots"] if k.startswith("ACTOR_")}
    for obj in bpy.data.objects:
        if obj.name.startswith("ACTOR_"):
            base_slot = obj.name.split("__")[0]
            if base_slot not in bound_actor_slots:
                # Do NOT hide dynamic background extra placeholders like jurors or spectators
                if base_slot.startswith("ACTOR_JUROR_") or base_slot.startswith("ACTOR_SPECTATOR_"):
                    continue
                obj.hide_render = True
                obj.hide_viewport = True
                for child in obj.children_recursive:
                    child.hide_render = True
                    child.hide_viewport = True
                print(f"  🙈 Hidden unbound actor placeholder {obj.name}")

    # 6. Perturbation
    seed = binding.get("perturbation_seed", 0)
    random.seed(seed)
    
    print(f"  🎲 Applying perturbation (seed {seed})...")
    for obj in bpy.data.objects:
        if obj.type == 'CAMERA' and obj.name.startswith("CAM_"):
            # Scale perturbation by camera type — tight shots (CU/INSERT)
            # are very sensitive to position jitter, wide shots can tolerate more.
            name_lower = obj.name.lower()
            if '_cu_' in name_lower or '_insert' in name_lower:
                pos_jitter, lens_jitter = 0.03, 1.0
            elif '_mcu_' in name_lower:
                pos_jitter, lens_jitter = 0.06, 2.0
            else:
                pos_jitter, lens_jitter = 0.15, 5.0
            obj.location += Vector((
                random.uniform(-pos_jitter, pos_jitter),
                random.uniform(-pos_jitter, pos_jitter),
                random.uniform(-pos_jitter * 0.33, pos_jitter * 0.33),
            ))
            obj.data.lens += random.uniform(-lens_jitter, lens_jitter)
        if obj.type == 'LIGHT':
            obj.data.energy *= random.uniform(0.85, 1.15)
        if obj.name.startswith("PROP_HERO_"):
             obj.rotation_euler.z += math.radians(random.uniform(-30, 30))

    # 7. Material Assignment Pass
    # Character mannequins from the asset library ship without body materials
    # (only eye/mouth have materials). Apply a warm skin-tone so EEVEE renders
    # show clear character silhouettes against the environment.
    _ensure_scene_materials()

    try:
        from asset_materials import build_all_pbr_materials
        build_all_pbr_materials()
        print("  🎨 Built and updated PBR materials from asset_materials library")
    except Exception as e:
        print(f"  ⚠️ Failed to build PBR materials: {e}")

    # 7b. Background Anchor Rendering (after materials/textures are applied)
    # Render wall reference images from the standing set's anchor cameras.
    # DISABLED: bg_anchors output is no longer consumed downstream.
    # To re-enable, uncomment the block below.
    # if standing_set_meta and lib:
    #     set_root_name = f"SET_{standing_set_id}"
    #     set_root_obj = bpy.data.objects.get(set_root_name)
    #     if set_root_obj:
    #         bg_anchor_paths = _render_bg_anchors(set_root_obj, out_dir)

    # 8. Batch Rendering
    os.makedirs(out_dir, exist_ok=True)
    
    engine_type = render_engine.upper()
    if engine_type == 'CYCLES':
        bpy.context.scene.render.engine = 'CYCLES'
        cycles = bpy.context.scene.cycles
        cycles.samples = 128
        cycles.use_denoising = True
        if hasattr(cycles, 'denoiser'):
            cycles.denoiser = 'OPENIMAGEDENOISE'
        cycles.device = 'GPU'
        try:
            preferences = bpy.context.preferences
            addons = preferences.addons
            cycles_preferences = addons['cycles'].preferences
            cycles_preferences.compute_device_type = 'CUDA'
            for device in cycles_preferences.get_devices_for_type('CUDA'):
                device.use = True
            print("  ⚙️ Configured Cycles rendering on CUDA GPU")
        except Exception as e:
            print(f"  ⚠️ Could not configure GPU for Cycles: {e}")
    else:
        bpy.context.scene.render.engine = 'BLENDER_EEVEE'
        # EEVEE quality settings for colored/shaded renders
        eevee = bpy.context.scene.eevee
        if hasattr(eevee, 'use_gtao'):
            eevee.use_gtao = True                  # Ambient Occlusion
        if hasattr(eevee, 'gtao_distance'):
            eevee.gtao_distance = 0.3
        elif hasattr(eevee, 'ao_distance'):
            eevee.ao_distance = 0.3
        if hasattr(eevee, 'use_ssr'):
            eevee.use_ssr = True                   # Screen-Space Reflections
            if hasattr(eevee, 'use_ssr_refraction'):
                eevee.use_ssr_refraction = True
        if hasattr(eevee, 'use_bloom'):
            eevee.use_bloom = True
        if hasattr(eevee, 'use_volumetric_shadows'):
            eevee.use_volumetric_shadows = True
        print("  ⚙️ Configured enhanced EEVEE rendering")

    if video_type == "micro-drama":
        bpy.context.scene.render.resolution_x = 1080
        bpy.context.scene.render.resolution_y = 1920
    else:
        bpy.context.scene.render.resolution_x = 1920
        bpy.context.scene.render.resolution_y = 1080

    # Film: transparent background default (toggled in beauty/depth render pass)
    bpy.context.scene.render.film_transparent = True
    # Helper to fuzzy match override strings to Blender chair objects
    def find_chair_by_override(seated_on_str):
        if not seated_on_str:
            return None
        s = seated_on_str.lower()
        
        # Determine target archetype chair name first
        target_name = None
        if "prosecution_chair_arthur" in s:
            # Named prosecution chair for a character who has moved tables.
            # Use the second prosecution chair to avoid overlapping the
            # default OPPOSING_COUNSEL seat.
            target_name = "CHAIR_OPPOSING_COUNSEL_2"
        elif "pros_chair_1" in s or "prosecut" in s or "opposing_counsel" in s or ("pros" in s and "1" in s) or s == "pros_chair" or s == "pros":
            target_name = "CHAIR_OPPOSING_COUNSEL"
        elif "pros_chair_2" in s or ("pros" in s and "2" in s):
            target_name = "CHAIR_OPPOSING_COUNSEL_2"
        elif "def_chair_1" in s or "defense_lawyer" in s or "lawyer" in s or s == "def_chair" or s == "def":
            target_name = "CHAIR_LAWYER"
        elif "def_chair_2" in s or "defendant" in s:
            target_name = "CHAIR_DEFENDANT"
        elif "witness" in s:
            target_name = "CHAIR_WITNESS"
        elif "judge" in s:
            target_name = "CHAIR_JUDGE"
        elif "chair_a" in s or "chair_n" in s or "chair_north" in s:
            target_name = "CHAIR_A"
        elif "chair_b" in s or "chair_s" in s or "chair_south" in s:
            target_name = "CHAIR_B"
            
        if target_name:
            obj = bpy.data.objects.get(target_name)
            if obj:
                return obj
            # Archetype chair was deleted by compositing, map to standing set equivalent
            set_map = {
                "CHAIR_OPPOSING_COUNSEL": ["prosecution_chair_0_seat", "prosecution_chair_0"],
                "CHAIR_OPPOSING_COUNSEL_2": ["prosecution_chair_1_seat", "prosecution_chair_1"],
                "CHAIR_LAWYER": ["defense_chair_1_seat", "defense_chair_1"],
                "CHAIR_DEFENDANT": ["defense_chair_0_seat", "defense_chair_0"],
                "CHAIR_WITNESS": ["witness_chair_seat", "witness_chair"],
                "CHAIR_JUDGE": ["judge_chair_seat", "judge_chair"]
            }
            if target_name in set_map:
                for candidate in set_map[target_name]:
                    # Search for any object containing this name in the scene
                    for o in bpy.data.objects:
                        if candidate in o.name:
                            return o
                            
        # Generic fallback
        for obj in bpy.data.objects:
            if s in obj.name.lower():
                return obj
        return None

    # Helper to fuzzy match requested postures to available variants
    def normalize_posture(requested_posture, available_postures):
        if not requested_posture or not available_postures:
            return None
        req = requested_posture.lower().strip()
        avail = [p.lower() for p in available_postures]
        if req in avail:
            return available_postures[avail.index(req)]
        for a_raw in available_postures:
            a = a_raw.lower()
            if req in a or a in req:
                return a_raw
        import difflib
        matches = difflib.get_close_matches(req, list(available_postures), n=1, cutoff=0.3)
        if matches:
            return matches[0]
        return list(available_postures)[0]

    # Helper to resolve pacing/standing anchor coordinates
    def find_anchor_position(anchor_str, set_root=None):
        if not anchor_str:
            return None
        if set_root:
            zone_name = anchor_str.split(".")[-1]
            pos = _find_zone_position(set_root, zone_name)
            if pos is not None:
                return pos
        s = anchor_str.lower()
        if "well" in s or "pacing" in s:
            return Vector((0.0, 0.5, 0.0))
        elif "defense_table" in s or "def_table" in s:
            if set_root:
                pos = _find_zone_position(set_root, "defense_lawyer_zone")
                if pos is not None:
                    return pos
                pos = _find_zone_position(set_root, "defense_table_C")
                if pos is not None:
                    return pos
            return Vector((-1.5, 0.8, 0.0))
        elif "prosecution_table" in s or "pros_table" in s or "prosecutor_table" in s:
            if set_root:
                pos = _find_zone_position(set_root, "prosecution_table_zone")
                if pos is not None:
                    return pos
                pos = _find_zone_position(set_root, "prosecution_table_C")
                if pos is not None:
                    return pos
            return Vector((1.5, 0.8, 0.0))
        elif "witness_box" in s or "witness_stand" in s or "lectern" in s:
            if set_root and "courtroom_main" in set_root.name:
                lectern_pos = _find_zone_position(set_root, "lectern_zone")
                if lectern_pos is not None:
                    return lectern_pos
            return Vector((0.0, 2.20, 0.0))
        return None

    set_root_name = f"SET_{standing_set_id}" if standing_set_id else ""
    set_root_obj = bpy.data.objects.get(set_root_name) if set_root_name else None

    # Cache the initial (template) eye Z heights of all actors
    template_eye_z = {}
    for slot_id, char_id in slot_to_character.items():
        if char_id:
            # Check default posture in template slots
            default_posture = "standing"
            for act in template.get("slots", {}).get("actors", []):
                if act.get("id") == slot_id:
                    default_posture = act.get("posture", "standing")
                    break
            
            variants = template.get("posture_variants", {}).get(slot_id, {})
            if variants:
                variant_data = variants.get(default_posture, variants.get("standing", {}))
                base_name = variant_data.get("object_name", slot_id)
                suffix = base_name[len(slot_id):]
                obj_name = char_id + suffix
            else:
                obj_name = slot_to_obj_name.get(slot_id, char_id)
            
            actor_obj = bpy.data.objects.get(obj_name)
            if actor_obj:
                # Temporarily update view layer to get valid matrix_world
                bpy.context.view_layer.update()
                eye_world = None
                if snap_world:
                    eye_world = snap_world(actor_obj, "eye")
                if eye_world is not None:
                    template_eye_z[slot_id] = eye_world.z
                    print(f"  👁  Cached template eye Z for {slot_id} ({obj_name}): {eye_world.z:.2f}")

    for shot in binding["shots"]:
        shot_id = shot["shot_id"]
        if target_shot and shot_id != target_shot:
            continue

        # Output directory for the shot (aligned with Stylist)
        shot_dir = os.path.join(out_dir, "shots", shot_id)
        os.makedirs(shot_dir, exist_ok=True)

        # --- Render cache: skip unchanged shots ---
        shot_hash = _compute_shot_hash(
            shot, standing_set_id or "", _template_hash,
            render_engine, video_type
        )
        if not force_render and _check_render_cache(shot_dir, shot_hash):
            print(f"  ⏭️  Skipping {shot_id} (unchanged — hash {shot_hash})")
            continue

        active_postures = {}
        hidden_states = []
        transform_states = []
        beat_cameras = []
        is_beat_shot = "beat" in shot and shot["beat"]
        cam_obj = None
        cam_entry = None
        cam_name = ""

        # Make sure helper modules are in python path
        import sys
        import os as _os
        current_dir = _os.path.dirname(_os.path.abspath(__file__))
        if current_dir not in sys.path:
            sys.path.append(current_dir)
        archetypes_dir = _os.path.join(current_dir, "archetypes")
        if archetypes_dir not in sys.path:
            sys.path.append(archetypes_dir)

        # Define set_visibility helper early
        def set_visibility(obj, hide_cam, hide_shadow, states_list):
            # Save current state
            if not any(state["obj"] == obj for state in states_list):
                states_list.append({
                    "obj": obj,
                    "hide_render": obj.hide_render,
                    "hide_viewport": obj.hide_viewport,
                })

            # Apply new state (Eevee ignores visible_camera for actual hiding, so we must use hide_render)
            if hide_cam:
                obj.hide_render = True
                obj.hide_viewport = True
            else:
                obj.hide_render = False
                obj.hide_viewport = False

            # Recurse for children robustly
            for child in getattr(obj, "children_recursive", []):
                if not any(state["obj"] == child for state in states_list):
                    states_list.append({
                        "obj": child,
                        "hide_render": child.hide_render,
                        "hide_viewport": child.hide_viewport,
                    })
                if hide_cam:
                    child.hide_render = True
                    child.hide_viewport = True
                else:
                    child.hide_render = False
                    child.hide_viewport = False

        # Check if there is a manual human camera override for this shot
        has_override = bool(shot.get("is_manual_override") or shot.get("camera_override"))
        try:
            movie_dir = os.path.dirname(os.path.dirname(os.path.dirname(binding_path)))
            if not has_override:
                overrides_path = os.path.join(movie_dir, "governance", "camera_overrides.json")
                if os.path.exists(overrides_path):
                    with open(overrides_path, 'r') as f:
                        overrides_data = json.load(f)
                        overrides = overrides_data.get("overrides", [])
                        for over in overrides:
                            if over.get("scene_id") == scene_id and over.get("shot_id") == shot_id:
                                has_override = True
                                break
        except Exception:
            pass

        if has_override:
            predef_cam_name = shot.get("camera")
            if predef_cam_name:
                cam_obj = bpy.data.objects.get(predef_cam_name)
                if cam_obj:
                    cam_name = predef_cam_name
                    has_predefined_ws = True
                    cam_entry = next((c for c in template.get("cameras", []) if c["name"] == cam_name), None)
                    if not cam_entry and standing_set_meta:
                        cam_entry = next((c for c in standing_set_meta.get("promoted_cameras", []) if c["name"] == cam_name), None)
                    print(f"  🎬 [human-override] Loaded human overridden camera '{cam_name}' directly.")

        if is_beat_shot and "beats" in binding and binding["beats"]:
            try:
                from beat_resolver import resolve_beat, apply_beat, displace_background_extras
                resolved_actors = resolve_beat(shot, binding["beats"], set_root_obj, binding=binding, slot_to_obj_name=slot_to_obj_name, catalog_path=standing_set_catalog_path)
                if resolved_actors:
                    posture_variants_meta = template.get("posture_variants", {})
                    active_actor_objects = apply_beat(
                        resolved_actors,
                        posture_variants_meta,
                        slot_to_obj_name,
                        slot_to_character,
                        set_root_obj,
                        hidden_states,
                        transform_states,
                        set_visibility,
                        binding=binding,
                        is_preposed_set=is_preposed_set,
                        catalog_path=standing_set_catalog_path
                    )
                    displace_background_extras(resolved_actors, hidden_states, set_visibility)

                    # Populate active_postures
                    for act in resolved_actors:
                        slot_id = next((s for s, c in slot_to_character.items() if c == act.actor_id), act.actor_id)
                        active_postures[slot_id] = act.posture

                    # Generate dynamic camera coverage
                    beat_id = shot["beat"]
                    is_door_beat = False
                    for act in resolved_actors:
                        if act.zone:
                            zone_lower = act.zone.lower()
                            if any(w in zone_lower for w in ["door", "entry", "exit", "entrance"]):
                                is_door_beat = True
                                break

                    from archetype_helpers import set_skip_environment, is_environment_skipped
                    old_skip = is_environment_skipped()
                    set_skip_environment(False)
                    try:
                        if len(active_actor_objects) == 1:
                            actor_id = list(active_actor_objects.keys())[0]
                            actor_obj = active_actor_objects[actor_id]
                            from archetype_helpers import _make_actor_data
                            act_state = next((a for a in resolved_actors if a.actor_id == actor_id), None)
                            posture = act_state.posture if act_state else "standing"
                            zone = act_state.zone if act_state else ""
                            actor_data = _make_actor_data(actor_obj, posture)
                            actor_data["zone"] = zone

                            from _camera_kit import generate_coverage_for_solo
                            generate_coverage_for_solo(actor_data, prefix=f"{beat_id}_", cameras=beat_cameras)
                        elif len(active_actor_objects) >= 2:
                            # Sort active actor IDs by their slot_id to ensure ACTOR_A maps to actor_a_data and ACTOR_B to actor_b_data
                            actor_ids_with_slots = []
                            for act_id in active_actor_objects.keys():
                                slot_id = next((s for s, c in slot_to_character.items() if c == act_id), act_id)
                                actor_ids_with_slots.append((slot_id, act_id))
                            actor_ids_with_slots.sort()
                            actor_ids = [act_id for _, act_id in actor_ids_with_slots][:2]

                            from archetype_helpers import _make_actor_data
                            act_state_a = next((a for a in resolved_actors if a.actor_id == actor_ids[0]), None)
                            act_state_b = next((a for a in resolved_actors if a.actor_id == actor_ids[1]), None)
                            posture_a = act_state_a.posture if act_state_a else "standing"
                            posture_b = act_state_b.posture if act_state_b else "standing"
                            zone_a = act_state_a.zone if act_state_a else ""
                            zone_b = act_state_b.zone if act_state_b else ""
                            actor_a_data = _make_actor_data(active_actor_objects[actor_ids[0]], posture_a)
                            actor_a_data["zone"] = zone_a
                            actor_b_data = _make_actor_data(active_actor_objects[actor_ids[1]], posture_b)
                            actor_b_data["zone"] = zone_b

                            from _camera_kit import generate_coverage_for_pair
                            generate_coverage_for_pair(actor_a_data, actor_b_data, prefix=f"{beat_id}_", cameras=beat_cameras)
                    finally:
                        set_skip_environment(old_skip)

                    # Bypass beat camera matching if template camera is specifically named and is establishing/wide (e.g. CAM_master_corner) OR is an insert camera OR is a custom template signature camera
                    has_predefined_ws = False
                    if cam_obj:
                        has_predefined_ws = True
                        print(f"  🎬 Camera already resolved to '{cam_obj.name}' (override or pre-selected). Bypassing matching.")
                    predef_cam_name = shot.get("camera")
                    if not cam_obj and predef_cam_name:
                        cand_cam = bpy.data.objects.get(predef_cam_name)
                        if cand_cam and has_override:
                            cam_obj = cand_cam
                            cam_name = predef_cam_name
                            has_predefined_ws = True
                            print(f"  🎬 [human-override] Resolved dynamic beat camera '{predef_cam_name}' directly after coverage generation.")
                        else:
                            predef_cam_entry = next((c for c in template.get("cameras", []) if c["name"] == predef_cam_name), None)
                            if not predef_cam_entry and standing_set_meta:
                                predef_cam_entry = next((c for c in standing_set_meta.get("promoted_cameras", []) if c["name"] == predef_cam_name), None)
                            if predef_cam_entry:
                                is_ws = predef_cam_entry.get("type") in ["WS", "EWS", "WIDE"]
                                is_insert = predef_cam_name.lower().startswith("cam_insert") or "insert" in [t.lower() for t in predef_cam_entry.get("use_for", [])]
                                # A signature/custom template camera is one that doesn't have a standard dynamic equivalent
                                is_standard_dynamic = any(w in predef_cam_name.lower() for w in ["mcu", "cu", "ots", "behind", "profile"])
                                is_custom = not is_standard_dynamic
                                is_standing_set_cam = "master" in predef_cam_name.lower() or \
                                                      (standing_set_meta and any(c["name"] == predef_cam_name for c in standing_set_meta.get("promoted_cameras", [])))
                                
                                if is_standing_set_cam:
                                    has_predefined_ws = True
                                    print(f"  🎬 Using predefined standing-set master camera '{predef_cam_name}' directly.")
                                elif is_door_beat:
                                    if is_insert:
                                        has_predefined_ws = True
                                        print(f"  🎬 Using predefined template insert camera '{predef_cam_name}' directly on door beat.")
                                else:
                                    if is_ws or is_insert or is_custom:
                                        # If any active actor has moved away from their default zone assigned in binding,
                                        # we must disable the predefined camera bypass to allow dynamic camera matching.
                                        # Exception: Fixed standing-set master cameras are not relative to actors and should not be bypassed.
                                        has_moved_from_default_zones = False
                                        if not is_standing_set_cam:
                                            if binding.get("zone_assignments") and resolved_actors:
                                                for act in resolved_actors:
                                                    slot_id = next((s for s, c in slot_to_character.items() if c == act.actor_id), act.actor_id)
                                                    default_zone = binding["zone_assignments"].get(slot_id)
                                                    if default_zone and act.zone and act.zone != default_zone:
                                                        has_moved_from_default_zones = True
                                                        break
                                        if has_moved_from_default_zones:
                                            print(f"  🎬 Actor has moved from default zone, disabling predefined camera bypass for '{predef_cam_name}' to match dynamically.")
                                        else:
                                            has_predefined_ws = True
                                            print(f"  🎬 Using predefined template/standing-set camera '{predef_cam_name}' directly to avoid culling/dynamic changes or for custom/signature angle.")


                    if beat_cameras and not has_predefined_ws:
                        from camera_matcher import match_camera
                        
                        # Build active zone assignments for this beat to help camera matcher resolve subjects
                        active_zone_assignments = {}
                        if binding.get("zone_assignments"):
                            active_zone_assignments.update(binding["zone_assignments"])
                        for act in resolved_actors:
                            slot_id = next((s for s, c in slot_to_character.items() if c == act.actor_id), act.actor_id)
                            if act.zone:
                                active_zone_assignments[slot_id] = act.zone
                                
                        shot_intent = {
                            "shot_type": shot.get("shot_type", "MCU"),
                            "subject": shot.get("subject"),
                            "angle": shot.get("angle"),
                            "height": shot.get("height"),
                            "has_dialogue": bool(shot.get("dialogue") and shot["dialogue"].get("text")),
                            "is_door_beat": is_door_beat,
                            "zone_assignments": active_zone_assignments,
                            "speaker": shot.get("dialogue", {}).get("speaker_id") if shot.get("dialogue") else None
                        }
                        cam_entry = match_camera(shot_intent, beat_cameras, slot_to_character)
                        if cam_entry:
                            cam_name = cam_entry["name"]
                            if _trail_writer:
                                _trail_writer.record(
                                    run_id=run_id,
                                    phase="block",
                                    decision_type="camera_selection",
                                    subject={"scene": int(scene_id.replace("scene_", "")) if "scene_" in scene_id else 0, "shot": shot_id},
                                    chosen=cam_name,
                                    rule="beat_camera_match"
                                )
                            cam_obj = bpy.data.objects.get(cam_name)
            except Exception as e:
                print(f"  ❌ Error applying beat: {e}")
                import traceback
                traceback.print_exc()

        if not cam_obj:
            # --- Director-driven dynamic camera path (non-beat shots) ---
            # When the director specifies shot_type/angle/height, generate
            # dynamic cameras from actor positions (same as beat path) and
            # use camera_matcher to pick the best one. This avoids being
            # limited to the fixed template camera pool.
            intent_type = shot.get("shot_type")
            intent_subject = shot.get("subject")
            intent_angle = shot.get("angle")
            intent_height = shot.get("height")

            if intent_type and not is_beat_shot:
                # Skip dynamic cameras for wide/establishing shots when a
                # template camera exists. Template cameras are hand-placed
                # with standing set layout awareness (avoiding gondolas,
                # shelves, etc.). Dynamic cameras are geometry-only and
                # can end up behind obstacles. Only tighter shots (MCU,
                # CU, OTS, MS, INSERT) benefit from director-driven
                # dynamic placement where angle precision matters.
                wide_types = {"ws", "ews", "mws"}
                has_template_cam = bool(shot.get("camera") and
                    bpy.data.objects.get(shot.get("camera")))
                skip_dynamic = (intent_type.lower() in wide_types and
                                has_template_cam)

                if skip_dynamic:
                    print(f"  ℹ️ [director-cam] Skipping dynamic camera for {shot_id} "
                          f"(wide shot '{intent_type}' — using template camera)")
                else:
                    try:
                        from archetype_helpers import _make_actor_data
                        from _camera_kit import generate_coverage_for_pair, generate_coverage_for_solo
                        from camera_matcher import match_camera

                        director_cameras = []
                        active_actor_data = {}

                        for s_id, char_id in slot_to_character.items():
                            obj_name = slot_to_obj_name.get(s_id, char_id)
                            obj = bpy.data.objects.get(obj_name)
                            if obj and not obj.hide_render:
                                posture = active_postures.get(s_id, "standing")
                                active_actor_data[char_id] = _make_actor_data(obj, posture)

                        from archetype_helpers import set_skip_environment, is_environment_skipped
                        old_skip = is_environment_skipped()
                        set_skip_environment(False)
                        try:
                            if len(active_actor_data) >= 2:
                                ids_sorted = sorted(active_actor_data.keys())[:2]
                                generate_coverage_for_pair(
                                    active_actor_data[ids_sorted[0]],
                                    active_actor_data[ids_sorted[1]],
                                    prefix="dyn_", cameras=director_cameras
                                )
                            elif len(active_actor_data) == 1:
                                generate_coverage_for_solo(
                                    list(active_actor_data.values())[0],
                                    prefix="dyn_", cameras=director_cameras
                                )
                        finally:
                            set_skip_environment(old_skip)

                        if director_cameras:
                            shot_intent = {
                                "shot_type": intent_type,
                                "subject": intent_subject,
                                "angle": intent_angle,
                                "height": intent_height,
                                "has_dialogue": bool(shot.get("dialogue") and shot["dialogue"].get("text")),
                                "zone_assignments": binding.get("zone_assignments"),
                                "speaker": shot.get("dialogue", {}).get("speaker_id") if shot.get("dialogue") else None
                            }
                            best = match_camera(shot_intent, director_cameras, slot_to_character)
                            if best:
                                cam_obj = bpy.data.objects.get(best["name"])
                                cam_entry = best
                                cam_name = best["name"]
                                if _trail_writer:
                                    _trail_writer.record(
                                        run_id=run_id,
                                        phase="block",
                                        decision_type="camera_selection",
                                        subject={"scene": int(scene_id.replace("scene_", "")) if "scene_" in scene_id else 0, "shot": shot_id},
                                        chosen=cam_name,
                                        rule="director_camera_match"
                                    )
                                print(f"  🎯 [director-cam] Dynamic camera '{cam_name}' for {shot_id} "
                                      f"(intent: {intent_type} {intent_angle or ''} {intent_height or ''})")
                    except Exception as e:
                        print(f"  ⚠️ [director-cam] Dynamic camera generation failed for {shot_id}: {e}")
                        import traceback
                        traceback.print_exc()

        if not cam_obj:
            cam_name = shot.get("camera")
            if not cam_name:
                print(f"  ⚠️ Shot {shot_id} has no camera or beat. Skipping.")
                continue
            cam_obj = bpy.data.objects.get(cam_name)
            if not cam_obj:
                print(f"  ⚠️ Camera {cam_name} not found in template. Skipping shot {shot_id}.")
                continue
            cam_entry = next((c for c in template["cameras"] if c["name"] == cam_name), None)
            if not cam_entry and standing_set_meta:
                cam_entry = next((c for c in standing_set_meta.get("promoted_cameras", []) if c["name"] == cam_name), None)

        bpy.context.scene.camera = cam_obj

        # ----- Apply Per-Shot Blocking & Posture Overrides -----
        witness_obj_name = slot_to_obj_name.get("ACTOR_WITNESS", "ACTOR_WITNESS")
        witness_obj = bpy.data.objects.get(witness_obj_name)
        shot_blocking = shot.get("shot_blocking", [])
        if not shot_blocking and is_beat_shot and 'resolved_actors' in locals() and resolved_actors:
            # Resolve hidden slots for the camera
            hidden_slot_ids = set()
            if cam_entry:
                for hs in cam_entry.get("hide", []):
                    key = hs.split(":")[0]
                    hidden_slot_ids.add(key)
                    if slot_to_character:
                        if key in slot_to_character.values():
                            slot_id = next((s for s, c in slot_to_character.items() if c == key), None)
                            if slot_id:
                                hidden_slot_ids.add(slot_id)
                        elif key in slot_to_character:
                            char_name = slot_to_character[key]
                            if char_name:
                                hidden_slot_ids.add(char_name)
            
            shot_blocking = []
            for act in resolved_actors:
                slot_id = next((s for s, c in slot_to_character.items() if c == act.actor_id), act.actor_id)
                is_hidden = (slot_id in hidden_slot_ids) or (act.actor_id in hidden_slot_ids)
                
                face_slot = None
                if act.face:
                    face_slot = next((s for s, c in slot_to_character.items() if c == act.face), act.face)
                
                shot_blocking.append({
                    "id": slot_id,
                    "posture": act.posture,
                    "anchor": act.zone,
                    "seated_on": None,
                    "table": None,
                    "face": face_slot,
                    "gaze": None,
                    "visible": not is_hidden
                })
            shot["shot_blocking"] = shot_blocking

        posture_variants_meta = template.get("posture_variants", {})
        
        # Resolve active lawyer slot for this shot
        active_lawyer_slot = None
        
        is_courtroom = False
        if standing_set_id == "courtroom_main" or (set_root_obj and "courtroom_main" in set_root_obj.name):
            is_courtroom = True
            
        def normalize_name(n):
            if not n: return ""
            for title in ["DR.", "DR", "JUDGE", "MR.", "MR", "MRS.", "MRS", "MS.", "MS"]:
                if n.upper().startswith(title + " "):
                    n = n[len(title)+1:]
            return "".join(c for c in n.upper() if c.isalnum())
            
        if is_courtroom and not is_beat_shot:
            # Let's find the current shot index in the binding shots list
            binding_shots = binding.get("shots", [])
            current_shot_idx = -1
            for idx, s in enumerate(binding_shots):
                if s.get("shot_id") == shot.get("shot_id"):
                    current_shot_idx = idx
                    break
            
            # Let's find the character names bound to ACTOR_LAWYER and ACTOR_OPPOSING_COUNSEL
            lawyer_char = slot_to_character.get("ACTOR_LAWYER", "")
            opp_char = slot_to_character.get("ACTOR_OPPOSING_COUNSEL", "")
            
            norm_lawyer = normalize_name(lawyer_char)
            norm_opp = normalize_name(opp_char)
            
            # Scan backwards from current_shot_idx to find the most recent lawyer who spoke or was active
            if current_shot_idx != -1:
                for idx in range(current_shot_idx, -1, -1):
                    s = binding_shots[idx]
                    
                    # 1. Check dialogue speaker
                    speaker = s.get("dialogue", {}).get("speaker_id")
                    if not speaker:
                        # Fallback: check matching scene shot in template
                        scene_shot = next((x for x in template.get("shots", []) if x.get("shot_id") == s.get("shot_id")), None)
                        if scene_shot and scene_shot.get("dialogue"):
                            speaker = scene_shot.get("dialogue", {}).get("speaker_id")
                            
                    if speaker:
                        norm_spk = normalize_name(speaker)
                        if norm_lawyer and norm_spk == norm_lawyer:
                            active_lawyer_slot = "ACTOR_LAWYER"
                            break
                        elif norm_opp and norm_spk == norm_opp:
                            active_lawyer_slot = "ACTOR_OPPOSING_COUNSEL"
                            break
                            
                    # 2. Check camera name
                    cam = s.get("camera", "")
                    is_swapped = "PENDLETON" in lawyer_char.upper()
                    if cam in ["CAM_prosecutor_mcu", "CAM_prosecutor_cu", "CAM_prosecutor_desk_mcu", "CAM_prosecutor_desk_cu", "CAM_prosecutor_standing_mcu", "CAM_prosecutor_standing_cu"]:
                        active_lawyer_slot = "ACTOR_LAWYER" if is_swapped else "ACTOR_OPPOSING_COUNSEL"
                        break
                    elif cam in ["CAM_lawyer_single", "CAM_lawyer_cu", "CAM_defense_desk_mcu", "CAM_defense_desk_cu", "CAM_ots_lawyer_to_witness", "CAM_ots_witness_to_lawyer"]:
                        active_lawyer_slot = "ACTOR_OPPOSING_COUNSEL" if is_swapped else "ACTOR_LAWYER"
                        break
            
            # Determine dynamic staging overrides for courtroom
            courtroom_overrides = {}
            is_desk_cam = cam_name in ["CAM_defense_desk_mcu", "CAM_defense_desk_cu", "CAM_prosecutor_desk_mcu", "CAM_prosecutor_desk_cu"]
            
            if active_lawyer_slot:
                passive_lawyer_slot = "ACTOR_OPPOSING_COUNSEL" if active_lawyer_slot == "ACTOR_LAWYER" else "ACTOR_LAWYER"
                if is_desk_cam:
                    # Both seated at their desks
                    courtroom_overrides[active_lawyer_slot] = {"posture": "seated_at_table"}
                    courtroom_overrides[passive_lawyer_slot] = {"posture": "seated_at_table"}
                else:
                    # Active stands at the lectern, passive is seated
                    courtroom_overrides[active_lawyer_slot] = {"posture": "standing", "anchor": "lectern_zone"}
                    courtroom_overrides[passive_lawyer_slot] = {"posture": "seated_at_table"}
            else:
                # Default both to seated
                courtroom_overrides["ACTOR_LAWYER"] = {"posture": "seated_at_table"}
                courtroom_overrides["ACTOR_OPPOSING_COUNSEL"] = {"posture": "seated_at_table"}
        else:
            # Legacy Active Lawyer Slot Fallback for Non-Courtroom scenes
            if cam_name in ["CAM_ots_lawyer_to_witness", "CAM_ots_witness_to_lawyer", "CAM_lawyer_single", "CAM_lawyer_cu"]:
                speaker_id = shot.get("dialogue", {}).get("speaker_id")
                subject_id = shot.get("subject")
                anchor_id = shot.get("blocking_anchor")
                
                # Priority 1: Dialogue speaker
                if speaker_id:
                    norm_spk = normalize_name(speaker_id)
                    for slot_id in ["ACTOR_LAWYER", "ACTOR_OPPOSING_COUNSEL"]:
                        if normalize_name(slot_to_character.get(slot_id)) == norm_spk:
                            active_lawyer_slot = slot_id
                            break
                # Priority 2: Subject
                if not active_lawyer_slot and subject_id:
                    norm_subj = normalize_name(subject_id)
                    for slot_id in ["ACTOR_LAWYER", "ACTOR_OPPOSING_COUNSEL"]:
                        if normalize_name(slot_to_character.get(slot_id)) == norm_subj:
                            active_lawyer_slot = slot_id
                            break
                # Priority 3: Blocking anchor
                if not active_lawyer_slot and anchor_id:
                    norm_anch = normalize_name(anchor_id)
                    for slot_id in ["ACTOR_LAWYER", "ACTOR_OPPOSING_COUNSEL"]:
                        if normalize_name(slot_to_character.get(slot_id)) == norm_anch:
                            active_lawyer_slot = slot_id
                            break
                # Priority 4: Fallback
                if not active_lawyer_slot:
                    for slot_id in ["ACTOR_LAWYER", "ACTOR_OPPOSING_COUNSEL"]:
                        if slot_to_character.get(slot_id):
                            active_lawyer_slot = slot_id
                            break
                            
        for slot_id, actor_data in binding["slots"].items():
            if is_beat_shot: break
            if not slot_id.startswith("ACTOR_"): continue
            char_id = slot_to_character.get(slot_id)
            if not char_id: continue
            
            # Determine active posture and visibility for this actor in this shot
            override = next((o for o in shot_blocking if o.get("id") == slot_id), None)
            
            # Derive the default posture from the posture_variants metadata.
            # The binding slots don't carry a "posture" field, so we must
            # inspect the variant whose object_name matches the base slot_id
            # (no "__" suffix) — that is the non-hidden initial variant.
            variants_for_default = posture_variants_meta.get(slot_id, {})
            default_posture = actor_data.get("posture")
            if not default_posture and variants_for_default:
                for p_name, p_data in variants_for_default.items():
                    if p_data.get("object_name") == slot_id:
                        default_posture = p_name
                        break
            if not default_posture:
                # Look up default posture in the template's actors list
                template_actors = template.get("slots", {}).get("actors", [])
                template_actor = next((a for a in template_actors if a.get("id") == slot_id), None)
                if template_actor:
                    default_posture = template_actor.get("posture")
            if not default_posture:
                default_posture = "standing"
            active_posture = default_posture
            actor_visible = True
            
            # Apply dynamic courtroom overrides if no explicit overrides exist in shot_blocking
            if is_courtroom and slot_id in ["ACTOR_LAWYER", "ACTOR_OPPOSING_COUNSEL"]:
                c_override = courtroom_overrides.get(slot_id, {})
                if not override:
                    override = {"id": slot_id}
                    shot_blocking.append(override)
                
                # Apply defaults from courtroom_overrides if they are not explicitly set in the override
                if "posture" not in override:
                    override["posture"] = c_override.get("posture")
                if override.get("posture") == "standing" and "anchor" not in override:
                    override["anchor"] = c_override.get("anchor")
            elif slot_id == active_lawyer_slot:
                # Force standing posture for active lawyer in questioner cameras for non-courtroom scenes
                active_posture = "standing"
                if not override:
                    override = {"id": slot_id, "posture": "standing"}
                    shot_blocking.append(override)
            
            if override:
                if "posture" in override and override["posture"]:
                    active_posture = override["posture"]
                if "visible" in override:
                    actor_visible = override["visible"]
            
            variants = posture_variants_meta.get(slot_id, {})
            matched_posture = active_posture
            if variants:
                matched_posture = normalize_posture(active_posture, list(variants.keys()))
                if matched_posture and matched_posture != active_posture:
                    print(f"  👤 [posture-normalization] Mapped requested posture '{active_posture}' to template variant '{matched_posture}' for {slot_id}")
            
            active_postures[slot_id] = matched_posture or active_posture
            
            if variants:
                for posture_name, variant_data in variants.items():
                    base_name = variant_data.get("object_name", slot_id)
                    suffix = base_name[len(slot_id):]
                    obj_name = char_id + suffix
                    obj = bpy.data.objects.get(obj_name)
                    
                    if obj:
                        is_active = (posture_name == matched_posture) and actor_visible
                        hide_cam = not is_active
                        
                        set_visibility(obj, hide_cam, hide_cam, hidden_states)
                        
                        if is_active:
                            slot_to_obj_name[slot_id] = obj_name
                            obj["posture"] = posture_name  # Stamp active posture on the object custom property
                            print(f"  🎬 [shot-blocking] Activated posture '{posture_name}' for {char_id} ({obj_name})")
                            
                            # Apply physical staging / repositioning overrides
                            if override:
                                # Seated posture repositioning
                                if matched_posture in ["seated", "seated_at_table"]:
                                    seated_on = override.get("seated_on")
                                    chair_obj = find_chair_by_override(seated_on)
                                    if not chair_obj:
                                        if slot_id == "ACTOR_LAWYER":
                                            chair_obj = bpy.data.objects.get("CHAIR_LAWYER")
                                        elif slot_id == "ACTOR_OPPOSING_COUNSEL":
                                            chair_obj = bpy.data.objects.get("CHAIR_OPPOSING_COUNSEL")
                                        elif slot_id == "ACTOR_DEFENDANT":
                                            chair_obj = bpy.data.objects.get("CHAIR_DEFENDANT")
                                    if chair_obj:
                                        seat_world_pos = None
                                        if snap_world:
                                            seat_world_pos = snap_world(chair_obj, "seat")
                                        if seat_world_pos is None:
                                            seat_world_pos = chair_obj.matrix_world.translation.copy()
                                            if "_seat" not in chair_obj.name.lower():
                                                seat_world_pos.z += 0.40
                                        if place_seated_on_furniture:
                                            transform_states.append({
                                                "obj": obj,
                                                "location": obj.location.copy(),
                                                "rotation_euler": obj.rotation_euler.copy()
                                            })
                                            place_seated_on_furniture(obj, seat_world_pos)
                                            target_xy = (0.0, 4.0)
                                            if yaw_to_face:
                                                yaw_deg = yaw_to_face((obj.location.x, obj.location.y), target_xy)
                                                obj.rotation_euler = (0, 0, math.radians(yaw_deg))
                                # Standing posture repositioning
                                elif active_posture == "standing":
                                    anchor = override.get("anchor")
                                    pos = find_anchor_position(anchor, set_root_obj)
                                    if pos is None and slot_id in ["ACTOR_LAWYER", "ACTOR_OPPOSING_COUNSEL"]:
                                        if set_root_obj and "courtroom_main" in set_root_obj.name:
                                            pos = _find_zone_position(set_root_obj, "lectern_zone")
                                            if pos is None:
                                                pos = Vector((0.0, 2.20, 0.0))
                                    if pos is not None:
                                        transform_states.append({
                                            "obj": obj,
                                            "location": obj.location.copy(),
                                            "rotation_euler": obj.rotation_euler.copy()
                                        })
                                        # Set world position directly to handle parents correctly
                                        bpy.context.view_layer.update()
                                        # If the posture is standing, ensure they stand on the floor (Z=0.0)
                                        # to prevent them from floating in the air at seat height.
                                        pos_floor = pos.copy()
                                        pos_floor.z = 0.0
                                        obj.matrix_world.translation = pos_floor
                                        bpy.context.view_layer.update()
                                        
                                        target_xy = (-2.5, 2.2)
                                        if witness_obj:
                                            target_xy = (witness_obj.matrix_world.translation.x, witness_obj.matrix_world.translation.y)
                                        if yaw_to_face:
                                            # Use the floor position 'pos_floor' for yaw calculation
                                            yaw_deg = yaw_to_face((pos_floor.x, pos_floor.y), target_xy)
                                            obj.rotation_euler = (0, 0, math.radians(yaw_deg))
            else:
                obj_name = slot_to_obj_name.get(slot_id, char_id)
                obj = bpy.data.objects.get(obj_name)
                if obj:
                    hide_cam = not actor_visible
                    set_visibility(obj, hide_cam, hide_cam, hidden_states)
                    if not actor_visible:
                        print(f"  👻 [shot-blocking] Hid {char_id} from this shot")
                    elif override:
                        if active_posture in ["seated", "seated_at_table"]:
                            seated_on = override.get("seated_on")
                            chair_obj = find_chair_by_override(seated_on)
                            if chair_obj:
                                seat_world_pos = None
                                if snap_world:
                                    seat_world_pos = snap_world(chair_obj, "seat")
                                if seat_world_pos is None:
                                    seat_world_pos = chair_obj.matrix_world.translation.copy()
                                    if "_seat" not in chair_obj.name.lower():
                                        seat_world_pos.z += 0.40
                                if place_seated_on_furniture:
                                    transform_states.append({
                                        "obj": obj,
                                        "location": obj.location.copy(),
                                        "rotation_euler": obj.rotation_euler.copy()
                                    })
                                    place_seated_on_furniture(obj, seat_world_pos)
                                    target_xy = (0.0, 4.0)
                                    if yaw_to_face:
                                        yaw_deg = yaw_to_face((obj.location.x, obj.location.y), target_xy)
                                        obj.rotation_euler = (0, 0, math.radians(yaw_deg))

        # Ensure world transforms are current before evaluating dynamic camera tracking
        bpy.context.view_layer.update()

        # ----- Dynamic Camera Height and Target Alignment -----
        if cam_obj:
            # Resolve target slot from camera name or properties
            target_slot = None
            cam_name_lower = cam_name.lower()
            if "_b_over_a" in cam_name_lower or "_cu_b" in cam_name_lower or "_mcu_b" in cam_name_lower or "_single_b" in cam_name_lower or "_b_clean" in cam_name_lower or "_b_dirty" in cam_name_lower:
                target_slot = "ACTOR_B"
            elif "_a_over_b" in cam_name_lower or "_cu_a" in cam_name_lower or "_mcu_a" in cam_name_lower or "_single_a" in cam_name_lower or "_a_clean" in cam_name_lower or "_a_dirty" in cam_name_lower:
                target_slot = "ACTOR_A"
            elif isinstance(cam_obj.get("target"), str) and cam_obj.get("target") in ["ACTOR_A", "ACTOR_B", "ACTOR_1", "ACTOR_2"]:
                target_slot = cam_obj.get("target")
            
            if target_slot:
                target_char_id = slot_to_character.get(target_slot)
                if target_char_id:
                    # Find the active character object in the scene
                    active_posture = active_postures.get(target_slot, "standing")
                    variants = posture_variants_meta.get(target_slot, {})
                    if variants:
                        variant_data = variants.get(active_posture, variants.get("standing", {}))
                        base_name = variant_data.get("object_name", target_slot)
                        suffix = base_name[len(target_slot):]
                        obj_name = target_char_id + suffix
                    else:
                        obj_name = slot_to_obj_name.get(target_slot, target_char_id)
                    
                    target_actor_obj = bpy.data.objects.get(obj_name)
                    if target_actor_obj:
                        # Resolve eye position in world space
                        eye_world = None
                        if snap_world:
                            eye_world = snap_world(target_actor_obj, "eye")
                        if eye_world is None:
                            is_seated = "__standing" not in target_actor_obj.name and "standing" not in active_posture
                            is_lying = "lying" in active_posture
                            if is_lying:
                                eye_world = target_actor_obj.matrix_world.translation.copy() + Vector((0, 0, 0.10))
                            else:
                                eye_world = target_actor_obj.matrix_world.translation.copy() + Vector((0, 0, 1.10 if is_seated else 1.65))
                        
                        # Resolve the template Z height of the target actor
                        baseline_z = template_eye_z.get(target_slot)
                        if baseline_z is not None:
                            # Calculate the Z shift between actual eye height and template eye height
                            z_shift = eye_world.z - baseline_z
                            
                            # Record transform state for restore
                            transform_states.append({
                                "obj": cam_obj,
                                "location": cam_obj.location.copy(),
                                "rotation_euler": cam_obj.rotation_euler.copy()
                            })
                            
                            # Shift camera Z location by the same amount as target Z shift
                            cam_obj.location.z += z_shift
                            
                            # Re-align camera rotation to look at the target eye position
                            direction = eye_world - cam_obj.location
                            if direction.length > 1e-6:
                                cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
                            print(f"  🎥 [camera-align] Dynamically aligned {cam_obj.name} Z to {cam_obj.location.z:.2f} to look at {obj_name} eye at {list(eye_world)}")

        exempt_slots = set()
        if cam_entry:
            # Prevent hiding the subject or speaker of the shot
            subject_id = shot.get("subject")
            speaker_id = shot.get("dialogue", {}).get("speaker_id") if shot.get("dialogue") else None
            
            # Look up in template if not found in binding shot
            template_shot = next((x for x in template.get("shots", []) if x.get("shot_id") == shot_id), None)
            if template_shot:
                if not subject_id:
                    subject_id = template_shot.get("subject")
                if not speaker_id:
                    speaker_id = template_shot.get("dialogue", {}).get("speaker_id") if template_shot.get("dialogue") else None
            
            def norm_n(n):
                if not n: return ""
                for title in ["DR.", "DR", "JUDGE", "MR.", "MR", "MRS.", "MRS", "MS.", "MS"]:
                    if n.upper().startswith(title + " "):
                        n = n[len(title)+1:]
                return "".join(c for c in n.upper() if c.isalnum())
                
            norm_subj = norm_n(subject_id)
            norm_spk = norm_n(speaker_id)
            
            for slot_id, char_name in slot_to_character.items():
                if char_name:
                    char_norm = norm_n(char_name)
                    if (norm_subj and char_norm == norm_subj) or (norm_spk and char_norm == norm_spk):
                        exempt_slots.add(slot_id)
                        exempt_slots.add(char_name)


        # ----- Camera Framing Validation -----
        # Check if the selected camera actually frames at least one expected
        # character. If not, try alternates from the archetype template, then
        # fall back to standing-set master cameras.
        shot_fallback_info = None
        if cam_obj and cam_entry:
            bpy.context.view_layer.update()
            cam_obj, cam_entry, cam_name, shot_fallback_info = _validate_camera_framing(
                cam_obj, cam_entry, cam_name,
                shot, binding, template,
                slot_to_character, slot_to_obj_name,
                exempt_slots, standing_set_meta,
                video_type=video_type
            )
            bpy.context.scene.camera = cam_obj
            if cam_name:
                shot["camera"] = cam_name

        # Determine the frames we need to render for this shot
        frames_to_render = [("start", shot.get("beat"))]
        if shot.get("end_beat"):
            frames_to_render.append(("end", shot.get("end_beat")))

        for frame_type, current_beat in frames_to_render:
            frame_hidden_states = hidden_states
            frame_transform_states = transform_states

            if frame_type == "end":
                end_hidden_states = []
                end_transform_states = []
                
                shot_with_end_beat = shot.copy()
                shot_with_end_beat["beat"] = current_beat
                
                try:
                    from beat_resolver import resolve_beat, apply_beat, displace_background_extras
                    resolved_actors_end = resolve_beat(shot_with_end_beat, binding["beats"], set_root_obj, binding=binding, slot_to_obj_name=slot_to_obj_name, catalog_path=standing_set_catalog_path)
                    if resolved_actors_end:
                        posture_variants_meta = template.get("posture_variants", {})
                        active_actor_objects_end = apply_beat(
                            resolved_actors_end,
                            posture_variants_meta,
                            slot_to_obj_name,
                            slot_to_character,
                            set_root_obj,
                            end_hidden_states,
                            end_transform_states,
                            set_visibility,
                            binding=binding,
                            is_preposed_set=is_preposed_set
                        )
                        displace_background_extras(resolved_actors_end, end_hidden_states, set_visibility)

                        active_postures = {}
                        for act in resolved_actors_end:
                            slot_id = next((s for s, c in slot_to_character.items() if c == act.actor_id), act.actor_id)
                            active_postures[slot_id] = act.posture
                except Exception as e:
                    print(f"  ❌ Error applying end beat: {e}")
                
                frame_hidden_states = end_hidden_states
                frame_transform_states = end_transform_states

            # Build set of actor slots that were repositioned by shot_blocking.
            # snap_world returns stale child transforms for these, so we bypass it.
            repositioned_slots = set()
            for sb in shot_blocking:
                sb_posture = sb.get("posture", "")
                if sb_posture == "standing" or sb.get("anchor") or sb.get("seated_on"):
                    repositioned_slots.add(sb.get("id"))

            # ----- Dynamic OTS Camera Tracking -----
            if cam_name == "CAM_ots_lawyer_to_witness":
                active_standing_lawyer_obj = None
                target_slots = [active_lawyer_slot] if active_lawyer_slot else ["ACTOR_LAWYER", "ACTOR_OPPOSING_COUNSEL"]
                for slot_id in target_slots:
                    char_id = slot_to_character.get(slot_id)
                    if not char_id: continue

                    active_posture = active_postures.get(slot_id, "standing")

                    if active_posture == "standing":
                        variants = posture_variants_meta.get(slot_id, {})
                        if variants:
                            variant_data = variants.get("standing", {})
                            base_name = variant_data.get("object_name", slot_id)
                            suffix = base_name[len(slot_id):]
                            obj_name = char_id + suffix
                        else:
                            obj_name = slot_to_obj_name.get(slot_id, char_id)

                        active_standing_lawyer_obj = bpy.data.objects.get(obj_name)
                        if active_standing_lawyer_obj:
                            break

                witness_obj_name = slot_to_obj_name.get("ACTOR_WITNESS", "ACTOR_WITNESS")
                witness_obj = bpy.data.objects.get(witness_obj_name)

                if active_standing_lawyer_obj and witness_obj:
                    lawyer_pos = active_standing_lawyer_obj.matrix_world.translation.copy()
                    witness_pos = witness_obj.matrix_world.translation.copy()

                    witness_eye_pos = None
                    lawyer_eye_pos = None
                    lawyer_shoulder_pos = None

                    if snap_world:
                        witness_eye_pos = snap_world(witness_obj, "eye")
                        lawyer_eye_pos = snap_world(active_standing_lawyer_obj, "eye")
                        lawyer_shoulder_pos = snap_world(active_standing_lawyer_obj, "shoulder")

                    if witness_eye_pos is None:
                        witness_eye_pos = witness_pos + Vector((0, 0, 1.50))
                    if lawyer_eye_pos is None:
                        lawyer_eye_pos = lawyer_pos + Vector((0, 0, 1.75))
                    if lawyer_shoulder_pos is None:
                        lawyer_shoulder_pos = lawyer_eye_pos - Vector((0, 0, 0.18))

                    lawyer_to_witness = Vector((witness_eye_pos.x - lawyer_pos.x, witness_eye_pos.y - lawyer_pos.y))
                    d = lawyer_to_witness.length
                    if d > 0.001:
                        fwd_x, fwd_y = lawyer_to_witness.x / d, lawyer_to_witness.y / d
                    else:
                        fwd_x, fwd_y = 0.0, 1.0

                    behind_x = lawyer_pos.x - fwd_x * 0.85
                    behind_y = lawyer_pos.y - fwd_y * 0.85
                    lat_x = -fwd_y * 0.25
                    lat_y = fwd_x * 0.25

                    new_cam_loc = Vector((behind_x + lat_x, behind_y + lat_y, lawyer_eye_pos.z - 0.05))
                    new_cam_target = Vector((witness_eye_pos.x, witness_eye_pos.y, witness_eye_pos.z - 0.05))

                    frame_transform_states.append({
                        "obj": cam_obj,
                        "location": cam_obj.location.copy(),
                        "rotation_euler": cam_obj.rotation_euler.copy()
                    })
                    cam_obj.location = new_cam_loc
                    direction = new_cam_target - new_cam_loc
                    if direction.length > 1e-6:
                        cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
                    print(f"  🎥 [ots-dynamic] Re-aligned CAM_ots_lawyer_to_witness dynamically behind {active_standing_lawyer_obj.name}")

            # ----- Dynamic OTS Camera Tracking (Witness to Lawyer) -----
            if cam_name == "CAM_ots_witness_to_lawyer":
                active_lawyer_obj = None
                target_slots = [active_lawyer_slot] if active_lawyer_slot else ["ACTOR_LAWYER", "ACTOR_OPPOSING_COUNSEL"]
                for slot_id in target_slots:
                    char_id = slot_to_character.get(slot_id)
                    if not char_id: continue

                    active_posture = active_postures.get(slot_id, "standing")

                    variants = posture_variants_meta.get(slot_id, {})
                    if variants:
                        variant_data = variants.get(active_posture, variants.get("standing", {}))
                        base_name = variant_data.get("object_name", slot_id)
                        suffix = base_name[len(slot_id):]
                        obj_name = char_id + suffix
                    else:
                        obj_name = slot_to_obj_name.get(slot_id, char_id)

                    cand_obj = bpy.data.objects.get(obj_name)
                    if cand_obj:
                        active_lawyer_obj = cand_obj
                        break

                witness_obj_name = slot_to_obj_name.get("ACTOR_WITNESS", "ACTOR_WITNESS")
                witness_obj = bpy.data.objects.get(witness_obj_name)

                if active_lawyer_obj and witness_obj:
                    lawyer_pos = active_lawyer_obj.matrix_world.translation.copy()
                    witness_pos = witness_obj.matrix_world.translation.copy()

                    witness_eye_pos = None
                    lawyer_eye_pos = None
                    witness_shoulder_pos = None

                    if snap_world:
                        witness_eye_pos = snap_world(witness_obj, "eye")
                        _ots_slot = next((o.get("id") for o in shot_blocking if o.get("id") in ["ACTOR_LAWYER", "ACTOR_OPPOSING_COUNSEL"]), None)
                        if _ots_slot not in repositioned_slots:
                            lawyer_eye_pos = snap_world(active_lawyer_obj, "eye")
                        witness_shoulder_pos = snap_world(witness_obj, "shoulder")

                    if witness_eye_pos is None:
                        witness_eye_pos = witness_pos + Vector((0, 0, 1.50))
                    if lawyer_eye_pos is None:
                        is_seated = "__standing" not in active_lawyer_obj.name
                        lawyer_eye_pos = lawyer_pos + Vector((0, 0, 1.20 if is_seated else 1.75))
                    if witness_shoulder_pos is None:
                        witness_shoulder_pos = witness_eye_pos - Vector((0, 0, 0.18))

                    witness_to_lawyer = Vector((lawyer_eye_pos.x - witness_pos.x, lawyer_eye_pos.y - witness_pos.y))
                    d = witness_to_lawyer.length
                    if d > 0.001:
                        fwd_x, fwd_y = witness_to_lawyer.x / d, witness_to_lawyer.y / d
                    else:
                        fwd_x, fwd_y = 0.0, -1.0

                    behind_x = witness_pos.x - fwd_x * 0.85
                    behind_y = witness_pos.y - fwd_y * 0.85
                    lat_x = -fwd_y * 0.25
                    lat_y = fwd_x * 0.25

                    new_cam_loc = Vector((behind_x + lat_x, behind_y + lat_y, witness_eye_pos.z - 0.05))
                    new_cam_target = Vector((lawyer_eye_pos.x, lawyer_eye_pos.y, lawyer_eye_pos.z - 0.10))

                    frame_transform_states.append({
                        "obj": cam_obj,
                        "location": cam_obj.location.copy(),
                        "rotation_euler": cam_obj.rotation_euler.copy()
                    })
                    cam_obj.location = new_cam_loc
                    direction = new_cam_target - new_cam_loc
                    if direction.length > 1e-6:
                        cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
                    print(f"  🎥 [ots-dynamic] Re-aligned CAM_ots_witness_to_lawyer dynamically behind {witness_obj.name} looking at {active_lawyer_obj.name}")

            # ----- Dynamic Lawyer Single / CU Camera Tracking -----
            if cam_name in ["CAM_lawyer_single", "CAM_lawyer_cu"]:
                active_lawyer_obj = None
                target_slots = [active_lawyer_slot] if active_lawyer_slot else ["ACTOR_LAWYER", "ACTOR_OPPOSING_COUNSEL"]
                for slot_id in target_slots:
                    char_id = slot_to_character.get(slot_id)
                    if not char_id: continue
                    # Resolve the active posture variant, honouring shot_blocking override
                    override = next((o for o in shot_blocking if o.get("id") == slot_id), None)
                    _vfd = posture_variants_meta.get(slot_id, {})
                    active_posture = binding["slots"][slot_id].get("posture") or next((pn for pn, pd in _vfd.items() if pd.get("object_name") == slot_id), "standing")
                    if override and override.get("posture"):
                        active_posture = override["posture"]
                    variants = posture_variants_meta.get(slot_id, {})
                    if variants:
                        variant_data = variants.get(active_posture, variants.get("standing", {}))
                        base_name = variant_data.get("object_name", slot_id)
                        suffix = base_name[len(slot_id):]
                        obj_name = char_id + suffix
                    else:
                        obj_name = slot_to_obj_name.get(slot_id, char_id)
                    cand = bpy.data.objects.get(obj_name)
                    if cand:
                        active_lawyer_obj = cand
                        break

                witness_obj_name = slot_to_obj_name.get("ACTOR_WITNESS", "ACTOR_WITNESS")
                witness_obj = bpy.data.objects.get(witness_obj_name)

                if active_lawyer_obj and witness_obj:
                    lawyer_pos = active_lawyer_obj.matrix_world.translation.copy()
                    witness_pos = witness_obj.matrix_world.translation.copy()

                    # Determine if the lawyer was repositioned by shot_blocking
                    # (snap_world returns stale child transforms after repositioning).
                    _lawyer_slot = next((o.get("id") for o in shot_blocking if o.get("id") in
                                         [active_lawyer_slot, "ACTOR_LAWYER", "ACTOR_OPPOSING_COUNSEL"]), None)
                    is_repositioned = _lawyer_slot in repositioned_slots

                    witness_eye_pos = None
                    lawyer_eye_pos = None

                    if snap_world:
                        witness_eye_pos = snap_world(witness_obj, "eye")
                        lawyer_eye_pos = snap_world(active_lawyer_obj, "eye")

                    if witness_eye_pos is None:
                        witness_eye_pos = witness_pos + Vector((0, 0, 1.50))
                    if lawyer_eye_pos is None:
                        is_seated = "__standing" not in active_lawyer_obj.name
                        lawyer_eye_pos = lawyer_pos + Vector((0, 0, 1.20 if is_seated else 1.75))

                    # Guard against degenerate geometry: if the lawyer and witness
                    # are at the same XY (e.g., standing variant at witness stand),
                    # the camera interpolation direction is purely vertical.
                    xy_dist = (Vector((lawyer_eye_pos.x, lawyer_eye_pos.y, 0))
                               - Vector((witness_eye_pos.x, witness_eye_pos.y, 0))).length
                    if xy_dist < 0.3:
                        print(f"  🎥 [lawyer-single-dynamic] Skipping re-aim for {active_lawyer_obj.name} "
                              f"(lawyer/witness overlap, xy_dist={xy_dist:.2f}m)")
                    else:
                        # Position is midway between witness and lawyer, offset towards witness
                        new_cam_loc = witness_eye_pos + (lawyer_eye_pos - witness_eye_pos) * 0.4
                        new_cam_loc.z = lawyer_eye_pos.z - 0.05  # Position camera at near eye level of the standing/seated lawyer to avoid look-up distortion
                        new_cam_target = lawyer_eye_pos - Vector((0, 0, 0.05))

                        frame_transform_states.append({
                            "obj": cam_obj,
                            "location": cam_obj.location.copy(),
                            "rotation_euler": cam_obj.rotation_euler.copy()
                        })
                        cam_obj.location = new_cam_loc
                        direction = new_cam_target - new_cam_loc
                        if direction.length > 1e-6:
                            cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
                        print(f"  🎥 [lawyer-single-dynamic] Re-aligned {cam_name} looking at {active_lawyer_obj.name}")
                        print(f"      cam_loc={new_cam_loc} cam_target={new_cam_target}")

            # ----- Dynamic Witness Single / CU Camera Tracking -----
            if cam_name in ["CAM_witness_single", "CAM_witness_cu"]:
                active_lawyer_obj = None
                target_slots = [active_lawyer_slot] if active_lawyer_slot else ["ACTOR_LAWYER", "ACTOR_OPPOSING_COUNSEL"]
                for slot_id in target_slots:
                    char_id = slot_to_character.get(slot_id)
                    if not char_id: continue
                    # Resolve the active posture variant, honouring shot_blocking override
                    override = next((o for o in shot_blocking if o.get("id") == slot_id), None)
                    _vfd = posture_variants_meta.get(slot_id, {})
                    active_posture = binding["slots"][slot_id].get("posture") or next((pn for pn, pd in _vfd.items() if pd.get("object_name") == slot_id), "standing")
                    if override and override.get("posture"):
                        active_posture = override["posture"]
                    variants = posture_variants_meta.get(slot_id, {})
                    if variants:
                        variant_data = variants.get(active_posture, variants.get("standing", {}))
                        base_name = variant_data.get("object_name", slot_id)
                        suffix = base_name[len(slot_id):]
                        obj_name = char_id + suffix
                    else:
                        obj_name = slot_to_obj_name.get(slot_id, char_id)
                    cand = bpy.data.objects.get(obj_name)
                    if cand:
                        active_lawyer_obj = cand
                        break

                witness_obj_name = slot_to_obj_name.get("ACTOR_WITNESS", "ACTOR_WITNESS")
                witness_obj = bpy.data.objects.get(witness_obj_name)

                if active_lawyer_obj and witness_obj:
                    lawyer_pos = active_lawyer_obj.matrix_world.translation.copy()
                    witness_pos = witness_obj.matrix_world.translation.copy()

                    witness_eye_pos = None
                    lawyer_eye_pos = None

                    if snap_world:
                        witness_eye_pos = snap_world(witness_obj, "eye")
                        lawyer_eye_pos = snap_world(active_lawyer_obj, "eye")

                    if witness_eye_pos is None:
                        witness_eye_pos = witness_pos + Vector((0, 0, 1.50))
                    if lawyer_eye_pos is None:
                        is_seated = "__standing" not in active_lawyer_obj.name
                        lawyer_eye_pos = lawyer_pos + Vector((0, 0, 1.20 if is_seated else 1.75))

                    # Position is at active lawyer's position
                    new_cam_loc = lawyer_eye_pos.copy()
                    new_cam_target = witness_eye_pos - Vector((0, 0, 0.10))

                    frame_transform_states.append({
                        "obj": cam_obj,
                        "location": cam_obj.location.copy(),
                        "rotation_euler": cam_obj.rotation_euler.copy()
                    })
                    cam_obj.location = new_cam_loc
                    direction = new_cam_target - new_cam_loc
                    if direction.length > 1e-6:
                        cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
                    print(f"  🎥 [witness-single-dynamic] Re-aligned {cam_name} dynamically looking at {witness_obj.name} from {active_lawyer_obj.name}")

            # ----- Dynamic Prosecutor Single / CU Camera Tracking -----
            if cam_name in ["CAM_prosecutor_standing_mcu", "CAM_prosecutor_standing_cu", "CAM_prosecutor_mcu", "CAM_prosecutor_cu"]:
                active_pros_obj = None
                lawyer_char = slot_to_character.get("ACTOR_LAWYER", "")
                is_swapped = "PENDLETON" in lawyer_char.upper()
                slot_id = "ACTOR_LAWYER" if is_swapped else "ACTOR_OPPOSING_COUNSEL"
                char_id = slot_to_character.get(slot_id)
                if char_id:
                    # Resolve active posture variant, honoring shot_blocking override
                    override = next((o for o in shot_blocking if o.get("id") == slot_id), None)
                    _vfd = posture_variants_meta.get(slot_id, {})
                    active_posture = binding["slots"][slot_id].get("posture") or next((pn for pn, pd in _vfd.items() if pd.get("object_name") == slot_id), "seated_at_table")
                    if override and override.get("posture"):
                        active_posture = override["posture"]
                    variants = posture_variants_meta.get(slot_id, {})
                    if variants:
                        variant_data = variants.get(active_posture, variants.get("standing", {}))
                        base_name = variant_data.get("object_name", slot_id)
                        suffix = base_name[len(slot_id):]
                        obj_name = char_id + suffix
                    else:
                        obj_name = slot_to_obj_name.get(slot_id, char_id)
                    cand = bpy.data.objects.get(obj_name)
                    if cand:
                        active_pros_obj = cand

                witness_obj_name = slot_to_obj_name.get("ACTOR_WITNESS", "ACTOR_WITNESS")
                witness_obj = bpy.data.objects.get(witness_obj_name)

                if active_pros_obj and witness_obj:
                    pros_pos = active_pros_obj.matrix_world.translation.copy()
                    witness_pos = witness_obj.matrix_world.translation.copy()

                    is_repositioned = slot_id in repositioned_slots
                    witness_eye_pos = None
                    pros_eye_pos = None

                    if snap_world:
                        witness_eye_pos = snap_world(witness_obj, "eye")
                        pros_eye_pos = snap_world(active_pros_obj, "eye")

                    if witness_eye_pos is None:
                        witness_eye_pos = witness_pos + Vector((0, 0, 1.50))
                    if pros_eye_pos is None:
                        is_seated = "__standing" not in active_pros_obj.name
                        pros_eye_pos = pros_pos + Vector((0, 0, 1.20 if is_seated else 1.75))

                    xy_dist = (Vector((pros_eye_pos.x, pros_eye_pos.y, 0)) - Vector((witness_eye_pos.x, witness_eye_pos.y, 0))).length
                    if xy_dist < 0.3:
                        print(f"  🎥 [prosecutor-single-dynamic] Skipping re-aim for {active_pros_obj.name} (xy_dist={xy_dist:.2f}m)")
                    else:
                        new_cam_loc = witness_eye_pos + (pros_eye_pos - witness_eye_pos) * 0.4
                        new_cam_loc.z = pros_eye_pos.z - 0.05  # Position camera at near eye level of the prosecutor to avoid look-up distortion
                        new_cam_target = pros_eye_pos - Vector((0, 0, 0.05))

                        frame_transform_states.append({
                            "obj": cam_obj,
                            "location": cam_obj.location.copy(),
                            "rotation_euler": cam_obj.rotation_euler.copy()
                        })
                        cam_obj.location = new_cam_loc
                        direction = new_cam_target - new_cam_loc
                        if direction.length > 1e-6:
                            cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
                        print(f"  🎥 [prosecutor-single-dynamic] Re-aligned {cam_name} looking at {active_pros_obj.name}")
                        print(f"      cam_loc={new_cam_loc} cam_target={new_cam_target}")

            # ----- Dynamic Judge Single / CU Camera Tracking -----
            if cam_name in ["CAM_judge_mcu", "CAM_judge_cu"]:
                judge_obj_name = slot_to_obj_name.get("ACTOR_JUDGE", "ACTOR_JUDGE")
                judge_obj = bpy.data.objects.get(judge_obj_name)
                if judge_obj:
                    judge_pos = judge_obj.matrix_world.translation.copy()
                    judge_eye_pos = None
                    if snap_world:
                        judge_eye_pos = snap_world(judge_obj, "eye")
                    if judge_eye_pos is None:
                        judge_eye_pos = judge_pos + Vector((0, 0, 0.71))

                    new_cam_loc = judge_eye_pos + Vector((0.0, -3.70, -0.50))
                    new_cam_target = judge_eye_pos

                    frame_transform_states.append({
                        "obj": cam_obj,
                        "location": cam_obj.location.copy(),
                        "rotation_euler": cam_obj.rotation_euler.copy()
                    })
                    cam_obj.location = new_cam_loc
                    direction = new_cam_target - new_cam_loc
                    if direction.length > 1e-6:
                        cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
                    print(f"  🎥 [judge-single-dynamic] Re-aligned {cam_name} dynamically looking at {judge_obj.name}")

            # ----- Dynamic Desk Camera Tracking -----
            if cam_name in [
                "CAM_defense_desk_mcu", "CAM_defense_desk_cu",
                "CAM_prosecutor_desk_mcu", "CAM_prosecutor_desk_cu",
                "CAM_defendant_desk_mcu", "CAM_defendant_desk_cu"
            ]:
                camera_aligned = False

                # Special case: Two-shot of the defense table showing both defense lawyer and defendant
                if cam_name in ["CAM_defense_desk_mcu", "CAM_defense_desk_cu"]:
                    defense_actors = []
                    for sid in ["ACTOR_LAWYER", "ACTOR_DEFENDANT", "ACTOR_OPPOSING_COUNSEL"]:
                        char_id = slot_to_character.get(sid)
                        if not char_id:
                            continue

                        override = next((o for o in shot_blocking if o.get("id") == sid), None)
                        active_posture = binding["slots"][sid].get("posture", "seated_at_table")
                        if override and override.get("posture"):
                            active_posture = override["posture"]

                        variants = posture_variants_meta.get(sid, {})
                        if variants:
                            variant_data = variants.get(active_posture, variants.get("seated_at_table", {}))
                            base_name = variant_data.get("object_name", sid)
                            suffix = base_name[len(sid):]
                            obj_name = char_id + suffix
                        else:
                            obj_name = slot_to_obj_name.get(sid, char_id)

                        obj = bpy.data.objects.get(obj_name)
                        if obj:
                            pos = obj.matrix_world.translation.copy()
                            # Check if physically located on the defense table side
                            if pos.x < -0.5 and pos.y < 2.2:
                                eye = None
                                _is_repositioned = sid in repositioned_slots
                                if snap_world:
                                    eye = snap_world(obj, "eye")
                                if eye is None:
                                    is_seated = "__standing" not in obj.name
                                    eye = pos + Vector((0, 0, 1.20 if is_seated else 1.75))

                                if _is_repositioned:
                                    _to_center = Vector((0.0, 4.0, 0.0)) - pos
                                    _to_center.z = 0
                                    _fwd = _to_center.normalized() if _to_center.length > 0.01 else Vector((0, 1, 0))
                                else:
                                    _fwd = obj.matrix_world.col[1].to_3d().normalized()
                                defense_actors.append({
                                    "obj": obj,
                                    "pos": pos,
                                    "eye": eye,
                                    "fwd": _fwd,
                                    "char_id": char_id
                                })

                    if len(defense_actors) >= 2:
                        # Center on their midpoint
                        eye_pos = (defense_actors[0]["eye"] + defense_actors[1]["eye"]) / 2
                        fwd = (defense_actors[0]["fwd"] + defense_actors[1]["fwd"]).normalized()

                        new_cam_target = eye_pos.copy()
                        dist = 1.70 if "mcu" in cam_name else 2.20
                        new_cam_loc = eye_pos + fwd * dist + Vector((0.0, 0.0, 0.05))

                        frame_transform_states.append({
                            "obj": cam_obj,
                            "location": cam_obj.location.copy(),
                            "rotation_euler": cam_obj.rotation_euler.copy()
                        })
                        cam_obj.location = new_cam_loc
                        direction = new_cam_target - new_cam_loc
                        if direction.length > 1e-6:
                            cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

                        # Dynamically set wider lens for the two-shot!
                        original_lens = cam_obj.data.lens
                        frame_transform_states.append({
                            "obj": cam_obj.data,
                            "lens": original_lens
                        })
                        cam_obj.data.lens = 35.0 if "mcu" in cam_name else 50.0

                        camera_aligned = True
                        actor_names = " and ".join(a["char_id"] for a in defense_actors)
                        print(f"  🎥 [defense-two-shot-dynamic] Re-aligned {cam_name} dynamically centered between {actor_names}")

                    elif len(defense_actors) == 1:
                        # Fallback to single defense actor tracking
                        single_actor = defense_actors[0]
                        eye_pos = single_actor["eye"]
                        fwd = single_actor["fwd"]

                        new_cam_target = eye_pos.copy()
                        dist = 1.70 if "mcu" in cam_name else 2.20
                        new_cam_loc = eye_pos + fwd * dist + Vector((0.0, 0.0, 0.05))

                        frame_transform_states.append({
                            "obj": cam_obj,
                            "location": cam_obj.location.copy(),
                            "rotation_euler": cam_obj.rotation_euler.copy()
                        })
                        cam_obj.location = new_cam_loc
                        direction = new_cam_target - new_cam_loc
                        if direction.length > 1e-6:
                            cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

                        camera_aligned = True
                        print(f"  🎥 [defense-single-dynamic] Re-aligned {cam_name} dynamically centered on {single_actor['char_id']}")

                if not camera_aligned:
                    target_actor_slot = None
                    # Prioritize matching by dialogue speaker to handle slot/character swaps dynamically
                    speaker_id = shot.get("dialogue", {}).get("speaker_id")
                    if speaker_id:
                        for slot_id, slot_val in binding["slots"].items():
                            if slot_id.startswith("ACTOR_") and slot_val.get("character_id") == speaker_id:
                                target_actor_slot = slot_id
                                break

                    # Fallback based on camera name
                    if not target_actor_slot:
                        if "prosecutor" in cam_name:
                            target_actor_slot = "ACTOR_OPPOSING_COUNSEL"
                        elif "defense" in cam_name:
                            target_actor_slot = "ACTOR_LAWYER"
                        elif "defendant" in cam_name:
                            target_actor_slot = "ACTOR_DEFENDANT"

                    actor_obj = None
                    if target_actor_slot:
                        char_id = slot_to_character.get(target_actor_slot)
                        if char_id:
                            # Resolve active posture variant, honoring shot_blocking override
                            override = next((o for o in shot_blocking if o.get("id") == target_actor_slot), None)
                            active_posture = binding["slots"][target_actor_slot].get("posture", "standing")
                            if override and override.get("posture"):
                                active_posture = override["posture"]
                            variants = posture_variants_meta.get(target_actor_slot, {})
                            if variants:
                                variant_data = variants.get(active_posture, variants.get("standing", {}))
                                base_name = variant_data.get("object_name", target_actor_slot)
                                suffix = base_name[len(target_actor_slot):]
                                obj_name = char_id + suffix
                            else:
                                obj_name = slot_to_obj_name.get(target_actor_slot, char_id)
                            actor_obj = bpy.data.objects.get(obj_name)

                    if actor_obj:
                        # Dynamically place camera relative to the actual actor's mannequin
                        actor_pos = actor_obj.matrix_world.translation.copy()
                        eye_pos = None
                        is_repositioned = target_actor_slot in repositioned_slots
                        if snap_world:
                            eye_pos = snap_world(actor_obj, "eye")
                        if eye_pos is None:
                            is_seated = "__standing" not in actor_obj.name
                            eye_pos = actor_pos + Vector((0.0, 0.0, 1.20 if is_seated else 1.75))

                        # For repositioned actors, matrix_world columns are stale.
                        # Compute forward from actor position toward the judge bench
                        # as a reasonable facing estimate for courtroom desk cameras.
                        if is_repositioned:
                            to_center = Vector((0.0, 4.0, 0.0)) - actor_pos
                            to_center.z = 0
                            if to_center.length > 0.01:
                                fwd = to_center.normalized()
                            else:
                                fwd = Vector((0, 1, 0))
                            right = Vector((-fwd.y, fwd.x, 0))
                        else:
                            fwd = actor_obj.matrix_world.col[1].to_3d().normalized()
                            right = actor_obj.matrix_world.col[0].to_3d().normalized()

                        # Shift towards center aisle: X > 0 is prosecution side (left/negative shift), X < 0 is defense side (right/positive shift)
                        right_coef = -0.20 if eye_pos.x > 0 else 0.20

                        new_cam_target = eye_pos.copy()
                        new_cam_loc = eye_pos + right * right_coef + fwd * 1.20 + Vector((0.0, 0.0, 0.05))

                        frame_transform_states.append({
                            "obj": cam_obj,
                            "location": cam_obj.location.copy(),
                            "rotation_euler": cam_obj.rotation_euler.copy()
                        })
                        cam_obj.location = new_cam_loc
                        direction = new_cam_target - new_cam_loc
                        if direction.length > 1e-6:
                            cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
                        camera_aligned = True
                        print(f"  🎥 [desk-camera-dynamic] Re-aligned {cam_name} dynamically relative to actor mannequin {actor_obj.name}")

                if not camera_aligned:
                    # Fallback to default chair matching
                    target_seat_name = None
                    offset = None
                    if "prosecutor" in cam_name:
                        target_seat_name = "courtroom_main__prosecution_chair_0_seat"
                        offset = Vector((-0.20, 1.20, 0.05))
                    elif "defense" in cam_name:
                        target_seat_name = "courtroom_main__defense_chair_1_seat"
                        offset = Vector((0.20, 1.20, 0.05))
                    elif "defendant" in cam_name:
                        target_seat_name = "courtroom_main__defense_chair_0_seat"
                        offset = Vector((0.20, 1.20, 0.05))

                    chair_obj = bpy.data.objects.get(target_seat_name) if target_seat_name else None
                    if not chair_obj and target_seat_name:
                        for obj in bpy.data.objects:
                            if target_seat_name.split("__")[-1] in obj.name:
                                chair_obj = obj
                                break

                    if chair_obj:
                        seat_pos = chair_obj.matrix_world.translation.copy()
                        target_head_pos = seat_pos + Vector((0, 0, 0.75)) # Head height from seat top

                        new_cam_target = target_head_pos
                        new_cam_loc = target_head_pos + offset

                        frame_transform_states.append({
                            "obj": cam_obj,
                            "location": cam_obj.location.copy(),
                            "rotation_euler": cam_obj.rotation_euler.copy()
                        })
                        cam_obj.location = new_cam_loc
                        direction = new_cam_target - new_cam_loc
                        if direction.length > 1e-6:
                            cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
                        print(f"  🎥 [desk-camera-dynamic] Re-aligned {cam_name} dynamically relative to fallback seat {chair_obj.name}")

            # --- Dynamic Camera Clamping ---
            if standing_set_meta and "dimensions_m" in standing_set_meta:
                dims = standing_set_meta["dimensions_m"]
                if dims and dims[0] > 0 and dims[1] > 0:
                    w, d, h = dims
                    margin = 0.3
                    x_min, x_max = -w / 2 + margin, w / 2 - margin
                    y_min, y_max = -d / 2 + margin, d / 2 - margin
                    z_min, z_max = 0.1, h - margin
                    
                    loc = cam_obj.location
                    new_x = max(x_min, min(x_max, loc.x))
                    new_y = max(y_min, min(y_max, loc.y))
                    new_z = max(z_min, min(z_max, loc.z))
                    if (new_x, new_y, new_z) != (loc.x, loc.y, loc.z):
                        frame_transform_states.append({
                            "obj": cam_obj,
                            "location": cam_obj.location.copy(),
                            "rotation_euler": cam_obj.rotation_euler.copy()
                        })
                        cam_obj.location = (new_x, new_y, new_z)
                        print(f"  📐 [dynamic-clamping] Clamped camera '{cam_obj.name}' to set bounds: {list(cam_obj.location)}")

            # --- Dynamic Vertical Lens Coercion ---
            if video_type == "micro-drama" and cam_obj:
                is_wide_or_two_shot = False
                cam_type_upper = (cam_entry.get("type") or cam_entry.get("shot_type") or cam_obj.get("shot_type", "MCU") if cam_entry else cam_obj.get("shot_type", "MCU")).upper()
                if cam_type_upper in ["WIDE", "WS", "EWS"] or "two_shot" in cam_obj.name.lower() or "master" in cam_obj.name.lower():
                    is_wide_or_two_shot = True
                
                if is_wide_or_two_shot:
                    old_lens = cam_obj.data.lens
                    new_lens = max(15.0, old_lens / 1.7)
                    if new_lens != old_lens:
                        frame_transform_states.append({
                            "obj": cam_obj.data,
                            "lens": old_lens
                        })
                        cam_obj.data.lens = new_lens
                        print(f"  📸 [micro-drama-lens-coercion] Widened camera '{cam_obj.name}' lens from {old_lens:.1f}mm to {new_lens:.1f}mm for vertical 9:16 framing.")

            # --- Storyboard End-Frame Dolly Motion ---
            if frame_type == "end" and cam_obj:
                matrix = cam_obj.matrix_world
                forward = -matrix.col[2].to_3d().normalized()
                dolly_dist = 0.15
                
                frame_transform_states.append({
                    "obj": cam_obj,
                    "location": cam_obj.location.copy(),
                    "rotation_euler": cam_obj.rotation_euler.copy()
                })
                cam_obj.location += forward * dolly_dist
                print(f"  🎥 [storyboard-motion] Dollying camera '{cam_obj.name}' forward by {dolly_dist:.2f}m for end-frame variety.")

            # --- Insert Shot Pure Prop Actor Hiding ---
            # If the shot is an INSERT shot for a prop and does NOT specify actor interaction,
            # hide all actor objects to avoid accidental edge silhouettes or false character detections.
            is_insert_shot = (
                (shot.get("shot_type") or "").upper() == "INSERT"
                or (cam_name and cam_name.startswith("CAM_INSERT_"))
            )
            has_actor_interaction = bool(
                shot.get("actor_interaction")
                or shot.get("interacting_actor")
                or (shot.get("interaction") and "actor" in str(shot.get("interaction")).lower())
            )
            if is_insert_shot and not has_actor_interaction:
                for slot_id, char_name in slot_to_character.items():
                    if slot_id.startswith("ACTOR_") or slot_id.startswith("CHAR_"):
                        target_name = slot_to_obj_name.get(slot_id, char_name)
                        target_obj = bpy.data.objects.get(target_name)
                        if target_obj:
                            set_visibility(target_obj, True, True, frame_hidden_states)
                        hidden_slot_ids.add(slot_id)
                        if char_name:
                            hidden_slot_ids.add(char_name)
                print(f"  📦 [insert-prop-cull] Hidden all actors for pure prop insert camera '{cam_name}' (frame: {frame_type})")

            # --- Per-Frame Camera Hide List ---
            if cam_entry:
                hide_list = cam_entry.get("hide", [])
                for hide_spec in hide_list:
                    parts = hide_spec.split(":")
                    target_key = parts[0]
                    if target_key.startswith("ACTOR_JUROR_") or target_key.startswith("ACTOR_SPECTATOR_"):
                        continue
                    modes = parts[1].split("+") if len(parts) > 1 else ["render", "shadow"]
                    target_name = slot_to_obj_name.get(target_key, target_key)
                    target_obj = bpy.data.objects.get(target_name)
                    if target_obj:
                        hide_cam = "render" in modes
                        hide_shad = "shadow" in modes
                        set_visibility(target_obj, hide_cam, hide_shad, frame_hidden_states)
                        print(f"  👻 Hidden {target_name} for camera {cam_name} (frame: {frame_type})")

            # --- Per-Frame Blocker Culling ---
            if standing_set_id:
                visible_actor_objs_frame = []
                for slot_id, char_name in slot_to_character.items():
                    if not slot_id.startswith("ACTOR_"):
                        continue
                    actor_visible = True
                    override = next((o for o in shot_blocking if o.get("id") == slot_id), None)
                    if override and "visible" in override:
                        actor_visible = override["visible"]
                    if cam_entry:
                        hide_spec = next((hs for hs in cam_entry.get("hide", []) if hs.split(":")[0] in (slot_id, char_name)), None)
                        if hide_spec and slot_id not in exempt_slots:
                            actor_visible = False
                    if actor_visible:
                        target_name = slot_to_obj_name.get(slot_id, char_name)
                        target_obj = bpy.data.objects.get(target_name)
                        if target_obj:
                            visible_actor_objs_frame.append(target_obj)
                
                if visible_actor_objs_frame:
                    _auto_hide_blockers(cam_obj, visible_actor_objs_frame, set_visibility, frame_hidden_states)

            # Render Beauty
            beauty_fn = "beauty_end.png" if frame_type == "end" else "beauty.png"
            render_path = os.path.join(shot_dir, beauty_fn)
            bpy.context.scene.view_layers[0].material_override = None
            bpy.context.scene.render.image_settings.color_mode = 'RGB'
            bpy.context.scene.render.image_settings.color_depth = '8'
            bpy.context.scene.render.filepath = render_path
            bpy.context.scene.render.film_transparent = False  # Keep background environment in beauty pass

            if shot_id == "shot_2_07":
                print("="*60)
                print("SHOT 2_07 RENDER DEBUG")
                print("="*60)
                print(f"Active Camera: {bpy.context.scene.camera.name}")
                print(f"  Location: {bpy.context.scene.camera.location}")
                print(f"  Rotation: {bpy.context.scene.camera.rotation_euler}")
                for obj in bpy.data.objects:
                    if "ELEANOR" in obj.name or "PENDLETON" in obj.name:
                        print(f"Object: {obj.name}")
                        print(f"  Location: {obj.location}")
                        print(f"  Hide Render: {obj.hide_render}")
                        print(f"  Hide Viewport: {obj.hide_viewport}")
                        print(f"  Parent: {obj.parent.name if obj.parent else None}")
                print("="*60)

            bpy.ops.render.render(write_still=True)

            # Render Depth
            depth_fn = "depth_end.png" if frame_type == "end" else "depth.png"
            depth_path = os.path.join(shot_dir, depth_fn)
            depth_mat = get_or_create_depth_material()
            bpy.context.scene.view_layers[0].material_override = depth_mat
            bpy.context.scene.render.image_settings.color_mode = 'BW'
            bpy.context.scene.render.image_settings.color_depth = '16'
            bpy.context.scene.render.filepath = depth_path
            bpy.ops.render.render(write_still=True)

            # Render ID Pass
            id_pass_fn = "id_pass_end.png" if frame_type == "end" else "id_pass.png"
            _render_id_pass(shot_dir, id_pass_fn, binding, slot_to_obj_name)
            id_pass_path = os.path.abspath(os.path.join(shot_dir, id_pass_fn))

            # --- Compute metadata BEFORE restoring transforms ---
            # Dynamic cameras (OTS, desk) are realigned at render time.
            # Metadata must reflect the camera's render-time position, not
            # the original pre-realignment position.
            cam_type = cam_entry.get("type", "Unknown") if cam_entry else "Unknown"
            cam_use_for = cam_entry.get("use_for", []) if cam_entry else []

            # Extract camera yaw in CW-from-North convention (matching scene_builder_v2).
            # Blender stores rotation_euler.z as the negated CW yaw (CCW convention),
            # so we negate it back and normalize to [0, 360).
            cam_yaw_deg = (-math.degrees(cam_obj.rotation_euler.z)) % 360

            # Build per-character identity array for region-conditioned prompts
            hidden_slot_ids = set()
            if cam_entry:
                for hs in cam_entry.get("hide", []):
                    key = hs.split(":")[0]
                    hidden_slot_ids.add(key)
                    # Ensure we also add the slot ID equivalent if key is a character name, or vice versa
                    if key in slot_to_character.values():
                        slot_id = next((s for s, c in slot_to_character.items() if c == key), None)
                        if slot_id:
                            hidden_slot_ids.add(slot_id)
                    elif key in slot_to_character:
                        char_name = slot_to_character[key]
                        if char_name:
                            hidden_slot_ids.add(char_name)
            # Subtract exempt_slots (which are speaking/subject characters that were kept visible)
            hidden_slot_ids = hidden_slot_ids - exempt_slots

            characters_in_frame = _build_characters_in_frame(
                binding, cam_obj, cam_entry, hidden_slot_ids,
                slot_to_character, slot_to_obj_name, active_postures
            )

            furniture_in_frame = _build_furniture_in_frame(
                standing_set_meta.get("set_id") if standing_set_meta else None,
                cam_obj
            )

            hero_props_in_frame = _build_hero_props_in_frame(cam_obj)

            # Compute dominant background wall(s) while camera is still at
            # render-time position
            dominant_dirs = _dominant_background_wall(cam_obj, standing_set_meta) if bg_anchor_paths else []

            white_mannequins_count = _count_background_extras_in_frame(cam_obj)

            visible_char_ids = {c["character_id"] for c in characters_in_frame if c.get("character_id")}
            offscreen_characters = _build_offscreen_characters(binding, cam_obj, visible_char_ids, slot_to_character, slot_to_obj_name)

            metadata = {
                "scene_id": scene_id,
                "shot_id": shot_id,
                "camera": cam_name,
                "camera_type": cam_type,
                "camera_use_for": cam_use_for,
                "yaw_angle_degrees": round(cam_yaw_deg, 2),
                "archetype_id": archetype_id,
                "slots": binding["slots"],
                "characters_in_frame": characters_in_frame,
                "offscreen_characters": offscreen_characters,
                "furniture_in_frame": furniture_in_frame,
                "hero_props_in_frame": hero_props_in_frame,
                "white_mannequins_in_frame": white_mannequins_count,
                "dialogue": shot.get("dialogue"),
                "shot_blocking": shot.get("shot_blocking", []),
                "perturbation_seed": seed,
                "id_pass_path": id_pass_path,
                "render_hash": shot_hash,
            }

            # Inject camera fallback metadata when framing validation triggered a replacement
            if shot_fallback_info:
                metadata["camera_fallback"] = shot_fallback_info
                warnings = []
                if shot_fallback_info.get("exhausted"):
                    warnings.append(
                        f"Camera '{shot_fallback_info['original_camera']}' frames 0 visible characters; "
                        f"all fallback cameras exhausted"
                    )
                elif shot_fallback_info.get("fallback_camera"):
                    warnings.append(
                        f"Camera '{shot_fallback_info['original_camera']}' replaced by "
                        f"fallback '{shot_fallback_info['fallback_camera']}': "
                        f"{shot_fallback_info.get('reason', 'unknown')}"
                    )
                if warnings:
                    metadata["framing_warnings"] = warnings
            if standing_set_meta:
                metadata["standing_set_id"] = standing_set_meta["set_id"]
                metadata["standing_set_description"] = standing_set_meta.get("summary", "")
                metadata["standing_set_wall_features"] = standing_set_meta.get("wall_features", {})

            # Embed background anchor paths for per-shot wall reference images
            if bg_anchor_paths:
                anchor_meta = {}
                # Establishing anchor (for wide/master shots)
                if "establishing" in bg_anchor_paths:
                    anchor_meta["establishing"] = bg_anchor_paths["establishing"]
                # Dominant wall anchor(s) — may be one or two for corner views
                dominant_walls = []
                for d in dominant_dirs:
                    wall_key = f"wall_{d}"
                    if wall_key in bg_anchor_paths:
                        dominant_walls.append({
                            "path": bg_anchor_paths[wall_key],
                            "dir": d
                        })
                if dominant_walls:
                    # Keep backward compat: dominant_wall = first wall
                    anchor_meta["dominant_wall"] = dominant_walls[0]["path"]
                    anchor_meta["dominant_wall_dir"] = dominant_walls[0]["dir"]
                    if len(dominant_walls) > 1:
                        anchor_meta["secondary_wall"] = dominant_walls[1]["path"]
                        anchor_meta["secondary_wall_dir"] = dominant_walls[1]["dir"]
                    if len(dominant_walls) > 2:
                        anchor_meta["tertiary_wall"] = dominant_walls[2]["path"]
                        anchor_meta["tertiary_wall_dir"] = dominant_walls[2]["dir"]
                metadata["background_anchor_paths"] = anchor_meta

            if frame_type == "start":
                # Create coverage directory
                coverage_dir = os.path.join(shot_dir, "coverage")
                os.makedirs(coverage_dir, exist_ok=True)

                available_camera_names = []
                # A. Template cameras
                for c in template.get("cameras", []):
                    available_camera_names.append(c["name"])
                # B. Promoted standing set cameras
                if standing_set_meta:
                    for c in standing_set_meta.get("promoted_cameras", []):
                        available_camera_names.append(c["name"])
                # C. Beat cameras
                for c in beat_cameras:
                    name = c.get("name") if isinstance(c, dict) else getattr(c, "name", "")
                    if name:
                        available_camera_names.append(name)
                # D. Director cameras
                director_cams = locals().get('director_cameras', [])
                for c in director_cams:
                    name = c.get("name") if isinstance(c, dict) else getattr(c, "name", "")
                    if name:
                        available_camera_names.append(name)

                # Make unique while preserving order
                seen_cams = set()
                unique_camera_names = []
                for name in available_camera_names:
                    if name not in seen_cams:
                        seen_cams.add(name)
                        unique_camera_names.append(name)

                # Filter by existence in bpy.data.objects
                unique_camera_names = [name for name in unique_camera_names if name in bpy.data.objects]

                coverage_cameras_metadata = []
                print(f"  📷 [coverage] Starting coverage renders for {len(unique_camera_names)} cameras...")

                original_camera = bpy.context.scene.camera

                for cam_name in unique_camera_names:
                    cov_cam_obj = bpy.data.objects[cam_name]
                    
                    # Temporarily switch camera
                    bpy.context.scene.camera = cov_cam_obj

                    # Save current camera state for restore
                    cov_frame_transform_states = []
                    cov_frame_hidden_states = []

                    # Match metadata or defaults for the coverage camera
                    cov_cam_entry = next((c for c in template.get("cameras", []) if c["name"] == cam_name), None)
                    if not cov_cam_entry and standing_set_meta:
                        cov_cam_entry = next((c for c in standing_set_meta.get("promoted_cameras", []) if c["name"] == cam_name), None)
                    if not cov_cam_entry:
                        # Could be a dynamic beat or director camera
                        all_dyn = beat_cameras + director_cams
                        cov_cam_entry = next((c for c in all_dyn if isinstance(c, dict) and c.get("name") == cam_name), None)

                    # Apply dynamic vertical lens coercion for vertical layout if vertical layout is used
                    if video_type == "micro-drama" and cov_cam_obj:
                        is_wide_or_two_shot = False
                        cam_type_upper = (cov_cam_entry.get("type") or cov_cam_entry.get("shot_type") or cov_cam_obj.get("shot_type", "MCU") if cov_cam_entry else cov_cam_obj.get("shot_type", "MCU")).upper()
                        if cam_type_upper in ["WIDE", "WS", "EWS"] or "two_shot" in cov_cam_obj.name.lower() or "master" in cov_cam_obj.name.lower():
                            is_wide_or_two_shot = True
                        
                        if is_wide_or_two_shot:
                            old_lens = cov_cam_obj.data.lens
                            new_lens = max(15.0, old_lens / 1.7)
                            if new_lens != old_lens:
                                cov_frame_transform_states.append({
                                    "obj": cov_cam_obj.data,
                                    "lens": old_lens
                                })
                                cov_cam_obj.data.lens = new_lens

                    # Apply camera hide list
                    if cov_cam_entry:
                        hide_list = cov_cam_entry.get("hide", [])
                        for hide_spec in hide_list:
                            parts = hide_spec.split(":")
                            target_key = parts[0]
                            if target_key.startswith("ACTOR_JUROR_") or target_key.startswith("ACTOR_SPECTATOR_"):
                                continue
                            modes = parts[1].split("+") if len(parts) > 1 else ["render", "shadow"]
                            target_name = slot_to_obj_name.get(target_key, target_key)
                            target_obj = bpy.data.objects.get(target_name)
                            if target_obj:
                                hide_cam = "render" in modes
                                hide_shad = "shadow" in modes
                                set_visibility(target_obj, hide_cam, hide_shad, cov_frame_hidden_states)

                    # Blocker culling for coverage camera
                    if standing_set_id:
                        visible_actor_objs_frame = []
                        for slot_id, char_name in slot_to_character.items():
                            if not slot_id.startswith("ACTOR_"):
                                continue
                            actor_visible = True
                            override = next((o for o in shot_blocking if o.get("id") == slot_id), None)
                            if override and "visible" in override:
                                actor_visible = override["visible"]
                            if cov_cam_entry:
                                hide_spec = next((hs for hs in cov_cam_entry.get("hide", []) if hs.split(":")[0] in (slot_id, char_name)), None)
                                if hide_spec and slot_id not in exempt_slots:
                                    actor_visible = False
                            if actor_visible:
                                target_name = slot_to_obj_name.get(slot_id, char_name)
                                target_obj = bpy.data.objects.get(target_name)
                                if target_obj:
                                    visible_actor_objs_frame.append(target_obj)
                        
                        if visible_actor_objs_frame:
                            _auto_hide_blockers(cov_cam_obj, visible_actor_objs_frame, set_visibility, cov_frame_hidden_states)

                    # Render coverage beauty image and ID pass image
                    cov_beauty_fn = f"{cam_name}.png"
                    cov_id_fn = f"{cam_name}_id.png"
                    cov_render_path = os.path.join(coverage_dir, cov_beauty_fn)
                    cov_id_path = os.path.join(coverage_dir, cov_id_fn)
                    
                    is_selected = (cam_name == original_camera.name)

                    if is_selected:
                        # Copy already rendered primary beauty pass and ID pass rather than re-rendering
                        import shutil
                        primary_beauty_path = os.path.join(shot_dir, "beauty.png")
                        if os.path.exists(primary_beauty_path):
                            try:
                                shutil.copy2(primary_beauty_path, cov_render_path)
                            except Exception as copy_err:
                                print(f"  ⚠️ Failed to copy primary beauty render for coverage: {copy_err}")
                        
                        primary_id_path = os.path.join(shot_dir, "id_pass.png")
                        if os.path.exists(primary_id_path):
                            try:
                                shutil.copy2(primary_id_path, cov_id_path)
                            except Exception as copy_err:
                                print(f"  ⚠️ Failed to copy primary ID pass for coverage: {copy_err}")
                    else:
                        bpy.context.scene.view_layers[0].material_override = None
                        bpy.context.scene.render.image_settings.color_mode = 'RGB'
                        bpy.context.scene.render.image_settings.color_depth = '8'
                        bpy.context.scene.render.filepath = cov_render_path
                        bpy.context.scene.render.film_transparent = False

                        try:
                            bpy.context.view_layer.update()
                            bpy.ops.render.render(write_still=True)
                        except Exception as render_err:
                            print(f"  ❌ Failed to render coverage for {cam_name}: {render_err}")

                        try:
                            _render_id_pass(coverage_dir, cov_id_fn, binding, slot_to_obj_name)
                        except Exception as id_err:
                            print(f"  ❌ Failed to render coverage ID pass for {cam_name}: {id_err}")

                    # Restore coverage transforms and visibility
                    for state in reversed(cov_frame_hidden_states):
                        state["obj"].hide_render = state["hide_render"]
                        state["obj"].hide_viewport = state["hide_viewport"]
                    for state in cov_frame_transform_states:
                        if "lens" in state:
                            state["obj"].lens = state["lens"]
                        else:
                            state["obj"].location = state["location"]
                            state["obj"].rotation_euler = state["rotation_euler"]

                    # Compute coverage camera metadata
                    cov_cam_type = cov_cam_entry.get("type", "Unknown") if cov_cam_entry else "Unknown"
                    cov_cam_use_for = cov_cam_entry.get("use_for", []) if cov_cam_entry else []
                    
                    cov_hidden_slot_ids = set()
                    if cov_cam_entry:
                        for hs in cov_cam_entry.get("hide", []):
                            key = hs.split(":")[0]
                            cov_hidden_slot_ids.add(key)
                            if key in slot_to_character.values():
                                slot_id = next((s for s, c in slot_to_character.items() if c == key), None)
                                if slot_id:
                                    cov_hidden_slot_ids.add(slot_id)
                            elif key in slot_to_character:
                                char_name = slot_to_character[key]
                                if char_name:
                                    cov_hidden_slot_ids.add(char_name)
                    cov_hidden_slot_ids = cov_hidden_slot_ids - exempt_slots

                    cov_chars_in_frame = _build_characters_in_frame(
                        binding, cov_cam_obj, cov_cam_entry, cov_hidden_slot_ids,
                        slot_to_character, slot_to_obj_name, active_postures
                    )

                    coverage_cameras_metadata.append({
                        "name": cam_name,
                        "type": cov_cam_type,
                        "use_for": cov_cam_use_for,
                        "render_path": f"coverage/{cov_beauty_fn}",
                        "id_pass_path": f"coverage/{cov_id_fn}",
                        "characters_in_frame": cov_chars_in_frame,
                        "is_selected": is_selected
                    })

                # Restore original camera
                bpy.context.scene.camera = original_camera

                # Write coverage_manifest.json
                coverage_manifest = {
                    "selected_camera": original_camera.name,
                    "cameras": coverage_cameras_metadata
                }
                manifest_path = os.path.join(coverage_dir, "coverage_manifest.json")
                with open(manifest_path, 'w') as f:
                    json.dump(coverage_manifest, f, indent=2)

                metadata["coverage_manifest_path"] = os.path.join("coverage", "coverage_manifest.json")
                metadata["available_cameras"] = unique_camera_names

            meta_fn = "metadata_end.json" if frame_type == "end" else "metadata.json"
            meta_path = os.path.join(shot_dir, meta_fn)
            with open(meta_path, 'w') as f:
                json.dump(metadata, f, indent=2)

            print(f"  ✅ Rendered {shot_id} ({frame_type.capitalize()} Frame: Beauty + Depth)")

            # --- Now restore transforms and visibility ---
            # Restore Hide Manifest & Material Override
            bpy.context.scene.view_layers[0].material_override = None
            for state in reversed(frame_hidden_states):
                state["obj"].hide_render = state["hide_render"]
                state["obj"].hide_viewport = state["hide_viewport"]

            # Restore Transform States
            for state in frame_transform_states:
                if "lens" in state:
                    state["obj"].lens = state["lens"]
                else:
                    state["obj"].location = state["location"]
                    state["obj"].rotation_euler = state["rotation_euler"]

        # Delete dynamically generated cameras for this shot
        if beat_cameras:
            for cam in beat_cameras:
                cam_name = cam.get("name") if isinstance(cam, dict) else getattr(cam, "name", "")
                if cam_name and cam_name in bpy.data.objects:
                    obj = bpy.data.objects[cam_name]
                    try:
                        bpy.data.objects.remove(obj, do_unlink=True)
                    except Exception as e:
                        print(f"  ⚠️ Failed to delete dynamic camera '{cam_name}': {e}")

        # Cleanup director-driven dynamic cameras (CAM_dyn_*)
        for obj in list(bpy.data.objects):
            if obj.type == 'CAMERA' and obj.name.startswith("CAM_dyn_"):
                cam_data = obj.data
                bpy.data.objects.remove(obj, do_unlink=True)
                if cam_data and cam_data.users == 0:
                    bpy.data.cameras.remove(cam_data)

    # Save final bound blend for inspection
    world = bpy.context.scene.world
    if world and world.use_nodes:
        for node in world.node_tree.nodes:
            if node.bl_idname == 'ShaderNodeTexEnvironment' and node.image:
                try:
                    node.image.pack()
                    print(f"  📦 Automatically packed environment texture '{node.image.name}' to ensure self-contained scene.")
                except Exception as e:
                    print(f"  ⚠️ Failed to pack environment texture: {e}")
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out_dir, "scene_bound.blend"))
    
    # Save the updated binding.json back to disk so it has the actual rendered camera names
    try:
        with open(binding_path, 'w') as f:
            json.dump(binding, f, indent=2)
        print(f"  💾 Saved updated camera bindings back to {binding_path}")
    except Exception as e:
        print(f"  ⚠️ Failed to save updated binding.json: {e}")

    print(f"🏁 Finished rendering {scene_id}")

def _parse_argv():
    import argparse
    if "--" in sys.argv:
        argv = sys.argv[sys.argv.index("--") + 1:]
    else:
        argv = []
    
    parser = argparse.ArgumentParser()
    parser.add_argument("--binding", required=True)
    parser.add_argument("--templates-dir", default="templates")
    parser.add_argument("--props-library", default="blender/props_library.blend")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--standing-set", default=None,
                        help="Standing set ID to composite (e.g. 'restaurant_booth')")
    parser.add_argument("--standing-set-catalog", default=None,
                        help="Path to standing_sets_catalog.json")
    parser.add_argument("--render-engine", default="EEVEE", choices=["EEVEE", "CYCLES"],
                        help="Render engine to use (EEVEE or CYCLES)")
    parser.add_argument("--video-type", default="movie", choices=["movie", "micro-drama"],
                        help="Video type context (movie or micro-drama)")
    parser.add_argument("--shot", default=None, help="Target specific shot ID to render")
    parser.add_argument("--force-render", action="store_true",
                        help="Skip render cache — re-render all shots even if unchanged")
    parser.add_argument("--run-id", default=None, help="Governance run identifier")
    parser.add_argument("--governance-dir", default=None, help="Directory for governance records")
    
    args = parser.parse_args(argv)
    return args

if __name__ == "__main__":
    args = _parse_argv()
    render_scene(
        args.binding,
        args.templates_dir,
        args.props_library,
        args.out_dir,
        standing_set_id=args.standing_set,
        standing_set_catalog_path=args.standing_set_catalog,
        render_engine=args.render_engine,
        video_type=args.video_type,
        force_render=args.force_render,
        run_id=args.run_id,
        governance_dir=args.governance_dir,
        target_shot=args.shot,
    )
