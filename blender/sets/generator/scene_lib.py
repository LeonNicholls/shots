import sys
import bpy
import math
import os
import json
import subprocess
import mathutils

class WallRegistry:
    """Tracks and validates occupancy intervals along room perimeter walls (North, South, East, West).
    
    Prevents multi-phase regressions where hero dressing (boards, plaques, shelves) overlaps
    with architectural elements (acoustic foam, baffles, radiators, doorways).
    """
    def __init__(self):
        self.walls = {
            "North": [],
            "South": [],
            "East": [],
            "West": [],
        }

    def clear(self):
        for w in self.walls:
            self.walls[w].clear()

    @staticmethod
    def resolve_wall_name(normal_or_name) -> str:
        if isinstance(normal_or_name, str):
            norm = normal_or_name.strip().capitalize()
            if norm in ("North", "South", "East", "West"):
                return norm
            lower = normal_or_name.lower()
            if "north" in lower: return "North"
            if "south" in lower: return "South"
            if "east" in lower: return "East"
            if "west" in lower: return "West"
        nx, ny = normal_or_name[0], normal_or_name[1]
        if abs(nx) > abs(ny):
            return "East" if nx < 0 else "West"
        else:
            return "North" if ny < 0 else "South"

    def register(self, wall_or_normal, name: str, span: tuple, z_span: tuple, category: str = "prop") -> list:
        """Registers an item on a wall and returns a list of collision warnings if any occur."""
        wall = self.resolve_wall_name(wall_or_normal)
        s_min, s_max = min(span), max(span)
        z_min, z_max = min(z_span), max(z_span)
        
        warnings = []
        for existing in self.walls[wall]:
            if category == "molding_rail" and existing.get("category") == "molding_rail":
                continue
            ex_s_min, ex_s_max = existing["span"]
            ex_z_min, ex_z_max = existing["z_span"]
            
            overlap_s = min(s_max, ex_s_max) - max(s_min, ex_s_min)
            overlap_z = min(z_max, ex_z_max) - max(z_min, ex_z_min)
            is_molding_check = (
                category == "molding_rail"
                or existing.get("category") == "molding_rail"
                or "molding_" in name.lower()
                or "molding_" in existing["name"].lower()
            )
            thresh = 0.004 if is_molding_check else 0.05
            
            if overlap_s > thresh and overlap_z > thresh:
                axis = "Y" if wall in ("East", "West") else "X"
                warn = (
                    f"WALL_COLLISION_WARNING: '{name}' overlaps with '{existing['name']}' on {wall} wall! "
                    f"{axis} overlap: {overlap_s:.2f}m ([{max(s_min, ex_s_min):.2f}..{min(s_max, ex_s_max):.2f}]), "
                    f"Z overlap: {overlap_z:.2f}m ([{max(z_min, ex_z_min):.2f}..{min(z_max, ex_z_max):.2f}])."
                )
                warnings.append(warn)
                print(f"[WallRegistry] {warn}")
        
        self.walls[wall].append({
            "name": name,
            "span": (s_min, s_max),
            "z_span": (z_min, z_max),
            "category": category
        })
        return warnings

    def is_free(self, wall_or_normal, span: tuple, z_span: tuple, margin: float = 0.05) -> bool:
        wall = self.resolve_wall_name(wall_or_normal)
        s_min, s_max = min(span) - margin, max(span) + margin
        z_min, z_max = min(z_span) - margin, max(z_span) + margin
        for ex in self.walls[wall]:
            overlap_s = min(s_max, ex["span"][1]) - max(s_min, ex["span"][0])
            overlap_z = min(z_max, ex["z_span"][1]) - max(z_min, ex["z_span"][0])
            if overlap_s > 0 and overlap_z > 0:
                return False
        return True

    def get_items(self, wall: str) -> list:
        wall = self.resolve_wall_name(wall)
        return list(self.walls.get(wall, []))

wall_registry = WallRegistry()

def register_wall_item(name, wall_or_normal=None, span=None, z_span=None, category="prop", wall=None, t_range=None, z_range=None):
    """Global convenience helper to register an item on a perimeter wall."""
    target_wall = wall if wall is not None else wall_or_normal
    target_span = t_range if t_range is not None else span
    target_z_span = z_range if z_range is not None else z_span
    return wall_registry.register(target_wall, name, target_span, target_z_span, category=category)

def reset_scene():
    """Purges the scene entirely including meshes, materials, lights, cameras, images, and collections."""
    wall_registry.clear()
    active_obj = bpy.context.view_layer.objects.active
    if active_obj and active_obj.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete(use_global=False)
    for obj in list(bpy.data.objects):
        try:
            bpy.data.objects.remove(obj, do_unlink=True)
        except Exception:
            pass
    for block in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras, bpy.data.images, bpy.data.collections):
        for item in list(block):
            try:
                block.remove(item)
            except Exception:
                pass
    bpy.data.orphans_purge(do_recursive=True)

def setup_world(color=(1.0, 0.96, 0.9, 1.0), strength=0.5):
    """Sets a solid background color for the world to illuminate the scene."""
    if len(color) == 3:
        color = (color[0], color[1], color[2], 1.0)
    world = bpy.data.worlds.get("World") or bpy.data.worlds.new("World")
    bpy.context.scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = color
    bg.inputs["Strength"].default_value = strength
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

def mat(name, rgba, emit=0.0, rough=0.6, metal=0.0, max_emission=5.0):
    """Creates or updates a material with standard Principled BSDF inputs."""
    existing = bpy.data.materials.get(name)
    if existing:
        bsdf = existing.node_tree.nodes.get("Principled BSDF")
        if bsdf:
            try:
                old_rgba = list(bsdf.inputs["Base Color"].default_value)
                old_rough = bsdf.inputs["Roughness"].default_value
                old_metal = bsdf.inputs["Metallic"].default_value
                old_emit = 0.0
                if "Emission Strength" in bsdf.inputs:
                    old_emit = bsdf.inputs["Emission Strength"].default_value
                
                diff = False
                for a, b in zip(old_rgba, rgba):
                    if abs(a - b) > 0.01:
                        diff = True
                if abs(old_rough - rough) > 0.01 or abs(old_metal - metal) > 0.01 or abs(old_emit - emit) > 0.01:
                    diff = True
                if diff:
                    print(f"MATERIAL_COLLISION_WARNING: Material '{name}' already exists with different params (Old: rgba={old_rgba}, rough={old_rough}, metal={old_metal}, emit={old_emit} vs New: rgba={rgba}, rough={rough}, metal={metal}, emit={emit}). Overwriting.")
            except Exception:
                pass

    m = existing or bpy.data.materials.new(name)
    m.use_nodes = True
    
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    if bsdf is None:
        m.node_tree.nodes.clear()
        out = m.node_tree.nodes.new("ShaderNodeOutputMaterial")
        bsdf = m.node_tree.nodes.new("ShaderNodeBsdfPrincipled")
        m.node_tree.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    if len(rgba) > 3 and "Alpha" in bsdf.inputs:
        alpha = rgba[3]
        bsdf.inputs["Alpha"].default_value = alpha
        if alpha < 1.0:
            if hasattr(m, "surface_render_method"):
                m.surface_render_method = 'BLENDED'
            if hasattr(m, "blend_method"):
                m.blend_method = 'BLEND'
            if hasattr(m, "shadow_method"):
                m.shadow_method = 'NONE'
    if emit > 0:
        if emit > max_emission:
            print(f"Warning: Clamping emission of material '{name}' from {emit} to {max_emission} to prevent highlight clipping.")
            emit = max_emission
        if "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = rgba
            bsdf.inputs["Emission Strength"].default_value = emit
        elif "Emission" in bsdf.inputs:
            bsdf.inputs["Emission"].default_value = rgba[:3]
        else:
            print(f"Warning: Emission input not found on Principled BSDF for material {name}")
    return m


def glass_mat(name="Mat_WindowGlass", tint=(0.85, 0.92, 1.0, 0.08), rough=0.04, wet_glass=False):
    """Creates a transparent architectural glass material using alpha blending for reliable viewport and final rendering.
    
    If wet_glass=True, adds procedural rain streaks, condensation, and micro-droplet bump mapping
    so exterior windows catching night streetlights exhibit realistic rainy-night atmosphere
    while keeping the exterior 3D facade clearly visible through the glass.
    """
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    base_rgb = (tint[0], tint[1], tint[2], 1.0) if len(tint) >= 3 else (0.85, 0.92, 1.0, 1.0)
    raw_alpha = tint[3] if len(tint) > 3 else 0.08
    name_lower = str(name or "").lower()
    is_arch_window = wet_glass or any(
        w in name_lower for w in ("window", "pane", "curtain", "porthole", "transom", "partition", "door", "skylight")
    )
    is_glassware_prop = (not is_arch_window) and any(
        k in name_lower
        for k in (
            "decanter",
            "carafe",
            "goblet",
            "stemware",
            "tumbler",
            "wine_glass",
            "wineglass",
            "pitcher",
            "crystal",
            "bottle",
            "chalice",
            "flask",
            "vase",
            "jar",
        )
    )
    alpha = max(0.24, min(float(raw_alpha), 0.38)) if is_glassware_prop else min(float(raw_alpha), 0.15)
    bsdf.inputs["Base Color"].default_value = base_rgb
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = 0.0
    if "IOR" in bsdf.inputs:
        bsdf.inputs["IOR"].default_value = 1.52 if is_glassware_prop else 1.05
    if "Alpha" in bsdf.inputs:
        bsdf.inputs["Alpha"].default_value = alpha
    if "Transmission Weight" in bsdf.inputs:
        bsdf.inputs["Transmission Weight"].default_value = 0.92 if is_glassware_prop else 0.85
    elif "Transmission" in bsdf.inputs:
        bsdf.inputs["Transmission"].default_value = 0.92 if is_glassware_prop else 0.85

    if is_glassware_prop and "Alpha" in bsdf.inputs:
        # Grazing-angle Fresnel silhouette contour so clear crystal/glassware props (e.g. decanters,
        # wine glasses) render with a distinct visible rim silhouette in EEVEE instead of vanishing into walls.
        layer_wt = nt.nodes.new("ShaderNodeLayerWeight")
        layer_wt.name = "GlassProp_LayerWeight"
        layer_wt.inputs["Blend"].default_value = 0.35

        alpha_ramp = nt.nodes.new("ShaderNodeValToRGB")
        alpha_ramp.name = "GlassProp_SilhouetteRamp"
        alpha_ramp.color_ramp.elements[0].position = 0.08
        alpha_ramp.color_ramp.elements[0].color = (alpha, alpha, alpha, 1.0)
        alpha_ramp.color_ramp.elements[1].position = 0.82
        alpha_ramp.color_ramp.elements[1].color = (0.82, 0.82, 0.82, 1.0)
        nt.links.new(layer_wt.outputs["Fresnel"], alpha_ramp.inputs["Fac"])
        nt.links.new(alpha_ramp.outputs["Color"], bsdf.inputs["Alpha"])

    if wet_glass:
        # Subtle procedural rain streaks that preserve clear visibility of the exterior 3D facade
        tc = nt.nodes.new("ShaderNodeTexCoord")
        mapping = nt.nodes.new("ShaderNodeMapping")
        mapping.inputs["Scale"].default_value = (6.0, 22.0, 1.0)
        nt.links.new(tc.outputs["Generated"], mapping.inputs["Vector"])

        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.name = "WetGlass_DropletNoise"
        noise.inputs["Scale"].default_value = 42.0
        noise.inputs["Detail"].default_value = 3.0
        noise.inputs["Roughness"].default_value = 0.55
        nt.links.new(mapping.outputs["Vector"], noise.inputs["Vector"])

        color_ramp = nt.nodes.new("ShaderNodeValToRGB")
        color_ramp.color_ramp.elements[0].position = 0.55
        color_ramp.color_ramp.elements[0].color = (0.01, 0.01, 0.01, 1.0)
        color_ramp.color_ramp.elements[1].position = 0.85
        color_ramp.color_ramp.elements[1].color = (0.14, 0.14, 0.14, 1.0)
        nt.links.new(noise.outputs["Fac"], color_ramp.inputs["Fac"])
        nt.links.new(color_ramp.outputs["Color"], bsdf.inputs["Roughness"])

        bump = nt.nodes.new("ShaderNodeBump")
        bump.name = "WetGlass_Bump"
        bump.inputs["Strength"].default_value = 0.04
        bump.inputs["Distance"].default_value = 0.005
        nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    if hasattr(m, "surface_render_method"):
        m.surface_render_method = 'BLENDED'
    if hasattr(m, "blend_method"):
        m.blend_method = 'BLEND'
    if hasattr(m, "shadow_method"):
        m.shadow_method = 'NONE'
    return m


def unwrap_mesh(obj, density=0.5):
    """Applies object scale, enters edit mode, and projects UVs with specified texel density."""
    bpy.ops.object.select_all(action='DESELECT')
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=66.0, island_margin=0.02)
    bpy.ops.object.mode_set(mode='OBJECT')
    
    max_dim = max(obj.dimensions)
    if max_dim > 0.001:
        me = obj.data
        uv_layer = me.uv_layers.active
        if uv_layer:
            for loop in me.loops:
                uv = uv_layer.data[loop.index].uv
                uv.x *= max_dim * density
                uv.y *= max_dim * density


def unwrap_full_bleed_sheet(obj):
    """Assigns full [0, 1] upright, un-mirrored UVs onto the broad faces of a rectangular sheet or canvas."""
    if obj is None or getattr(obj, "type", None) != "MESH" or not getattr(obj, "data", None):
        return obj
    me = obj.data
    verts = getattr(me, "vertices", None)
    polys = getattr(me, "polygons", None)
    if not verts or not polys:
        return obj

    uv_layers = getattr(me, "uv_layers", None)
    if uv_layers is None:
        return obj
    uv_layer = getattr(uv_layers, "active", None)
    if uv_layer is None:
        if hasattr(uv_layers, "new"):
            uv_layer = uv_layers.new(name="UVMap")
            try:
                uv_layers.active = uv_layer
            except Exception:
                pass
        else:
            return obj
    uv_data = uv_layer.data

    xs = [v.co.x for v in verts]
    ys = [v.co.y for v in verts]
    zs = [v.co.z for v in verts]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    min_z, max_z = min(zs), max(zs)
    dx = max(1e-6, max_x - min_x)
    dy = max(1e-6, max_y - min_y)
    dz = max(1e-6, max_z - min_z)

    sx = abs(float(obj.scale.x))
    sy = abs(float(obj.scale.y))
    sz = abs(float(obj.scale.z))
    eff_x = dx * (sx if sx > 1e-6 else 1.0)
    eff_y = dy * (sy if sy > 1e-6 else 1.0)
    eff_z = dz * (sz if sz > 1e-6 else 1.0)

    if eff_y <= eff_x and eff_y <= eff_z:
        thin_axis = "Y"
    elif eff_z <= eff_x and eff_z <= eff_y:
        thin_axis = "Z"
    else:
        thin_axis = "X"

    for p in polys:
        n = p.normal
        for li in p.loop_indices:
            co = verts[me.loops[li].vertex_index].co
            if thin_axis == "Y":
                if n.y > 0.5:
                    uv = ((max_x - co.x) / dx, (co.z - min_z) / dz)
                elif n.y < -0.5:
                    uv = ((co.x - min_x) / dx, (co.z - min_z) / dz)
                else:
                    uv = (0.02, 0.02)
            elif thin_axis == "Z":
                if n.z > 0.5:
                    uv = ((co.x - min_x) / dx, (co.y - min_y) / dy)
                elif n.z < -0.5:
                    uv = ((max_x - co.x) / dx, (co.y - min_y) / dy)
                else:
                    uv = (0.02, 0.02)
            else:
                if n.x > 0.5:
                    uv = ((co.y - min_y) / dy, (co.z - min_z) / dz)
                elif n.x < -0.5:
                    uv = ((max_y - co.y) / dy, (co.z - min_z) / dz)
                else:
                    uv = (0.02, 0.02)
            uv_data[li].uv = uv
    return obj

def textured_mat(name, diffuse_path, normal_path=None, roughness_path=None, tint_color=None, scale=(1.0, 1.0, 1.0), box_projection=False, projection_blend=0.05, emit_strength=0.0, world_space=False):
    """Creates a material and maps diffuse, normal, and roughness image textures with optional color tint, scale, and triplanar box projection."""
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    
    if isinstance(scale, (int, float)):
        scale_vec = (float(scale), float(scale), float(scale))
    else:
        scale_vec = tuple(scale)
    mapping.inputs["Scale"].default_value = scale_vec

    if box_projection and world_space:
        geom = nt.nodes.new("ShaderNodeNewGeometry")
        nt.links.new(geom.outputs["Position"], mapping.inputs["Vector"])
    elif box_projection:
        nt.links.new(tc.outputs["Object"], mapping.inputs["Vector"])
    else:
        nt.links.new(tc.outputs["UV"], mapping.inputs["Vector"])
    
    def load_image(img_path):
        resolved_path = img_path
        if img_path.startswith("//"):
            rel = img_path[2:]
            candidates = []
            # 1. Active blend file directory
            if bpy.data.filepath:
                candidates.append(os.path.join(os.path.dirname(bpy.data.filepath), rel))
            # 2. Current working directory (e.g. session dir when running headless)
            candidates.append(os.path.join(os.getcwd(), rel))
            # 3. Main script directory if available
            if sys.argv and sys.argv[0]:
                candidates.append(os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), rel))
            # 4. Search upward from scene_lib.py (blender/sets/generator, blender/sets, blender, workspace root)
            curr = os.path.dirname(os.path.abspath(__file__))
            for _ in range(4):
                candidates.append(os.path.join(curr, rel))
                curr = os.path.dirname(curr)

            resolved_path = None
            for cand in candidates:
                cand_abs = os.path.abspath(cand)
                if os.path.exists(cand_abs):
                    resolved_path = cand_abs
                    break
            if not resolved_path:
                resolved_path = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), rel))
                print(f"TEXTURE_NOT_FOUND: {img_path} (Resolved: {resolved_path})")
                return None
            
        try:
            img = bpy.data.images.load(resolved_path, check_existing=True)
            try:
                if not img.packed_file:
                    img.pack()
            except Exception:
                pass
            return img
        except Exception as e:
            print(f"Error loading texture {img_path}: {e}")
            return None

    diffuse_img = load_image(diffuse_path)
    if diffuse_img:
        diff_tex = nt.nodes.new("ShaderNodeTexImage")
        diff_tex.image = diffuse_img
        if box_projection:
            diff_tex.projection = 'BOX'
            diff_tex.projection_blend = projection_blend
        nt.links.new(mapping.outputs["Vector"], diff_tex.inputs["Vector"])
        
        if tint_color:
            try:
                # Blender 4.0+ uses ShaderNodeMix with data_type='COLOR'
                mix = nt.nodes.new("ShaderNodeMix")
                mix.data_type = 'COLOR'
                mix.blend_type = 'MULTIPLY'
                mix.inputs["Factor"].default_value = 1.0
                mix.inputs["B"].default_value = tint_color
                nt.links.new(diff_tex.outputs["Color"], mix.inputs["A"])
                nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
            except Exception:
                try:
                    # Blender 3.x fallback
                    mix = nt.nodes.new("ShaderNodeMixRGB")
                    mix.blend_type = 'MULTIPLY'
                    mix.inputs["Fac"].default_value = 1.0
                    mix.inputs["Color2"].default_value = tint_color
                    nt.links.new(diff_tex.outputs["Color"], mix.inputs["Color1"])
                    nt.links.new(mix.outputs["Color"], bsdf.inputs["Base Color"])
                except Exception as me:
                    print(f"Warning: Failed to create tint mix node: {me}")
                    nt.links.new(diff_tex.outputs["Color"], bsdf.inputs["Base Color"])
        else:
            nt.links.new(diff_tex.outputs["Color"], bsdf.inputs["Base Color"])

        if emit_strength > 0:
            try:
                nt.links.new(diff_tex.outputs["Color"], bsdf.inputs["Emission Color"])
                if "Emission Strength" in bsdf.inputs:
                    bsdf.inputs["Emission Strength"].default_value = emit_strength
            except Exception as ee:
                print(f"Warning: Failed to link emission in textured_mat: {ee}")
        
    if normal_path:
        normal_img = load_image(normal_path)
        if normal_img:
            norm_tex = nt.nodes.new("ShaderNodeTexImage")
            norm_tex.image = normal_img
            norm_tex.image.colorspace_settings.name = 'Non-Color'
            if box_projection:
                norm_tex.projection = 'BOX'
                norm_tex.projection_blend = projection_blend
            norm_map = nt.nodes.new("ShaderNodeNormalMap")
            nt.links.new(mapping.outputs["Vector"], norm_tex.inputs["Vector"])
            nt.links.new(norm_tex.outputs["Color"], norm_map.inputs["Color"])
            nt.links.new(norm_map.outputs["Normal"], bsdf.inputs["Normal"])
            
    if roughness_path:
        roughness_img = load_image(roughness_path)
        if roughness_img:
            rough_tex = nt.nodes.new("ShaderNodeTexImage")
            rough_tex.image = roughness_img
            rough_tex.image.colorspace_settings.name = 'Non-Color'
            if box_projection:
                rough_tex.projection = 'BOX'
                rough_tex.projection_blend = projection_blend
            nt.links.new(mapping.outputs["Vector"], rough_tex.inputs["Vector"])
            nt.links.new(rough_tex.outputs["Color"], bsdf.inputs["Roughness"])
            
    return m

def link_to_coll(obj, coll):
    """Safely links an object to a target collection and unlinks it from all others."""
    if coll is None:
        coll = bpy.context.scene.collection
    elif isinstance(coll, str):
        coll_obj = bpy.data.collections.get(coll)
        if not coll_obj:
            coll_obj = bpy.data.collections.new(coll)
            bpy.context.scene.collection.children.link(coll_obj)
        coll = coll_obj
    if obj.name not in coll.objects:
        coll.objects.link(obj)
    for c in list(obj.users_collection):
        if c != coll:
            c.objects.unlink(obj)

VALID_ENTITY_KINDS = frozenset({
    "shell",
    "wall_mounted",
    "ceiling_mounted",
    "floor_standing",
    "surface_resting",
    "action_zone",
    "hero_prop",
    "internal_helper",
})


def resolve_entity_kind(obj) -> str | None:
    """Resolves structured entity_kind metadata on obj or its ancestor chain before falling back to None."""
    if obj is None:
        return None
    curr = obj
    visited = set()
    root = obj
    while curr is not None and id(curr) not in visited:
        visited.add(id(curr))
        ek = curr.get("entity_kind") if hasattr(curr, "get") else None
        if isinstance(ek, str) and ek in VALID_ENTITY_KINDS:
            return ek
        root = curr
        curr = getattr(curr, "parent", None)
    if hasattr(root, "get"):
        if bool(root.get("is_action_zone")):
            return "action_zone"
        if bool(root.get("is_hero_prop")) or bool(root.get("is_movable_prop")):
            return "hero_prop"
    colls = getattr(obj, "users_collection", None) or getattr(root, "users_collection", None) or []
    coll_names = [getattr(c, "name", "").lower() for c in colls]
    if any("07_exterior" in cn for cn in coll_names):
        return "internal_helper"
    if any("01_shell" in cn for cn in coll_names) and getattr(root, "parent", None) is None:
        return "shell"
    return None


def _infer_collection_entity_kind(target_coll, parent) -> str | None:
    if parent is not None or not target_coll:
        return None
    cname = target_coll if isinstance(target_coll, str) else getattr(target_coll, "name", "")
    if cname == "01_Shell":
        return "shell"
    if cname == "07_Exterior":
        return "internal_helper"
    return None


def cube(name, local_loc, scale, m=None, parent=None, coll=None, unwrap=False, density=1.0, collection=None, rotation=None, entity_kind=None, mat=None, material=None):
    """Creates a cube mesh primitive, assigns material/parent/collection, and optionally unwraps UVs."""
    target_coll = coll or collection
    target_mat = m or mat or material
    bpy.ops.mesh.primitive_cube_add(size=1.0)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale
    if target_mat:
        obj.data.materials.append(target_mat)
    if parent:
        obj.parent = parent
    obj.location = local_loc
    if rotation:
        obj.rotation_euler = rotation
    if target_coll:
        link_to_coll(obj, target_coll)
    if unwrap:
        if target_mat is not None and hasattr(target_mat, "get") and bool(target_mat.get("is_full_bleed_decal")):
            unwrap_full_bleed_sheet(obj)
        else:
            unwrap_mesh(obj, density=density)
    inferred_ek = entity_kind or _infer_collection_entity_kind(target_coll, parent)
    if inferred_ek:
        obj["entity_kind"] = str(inferred_ek)
    return obj

def cylinder(name, local_loc, radius, depth, m=None, parent=None, coll=None, collection=None, rotation=None, entity_kind=None, mat=None, material=None):
    """Creates a cylinder mesh primitive, assigns material/parent/collection, and optional rotation."""
    target_coll = coll or collection
    target_mat = m or mat or material
    bpy.ops.mesh.primitive_cylinder_add(radius=radius, depth=depth)
    obj = bpy.context.active_object
    obj.name = name
    if target_mat:
        obj.data.materials.append(target_mat)
    if parent:
        obj.parent = parent
    obj.location = local_loc
    if rotation:
        obj.rotation_euler = rotation
    if target_coll:
        link_to_coll(obj, target_coll)
    inferred_ek = entity_kind or _infer_collection_entity_kind(target_coll, parent)
    if inferred_ek:
        obj["entity_kind"] = str(inferred_ek)
    return obj

def camera(name, local_loc, target, focal_length=24.0, parent=None, coll=None, collection=None):
    """Creates a camera pointing at a target location, and assigns collection."""
    target_coll = coll or collection
    bpy.ops.object.camera_add(location=local_loc)
    obj = bpy.context.active_object
    obj.name = name
    obj.data.lens = focal_length
    if parent:
        obj.parent = parent
    direction = mathutils.Vector(target) - mathutils.Vector(local_loc)
    if direction.length > 1e-6:
        obj.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()
    if target_coll:
        link_to_coll(obj, target_coll)
    return obj

def add_light(name, type=None, location=(0, 0, 0), coll=None, light_type=None, rotation_euler=None, rotation=None, collection=None, target=None, **props):
    """Direct-data light creation to avoid duplicate datablocks, selection-state changes, and unlinking."""
    ltype = type or light_type or props.pop("type", "POINT")
    rot = rotation_euler if rotation_euler is not None else rotation
    data = bpy.data.lights.new(name, ltype)
    for k, v in props.items():
        if hasattr(data, k):
            setattr(data, k, v)
    obj = bpy.data.objects.new(name, data)
    obj.location = location
    if rot is not None:
        obj.rotation_euler = rot
    elif target is not None:
        try:
            aim_vec = mathutils.Vector(target) - mathutils.Vector(location)
            if getattr(aim_vec, "length", 0.0) > 1e-6:
                obj.rotation_euler = aim_vec.to_track_quat('-Z', 'Y').to_euler()
        except Exception:
            pass
    target_coll = coll or collection or bpy.data.collections.get("03_Lighting") or bpy.context.scene.collection
    link_to_coll(obj, target_coll)
    return obj


def add_motivated_zone_fill(
    name,
    zone_loc,
    target_face_z=1.55,
    light_loc=None,
    energy=36.0,
    color=(1.0, 0.72, 0.42),
    size=0.60,
    size_y=0.35,
    coll=None,
):
    """Creates a soft invisible AREA light aimed at an Action Zone's face height for motivated surface bounce or lamp spill."""
    zx, zy = float(zone_loc[0]), float(zone_loc[1])
    if light_loc is None:
        light_loc = (zx, zy + 0.55, max(0.75, float(target_face_z) - 0.35))
    lx, ly, lz = float(light_loc[0]), float(light_loc[1]), float(light_loc[2])
    dx, dy, dz = zx - lx, zy - ly, float(target_face_z) - lz
    rot = None
    if math.sqrt(dx * dx + dy * dy + dz * dz) > 1e-4:
        rot = mathutils.Vector((dx, dy, dz)).to_track_quat("-Z", "Y").to_euler()
    l_obj = add_light(
        name,
        "AREA",
        (lx, ly, lz),
        energy=energy,
        color=color,
        size=size,
        size_y=size_y,
        shape="RECTANGLE",
        rotation=rot,
        coll=coll,
    )
    if hasattr(l_obj, "visible_camera"):
        l_obj.visible_camera = False
    if hasattr(l_obj, "visible_glossy"):
        l_obj.visible_glossy = False
    return l_obj


def _obj_world_location_tuple(obj):
    mw = getattr(obj, "matrix_world", None)
    if mw is not None:
        if hasattr(mw, "to_translation"):
            tr = mw.to_translation()
            return (float(tr.x), float(tr.y), float(tr.z))
        if hasattr(mw, "translation"):
            tr = mw.translation
            return (float(tr.x), float(tr.y), float(tr.z))
    loc = getattr(obj, "location", (0.0, 0.0, 0.0))
    if hasattr(loc, "x"):
        return (float(loc.x), float(loc.y), float(loc.z))
    return (float(loc[0]), float(loc[1]), float(loc[2]))


def _light_world_aim_tuple(light_obj):
    mw = getattr(light_obj, "matrix_world", None)
    if mw is not None and hasattr(mw, "to_3x3"):
        rot_m = mw.to_3x3()
        v = rot_m @ mathutils.Vector((0.0, 0.0, -1.0))
        ln = math.sqrt(v.x * v.x + v.y * v.y + v.z * v.z)
        if ln > 1e-6:
            return (float(v.x / ln), float(v.y / ln), float(v.z / ln))
    rot = getattr(light_obj, "rotation_euler", None)
    if rot is not None:
        rx = float(rot[0])
        ry = float(rot[1])
        rz = float(rot[2])
        # Rotate (0, 0, -1) by XYZ Euler
        cx, sx = math.cos(rx), math.sin(rx)
        cy, sy = math.cos(ry), math.sin(ry)
        cz, sz = math.cos(rz), math.sin(rz)
        vx, vy, vz = 0.0, sx, -cx
        vx2 = vx * cy + vz * sy
        vz2 = -vx * sy + vz * cy
        vy2 = vy
        fx = vx2 * cz - vy2 * sz
        fy = vx2 * sz + vy2 * cz
        fz = vz2
        ln = math.sqrt(fx * fx + fy * fy + fz * fz)
        if ln > 1e-6:
            return (fx / ln, fy / ln, fz / ln)
    return (0.0, 0.0, -1.0)


def compute_action_zone_face_irradiance(zone_obj, lights):
    """Analytically estimates face-level irradiance and frontal/overhead ratio for an Action Zone."""
    zx, zy, zz = _obj_world_location_tuple(zone_obj)
    posture = str(zone_obj.get("posture") or "").strip().lower() if hasattr(zone_obj, "get") else ""
    tags = str(zone_obj.get("archetype_tags") or "").lower() if hasattr(zone_obj, "get") else ""
    spz_raw = zone_obj.get("seat_pan_z") if hasattr(zone_obj, "get") else None
    if posture in ("standing", "leaning"):
        is_seated = False
    else:
        is_seated = (spz_raw is not None) or ("seated" in posture) or ("sitting" in posture) or ("seated" in tags) or ("sitting" in tags)
    if is_seated:
        face_z = (float(spz_raw) + 0.74) if spz_raw is not None else 1.22
    else:
        face_z = zz + 1.60

    if hasattr(zone_obj, "get") and zone_obj.get("facing_deg") is not None:
        rad = math.radians(float(zone_obj.get("facing_deg")))
        fwd_x, fwd_y = math.sin(rad), math.cos(rad)
    elif hasattr(zone_obj, "get") and zone_obj.get("yaw_deg") is not None:
        rad = math.radians(float(zone_obj.get("yaw_deg")))
        fwd_x, fwd_y = -math.sin(rad), math.cos(rad)
    else:
        rot_z = float(getattr(zone_obj, "rotation_euler", (0.0, 0.0, 0.0))[2])
        fwd_x, fwd_y = -math.sin(rot_z), math.cos(rot_z)

    face_irradiance = 0.0
    total_irradiance = 0.0

    for light_obj in lights or ():
        data = getattr(light_obj, "data", None)
        if data is None:
            continue
        ltype = getattr(data, "type", "POINT")
        energy = float(getattr(data, "energy", 0.0) or 0.0)
        if energy <= 0.0:
            continue

        col = getattr(data, "color", (1.0, 1.0, 1.0))
        luma = 0.2126 * float(col[0]) + 0.7152 * float(col[1]) + 0.0722 * float(col[2])
        if ltype == "SUN":
            aim_x, aim_y, aim_z = _light_world_aim_tuple(light_obj)
            ux, uy, uz = -aim_x, -aim_y, -aim_z
            if uz <= 0.0:
                continue
            raw_e = energy * luma
            total_irradiance += raw_e
            horiz_len = math.sqrt(ux * ux + uy * uy)
            horiz_cos = math.sqrt(max(0.0, 1.0 - uz * uz))
            if horiz_len > 1e-4:
                uhx, uhy = ux / horiz_len, uy / horiz_len
                front_dot = uhx * fwd_x + uhy * fwd_y
                front_w = max(0.35, 0.55 + 0.45 * front_dot)
            else:
                front_w = 0.0
            face_irradiance += raw_e * horiz_cos * front_w
            continue
        lx, ly, lz = _obj_world_location_tuple(light_obj)
        vx, vy, vz = lx - zx, ly - zy, lz - face_z
        raw_dist = math.sqrt(vx * vx + vy * vy + vz * vz)
        if raw_dist < 1e-4:
            continue
        dist = max(0.25, raw_dist)
        ux, uy, uz = vx / raw_dist, vy / raw_dist, vz / raw_dist

        aim_x, aim_y, aim_z = _light_world_aim_tuple(light_obj)
        dot_to_face = max(-1.0, min(1.0, aim_x * (-ux) + aim_y * (-uy) + aim_z * (-uz)))

        if ltype == "SPOT":
            half_angle = max(1e-3, float(getattr(data, "spot_size", math.radians(45.0)) or math.radians(45.0)) * 0.5)
            ang = math.acos(dot_to_face)
            if ang >= half_angle:
                emit_factor = 0.0
            else:
                blend = max(0.0, min(1.0, float(getattr(data, "spot_blend", 0.15) or 0.15)))
                inner_angle = half_angle * (1.0 - blend)
                if ang <= inner_angle or half_angle - inner_angle <= 1e-6:
                    emit_factor = 1.0
                else:
                    emit_factor = max(0.0, 1.0 - (ang - inner_angle) / (half_angle - inner_angle))
        elif ltype == "AREA":
            emit_factor = max(0.0, dot_to_face)
        else:
            emit_factor = 1.0

        if emit_factor <= 0.0:
            continue

        raw_e = (energy * luma * emit_factor) / (4.0 * math.pi * dist * dist)
        total_irradiance += raw_e

        horiz_len = math.sqrt(ux * ux + uy * uy)
        horiz_cos = math.sqrt(max(0.0, 1.0 - uz * uz))
        if horiz_len > 1e-4:
            uhx, uhy = ux / horiz_len, uy / horiz_len
            front_dot = uhx * fwd_x + uhy * fwd_y
            front_w = max(0.15, 0.55 + 0.45 * front_dot)
        else:
            front_w = 0.0
        face_irradiance += raw_e * horiz_cos * front_w

    frontal_ratio = (face_irradiance / total_irradiance) if total_irradiance > 1e-6 else 0.0
    return {
        "face_irradiance": round(face_irradiance, 4),
        "total_irradiance": round(total_irradiance, 4),
        "frontal_ratio": round(frontal_ratio, 4),
        "face_z": round(face_z, 3),
    }


def _collect_active_interior_lights(objects=None):
    objs = list(bpy.data.objects if objects is None else objects)
    has_ceiling = any(
        getattr(o, "type", None) == "MESH" and "ceiling" in getattr(o, "name", "").lower()
        for o in objs
    )
    active_lights = []
    for obj in objs:
        if getattr(obj, "type", None) != "LIGHT":
            continue
        data = getattr(obj, "data", None)
        if data is None:
            continue
        ltype = getattr(data, "type", None)
        if ltype == "SUN" and has_ceiling:
            continue
        if getattr(obj, "hide_render", False):
            continue
        if float(getattr(data, "energy", 0.0) or 0.0) <= 0.0:
            continue
        colls = getattr(obj, "users_collection", ()) or ()
        if ltype != "SUN" and any("exterior" in c.name.lower() or "07_" in c.name for c in colls):
            continue
        if colls and all(getattr(c, "hide_render", False) for c in colls):
            continue
        active_lights.append(obj)
    return active_lights


def audit_action_zone_face_lighting(
    zones=None,
    lights=None,
    min_face_irradiance=0.80,
    min_frontal_ratio=0.22,
):
    """Checks that every Action Zone receives readable motivated lighting at face height."""
    if zones is None:
        zones = [
            obj for obj in bpy.data.objects
            if hasattr(obj, "get") and obj.get("is_action_zone") is True
        ]
    if not zones:
        return []

    if lights is None:
        lights = _collect_active_interior_lights()
    if not lights:
        return []

    audit_warnings = []
    for zone_obj in zones:
        metrics = compute_action_zone_face_irradiance(zone_obj, lights)
        zname = getattr(zone_obj, "name", "action_zone")
        if metrics["face_irradiance"] < min_face_irradiance:
            audit_warnings.append(
                f"ACTION_ZONE_DARK_FACE_WARNING: Action zone '{zname}' has insufficient face-level illumination "
                f"(face_irradiance={metrics['face_irradiance']:.2f} < {min_face_irradiance:.2f} at Z={metrics['face_z']:.2f}m). "
                f"Add a motivated practical fixture (lamp, sconce, bar/desk bounce) illuminating this zone's face height."
            )
        elif metrics["total_irradiance"] >= 2.0 and metrics["frontal_ratio"] < min_frontal_ratio:
            audit_warnings.append(
                f"ACTION_ZONE_TOPDOWN_SHADOW_WARNING: Action zone '{zname}' is lit almost exclusively from straight overhead "
                f"(frontal_ratio={metrics['frontal_ratio']:.2f} < {min_frontal_ratio:.2f}). "
                f"Add a motivated angled practical or soft surface bounce (25-55 deg off-vertical) so actor faces are not trapped in top-down shadow."
            )
    return audit_warnings

def add_empty(name, location, coll=None, parent=None, empty_display_type='PLAIN_AXES', **props):
    """Direct-data Empty/Anchor creation."""
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_type = empty_display_type
    obj.location = location
    for k, v in props.items():
        obj[k] = v
    if "entity_kind" not in props:
        if props.get("is_action_zone"):
            obj["entity_kind"] = "action_zone"
        elif props.get("is_hero_prop") or props.get("is_movable_prop"):
            obj["entity_kind"] = "hero_prop"
        elif parent is None and str(name).lower().endswith(("_anchor", "_helper")):
            obj["entity_kind"] = "internal_helper"
    if parent:
        obj.parent = parent
    link_to_coll(obj, coll)
    return obj

def get_assets_dir() -> str:
    """Resolves the directory containing GLB assets."""
    assets_dir = os.environ.get("SCENE_ASSETS_DIR")
    if assets_dir and os.path.isdir(assets_dir):
        return assets_dir
    current = os.path.dirname(os.path.abspath(__file__))
    while True:
        candidate_assets = os.path.join(current, "blender", "assets")
        if os.path.isdir(candidate_assets):
            return candidate_assets
        candidate_direct = os.path.join(current, "assets")
        if os.path.isdir(candidate_direct) and os.path.basename(current) == "blender":
            return candidate_direct
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    lib_dir = os.path.dirname(os.path.abspath(__file__))
    blender_dir = os.path.dirname(os.path.dirname(lib_dir))
    return os.path.join(blender_dir, "assets")

_ASSET_CATALOG_CACHE = None

def get_catalog_asset_entry(filename: str) -> dict:
    """Loads and caches asset metadata from asset_catalog.json for a given filename."""
    global _ASSET_CATALOG_CACHE
    if _ASSET_CATALOG_CACHE is None:
        _ASSET_CATALOG_CACHE = {}
        try:
            catalog_path = os.path.join(get_assets_dir(), "asset_catalog.json")
            if os.path.isfile(catalog_path):
                with open(catalog_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for entry in data.get("assets", []):
                        fn = entry.get("filename")
                        if fn:
                            _ASSET_CATALOG_CACHE[fn.lower()] = entry
        except Exception as e:
            print(f"Warning: could not load asset_catalog.json: {e}")
    return _ASSET_CATALOG_CACHE.get(str(filename).lower(), {})

def _mesh_world_z_extents(o):
    """Returns (min_z, max_z) in world space using vertices when available, falling back to bound_box."""
    data = getattr(o, "data", None)
    verts = getattr(data, "vertices", None) if data is not None else None
    if verts is not None and len(verts) > 0:
        try:
            import numpy as np
            n = len(verts)
            co = np.empty(n * 3, dtype=np.float64)
            verts.foreach_get("co", co)
            co = co.reshape(n, 3)
            mw = np.array(o.matrix_world, dtype=np.float64)
            wz = co @ mw[2, :3] + mw[2, 3]
            return float(wz.min()), float(wz.max())
        except Exception:
            pass
    bb = getattr(o, "bound_box", None)
    if not bb:
        return None
    zs = [(o.matrix_world @ mathutils.Vector(corner)).z for corner in bb]
    return (min(zs), max(zs)) if zs else None


def get_object_top_z(obj_or_name) -> float:
    """Returns the maximum world-space Z coordinate of an object or its child meshes.
    
    Use this to anchor props, lamps, and equipment precisely on top of tables, desks,
    shelves, or countertops without clipping into the surface.
    """
    if isinstance(obj_or_name, str):
        obj = bpy.data.objects.get(obj_or_name)
    else:
        obj = obj_or_name
    if not obj:
        return 0.0
    try:
        bpy.context.view_layer.update()
    except Exception:
        pass
    max_z = -1e9
    found = False
    objs_to_check = [obj] + list(obj.children_recursive)
    for o in objs_to_check:
        if o.type == 'MESH':
            ext = _mesh_world_z_extents(o)
            if ext is not None and ext[1] > max_z:
                max_z = ext[1]
                found = True
    return max_z if found else obj.location.z

def get_object_bottom_z(obj_or_name) -> float:
    """Returns the lowest world-space Z coordinate of all mesh geometry within obj_or_name and its descendants."""
    if isinstance(obj_or_name, str):
        obj = bpy.data.objects.get(obj_or_name)
    else:
        obj = obj_or_name
    if not obj:
        return 0.0
    try:
        bpy.context.view_layer.update()
    except Exception:
        pass
    min_z = 1e9
    found = False
    objs_to_check = [obj] + list(obj.children_recursive)
    for o in objs_to_check:
        if o.type == 'MESH':
            ext = _mesh_world_z_extents(o)
            if ext is not None and ext[0] < min_z:
                min_z = ext[0]
                found = True
    return min_z if found else obj.location.z

def get_object_xy_bounds(obj_or_name):
    """Returns composite world-space (min_x, max_x, min_y, max_y) across obj and its mesh descendants, or None."""
    obj = bpy.data.objects.get(obj_or_name) if isinstance(obj_or_name, str) else obj_or_name
    if obj is None:
        return None
    objs = [obj] + list(getattr(obj, "children_recursive", ()))
    meshes = [o for o in objs if getattr(o, "type", None) == "MESH" and getattr(o, "bound_box", None)]
    if not meshes:
        meshes = [o for o in objs if getattr(o, "type", None) is None and getattr(o, "bound_box", None)]
    xs, ys = [], []
    for m in meshes:
        mw = getattr(m, "matrix_world", None)
        for v in m.bound_box:
            vec = mathutils.Vector(v)
            wv = (mw @ vec) if mw is not None else vec
            xs.append(float(wv.x))
            ys.append(float(wv.y))
    if not xs:
        return None
    return (min(xs), max(xs), min(ys), max(ys))


def _set_world_location(obj, wx: float, wy: float, wz: float):
    """Sets obj.location so its world-space translation equals (wx, wy, wz)."""
    parent = getattr(obj, "parent", None)
    if parent is not None:
        pmw = getattr(parent, "matrix_world", None)
        if pmw is not None and hasattr(pmw, "inverted"):
            local_vec = pmw.inverted() @ mathutils.Vector((wx, wy, wz))
            obj.location = (float(local_vec.x), float(local_vec.y), float(local_vec.z))
            return
    obj.location = (float(wx), float(wy), float(wz))


def _resolve_surface_mesh_target(surf):
    """Returns the resting shelf sub-mesh for compound architecture roots (e.g. fireplace mantel)."""
    if surf is None:
        return None
    getter = getattr(surf, "get", None)
    if callable(getter) and getter("arch_kind") == "fireplace":
        candidates = list(getattr(surf, "children_recursive", None) or getattr(surf, "children", ()))
        for ch in candidates:
            if getattr(ch, "type", None) == "MESH" and str(getattr(ch, "name", "")).lower().endswith("_mantel"):
                return ch
    return surf


def get_surface_xy_bounds(surf):
    """Returns usable resting surface world-space (min_x, max_x, min_y, max_y).

    For compound fireplaces, returns only the exposed mantel ledge in front of the chimney breast.
    """
    if surf is None:
        return None
    getter = getattr(surf, "get", None)
    if callable(getter) and getter("arch_kind") == "fireplace":
        mantel = _resolve_surface_mesh_target(surf)
        if mantel is not surf and mantel is not None:
            shelf_y = getter("mantel_shelf_local_y")
            if isinstance(shelf_y, (list, tuple)) and len(shelf_y) == 2:
                try:
                    y_front, y_back = float(shelf_y[0]), float(shelf_y[1])
                    if y_back > y_front + 0.02:
                        mw = getattr(surf, "matrix_world", None)
                        if mw is not None:
                            half_w = 0.0
                            for v in mantel.bound_box:
                                lv = mw.inverted() @ (mantel.matrix_world @ mathutils.Vector(v))
                                half_w = max(half_w, abs(float(lv.x)))
                            if half_w > 0.05:
                                mantel_z = float(getter("surface_top_z") or 0.0)
                                corners = [
                                    mw @ mathutils.Vector((-half_w, y_front, mantel_z)),
                                    mw @ mathutils.Vector((half_w, y_front, mantel_z)),
                                    mw @ mathutils.Vector((-half_w, y_back, mantel_z)),
                                    mw @ mathutils.Vector((half_w, y_back, mantel_z)),
                                ]
                                xs = [float(p.x) for p in corners]
                                ys = [float(p.y) for p in corners]
                                return (min(xs), max(xs), min(ys), max(ys))
                except Exception:
                    pass
            return get_object_xy_bounds(mantel)
    return get_object_xy_bounds(_resolve_surface_mesh_target(surf))


def place_on_surface(prop_obj, surface_obj, offset_xy=(0.0, 0.0), z_padding=0.001, face_target=None, edge_inset=0.04):
    """Positions prop_obj on top of surface_obj in world space at surface XY center + offset_xy,
    adjusting for prop's bottom bounds so its base rests at top_z + z_padding and clamping
    composite prop XY bounds inside surface_obj's footprint respecting edge_inset.

    If face_target is provided, orients prop_obj to face face_target."""
    prop = bpy.data.objects.get(prop_obj) if isinstance(prop_obj, str) else prop_obj
    surf = bpy.data.objects.get(surface_obj) if isinstance(surface_obj, str) else surface_obj
    geom_surf = _resolve_surface_mesh_target(surf) if surf is not None else None
    mesh_top_z = get_object_top_z(geom_surf if geom_surf is not None else surface_obj)
    top_z = mesh_top_z
    if geom_surf is surf and surf is not None:
        getter = getattr(surf, "get", None)
        explicit_top = getter("surface_top_z") if callable(getter) else None
        if isinstance(explicit_top, (int, float)) and float(explicit_top) < mesh_top_z:
            top_z = float(explicit_top)
    s_xy = get_surface_xy_bounds(surf) if surf is not None else None
    if s_xy is not None:
        sx = (s_xy[0] + s_xy[1]) / 2.0
        sy = (s_xy[2] + s_xy[3]) / 2.0
    elif surf is not None:
        mw = getattr(surf, "matrix_world", None)
        if mw is not None and hasattr(mw, "to_translation"):
            t = mw.to_translation()
            sx, sy = float(t.x), float(t.y)
        else:
            sx, sy = float(surf.location.x), float(surf.location.y)
    else:
        sx, sy = 0.0, 0.0

    if prop:
        prop_bottom = get_object_bottom_z(prop)
        if getattr(prop, "parent", None) is not None and hasattr(getattr(prop, "matrix_world", None), "to_translation"):
            cur_wz = float(prop.matrix_world.to_translation().z)
            bottom_offset = cur_wz - prop_bottom
        else:
            bottom_offset = prop.location.z - prop_bottom
        target_wx = sx + float(offset_xy[0])
        target_wy = sy + float(offset_xy[1])
        target_wz = top_z + bottom_offset + z_padding
        _set_world_location(prop, target_wx, target_wy, target_wz)
        if surf is not None:
            prop["support_object"] = surf.name
        if prop.get("entity_kind") != "hero_prop":
            prop["entity_kind"] = "surface_resting"
        if face_target is not None:
            orient_to_face(prop, face_target)
        try:
            bpy.context.view_layer.update()
        except Exception:
            pass
        if edge_inset is not None and s_xy is not None:
            p_xy = get_object_xy_bounds(prop)
            if p_xy is not None:
                s_min_x, s_max_x, s_min_y, s_max_y = s_xy
                p_min_x, p_max_x, p_min_y, p_max_y = p_xy
                sw, sd = s_max_x - s_min_x, s_max_y - s_min_y
                pw, pd = p_max_x - p_min_x, p_max_y - p_min_y
                dx, dy = 0.0, 0.0
                if sw > pw:
                    inset_x = min(max(0.0, float(edge_inset)), (sw - pw) * 0.5)
                    if p_min_x < s_min_x + inset_x:
                        dx = (s_min_x + inset_x) - p_min_x
                    elif p_max_x > s_max_x - inset_x:
                        dx = (s_max_x - inset_x) - p_max_x
                if sd > pd:
                    inset_y = min(max(0.0, float(edge_inset)), (sd - pd) * 0.5)
                    if p_min_y < s_min_y + inset_y:
                        dy = (s_min_y + inset_y) - p_min_y
                    elif p_max_y > s_max_y - inset_y:
                        dy = (s_max_y - inset_y) - p_max_y
                if dx != 0.0 or dy != 0.0:
                    _set_world_location(prop, target_wx + dx, target_wy + dy, target_wz)
                    try:
                        bpy.context.view_layer.update()
                    except Exception:
                        pass
    return prop


def _infer_glb_entity_kind(filename: str, meta: dict, local_loc, collection_name: str, parent, explicit_kind=None) -> str | None:
    if explicit_kind:
        return str(explicit_kind)
    if parent is not None:
        return None
    cname = str(collection_name or "")
    if cname == "01_Shell":
        return "shell"
    if cname == "07_Exterior":
        return "internal_helper"
    cat = str((meta or {}).get("category", "")).lower()
    tags_l = [str(t).lower() for t in (meta or {}).get("tags", [])]
    fn_l = str(filename or "").lower()
    if "ceiling" in tags_l or fn_l.startswith("ceiling_"):
        return "ceiling_mounted"
    if "wall" in tags_l or cat == "wall_decor" or any(k in fn_l for k in ("clock", "outlet", "vent_grille", "corkboard", "evidence_board", "window_blinds")):
        return "wall_mounted"
    if cat in ("seating", "table", "storage", "bed", "appliance"):
        return "floor_standing"
    if isinstance(local_loc, (list, tuple)) and len(local_loc) >= 3 and float(local_loc[2]) <= 0.05:
        return "floor_standing"
    return "surface_resting"


def import_glb_asset(filename, name, local_loc, rotation_z=0.0, scale=1.0, collection_name="04_Furniture", parent=None, face_target=None, entity_kind=None):
    assets_dir = get_assets_dir()
    glb_path = os.path.join(assets_dir, filename)
    
    coll = bpy.data.collections.get(collection_name)
    if not coll:
        coll = bpy.data.collections.new(collection_name)
        bpy.context.scene.collection.children.link(coll)
        
    proto_coll = bpy.data.collections.get("_Prototypes")
    if not proto_coll:
        proto_coll = bpy.data.collections.new("_Prototypes")
        
    pre_import_objs = set(bpy.data.objects.keys())
    try:
        if not os.path.exists(glb_path):
            raise FileNotFoundError(f"Asset file not found: {glb_path}")
        bpy.ops.import_scene.gltf(filepath=glb_path)
    except Exception as e:
        print(f"ASSET_FALLBACK_PROXY: {filename} - Error: {e}")
        proxy_mat = mat("ProxyMat", (0.2, 0.5, 0.8, 1.0))
        p = cube(f"Proxy_{name}", local_loc, (1.0, 1.0, 1.0), proxy_mat, parent, coll)
        if face_target is not None:
            orient_to_face(p, face_target)
        p["asset_file"] = filename
        meta = get_catalog_asset_entry(filename)
        inferred_ek = _infer_glb_entity_kind(filename, meta, local_loc, collection_name, parent, entity_kind)
        if inferred_ek:
            p["entity_kind"] = inferred_ek
        if meta.get("directional"):
            p["directional"] = True
            p["front_axis"] = meta.get("front_axis", "-Y")
            p["operator_face"] = meta.get("front_axis", "-Y")
        if meta.get("category") == "table" and "desk" in meta.get("tags", []):
            p["is_desk"] = True
            p["operator_face"] = meta.get("front_axis", "-Y")
        return p
        
    post_import_objs = set(bpy.data.objects.keys())
    imported_objs = [bpy.data.objects[obj_name] for obj_name in (post_import_objs - pre_import_objs)]
    new_objs = imported_objs
    
    if not imported_objs:
        print(f"ASSET_FALLBACK_PROXY: {filename} - No objects imported")
        proxy_mat = mat("ProxyMat", (0.2, 0.5, 0.8, 1.0))
        p = cube(f"Proxy_{name}", local_loc, (1.0, 1.0, 1.0), proxy_mat, parent, coll)
        if face_target is not None:
            orient_to_face(p, face_target)
        p["asset_file"] = filename
        meta = get_catalog_asset_entry(filename)
        inferred_ek = _infer_glb_entity_kind(filename, meta, local_loc, collection_name, parent, entity_kind)
        if inferred_ek:
            p["entity_kind"] = inferred_ek
        if meta.get("directional"):
            p["directional"] = True
            p["front_axis"] = meta.get("front_axis", "-Y")
            p["operator_face"] = meta.get("front_axis", "-Y")
        if meta.get("category") == "table" and "desk" in meta.get("tags", []):
            p["is_desk"] = True
            p["operator_face"] = meta.get("front_axis", "-Y")
        return p
        
    for obj in imported_objs:
        obj.use_fake_user = True
        for c in list(obj.users_collection):
            c.objects.unlink(obj)
        proto_coll.objects.link(obj)
        
    roots = [obj for obj in new_objs if obj.parent not in new_objs]
    
    parent_empty = bpy.data.objects.new(name, None)
    link_to_coll(parent_empty, coll)
    
    for obj in new_objs:
        link_to_coll(obj, coll)
        
    for r in roots:
        r.parent = parent_empty
        r.matrix_parent_inverse.identity()
        
    if parent and not isinstance(parent, str):
        try:
            parent_empty.parent = parent
            parent_empty.matrix_parent_inverse.identity()
        except Exception as pe:
            print(f"Warning failed to parent {name} to {parent}: {pe}")
        
    meta = get_catalog_asset_entry(filename)
    effective_scale = scale
    if isinstance(scale, (int, float)) and abs(float(scale) - 1.0) < 1e-6 and meta.get("recommended_scale"):
        effective_scale = float(meta["recommended_scale"])

    parent_empty.location = local_loc
    parent_empty.rotation_euler = (0.0, 0.0, math.radians(rotation_z))
    if face_target is not None:
        orient_to_face(parent_empty, face_target)
    if isinstance(effective_scale, (tuple, list)):
        parent_empty.scale = (float(effective_scale[0]), float(effective_scale[1]), float(effective_scale[2]))
    else:
        parent_empty.scale = (float(effective_scale), float(effective_scale), float(effective_scale))
        
    bpy.context.view_layer.update()
    try:
        parent_empty["surface_top_z"] = get_object_top_z(parent_empty)
    except Exception:
        pass
    parent_empty["asset_file"] = filename
    inferred_ek = _infer_glb_entity_kind(filename, meta, local_loc, collection_name, parent, entity_kind)
    if inferred_ek:
        parent_empty["entity_kind"] = inferred_ek
    if meta.get("directional"):
        parent_empty["directional"] = True
        front_axis = meta.get("front_axis", "-Y")
        parent_empty["front_axis"] = front_axis
        parent_empty["operator_face"] = front_axis
    if meta.get("category") == "table" and "desk" in meta.get("tags", []):
        tags = [str(t).lower() for t in meta.get("tags", [])]
        if not any(ign in tags for ign in ('lamp', 'light', 'phone', 'clock', 'fan', 'mat', 'organizer', 'tray', 'computer', 'monitor')):
            parent_empty["is_desk"] = True
            parent_empty["operator_face"] = meta.get("front_axis", "-Y")
    return parent_empty

def setup_collections():
    """Creates and links the standard 01_Shell to 08_Dynamic_Props collections, returning a dict of them."""
    col_names = [
        "01_Shell",
        "02_Architecture",
        "03_Lighting",
        "04_Furniture",
        "05_Camera",
        "06_Markers",
        "07_Exterior",
        "08_Dynamic_Props",
    ]
    cols = {}
    for name in col_names:
        col = bpy.data.collections.get(name)
        if not col:
            col = bpy.data.collections.new(name)
            bpy.context.scene.collection.children.link(col)
        cols[name] = col

    # Coordinated Lighting subcollections
    lighting_col = cols["03_Lighting"]
    for sub in ["Lighting_Shared", "Lighting_Day", "Lighting_Night"]:
        sub_col = bpy.data.collections.get(sub)
        if not sub_col:
            sub_col = bpy.data.collections.new(sub)
            lighting_col.children.link(sub_col)
        cols[sub] = sub_col

    return cols


def apply_screen_texture(monitor_obj_or_name, texture_path, emit_strength=3.2):
    """Applies an emissive PBR screen texture (e.g. FFT waterfall, terminal UI, surveillance feed)
    to a monitor asset and automatically remaps its screen polygon UV coordinates to fit right-side up.
    
    Args:
        monitor_obj_or_name: The Blender object or object name for the monitor/display.
        texture_path: Blender-relative texture path (e.g. "//textures/monitor_spectral_fft.png").
        emit_strength: Emission strength for the screen material.
    
    Returns:
        The created screen material, or None if the object was not found.
    """
    if not bpy:
        return None
    if isinstance(monitor_obj_or_name, str):
        mon_obj = bpy.data.objects.get(monitor_obj_or_name)
    else:
        mon_obj = monitor_obj_or_name
    if not mon_obj:
        print(f"[apply_screen_texture] Object '{monitor_obj_or_name}' not found.")
        return None

    m_screen = textured_mat("Mat_ScreenDisplay", texture_path, box_projection=False, emit_strength=emit_strength)
    candidates = [mon_obj] + list(mon_obj.children_recursive)
    applied = False

    for o in candidates:
        if o.type == 'MESH' and o.data:
            for idx, slot_mat in enumerate(o.data.materials):
                slot_name = slot_mat.name.lower() if slot_mat else ""
                if any(kw in slot_name for kw in ("screen", "display", "monitor", "crt", "lcd")):
                    o.data.materials[idx] = m_screen
                    applied = True
                    # Remap UV coordinates of the screen polygons
                    me = o.data
                    if me.uv_layers.active:
                        uv_layer = me.uv_layers.active.data
                        screen_polys = [p for p in me.polygons if p.material_index == idx]
                        if screen_polys:
                            screen_vi = set(vi for p in screen_polys for vi in p.vertices)
                            min_x = min(me.vertices[vi].co.x for vi in screen_vi)
                            max_x = max(me.vertices[vi].co.x for vi in screen_vi)
                            min_z = min(me.vertices[vi].co.z for vi in screen_vi)
                            max_z = max(me.vertices[vi].co.z for vi in screen_vi)
                            dx = max_x - min_x
                            dz = max_z - min_z
                            if dx > 0 and dz > 0:
                                for p in screen_polys:
                                    for li in p.loop_indices:
                                        vi = me.loops[li].vertex_index
                                        co = me.vertices[vi].co
                                        u = (co.x - min_x) / dx
                                        v = (co.z - min_z) / dz
                                        uv_layer[li].uv = (u, v)

    if applied:
        print(f"[apply_screen_texture] Successfully applied '{texture_path}' to '{mon_obj.name}' screen mesh.")
    else:
        print(f"[apply_screen_texture] Warning: No screen material slot found on '{mon_obj.name}'.")
    return m_screen


def configure_eevee_renderer(resolution_x=1920, resolution_y=1080):
    """Sets EEVEE render parameters safely across Blender versions."""
    scene = bpy.context.scene
    try:
        scene.render.engine = 'BLENDER_EEVEE'
    except TypeError:
        try:
            scene.render.engine = 'BLENDER_EEVEE_NEXT'
        except TypeError:
            pass
            
    scene.render.resolution_x = resolution_x
    scene.render.resolution_y = resolution_y
    
    # Configure EEVEE Next raytracing/volumetric lighting and backup features
    try:
        scene.eevee.use_raytracing = True
    except AttributeError:
        pass
    try:
        scene.eevee.use_volumetric_lighting = True
    except AttributeError:
        pass

    # Configure Color Management for AgX (fallback to Filmic)
    try:
        scene.view_settings.view_transform = 'AgX'
    except Exception:
        try:
            scene.view_settings.view_transform = 'Filmic'
        except Exception:
            pass

def configure_cycles_renderer(resolution_x=1920, resolution_y=1080, samples=128, use_denoising=True):
    """Sets Cycles render parameters with GPU OptiX acceleration and denoising."""
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.render.resolution_x = resolution_x
    scene.render.resolution_y = resolution_y
    scene.cycles.device = 'GPU'
    
    # Configure GPU / OptiX compute devices via get_devices_for_type (avoids deprecated get_devices() which probes ONEAPI and segfaults in libze_loader)
    try:
        prefs = bpy.context.preferences
        cprefs = prefs.addons['cycles'].preferences
        for compute_type in ('OPTIX', 'CUDA'):
            try:
                cprefs.compute_device_type = compute_type
                devices = cprefs.get_devices_for_type(compute_type)
                found_gpu = False
                for device in devices:
                    if device.type == compute_type:
                        device.use = True
                        found_gpu = True
                    else:
                        device.use = False
                if found_gpu:
                    scene.cycles.device = 'GPU'
                    break
            except Exception:
                continue
    except Exception as e:
        print(f"[configure_cycles_renderer] Note: GPU configuration warning: {e}")

    scene.cycles.samples = samples
    scene.cycles.preview_samples = min(32, samples)
    if use_denoising:
        scene.cycles.use_denoising = True
        try:
            scene.cycles.denoiser = 'OPTIX'
        except Exception:
            try:
                scene.cycles.denoiser = 'OPENIMAGEDENOISE'
            except Exception:
                pass

    # Configure Color Management for AgX (fallback to Filmic)
    try:
        scene.view_settings.view_transform = 'AgX'
    except Exception:
        try:
            scene.view_settings.view_transform = 'Filmic'
        except Exception:
            pass

def boolean_cutout(target_obj, brush_obj, mode='DIFFERENCE', hide_brush=True):
    """Applies a Boolean modifier to target_obj using brush_obj, optionally hiding the brush."""
    import bpy
    active_orig = bpy.context.view_layer.objects.active
    selected_objs = list(bpy.context.selected_objects)
    
    # Safely apply scale to target
    try:
        bpy.ops.object.select_all(action='DESELECT')
        target_obj.select_set(True)
        bpy.context.view_layer.objects.active = target_obj
        bpy.ops.object.transform_apply(scale=True)
    except Exception as e:
        print(f"Warning: Could not apply scale to target {target_obj.name}: {e}")
        
    # Safely apply scale to brush
    try:
        bpy.ops.object.select_all(action='DESELECT')
        brush_obj.select_set(True)
        bpy.context.view_layer.objects.active = brush_obj
        bpy.ops.object.transform_apply(scale=True)
    except Exception as e:
        print(f"Warning: Could not apply scale to brush {brush_obj.name}: {e}")
        
    # Restore active/selected state
    try:
        bpy.ops.object.select_all(action='DESELECT')
        for o in selected_objs:
            try:
                o.select_set(True)
            except Exception:
                pass
        bpy.context.view_layer.objects.active = active_orig
    except Exception:
        pass
        
    # Add modifier
    mod = target_obj.modifiers.new(name="AutoCutout", type='BOOLEAN')
    mod.operation = mode
    mod.object = brush_obj
    
    if hide_brush:
        brush_obj.hide_viewport = True
        brush_obj.hide_render = True
    return mod

def get_yaw_to_face(from_xy, to_xy, is_radians=True) -> float:
    """Calculates the Z-rotation (yaw) required for a default South-facing (-Y) asset
    at 'from_xy' to face a target point at 'to_xy'.
    """
    dx = to_xy[0] - from_xy[0]
    dy = to_xy[1] - from_xy[1]
    
    # math.atan2(dx, -dy) maps:
    #   South (0, -1) -> 0.0
    #   East  (1,  0) -> pi/2  (90 deg)
    #   North (0,  1) -> pi    (180 deg)
    #   West  (-1, 0) -> -pi/2 (270 deg)
    angle_rad = math.atan2(dx, -dy)
    return angle_rad if is_radians else math.degrees(angle_rad)

def orient_to_face(prop_obj, target_obj_or_xy, cardinal=False) -> float:
    """Orients an object so its canonical front (-Y in glTF/standard assets) faces target_obj_or_xy.
    
    Args:
        prop_obj: Blender object or object name string to rotate.
        target_obj_or_xy: Target Blender object, object name string, or (x, y) / (x, y, z) coordinate.
        cardinal: If True, snaps the resulting yaw to the nearest 90-degree cardinal angle (0, 90, 180, 270 deg)
                  to keep architectural fixtures (desks, tables) strictly room-aligned.
        
    Returns:
        float: Applied yaw in radians.
    """
    prop = bpy.data.objects.get(prop_obj) if isinstance(prop_obj, str) else prop_obj
    if not prop:
        return 0.0
        
    try:
        bpy.context.view_layer.update()
    except Exception:
        pass

    if hasattr(target_obj_or_xy, 'x') and hasattr(target_obj_or_xy, 'y') and not hasattr(target_obj_or_xy, 'matrix_world'):
        tx, ty = float(target_obj_or_xy.x), float(target_obj_or_xy.y)
    elif isinstance(target_obj_or_xy, (list, tuple)):
        tx, ty = float(target_obj_or_xy[0]), float(target_obj_or_xy[1])
    else:
        t_obj = bpy.data.objects.get(target_obj_or_xy) if isinstance(target_obj_or_xy, str) else target_obj_or_xy
        if t_obj and hasattr(t_obj, 'matrix_world'):
            t_loc = t_obj.matrix_world.to_translation()
            if t_loc.length < 1e-4 and (abs(t_obj.location.x) > 1e-4 or abs(t_obj.location.y) > 1e-4):
                tx, ty = t_obj.location.x, t_obj.location.y
            else:
                tx, ty = t_loc.x, t_loc.y
        else:
            tx, ty = 0.0, 0.0
            
    p_loc = prop.matrix_world.to_translation()
    if p_loc.length < 1e-4 and (abs(prop.location.x) > 1e-4 or abs(prop.location.y) > 1e-4):
        px, py = prop.location.x, prop.location.y
    else:
        px, py = p_loc.x, p_loc.y
        
    yaw_rad = get_yaw_to_face((px, py), (tx, ty), is_radians=True)
    if cardinal:
        yaw_deg = round(math.degrees(yaw_rad) / 90.0) * 90.0
        yaw_rad = math.radians(yaw_deg % 360.0)
    prop.rotation_euler.z = yaw_rad
    try:
        bpy.context.view_layer.update()
    except Exception:
        pass
    return yaw_rad


# =========================================================================
# REALISM & ARCHITECTURAL MICRO-INFRASTRUCTURE HELPERS (PHASE 3b)
# =========================================================================

def _wall_normal_yaw(normal) -> float:
    """Returns the Z-rotation (yaw in radians) for an object mounted to a wall with the given normal.
    The object's local +Y axis will point directly outward into the room along the normal.
    
    IMPORTANT ORIENTATION CONVENTION:
    Standard 3D / glTF assets are authored with their front facing -Y and their back facing +Y.
    Therefore, any catalog asset imported as a child of this wall root Empty MUST use rotation_z=180.0
    so its front (-Y) points outward into the room along the root Empty's local +Y axis.
    """
    nx, ny = normal[0], normal[1]
    return math.atan2(-nx, ny)


def add_electrical_outlet(name, wall_loc, normal=(0, 1, 0), coll=None):
    """Creates a standard duplex electrical wall outlet plate (approx 0.08m x 0.12m).
    
    Catalog-first: imports 'electric_outlet.glb'.
    Falls back to procedural faceplate and sockets if asset is missing.
    Mounted flush against the wall face at wall_loc with local +Y pointing into the room.
    Standard placement: 0.30m above the floor along perimeter walls.
    """
    if coll is None:
        coll = bpy.data.collections.get("02_Architecture") or bpy.context.collection

    yaw = _wall_normal_yaw(normal)
    root = add_empty(name, wall_loc, coll=coll)
    root.rotation_euler = (0, 0, yaw)
    root["entity_kind"] = "wall_mounted"
    root["wall_category"] = "outlet"
    root["support_object"] = WallRegistry.resolve_wall_name(normal)

    assets_dir = get_assets_dir()
    glb_path = os.path.join(assets_dir, "electric_outlet.glb") if assets_dir else None

    if glb_path and os.path.exists(glb_path):
        import_glb_asset(
            filename="electric_outlet.glb",
            name=f"{name}_Model",
            local_loc=(0.0, 0.0025, 0.0),
            rotation_z=180.0,
            scale=1.0,
            collection_name=coll.name if hasattr(coll, "name") else "02_Architecture",
            parent=root
        )
        return root


    # Procedural Fallback
    m_plate = mat("OutletPlateMat", (0.92, 0.90, 0.86, 1.0), rough=0.35)
    m_socket = mat("OutletSocketMat", (0.22, 0.22, 0.22, 1.0), rough=0.7)
    m_screw = mat("ScrewMetalMat", (0.75, 0.75, 0.75, 1.0), metal=0.9, rough=0.2)

    # Faceplate (7cm wide x 0.8cm deep x 11.5cm high)
    plate = cube(f"{name}_Plate", (0, 0.004, 0), (0.07, 0.008, 0.115), m_plate, parent=root, coll=coll)

    # Dual socket receptacles
    for sy in [0.025, -0.025]:
        rec = cylinder(f"{name}_Socket_{sy:.3f}", (0, 0.008, sy), 0.015, 0.002, m_socket, parent=root, coll=coll)
        rec.rotation_euler = (math.radians(90), 0, 0)

    # Center screw
    screw = cylinder(f"{name}_Screw", (0, 0.0082, 0), 0.0025, 0.002, m_screw, parent=root, coll=coll)
    screw.rotation_euler = (math.radians(90), 0, 0)

    return root



def add_light_switch(name, wall_loc, normal=(0, 1, 0), coll=None, gangs=1):
    """Creates a standard wall light switch plate (single or multi-gang).
    
    Standard placement: 1.15m to 1.20m above floor, roughly 0.15m from door/archway trim.
    """
    yaw = _wall_normal_yaw(normal)
    root = add_empty(name, wall_loc, coll=coll)
    root.rotation_euler = (0, 0, yaw)
    root["entity_kind"] = "wall_mounted"
    root["wall_category"] = "switch"
    root["support_object"] = WallRegistry.resolve_wall_name(normal)

    m_plate = mat("SwitchPlateMat", (0.93, 0.92, 0.88, 1.0), rough=0.35)
    m_toggle = mat("SwitchToggleMat", (0.88, 0.87, 0.84, 1.0), rough=0.4)

    plate_w = 0.07 * max(1, gangs)
    plate = cube(f"{name}_Plate", (0, 0.004, 0), (plate_w, 0.008, 0.115), m_plate, parent=root, coll=coll)

    # Toggle/rocker switches
    spacing = plate_w / (gangs + 1)
    start_x = -plate_w / 2
    for i in range(gangs):
        gx = start_x + spacing * (i + 1)
        toggle = cube(f"{name}_Toggle_{i}", (gx, 0.009, 0), (0.014, 0.008, 0.024), m_toggle, parent=root, coll=coll)

    return root



def add_air_vent(name, wall_loc, normal=(0, 1, 0), size=(0.35, 0.20), coll=None):
    """Creates an HVAC return air grille with outer frame and dark slotted louvers.
    
    Catalog-first: imports 'air_vent_grille.glb' scaled to size.
    Rotates by 180 degrees around Z so front slotted louvers face into the room.
    Falls back to procedural frame with louver slats if asset is missing.
    Standard placement: lower wall (0.25m above floor) or upper wall (0.25m below ceiling).
    """
    if coll is None:
        coll = bpy.data.collections.get("02_Architecture") or bpy.context.collection

    yaw = _wall_normal_yaw(normal)
    root = add_empty(name, wall_loc, coll=coll)
    root.rotation_euler = (0, 0, yaw)
    root["entity_kind"] = "wall_mounted"
    root["wall_category"] = "vent"
    root["support_object"] = WallRegistry.resolve_wall_name(normal)

    assets_dir = get_assets_dir()
    glb_path = os.path.join(assets_dir, "air_vent_grille.glb") if assets_dir else None

    w, h = size[0], size[1]

    if glb_path and os.path.exists(glb_path):
        # Native air_vent_grille.glb bounds: W=0.139m (X), D=0.039m (Y), H=0.185m (Z)
        # Front louvers point along -Y in asset coordinates; rotation_z=180.0 turns -Y into +Y (into room).
        scale_x = w / 0.139
        scale_z = h / 0.185
        scale_y = 1.0
        import_glb_asset(
            filename="air_vent_grille.glb",
            name=f"{name}_Model",
            local_loc=(0.0, 0.002, 0.0),
            rotation_z=180.0,
            scale=(scale_x, scale_y, scale_z),
            collection_name=coll.name if hasattr(coll, "name") else "02_Architecture",
            parent=root
        )
        return root


    # Procedural Fallback
    m_vent = mat("VentMetalMat", (0.86, 0.85, 0.83, 1.0), metal=0.4, rough=0.5)
    m_slots = mat("VentSlotDarkMat", (0.05, 0.05, 0.05, 1.0), rough=0.9)

    # Outer frame
    frame = cube(f"{name}_Frame", (0, 0.005, 0), (w, 0.01, h), m_vent, parent=root, coll=coll)
    # Dark recessed backplate
    inner = cube(f"{name}_Inner", (0, 0.007, 0), (w - 0.04, 0.008, h - 0.04), m_slots, parent=root, coll=coll)

    # 4 horizontal louver slats
    for i in range(4):
        lz = -h/3 + (2*h/3) * (i / 3)
        slat = cube(f"{name}_Slat_{i}", (0, 0.010, lz), (w - 0.045, 0.004, 0.010), m_vent, parent=root, coll=coll)

    return root



def add_radiator(name, wall_loc, normal=(0, 1, 0), size=(0.80, 0.18, 0.50), win_sill_h=None, style="auto", coll=None):
    """Creates a heating radiator unit beneath windows or along exterior baseboards.
    
    Catalog-first: imports 'heater_radiator.glb' scaled to size with 90-deg X orientation correction.
    Falls back to procedural cast-iron fins if the asset is missing.
    Enforces floor grounding (Z=0.0m) and strict vertical clearance below window sills
    (top_z <= win_sill_h - 0.12m), preventing radiators from obscuring glass panes or blinds.
    
    Styles:
      - 'vintage_cast_iron': Multi-column cast-iron radiator with dark metallic finish, support feet, and brass valve.
      - 'modern_panel': Slim modern convective panel radiator.
      - 'auto': Automatically selects vintage cast-iron for offices, precincts, municipal, or vintage rooms.
    """
    if coll is None:
        coll = bpy.data.collections.get("04_Furniture") or bpy.context.collection

    # 1. Height & Sill Clearance Constraints
    w, d, requested_h = size[0], size[1], size[2]
    max_h = (win_sill_h - 0.12) if win_sill_h is not None else 0.56
    max_h = max(0.35, min(max_h, 0.62)) # Clamped between 35cm and 62cm
    h = min(requested_h, max_h)

    # Grounding: Radiator stands on the floor (Z=0)
    grounded_loc = (wall_loc[0], wall_loc[1], 0.0)

    yaw = _wall_normal_yaw(normal)
    root = add_empty(name, grounded_loc, coll=coll)
    root.rotation_euler = (0, 0, yaw)

    wall_name = WallRegistry.resolve_wall_name(normal)
    root["entity_kind"] = "floor_standing"
    root["wall_category"] = "radiator"
    root["support_object"] = wall_name
    if wall_name in ("East", "West"):
        span = (wall_loc[1] - w / 2.0, wall_loc[1] + w / 2.0)
    else:
        span = (wall_loc[0] - w / 2.0, wall_loc[0] + w / 2.0)
    z_span = (0.0, h)
    wall_registry.register(wall_name, name, span, z_span, category="radiator")

    # Determine resolved style
    resolved_style = (style or "auto").lower()
    if resolved_style == "auto":
        lower_name = name.lower()
        if any(k in lower_name for k in ("vintage", "captain", "precinct", "police", "office", "court", "station", "iron", "north_window")):
            resolved_style = "vintage_cast_iron"
        else:
            resolved_style = "modern_panel"

    assets_dir = get_assets_dir()
    glb_path = os.path.join(assets_dir, "heater_radiator.glb") if assets_dir else None

    if resolved_style == "modern_panel" and glb_path and os.path.exists(glb_path):
        scale_x = w / 1.424
        scale_y = h / 0.865
        scale_z = d / 0.180
        rad_obj = import_glb_asset(
            filename="heater_radiator.glb",
            name=f"{name}_Model",
            local_loc=(0.0, d / 2.0, 0.0),
            rotation_z=0.0,
            scale=(scale_x, scale_y, scale_z),
            collection_name=coll.name if hasattr(coll, "name") else "04_Furniture",
            parent=root
        )
        # Apply 90-degree X-axis rotation to orient Y up into Z up
        for child in rad_obj.children:
            child.rotation_euler = (math.radians(90), 0, 0)
        return root


    # Vintage Cast-Iron Ribbed Radiator (Default & High-Realism Period Look)
    m_iron = mat(f"{name}_IronMat", (0.18, 0.18, 0.20, 1.0), metal=0.80, rough=0.45)
    m_brass = mat(f"{name}_BrassValveMat", (0.85, 0.70, 0.25, 1.0), metal=0.90, rough=0.25)

    num_fins = max(6, int(w / 0.07))
    fin_thick = 0.035
    fin_spacing = w / num_fins

    # Center fins
    for i in range(num_fins):
        fx = -w/2 + fin_spacing * (i + 0.5)
        # Vertical column fin
        cube(f"{name}_Fin_{i}", (fx, d/2, h/2), (fin_thick, d, h - 0.06), m_iron, parent=root, coll=coll)
        # Support feet grounding the unit on the floor
        if i in (0, num_fins - 1, num_fins // 2):
            cube(f"{name}_Foot_{i}", (fx, d/2, 0.025), (fin_thick + 0.01, d + 0.02, 0.05), m_iron, parent=root, coll=coll)

    # Top and bottom horizontal manifold pipes
    for pz in [0.07, h - 0.06]:
        cylinder(f"{name}_Manifold_{pz:.2f}", (0, d/2, pz), 0.020, w + 0.04, m_iron, parent=root, coll=coll, rotation=(0, math.radians(90), 0))

    # Brass thermostatic valve knob and floor steam feed pipe
    valve_x = w/2 + 0.035
    cylinder(f"{name}_ValveKnob", (valve_x, d/2, h - 0.06), 0.025, 0.045, m_brass, parent=root, coll=coll, rotation=(0, math.radians(90), 0))
    cylinder(f"{name}_SupplyPipe", (valve_x, d/2, (h - 0.06) / 2.0), 0.012, h - 0.06, m_iron, parent=root, coll=coll)

    return root



def add_cable(name, start_loc, end_loc, sag=0.04, radius=0.004, coll=None):
    """Creates a flexible, curved electrical cable/cord with natural gravity sag."""
    m_cable = mat("CableRubberMat", (0.12, 0.12, 0.12, 1.0), rough=0.85)

    curve_data = bpy.data.curves.new(name, type='CURVE')
    curve_data.dimensions = '3D'
    curve_data.bevel_depth = radius
    curve_data.bevel_resolution = 3

    spline = curve_data.splines.new('BEZIER')
    spline.bezier_points.add(1)  # Starts with 1 point, add 1 more for 2 points total

    bp0 = spline.bezier_points[0]
    bp1 = spline.bezier_points[1]

    bp0.co = start_loc
    bp1.co = end_loc

    # Handles with downward gravity sag
    mid_x = (start_loc[0] + end_loc[0]) / 2.0
    mid_y = (start_loc[1] + end_loc[1]) / 2.0
    mid_z = min(start_loc[2], end_loc[2]) - sag

    bp0.handle_right = (mid_x, mid_y, mid_z)
    bp0.handle_left = start_loc
    bp1.handle_left = (mid_x, mid_y, mid_z)
    bp1.handle_right = end_loc

    curve_obj = bpy.data.objects.new(name, curve_data)
    curve_obj.data.materials.append(m_cable)
    curve_obj["entity_kind"] = "internal_helper"

    target_coll = coll or bpy.context.scene.collection
    link_to_coll(curve_obj, target_coll)
    return curve_obj


def _create_procedural_art_mat(mat_name: str, seed_name: str = "") -> "bpy.types.Material":
    """Creates a deterministic procedural landscape/abstract painting shader so framed art never renders as a blank rectangle."""
    existing = bpy.data.materials.get(mat_name)
    if existing:
        return existing

    # Deterministic seed from frame name so adjacent paintings vary naturally
    h_val = sum((i + 1) * ord(ch) for i, ch in enumerate(seed_name or mat_name))
    palettes = [
        # Classical pastoral landscape (deep umber foreground, olive/forest mid, warm ochre horizon, moody slate sky)
        [(0.0, (0.04, 0.03, 0.02, 1.0)), (0.38, (0.14, 0.18, 0.09, 1.0)), (0.58, (0.55, 0.38, 0.18, 1.0)), (0.85, (0.22, 0.28, 0.36, 1.0))],
        # Golden-hour maritime / coastal vista (deep navy-teal base, warm sienna cliff, amber sunset, twilight sky)
        [(0.0, (0.03, 0.06, 0.09, 1.0)), (0.35, (0.28, 0.15, 0.08, 1.0)), (0.56, (0.68, 0.42, 0.16, 1.0)), (0.86, (0.18, 0.24, 0.34, 1.0))],
        # Dutch chiaroscuro still-life / woodland (charcoal shadow, rich mahogany/russet, warm parchment gold, deep olive-grey)
        [(0.0, (0.03, 0.02, 0.02, 1.0)), (0.40, (0.32, 0.11, 0.06, 1.0)), (0.62, (0.62, 0.46, 0.22, 1.0)), (0.88, (0.15, 0.17, 0.14, 1.0))],
    ]
    stops = palettes[h_val % len(palettes)]

    m = bpy.data.materials.new(mat_name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.55
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    sep_xyz = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tex_coord.outputs["Generated"], sep_xyz.inputs["Vector"])

    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Location"].default_value = ((h_val % 17) * 1.3, (h_val % 23) * 1.7, (h_val % 11) * 0.9)
    nt.links.new(tex_coord.outputs["Generated"], mapping.inputs["Vector"])

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 3.2 + (h_val % 5) * 0.4
    noise.inputs["Detail"].default_value = 8.0
    noise.inputs["Roughness"].default_value = 0.65
    nt.links.new(mapping.outputs["Vector"], noise.inputs["Vector"])

    # Combine vertical coordinate (Z) with painterly noise so a natural horizon forms
    mix_factor = nt.nodes.new("ShaderNodeMath")
    mix_factor.operation = 'MULTIPLY_ADD'
    mix_factor.inputs[1].default_value = 0.62
    nt.links.new(sep_xyz.outputs["Z"], mix_factor.inputs[0])

    noise_weight = nt.nodes.new("ShaderNodeMath")
    noise_weight.operation = 'MULTIPLY'
    noise_weight.inputs[1].default_value = 0.38
    nt.links.new(noise.outputs["Fac"], noise_weight.inputs[0])
    nt.links.new(noise_weight.outputs["Value"], mix_factor.inputs[2])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    cr = ramp.color_ramp
    while len(cr.elements) > 2:
        cr.elements.remove(cr.elements[-1])
    cr.elements[0].position = stops[0][0]
    cr.elements[0].color = stops[0][1]
    cr.elements[1].position = stops[1][0]
    cr.elements[1].color = stops[1][1]
    for pos, col in stops[2:]:
        el = cr.elements.new(pos)
        el.color = col

    nt.links.new(mix_factor.outputs["Value"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])

    # Subtle oil-on-canvas impasto bump
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.06
    bump.inputs["Distance"].default_value = 0.005
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    return m


def _is_flat_untextured_mat(m) -> bool:
    """Return True when a material has no linked Base Color texture or procedural shader."""
    if m is None:
        return False
    if hasattr(m, "get") and m.get("is_full_bleed_decal"):
        return False
    nt = getattr(m, "node_tree", None)
    if not getattr(m, "use_nodes", False) or nt is None:
        return True
    nodes = getattr(nt, "nodes", None)
    if nodes is None:
        return True
    for n in nodes:
        if getattr(n, "bl_idname", "") in ("ShaderNodeTexImage", "ShaderNodeValToRGB", "ShaderNodeTexNoise"):
            return False
    bsdf = nodes.get("Principled BSDF") if hasattr(nodes, "get") else None
    if bsdf is not None and "Base Color" in bsdf.inputs:
        return not bool(bsdf.inputs["Base Color"].is_linked)
    return True


def add_framed_art(name, wall_loc, normal=(0, 1, 0), size=(0.80, 0.60), frame_mat=None, art_mat=None, coll=None, mat_border=None):
    """Creates framed wall art with beveled molding frame, interior mat board, and canvas."""
    yaw = _wall_normal_yaw(normal)
    root = add_empty(name, wall_loc, coll=coll)
    root.rotation_euler = (0, 0, yaw)
    root["entity_kind"] = "wall_mounted"
    root["wall_category"] = "art"
    root["support_object"] = WallRegistry.resolve_wall_name(normal)

    m_frame = frame_mat or mat("WoodPictureFrameMat", (0.18, 0.10, 0.05, 1.0), rough=0.4)
    m_matboard = mat("MatBoardWhite", (0.88, 0.85, 0.78, 1.0), rough=0.9)
    if art_mat is not None and _is_flat_untextured_mat(art_mat):
        mat_label = getattr(art_mat, "name", str(art_mat))
        print(
            f"[FRAMED_ART_FLAT_MAT_WARNING] add_framed_art('{name}') received flat untextured material "
            f"'{mat_label}'; falling back to procedural artwork so frame does not render as a blank solid rectangle."
        )
        m_art = _create_procedural_art_mat(f"{name}_ArtPrintCanvas", seed_name=name)
    else:
        m_art = art_mat or _create_procedural_art_mat(f"{name}_ArtPrintCanvas", seed_name=name)

    w, h = size[0], size[1]
    wall_name = WallRegistry.resolve_wall_name(normal)
    if wall_name in ("East", "West"):
        span = (wall_loc[1] - w / 2.0, wall_loc[1] + w / 2.0)
    else:
        span = (wall_loc[0] - w / 2.0, wall_loc[0] + w / 2.0)
    z_span = (wall_loc[2] - h / 2.0, wall_loc[2] + h / 2.0)
    wall_registry.register(wall_name, name, span, z_span, category="art")

    frame_d = 0.03
    border = min(0.05, min(w, h) * 0.14)

    # Outer Frame
    cube(f"{name}_Frame_Top", (0, frame_d/2, h/2 - border/2), (w, frame_d, border), m_frame, parent=root, coll=coll)
    cube(f"{name}_Frame_Bottom", (0, frame_d/2, -h/2 + border/2), (w, frame_d, border), m_frame, parent=root, coll=coll)
    cube(f"{name}_Frame_Left", (-w/2 + border/2, frame_d/2, 0), (border, frame_d, h - 2*border), m_frame, parent=root, coll=coll)
    cube(f"{name}_Frame_Right", (w/2 - border/2, frame_d/2, 0), (border, frame_d, h - 2*border), m_frame, parent=root, coll=coll)

    # Matting board (recessed behind frame)
    mat_w = max(0.08, w - border * 2)
    mat_h = max(0.08, h - border * 2)
    cube(f"{name}_Matboard", (0, 0.010, 0), (mat_w, 0.006, mat_h), m_matboard, parent=root, coll=coll)

    # Artwork canvas (centered inside matboard and proud of matboard face)
    is_decal = bool(hasattr(m_art, "get") and m_art.get("is_full_bleed_decal"))
    if mat_border is not None:
        inset = max(0.0, float(mat_border))
    elif is_decal:
        inset = min(0.035, min(mat_w, mat_h) * 0.08)
    else:
        inset = min(0.06, min(mat_w, mat_h) * 0.14)
    art_w = max(0.08, mat_w - 2.0 * inset)
    art_h = max(0.08, mat_h - 2.0 * inset)
    canvas = cube(f"{name}_Canvas", (0, 0.015, 0), (art_w, 0.006, art_h), m_art, parent=root, coll=coll, unwrap=False)
    unwrap_full_bleed_sheet(canvas)

    return root



def perturb_rotation(obj_or_name, max_yaw_deg=4.0, offset_xyz=(0.02, 0.02, 0.0)):
    """Applies subtle deterministic micro-perturbation to an object to break showroom symmetry.
    
    Uses hash of object name for deterministic, idempotent results across runs.
    """
    obj = bpy.data.objects.get(obj_or_name) if isinstance(obj_or_name, str) else obj_or_name
    if not obj:
        return
    h = hash(obj.name)
    # Map hash to [-1.0, 1.0]
    norm_h1 = ((h % 1000) / 500.0) - 1.0
    norm_h2 = (((h // 1000) % 1000) / 500.0) - 1.0
    norm_h3 = (((h // 1000000) % 1000) / 500.0) - 1.0

    obj.rotation_euler.z += math.radians(norm_h1 * max_yaw_deg)
    obj.location.x += norm_h2 * offset_xyz[0]
    obj.location.y += norm_h3 * offset_xyz[1]
    if offset_xyz[2] > 0:
        obj.location.z += abs(norm_h1) * offset_xyz[2]


def add_wall_molding_frame(
    name,
    wall_loc,
    normal=(0, 1, 0),
    size=(1.60, 1.40),
    rail_width=0.028,
    rail_depth=0.016,
    mat_override=None,
    coll=None
):
    """Creates a 4-rail decorative picture-frame molding box flush on a wall and registers
    each rail edge in wall_registry so wall art, clocks, and sconces never overlap the rails.

    Args:
        name: Identifier for the molding bay (e.g. 'East_NorthPier_1').
        wall_loc: (x, y, z) center point of the molding bay on the wall surface.
        normal: (nx, ny, nz) inward normal vector pointing from the wall into the room.
        size: (span_u, span_z) outer width and height of the molding frame in meters.
        rail_width: Width of the molding rail profile (default 0.028m).
        rail_depth: Relief depth protruding from the wall surface (default 0.016m).
        mat_override: Material for the molding rails.
        coll: Target collection (defaults to '02_Architecture').
    """
    if coll is None:
        coll = bpy.data.collections.get("02_Architecture") or bpy.context.collection

    m_trim = mat_override or mat(f"{name}_MoldingMat", (0.85, 0.81, 0.73, 1.0), rough=0.45)
    span_u, span_z = float(size[0]), float(size[1])
    rw, rd = float(rail_width), float(rail_depth)
    nx, ny = float(normal[0]), float(normal[1])
    wall_name = WallRegistry.resolve_wall_name(normal)

    if abs(ny) > 0.5:
        cx, cy, cz = float(wall_loc[0]), float(wall_loc[1]) + ny * (rd / 2.0), float(wall_loc[2])
        rails = [
            cube(f"Molding_Top_{name}", (cx, cy, cz + span_z / 2.0), (span_u, rd, rw), m_trim, coll=coll),
            cube(f"Molding_Bot_{name}", (cx, cy, cz - span_z / 2.0), (span_u, rd, rw), m_trim, coll=coll),
            cube(f"Molding_L_{name}", (cx - span_u / 2.0, cy, cz), (rw, rd, span_z), m_trim, coll=coll),
            cube(f"Molding_R_{name}", (cx + span_u / 2.0, cy, cz), (rw, rd, span_z), m_trim, coll=coll),
        ]
        u_center = cx
    else:
        cx, cy, cz = float(wall_loc[0]) + nx * (rd / 2.0), float(wall_loc[1]), float(wall_loc[2])
        rails = [
            cube(f"Molding_Top_{name}", (cx, cy, cz + span_z / 2.0), (rd, span_u, rw), m_trim, coll=coll),
            cube(f"Molding_Bot_{name}", (cx, cy, cz - span_z / 2.0), (rd, span_u, rw), m_trim, coll=coll),
            cube(f"Molding_L_{name}", (cx, cy - span_u / 2.0, cz), (rd, rw, span_z), m_trim, coll=coll),
            cube(f"Molding_R_{name}", (cx, cy + span_u / 2.0, cz), (rd, rw, span_z), m_trim, coll=coll),
        ]
        u_center = cy
    for r_obj in rails:
        r_obj["entity_kind"] = "wall_mounted"
        r_obj["wall_category"] = "molding_rail"
        r_obj["support_object"] = wall_name

    z_min, z_max = cz - span_z / 2.0, cz + span_z / 2.0
    u_min, u_max = u_center - span_u / 2.0, u_center + span_u / 2.0
    wall_registry.register(wall_name, f"Molding_L_{name}", (u_min - rw / 2.0, u_min + rw / 2.0), (z_min, z_max), category="molding_rail")
    wall_registry.register(wall_name, f"Molding_R_{name}", (u_max - rw / 2.0, u_max + rw / 2.0), (z_min, z_max), category="molding_rail")
    wall_registry.register(wall_name, f"Molding_Top_{name}", (u_min, u_max), (z_max - rw / 2.0, z_max + rw / 2.0), category="molding_rail")
    wall_registry.register(wall_name, f"Molding_Bot_{name}", (u_min, u_max), (z_min - rw / 2.0, z_min + rw / 2.0), category="molding_rail")


def add_staircase(
    name,
    start_loc,
    direction=(1, 0, 0),
    width=1.05,
    total_rise=3.00,
    total_run=2.70,
    num_steps=16,
    tread_mat=None,
    riser_mat=None,
    rail_mat=None,
    include_handrail=True,
    handrail_side="left",
    coll=None
):
    """Builds a complete, architecturally grounded staircase from floor level up to the upper landing
    (default 3.0m ceiling height) with solid treads, vertical risers, angled side stringers,
    grounded base & top newel posts, vertical balusters on every step, and a connected handrail.

    Never leaves partial steps floating in mid-air against a dead-end wall.

    Args:
        name: Base name prefix (e.g. 'Hall_Staircase').
        start_loc: (x, y, z) base threshold center of the first riser at floor level.
        direction: (dx, dy, 0) horizontal unit vector pointing in the climbing direction.
        width: Total width of the staircase treads in meters.
        total_rise: Total vertical climb from start_loc[2] to upper floor (default 3.0m).
        total_run: Total horizontal run from first riser to top riser (default 2.70m).
        num_steps: Number of steps (default 16 for standard ~18.75cm rise).
        tread_mat: Material for horizontal step treads and handrail/newel posts.
        riser_mat: Material for vertical risers and side stringers.
        rail_mat: Material for balusters and handrail (defaults to tread_mat).
        include_handrail: Whether to build newel posts, balusters, and angled handrail.
        handrail_side: 'left', 'right', or 'both' (relative to climbing direction).
        coll: Target collection (defaults to '02_Architecture').
    """
    if coll is None:
        coll = bpy.data.collections.get("02_Architecture") or bpy.context.collection

    dx, dy = float(direction[0]), float(direction[1])
    norm = math.hypot(dx, dy) or 1.0
    dx, dy = dx / norm, dy / norm
    yaw = math.atan2(dy, dx)

    root = add_empty(name, start_loc, coll=coll)
    root.rotation_euler = (0, 0, yaw)
    root["entity_kind"] = "floor_standing"

    m_tread = tread_mat or mat(f"{name}_TreadMat", (0.16, 0.08, 0.05, 1.0), rough=0.35)
    m_riser = riser_mat or mat(f"{name}_RiserMat", (0.78, 0.74, 0.67, 1.0), rough=0.50)
    m_rail = rail_mat or m_tread

    n = max(8, int(num_steps))
    step_rise = float(total_rise) / n
    step_run = float(total_run) / n
    tread_t = 0.035
    nosing = 0.025
    stringer_t = 0.045
    stringer_h = 0.26

    # Build treads and vertical risers in local coordinates (local +X is climbing direction, local Y is across width)
    for i in range(n):
        x_front = i * step_run
        x_center = x_front + step_run / 2.0
        z_top = (i + 1) * step_rise
        z_bot = i * step_rise

        # Vertical riser
        cube(
            f"{name}_Riser_{i}",
            (x_front + 0.01, 0.0, (z_bot + z_top) / 2.0),
            (0.02, width - 2 * stringer_t, step_rise),
            m_riser,
            parent=root,
            coll=coll
        )
        # Horizontal tread with front nosing
        cube(
            f"{name}_Tread_{i}",
            (x_center - nosing / 2.0, 0.0, z_top - tread_t / 2.0),
            (step_run + nosing, width - 0.01, tread_t),
            m_tread,
            parent=root,
            coll=coll
        )

    # Top landing apron plate so the top step connects cleanly into the upper floor opening
    landing_d = 0.65
    cube(
        f"{name}_UpperLanding",
        (total_run + landing_d / 2.0, 0.0, total_rise - tread_t / 2.0),
        (landing_d, width, tread_t),
        m_tread,
        parent=root,
        coll=coll
    )

    # Side stringers (carriages) running along both sides of the stairs
    slope_angle = math.atan2(total_rise, total_run)
    slope_len = math.hypot(total_run, total_rise) + 0.15
    for side_label, y_sign in (("L", 1.0), ("R", -1.0)):
        y_pos = y_sign * (width / 2.0 - stringer_t / 2.0)
        st = cube(
            f"{name}_Stringer_{side_label}",
            (total_run / 2.0, y_pos, total_rise / 2.0 - 0.06),
            (slope_len, stringer_t, stringer_h),
            m_riser,
            parent=root,
            coll=coll
        )
        st.rotation_euler = (0.0, -slope_angle, 0.0)

    if include_handrail:
        sides = []
        if handrail_side in ("left", "both"):
            sides.append(("L", 1.0))
        if handrail_side in ("right", "both"):
            sides.append(("R", -1.0))

        rail_h = 0.88
        for side_label, y_sign in sides:
            y_rail = y_sign * (width / 2.0 - 0.055)
            # Grounded Base Newel Post
            base_newel_h = step_rise + rail_h + 0.08
            cube(
                f"{name}_Newel_Base_{side_label}",
                (0.04, y_rail, base_newel_h / 2.0),
                (0.085, 0.085, base_newel_h),
                m_tread,
                parent=root,
                coll=coll
            )
            cube(
                f"{name}_Newel_BaseCap_{side_label}",
                (0.04, y_rail, base_newel_h + 0.02),
                (0.105, 0.105, 0.04),
                m_tread,
                parent=root,
                coll=coll
            )
            # Upper Newel Post anchored at top landing
            top_newel_h = rail_h + 0.12
            cube(
                f"{name}_Newel_Top_{side_label}",
                (total_run + 0.04, y_rail, total_rise + top_newel_h / 2.0 - 0.04),
                (0.085, 0.085, top_newel_h),
                m_tread,
                parent=root,
                coll=coll
            )
            # Vertical Balusters on every step tread
            for i in range(n):
                bx = (i + 0.5) * step_run
                bz_bot = (i + 1) * step_rise
                bz_top = step_rise + (bx / total_run) * total_rise + rail_h
                bh = max(0.20, bz_top - bz_bot)
                bal = cube(
                    f"{name}_Baluster_{side_label}_{i}",
                    (bx, y_rail, bz_bot + bh / 2.0),
                    (0.026, 0.026, bh),
                    m_rail,
                    parent=root,
                    coll=coll
                )
                bal.visible_shadow = False
            # Continuous sloped handrail connecting Base Newel to Top Newel
            hr = cube(
                f"{name}_Handrail_{side_label}",
                (total_run / 2.0 + 0.04, y_rail, total_rise / 2.0 + step_rise + rail_h),
                (slope_len, 0.055, 0.045),
                m_tread,
                parent=root,
                coll=coll
            )
            hr.rotation_euler = (0.0, -slope_angle, 0.0)

    return root


def add_door(
    name,
    loc,
    normal=(0, 1, 0),
    opening_size=(0.95, 2.20),
    frame_thickness=0.04,
    wall_thickness=0.20,
    door_asset="wooden_door.glb",
    trim_material=None,
    door_material=None,
    include_pediment=None,
    transom_size=None,
    door_style="classic",
    coll=None
):
    """Creates an architecturally accurate pre-hung doorway with frame jambs, head architrave,
    optional pediment/transom, and non-uniformly scaled door leaf asset fitting the clear opening
    with millimeter precision (zero top gap, zero wall penetration, and no redundant duplicate handles).
    
    Args:
        name: Base name for doorway objects (e.g. 'Door_South').
        loc: (x, y, z) threshold base position (bottom center of doorway opening at floor level).
        loc: (x, y, z) threshold base position (bottom center of doorway opening at floor level, typically z=0.0).
             NOTE: loc MUST be at floor level, NOT the center of the opening (DO NOT pass door_h / 2.0).
        normal: (nx, ny, nz) inward normal vector pointing from the wall into the room.
        opening_size: (width, height) of the rough wall opening. Default (0.95, 2.20) meters.
        frame_thickness: Jamb and header thickness in meters. Default 0.04m (4cm).
        wall_thickness: Thickness of adjacent wall partition. Default 0.20m.
        door_asset: GLB asset filename from the catalog. Default 'wooden_door.glb'.
        trim_material: Material for frame jambs, head, and pediment casing.
        door_material: Optional material override for door leaf. Default None (preserves asset wood finish).
        include_pediment: If True, adds decorative classical header pediment architrave on the interior face.
        transom_size: Optional (height, glass_material) for a transom window above the door.
        coll: Target collection. Defaults to '02_Architecture' if available.
        
    Returns:
        The root anchor Empty object for the doorway.
    """
    if coll is None:
        coll = bpy.data.collections.get("02_Architecture") or bpy.context.collection

    door_w, door_h = opening_size[0], opening_size[1]

    # Auto-correction for doorway elevation:
    # If caller passed the center of the doorway opening (e.g. z ≈ door_h / 2) instead of floor threshold
    x, y, z = float(loc[0]), float(loc[1]), float(loc[2])
    if abs(z - door_h / 2.0) < 0.15 * door_h:
        adjusted_z = max(0.0, z - door_h / 2.0)
        print(f"[scene_lib:add_door] Auto-adjusting doorway '{name}': loc Z={z:.2f}m was passed as doorway opening center (door_h/2={door_h/2.0:.2f}m). Grounding base threshold to floor Z={adjusted_z:.2f}m.")
        z = adjusted_z
        loc = (x, y, z)
    elif z > 0.35 and door_h >= 1.8:
        print(f"[scene_lib:add_door] Warning: doorway '{name}' base Z={z:.2f}m is floating >0.35m above floor. Grounding base threshold to floor level Z=0.0m.")
        z = 0.0
        loc = (x, y, z)

    yaw = _wall_normal_yaw(normal)
    root = add_empty(name, loc, coll=coll)
    root.rotation_euler = (0, 0, yaw)

    door_w, door_h = opening_size[0], opening_size[1]
    wall_name = WallRegistry.resolve_wall_name(normal)
    root["entity_kind"] = "floor_standing"
    root["wall_category"] = "doorway"
    root["support_object"] = wall_name
    if wall_name in ("East", "West"):
        span = (loc[1] - door_w / 2.0, loc[1] + door_w / 2.0)
    else:
        span = (loc[0] - door_w / 2.0, loc[0] + door_w / 2.0)
    z_span = (loc[2], loc[2] + door_h)
    wall_registry.register(wall_name, name, span, z_span, category="doorway")

    style_l = str(door_style or "classic").lower()
    is_commercial_steel = style_l in ("commercial_steel", "steel", "institutional", "security", "fire_door")
    if include_pediment is None:
        include_pediment = not is_commercial_steel

    frame_t = frame_thickness
    frame_d = wall_thickness + 0.02
    clear_w = door_w - 2.0 * frame_t
    clear_h = door_h - frame_t

    if is_commercial_steel:
        m_trim = trim_material or mat(f"{name}_SteelFrameMat", (0.18, 0.20, 0.21, 1.0), rough=0.44, metal=0.60)
    else:
        m_trim = trim_material or mat(f"{name}_TrimMat", (0.12, 0.09, 0.07, 1.0), rough=0.55)


    # In local space:
    # local X is along the wall
    # local Y points into the room along the normal
    # local Z is upward
    cube(
        f"{name}_Frame_Left",
        (-door_w / 2.0 + frame_t / 2.0, 0.0, door_h / 2.0),
        (frame_t, frame_d, door_h),
        m_trim,
        parent=root,
        coll=coll
    )
    cube(
        f"{name}_Frame_Right",
        (door_w / 2.0 - frame_t / 2.0, 0.0, door_h / 2.0),
        (frame_t, frame_d, door_h),
        m_trim,
        parent=root,
        coll=coll
    )
    cube(
        f"{name}_Frame_Head",
        (0.0, 0.0, door_h - frame_t / 2.0),
        (door_w, frame_d, frame_t),
        m_trim,
        parent=root,
        coll=coll
    )

    if include_pediment:
        ped_w = door_w + 0.14
        ped_d = 0.06
        ped_h = 0.08
        cube(
            f"{name}_HeaderPediment",
            (0.0, 0.02, door_h + ped_h / 2.0 + 0.01),
            (ped_w, ped_d, ped_h),
            m_trim,
            parent=root,
            coll=coll
        )

    if transom_size:
        transom_h = transom_size if isinstance(transom_size, (int, float)) else transom_size[0]
        transom_glass_mat = None
        if isinstance(transom_size, (tuple, list)) and len(transom_size) > 1 and transom_size[1] is not None:
            transom_glass_mat = transom_size[1]
        else:
            transom_glass_mat = glass_mat(f"{name}_TransomGlassMat", (0.9, 0.9, 0.85, 0.4), rough=0.35)

        transom_center_z = door_h + (0.08 if include_pediment else 0.0) + transom_h / 2.0
        cube(
            f"{name}_TransomFrame",
            (0.0, 0.0, transom_center_z),
            (door_w, 0.05, transom_h),
            m_trim,
            parent=root,
            coll=coll
        )
        cube(
            f"{name}_TransomGlass",
            (0.0, 0.0, transom_center_z),
            (door_w - 0.08, 0.01, max(0.05, transom_h - 0.08)),
            transom_glass_mat,
            parent=root,
            coll=coll
        )

    if is_commercial_steel:
        slab_d = 0.046
        m_slab = door_material or mat(f"{name}_SteelSlabMat", (0.25, 0.27, 0.28, 1.0), rough=0.42, metal=0.68)
        m_hw = mat(f"{name}_HardwareStainlessMat", (0.62, 0.64, 0.66, 1.0), rough=0.28, metal=0.90)
        m_lite = glass_mat(f"{name}_VisionLiteGlassMat", (0.72, 0.78, 0.76, 0.22), rough=0.06)

        # Flush hollow-metal security slab with narrow vertical vision lite window
        lite_w, lite_h, lite_cz = 0.14, 0.56, min(clear_h - 0.42, 1.48)
        lite_x = clear_w * 0.16
        bot_h = max(0.10, lite_cz - lite_h / 2.0)
        top_z0 = lite_cz + lite_h / 2.0
        top_h = max(0.08, clear_h - top_z0)
        left_w = max(0.08, (clear_w / 2.0 + lite_x) - lite_w / 2.0)
        right_w = max(0.06, (clear_w / 2.0 - lite_x) - lite_w / 2.0)

        cube(f"{name}_SteelSlab_Bottom", (0.0, 0.01, bot_h / 2.0), (clear_w - 0.006, slab_d, bot_h), m_slab, parent=root, coll=coll)
        cube(f"{name}_SteelSlab_Top", (0.0, 0.01, top_z0 + top_h / 2.0), (clear_w - 0.006, slab_d, top_h), m_slab, parent=root, coll=coll)
        cube(
            f"{name}_SteelSlab_LeftStile",
            (-clear_w / 2.0 + left_w / 2.0, 0.01, lite_cz),
            (left_w, slab_d, lite_h),
            m_slab,
            parent=root,
            coll=coll,
        )
        cube(
            f"{name}_SteelSlab_RightStile",
            (clear_w / 2.0 - right_w / 2.0, 0.01, lite_cz),
            (right_w, slab_d, lite_h),
            m_slab,
            parent=root,
            coll=coll,
        )
        cube(f"{name}_VisionLite_Bezel", (lite_x, 0.01, lite_cz), (lite_w + 0.024, slab_d + 0.012, lite_h + 0.024), m_trim, parent=root, coll=coll)
        cube(f"{name}_VisionLite_Glass", (lite_x, 0.01, lite_cz), (lite_w, 0.010, lite_h), m_lite, parent=root, coll=coll)

        # Stainless kickplate, cylindrical lever lockset, closer body & hinges
        cube(f"{name}_Kickplate", (0.0, 0.01 + slab_d / 2.0 + 0.002, 0.10), (clear_w - 0.05, 0.003, 0.18), m_hw, parent=root, coll=coll)
        handle_x = clear_w / 2.0 - 0.085
        cube(f"{name}_LockEscutcheon", (handle_x, 0.01 + slab_d / 2.0 + 0.005, 1.02), (0.065, 0.008, 0.17), m_hw, parent=root, coll=coll)
        cube(f"{name}_LeverHandle", (handle_x - 0.055, 0.01 + slab_d / 2.0 + 0.042, 1.02), (0.125, 0.022, 0.022), m_hw, parent=root, coll=coll)
        cube(f"{name}_HydraulicCloser", (-clear_w * 0.22, 0.01 + slab_d / 2.0 + 0.032, clear_h - 0.07), (0.24, 0.055, 0.065), m_hw, parent=root, coll=coll)
        for h_idx, hz in enumerate((0.28, clear_h * 0.52, clear_h - 0.26), start=1):
            cylinder(f"{name}_Hinge_{h_idx}", (-clear_w / 2.0 + 0.006, 0.01 + slab_d / 2.0 + 0.006, hz), 0.009, 0.11, m_hw, parent=root, coll=coll)
    elif door_asset:
        # Scale to exact clear opening
        # wooden_door.glb native dimensions: W=1.225603, D=0.123912, H=2.193596
        # Asset origin is centered at base: X in [-0.613, 0.612], Y in [-0.044, 0.080], Z in [0, 2.193]
        if door_asset == "wooden_door.glb":
            native_w = 1.225603
            native_h = 2.193596
        else:
            native_w = 1.0
            native_h = 2.10

        is_double = (style_l in ("double", "french", "double_door", "double_mahogany")) or (clear_w >= 1.35)
        scale_z = clear_h / native_h
        scale_y = 1.0
        target_coll_name = coll.name if hasattr(coll, "name") else "02_Architecture"

        if is_double:
            leaf_w = clear_w / 2.0
            leaf_scale_x = leaf_w / native_w
            door_left = import_glb_asset(
                filename=door_asset,
                name=f"{name}_Leaf_Left",
                local_loc=(-leaf_w / 2.0, 0.02, 0.0),
                rotation_z=0.0,
                scale=(leaf_scale_x, scale_y, scale_z),
                collection_name=target_coll_name,
                parent=root,
            )
            door_right = import_glb_asset(
                filename=door_asset,
                name=f"{name}_Leaf_Right",
                local_loc=(leaf_w / 2.0, 0.02, 0.0),
                rotation_z=0.0,
                scale=(-leaf_scale_x, scale_y, scale_z),
                collection_name=target_coll_name,
                parent=root,
            )
            cube(
                f"{name}_CenterAstragal",
                (0.0, 0.02, clear_h / 2.0),
                (0.018, 0.06, clear_h),
                m_trim,
                parent=root,
                coll=coll,
            )
            if door_material:
                for door_leaf in (door_left, door_right):
                    if door_leaf:
                        for child in door_leaf.children_recursive:
                            if child.type == 'MESH' and child.data.materials:
                                child.data.materials[0] = door_material
        else:
            scale_x = clear_w / native_w
            door_obj = import_glb_asset(
                filename=door_asset,
                name=f"{name}_Leaf",
                local_loc=(0.0, 0.02, 0.0),
                rotation_z=0.0,
                scale=(scale_x, scale_y, scale_z),
                collection_name=target_coll_name,
                parent=root,
            )
            if door_material and door_obj:
                for child in door_obj.children_recursive:
                    if child.type == 'MESH' and child.data.materials:
                        child.data.materials[0] = door_material

    return root



def add_window_backdrop(name, win_loc, win_size, normal=(0, 1, 0), is_night=False, material=None, distance=1.40, coll=None, image_path=None, backdrop_type="city", include_facade=True):
    """Places a 3D architectural exterior fake facade and emissive sky backdrop outside a window
    in the 07_Exterior collection.
    
    Prevents windows from looking into blank white or void backgrounds and provides realistic
    multi-plane exterior depth (exterior masonry sill, neighboring building facade with cornice
    ledges, pilasters, and recessed lit/dark windows, backed by a sky/skyline plane).
    
    Args:
        name: Name prefix for the exterior backdrop and facade objects.
        win_loc: (x, y, z) center location of the window opening.
        win_size: (width, height) or (w, d, h) of the window opening.
        normal: (nx, ny, nz) vector. Can be supplied as either the wall's inward normal
                (e.g. (0, -1, 0) for North wall) or outward vector (e.g. (0, 1, 0)).
                The function automatically ensures the backdrop is placed OUTSIDE the room.
        is_night: If True, uses a moody nocturnal ambient skyline emission; otherwise daylight sky.
        material: Optional custom material to override the default emissive sky.
        distance: Distance in meters to offset the exterior assembly outside the exterior wall.
        coll: Target collection. Defaults to '07_Exterior' if present, or active collection.
        image_path: Optional explicit path to a backdrop image (e.g. "//textures/rainy_city_backdrop.png").
        backdrop_type: Genre or setting type ("city", "nature", "suburban", "space", "industrial").
        include_facade: If True, constructs a 3D exterior fake building facade outside the window.
    """
    if coll is None:
        coll = bpy.data.collections.get("07_Exterior") or bpy.context.collection

    nx, ny = float(normal[0]), float(normal[1])
    
    # Determine outward vector pointing away from room center (0, 0)
    dot = win_loc[0] * nx + win_loc[1] * ny
    if dot < 0:
        nx, ny = -nx, -ny
    elif dot == 0 and (nx == 0 and ny == 0):
        if abs(win_loc[1]) >= abs(win_loc[0]):
            ny = 1.0 if win_loc[1] >= 0 else -1.0
            nx = 0.0
        else:
            nx = 1.0 if win_loc[0] >= 0 else -1.0
            ny = 0.0

    outward_normal = (nx, ny, 0.0)
    yaw = _wall_normal_yaw(outward_normal)
    root = add_empty(f"{name}_Anchor", win_loc, coll=coll)
    root.rotation_euler = (0, 0, yaw)
    root["entity_kind"] = "internal_helper"

    w = float(win_size[0])
    h = float(win_size[1] if len(win_size) == 2 else win_size[2])
    
    # Generous margin so the backdrop covers wide/oblique camera angles looking through the window
    bd_w = max(w + 2.80, 4.80)
    bd_h = max(h + 2.00, 3.60)
    bd_t = 0.02

    if material is None:
        backdrop_img = image_path
        if not backdrop_img:
            btype = (backdrop_type or "city").lower()
            if btype == "nature":
                night_cands = ["nature_backdrop_night.png", "forest_night.png", "trees_night.png"]
                day_cands = ["nature_backdrop_day.png", "forest_day.png", "trees_day.png", "landscape_day.png"]
            elif btype == "suburban":
                night_cands = ["suburban_backdrop_night.png", "suburban_night.png"]
                day_cands = ["suburban_backdrop_day.png", "suburban_street_day.png"]
            elif btype == "space":
                night_cands = ["space_stars_backdrop.png", "starfield.png", "space_backdrop.png"]
                day_cands = ["space_stars_backdrop.png", "starfield.png", "space_backdrop.png"]
            else:
                night_cands = ["rainy_city_backdrop.png", "city_backdrop_night.png", "city_skyline_night.png", "city_skyline.png"]
                day_cands = ["city_backdrop_day.png", "city_skyline_day.png", "daylight_city_backdrop.png"]
            
            cand_names = night_cands if is_night else day_cands
            
            search_dirs = [
                os.path.join(os.getcwd(), "textures"),
                os.path.join(os.path.dirname(bpy.data.filepath), "textures") if bpy.data.filepath else "",
                os.path.join(os.path.dirname(os.path.abspath(__file__)), "textures"),
            ]
            curr = os.path.dirname(os.path.abspath(__file__))
            for _ in range(5):
                search_dirs.append(os.path.join(curr, "textures"))
                search_dirs.append(os.path.join(curr, "blender", "sets", "textures"))
                curr = os.path.dirname(curr)

            for c in cand_names:
                for d in search_dirs:
                    cand_full = os.path.join(d, c)
                    if d and os.path.exists(cand_full):
                        if bpy.data.filepath:
                            session_tex = os.path.join(os.path.dirname(bpy.data.filepath), "textures")
                            try:
                                os.makedirs(session_tex, exist_ok=True)
                                dst_f = os.path.join(session_tex, c)
                                if not os.path.exists(dst_f):
                                    import shutil
                                    shutil.copy2(cand_full, dst_f)
                            except Exception:
                                pass
                        backdrop_img = cand_full
                        break
                if backdrop_img:
                    break

        if backdrop_img:
            material = textured_mat(f"Mat_{name}_Backdrop", backdrop_img, emit_strength=2.2 if is_night else 2.8, box_projection=False)
        elif is_night:
            mat_name = "Mat_Backdrop_NightSky"
            existing = bpy.data.materials.get(mat_name)
            if existing:
                material = existing
            else:
                material = bpy.data.materials.new(mat_name)
                material.use_nodes = True
                nt = material.node_tree
                nt.nodes.clear()
                out = nt.nodes.new("ShaderNodeOutputMaterial")
                bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
                nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
                bsdf.inputs["Base Color"].default_value = (0.015, 0.03, 0.075, 1.0)
                bsdf.inputs["Roughness"].default_value = 1.0
                bsdf.inputs["Emission Color"].default_value = (0.04, 0.08, 0.16, 1.0)
                bsdf.inputs["Emission Strength"].default_value = 1.2
        else:
            material = mat("Mat_Backdrop_DaylightSky", rgba=(0.75, 0.86, 0.98, 1.0), rough=1.0, emit=2.5)

    sky_dist = max(float(distance) + 1.10, 2.30)
    facade_dist = max(float(distance), 1.35)

    # 1. Exterior Masonry Window Sill & Reveal Ledge right outside the room window
    m_ext_stone = mat(f"Mat_{name}_ExtStone", (0.34, 0.32, 0.30, 1.0) if is_night else (0.58, 0.55, 0.50, 1.0), rough=0.78)
    m_ext_brick = mat(f"Mat_{name}_ExtBrick", (0.24, 0.14, 0.12, 1.0) if is_night else (0.46, 0.27, 0.22, 1.0), rough=0.84)
    m_ext_trim = mat(f"Mat_{name}_ExtTrim", (0.18, 0.19, 0.22, 1.0) if is_night else (0.28, 0.27, 0.26, 1.0), rough=0.55)
    m_ext_glass_lit = mat(
        f"Mat_{name}_ExtGlassLit",
        (0.98, 0.76, 0.42, 1.0) if is_night else (0.38, 0.48, 0.58, 1.0),
        rough=0.22,
        emit=2.2 if is_night else 0.25
    )
    m_ext_glass_dim = mat(
        f"Mat_{name}_ExtGlassDim",
        (0.10, 0.16, 0.26, 1.0) if is_night else (0.24, 0.32, 0.42, 1.0),
        rough=0.18,
        emit=0.45 if is_night else 0.08
    )

    cube(f"{name}_ExteriorSillLedge", (0.0, 0.22, -h / 2.0 - 0.04), (w + 0.24, 0.24, 0.08), m_ext_stone, parent=root, coll=coll)
    cube(f"{name}_ExteriorHeadLintel", (0.0, 0.20, h / 2.0 + 0.06), (w + 0.28, 0.20, 0.12), m_ext_stone, parent=root, coll=coll)

    # 2. 3D Architectural Fake Facade outside the window (across courtyard/street)
    btype_low = (backdrop_type or "city").lower()
    if include_facade and btype_low not in ("space", "nature"):
        facade_w = max(w + 1.80, 3.20)
        facade_h = max(h + 1.40, 3.00)
        facade_t = 0.22

        # Main neighboring building wall mass (offset slightly in Z so upper roofline/cornice & sky are also visible)
        facade_z_off = -0.12
        cube(
            f"{name}_FacadeWall",
            (0.0, facade_dist, facade_z_off),
            (facade_w, facade_t, facade_h),
            m_ext_brick,
            parent=root,
            coll=coll
        )
        # Horizontal stone belt courses & top cornice ledge (protruding 0.04m in front of facade_front_y)
        facade_front_y = facade_dist - facade_t / 2.0
        for idx_c, z_rel in enumerate((-0.42, 0.58, facade_h / 2.0 - 0.06)):
            cornice_d = 0.10 if idx_c == 2 else 0.06
            cornice_h = 0.14 if idx_c == 2 else 0.08
            cube(
                f"{name}_FacadeCornice_{idx_c}",
                (0.0, facade_front_y - cornice_d / 2.0, facade_z_off + z_rel),
                (facade_w + 0.12, cornice_d, cornice_h),
                m_ext_stone,
                parent=root,
                coll=coll
            )
        # Vertical masonry pilasters (2 bays so left & right facade windows are framed clearly on either side of a center mullion)
        num_bays = 2
        bay_spacing = facade_w / num_bays
        for p_idx in range(num_bays + 1):
            px = -facade_w / 2.0 + p_idx * bay_spacing
            cube(
                f"{name}_FacadePilaster_{p_idx}",
                (px, facade_front_y - 0.025, facade_z_off),
                (0.18, 0.05, facade_h),
                m_ext_stone,
                parent=root,
                coll=coll
            )
        # Neighboring building windows (2 rows x 2 bays, aligned with eye-level window sightlines)
        fwin_w, fwin_h = min(0.76, bay_spacing * 0.48), 0.72
        row_z_offsets = (0.06, -0.82)
        for r_idx, rz in enumerate(row_z_offsets):
            for b_idx in range(num_bays):
                wx = -facade_w / 2.0 + (b_idx + 0.5) * bay_spacing
                wz = facade_z_off + rz
                is_warm_pane = (r_idx == 0 and b_idx == 0) or (r_idx == 1 and b_idx == 1)
                pane_mat = m_ext_glass_lit if is_warm_pane else m_ext_glass_dim
                # Window casing & stone sill on the inward (-Y) face of the facade facing the room window
                cube(
                    f"{name}_FacadeWinFrame_{r_idx}_{b_idx}",
                    (wx, facade_front_y - 0.020, wz),
                    (fwin_w + 0.08, 0.04, fwin_h + 0.08),
                    m_ext_trim,
                    parent=root,
                    coll=coll
                )
                cube(
                    f"{name}_FacadeWinSill_{r_idx}_{b_idx}",
                    (wx, facade_front_y - 0.045, wz - fwin_h / 2.0 - 0.03),
                    (fwin_w + 0.16, 0.09, 0.06),
                    m_ext_stone,
                    parent=root,
                    coll=coll
                )
                cube(
                    f"{name}_FacadeWinPediment_{r_idx}_{b_idx}",
                    (wx, facade_front_y - 0.040, wz + fwin_h / 2.0 + 0.05),
                    (fwin_w + 0.18, 0.08, 0.08),
                    m_ext_stone,
                    parent=root,
                    coll=coll
                )
                # Glowing or dim glass pane + mullions in front of the window frame back
                cube(
                    f"{name}_FacadeWinPane_{r_idx}_{b_idx}",
                    (wx, facade_front_y - 0.042, wz),
                    (fwin_w, 0.015, fwin_h),
                    pane_mat,
                    parent=root,
                    coll=coll
                )
                cube(
                    f"{name}_FacadeWinMullionV_{r_idx}_{b_idx}",
                    (wx, facade_front_y - 0.055, wz),
                    (0.025, 0.02, fwin_h),
                    m_ext_trim,
                    parent=root,
                    coll=coll
                )
                cube(
                    f"{name}_FacadeWinMullionH_{r_idx}_{b_idx}",
                    (wx, facade_front_y - 0.055, wz + 0.04),
                    (fwin_w, 0.02, 0.025),
                    m_ext_trim,
                    parent=root,
                    coll=coll
                )

        # Dedicated exterior streetlamp / moonlight grazing light on the 3D exterior facade (in 07_Exterior)
        ext_ldata = bpy.data.lights.new(name=f"{name}_FacadeLight_Data", type='AREA')
        ext_ldata.energy = 120.0 if is_night else 260.0
        ext_ldata.color = (0.58, 0.76, 1.0) if is_night else (1.0, 0.96, 0.90)
        ext_ldata.size = facade_w * 0.80
        ext_ldata.size_y = 0.90
        ext_ldata.use_shadow = False
        ext_lobj = bpy.data.objects.new(name=f"{name}_FacadeLight", object_data=ext_ldata)
        coll.objects.link(ext_lobj)
        ext_lobj.parent = root
        ext_lobj.location = (0.0, max(0.35, facade_dist * 0.40), 0.70)
        # In local space +Y points toward the facade; default AREA light points -Z, so rotate X by +75 deg to face +Y and slightly down
        ext_lobj.rotation_euler = (math.radians(75.0), 0.0, 0.0)

    # 3. Distant Sky / Skyline Backdrop Plane behind the 3D exterior facade
    bd_obj = cube(name, (0, sky_dist, 0), (bd_w, bd_t, bd_h), material, parent=root, coll=coll)

    # Ensure the backdrop face pointing toward the window has clean 1:1 UV coordinates from [0, 1]
    me = bd_obj.data
    if me and me.uv_layers.active:
        uv_layer = me.uv_layers.active.data
        for p in me.polygons:
            if p.normal.y < -0.5:
                for li in p.loop_indices:
                    vi = me.loops[li].vertex_index
                    co = me.vertices[vi].co
                    uv_layer[li].uv = (co.x / bd_w + 0.5, co.z / bd_h + 0.5)

    # Defensive sanity check: Ensure backdrop world distance to origin strictly exceeds window distance
    bpy.context.view_layer.update()
    bd_world = bd_obj.matrix_world.to_translation()
    dist_bd = math.hypot(bd_world.x, bd_world.y)
    dist_win = math.hypot(win_loc[0], win_loc[1])
    if dist_win > 0.1 and dist_bd < dist_win:
        root.rotation_euler = (0, 0, yaw + math.pi)
        bpy.context.view_layer.update()

    return bd_obj



def add_fluorescent_fixture(name, loc, size=(1.40, 0.40, 0.08), num_tubes=2, tube_radius=0.018, housing_mat=None, tube_mat=None, light_energy=180.0, light_color=(1.0, 0.95, 0.86), coll=None, rotation_z=0.0, prefer_catalog_asset=True):
    """Creates a ceiling fluorescent troffer fixture.
    
    Tubes are mounted horizontally along the long axis (local X-axis) inside/under the housing.
    Prefers importing 'ceiling_fluorescent_tubes.glb' from the catalog when available,
    mounting flush at loc and attaching a downward motivated light source.
    Falls back to a procedural metal troffer box with horizontal tube cylinders if the GLB is absent
    or if prefer_catalog_asset=False.
    """
    if prefer_catalog_asset:
        assets_dir = get_assets_dir()
        glb_path = os.path.join(assets_dir, "ceiling_fluorescent_tubes.glb") if assets_dir else None
        if glb_path and os.path.exists(glb_path):
            target_coll_name = coll.name if coll else "03_Lighting"
            root = import_glb_asset("ceiling_fluorescent_tubes.glb", name, loc, rotation_z=rotation_z, collection_name=target_coll_name, entity_kind="ceiling_mounted")
            if light_energy > 0:
                add_light(
                    name=f"{name}_Light",
                    type='POINT',
                    location=(loc[0], loc[1], loc[2] - 0.15),
                    energy=light_energy,
                    color=light_color,
                    coll=coll
                )
            return root


    # Procedural fallback
    root = add_empty(f"{name}_Anchor", loc, coll=coll)
    root["entity_kind"] = "ceiling_mounted"
    w, d, h = size
    m_metal = housing_mat or mat("FixtureMetalMat", (0.35, 0.36, 0.38, 1.0), rough=0.35, metal=0.7)
    m_tube = tube_mat or mat("FluorTubeMat", (1.0, 0.95, 0.88, 1.0), emit=2.5)

    # Housing troffer box
    cube(f"{name}_Housing", (0, 0, 0), (w, d, h), m_metal, parent=root, coll=coll)

    # Tubes run horizontally along X axis (cylinder primitive rotated 90 degrees around Y)
    tube_len = max(0.2, w - 0.15)
    tube_z = -h / 2.0 + tube_radius * 0.5
    spacing = d / (num_tubes + 1)
    for i in range(num_tubes):
        ty = -d / 2.0 + spacing * (i + 1)
        cylinder(
            f"{name}_Tube_{i+1}",
            (0, ty, tube_z),
            tube_radius,
            tube_len,
            m_tube,
            parent=root,
            coll=coll,
            rotation=(0, math.radians(90), 0)
        )

    if light_energy > 0:
        add_light(
            name=f"{name}_Light",
            type='POINT',
            location=(loc[0], loc[1], loc[2] - h / 2.0 - 0.08),
            energy=light_energy,
            color=light_color,
            coll=coll
        )
    return root



def add_drop_tile_ceiling(name, room_w, room_l, room_h, grid_size=(0.60, 1.20), troffer_cells=None, tile_mat=None, tbar_mat=None, coll=None):
    """Constructs a commercial/institutional acoustic drop-tile ceiling with recessed flush troffers.
    
    Replaces monolithic flat slabs with a realistic 2x4 ft or 2x2 ft suspended acoustic tile grid,
    subtle metal T-bar runners, and flush recessed prismatic fluorescent troffer fixtures.
    """
    if coll is None:
        coll = bpy.data.collections.get("01_Shell") or bpy.context.collection

    root = add_empty(name, (0, 0, room_h), coll=coll)
    root["entity_kind"] = "shell"
    root["inward_normal"] = [0.0, 0.0, -1.0]
    gw, gl = grid_size[0], grid_size[1]

    # 1. Acoustic Tile PBR Material
    if tile_mat is None:
        tile_mat = textured_mat(
            name=f"{name}_TileMat",
            diffuse_path="//textures/acoustic_ceiling_tile_diffuse.png",
            normal_path="//textures/acoustic_ceiling_normal.png",
            roughness_path="//textures/acoustic_ceiling_roughness.png",
            scale=(1.0 / gw, 1.0 / gl, 1.0),
            box_projection=True,
            projection_blend=0.02
        )

    # 2. Main ceiling slab (placed at room_h, thickness 0.08m extending upward)
    cube(f"{name}_Slab", (0, 0, 0.04), (room_w, room_l, 0.08), tile_mat, parent=root, coll=coll)

    # 3. Metal T-Bar Grid Material
    if tbar_mat is None:
        tbar_mat = mat(f"{name}_TBarMat", (0.88, 0.89, 0.90, 1.0), metal=0.75, rough=0.35)

    # 4. T-Bar Grid Runners (Subtle 15mm metal dividers flush with bottom of ceiling)
    tbar_w = 0.015
    tbar_h = 0.005
    num_y_bays = max(1, int(round(room_l / gl)))
    start_y = -room_l / 2.0
    for j in range(num_y_bays + 1):
        cy = start_y + j * (room_l / num_y_bays)
        cube(f"{name}_TBar_X_{j}", (0, cy, -tbar_h / 2.0), (room_w, tbar_w, tbar_h), tbar_mat, parent=root, coll=coll)

    num_x_bays = max(1, int(round(room_w / gw)))
    start_x = -room_w / 2.0
    for i in range(num_x_bays + 1):
        cx = start_x + i * (room_w / num_x_bays)
        cube(f"{name}_TBar_Y_{i}", (cx, 0, -tbar_h / 2.0), (tbar_w, room_l, tbar_h), tbar_mat, parent=root, coll=coll)

    # 5. Flush Recessed Fluorescent Troffers
    if troffer_cells is None:
        if room_w >= 4.5 and room_l >= 5.0:
            troffer_cells = [(-1.2, 0.6), (1.2, 0.6), (-1.2, -1.8), (1.2, -1.8)]
        elif room_w >= 3.5:
            troffer_cells = [(0.0, 0.6), (0.0, -1.8)]
        else:
            troffer_cells = [(0.0, 0.0)]

    m_lens = mat(f"{name}_TrofferLensMat", (0.95, 0.97, 1.0, 1.0), emit=1.8, rough=0.25)
    m_frame = mat(f"{name}_TrofferFrameMat", (0.80, 0.82, 0.84, 1.0), metal=0.85, rough=0.30)

    for idx, (tx, ty) in enumerate(troffer_cells):
        troffer_w = max(0.50, gw - 0.04)
        troffer_l = max(0.90, gl - 0.04)
        # Flush translucent acrylic lens
        cube(f"{name}_Troffer_{idx}_Lens", (tx, ty, -0.003), (troffer_w - 0.04, troffer_l - 0.04, 0.006), m_lens, parent=root, coll=coll)
        # Metal perimeter trim frame
        cube(f"{name}_Troffer_{idx}_Frame", (tx, ty, -0.004), (troffer_w, troffer_l, 0.008), m_frame, parent=root, coll=coll)
        # Downward motivated soft diffuse Area light
        light_coll = bpy.data.collections.get("03_Lighting") or coll
        add_light(
            name=f"{name}_Troffer_{idx}_Light",
            type='AREA',
            location=(tx, ty, room_h - 0.06),
            energy=60.0,
            color=(0.94, 0.97, 1.0),
            size=troffer_w,
            coll=light_coll
        )

    return root


def add_beamed_ceiling(
    name,
    room_w,
    room_l,
    room_h,
    wt=0.15,
    ceil_mat=None,
    beam_mat=None,
    coll=None,
):
    """Constructs a light-tight ceiling slab with exposed architectural timber beams spanning the shorter axis."""
    if coll is None:
        coll = bpy.data.collections.get("01_Shell") or bpy.context.collection

    m_ceil = ceil_mat or mat(f"{name}_CeilMat", (0.80, 0.80, 0.78, 1.0), rough=0.88)
    m_beam = beam_mat or mat(f"{name}_BeamMat", (0.28, 0.19, 0.13, 1.0), rough=0.52)

    slab = cube(
        "Ceiling",
        (0.0, 0.0, room_h + wt * 0.5),
        (room_w + 2.0 * wt, room_l + 2.0 * wt, wt),
        m_ceil,
        coll=coll,
        entity_kind="shell",
    )
    slab["inward_normal"] = [0.0, 0.0, -1.0]

    beam_w = 0.16
    beam_h = min(0.18, max(0.10, float(room_h) * 0.055))
    beam_z = float(room_h) - beam_h * 0.5

    def _tag_shell(obj):
        if obj is not None:
            obj["entity_kind"] = "shell"
            obj["inward_normal"] = [0.0, 0.0, -1.0]
        return obj

    if room_w <= room_l:
        long_span = float(room_l)
        num_beams = max(3, min(8, int(round(long_span / 1.5)) - 1))
        step = long_span / (num_beams + 1)
        for idx in range(num_beams):
            cy = -long_span * 0.5 + (idx + 1) * step
            _tag_shell(cube(f"{name}_Beam_{idx}", (0.0, cy, beam_z), (room_w, beam_w, beam_h), m_beam, coll=coll, entity_kind="shell"))
        # Perimeter wall-ledger beams along long walls
        ledger_w = beam_w * 0.5
        _tag_shell(cube(f"{name}_Ledger_West", (-room_w * 0.5 + ledger_w * 0.5, 0.0, beam_z), (ledger_w, room_l, beam_h), m_beam, coll=coll, entity_kind="shell"))
        _tag_shell(cube(f"{name}_Ledger_East", (room_w * 0.5 - ledger_w * 0.5, 0.0, beam_z), (ledger_w, room_l, beam_h), m_beam, coll=coll, entity_kind="shell"))
    else:
        long_span = float(room_w)
        num_beams = max(3, min(8, int(round(long_span / 1.5)) - 1))
        step = long_span / (num_beams + 1)
        for idx in range(num_beams):
            cx = -long_span * 0.5 + (idx + 1) * step
            _tag_shell(cube(f"{name}_Beam_{idx}", (cx, 0.0, beam_z), (beam_w, room_l, beam_h), m_beam, coll=coll, entity_kind="shell"))
        ledger_w = beam_w * 0.5
        _tag_shell(cube(f"{name}_Ledger_South", (0.0, -room_l * 0.5 + ledger_w * 0.5, beam_z), (room_w, ledger_w, beam_h), m_beam, coll=coll, entity_kind="shell"))
        _tag_shell(cube(f"{name}_Ledger_North", (0.0, room_l * 0.5 - ledger_w * 0.5, beam_z), (room_w, ledger_w, beam_h), m_beam, coll=coll, entity_kind="shell"))

    return slab


def add_coffered_ceiling(
    name,
    room_w,
    room_l,
    room_h,
    wt=0.15,
    ceil_mat=None,
    coffer_mat=None,
    coll=None,
):
    """Constructs a light-tight ceiling slab with recessed architectural coffer grid and perimeter crown ribs."""
    if coll is None:
        coll = bpy.data.collections.get("01_Shell") or bpy.context.collection

    m_ceil = ceil_mat or mat(f"{name}_CeilMat", (0.80, 0.80, 0.78, 1.0), rough=0.88)
    m_rib = coffer_mat or mat(f"{name}_RibMat", (0.74, 0.74, 0.72, 1.0), rough=0.84)

    slab = cube(
        "Ceiling",
        (0.0, 0.0, room_h + wt * 0.5),
        (room_w + 2.0 * wt, room_l + 2.0 * wt, wt),
        m_ceil,
        coll=coll,
        entity_kind="shell",
    )
    slab["inward_normal"] = [0.0, 0.0, -1.0]

    rib_w = 0.18
    rib_h = min(0.14, max(0.09, float(room_h) * 0.045))
    rib_z = float(room_h) - rib_h * 0.5

    def _tag_shell(obj):
        if obj is not None:
            obj["entity_kind"] = "shell"
            obj["inward_normal"] = [0.0, 0.0, -1.0]
        return obj

    nx = max(2, min(5, int(round(float(room_w) / 1.9))))
    ny = max(2, min(5, int(round(float(room_l) / 1.9))))

    step_x = float(room_w) / nx
    for i in range(1, nx):
        cx = -room_w * 0.5 + i * step_x
        _tag_shell(cube(f"{name}_RibY_{i}", (cx, 0.0, rib_z), (rib_w, room_l, rib_h), m_rib, coll=coll, entity_kind="shell"))

    step_y = float(room_l) / ny
    for j in range(1, ny):
        cy = -room_l * 0.5 + j * step_y
        _tag_shell(cube(f"{name}_RibX_{j}", (0.0, cy, rib_z), (room_w, rib_w, rib_h), m_rib, coll=coll, entity_kind="shell"))

    # Perimeter crown / soffit border ribs
    border_w = rib_w * 0.75
    _tag_shell(cube(f"{name}_Border_North", (0.0, room_l * 0.5 - border_w * 0.5, rib_z), (room_w, border_w, rib_h), m_rib, coll=coll, entity_kind="shell"))
    _tag_shell(cube(f"{name}_Border_South", (0.0, -room_l * 0.5 + border_w * 0.5, rib_z), (room_w, border_w, rib_h), m_rib, coll=coll, entity_kind="shell"))
    _tag_shell(cube(f"{name}_Border_East", (room_w * 0.5 - border_w * 0.5, 0.0, rib_z), (border_w, room_l, rib_h), m_rib, coll=coll, entity_kind="shell"))
    _tag_shell(cube(f"{name}_Border_West", (-room_w * 0.5 + border_w * 0.5, 0.0, rib_z), (border_w, room_l, rib_h), m_rib, coll=coll, entity_kind="shell"))

    return slab


def add_vehicle_tube_shell(
    name,
    room_w,
    room_l,
    room_h,
    wt=0.15,
    wall_mat=None,
    ceil_mat=None,
    trim_mat=None,
    coll=None,
):
    """Constructs a tapered curved-shoulder cabin/vehicle shell ceiling with transverse ribs."""
    if coll is None:
        coll = bpy.data.collections.get("01_Shell") or bpy.context.collection

    m_ceil = ceil_mat or mat(f"{name}_CeilMat", (0.82, 0.84, 0.86, 1.0), rough=0.72)
    m_wall = wall_mat or mat(f"{name}_LinerMat", (0.76, 0.78, 0.81, 1.0), rough=0.68)
    m_trim = trim_mat or mat(f"{name}_RibMat", (0.58, 0.60, 0.64, 1.0), rough=0.50, metal=0.25)

    def _tag_shell(obj):
        if obj is not None:
            obj["entity_kind"] = "shell"
            obj["inward_normal"] = [0.0, 0.0, -1.0]
        return obj

    slab = _tag_shell(
        cube(
            "Ceiling",
            (0.0, 0.0, float(room_h) + float(wt) * 0.5),
            (float(room_w) + 2.0 * float(wt), float(room_l) + 2.0 * float(wt), float(wt)),
            m_ceil,
            coll=coll,
            entity_kind="shell",
        )
    )

    tilt_rad = math.radians(26.0)
    inset_x = min(0.28, float(room_w) * 0.09)
    cant_z = float(room_h) * 0.84
    panel_span_z = max(0.35, float(room_h) * 0.34)
    rib_w = 0.08
    rib_h = min(0.11, max(0.07, float(room_h) * 0.04))
    rib_z = float(room_h) - rib_h * 0.5

    if float(room_l) >= float(room_w):
        # Fuselage runs N-S (+Y/-Y): canted shoulders on East & West, transverse ribs across X
        panel_thick = 0.08
        _tag_shell(
            cube(
                f"{name}_Shoulder_West",
                (-float(room_w) * 0.5 + inset_x, 0.0, cant_z),
                (panel_thick, float(room_l), panel_span_z),
                m_wall,
                rotation=(0.0, tilt_rad, 0.0),
                coll=coll,
                entity_kind="shell",
            )
        )
        _tag_shell(
            cube(
                f"{name}_Shoulder_East",
                (float(room_w) * 0.5 - inset_x, 0.0, cant_z),
                (panel_thick, float(room_l), panel_span_z),
                m_wall,
                rotation=(0.0, -tilt_rad, 0.0),
                coll=coll,
                entity_kind="shell",
            )
        )
        num_ribs = max(3, min(10, int(round(float(room_l) / 1.35))))
        step_y = float(room_l) / (num_ribs + 1)
        for idx in range(num_ribs):
            cy = -float(room_l) * 0.5 + (idx + 1) * step_y
            _tag_shell(
                cube(
                    f"{name}_Rib_{idx}",
                    (0.0, cy, rib_z),
                    (max(0.4, float(room_w) - inset_x * 1.4), rib_w, rib_h),
                    m_trim,
                    coll=coll,
                    entity_kind="shell",
                )
            )
        for side, rx in (("West", -inset_x * 1.6), ("East", inset_x * 1.6)):
            _tag_shell(
                cube(
                    f"{name}_CrownRunner_{side}",
                    (rx, 0.0, rib_z),
                    (0.06, float(room_l), rib_h * 0.85),
                    m_trim,
                    coll=coll,
                    entity_kind="shell",
                )
            )
    else:
        # Fuselage runs E-W (+X/-X): canted shoulders on North & South
        panel_thick = 0.08
        _tag_shell(
            cube(
                f"{name}_Shoulder_South",
                (0.0, -float(room_l) * 0.5 + inset_x, cant_z),
                (float(room_w), panel_thick, panel_span_z),
                m_wall,
                rotation=(-tilt_rad, 0.0, 0.0),
                coll=coll,
                entity_kind="shell",
            )
        )
        _tag_shell(
            cube(
                f"{name}_Shoulder_North",
                (0.0, float(room_l) * 0.5 - inset_x, cant_z),
                (float(room_w), panel_thick, panel_span_z),
                m_wall,
                rotation=(tilt_rad, 0.0, 0.0),
                coll=coll,
                entity_kind="shell",
            )
        )
        num_ribs = max(3, min(10, int(round(float(room_w) / 1.35))))
        step_x = float(room_w) / (num_ribs + 1)
        for idx in range(num_ribs):
            cx = -float(room_w) * 0.5 + (idx + 1) * step_x
            _tag_shell(
                cube(
                    f"{name}_Rib_{idx}",
                    (cx, 0.0, rib_z),
                    (rib_w, max(0.4, float(room_l) - inset_x * 1.4), rib_h),
                    m_trim,
                    coll=coll,
                    entity_kind="shell",
                )
            )
        for side, ry in (("South", -inset_x * 1.6), ("North", inset_x * 1.6)):
            _tag_shell(
                cube(
                    f"{name}_CrownRunner_{side}",
                    (0.0, ry, rib_z),
                    (float(room_w), 0.06, rib_h * 0.85),
                    m_trim,
                    coll=coll,
                    entity_kind="shell",
                )
            )

    return slab


def add_exterior_ground_skirt(
    name,
    room_w,
    room_l,
    ground_mat=None,
    coll=None,
):
    """Places a broad ground skirt below Z=0 in 07_Exterior so open-air cameras never see empty grey void."""
    if coll is None:
        coll = bpy.data.collections.get("07_Exterior") or bpy.context.collection
    m_ground = ground_mat or mat(f"{name}_Mat", (0.16, 0.17, 0.16, 1.0), rough=0.92)
    skirt = cube(
        name,
        (0.0, 0.0, -0.06),
        (float(room_w) + 26.0, float(room_l) + 26.0, 0.04),
        m_ground,
        coll=coll,
        entity_kind="shell",
    )
    return skirt


def add_acoustic_baffle(name, loc, normal=(1, 0, 0), size=(0.90, 0.08, 1.70), lean_angle_deg=5.0, fabric_mat=None, cleat_mat=None, coll=None):
    """Creates a studio acoustic baffle leaning against a wall."""
    yaw = _wall_normal_yaw(normal)
    root = add_empty(f"{name}_Anchor", loc, coll=coll)
    root.rotation_euler = (0, 0, yaw)
    
    w, t, h = size
    wall_name = WallRegistry.resolve_wall_name(normal)
    root["entity_kind"] = "wall_mounted"
    root["wall_category"] = "baffle"
    root["support_object"] = wall_name
    if wall_name in ("East", "West"):
        span = (loc[1] - w / 2.0, loc[1] + w / 2.0)
    else:
        span = (loc[0] - w / 2.0, loc[0] + w / 2.0)
    z_span = (loc[2], loc[2] + h)
    wall_registry.register(wall_name, name, span, z_span, category="baffle")

    m_fabric = fabric_mat or mat(f"{name}_FabricMat", (0.32, 0.34, 0.36, 1.0), rough=0.90)
    m_cleat = cleat_mat or mat("BaffleCleatMat", (0.12, 0.09, 0.07, 1.0), rough=0.50)
    
    # In local space with _wall_normal_yaw:
    # Local +Y points outward into the room along the normal.
    # Local X is along the wall (width).
    # Local Z is vertical (height).
    # Center of baffle at Z = h / 2.0.
    # To lean the top back toward the wall (local -Y), pitch by +lean_angle_deg around local X.
    baffle_rot = (math.radians(lean_angle_deg), 0, 0)
    cube(
        f"{name}_Panel",
        (0, t / 2.0, h / 2.0),
        (w, t, h),
        m_fabric,
        parent=root,
        coll=coll,
        rotation=baffle_rot,
        unwrap=True,
        density=1.0
    )
    
    # Floor cleat kicker block at the base to prevent slipping
    cleat_w = w + 0.04
    cleat_d = 0.04
    cleat_h = 0.035
    cube(
        f"{name}_Cleat",
        (0, t + cleat_d / 2.0, cleat_h / 2.0),
        (cleat_w, cleat_d, cleat_h),
        m_cleat,
        parent=root,
        coll=coll
    )
    return root



# =========================================================================
# CINEMATIC MOVIE TROPE & COMPOUND DRESSING HELPERS
# =========================================================================

CANONICAL_LIGHTING_PRESETS = (
    "hospital_clinical",
    "domestic_warm",
    "courtroom_institutional",
    "warehouse_industrial",
    "neutral_daylight",
    "fbi_listening_post",
    "emergency_dispatch",
    "interrogation_box",
    "noir_diner",
    "luxury_warm_night",
    "moody_desk_lamp",
    "elevator_brass_dim",
    "intimate_dining_booth",
)


def resolve_lighting_preset(preset_name=None, is_night=False):
    """Maps canonical or free-form lighting preset strings to `(canonical_preset, inferred_night)`."""
    raw = (preset_name or "default").strip().lower()
    if raw in CANONICAL_LIGHTING_PRESETS or raw == "default":
        return raw, bool(is_night)

    inferred_night = bool(is_night) or any(
        k in raw for k in ("night", "moody", "dim", "noir", "evening", "candle", "midnight", "late")
    )
    if any(k in raw for k in ("hospital", "clinical", "medical", "ward", "clinic")):
        return "hospital_clinical", inferred_night
    if any(k in raw for k in ("court", "judicial", "hearing", "institutional")):
        return "courtroom_institutional", inferred_night
    if any(k in raw for k in ("warehouse", "industrial", "garage", "factory", "loading")):
        return "warehouse_industrial", inferred_night
    if any(k in raw for k in ("interrogat", "holding", "cell", "prison")):
        return "interrogation_box", inferred_night
    if any(k in raw for k in ("dispatch", "command", "control_room", "bunker")):
        return "emergency_dispatch", inferred_night
    if any(k in raw for k in ("listening", "wiretap", "surveillance", "fbi", "archive_lab")):
        return "fbi_listening_post", inferred_night
    if any(k in raw for k in ("elevator", "lift", "cabin")):
        return "elevator_brass_dim", True
    if any(k in raw for k in ("booth", "alcove", "bistro", "supper_club", "restaurant")):
        return "intimate_dining_booth", True
    if any(k in raw for k in ("desk_lamp", "banker", "walnut", "concierge", "study", "back_office", "forensic")):
        return "moody_desk_lamp", True
    if any(k in raw for k in ("neon", "noir", "diner")):
        return "noir_diner", True
    if any(k in raw for k in ("luxury", "penthouse", "salon", "amber", "chandelier", "hearth", "hotel", "candle")):
        return ("luxury_warm_night", True) if inferred_night else ("domestic_warm", False)
    if any(k in raw for k in ("domestic", "warm", "home", "bedroom", "living", "kitchen")):
        return "domestic_warm", inferred_night
    if any(k in raw for k in ("daylight", "day", "bright", "neutral")):
        return "neutral_daylight", False
    return ("moody_desk_lamp", True) if inferred_night else ("default", False)


def setup_cinematic_lighting(preset_name="default", room_size=None, target_loc=(0, 0, 1.0), world_color=None, world_strength=None, is_night=False, coll=None):
    """Configures cinematic, motivated atmosphere and key practical illumination.
    
    Supported presets:
      - 'neutral_daylight': Clean, balanced realistic daylight fill and motivated exterior window flood.
      - 'hospital_clinical': Cool, high-CRI clean diffuse overhead daylight balanced with bright console accents.
      - 'domestic_warm': Intimate, warm practicals with amber incandescent spill and soft ambient bounce.
      - 'courtroom_institutional': Dignified, authoritative overhead downlights with neutral wall bounce.
      - 'warehouse_industrial': High-contrast sodium-vapor / cool fluorescent beams with deep perimeter shadows.
      - 'fbi_listening_post': Moody dark ambient, cool exterior window backlight, warm focused desk task spot, subtle status LED glows.
      - 'emergency_dispatch': Deep cool navy ambient, clean console troffer downlights, cyan screen bounce, red alert accent.
      - 'interrogation_box': Near pitch-black perimeter falloff, high-contrast overhead bare cone spot over table.
      - 'noir_diner': Moody night interior, high-contrast neon sidelight through blinds, warm table amber practical.
      - 'luxury_warm_night': Deep evening interior with warm amber sconce/chandelier practicals and cool rain-window rim.
      - 'moody_desk_lamp': Dark walnut office/study with focused warm banker's lamp pool and subtle cool window rim.
      - 'elevator_brass_dim': Compact dim warm overhead cabin sconce with subtle brass control-panel glow.
      - 'intimate_dining_booth': Dark restaurant alcove with low warm amber table lamp and muted ambient falloff.
      - 'default': Standard bright ambient baseline (legacy behavior).
    """
    p, eff_night = resolve_lighting_preset(preset_name, is_night=is_night)
    lights = []
    tx, ty, tz = target_loc

    if p == "hospital_clinical":
        c = world_color or (0.85, 0.90, 0.95, 1.0)
        s = world_strength if world_strength is not None else 0.60
        setup_world(color=c, strength=s)
        lights.append(add_light(
            name="Cinematic_Clinical_Troffer",
            type='AREA',
            location=(tx, ty, tz + 1.6),
            energy=180.0,
            color=(0.92, 0.96, 1.0),
            size=1.8,
            coll=coll
        ))
        lights.append(add_light(
            name="Cinematic_Medical_Console",
            type='POINT',
            location=(tx + 0.8, ty, tz + 0.3),
            energy=25.0,
            color=(0.20, 0.85, 0.70),
            coll=coll
        ))
        lights.append(add_light(
            name="Cinematic_Ambient_Fill",
            type='POINT',
            location=(tx, ty - 1.2, tz + 1.2),
            energy=20.0,
            color=(0.90, 0.92, 0.96),
            coll=coll
        ))
    elif p == "domestic_warm":
        c = world_color or ((0.08, 0.06, 0.05, 1.0) if eff_night else (0.95, 0.92, 0.85, 1.0))
        s = world_strength if world_strength is not None else (0.30 if eff_night else 0.50)
        setup_world(color=c, strength=s)
        lights.append(add_light(
            name="Cinematic_Warm_Practical",
            type='POINT',
            location=(tx - 0.4, ty - 0.2, tz + 0.6),
            energy=60.0,
            color=(1.0, 0.82, 0.50),
            coll=coll
        ))
        lights.append(add_light(
            name="Cinematic_Soft_Window",
            type='AREA',
            location=(tx, ty + 2.0, tz + 1.0),
            energy=80.0,
            color=(0.90, 0.90, 0.96),
            size=1.6,
            coll=coll
        ))
        lights.append(add_light(
            name="Cinematic_Room_Bounce",
            type='POINT',
            location=(tx + 1.2, ty - 1.0, tz + 0.8),
            energy=15.0,
            color=(1.0, 0.75, 0.45),
            coll=coll
        ))
    elif p == "courtroom_institutional":
        c = world_color or (0.80, 0.82, 0.85, 1.0)
        s = world_strength if world_strength is not None else 0.45
        setup_world(color=c, strength=s)
        lights.append(add_light(
            name="Cinematic_Bench_Downlight",
            type='AREA',
            location=(tx, ty, tz + 1.8),
            energy=160.0,
            color=(1.0, 0.96, 0.90),
            size=2.0,
            coll=coll
        ))
        lights.append(add_light(
            name="Cinematic_Authoritative_Spot",
            type='SPOT',
            location=(tx, ty - 0.5, tz + 1.5),
            energy=80.0,
            color=(1.0, 0.94, 0.86),
            spot_size=math.radians(55.0),
            spot_blend=0.30,
            coll=coll
        ))
        lights.append(add_light(
            name="Cinematic_Institutional_Fill",
            type='POINT',
            location=(tx + 1.5, ty - 1.5, tz + 1.0),
            energy=25.0,
            color=(0.85, 0.88, 0.92),
            coll=coll
        ))
    elif p == "warehouse_industrial":
        c = world_color or (0.02, 0.02, 0.03, 1.0)
        s = world_strength if world_strength is not None else 0.15
        setup_world(color=c, strength=s)
        lights.append(add_light(
            name="Cinematic_HighBay_Sodium",
            type='SPOT',
            location=(tx, ty, tz + 2.4),
            energy=200.0,
            color=(1.0, 0.78, 0.35),
            spot_size=math.radians(60.0),
            spot_blend=0.25,
            coll=coll
        ))
        lights.append(add_light(
            name="Cinematic_Industrial_Flood",
            type='AREA',
            location=(tx - 2.0, ty, tz + 1.8),
            energy=90.0,
            color=(0.70, 0.85, 1.0),
            size=2.2,
            coll=coll
        ))
        lights.append(add_light(
            name="Cinematic_Shadow_Fill",
            type='POINT',
            location=(tx + 1.8, ty - 1.8, tz + 0.6),
            energy=10.0,
            color=(0.10, 0.12, 0.18),
            coll=coll
        ))
    elif p == "neutral_daylight":
        c = world_color or (0.90, 0.94, 1.0, 1.0)
        s = world_strength if world_strength is not None else 0.55
        setup_world(color=c, strength=s)
        lights.append(add_light(
            name="Cinematic_Window_Key",
            type='AREA',
            location=(tx, ty + 2.0, tz + 1.4),
            energy=160.0,
            color=(0.92, 0.96, 1.0),
            size=2.0,
            coll=coll
        ))
        lights.append(add_light(
            name="Cinematic_Overhead_Fill",
            type='AREA',
            location=(tx, ty - 0.5, tz + 1.8),
            energy=100.0,
            color=(1.0, 0.98, 0.94),
            size=1.8,
            coll=coll
        ))
        lights.append(add_light(
            name="Cinematic_Ambient_Bounce",
            type='POINT',
            location=(tx + 1.5, ty - 1.2, tz + 1.0),
            energy=20.0,
            color=(0.88, 0.90, 0.94),
            coll=coll
        ))
    elif p == "fbi_listening_post":
        c = world_color or (0.015, 0.02, 0.035, 1.0)
        s = world_strength if world_strength is not None else 0.05
        setup_world(color=c, strength=s)
        # Motivated warm 2700K desk task lamp spot focused on work surface
        lights.append(add_light(
            name="Cinematic_Task_Spot",
            type='SPOT',
            location=(tx - 0.45, ty - 0.15, tz + 0.65),
            energy=85.0,
            color=(1.0, 0.78, 0.48),
            spot_size=math.radians(38.0),
            spot_blend=0.30,
            coll=coll
        ))
        # Cool 5600K cyan exterior window rim through blinds
        lights.append(add_light(
            name="Cinematic_Window_Rim",
            type='AREA',
            location=(tx, ty + 2.4, tz + 0.90),
            energy=140.0,
            color=(0.40, 0.65, 1.0),
            size=1.8,
            coll=coll
        ))
        # Spectral monitor telemetry screen bounce
        lights.append(add_light(
            name="Cinematic_Screen_Bounce",
            type='POINT',
            location=(tx + 0.45, ty + 0.05, tz + 0.25),
            energy=18.0,
            color=(0.20, 0.85, 0.65),
            coll=coll
        ))
        # Subtle deep navy shadow fill to preserve chiaroscuro
        lights.append(add_light(
            name="Cinematic_Ambient_Fill",
            type='POINT',
            location=(tx, ty - 1.5, tz + 0.80),
            energy=8.0,
            color=(0.15, 0.22, 0.35),
            coll=coll
        ))
    elif p == "emergency_dispatch":
        c = world_color or (0.04, 0.06, 0.14, 1.0)
        s = world_strength if world_strength is not None else 0.35
        setup_world(color=c, strength=s)
        lights.append(add_light(
            name="Cinematic_Console_Troffer",
            type='AREA',
            location=(tx, ty, tz + 1.4),
            energy=150.0,
            color=(0.88, 0.94, 1.0),
            size=1.2,
            coll=coll
        ))
        lights.append(add_light(
            name="Cinematic_Screen_Bounce",
            type='POINT',
            location=(tx, ty + 0.3, tz + 0.2),
            energy=35.0,
            color=(0.25, 0.75, 1.0),
            coll=coll
        ))
        lights.append(add_light(
            name="Cinematic_Alert_Accent",
            type='POINT',
            location=(tx + 1.8, ty, tz + 1.0),
            energy=20.0,
            color=(1.0, 0.15, 0.10),
            coll=coll
        ))
    elif p == "interrogation_box":
        c = world_color or (0.01, 0.01, 0.01, 1.0)
        s = world_strength if world_strength is not None else 0.08
        setup_world(color=c, strength=s)
        lights.append(add_light(
            name="Cinematic_Interrogation_Cone",
            type='SPOT',
            location=(tx, ty, tz + 1.2),
            energy=160.0,
            color=(1.0, 0.96, 0.88),
            spot_size=math.radians(42.0),
            spot_blend=0.25,
            coll=coll
        ))
        lights.append(add_light(
            name="Cinematic_Shadow_Rim",
            type='POINT',
            location=(tx + 1.5, ty - 1.5, tz + 0.4),
            energy=10.0,
            color=(0.10, 0.15, 0.20),
            coll=coll
        ))
    elif p == "noir_diner":
        c = world_color or (0.03, 0.02, 0.05, 1.0)
        s = world_strength if world_strength is not None else 0.25
        setup_world(color=c, strength=s)
        lights.append(add_light(
            name="Cinematic_Neon_Rim",
            type='AREA',
            location=(tx - 2.0, ty, tz + 0.5),
            energy=130.0,
            color=(1.0, 0.12, 0.55),
            size=1.0,
            coll=coll
        ))
        lights.append(add_light(
            name="Cinematic_Amber_Pendant",
            type='POINT',
            location=(tx, ty, tz + 0.55),
            energy=50.0,
            color=(1.0, 0.78, 0.45),
            coll=coll
        ))
    elif p == "luxury_warm_night":
        c = world_color or (0.03, 0.025, 0.04, 1.0)
        s = world_strength if world_strength is not None else 0.18
        setup_world(color=c, strength=s)
        lights.append(add_light(
            name="Cinematic_Salon_Amber_Key",
            type='AREA',
            location=(tx, ty - 0.3, tz + 1.5),
            energy=95.0,
            color=(1.0, 0.76, 0.42),
            size=1.4,
            coll=coll
        ))
        lights.append(add_light(
            name="Cinematic_Sconce_Practical",
            type='POINT',
            location=(tx - 1.0, ty - 0.4, tz + 0.65),
            energy=45.0,
            color=(1.0, 0.72, 0.38),
            coll=coll
        ))
        lights.append(add_light(
            name="Cinematic_Rain_Window_Rim",
            type='AREA',
            location=(tx, ty + 2.4, tz + 1.1),
            energy=75.0,
            color=(0.45, 0.62, 0.92),
            size=1.8,
            coll=coll
        ))
        lights.append(add_light(
            name="Cinematic_Hearth_Bounce",
            type='POINT',
            location=(tx + 1.2, ty - 0.8, tz + 0.4),
            energy=16.0,
            color=(1.0, 0.68, 0.34),
            coll=coll
        ))
    elif p == "moody_desk_lamp":
        c = world_color or (0.02, 0.018, 0.02, 1.0)
        s = world_strength if world_strength is not None else 0.12
        setup_world(color=c, strength=s)
        lights.append(add_light(
            name="Cinematic_Banker_Lamp_Spot",
            type='SPOT',
            location=(tx - 0.35, ty - 0.15, tz + 0.65),
            energy=95.0,
            color=(1.0, 0.80, 0.46),
            spot_size=math.radians(48.0),
            spot_blend=0.35,
            coll=coll
        ))
        lights.append(add_light(
            name="Cinematic_Desk_Warm_Spill",
            type='POINT',
            location=(tx - 0.25, ty + 0.10, tz + 0.35),
            energy=22.0,
            color=(1.0, 0.78, 0.45),
            coll=coll
        ))
        lights.append(add_light(
            name="Cinematic_Study_Window_Rim",
            type='AREA',
            location=(tx, ty + 2.2, tz + 1.0),
            energy=60.0,
            color=(0.45, 0.60, 0.88),
            size=1.6,
            coll=coll
        ))
    elif p == "elevator_brass_dim":
        c = world_color or (0.015, 0.012, 0.015, 1.0)
        s = world_strength if world_strength is not None else 0.10
        setup_world(color=c, strength=s)
        lights.append(add_light(
            name="Cinematic_Cabin_Overhead",
            type='AREA',
            location=(tx, ty, tz + 1.2),
            energy=55.0,
            color=(1.0, 0.80, 0.48),
            size=0.8,
            coll=coll
        ))
        lights.append(add_light(
            name="Cinematic_Brass_Panel_Glow",
            type='POINT',
            location=(tx + 0.65, ty + 0.4, tz + 0.2),
            energy=12.0,
            color=(1.0, 0.74, 0.36),
            coll=coll
        ))
    elif p == "intimate_dining_booth":
        c = world_color or (0.025, 0.018, 0.02, 1.0)
        s = world_strength if world_strength is not None else 0.15
        setup_world(color=c, strength=s)
        lights.append(add_light(
            name="Cinematic_Booth_Table_Lamp",
            type='POINT',
            location=(tx, ty, tz + 0.45),
            energy=45.0,
            color=(1.0, 0.75, 0.40),
            coll=coll
        ))
        lights.append(add_light(
            name="Cinematic_Booth_Spot",
            type='SPOT',
            location=(tx, ty - 0.3, tz + 1.3),
            energy=65.0,
            color=(1.0, 0.80, 0.50),
            spot_size=math.radians(52.0),
            spot_blend=0.35,
            coll=coll
        ))
        lights.append(add_light(
            name="Cinematic_Alcove_Bounce",
            type='POINT',
            location=(tx + 1.0, ty - 1.0, tz + 0.6),
            energy=10.0,
            color=(0.75, 0.48, 0.28),
            coll=coll
        ))
    else:
        c = world_color or (1.0, 0.96, 0.9, 1.0)
        s = world_strength if world_strength is not None else 0.5
        setup_world(color=c, strength=s)
        lights.append(add_light(
            name="Cinematic_Overhead_Fill",
            type='AREA',
            location=(tx, ty, tz + 1.8),
            energy=100.0,
            color=(1.0, 0.98, 0.95),
            size=1.5,
            coll=coll
        ))
    return lights


def kelvin_to_rgb(kelvin):
    """Approximate linear-ish RGB (0..1) for a black-body colour temperature (Tanner Helland fit, 1000-40000K)."""
    t = max(1000.0, min(40000.0, float(kelvin))) / 100.0
    if t <= 66.0:
        r = 255.0
        g = 99.4708025861 * math.log(t) - 161.1195681661
        b = 0.0 if t <= 19.0 else 138.5177312231 * math.log(t - 10.0) - 305.0447927307
    else:
        r = 329.698727446 * ((t - 60.0) ** -0.1332047592)
        g = 288.1221695283 * ((t - 60.0) ** -0.0755148492)
        b = 255.0
    return tuple(max(0.0, min(255.0, c)) / 255.0 for c in (r, g, b))


LIGHTING_STATE_COLLECTION_PREFIX = "Lighting_State_"
# Window key energy (W) per exterior class for time-of-day states.
LIGHTING_STATE_WINDOW_ENERGY = {"day": 400.0, "dusk": 160.0, "night": 90.0}


def lighting_state_collection_name(state_id):
    return f"{LIGHTING_STATE_COLLECTION_PREFIX}{state_id}"


def get_scene_lighting_states():
    """Returns the time-of-day states registered by setup_time_of_day_lighting (list of dicts), or []."""
    if not bpy:
        return []
    raw = bpy.context.scene.get("lighting_states")
    if not raw:
        return []
    try:
        return json.loads(raw)
    except (TypeError, ValueError) as e:
        print(f"[LightingState] Ignoring malformed scene['lighting_states']: {e}")
        return []


def resolve_lighting_state(requested, states):
    """Maps a requested state name to one registered time-of-day state (or None).

    Exact state IDs win. The legacy 'DAY'/'NIGHT' requests from the director map to the first 'day'
    state / last 'night' state, falling back to the first / last state in story order.
    """
    if not states:
        return None
    req = str(requested).strip().lower()
    for s in states:
        if str(s.get("id", "")).lower() == req:
            return s
    if req == "night":
        night_states = [s for s in states if s.get("exterior") == "night"]
        return night_states[-1] if night_states else states[-1]
    if req == "day":
        day_states = [s for s in states if s.get("exterior") == "day"]
        return day_states[0] if day_states else states[0]
    return None


def _collection_has_lights(col) -> bool:
    """Returns True if `col` or any descendant subcollection contains a LIGHT object."""
    if not col:
        return False
    for obj in getattr(col, "objects", ()):
        if getattr(obj, "type", None) == "LIGHT":
            return True
    children = getattr(col, "children", None)
    if children is not None:
        try:
            child_iter = iter(children)
        except TypeError:
            child_iter = ()
        for child in child_iter:
            if _collection_has_lights(child):
                return True
    return False


def set_scene_lighting_state(state="DAY"):
    """Toggles coordinated lighting rigs in the scene.

    Mutes or activates 'Lighting_Day' vs 'Lighting_Night' collections and adjusts
    exterior backdrop plane visibility and world background strength. When the set
    registered time-of-day states (setup_time_of_day_lighting), `state` may also be a
    state ID (e.g. 'blue_hour'); only that state's Lighting_State_<id> collection is shown.
    """
    if not bpy:
        return

    time_state = resolve_lighting_state(state, get_scene_lighting_states())
    if time_state:
        exterior = time_state.get("exterior", "day")
        is_night = exterior != "day"
        active_name = lighting_state_collection_name(time_state.get("id"))
        for col in bpy.data.collections:
            if col.name.startswith(LIGHTING_STATE_COLLECTION_PREFIX):
                hidden = col.name != active_name
                col.hide_render = hidden
                col.hide_viewport = hidden
    else:
        exterior = None
        is_night = str(state).strip().upper() == "NIGHT"
    day_col = bpy.data.collections.get("Lighting_Day")
    night_col = bpy.data.collections.get("Lighting_Night")
    has_day_lights = _collection_has_lights(day_col)
    has_night_lights = _collection_has_lights(night_col)

    if time_state:
        if day_col:
            day_col.hide_render = is_night
            day_col.hide_viewport = is_night
        if night_col:
            night_col.hide_render = not is_night
            night_col.hide_viewport = not is_night
    else:
        if is_night:
            if night_col:
                night_col.hide_render = False
                night_col.hide_viewport = False
            if day_col:
                hide_day = bool(has_night_lights or not has_day_lights)
                day_col.hide_render = hide_day
                day_col.hide_viewport = hide_day
        else:
            if day_col:
                day_col.hide_render = False
                day_col.hide_viewport = False
            if night_col:
                hide_night = bool(has_day_lights or not has_night_lights)
                night_col.hide_render = hide_night
                night_col.hide_viewport = hide_night

    # Adjust exterior backdrop plane visibility / emission if present
    has_day_night_backdrop = False
    for obj in bpy.data.objects:
        nl = obj.name.lower()
        if "night" in nl and ("backdrop" in nl or "sky" in nl):
            obj.hide_render = not is_night
            obj.hide_viewport = not is_night
            has_day_night_backdrop = True
        elif "day" in nl and ("backdrop" in nl or "sky" in nl):
            obj.hide_render = is_night
            obj.hide_viewport = is_night
            has_day_night_backdrop = True

    # Adjust world ambient baseline only when switchable time-of-day rigs/backdrops exist
    has_switchable_lighting = bool(time_state) or (has_day_lights and has_night_lights) or has_day_night_backdrop
    scene = bpy.context.scene
    if has_switchable_lighting and scene.world and scene.world.node_tree:
        for node in scene.world.node_tree.nodes:
            if node.type == 'BACKGROUND':
                if exterior == "dusk":
                    r, g, b = kelvin_to_rgb(time_state.get("window_kelvin", 4000))
                    node.inputs['Color'].default_value = (r * 0.25, g * 0.25, b * 0.25, 1.0)
                    node.inputs['Strength'].default_value = 0.35
                elif is_night:
                    node.inputs['Color'].default_value = (0.02, 0.03, 0.05, 1.0)
                    node.inputs['Strength'].default_value = 0.20
                else:
                    is_open_air_rooftop = (
                        bool(time_state)
                        and (_pick_primary_shell_surface("floor") is not None)
                        and (_pick_primary_shell_surface("ceiling") is None)
                    )
                    if is_open_air_rooftop:
                        node.inputs['Color'].default_value = (0.45, 0.62, 0.85, 1.0)
                        node.inputs['Strength'].default_value = 0.30
                    else:
                        node.inputs['Color'].default_value = (0.85, 0.90, 1.0, 1.0)
                        node.inputs['Strength'].default_value = 1.0

    label = time_state.get("id") if time_state else ('NIGHT' if is_night else 'DAY')
    print(f"[LightingState] Successfully set scene lighting state to {label}")


def setup_time_of_day_lighting(states, window_loc, window_size, normal=(0, -1, 0), target_loc=(0, 0, 1.0), coll=None):
    """Builds one switchable window-light rig per time-of-day state (e.g. dusk -> blue hour -> streetlight).

    Each state gets its own `Lighting_State_<id>` collection (under 03_Lighting) holding an AREA key light
    in the window opening (or a directional SUN key for open-air sets with no ceiling), coloured by the
    state's `window_kelvin` and scaled by its `exterior` ('day' | 'dusk' | 'night'). The states are
    stored on the scene so `set_scene_lighting_state(<id>)` can switch between them later; the first
    state is activated.

    Args:
        states: list of {"id": str, "window_kelvin": int, "exterior": "day"|"dusk"|"night"} in story order
            (the set spec's `lighting_states`).
        window_loc: (x, y, z) centre of the window opening.
        window_size: (width, height) of the window opening in metres.
        normal: unit vector pointing from the window INTO the room.
        target_loc: point the window key light aims at (usually the main action zone).
        coll: parent collection (defaults to 03_Lighting).

    Returns:
        dict mapping state id -> light object.
    """
    if not states:
        return {}
    parent = coll or setup_collections()["03_Lighting"]
    nx, ny, nz = normal
    light_loc = (window_loc[0] + nx * 0.05, window_loc[1] + ny * 0.05, window_loc[2] + nz * 0.05)
    aim = mathutils.Vector(target_loc) - mathutils.Vector(light_loc)
    is_open_air = _pick_primary_shell_surface("ceiling") is None

    lights = {}
    for state in states:
        state_id = str(state["id"])
        exterior = state.get("exterior", "day")
        col_name = lighting_state_collection_name(state_id)
        state_col = bpy.data.collections.get(col_name)
        if not state_col:
            state_col = bpy.data.collections.new(col_name)
            parent.children.link(state_col)
        if is_open_air and exterior in ("day", "dusk"):
            light = add_light(
                name=f"Sun_Key_{state_id}",
                type='SUN',
                location=window_loc,
                energy=4.5 if exterior == "day" else 2.5,
                angle=math.radians(1.5),
                color=kelvin_to_rgb(state.get("window_kelvin", 5200)),
                coll=state_col,
            )
        else:
            light = add_light(
                name=f"Window_Key_{state_id}",
                type='AREA',
                location=light_loc,
                energy=LIGHTING_STATE_WINDOW_ENERGY.get(exterior, LIGHTING_STATE_WINDOW_ENERGY["day"]),
                color=kelvin_to_rgb(state.get("window_kelvin", 5500)),
                shape='RECTANGLE',
                size=float(window_size[0]),
                size_y=float(window_size[1]),
                coll=state_col,
            )
        light.rotation_euler = aim.to_track_quat('-Z', 'Y').to_euler()
        lights[state_id] = light

    bpy.context.scene["lighting_states"] = json.dumps([
        {"id": str(s["id"]), "window_kelvin": int(s.get("window_kelvin", 5500)), "exterior": s.get("exterior", "day")}
        for s in states
    ])
    set_scene_lighting_state(str(states[0]["id"]))
    return lights


def setup_coordinated_lighting(preset_name="neutral_daylight", target_loc=(0, 0, 1.0), day_coll=None, night_coll=None, shared_coll=None):
    """Sets up dual-state coordinated lighting rigs (Day and Night) in corresponding collections."""
    cols = setup_collections()
    day_c = day_coll or cols.get("Lighting_Day")
    night_c = night_coll or cols.get("Lighting_Night")
    shared_c = shared_coll or cols.get("Lighting_Shared")

    tx, ty, tz = target_loc
    p = (preset_name or "default").lower()
    lights = {"day": [], "night": []}

    # 1. Day Rig (Daylight window flood, sun rim, ambient bounce)
    sun = add_light(
        name="Day_Sun_Key",
        type='SUN',
        location=(tx - 2.0, ty + 3.5, tz + 3.0),
        energy=3.5,
        color=(1.0, 0.96, 0.88),
        coll=day_c
    )
    win_day = add_light(
        name="Day_Window_Fill",
        type='AREA',
        location=(tx, ty + 2.5, tz + 1.2),
        energy=180.0,
        color=(0.85, 0.92, 1.0),
        size=2.0,
        coll=day_c
    )
    ambient_day = add_light(
        name="Day_Ambient_Bounce",
        type='POINT',
        location=(tx, ty - 1.0, tz + 1.5),
        energy=25.0,
        color=(0.95, 0.95, 1.0),
        coll=day_c
    )
    lights["day"].extend([sun, win_day, ambient_day])

    # 2. Night Rig (Moody practicals, warm task spot, cool exterior rim)
    task_night = add_light(
        name="Night_Task_Spot",
        type='SPOT',
        location=(tx, ty - 0.20, tz + 0.65),
        energy=85.0,
        color=(1.0, 0.82, 0.55),
        spot_size=math.radians(48.0),
        spot_blend=0.35,
        coll=night_c
    )
    win_night = add_light(
        name="Night_Window_Spill",
        type='AREA',
        location=(tx, ty + 2.5, tz + 0.9),
        energy=90.0,
        color=(0.35, 0.55, 1.0),
        size=1.6,
        coll=night_c
    )
    ambient_night = add_light(
        name="Night_Ambient_Fill",
        type='POINT',
        location=(tx, ty - 1.5, tz + 0.8),
        energy=12.0,
        color=(0.15, 0.25, 0.40),
        coll=night_c
    )
    lights["night"].extend([task_night, win_night, ambient_night])

    # Default to DAY active
    set_scene_lighting_state("DAY")
    return lights


def add_venetian_blinds(name, win_loc, win_size, slat_angle_deg=35.0, normal=(0, 1, 0), coll=None):
    """Creates a realistic venetian blind assembly mounted inside window opening.
    
    Catalog-first: imports 'window_blinds.glb' scaled to fit the window opening.
    Falls back to procedural slats if asset is missing.
    Mounted inside window opening with local +Y pointing into the room.
    """
    if coll is None:
        coll = bpy.data.collections.get("02_Architecture") or bpy.context.collection

    yaw = _wall_normal_yaw(normal)
    root = add_empty(f"{name}_Anchor", win_loc, coll=coll)
    root.rotation_euler = (0, 0, yaw)
    root["entity_kind"] = "wall_mounted"
    root["wall_category"] = "blinds"
    root["support_object"] = WallRegistry.resolve_wall_name(normal)

    w, h = win_size
    assets_dir = get_assets_dir()
    glb_path = os.path.join(assets_dir, "window_blinds.glb") if assets_dir else None

    if glb_path and os.path.exists(glb_path):
        # Native window_blinds.glb bounds: W=1.31m (X), D=0.023m (Y), H=0.608m (Z)
        # Slat front faces -Y in asset space; rotation_z=180.0 turns -Y to +Y (into room).
        scale_x = max(0.1, (w - 0.04) / 1.31)
        scale_z = max(0.1, (h - 0.05) / 0.608)
        scale_y = 1.0
        import_glb_asset(
            filename="window_blinds.glb",
            name=f"{name}_Model",
            local_loc=(0.0, 0.02, 0.0),
            rotation_z=180.0,
            scale=(scale_x, scale_y, scale_z),
            collection_name=coll.name if hasattr(coll, "name") else "02_Architecture",
            parent=root
        )
        return root


    # Procedural Fallback
    slat_w = max(0.2, w - 0.04)
    slat_d = 0.035
    slat_t = 0.002
    spacing = 0.030
    m_slat = mat("Mat_VenetianSlat", (0.88, 0.88, 0.85, 1.0), rough=0.35, metal=0.4)
    m_rail = mat("Mat_VenetianRail", (0.25, 0.25, 0.25, 1.0), rough=0.4, metal=0.8)
    m_cord = mat("Mat_VenetianCord", (0.75, 0.75, 0.72, 1.0), rough=0.7)

    cube(f"{name}_Headrail", (0, 0.02, h / 2.0 - 0.025), (slat_w + 0.02, 0.05, 0.04), m_rail, parent=root, coll=coll)
    cube(f"{name}_BottomRail", (0, 0.02, -h / 2.0 + 0.015), (slat_w + 0.02, 0.04, 0.025), m_rail, parent=root, coll=coll)

    cord_x = slat_w * 0.35
    cord_len = max(0.1, h - 0.05)
    cylinder(f"{name}_Cord_L", (-cord_x, 0.02, 0), 0.002, cord_len, m_cord, parent=root, coll=coll)
    cylinder(f"{name}_Cord_R", (cord_x, 0.02, 0), 0.002, cord_len, m_cord, parent=root, coll=coll)

    num_slats = int((h - 0.08) / spacing)
    slat_rot = (math.radians(slat_angle_deg), 0, 0)
    for i in range(num_slats):
        sz = (h / 2.0 - 0.05) - (i * spacing)
        cube(
            f"{name}_Slat_{i+1}",
            (0, 0.02, sz),
            (slat_w, slat_d, slat_t),
            m_slat,
            parent=root,
            coll=coll,
            rotation=slat_rot
        )
    return root



def add_executive_desk(name, loc, rotation_z=0.0, size=(1.80, 0.90, 0.74), desk_mat=None, handle_mat=None, coll=None, face_chair=None):
    """Constructs a high-fidelity vintage double-pedestal executive desk.
    
    Includes beveled desktop, left and right drawer pedestals with plinth bases,
    drawer face reveals, vintage brass hardware pulls, and a recessed kneehole modesty panel.
    """
    if coll is None:
        coll = bpy.data.collections.get("04_Furniture") or bpy.context.collection

    root = add_empty(name, loc, coll=coll)
    root.rotation_euler = (0, 0, math.radians(rotation_z))
    root["is_desk"] = True
    root["operator_face"] = "-Y"
    root["furniture_type"] = "desk"
    root["entity_kind"] = "floor_standing"

    w, d, h = size
    if desk_mat is None:
        desk_mat = textured_mat(
            name=f"{name}_WoodMat",
            diffuse_path="//textures/dark_walnut_trim_diffuse.png",
            normal_path="//textures/dark_walnut_trim_normal.png",
            roughness_path="//textures/dark_walnut_trim_roughness.png",
            scale=(1.2, 1.2, 1.2),
            box_projection=True,
            projection_blend=0.05
        )
    if handle_mat is None:
        handle_mat = mat(f"{name}_BrassHardwareMat", (0.82, 0.68, 0.28, 1.0), metal=0.90, rough=0.25)

    # 1. Desktop Slab (with 3cm edge overhang)
    top_t = 0.045
    cube(f"{name}_Desktop", (0, 0, h - top_t / 2.0), (w, d, top_t), desk_mat, parent=root, coll=coll)

    # Pedestal dimensions
    ped_w = 0.46
    ped_d = d - 0.08
    ped_h = h - top_t
    ped_x_left = -w / 2.0 + 0.04 + ped_w / 2.0
    ped_x_right = w / 2.0 - 0.04 - ped_w / 2.0
    ped_y = 0.0

    # 2. Left & Right Pedestals
    for side, px in [("Left", ped_x_left), ("Right", ped_x_right)]:
        # Main pedestal body
        cube(f"{name}_Pedestal_{side}", (px, ped_y, ped_h / 2.0), (ped_w, ped_d, ped_h), desk_mat, parent=root, coll=coll)
        # Plinth base toe-kick (slight inset)
        cube(f"{name}_Plinth_{side}", (px, ped_y, 0.03), (ped_w - 0.03, ped_d - 0.03, 0.06), desk_mat, parent=root, coll=coll)

        # 3 Drawer Face Reveals on the operator side (-Y in local space)
        drawer_h = (ped_h - 0.08) / 3.0
        for di in range(3):
            dz = 0.06 + di * drawer_h + drawer_h / 2.0
            face_y = -ped_d / 2.0 - 0.008
            cube(f"{name}_DrawerFace_{side}_{di}", (px, face_y, dz), (ped_w - 0.04, 0.016, drawer_h - 0.015), desk_mat, parent=root, coll=coll)
            # Vintage brass bail handle
            handle = cylinder(f"{name}_Handle_{side}_{di}", (px, face_y - 0.015, dz), 0.01, 0.10, handle_mat, parent=root, coll=coll)
            handle.rotation_euler = (0, math.radians(90), 0)

    # 3. Center Modesty Panel (recessed between pedestals, on visitor side +Y in local space)
    knee_w = (ped_x_right - ped_w / 2.0) - (ped_x_left + ped_w / 2.0)
    modesty_y = ped_d / 4.0
    modesty_h = ped_h - 0.14
    cube(f"{name}_ModestyPanel", (0, modesty_y, 0.14 + modesty_h / 2.0), (knee_w, 0.02, modesty_h), desk_mat, parent=root, coll=coll)

    # 4. Center Pencil Drawer (beneath desktop)
    cube(f"{name}_PencilDrawer", (0, -ped_d / 2.0 - 0.008, h - top_t - 0.035), (knee_w - 0.04, 0.016, 0.05), desk_mat, parent=root, coll=coll)
    p_handle = cylinder(f"{name}_PencilHandle", (0, -ped_d / 2.0 - 0.023, h - top_t - 0.035), 0.008, 0.12, handle_mat, parent=root, coll=coll)
    p_handle.rotation_euler = (0, math.radians(90), 0)

    # 5. Register Usable Desktop Surface
    dx_half = w / 2.0
    dy_half = d / 2.0
    surface_name = f"SURFACE_{name.upper()}"
    root[surface_name] = {
        "z": h,
        "type": "desk_surface",
        "bounds": [-dx_half, dx_half, -dy_half, dy_half]
    }

    if face_chair is not None:
        orient_to_face(root, face_chair, cardinal=True)

    return root



def add_listening_post_suite(name, desk_loc, rotation_z=0.0, desk_size=(1.80, 0.85, 0.74), coll=None):
    """Creates a complete cinematic covert listening post / wiretap audio surveillance workstation.
    
    Includes heavy utilitarian workstation table, vertical 19-inch audio rack tower with illuminated VU meters,
    dual monitoring displays with waveform readouts, audio console, gooseneck task lamp, and headphone gear.
    """
    root = add_empty(f"{name}_Anchor", desk_loc, coll=coll)
    root.rotation_euler = (0, 0, math.radians(rotation_z))
    root["is_desk"] = True
    root["operator_face"] = "-Y"
    root["furniture_type"] = "workstation"
    root["entity_kind"] = "floor_standing"

    dw, dd, dh = desk_size
    m_wood = mat("Mat_WorkstationTop", (0.22, 0.18, 0.14, 1.0), rough=0.6)
    m_steel = mat("Mat_IndustrialSteel", (0.12, 0.12, 0.13, 1.0), rough=0.35, metal=0.85)
    m_chassis = mat("Mat_RackChassis", (0.08, 0.08, 0.09, 1.0), rough=0.4, metal=0.7)
    m_vu_amber = mat("Mat_VUMeter_Amber", (1.0, 0.75, 0.25, 1.0), emit=3.2)
    m_led_green = mat("Mat_LED_Green", (0.2, 1.0, 0.3, 1.0), emit=4.0)
    m_led_red = mat("Mat_LED_Red", (1.0, 0.15, 0.1, 1.0), emit=4.0)
    m_screen_fft = mat("Mat_FFTScreen", (0.05, 0.15, 0.22, 1.0), emit=2.8)

    cube(f"{name}_Tabletop", (0, 0, dh - 0.02), (dw, dd, 0.04), m_wood, parent=root, coll=coll)
    lx = dw / 2.0 - 0.08
    ly = dd / 2.0 - 0.08
    leg_h = dh - 0.04
    for idx, (sign_x, sign_y) in enumerate([(-1, -1), (1, -1), (-1, 1), (1, 1)]):
        cylinder(f"{name}_Leg_{idx+1}", (sign_x * lx, sign_y * ly, leg_h / 2.0), 0.025, leg_h, m_steel, parent=root, coll=coll)
    cube(f"{name}_Crossbar", (0, 0, 0.15), (dw - 0.16, 0.03, 0.03), m_steel, parent=root, coll=coll)

    rack_w, rack_d, rack_h = 0.50, 0.32, 0.52
    rx = -dw / 2.0 + rack_w / 2.0 + 0.04
    ry = dd / 2.0 - rack_d / 2.0 - 0.04
    rz = dh + rack_h / 2.0
    cube(f"{name}_Rack_Frame", (rx, ry, rz), (rack_w, rack_d, rack_h), m_chassis, parent=root, coll=coll)

    for u in range(3):
        my = ry - rack_d / 2.0 - 0.005
        mz = dh + 0.08 + u * 0.14
        cube(f"{name}_RackModule_{u+1}", (rx, my, mz), (rack_w - 0.03, 0.015, 0.12), m_steel, parent=root, coll=coll)
        if u < 2:
            cube(f"{name}_VU_L_{u+1}", (rx - 0.12, my - 0.006, mz), (0.07, 0.005, 0.045), m_vu_amber, parent=root, coll=coll)
            cube(f"{name}_VU_R_{u+1}", (rx + 0.12, my - 0.006, mz), (0.07, 0.005, 0.045), m_vu_amber, parent=root, coll=coll)
        cube(f"{name}_LED_Run_{u+1}", (rx - 0.18, my - 0.006, mz), (0.015, 0.005, 0.015), m_led_green, parent=root, coll=coll)
        cube(f"{name}_LED_Mute_{u+1}", (rx - 0.14, my - 0.006, mz), (0.015, 0.005, 0.015), m_led_red, parent=root, coll=coll)

    mx = 0.08
    my = 0.12
    mz = dh + 0.28
    assets_dir = get_assets_dir()
    mon_path = os.path.join(assets_dir, "desktop_monitor.glb")
    if os.path.exists(mon_path):
        mon_obj = import_glb_asset("desktop_monitor.glb", f"{name}_Monitor", (mx, my, dh), scale=0.9, collection_name=coll.name if coll else "04_Furniture", parent=root)
        for o in mon_obj.children_recursive:
            if o.type == 'MESH':
                for idx, slot_mat in enumerate(o.data.materials):
                    if slot_mat and "screen" in slot_mat.name.lower():
                        o.data.materials[idx] = m_screen_fft
    else:
        cube(f"{name}_Monitor_Stand", (mx, my, dh + 0.10), (0.22, 0.16, 0.20), m_chassis, parent=root, coll=coll)
        cube(f"{name}_Monitor_Bezel", (mx, my - 0.04, mz), (0.58, 0.04, 0.36), m_chassis, parent=root, coll=coll)
        cube(f"{name}_Monitor_Display", (mx, my - 0.062, mz), (0.54, 0.005, 0.32), m_screen_fft, parent=root, coll=coll)

    cw, cd, ch = 0.44, 0.26, 0.06
    cx = 0.06
    cy = -0.16
    cz = dh + ch / 2.0
    cube(f"{name}_Console_Base", (cx, cy, cz), (cw, cd, ch), m_steel, parent=root, coll=coll, rotation=(math.radians(10.0), 0, 0))
    cube(f"{name}_Mute_Switch", (cx + 0.14, cy - 0.06, cz + 0.04), (0.035, 0.035, 0.02), m_led_red, parent=root, coll=coll)

    lx_lamp = -dw / 2.0 + 0.18
    ly_lamp = dd / 2.0 - 0.10
    lz_lamp = dh
    lamp_path = os.path.join(assets_dir, "black_desk_lamp.glb")
    if os.path.exists(lamp_path):
        import_glb_asset("black_desk_lamp.glb", f"{name}_Lamp", (lx_lamp, ly_lamp, dh), rotation_z=135.0, scale=0.9, collection_name=coll.name if coll else "04_Furniture", parent=root)
    else:
        cylinder(f"{name}_Lamp_Base", (lx_lamp, ly_lamp, lz_lamp + 0.015), 0.08, 0.03, m_chassis, parent=root, coll=coll)
        cylinder(f"{name}_Lamp_Arm1", (lx_lamp + 0.05, ly_lamp - 0.05, lz_lamp + 0.18), 0.012, 0.30, m_steel, parent=root, coll=coll)
        cylinder(f"{name}_Lamp_Shade", (lx_lamp + 0.12, ly_lamp - 0.14, lz_lamp + 0.35), 0.065, 0.12, m_chassis, parent=root, coll=coll, rotation=(math.radians(35.0), 0, 0))

    add_light(
        name=f"{name}_Desk_TaskLight",
        type='SPOT',
        location=(desk_loc[0] + lx_lamp + 0.14, desk_loc[1] + ly_lamp - 0.16, desk_loc[2] + dh + 0.32),
        energy=65.0,
        color=(1.0, 0.85, 0.62),
        spot_size=math.radians(55.0),
        spot_blend=0.4,
        coll=coll
    )

    hp_path = os.path.join(assets_dir, "headphones.glb")
    if os.path.exists(hp_path):
        import_glb_asset("headphones.glb", f"{name}_Headphones", (cx - 0.14, cy - 0.08, dh + 0.098), rotation_z=-15.0, scale=1.0, collection_name=coll.name if coll else "04_Furniture", parent=root)

    add_cable_run_bundle(f"{name}_Cables", (rx, ry - 0.10, dh), (rx - 0.15, ry, 0.02), slack=0.08, count=3, coll=coll)
    return root



def add_server_rack_bank(name, loc, num_bays=2, rotation_z=0.0, coll=None):
    """Creates a 19-inch industrial data/server rack cabinet bank with status LED arrays and conduit."""
    root = add_empty(f"{name}_Anchor", loc, coll=coll)
    root.rotation_euler = (0, 0, math.radians(rotation_z))
    root["entity_kind"] = "floor_standing"

    m_frame = mat("Mat_ServerRackFrame", (0.08, 0.08, 0.09, 1.0), rough=0.35, metal=0.85)
    m_mesh = mat("Mat_ServerPerforated", (0.04, 0.04, 0.05, 1.0), rough=0.7, metal=0.6)
    m_led_blue = mat("Mat_ServerLED_Blue", (0.1, 0.4, 1.0, 1.0), emit=3.5)
    m_led_green = mat("Mat_ServerLED_Green", (0.1, 1.0, 0.2, 1.0), emit=3.5)
    m_led_amber = mat("Mat_ServerLED_Amber", (1.0, 0.7, 0.1, 1.0), emit=3.5)

    bay_w = 0.65
    bay_d = 0.90
    bay_h = 2.10
    total_w = bay_w * num_bays

    for b in range(num_bays):
        bx = -total_w / 2.0 + bay_w / 2.0 + b * bay_w
        cube(f"{name}_Bay_{b+1}_Cabinet", (bx, 0, bay_h / 2.0), (bay_w - 0.02, bay_d, bay_h), m_frame, parent=root, coll=coll)
        cube(f"{name}_Bay_{b+1}_Door", (bx, -bay_d / 2.0 - 0.005, bay_h / 2.0), (bay_w - 0.06, 0.015, bay_h - 0.08), m_mesh, parent=root, coll=coll)
        for u in range(8):
            uz = 0.40 + u * 0.20
            c_mat = m_led_blue if u % 3 == 0 else (m_led_green if u % 3 == 1 else m_led_amber)
            cube(f"{name}_Bay_{b+1}_LED_{u+1}", (bx + 0.22, -bay_d / 2.0 - 0.015, uz), (0.015, 0.006, 0.012), c_mat, parent=root, coll=coll)

    pipe_len = 0.90
    cylinder(f"{name}_TopConduit", (0, 0, bay_h + pipe_len / 2.0), 0.035, pipe_len, m_frame, parent=root, coll=coll)
    return root



def add_cable_run_bundle(name, start_loc, end_loc, slack=0.04, count=4, coll=None):
    """Creates a cluster of multiple technical / coaxial cables running between two points."""
    root = add_empty(f"{name}_Anchor", start_loc, coll=coll)
    m_cable_black = mat("Mat_CableBlack", (0.05, 0.05, 0.06, 1.0), rough=0.6)
    m_cable_grey = mat("Mat_CableGrey", (0.25, 0.25, 0.27, 1.0), rough=0.5)

    sx, sy, sz = start_loc
    ex, ey, ez = end_loc

    for i in range(count):
        ox = (i % 2 - 0.5) * 0.018
        oy = ((i // 2) - 0.5) * 0.018
        c_mat = m_cable_black if i % 2 == 0 else m_cable_grey
        add_cable(
            f"{name}_Strand_{i+1}",
            (sx + ox, sy + oy, sz),
            (ex + ox, ey + oy, ez),
            sag=slack + (i * 0.01),
            radius=0.005,
            coll=coll
        )
    return root



def add_snaking_floor_bundle(name, waypoints, count=4, radius=0.010, coll=None):
    """Creates a multi-strand industrial umbilical cable trunk snaking across the floor along 3D waypoints."""
    root = add_empty(f"{name}_Anchor", (0, 0, 0), coll=coll)
    m_cable_black = mat("Mat_TrunkCableBlack", (0.05, 0.05, 0.06, 1.0), rough=0.7)
    m_cable_grey = mat("Mat_TrunkCableDarkGrey", (0.12, 0.12, 0.14, 1.0), rough=0.6)
    m_strap = mat("Mat_CableTieStrap", (0.02, 0.02, 0.02, 1.0), rough=0.4)

    target_coll = coll or bpy.context.scene.collection

    for i in range(count):
        angle = (2.0 * math.pi / count) * i
        ox = math.cos(angle) * (radius * 0.55)
        oy = math.sin(angle) * (radius * 0.55)

        strand_name = f"{name}_Strand_{i+1}"
        curve_data = bpy.data.curves.new(strand_name, type='CURVE')
        curve_data.dimensions = '3D'
        curve_data.bevel_depth = radius * 0.45
        curve_data.bevel_resolution = 4

        spline = curve_data.splines.new('BEZIER')
        spline.bezier_points.add(len(waypoints) - 1)

        for p_idx, pt in enumerate(waypoints):
            bp = spline.bezier_points[p_idx]
            bp.co = (pt[0] + ox, pt[1] + oy, pt[2])
            bp.handle_left_type = 'AUTO'
            bp.handle_right_type = 'AUTO'

        curve_obj = bpy.data.objects.new(strand_name, curve_data)
        curve_obj.parent = root
        c_mat = m_cable_black if i % 2 == 0 else m_cable_grey
        curve_obj.data.materials.append(c_mat)
        link_to_coll(curve_obj, target_coll)

    # Add cable tie straps at floor waypoints
    for s_idx, pt in enumerate(waypoints[2:-1]):
        cube(
            f"{name}_Strap_{s_idx+1}",
            (pt[0], pt[1], pt[2] + radius * 0.4),
            (radius * 2.5, radius * 2.5, radius * 1.2),
            m_strap,
            parent=root,
            coll=target_coll
        )

    return root



def add_surveillance_corkboard(name, wall_loc, normal=(0, 1, 0), size=(1.20, 0.80), coll=None):
    """Creates an investigative surveillance corkboard with pinned photos/evidence.

    Catalog-first: imports 'evidence_board.glb' (pre-dressed with photos/notes) or 'corkboard.glb'.
    Falls back to procedural cork surface, pinned photos, and connecting yarn cables if assets are missing.
    """
    if coll is None:
        coll = bpy.data.collections.get("04_Furniture") or bpy.context.collection

    yaw = _wall_normal_yaw(normal)
    root = add_empty(name, wall_loc, coll=coll)
    root.rotation_euler = (0, 0, yaw)
    root["entity_kind"] = "wall_mounted"
    root["wall_category"] = "board"
    root["support_object"] = WallRegistry.resolve_wall_name(normal)

    assets_dir = get_assets_dir()
    ev_path = os.path.join(assets_dir, "evidence_board.glb") if assets_dir else None
    cork_path = os.path.join(assets_dir, "corkboard.glb") if assets_dir else None

    w, h = size[0], size[1]
    wall_name = WallRegistry.resolve_wall_name(normal)
    if wall_name in ("East", "West"):
        span = (wall_loc[1] - w / 2.0, wall_loc[1] + w / 2.0)
    else:
        span = (wall_loc[0] - w / 2.0, wall_loc[0] + w / 2.0)
    z_span = (wall_loc[2] - h / 2.0, wall_loc[2] + h / 2.0)
    wall_registry.register(wall_name, name, span, z_span, category="board")

    if ev_path and os.path.exists(ev_path):
        # Native evidence_board.glb bounds: W=1.892m, D=0.059m, H=1.133m
        # Pinboard face faces -Y in asset space; rotation_z=180.0 turns -Y to +Y (into room).
        scale_x = w / 1.892
        scale_z = h / 1.133
        scale_y = 1.0
        import_glb_asset(
            filename="evidence_board.glb",
            name=f"{name}_Model",
            local_loc=(0.0, 0.002, 0.0),
            rotation_z=180.0,
            scale=(scale_x, scale_y, scale_z),
            collection_name=coll.name if hasattr(coll, "name") else "04_Furniture",
            parent=root
        )
        return root


    if cork_path and os.path.exists(cork_path):
        # Native corkboard.glb bounds: W=3.215m, D=0.056m, H=2.117m
        # Cork face faces -Y in asset space; rotation_z=180.0 turns -Y to +Y (into room).
        scale_x = w / 3.215
        scale_z = h / 2.117
        scale_y = 1.0
        import_glb_asset(
            filename="corkboard.glb",
            name=f"{name}_Model",
            local_loc=(0.0, 0.002, 0.0),
            rotation_z=180.0,
            scale=(scale_x, scale_y, scale_z),
            collection_name=coll.name if hasattr(coll, "name") else "04_Furniture",
            parent=root
        )
        # Add connecting yarn and pinned notes on top of the plain corkboard
        m_photo = mat("Mat_SurveillancePhoto", (0.90, 0.90, 0.88, 1.0), rough=0.3)
        coords = [
            (-w * 0.30, 0.060, h * 0.20, 0.14, 0.18),
            (0.0, 0.060, h * 0.22, 0.18, 0.14),
            (w * 0.28, 0.060, h * 0.18, 0.15, 0.15),
            (-w * 0.25, 0.060, -h * 0.20, 0.16, 0.14),
            (w * 0.20, 0.060, -h * 0.18, 0.15, 0.20),
        ]
        for idx, (px, py, pz, pw, ph) in enumerate(coords):
            cube(f"{name}_Doc_{idx+1}", (px, py, pz), (pw, 0.003, ph), m_photo, parent=root, coll=coll)
            perturb_rotation(f"{name}_Doc_{idx+1}", max_yaw_deg=5.0)

        add_cable(f"{name}_Yarn_1", (-w * 0.30, 0.062, h * 0.20), (0.0, 0.062, h * 0.22), sag=0.015, radius=0.0015, coll=coll)
        add_cable(f"{name}_Yarn_2", (0.0, 0.062, h * 0.22), (-w * 0.25, 0.062, -h * 0.20), sag=0.02, radius=0.0015, coll=coll)
        add_cable(f"{name}_Yarn_3", (0.0, 0.062, h * 0.22), (w * 0.20, 0.062, -h * 0.18), sag=0.02, radius=0.0015, coll=coll)
        return root


    # Procedural Fallback
    m_frame = mat("Mat_CorkFrame", (0.28, 0.18, 0.10, 1.0), rough=0.55)
    m_cork = mat("Mat_CorkSurface", (0.62, 0.48, 0.32, 1.0), rough=0.90)
    m_photo = mat("Mat_SurveillancePhoto", (0.90, 0.90, 0.88, 1.0), rough=0.3)

    cube(f"{name}_Frame", (0, 0.015, 0), (w, 0.03, h), m_frame, parent=root, coll=coll)
    cube(f"{name}_Cork", (0, 0.025, 0), (w - 0.06, 0.01, h - 0.06), m_cork, parent=root, coll=coll)

    coords = [
        (-w * 0.30, 0.035, h * 0.20, 0.14, 0.18),
        (0.0, 0.035, h * 0.22, 0.18, 0.14),
        (w * 0.28, 0.035, h * 0.18, 0.15, 0.15),
        (-w * 0.25, 0.035, -h * 0.20, 0.16, 0.14),
        (w * 0.20, 0.035, -h * 0.18, 0.15, 0.20),
    ]
    for idx, (px, py, pz, pw, ph) in enumerate(coords):
        cube(f"{name}_Doc_{idx+1}", (px, py, pz), (pw, 0.003, ph), m_photo, parent=root, coll=coll)
        perturb_rotation(f"{name}_Doc_{idx+1}", max_yaw_deg=5.0)

    add_cable(f"{name}_Yarn_1", (-w * 0.30, 0.038, h * 0.20), (0.0, 0.038, h * 0.22), sag=0.015, radius=0.0015, coll=coll)
    add_cable(f"{name}_Yarn_2", (0.0, 0.038, h * 0.22), (-w * 0.25, 0.038, -h * 0.20), sag=0.02, radius=0.0015, coll=coll)
    add_cable(f"{name}_Yarn_3", (0.0, 0.038, h * 0.22), (w * 0.20, 0.038, -h * 0.18), sag=0.02, radius=0.0015, coll=coll)
    return root



def add_wall_clock(name, wall_loc, normal=(0, 1, 0), scale=1.0, coll=None):
    """Creates a wall-mounted analog clock.
    
    Catalog-first: imports 'black_clock.glb' (scale 1.0, diameter ~0.28m).
    Rotates by 180 degrees around Z so the clock face and hands face into the room.
    Falls back to procedural dial and hands if asset is missing.
    Mounted flush against the wall face at wall_loc with clock face pointing into the room.
    Standard placement: 1.80m to 2.10m above the floor along perimeter walls.
    """
    if coll is None:
        coll = bpy.data.collections.get("04_Furniture") or bpy.context.collection

    yaw = _wall_normal_yaw(normal)
    root = add_empty(name, wall_loc, coll)
    root.rotation_euler = (0, 0, yaw)

    clock_diam = 0.28 * scale
    wall_name = WallRegistry.resolve_wall_name(normal)
    root["entity_kind"] = "wall_mounted"
    root["wall_category"] = "clock"
    root["support_object"] = wall_name
    if wall_name in ("East", "West"):
        span = (wall_loc[1] - clock_diam / 2.0, wall_loc[1] + clock_diam / 2.0)
    else:
        span = (wall_loc[0] - clock_diam / 2.0, wall_loc[0] + clock_diam / 2.0)
    z_span = (wall_loc[2] - clock_diam / 2.0, wall_loc[2] + clock_diam / 2.0)
    wall_registry.register(wall_name, name, span, z_span, category="clock")

    assets_dir = get_assets_dir()
    glb_path = os.path.join(assets_dir, "black_clock.glb") if assets_dir else None

    if glb_path and os.path.exists(glb_path):
        import_glb_asset(
            filename="black_clock.glb",
            name=f"{name}_Model",
            local_loc=(0.0, 0.002, 0.0),
            rotation_z=180.0,
            scale=scale,
            collection_name=coll.name if hasattr(coll, "name") else "04_Furniture",
            parent=root
        )
        return root


    # Procedural Fallback
    m_case = mat("ClockCaseMat", (0.08, 0.08, 0.09, 1.0), rough=0.4)
    m_dial = mat("ClockDialMat", (0.95, 0.94, 0.91, 1.0), rough=0.3)
    m_hands = mat("ClockHandsMat", (0.05, 0.05, 0.05, 1.0), rough=0.2)

    # Rim case (outer cylinder)
    case = cylinder(f"{name}_Case", (0, 0.015, 0), 0.14, 0.03, m_case, parent=root, coll=coll)
    case.rotation_euler = (math.radians(90), 0, 0)
    # Dial face
    dial = cylinder(f"{name}_Dial", (0, 0.028, 0), 0.125, 0.005, m_dial, parent=root, coll=coll)
    dial.rotation_euler = (math.radians(90), 0, 0)
    # Hour & minute hands
    cube(f"{name}_HourHand", (0.02, 0.032, 0.02), (0.04, 0.003, 0.008), m_hands, parent=root, coll=coll, rotation=(0, math.radians(-30), 0))
    cube(f"{name}_MinuteHand", (-0.01, 0.032, 0.04), (0.008, 0.003, 0.07), m_hands, parent=root, coll=coll, rotation=(0, math.radians(15), 0))

    return root



def add_wall_mirror(name, wall_loc, normal=(0, 1, 0), diameter=0.70, depth_scale=0.25, frame_mat=None, coll=None):
    """Creates a wall-mounted beveled mirror facing into the room along ``normal``.

    Catalog-first: imports ``mirror.glb`` (native ~1.60m diameter) scaled uniformly
    in X/Z to ``diameter``, rotated 180 deg inside the ``_wall_normal_yaw`` root
    so the reflective face points into the room along ``normal`` (never backward
    showing the wood backing), ensures metallic mirror shading, and optionally
    replaces the wood rim material with ``frame_mat`` (e.g., brass).
    """
    if coll is None:
        coll = bpy.data.collections.get("04_Furniture") or bpy.context.collection

    yaw = _wall_normal_yaw(normal)
    root = add_empty(name, wall_loc, coll)
    root.rotation_euler = (0, 0, yaw)

    wall_name = WallRegistry.resolve_wall_name(normal)
    root["entity_kind"] = "wall_mounted"
    root["wall_category"] = "mirror"
    root["support_object"] = wall_name
    if wall_name in ("East", "West"):
        span = (wall_loc[1] - diameter / 2.0, wall_loc[1] + diameter / 2.0)
    else:
        span = (wall_loc[0] - diameter / 2.0, wall_loc[0] + diameter / 2.0)
    z_span = (wall_loc[2] - diameter / 2.0, wall_loc[2] + diameter / 2.0)
    wall_registry.register(wall_name, name, span, z_span, category="mirror")

    assets_dir = get_assets_dir()
    glb_path = os.path.join(assets_dir, "mirror.glb") if assets_dir else None

    if glb_path and os.path.exists(glb_path):
        xy_scale = float(diameter) / 1.60
        m_obj = import_glb_asset(
            filename="mirror.glb",
            name=f"{name}_Model",
            local_loc=(0.0, 0.0, 0.0),
            rotation_z=180.0,
            scale=(xy_scale, float(depth_scale), xy_scale),
            collection_name=coll.name if hasattr(coll, "name") else "04_Furniture",
            parent=root,
            entity_kind="wall_mounted",
        )
        for ch in ([m_obj] + list(getattr(m_obj, "children_recursive", []))):
            if getattr(ch, "type", None) != "MESH" or not getattr(ch, "data", None):
                continue
            for slot in (getattr(ch, "material_slots", None) or ()):
                m_slot = getattr(slot, "material", None)
                if m_slot is None:
                    continue
                if m_slot.name.startswith("Mirror"):
                    m_slot.use_nodes = True
                    nt = getattr(m_slot, "node_tree", None)
                    if nt:
                        for nd in nt.nodes:
                            if getattr(nd, "type", None) == "BSDF_PRINCIPLED":
                                for inp_name in ("Base Color", "Metallic", "Roughness"):
                                    inp = nd.inputs.get(inp_name)
                                    if inp is not None and getattr(inp, "is_linked", False):
                                        for lnk in list(inp.links):
                                            nt.links.remove(lnk)
                                nd.inputs["Base Color"].default_value = (0.92, 0.94, 0.95, 1.0)
                                nd.inputs["Metallic"].default_value = 1.0
                                nd.inputs["Roughness"].default_value = 0.02
                elif frame_mat is not None and m_slot.name.startswith("Wood"):
                    slot.material = frame_mat
        return root


    # Procedural Fallback
    rim_mat = frame_mat if frame_mat is not None else mat("MirrorFrameMat", (0.28, 0.21, 0.12, 1.0), rough=0.35, metal=0.7)
    glass_mirror_mat = mat("MirrorGlassMat", (0.92, 0.94, 0.95, 1.0), rough=0.02, metal=1.0)
    radius = float(diameter) / 2.0
    rim = cylinder(f"{name}_Frame", (0.0, 0.012, 0.0), radius, 0.024, rim_mat, parent=root, coll=coll)
    rim.rotation_euler = (math.radians(90), 0, 0)
    disc = cylinder(f"{name}_Glass", (0.0, 0.024, 0.0), radius * 0.92, 0.006, glass_mirror_mat, parent=root, coll=coll)
    disc.rotation_euler = (math.radians(90), 0, 0)
    return root



def validate_interactive_prop_facing(auto_correct=True):
    """Audits orientation of directional interactive equipment (monitors, screens,
    audio consoles, telephones, speakerphones, keyboards, laptops, clipboards)
    to ensure they are facing the operator / chair rather than pointing away.
    
    If auto_correct=True, automatically rotates any misoriented equipment to face
    the primary operator chair or action zone.
    
    Returns:
        list[str]: Validation warnings describing any detected or corrected orientation issues.
    """
    bpy.context.view_layer.update()
    
    interactive_kw = [
        'monitor', 'screen', 'display', 'mixer', 'console', 'phone', 'speakerphone',
        'keyboard', 'laptop', 'register', 'terminal', 'clipboard'
    ]
    ignore_kw = [
        'floor', 'ceiling', 'wall', 'door', 'window', 'win_', 'camera', 'marker', 'zone',
        'proxy', 'backdrop', 'sky', 'switch', 'outlet', 'vent', 'plaque', 'cable',
        'server_rack', 'waste_basket', 'trash'
    ]
    
    # 1. Collect candidate interactive equipment roots
    collection_exclude = ['03_lighting', '06_markers', '05_camera', 'prototype']
    props = []
    seen_props = set()
    for obj in bpy.data.objects:
        if obj.type == 'LIGHT':
            continue
        if any(any(ign in c.name.lower() for ign in collection_exclude) or c.name.startswith('_') for c in obj.users_collection):
            continue
        nl = obj.name.lower()
        if any(ign in nl for ign in ignore_kw):
            continue
            
        root = obj
        while root.parent:
            root = root.parent
        if root.type == 'LIGHT' or root.get("is_hero_prop") or root.get("is_action_zone"):
            continue
        if root.get("is_dynamic_prop") or str(root.get("entity_kind", "")).lower() in (
            "hero_prop", "dynamic_prop", "wall_mounted", "ceiling_mounted"
        ):
            continue
        if any(ign in root.name.lower() for ign in ignore_kw):
            continue
        if root.name in seen_props:
            continue
            
        # Ensure root actually has mesh geometry (not an empty or utility anchor)
        has_mesh = root.type == 'MESH' or any(c.type == 'MESH' for c in root.children_recursive)
        if not has_mesh:
            continue
            
        asset_file = str(root.get("asset_file", "")).lower()
        
        def _matches_interactive(text):
            t = text.lower()
            if any(ign in t for ign in ('headphone', 'headset', 'microphone', 'mic_', 'earphone')):
                return False
            if any(kw in t for kw in ('monitor', 'screen', 'display', 'mixer', 'console', 'keyboard', 'laptop', 'register', 'terminal', 'clipboard', 'telephone', 'speakerphone')):
                return True
            if 'phone' in t and not any(ign in t for ign in ('headphone', 'headset', 'microphone', 'mic')):
                return True
            return False
            
        is_interactive = _matches_interactive(root.name) or _matches_interactive(asset_file)
        if not is_interactive:
            for child in root.children:
                if _matches_interactive(child.name):
                    is_interactive = True
                    break
                    
        if is_interactive:
            seen_props.add(root.name)
            loc = root.matrix_world.to_translation()
            if loc.z > 0.40:
                props.append(root)
                
    if not props:
        return []
        
    # 2. Collect candidate chairs and action zones
    chair_priority_kw = ['captain', 'swivel', 'task', 'office_chair', 'executive', 'lead', 'operator', 'host', 'judge', 'desk_chair']
    generic_chair_kw = ['chair', 'armchair', 'stool', 'seat', 'bench']
    chair_exclude = ('desk', 'table', 'shelf', 'light', 'lamp', 'baffle', 'rack', 'wall', 'sill', 'cabinet', 'monitor', 'console', 'bounce', 'phone', 'speakerphone', 'mug', 'cup')
    
    operator_chairs = []
    general_chairs = []
    seen_chairs = set()
    
    for obj in bpy.data.objects:
        if any('prototype' in c.name.lower() or c.name.startswith('_') for c in obj.users_collection):
            continue
        nl = obj.name.lower()
        if any(ign in nl for ign in ignore_kw):
            continue
            
        root = obj
        while root.parent:
            root = root.parent
        if root.name in seen_chairs:
            continue
            
        root_nl = root.name.lower()
        if any(ex in root_nl for ex in chair_exclude):
            continue
            
        is_chair_name = any(kw in root_nl for kw in generic_chair_kw)
        is_seated_zone = root.get("is_action_zone", False) or root_nl.startswith("zone_") or "zone" in root_nl
        is_seated_zone = is_seated_zone and ("seated" in root_nl or "desk" in root_nl or str(root.get("posture", "")).lower() == "seated")
        
        if not (is_chair_name or is_seated_zone):
            continue
            
        is_op_chair = is_chair_name and any(kw in root_nl for kw in chair_priority_kw)
        seen_chairs.add(root.name)
        if is_op_chair:
            operator_chairs.append(root)
        else:
            general_chairs.append(root)
            
    warnings = []
    
    # 3. Check orientation for each interactive equipment
    for prop in props:
        p_loc = prop.matrix_world.to_translation()
        
        best_target = None
        min_dist = float('inf')
        
        if operator_chairs:
            for c in operator_chairs:
                c_loc = c.matrix_world.to_translation()
                dist = math.hypot(c_loc.x - p_loc.x, c_loc.y - p_loc.y)
                if dist <= 2.2 and dist < min_dist:
                    min_dist = dist
                    best_target = c
                    
        if best_target is None and general_chairs:
            for c in general_chairs:
                c_loc = c.matrix_world.to_translation()
                dist = math.hypot(c_loc.x - p_loc.x, c_loc.y - p_loc.y)
                if dist <= 1.8 and dist < min_dist:
                    min_dist = dist
                    best_target = c
                    
        if not best_target:
            continue
            
        t_loc = best_target.matrix_world.to_translation()
        dx = t_loc.x - p_loc.x
        dy = t_loc.y - p_loc.y
        dist = math.hypot(dx, dy)
        if dist < 0.05:
            continue
            
        dir_x = dx / dist
        dir_y = dy / dist
        
        try:
            front_3d = prop.matrix_world.to_3x3() @ mathutils.Vector((0.0, -1.0, 0.0))
            front_2d = mathutils.Vector((front_3d.x, front_3d.y)).normalized()
            front_x, front_y = front_2d.x, front_2d.y
        except Exception:
            theta = prop.rotation_euler.z
            front_x = math.sin(theta)
            front_y = -math.cos(theta)
            
        dot = front_x * dir_x + front_y * dir_y
        
        if dot < -0.1:
            curr_deg = round(math.degrees(prop.rotation_euler.z), 1)
            msg = (
                f"PROP_ORIENTATION_WARNING: Interactive equipment '{prop.name}' (yaw {curr_deg} deg) "
                f"is facing away from operator chair '{best_target.name}' (dot product {dot:.2f} < 0)! "
                f"Expected facing toward ({t_loc.x:.2f}, {t_loc.y:.2f})."
            )
            if auto_correct:
                orient_to_face(prop, best_target)
                new_deg = round(math.degrees(prop.rotation_euler.z), 1)
                msg += f" [AUTO-CORRECTED to yaw {new_deg} deg]"
            warnings.append(msg)
            print(msg)
            
    return warnings


def _find_command_position_door_loc(objects):
    """Selects the primary room entrance door location, ignoring backdrops, windows, and sub-parts."""
    excluded_tokens = (
        "switch", "outlet", "vent", "handle", "backdrop", "window", "win_",
        "camera", "cam_", "light", "zone", "marker", "jamb", "frame", "trim",
        "mullion", "glass", "sill", "header",
    )
    secondary_door_tokens = (
        "private", "closet", "bath", "restroom", "balcony", "terrace",
        "patio", "service", "storage",
    )
    priority_1 = None
    priority_2 = None
    priority_3 = None
    fallback = None

    for obj in objects:
        if getattr(obj, "type", "") in ("CAMERA", "LIGHT"):
            continue
        obj_nl = str(getattr(obj, "name", "")).lower()
        if any(ign in obj_nl for ign in excluded_tokens):
            continue
        try:
            d_trans = obj.matrix_world.to_translation()
            if math.hypot(float(d_trans.x), float(d_trans.y), float(d_trans.z)) < 1e-4:
                continue
        except Exception:
            continue

        if "door" in obj_nl:
            if any(tok in obj_nl for tok in ("entrance", "entry", "main_door", "front_door")):
                if priority_1 is None:
                    priority_1 = d_trans
            elif obj_nl.startswith("door_") and not any(tok in obj_nl for tok in secondary_door_tokens):
                if priority_2 is None:
                    priority_2 = d_trans
            elif priority_3 is None:
                priority_3 = d_trans
        elif any(k in obj_nl for k in ("threshold", "entrance", "door_zone")):
            if fallback is None:
                fallback = d_trans

    return priority_1 or priority_2 or priority_3 or fallback


def validate_desk_chair_facing(auto_correct=True):
    """Audits orientation and ergonomics between desks/workstations and their operator chairs.
    
    Checks:
    1. Desk operator face (drawers, kneehole) points towards the primary operator chair.
       If facing away (modesty panel facing chair), issues a warning and optionally rotates desk to face chair.
    2. Operator chair faces towards the desk (rather than facing away from the workstation).
    3. Visitor chairs are positioned on the visitor/modesty side of the desk rather than inside the kneehole.
    
    Returns:
        list[str]: Validation warnings for any detected or corrected ergonomics issues.
    """
    try:
        bpy.context.view_layer.update()
    except Exception:
        pass

    collection_exclude = ['03_lighting', '06_markers', '05_camera', '08_dynamic_props', 'prototype']
    desk_ignore = [
        'lamp', 'phone', 'speakerphone', 'fan', 'mat', 'blotter', 'organizer', 'tray', 'cable',
        'clock', 'computer', 'monitor', 'zone', 'marker', 'anchor_zone', 'cup', 'mug',
        'baffle', 'rack', 'wall', 'door', 'window', 'floor', 'ceiling', 'radiator', 'curtain',
        'audio', 'mixer', 'console', 'clipboard', 'folder', 'file', 'paper', 'binder',
        'bundle', 'umbilical', 'trunk', 'conduit', 'pad', 'pen', 'briefcase', 'document', 'book',
        'bin', 'trash', 'waste', 'wastebasket', 'basket',
        'stapler', 'keyboard', 'mouse', 'notepad', 'notebook', 'pencil', 'calculator',
        'calendar', 'tape', 'scissors', 'frame', 'photo', 'nameplate',
        'chair', 'armchair', 'stool', 'sofa', 'couch', 'bench', 'seat'
    ]
    chair_exclude = (
        'desk', 'table', 'shelf', 'light', 'lamp', 'baffle', 'rack', 'wall', 'sill',
        'cabinet', 'monitor', 'console', 'bounce', 'phone', 'speakerphone', 'mug', 'cup',
        'radiator', 'zone', 'marker', 'zonefill', 'anchor'
    )
    
    chair_priority_kw = ['captain', 'swivel', 'task', 'office_chair', 'executive', 'lead', 'operator', 'host', 'judge', 'desk_chair']
    chair_visitor_kw = ['visitor', 'guest', 'client', 'side_chair']
    generic_chair_kw = ['chair', 'armchair', 'stool', 'seat', 'bench']

    # 1. Collect candidate desk roots
    desks = []
    seen_desks = set()
    for obj in bpy.data.objects:
        if obj.type == 'LIGHT':
            continue
        if any(any(ign in c.name.lower() for ign in collection_exclude) or c.name.startswith('_') for c in obj.users_collection):
            continue
            
        root = obj
        while root.parent:
            root = root.parent
        if root.type == 'LIGHT' or root.get("is_hero_prop") or root.get("is_action_zone"):
            continue
        if root.get("is_dynamic_prop") or str(root.get("entity_kind", "")).lower() in (
            "hero_prop", "dynamic_prop", "wall_mounted", "ceiling_mounted"
        ):
            continue
        if root.name in seen_desks:
            continue
            
        has_mesh = root.type == 'MESH' or any(c.type == 'MESH' for c in root.children_recursive)
        if not has_mesh:
            continue
            
        r_name = root.name.lower()
        asset_file = str(root.get("asset_file", "")).lower()
        if any(ign in r_name or ign in asset_file for ign in desk_ignore):
            continue
        if any(
            kw in r_name for kw in ("dining", "supper", "banquet", "conference", "coffee_table", "side_table")
        ) and not any(kw in r_name for kw in ("desk", "workstation")):
            continue
            
        if root.get("is_desk", False) or str(root.get("furniture_type", "")).lower() in ("desk", "workstation"):
            is_desk = True
        elif any(kw in r_name for kw in ('desk', 'workstation')):
            is_desk = True
        else:
            is_desk = False
            
        if is_desk:
            seen_desks.add(root.name)
            desks.append(root)

    if not desks:
        return []

    # 2. Collect candidate chairs
    operator_chairs = []
    visitor_chairs = []
    general_chairs = []
    seen_chairs = set()

    for obj in bpy.data.objects:
        if obj.type in ('LIGHT', 'CAMERA'):
            continue
        if any(any(ign in c.name.lower() for ign in collection_exclude) or c.name.startswith('_') for c in obj.users_collection):
            continue
        root = obj
        while root.parent:
            root = root.parent
        if root.type in ('LIGHT', 'CAMERA') or root.get("is_hero_prop") or root.get("is_action_zone"):
            continue
        if root.name in seen_chairs or root.name in seen_desks:
            continue

        has_mesh = root.type == 'MESH' or any(c.type == 'MESH' for c in root.children_recursive)
        if not has_mesh:
            continue
            
        root_nl = root.name.lower()
        is_chair = any(kw in root_nl for kw in generic_chair_kw)
        if not is_chair:
            continue
        effective_exclude = tuple(ex for ex in chair_exclude if ex != 'desk')
        if any(ex in root_nl for ex in effective_exclude):
            continue
            
        seen_chairs.add(root.name)
        if any(kw in root_nl for kw in chair_visitor_kw):
            visitor_chairs.append(root)
        elif any(kw in root_nl for kw in chair_priority_kw):
            operator_chairs.append(root)
        else:
            general_chairs.append(root)

    warnings = []

    # 3. Evaluate each desk
    for desk in desks:
        d_loc = desk.matrix_world.to_translation()
        if d_loc.length < 1e-4 and (abs(desk.location.x) > 1e-4 or abs(desk.location.y) > 1e-4):
            dx_pos, dy_pos = desk.location.x, desk.location.y
        else:
            dx_pos, dy_pos = d_loc.x, d_loc.y

        # Find paired operator chair within 2.5m
        paired_chair = None
        min_dist = float('inf')

        for c in operator_chairs:
            c_loc = c.matrix_world.to_translation()
            cx = c_loc.x if c_loc.length >= 1e-4 else c.location.x
            cy = c_loc.y if c_loc.length >= 1e-4 else c.location.y
            dist = math.hypot(cx - dx_pos, cy - dy_pos)
            if dist <= 2.5 and dist < min_dist:
                min_dist = dist
                paired_chair = c

        if paired_chair is None:
            for c in general_chairs:
                c_loc = c.matrix_world.to_translation()
                cx = c_loc.x if c_loc.length >= 1e-4 else c.location.x
                cy = c_loc.y if c_loc.length >= 1e-4 else c.location.y
                dist = math.hypot(cx - dx_pos, cy - dy_pos)
                if dist <= 2.0 and dist < min_dist:
                    min_dist = dist
                    paired_chair = c

        if paired_chair is None:
            continue

        c_loc = paired_chair.matrix_world.to_translation()
        cx = c_loc.x if c_loc.length >= 1e-4 else paired_chair.location.x
        cy = c_loc.y if c_loc.length >= 1e-4 else paired_chair.location.y

        vx = cx - dx_pos
        vy = cy - dy_pos
        v_dist = math.hypot(vx, vy)
        if v_dist < 0.05:
            continue
        v_dir_x = vx / v_dist
        v_dir_y = vy / v_dist

        op_axis_str = str(desk.get("operator_face", desk.get("front_axis", "-Y"))).upper()
        if op_axis_str == "+Y":
            local_op = mathutils.Vector((0.0, 1.0, 0.0))
        elif op_axis_str == "+X":
            local_op = mathutils.Vector((1.0, 0.0, 0.0))
        elif op_axis_str == "-X":
            local_op = mathutils.Vector((-1.0, 0.0, 0.0))
        else:
            local_op = mathutils.Vector((0.0, -1.0, 0.0))

        try:
            d_front_3d = desk.matrix_world.to_3x3() @ local_op
            d_front_2d = mathutils.Vector((d_front_3d.x, d_front_3d.y)).normalized()
            d_fx, d_fy = d_front_2d.x, d_front_2d.y
        except Exception:
            theta = desk.rotation_euler.z
            d_fx = math.sin(theta)
            d_fy = -math.cos(theta)

        dot_desk = d_fx * v_dir_x + d_fy * v_dir_y

        if dot_desk < -0.1:
            curr_deg = round(math.degrees(desk.rotation_euler.z), 1)
            msg = (
                f"DESK_CHAIR_FACING_WARNING: Desk '{desk.name}' operator face (drawers/kneehole) "
                f"is facing away from operator chair '{paired_chair.name}' (dot product {dot_desk:.2f} < 0, yaw {curr_deg} deg)! "
                f"Modesty panel is facing chair instead of drawers."
            )
            if auto_correct:
                orient_to_face(desk, paired_chair, cardinal=True)
                new_deg = round(math.degrees(desk.rotation_euler.z), 1)
                msg += f" [AUTO-CORRECTED desk '{desk.name}' yaw to {new_deg} deg to face chair]"
                try:
                    d_front_3d = desk.matrix_world.to_3x3() @ local_op
                    d_front_2d = mathutils.Vector((d_front_3d.x, d_front_3d.y)).normalized()
                    d_fx, d_fy = d_front_2d.x, d_front_2d.y
                except Exception:
                    theta = desk.rotation_euler.z
                    d_fx = math.sin(theta)
                    d_fy = -math.cos(theta)
            warnings.append(msg)
            print(msg)

        # Check chair facing toward desk
        c_axis_str = str(paired_chair.get("front_axis", "-Y")).upper()
        if c_axis_str == "+Y":
            c_local = mathutils.Vector((0.0, 1.0, 0.0))
        elif c_axis_str == "+X":
            c_local = mathutils.Vector((1.0, 0.0, 0.0))
        elif c_axis_str == "-X":
            c_local = mathutils.Vector((-1.0, 0.0, 0.0))
        else:
            c_local = mathutils.Vector((0.0, -1.0, 0.0))

        try:
            c_front_3d = paired_chair.matrix_world.to_3x3() @ c_local
            c_front_2d = mathutils.Vector((c_front_3d.x, c_front_3d.y)).normalized()
            c_fx, c_fy = c_front_2d.x, c_front_2d.y
        except Exception:
            c_theta = paired_chair.rotation_euler.z
            c_fx = math.sin(c_theta)
            c_fy = -math.cos(c_theta)

        dot_chair = c_fx * (-v_dir_x) + c_fy * (-v_dir_y)
        if dot_chair < -0.1:
            curr_c_deg = round(math.degrees(paired_chair.rotation_euler.z), 1)
            c_msg = (
                f"CHAIR_FACING_WARNING: Operator chair '{paired_chair.name}' is facing away from desk '{desk.name}' "
                f"(dot product {dot_chair:.2f} < 0, yaw {curr_c_deg} deg)!"
            )
            if auto_correct:
                orient_to_face(paired_chair, desk)
                new_c_deg = round(math.degrees(paired_chair.rotation_euler.z), 1)
                c_msg += f" [AUTO-CORRECTED chair '{paired_chair.name}' yaw to {new_c_deg} deg to face desk]"
            warnings.append(c_msg)
            print(c_msg)

        # Check visitor chairs: only flag if encroaching on the operator's kneehole zone
        # Check command position relative to room entrance door
        door_ref_loc = _find_command_position_door_loc(bpy.data.objects)

        if door_ref_loc is not None:
            v_door_x = door_ref_loc.x - dx_pos
            v_door_y = door_ref_loc.y - dy_pos
            dist_door = math.hypot(v_door_x, v_door_y)
            if dist_door > 0.2:
                v_door_dir_x = v_door_x / dist_door
                v_door_dir_y = v_door_y / dist_door

                dot_chair_door = c_fx * v_door_dir_x + c_fy * v_door_dir_y
                d_name_l = desk.name.lower()
                c_name_l = paired_chair.name.lower()
                is_tech_or_console = (
                    any(
                        k in d_name_l
                        for k in (
                            'console', 'surveillance', 'monitoring', 'rack', 'tech', 'audio',
                            'listening', 'terminal', 'editing', 'dispatch', 'cockpit', 'control',
                            'vanity', 'makeup', 'dressing', 'review', 'security', 'cctv',
                            'operator', 'workstation', 'lab', 'bench', 'counter', 'island',
                        )
                    )
                    or any(
                        k in c_name_l
                        for k in ('vanity', 'stool', 'operator', 'review', 'makeup', 'lab')
                    )
                )
                dot_pos = (cx - dx_pos) * v_door_x + (cy - dy_pos) * v_door_y
                blocked_by_wall = False
                if not is_tech_or_console and dot_chair_door < -0.2 and dot_pos > 0:
                    floor_bounds = None
                    for fl_obj in bpy.data.objects:
                        if fl_obj.type == 'MESH' and (fl_obj.name == 'Floor' or fl_obj.name.endswith('_Floor')):
                            fb = get_object_xy_bounds(fl_obj)
                            if fb is not None:
                                if floor_bounds is None:
                                    floor_bounds = [fb[0], fb[1], fb[2], fb[3]]
                                else:
                                    floor_bounds[0] = min(floor_bounds[0], fb[0])
                                    floor_bounds[1] = max(floor_bounds[1], fb[1])
                                    floor_bounds[2] = min(floor_bounds[2], fb[2])
                                    floor_bounds[3] = max(floor_bounds[3], fb[3])
                    if floor_bounds is not None:
                        cand_cx = dx_pos - (cx - dx_pos)
                        cand_cy = dy_pos - (cy - dy_pos)
                        if (
                            cand_cx < floor_bounds[0] + 0.50
                            or cand_cx > floor_bounds[1] - 0.50
                            or cand_cy < floor_bounds[2] + 0.50
                            or cand_cy > floor_bounds[3] - 0.50
                        ):
                            blocked_by_wall = True
                if not is_tech_or_console and not blocked_by_wall and dot_chair_door < -0.2:
                    curr_c_deg = round(math.degrees(paired_chair.rotation_euler.z), 1)
                    cmd_msg = (
                        f"COMMAND_POSITION_WARNING: Operator chair '{paired_chair.name}' has its back toward "
                        f"entrance door (dot product {dot_chair_door:.2f} < 0, yaw {curr_c_deg} deg)! "
                        f"In an office or captain's quarters, the chair should face the entrance door."
                    )
                    if auto_correct:
                        if dot_pos > 0:
                            new_cx = dx_pos - (cx - dx_pos)
                            new_cy = dy_pos - (cy - dy_pos)
                            paired_chair.location.x = new_cx
                            paired_chair.location.y = new_cy
                        orient_to_face(paired_chair, door_ref_loc, cardinal=True)
                        orient_to_face(desk, paired_chair, cardinal=True)
                        cmd_msg += f" [AUTO-CORRECTED: Positioned chair behind desk in Command Position facing door]"
                    warnings.append(cmd_msg)
                    print(cmd_msg)

        # Check visitor chairs:
        flanking_chairs = []
        for vc in visitor_chairs:
            vc_loc = vc.matrix_world.to_translation()
            try:
                # Transform chair world position into desk local space
                local_c = desk.matrix_world.inverted() @ vc_loc
                # In desk local space, operator kneehole is on -Y, within lateral width of desk (|X| < 0.95m)
                # Flag if visitor chair is placed inside the operator kneehole corridor and close to the desk
                dist_to_desk = math.hypot(local_c.x, local_c.y)
                is_op_side = (local_c.y < -0.2) if op_axis_str == "-Y" else (local_c.y > 0.2)
                if is_op_side and abs(local_c.x) < 0.95 and dist_to_desk < 1.6:
                    v_msg = (
                        f"VISITOR_SEATING_WARNING: Visitor chair '{vc.name}' encroaches into the operator kneehole "
                        f"of desk '{desk.name}' (local Y: {local_c.y:.2f}m, X: {local_c.x:.2f}m)! "
                        f"Visitor seating should be positioned on the visitor/modesty panel side or along perimeter walls."
                    )
                    warnings.append(v_msg)
                    print(v_msg)

                # Check 2: Placed on side flanks of desk
                if abs(local_c.x) > 0.85 and abs(local_c.y) < 0.65:
                    flanking_chairs.append((vc, local_c))
                    flank_msg = (
                        f"VISITOR_SEATING_FLANK_WARNING: Visitor chair '{vc.name}' is placed on the side flank "
                        f"of desk '{desk.name}' (local X: {local_c.x:.2f}m, Y: {local_c.y:.2f}m) instead of in front of the desk!"
                    )
                    warnings.append(flank_msg)
                    print(flank_msg)
            except Exception:
                pass

        if flanking_chairs and auto_correct:
            num_flank = len(flanking_chairs)
            visitor_sign = 1.0 if op_axis_str == "-Y" else -1.0
            target_local_y = visitor_sign * 1.10
            for idx, (vc, old_loc) in enumerate(flanking_chairs):
                if num_flank == 1:
                    target_local_x = 0.0
                elif num_flank == 2:
                    target_local_x = -0.55 if idx == 0 else 0.55
                else:
                    span = 1.2
                    target_local_x = -span / 2.0 + idx * (span / (num_flank - 1))

                new_local = mathutils.Vector((target_local_x, target_local_y, 0.0))
                new_world = desk.matrix_world @ new_local
                vc.location.x = new_world.x
                vc.location.y = new_world.y
                orient_to_face(vc, desk, cardinal=True)
                corr_msg = (
                    f"  [AUTO-CORRECTED visitor chair '{vc.name}' to front of desk at local "
                    f"({target_local_x:.2f}m, {target_local_y:.2f}m), facing desk]"
                )
                warnings.append(corr_msg)
                print(corr_msg)

    return warnings


def validate_office_layout(auto_correct=True):
    """Audits office and captain quarters layout against canonical architectural standards.
    
    Verifies:
    1. Desk Command Position: Host chair faces entrance door with back to solid wall/window.
    2. Host Desk orientation: Desk operator face points toward host chair.
    3. Visitor Seating: Visitor chairs sit in front of the desk facing the host, NEVER on side flanks.
    4. Kneehole clearance: No visitor chairs encroaching on operator kneehole.
    
    Returns:
        list[str]: Validation warnings and auto-corrections.
    """
    return validate_desk_chair_facing(auto_correct=auto_correct)


# =========================================================================
# UNIVERSAL SCENE INTEGRITY VALIDATOR
# =========================================================================

_NON_SHELL_MESH_TOKENS = (
    "corridor", "pocket", "vestibule", "exterior", "backdrop", "ground",
    "flange", "bundle", "cable", "cord", "wire", "mat", "carpet", "rug",
    "lamp", "socket", "outlet", "umbilical", "tile_grid", "fan",
)


def _is_interior_shell_mesh(obj) -> bool:
    if getattr(obj, "type", None) != "MESH":
        return False
    if hasattr(obj, "get") and str(obj.get("entity_kind", "")) == "internal_helper":
        return False
    for c in (getattr(obj, "users_collection", None) or []):
        cname = getattr(c, "name", "").lower()
        if "07_exterior" in cname or "exterior" in cname:
            return False
    oname = getattr(obj, "name", "").lower()
    return not any(tok in oname for tok in _NON_SHELL_MESH_TOKENS)


def _shell_xy_area(obj) -> float:
    bb = getattr(obj, "bound_box", None) or []
    if not bb:
        return 0.0
    xs, ys = [], []
    for v in bb:
        wv = obj.matrix_world @ mathutils.Vector(v)
        xs.append(wv.x)
        ys.append(wv.y)
    return max(0.0, max(xs) - min(xs)) * max(0.0, max(ys) - min(ys))


def _in_shell_collection(obj) -> bool:
    return any("01_shell" in getattr(c, "name", "").lower() for c in (getattr(obj, "users_collection", None) or []))


def _pick_primary_shell_surface(keyword: str):
    candidates = [
        obj for obj in bpy.data.objects
        if _is_interior_shell_mesh(obj) and keyword in getattr(obj, "name", "").lower()
    ]
    if not candidates:
        return None
    for tier in (
        [o for o in candidates if o.name.lower() == keyword],
        [o for o in candidates if _in_shell_collection(o)],
        candidates,
    ):
        if tier:
            tier.sort(key=_shell_xy_area, reverse=True)
            return tier[0]
    return None


def _is_container_parent(obj):
    if obj is None:
        return True
    nl = str(getattr(obj, "name", "") or "").lower().strip()
    if "gltf" in nl or "sketchfab" in nl:
        return False
    return (
        nl in ("scene", "scene collection", "master collection")
        or nl.startswith((
            "01_shell",
            "02_architecture",
            "04_furniture",
            "05_props",
            "06_lighting",
            "07_cameras",
            "08_dynamic_props",
            "collection",
        ))
    )


def _shares_object_hierarchy(a, b):
    if a is None or b is None:
        return False
    if a is b:
        return True
    for start, target in ((a, b), (b, a)):
        seen = set()
        cur = getattr(start, "parent", None)
        while cur is not None and id(cur) not in seen:
            if cur is target:
                return True
            seen.add(id(cur))
            cur = getattr(cur, "parent", None)
    return False


def validate_scene_integrity(min_z_floor=0.0):
    """Authoritative validation suite for scene geometry, clearance, and lighting.
    
    Checks:
    1. Lighting boundary limits (no lights floating outside walls or ceiling).
    2. Doorway floor grounding (doors must rest flush at floor level Z=0.0).
    3. Wall item collisions across all 4 perimeter walls (zero 3D bounding box overlap).
    4. Floating props (tabletop/shelf items must have physical supporting surfaces).
    5. Seating vs desk bounding-box collisions.
    6. Directional interactive prop facing check (screens/mixers/phones must face operator).
    6. Desk-chair facing check (desks must face operator chairs, chairs must face desks).
    7. Directional interactive prop facing check (screens/mixers/phones must face operator).
    
    Returns:
        tuple: (warnings: list[str], bounds: tuple[float])
    """
    bpy.context.view_layer.update()
    
    # 1. Floor bounds (ignore exterior pockets/vestibules and rank largest interior shell footprint first)
    floor_obj = _pick_primary_shell_surface("floor")
    min_x = min_y = float('inf')
    max_x = max_y = float('-inf')
    floor_top_z = min_z_floor
    if floor_obj is not None:
        floor_z_vals = []
        for vertex in floor_obj.bound_box:
            w_vert = floor_obj.matrix_world @ mathutils.Vector(vertex)
            min_x = min(min_x, w_vert.x)
            min_y = min(min_y, w_vert.y)
            max_x = max(max_x, w_vert.x)
            max_y = max(max_y, w_vert.y)
            floor_z_vals.append(w_vert.z)
        if floor_z_vals:
            floor_top_z = max(floor_z_vals)
    else:
        interior_meshes = [obj for obj in bpy.data.objects if _is_interior_shell_mesh(obj)]
        shell_objs = [obj for obj in interior_meshes if _in_shell_collection(obj)] or interior_meshes
        if shell_objs:
            for obj in shell_objs:
                for vertex in obj.bound_box:
                    w_vert = obj.matrix_world @ mathutils.Vector(vertex)
                    min_x = min(min_x, w_vert.x)
                    min_y = min(min_y, w_vert.y)
                    max_x = max(max_x, w_vert.x)
                    max_y = max(max_y, w_vert.y)
        else:
            min_x, max_x = -3.0, 3.0
            min_y, max_y = -3.0, 3.0

    # Ceiling bounds
    ceiling_obj = _pick_primary_shell_surface("ceiling")
    min_z = min_z_floor
    max_z = 3.0
    if ceiling_obj is not None:
        max_z = float('-inf')
        for vertex in ceiling_obj.bound_box:
            w_vert = ceiling_obj.matrix_world @ mathutils.Vector(vertex)
            max_z = max(max_z, w_vert.z)
    else:
        spec_candidates = []
        try:
            blend_fp = getattr(bpy.data, "filepath", "") or ""
            if blend_fp:
                spec_candidates.append(os.path.join(os.path.dirname(os.path.abspath(blend_fp)), "set_spec.json"))
        except Exception:
            pass
        spec_candidates.append(os.path.join(os.getcwd(), "set_spec.json"))
        spec_candidates.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "set_spec.json"))
        for sp_path in spec_candidates:
            if os.path.exists(sp_path):
                try:
                    with open(sp_path, "r", encoding="utf-8") as sp_f:
                        sp_data = json.load(sp_f)
                    dims = sp_data.get("dimensions_m") if isinstance(sp_data, dict) else None
                    if isinstance(dims, (list, tuple)) and len(dims) >= 3 and float(dims[2]) > max_z:
                        max_z = float(dims[2])
                    break
                except Exception:
                    pass
        for obj in bpy.data.objects:
            if _in_shell_collection(obj) and getattr(obj, "type", "") == "MESH" and _is_interior_shell_mesh(obj):
                for vertex in obj.bound_box:
                    w_vert = obj.matrix_world @ mathutils.Vector(vertex)
                    if w_vert.z > max_z:
                        max_z = w_vert.z

    warnings = []
    for obj in bpy.data.objects:
        if getattr(obj, "type", None) != "MESH":
            continue
        mats = getattr(getattr(obj, "data", None), "materials", None) or ()
        has_proxy_mat = any(getattr(m, "name", "") == "ProxyMat" for m in mats if m is not None)
        if obj.name.startswith("Proxy_") or has_proxy_mat:
            asset_file = obj.get("asset_file", "unknown.glb") if hasattr(obj, "get") else "unknown.glb"
            warnings.append(
                f"ASSET_FALLBACK_PROXY_WARNING: Object '{obj.name}' is a 1m cyan fallback proxy cube because "
                f"'{asset_file}' does not exist in blender/assets/! Replace it with a real catalog filename "
                f"from query_asset_catalog() or custom procedural geometry."
            )

    if floor_obj is not None and floor_top_z > min_z_floor + 0.5:
        warnings.append(
            f"FLOOR_DATUM_WARNING: Primary playable floor '{floor_obj.name}' has its top surface at Z={floor_top_z:.2f}m "
            f"instead of Z={min_z_floor:.2f}m! Shift the entire playable deck, doors, props, and action zones down "
            "so the walking surface sits at Z=0.00m (for rooftops/upper floors, place lower building facades/street "
            "in 07_Exterior at negative Z)."
        )

    # 2. Lighting check
    epsilon = 0.05
    for obj in bpy.data.objects:
        if obj.type == 'LIGHT' and obj.data.type != 'SUN':
            is_ext = any('exterior' in c.name.lower() or '07_' in c.name for c in obj.users_collection)
            if is_ext: continue
            loc = obj.matrix_world.to_translation()
            out_x = loc.x < (min_x - epsilon) or loc.x > (max_x + epsilon)
            out_y = loc.y < (min_y - epsilon) or loc.y > (max_y + epsilon)
            out_z = loc.z < (min_z - epsilon) or loc.z > (max_z + epsilon)
            if out_x or out_y or out_z:
                warnings.append(f"LIGHTING_VALIDATION_WARNING: Light '{obj.name}' is placed at ({loc.x:.2f}, {loc.y:.2f}, {loc.z:.2f}), outside room interior boundaries (X: {min_x:.2f}..{max_x:.2f}, Y: {min_y:.2f}..{max_y:.2f}, Z: {min_z:.2f}..{max_z:.2f}). Move it inside the room!")

    warnings.extend(audit_action_zone_face_lighting())

    def _sl_box_of_meshes(meshes):
        xs, ys, zs = [], [], []
        for m in meshes:
            for v in m.bound_box:
                wv = m.matrix_world @ mathutils.Vector(v)
                xs.append(wv.x); ys.append(wv.y); zs.append(wv.z)
        if not xs:
            return None
        return (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))

    def _sl_boxes_touch(a, b, tol=0.10, z_tol=None):
        zt = tol if z_tol is None else z_tol
        return (
            a[0] <= b[1] + tol and a[1] >= b[0] - tol and
            a[2] <= b[3] + tol and a[3] >= b[2] - tol and
            a[4] <= b[5] + zt and a[5] >= b[4] - zt
        )

    room_bounds_6 = (min_x, max_x, min_y, max_y, min_z, max_z)

    # 3. Door check (Layer 2: entity_kind + Layer 1: grounded-door & ceiling contact geometry)
    core_door_skip = ('zone', 'marker', 'camera', 'switch', 'outlet', 'vent', 'threshold', 'sill')
    door_objs = [
        obj for obj in bpy.data.objects
        if 'door' in obj.name.lower() and not any(ign in obj.name.lower() for ign in core_door_skip)
    ]
    checked_doors = set()
    door_assemblies = []
    grounded_door_boxes = []
    for d in door_objs:
        root_obj = d
        while root_obj.parent:
            root_obj = root_obj.parent
        root_name = root_obj.name
        if root_name in checked_doors:
            continue
        checked_doors.add(root_name)
        ek_d = resolve_entity_kind(root_obj) or resolve_entity_kind(d)
        if ek_d in ("wall_mounted", "ceiling_mounted", "action_zone", "internal_helper", "surface_resting", "hero_prop"):
            continue
        if any(ign in root_name.lower() for ign in core_door_skip):
            continue
        meshes = [o for o in ([root_obj] + list(root_obj.children_recursive)) if o.type == 'MESH']
        if not meshes:
            continue
        d_box = _sl_box_of_meshes(meshes)
        if d_box is None:
            continue
        door_assemblies.append((root_name, d_box))
        if d_box[4] <= min_z_floor + 0.10:
            grounded_door_boxes.append(d_box)
    for root_name, d_box in door_assemblies:
        d_min_z = d_box[4]
        if d_min_z <= min_z_floor + 0.10:
            continue
        if any(_sl_boxes_touch(d_box, gd_box, tol=0.15) for gd_box in grounded_door_boxes):
            continue
        if max_z > float('-inf') and d_box[5] >= max_z - 0.15:
            continue
        warnings.append(
            f"DOOR_ELEVATION_WARNING: Door assembly '{root_name}' is floating at Z={d_min_z:.2f}m above floor level "
            f"{min_z_floor:.2f}m! Doorways MUST rest flush on the floor (Z=0.0m); if this is wall-mounted door "
            "hardware/trim, parent it to the grounded door root or set obj['entity_kind'] = 'wall_mounted'."
        )

    # 4. Wall overlap check (structured entity_kind / wall_category first, English keyword fallback for untagged legacy objects)
    wall_keywords = ['baffle', 'foam', 'cork', 'evidence', 'plaque', 'art', 'shelf', 'bookshelf', 'cabinet', 'clock', 'radiator', 'board']
    ignore_keywords = ['baseboard', 'crown', 'rail', 'wall_', 'sill', 'lintel', 'conduit', 'beam', 'floor', 'ceiling', 'window', 'door', 'switch', 'outlet', 'vent', 'zone', 'threshold', 'marker', 'camera', 'manual', 'binder', 'folder', 'paper', 'mug', 'cup', 'pencil', 'pen', 'phone', 'lamp', 'prop']
    exempt_wall_categories = {'outlet', 'switch', 'vent', 'molding_rail', 'doorway', 'blinds'}
    wall_items = []
    seen_groups = set()
    for obj in bpy.data.objects:
        if any('prototype' in c.name.lower() or c.name.startswith('_') for c in obj.users_collection):
            continue
        root = obj
        while root.parent and not _is_container_parent(root.parent):
            root = root.parent
        if root.name in seen_groups:
            continue
        ek = resolve_entity_kind(root) or resolve_entity_kind(obj)
        wall_cat = str(root.get("wall_category", "") if hasattr(root, "get") else "").lower()
        name_lower = obj.name.lower()
        root_lower = root.name.lower()
        if wall_cat in exempt_wall_categories:
            continue
        if ek is not None:
            is_wall_candidate = (
                ek == "wall_mounted"
                or wall_cat == "radiator"
                or (ek == "floor_standing" and any(k in root_lower or k in name_lower for k in ('shelf', 'bookshelf', 'bookcase', 'cabinet')))
            )
            if not is_wall_candidate:
                continue
        else:
            if any(ign in name_lower or ign in root_lower for ign in ignore_keywords):
                continue
            if not any(kw in name_lower or kw in root_lower for kw in wall_keywords):
                continue
        seen_groups.add(root.name)
        meshes = [o for o in ([root] + list(root.children_recursive)) if o.type == 'MESH']
        if not meshes: continue
        coords_x, coords_y, coords_z = [], [], []
        for m in meshes:
            for v in m.bound_box:
                wv = m.matrix_world @ mathutils.Vector(v)
                coords_x.append(wv.x)
                coords_y.append(wv.y)
                coords_z.append(wv.z)
        ox_min, ox_max = min(coords_x), max(coords_x)
        oy_min, oy_max = min(coords_y), max(coords_y)
        oz_min, oz_max = min(coords_z), max(coords_z)
        dist_north = abs(max_y - oy_max)
        dist_south = abs(oy_min - min_y)
        dist_east = abs(max_x - ox_max)
        dist_west = abs(ox_min - min_x)
        min_dist = min(dist_north, dist_south, dist_east, dist_west)
        if min_dist > 0.45: continue
        if min_dist == dist_east:
            wall_items.append((root.name, 'East', (oy_min, oy_max), (oz_min, oz_max), root))
        elif min_dist == dist_west:
            wall_items.append((root.name, 'West', (oy_min, oy_max), (oz_min, oz_max), root))
        elif min_dist == dist_north:
            wall_items.append((root.name, 'North', (ox_min, ox_max), (oz_min, oz_max), root))
        else:
            wall_items.append((root.name, 'South', (ox_min, ox_max), (oz_min, oz_max), root))
    
    for i in range(len(wall_items)):
        for j in range(i + 1, len(wall_items)):
            a, b = wall_items[i], wall_items[j]
            if a[1] != b[1]: continue
            if _shares_object_hierarchy(a[4], b[4]): continue
            axis_overlap = min(a[2][1], b[2][1]) - max(a[2][0], b[2][0])
            z_overlap = min(a[3][1], b[3][1]) - max(a[3][0], b[3][0])
            if axis_overlap > 0.05 and z_overlap > 0.05:
                axis_name = 'Y' if a[1] in ['East', 'West'] else 'X'
                warnings.append(f"WALL_COLLISION_WARNING: '{a[0]}' and '{b[0]}' on {a[1]} wall overlap in {axis_name}: [{max(a[2][0], b[2][0]):.2f}..{min(a[2][1], b[2][1]):.2f}] ({axis_overlap:.2f}m) and Z: [{max(a[3][0], b[3][0]):.2f}..{min(a[3][1], b[3][1]):.2f}] ({z_overlap:.2f}m)! Move them apart!")

    # 4b. Picture-frame molding rail vs. wall-mounted item collision check & auto-snap into molding bays
    molding_rails = []  # (obj_name, wall_side, (u_min, u_max), (z_min, z_max), bay_id, rail_dir)
    molding_bays_by_id = {}  # (wall_side, bay_id) -> {'L': u, 'R': u, 'Top': z, 'Bot': z}
    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue
        nl = obj.name.lower()
        is_molding_rail = nl.startswith(('molding_l_', 'molding_r_', 'molding_top_', 'molding_bot_')) or any(
            k in nl for k in ('wainscotstile', 'trim_dado', 'chairrail')
        )
        if not is_molding_rail:
            continue
        wv_list = [obj.matrix_world @ mathutils.Vector(v) for v in obj.bound_box]
        rx_min, rx_max = min(v.x for v in wv_list), max(v.x for v in wv_list)
        ry_min, ry_max = min(v.y for v in wv_list), max(v.y for v in wv_list)
        rz_min, rz_max = min(v.z for v in wv_list), max(v.z for v in wv_list)
        d_n, d_s = abs(max_y - ry_max), abs(ry_min - min_y)
        d_e, d_w = abs(max_x - rx_max), abs(rx_min - min_x)
        m_d = min(d_n, d_s, d_e, d_w)
        if m_d > 0.35:
            continue
        if m_d == d_e:
            w_side, u_span = 'East', (ry_min, ry_max)
        elif m_d == d_w:
            w_side, u_span = 'West', (ry_min, ry_max)
        elif m_d == d_n:
            w_side, u_span = 'North', (rx_min, rx_max)
        else:
            w_side, u_span = 'South', (rx_min, rx_max)

        bay_id = None
        rail_dir = None
        for prefix, r_key in (('Molding_L_', 'L'), ('Molding_R_', 'R'), ('Molding_Top_', 'Top'), ('Molding_Bot_', 'Bot')):
            if obj.name.startswith(prefix):
                bay_id = obj.name[len(prefix):]
                rail_dir = r_key
                break
        molding_rails.append((obj.name, w_side, u_span, (rz_min, rz_max), bay_id, rail_dir))
        if bay_id and rail_dir:
            b_rec = molding_bays_by_id.setdefault((w_side, bay_id), {})
            if rail_dir in ('L', 'R'):
                b_rec[rail_dir] = (u_span[0] + u_span[1]) / 2.0
            else:
                b_rec[rail_dir] = (rz_min + rz_max) / 2.0

    # Group unparented sibling wall items (e.g. East_Wall_Clock_Case, East_Wall_Clock_Dial, etc.) or parented roots
    wall_decor_groups = {}
    decor_kw = ('framedart', 'clock', 'painting', 'plaque', 'mirror', 'sconce', 'certificate', 'poster')
    for obj in bpy.data.objects:
        nl = obj.name.lower()
        if any(ign in nl for ign in ('molding_', 'wainscot', 'baseboard', 'crown', 'dado', 'camera', 'zone', 'marker', 'light_')):
            continue
        root = obj
        while root.parent and not _is_container_parent(root.parent):
            root = root.parent
        r_nl = root.name.lower()
        if not any(kw in r_nl or kw in nl for kw in decor_kw):
            continue
        # Normalize unparented multi-part procedural items like East_Wall_Clock_Case -> East_Wall_Clock
        group_key = root.name
        if root.parent is None and '_clock_' in nl:
            idx = nl.find('_clock_')
            group_key = obj.name[:idx + 6]
        wall_decor_groups.setdefault(group_key, []).append(root if root != obj else obj)

    occupied_bays = set()
    for g_name, g_objs in wall_decor_groups.items():
        all_meshes = []
        top_objs = set()
        for go in g_objs:
            top_objs.add(go)
            for ch in ([go] + list(go.children_recursive)):
                if ch.type == 'MESH' and ch not in all_meshes:
                    all_meshes.append(ch)
        if not all_meshes:
            continue
        gx, gy, gz = [], [], []
        for m in all_meshes:
            for v in m.bound_box:
                wv = m.matrix_world @ mathutils.Vector(v)
                gx.append(wv.x); gy.append(wv.y); gz.append(wv.z)
        ox_min, ox_max = min(gx), max(gx)
        oy_min, oy_max = min(gy), max(gy)
        oz_min, oz_max = min(gz), max(gz)
        d_n, d_s = abs(max_y - oy_max), abs(oy_min - min_y)
        d_e, d_w = abs(max_x - ox_max), abs(ox_min - min_x)
        m_d = min(d_n, d_s, d_e, d_w)
        if m_d > 0.45:
            continue
        if m_d == d_e:
            w_side, u_span = 'East', (oy_min, oy_max)
        elif m_d == d_w:
            w_side, u_span = 'West', (oy_min, oy_max)
        elif m_d == d_n:
            w_side, u_span = 'North', (ox_min, ox_max)
        else:
            w_side, u_span = 'South', (ox_min, ox_max)
        z_span = (oz_min, oz_max)
        item_w = u_span[1] - u_span[0]
        item_h = z_span[1] - z_span[0]
        item_u_center = (u_span[0] + u_span[1]) / 2.0
        item_z_center = (z_span[0] + z_span[1]) / 2.0

        # Check if this item overlaps any molding rail on the same wall
        colliding_rails = []
        for r_name, r_wall, r_u, r_z, r_bay, r_dir in molding_rails:
            if r_wall != w_side:
                continue
            u_ov = min(u_span[1], r_u[1]) - max(u_span[0], r_u[0])
            z_ov = min(z_span[1], r_z[1]) - max(z_span[0], r_z[0])
            if u_ov > 0.004 and z_ov > 0.004:
                colliding_rails.append(r_name)

        if colliding_rails:
            # Find nearest molding bay on this wall that can contain the item without touching rails
            best_bay = None
            best_dist = float('inf')
            for (b_wall, b_id), b_edges in molding_bays_by_id.items():
                if b_wall != w_side or (b_wall, b_id) in occupied_bays:
                    continue
                if all(k in b_edges for k in ('L', 'R', 'Top', 'Bot')):
                    bay_u_min, bay_u_max = min(b_edges['L'], b_edges['R']), max(b_edges['L'], b_edges['R'])
                    bay_z_min, bay_z_max = min(b_edges['Bot'], b_edges['Top']), max(b_edges['Bot'], b_edges['Top'])
                    bay_w = bay_u_max - bay_u_min - 0.08
                    bay_h = bay_z_max - bay_z_min - 0.08
                    if item_w <= bay_w and item_h <= bay_h:
                        bay_uc = (bay_u_min + bay_u_max) / 2.0
                        bay_zc = (bay_z_min + bay_z_max) / 2.0
                        d = math.hypot(bay_uc - item_u_center, bay_zc - item_z_center)
                        if d < best_dist:
                            best_dist = d
                            best_bay = (b_wall, b_id, bay_uc, bay_zc)

            if best_bay is not None:
                _, b_id, target_u, target_z = best_bay
                du = target_u - item_u_center
                dz = target_z - item_z_center
                for tobj in top_objs:
                    if w_side in ('East', 'West'):
                        tobj.location.y += du
                    else:
                        tobj.location.x += du
                    tobj.location.z += dz
                bpy.context.view_layer.update()
                occupied_bays.add((w_side, b_id))
                print(
                    f"[scene_lib:validate_scene_integrity] Auto-centered wall item '{g_name}' on {w_side} wall "
                    f"into molding bay '{b_id}' (shifted dU={du:+.2f}m, dZ={dz:+.2f}m) to clear rail(s) {colliding_rails}."
                )
            else:
                axis_name = 'Y' if w_side in ('East', 'West') else 'X'
                warnings.append(
                    f"WALL_COLLISION_WARNING: Wall item '{g_name}' on {w_side} wall ({axis_name}=[{u_span[0]:.2f}..{u_span[1]:.2f}], "
                    f"Z=[{z_span[0]:.2f}..{z_span[1]:.2f}]) clips directly across picture-frame molding rail(s) "
                    f"{colliding_rails}! Center '{g_name}' cleanly inside a single molding frame bay or resize it to fit inside the bay!"
                )
        else:
            # Mark any bay it currently sits inside as occupied
            for (b_wall, b_id), b_edges in molding_bays_by_id.items():
                if b_wall == w_side and all(k in b_edges for k in ('L', 'R', 'Top', 'Bot')):
                    bay_u_min, bay_u_max = min(b_edges['L'], b_edges['R']), max(b_edges['L'], b_edges['R'])
                    if bay_u_min <= item_u_center <= bay_u_max:
                        occupied_bays.add((w_side, b_id))

    # 4c. Exterior window fake facade & backdrop check (with auto-generation)
    ext_coll = bpy.data.collections.get("07_Exterior")
    has_ext_facade = False
    if ext_coll:
        ext_meshes = [o for o in ext_coll.all_objects if o.type == 'MESH']
        has_ext_facade = any('facade' in o.name.lower() or 'backdrop' in o.name.lower() or 'exterior' in o.name.lower() for o in ext_meshes)
    if not has_ext_facade:
        win_meshes = [
            o for o in bpy.data.objects
            if o.type == 'MESH'
            and any(k in o.name.lower() for k in ('window_sill', 'window_head', 'window_mullion', 'window_frame', 'window_glass', 'casement'))
            and not any('07_' in c.name or 'exterior' in c.name.lower() for c in o.users_collection)
        ]
        if win_meshes:
            wx_all, wy_all, wz_all = [], [], []
            for wm in win_meshes:
                for v in wm.bound_box:
                    wv = wm.matrix_world @ mathutils.Vector(v)
                    wx_all.append(wv.x); wy_all.append(wv.y); wz_all.append(wv.z)
            w_cx = (min(wx_all) + max(wx_all)) / 2.0
            w_cy = (min(wy_all) + max(wy_all)) / 2.0
            w_cz = (min(wz_all) + max(wz_all)) / 2.0
            d_n, d_s = abs(max_y - max(wy_all)), abs(min(wy_all) - min_y)
            d_e, d_w = abs(max_x - max(wx_all)), abs(min(wx_all) - min_x)
            m_d = min(d_n, d_s, d_e, d_w)
            if m_d == d_n:
                w_norm, w_span = (0, -1, 0), max(1.4, max(wx_all) - min(wx_all))
                w_loc = (w_cx, max_y, w_cz)
            elif m_d == d_s:
                w_norm, w_span = (0, 1, 0), max(1.4, max(wx_all) - min(wx_all))
                w_loc = (w_cx, min_y, w_cz)
            elif m_d == d_e:
                w_norm, w_span = (-1, 0, 0), max(1.4, max(wy_all) - min(wy_all))
                w_loc = (max_x, w_cy, w_cz)
            else:
                w_norm, w_span = (1, 0, 0), max(1.4, max(wy_all) - min(wy_all))
                w_loc = (min_x, w_cy, w_cz)
            w_h = max(1.4, max(wz_all) - min(wz_all))
            world = bpy.context.scene.world
            is_night_env = True
            if world and world.use_nodes:
                bg = world.node_tree.nodes.get("Background")
                if bg and bg.inputs["Strength"].default_value > 0.35:
                    is_night_env = False
            c_ext_target = ext_coll or ensure_collection("07_Exterior")
            add_window_backdrop(
                "Auto_Window_Exterior",
                w_loc,
                (w_span, w_h),
                normal=w_norm,
                is_night=is_night_env,
                coll=c_ext_target,
                include_facade=True
            )
            print(
                f"[scene_lib:validate_scene_integrity] Auto-generated 3D exterior fake facade & sky backdrop "
                f"'Auto_Window_Exterior' in 07_Exterior outside window at {w_loc}."
            )

    # 4d. Partial / incomplete staircase check (steps stopping mid-air without reaching upper landing)
    step_treads = [
        o for o in bpy.data.objects
        if o.type == 'MESH' and any(k in o.name.lower() for k in ('step_tread', 'stair_tread', 'cellar_step', '_tread_'))
    ]
    if step_treads:
        tread_z_vals = []
        for st in step_treads:
            for v in st.bound_box:
                tread_z_vals.append((st.matrix_world @ mathutils.Vector(v)).z)
        max_step_z = max(tread_z_vals)
        min_step_z = min(tread_z_vals)
        if 0.40 < max_step_z < (max_z - 0.65):
            warnings.append(
                f"STAIRCASE_INCOMPLETE_WARNING: Staircase treads ({len(step_treads)} steps) climb from Z={min_step_z:.2f}m "
                f"and terminate mid-air at Z={max_step_z:.2f}m against a wall without reaching the upper floor/ceiling (Z={max_z:.2f}m)! "
                f"Use `add_staircase()` in `scene_lib` so the staircase rises all the way to Z={max_z:.2f}m with full stringers, balusters, and newel posts!"
            )

    # 5. Floating props check (Layer 2: structured entity_kind/support_object + Layer 1: 3D structural contact)
    def _is_attached_to_structure_sl(pname, p_box, r_bounds, arch_boxes, tol=0.08):
        if r_bounds and len(r_bounds) >= 6:
            rmin_x, rmax_x, rmin_y, rmax_y, rmin_z, rmax_z = r_bounds
            if (
                rmin_x != float('inf') and rmax_x != float('-inf')
                and rmin_y != float('inf') and rmax_y != float('-inf')
            ):
                in_vspan = (p_box[4] <= rmax_z + 0.15 and p_box[5] >= rmin_z - 0.15)
                if in_vspan and (
                    (rmin_x - 0.25 <= p_box[0] <= rmin_x + 0.10) or
                    (rmax_x - 0.10 <= p_box[1] <= rmax_x + 0.25) or
                    (rmin_y - 0.25 <= p_box[2] <= rmin_y + 0.10) or
                    (rmax_y - 0.10 <= p_box[3] <= rmax_y + 0.25)
                ):
                    return True
                if rmax_z != float('-inf') and (rmax_z - tol <= p_box[5] <= rmax_z + 0.25):
                    return True
        for aname, ab in arch_boxes:
            if aname == pname:
                continue
            if p_box[4] >= ab[5] - 0.01:
                continue
            if _sl_boxes_touch(p_box, ab, tol=tol, z_tol=0.02):
                return True
        return False

    props, surfaces, arch_boxes, seen_props = [], [], [], set()
    all_boxes_by_name = {}
    prop_support_by_name = {}
    root_meta_sl = {}
    prop_kw = [
        'bottle', 'cup', 'mug', 'plate', 'dish', 'bowl', 'glass', 'book', 'pen', 'pencil',
        'lamp', 'laptop', 'phone', 'vase', 'fork', 'knife', 'spoon', 'napkin', 'tray', 'pot',
        'pan', 'kettle', 'shaker', 'salt', 'pepper', 'remote', 'mouse', 'keyboard', 'binder',
        'folder', 'paperweight', 'paper', 'document', 'clipboard', 'headphone', 'headset',
        'monitor', 'speakerphone', 'mic', 'microphone', 'stapler', 'dispenser', 'stethoscope',
        'scalpel', 'vial', 'gavel'
    ]
    core_non_prop_kw = (
        'floor', 'ceiling', 'wall', 'door', 'window', 'win_',
        'camera', 'marker', 'zone', 'proxy', 'backdrop', 'sky'
    )
    skip_colls_sl = ('03_lighting', '05_camera', '06_markers', '07_exterior', 'prototype')
    for obj in bpy.data.objects:
        cnames = [c.name.lower() for c in (getattr(obj, 'users_collection', None) or [])]
        if any(any(sc in cn for sc in skip_colls_sl) or cn.startswith('_') for cn in cnames):
            continue
        root = obj
        while root.parent:
            root = root.parent
        if root.name in seen_props:
            continue
        r_cnames = [c.name.lower() for c in (getattr(root, 'users_collection', None) or [])]
        if any(any(sc in cn for sc in skip_colls_sl) or cn.startswith('_') for cn in r_cnames):
            continue
        ek = resolve_entity_kind(root) or resolve_entity_kind(obj)
        nl = obj.name.lower()
        in_shell_coll = any('01_shell' in cn for cn in r_cnames)
        in_arch_coll = any('02_architecture' in cn for cn in r_cnames)
        if ek == "shell" or (ek is None and in_shell_coll):
            seen_props.add(root.name)
            for sm in [o for o in ([root] + list(root.children_recursive)) if o.type == 'MESH']:
                sml = sm.name.lower()
                sbox = _sl_box_of_meshes([sm])
                if sbox is None:
                    continue
                if sml not in ("floor", "ground") and not any(k in sml for k in ("floor_", "ground_")):
                    arch_boxes.append((sm.name, sbox))
                if sml in ("floor", "ceiling", "north", "south", "east", "west") or any(k in sml for k in ("ceiling", "wall", "backdrop", "sky")):
                    continue
                if sbox[5] > min_z_floor + 0.05:
                    all_boxes_by_name[sm.name] = sbox
                    surfaces.append((sm.name, sbox))
            continue
        if ek in ("wall_mounted", "ceiling_mounted", "action_zone", "internal_helper"):
            seen_props.add(root.name)
            continue
        if ek is None and any(ign in nl or ign in root.name.lower() for ign in core_non_prop_kw):
            if in_arch_coll:
                meshes_a = [o for o in ([root] + list(root.children_recursive)) if o.type == 'MESH']
                abox = _sl_box_of_meshes(meshes_a)
                if abox is not None and not ("floor" in nl or "ground" in nl) and (abox[4] <= min_z_floor + 0.10 or in_shell_coll):
                    arch_boxes.append((root.name, abox))
            seen_props.add(root.name)
            continue
        seen_props.add(root.name)
        meshes = [o for o in ([root] + list(root.children_recursive)) if o.type == 'MESH']
        if not meshes:
            continue
        box = _sl_box_of_meshes(meshes)
        if box is None:
            continue
        all_boxes_by_name[root.name] = box
        if in_arch_coll and box[4] <= min_z_floor + 0.10:
            arch_boxes.append((root.name, box))
        sup_obj_name = str(root.get("support_object", "") if hasattr(root, "get") else "")
        root_meta_sl[root.name] = (ek, sup_obj_name)
        if ek == "floor_standing":
            surfaces.append((root.name, box))
        elif ek in ("surface_resting", "hero_prop"):
            if sup_obj_name in ("North", "South", "East", "West"):
                continue
            if sup_obj_name:
                prop_support_by_name[root.name] = sup_obj_name
            props.append((root.name, box))
        else:
            is_large_storage = any(k in root.name.lower() or k in nl for k in ('bookshelf', 'bookcase', 'cabinet', 'shelf', 'wardrobe', 'storage', 'dresser', 'credenza', 'rack', 'counter', 'desk', 'table'))
            if not is_large_storage and (any(pk in nl for pk in prop_kw) or (box[1]-box[0] < 0.8 and box[3]-box[2] < 0.8 and box[5]-box[4] < 0.6)):
                props.append((root.name, box))
            else:
                surfaces.append((root.name, box))

    _storage_kw = ('bookshelf', 'cabinet', 'credenza', 'shelf', 'cupboard', 'storage', 'bunk')
    surface_map = dict(surfaces)
    for pname, p_box in props:
        if p_box[4] <= min_z_floor + 0.05: continue
        cx, cy = (p_box[0] + p_box[1]) / 2.0, (p_box[2] + p_box[3]) / 2.0
        highest_z, supporter = min_z_floor, 'Floor'
        explicit_sup = prop_support_by_name.get(pname)
        resolved_sup = explicit_sup
        if explicit_sup and explicit_sup not in all_boxes_by_name:
            sup_obj = bpy.data.objects.get(explicit_sup)
            while sup_obj is not None and getattr(sup_obj, "parent", None) is not None:
                sup_obj = sup_obj.parent
                if sup_obj.name in all_boxes_by_name:
                    resolved_sup = sup_obj.name
                    break
        candidate_surfaces = list(surfaces) + [(n, b) for n, b in props if n != pname]
        if resolved_sup and resolved_sup not in all_boxes_by_name:
            sup_obj = bpy.data.objects.get(resolved_sup)
            if sup_obj is not None:
                sup_meshes = [o for o in ([sup_obj] + list(sup_obj.children_recursive)) if o.type == 'MESH']
                if sup_meshes:
                    sx, sy, sz = [], [], []
                    for sm in sup_meshes:
                        for sv in sm.bound_box:
                            swv = sm.matrix_world @ mathutils.Vector(sv)
                            sx.append(swv.x); sy.append(swv.y); sz.append(swv.z)
                    all_boxes_by_name[resolved_sup] = (min(sx), max(sx), min(sy), max(sy), min(sz), max(sz))
        if resolved_sup and resolved_sup in all_boxes_by_name:
            candidate_surfaces.insert(0, (resolved_sup, all_boxes_by_name[resolved_sup]))
        for sname, s_box in candidate_surfaces:
            is_storage = any(k in sname.lower() for k in _storage_kw)
            tol = 0.05 if is_storage else 0.0
            if (s_box[0] - tol) <= cx <= (s_box[1] + tol) and (s_box[2] - tol) <= cy <= (s_box[3] + tol):
                if is_storage and (s_box[4] - 0.05) <= p_box[4] <= (s_box[5] + 0.05):
                    highest_z = p_box[4]
                    supporter = sname
                    break
                elif s_box[5] <= p_box[4] + 0.05 and s_box[5] > highest_z:
                    highest_z, supporter = s_box[5], sname
        gap = p_box[4] - highest_z
        max_gap = 0.012 if any(k in pname.lower() for k in ('pencil', 'pen', 'ruler', 'notepad', 'key')) else 0.06
        if gap > max_gap:
            ek_p, sup_p = root_meta_sl.get(pname, (None, ""))
            requires_horizontal_sup = (ek_p == "surface_resting" and bool(sup_p) and sup_p not in ("North", "South", "East", "West"))
            if not requires_horizontal_sup and _is_attached_to_structure_sl(pname, p_box, room_bounds_6, arch_boxes):
                continue
            warnings.append(
                f"FLOATING_PROP_WARNING: Prop '{pname}' is floating in mid-air at Z={p_box[4]:.3f}m "
                f"(gap of {gap:.3f}m above '{supporter}' at Z={highest_z:.3f}m)! Ground it using "
                f"place_on_surface() or set Z={highest_z:.3f}m (or if intentionally wall/ceiling-mounted, "
                f"set obj['entity_kind'] = 'wall_mounted' or 'ceiling_mounted')."
            )

        furn_name, f_box = None, None
        if supporter in surface_map:
            furn_name, f_box = supporter, surface_map[supporter]
        elif resolved_sup and resolved_sup in surface_map:
            cand_box = surface_map[resolved_sup]
            if cand_box[5] - 0.05 <= p_box[4] <= cand_box[5] + 0.06:
                furn_name, f_box = resolved_sup, cand_box
        else:
            best_overlap_z = min_z_floor
            for sname, s_box in surfaces:
                if any(k in sname.lower() for k in _storage_kw):
                    continue
                if s_box[5] - 0.05 <= p_box[4] <= s_box[5] + 0.06 and s_box[5] > best_overlap_z:
                    if min(p_box[1], s_box[1]) > max(p_box[0], s_box[0]) and min(p_box[3], s_box[3]) > max(p_box[2], s_box[2]):
                        best_overlap_z = s_box[5]
                        furn_name, f_box = sname, s_box
        if furn_name is not None and not any(k in furn_name.lower() for k in _storage_kw):
            overhang_w = max(0.0, f_box[0] - p_box[0])
            overhang_e = max(0.0, p_box[1] - f_box[1])
            overhang_s = max(0.0, f_box[2] - p_box[2])
            overhang_n = max(0.0, p_box[3] - f_box[3])
            max_overhang = max(overhang_w, overhang_e, overhang_s, overhang_n)
            if max_overhang > 0.015:
                warnings.append(
                    f"PROP_OVERHANG_WARNING: Prop '{pname}' overhangs edge of '{furn_name}' by {max_overhang:.3f}m "
                    f"(prop XY=[{p_box[0]:.3f},{p_box[1]:.3f}]x[{p_box[2]:.3f},{p_box[3]:.3f}], "
                    f"surface XY=[{f_box[0]:.3f},{f_box[1]:.3f}]x[{f_box[2]:.3f},{f_box[3]:.3f}])! "
                    f"Reposition with place_on_surface() inside the surface bounds."
                )

    # 5b. Hero prop interior bounds & perimeter-wall clearance check
    if min_x < max_x and min_y < max_y:
        playable_xy_boxes = [(min_x, max_x, min_y, max_y)]
        shell_wall_boxes = []
        for o in bpy.data.objects:
            if o.type != 'MESH':
                continue
            cols_w = [c.name.lower() for c in getattr(o, 'users_collection', [])]
            if not any('01_shell' in c for c in cols_w):
                continue
            onl = o.name.lower()
            if onl.startswith(('alcove_', 'wing_')) and onl.endswith('_floor'):
                f_box = _sl_box_of_meshes([o])
                if f_box is not None:
                    playable_xy_boxes.append((f_box[0], f_box[1], f_box[2], f_box[3]))
            elif 'wall' in onl:
                w_box = _sl_box_of_meshes([o])
                if w_box is not None and w_box[4] <= 0.50:
                    shell_wall_boxes.append((o.name, w_box))
        checked_hero_roots = set()
        skip_hero_ek = {'wall_mounted', 'ceiling_mounted', 'exterior', 'action_zone', 'internal_helper', 'shell'}
        for obj in bpy.data.objects:
            cols_o = [c.name.lower() for c in getattr(obj, 'users_collection', [])]
            if any('prototype' in c or c.startswith('_') or '07_' in c or 'exterior' in c for c in cols_o):
                continue
            root = obj
            while root.parent and not _is_container_parent(root.parent):
                root = root.parent
            cols_r = [c.name.lower() for c in getattr(root, 'users_collection', [])]
            if any('prototype' in c or c.startswith('_') or '07_' in c or 'exterior' in c for c in cols_r):
                continue
            if root.get('is_action_zone'):
                continue
            is_hero = (
                bool(root.get('is_hero_prop'))
                or bool(obj.get('is_hero_prop'))
                or resolve_entity_kind(root) == 'hero_prop'
                or resolve_entity_kind(obj) == 'hero_prop'
                or any('08_dynamic_props' in c for c in cols_o + cols_r)
            )
            if not is_hero or root.name in checked_hero_roots:
                continue
            ek_r = resolve_entity_kind(root) or resolve_entity_kind(obj)
            if ek_r in skip_hero_ek:
                continue
            checked_hero_roots.add(root.name)
            meshes = [o for o in ([root] + list(getattr(root, 'children_recursive', []))) if o.type == 'MESH']
            if meshes:
                p_box = _sl_box_of_meshes(meshes)
                if p_box is None:
                    continue
                px0, px1, py0, py1, pz0, pz1 = p_box
            else:
                t = root.matrix_world.to_translation()
                px0 = px1 = float(t.x)
                py0 = py1 = float(t.y)
                pz0 = pz1 = float(t.z)
            tol = 0.03
            corners = ((px0, py0), (px1, py0), (px0, py1), (px1, py1))
            in_playable = all(
                any(bx0 - tol <= cx <= bx1 + tol and by0 - tol <= cy <= by1 + tol for bx0, bx1, by0, by1 in playable_xy_boxes)
                for cx, cy in corners
            )
            if not in_playable:
                warnings.append(
                    f"HERO_PROP_BOUNDS_WARNING: Hero prop '{root.name}' (XY=[{px0:.2f}..{px1:.2f}] x [{py0:.2f}..{py1:.2f}]) "
                    f"extends outside playable room shell bounds (X=[{min_x:.2f}..{max_x:.2f}], Y=[{min_y:.2f}..{max_y:.2f}]) "
                    f"or sits in an inaccessible annex! Move it inside the interior room bounds."
                )
                continue
            if meshes:
                for wname, wbox in shell_wall_boxes:
                    if (
                        min(px1, wbox[1]) - max(px0, wbox[0]) > 0.03
                        and min(py1, wbox[3]) - max(py0, wbox[2]) > 0.03
                        and min(pz1, wbox[5]) - max(pz0, wbox[4]) > 0.03
                    ):
                        warnings.append(
                            f"HERO_PROP_BOUNDS_WARNING: Hero prop '{root.name}' (XY=[{px0:.2f}..{px1:.2f}] x [{py0:.2f}..{py1:.2f}]) "
                            f"clips into perimeter shell wall '{wname}'! Reposition or rotate it clear of the wall."
                        )
                        break

    # 6. Seating vs desk bounding-box collision check (Visitor chairs must not intersect desks)
    desk_objs = [
        obj for obj in bpy.data.objects
        if obj.type == 'MESH' and any(k in obj.name.lower() for k in ('desk', 'dining_table', 'conference_table'))
        and not any(ign in obj.name.lower() for ign in ('lamp', 'phone', 'prop', 'folder', 'organizer', 'mat', 'cable', 'console'))
    ]
    chair_roots = []
    seen_chair_roots = set()
    for obj in bpy.data.objects:
        nl = obj.name.lower()
        if any(k in nl for k in ('chair', 'armchair', 'stool')) and not any(ign in nl for ign in ('rail', 'zone', 'marker', 'anchor')):
            root = obj
            while root.parent and not _is_container_parent(root.parent):
                root = root.parent
            if root.name not in seen_chair_roots:
                seen_chair_roots.add(root.name)
                chair_roots.append(root)

    for desk in desk_objs:
        d_box = [desk.matrix_world @ mathutils.Vector(v) for v in desk.bound_box]
        d_min_x = min(v.x for v in d_box)
        d_max_x = max(v.x for v in d_box)
        d_min_y = min(v.y for v in d_box)
        d_max_y = max(v.y for v in d_box)

        for chair in chair_roots:
            # Skip primary/swivel/host chairs that are meant to be tucked behind the desk
            c_name = chair.name.lower()
            if any(k in c_name for k in ('captain', 'swivel', 'task_chair', 'office_chair', 'host', 'executive', 'lead', 'judge')):
                continue
            c_meshes = [o for o in ([chair] + list(chair.children_recursive)) if o.type == 'MESH']
            if not c_meshes:
                continue
            c_coords_x, c_coords_y = [], []
            for m in c_meshes:
                for v in m.bound_box:
                    wv = m.matrix_world @ mathutils.Vector(v)
                    c_coords_x.append(wv.x)
                    c_coords_y.append(wv.y)
            c_min_x, c_max_x = min(c_coords_x), max(c_coords_x)
            c_min_y, c_max_y = min(c_coords_y), max(c_coords_y)

            # Check 2D bounding box intersection with a small clearance margin
            overlap_x = min(d_max_x, c_max_x) - max(d_min_x, c_min_x)
            overlap_y = min(d_max_y, c_max_y) - max(d_min_y, c_min_y)
            if overlap_x > 0.05 and overlap_y > 0.05:
                warnings.append(
                    f"FURNITURE_COLLISION_WARNING: Visitor chair '{chair.name}' clips into desk '{desk.name}' "
                    f"(overlap X: {overlap_x:.2f}m, Y: {overlap_y:.2f}m)! Increase chair clearance from desk edges!"
                )

    # 7. Directional interactive prop facing check (screens/mixers/phones must face operator)
    # 7. Desk-chair facing check (desks must face operator chairs, chairs must face desks)
    desk_warnings = validate_desk_chair_facing(auto_correct=True)
    warnings.extend(desk_warnings)

    # 8. Directional interactive prop facing check (screens/mixers/phones must face operator)
    prop_warnings = validate_interactive_prop_facing(auto_correct=True)
    warnings.extend(prop_warnings)

    if warnings:
        print(f"\n=== SCENE INTEGRITY AUDIT: {len(warnings)} WARNING(S) FOUND ===")
        for w in warnings:
            print(w)
        print("====================================================\n")
    else:
        print("\n=== SCENE INTEGRITY AUDIT: PASSED (0 COLLISIONS / 0 WARNINGS) ===\n")

    return warnings, (min_x, max_x, min_y, max_y, min_z, max_z)


def two_way_mirror_mat(name="Mat_TwoWayMirror", tint=(0.54, 0.60, 0.58, 1.0), rough=0.025, metallic=0.68):
    """Creates a physically realistic silvered two-way observation mirror material for Cycles & EEVEE.

    Uses a neutral cool-silvered reflective base with a clear front glass coat layer and subtle
    wipe-smudge roughness variation so interior rooms reflect naturally instead of rendering as
    a light-absorbing black void.
    """
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    rgba = (float(tint[0]), float(tint[1]), float(tint[2]), 1.0)
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Metallic"].default_value = float(metallic)
    bsdf.inputs["Roughness"].default_value = float(rough)
    if "IOR" in bsdf.inputs:
        bsdf.inputs["IOR"].default_value = 1.52
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 0.35
    if "Coat Roughness" in bsdf.inputs:
        bsdf.inputs["Coat Roughness"].default_value = 0.015

    # Subtle low-amplitude wipe/smudge roughness breakup across the glass face
    tc = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.name = "Mirror_SmudgeNoise"
    noise.inputs["Scale"].default_value = 3.2
    noise.inputs["Detail"].default_value = 4.0
    noise.inputs["Roughness"].default_value = 0.6
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.name = "Mirror_SmudgeRamp"
    r_low = max(0.012, float(rough) * 0.8)
    r_high = min(0.085, float(rough) + 0.022)
    ramp.color_ramp.elements[0].position = 0.35
    ramp.color_ramp.elements[0].color = (r_low, r_low, r_low, 1.0)
    ramp.color_ramp.elements[1].position = 0.85
    ramp.color_ramp.elements[1].color = (r_high, r_high, r_high, 1.0)
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Roughness"])

    m["is_two_way_mirror"] = True
    return m


def grouted_tile_mat(
    name="Mat_GroutedTile",
    tile_color=(0.16, 0.17, 0.18, 1.0),
    mortar_color=(0.06, 0.06, 0.065, 1.0),
    tile_size_m=0.30,
    mortar_size=0.018,
    rough=0.42,
    wear=0.35,
):
    """Creates a procedural grouted institutional floor/wall tile material with per-tile variation and recessed mortar."""
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")
    brick = nt.nodes.new("ShaderNodeTexBrick")
    brick.name = "Tile_BrickGrid"
    brick.offset = 0.0
    brick.squash = 1.0
    tile_scale = 1.0 / max(0.05, float(tile_size_m))
    brick.inputs["Scale"].default_value = tile_scale
    brick.inputs["Brick Width"].default_value = 1.0
    brick.inputs["Row Height"].default_value = 1.0
    brick.inputs["Mortar Size"].default_value = float(mortar_size)
    brick.inputs["Mortar Smooth"].default_value = 0.15
    brick.inputs["Bias"].default_value = 0.0

    c1 = (float(tile_color[0]), float(tile_color[1]), float(tile_color[2]), 1.0)
    c2 = (
        max(0.0, min(1.0, c1[0] * 0.86)),
        max(0.0, min(1.0, c1[1] * 0.87)),
        max(0.0, min(1.0, c1[2] * 0.88)),
        1.0,
    )
    cm = (float(mortar_color[0]), float(mortar_color[1]), float(mortar_color[2]), 1.0)
    brick.inputs["Color1"].default_value = c1
    brick.inputs["Color2"].default_value = c2
    brick.inputs["Mortar"].default_value = cm
    nt.links.new(tc.outputs["Object"], brick.inputs["Vector"])

    # Macro wear / scuff noise mixed over the tile colors and roughness
    scuff_noise = nt.nodes.new("ShaderNodeTexNoise")
    scuff_noise.name = "Tile_ScuffNoise"
    scuff_noise.inputs["Scale"].default_value = 2.4
    scuff_noise.inputs["Detail"].default_value = 6.0
    scuff_noise.inputs["Roughness"].default_value = 0.65
    nt.links.new(tc.outputs["Object"], scuff_noise.inputs["Vector"])

    mix_col = nt.nodes.new("ShaderNodeMix")
    mix_col.data_type = 'RGBA'
    mix_col.blend_type = 'MULTIPLY'
    mix_col.inputs["Factor"].default_value = max(0.0, min(1.0, float(wear) * 0.45))
    nt.links.new(brick.outputs["Color"], mix_col.inputs[6])
    nt.links.new(scuff_noise.outputs["Color"], mix_col.inputs[7])
    nt.links.new(mix_col.outputs[2], bsdf.inputs["Base Color"])

    rough_ramp = nt.nodes.new("ShaderNodeValToRGB")
    r_min = max(0.08, float(rough) - 0.10 * float(wear))
    r_max = min(0.95, float(rough) + 0.20 * float(wear))
    rough_ramp.color_ramp.elements[0].position = 0.25
    rough_ramp.color_ramp.elements[0].color = (r_min, r_min, r_min, 1.0)
    rough_ramp.color_ramp.elements[1].position = 0.80
    rough_ramp.color_ramp.elements[1].color = (r_max, r_max, r_max, 1.0)
    nt.links.new(scuff_noise.outputs["Fac"], rough_ramp.inputs["Fac"])
    nt.links.new(rough_ramp.outputs["Color"], bsdf.inputs["Roughness"])

    # Recessed mortar bump
    inv = nt.nodes.new("ShaderNodeMath")
    inv.operation = 'SUBTRACT'
    inv.inputs[0].default_value = 1.0
    nt.links.new(brick.outputs["Fac"], inv.inputs[1])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.18
    bump.inputs["Distance"].default_value = 0.004
    nt.links.new(inv.outputs["Value"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    return m


def apply_architectural_weathering(
    material,
    floor_z=0.0,
    ceiling_z=3.0,
    grime_strength=0.32,
    scuff_roughness=0.12,
):
    """Non-destructively adds crevice AO darkening, baseboard/ceiling-line grime, and macro roughness breakup to a Principled material."""
    if material is None or not getattr(material, "use_nodes", False):
        return material
    nt = material.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    if bsdf is None:
        for n in nt.nodes:
            if n.type == 'BSDF_PRINCIPLED':
                bsdf = n
                break
    if bsdf is None or nt.nodes.get("Weathering_AO"):
        return material

    # 1. Crevice Ambient Occlusion
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.name = "Weathering_AO"
    ao.samples = 8
    ao.inputs["Distance"].default_value = 0.45

    # 2. World-Z baseboard mop/scuff band & upper ceiling stain band
    geom = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geom.outputs["Position"], sep.inputs["Vector"])

    room_h = max(0.5, float(ceiling_z) - float(floor_z))
    map_z = nt.nodes.new("ShaderNodeMapRange")
    map_z.inputs["From Min"].default_value = float(floor_z)
    map_z.inputs["From Max"].default_value = float(floor_z) + room_h
    map_z.inputs["To Min"].default_value = 0.0
    map_z.inputs["To Max"].default_value = 1.0
    nt.links.new(sep.outputs["Z"], map_z.inputs["Value"])

    z_ramp = nt.nodes.new("ShaderNodeValToRGB")
    z_ramp.name = "Weathering_HeightRamp"
    z_ramp.color_ramp.elements[0].position = 0.0
    z_ramp.color_ramp.elements[0].color = (0.58, 0.57, 0.55, 1.0)
    z_ramp.color_ramp.elements[1].position = 0.14
    z_ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    top_el = z_ramp.color_ramp.elements.new(0.92)
    top_el.color = (1.0, 1.0, 1.0, 1.0)
    ceil_el = z_ramp.color_ramp.elements.new(1.0)
    ceil_el.color = (0.76, 0.76, 0.74, 1.0)
    nt.links.new(map_z.outputs["Result"], z_ramp.inputs["Fac"])

    # Combine AO * Height mask
    ao_height = nt.nodes.new("ShaderNodeMix")
    ao_height.data_type = 'RGBA'
    ao_height.blend_type = 'MULTIPLY'
    ao_height.inputs["Factor"].default_value = 1.0
    nt.links.new(ao.outputs["AO"], ao_height.inputs[6])
    nt.links.new(z_ramp.outputs["Color"], ao_height.inputs[7])

    # Wire into Base Color (preserving existing link or constant color)
    base_input = bsdf.inputs["Base Color"]
    grime_mix = nt.nodes.new("ShaderNodeMix")
    grime_mix.name = "Weathering_BaseMix"
    grime_mix.data_type = 'RGBA'
    grime_mix.blend_type = 'MULTIPLY'
    grime_mix.inputs["Factor"].default_value = max(0.0, min(1.0, float(grime_strength)))
    if base_input.is_linked:
        orig_socket = base_input.links[0].from_socket
        nt.links.remove(base_input.links[0])
        nt.links.new(orig_socket, grime_mix.inputs[6])
    else:
        grime_mix.inputs[6].default_value = tuple(base_input.default_value)
    nt.links.new(ao_height.outputs[2], grime_mix.inputs[7])
    nt.links.new(grime_mix.outputs[2], base_input)

    # 3. Macro roughness breakup
    rough_input = bsdf.inputs["Roughness"]
    if not rough_input.is_linked and float(scuff_roughness) > 0.0:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        r_noise = nt.nodes.new("ShaderNodeTexNoise")
        r_noise.name = "Weathering_RoughNoise"
        r_noise.inputs["Scale"].default_value = 1.8
        r_noise.inputs["Detail"].default_value = 5.0
        nt.links.new(tc.outputs["Object"], r_noise.inputs["Vector"])

        base_r = float(rough_input.default_value)
        r_ramp = nt.nodes.new("ShaderNodeValToRGB")
        r_low = max(0.05, base_r - float(scuff_roughness) * 0.5)
        r_high = min(0.98, base_r + float(scuff_roughness))
        r_ramp.color_ramp.elements[0].position = 0.25
        r_ramp.color_ramp.elements[0].color = (r_low, r_low, r_low, 1.0)
        r_ramp.color_ramp.elements[1].position = 0.80
        r_ramp.color_ramp.elements[1].color = (r_high, r_high, r_high, 1.0)
        nt.links.new(r_noise.outputs["Fac"], r_ramp.inputs["Fac"])
        nt.links.new(r_ramp.outputs["Color"], rough_input)

    return material


def _find_generator_venv_python() -> str | None:
    """Finds the generator .venv Python interpreter when scene_lib runs inside Blender's bundled Python."""
    curr = os.path.dirname(os.path.abspath(__file__))
    for _ in range(5):
        for rel in (os.path.join(".venv", "bin", "python"), os.path.join(".venv", "Scripts", "python.exe")):
            cand = os.path.join(curr, rel)
            if os.path.isfile(cand):
                return cand
        parent = os.path.dirname(curr)
        if parent == curr:
            break
        curr = parent
    return None


def generate_document_texture(
    out_path: str,
    title: str = "OFFICIAL NOTICE",
    lines=None,
    doc_type: str = "form",
    paper_rgb=(236, 233, 224),
    size=(768, 1024),
    footer: str | None = None,
) -> str:
    """Generates a legible high-DPI PNG texture for forms, wall notices, tags, and engraved plaques using Pillow."""
    try:
        from PIL import Image as PILImage, ImageDraw, ImageFont
    except ImportError:
        venv_py = _find_generator_venv_python()
        if (
            venv_py
            and os.path.abspath(venv_py) != os.path.abspath(sys.executable)
            and os.environ.get("SCENE_LIB_NO_VENV_DELEGATE") != "1"
        ):
            script_dir = os.path.dirname(os.path.abspath(__file__))
            payload = json.dumps({
                "out_path": os.path.abspath(out_path),
                "title": title,
                "lines": list(lines) if lines is not None else None,
                "doc_type": doc_type,
                "paper_rgb": [int(c) for c in paper_rgb],
                "size": [int(size[0]), int(size[1])],
                "footer": footer,
            })
            runner = (
                "import json, sys, types; "
                "sys.modules.setdefault('bpy', types.ModuleType('bpy')); "
                "sys.modules.setdefault('mathutils', types.ModuleType('mathutils')); "
                "sys.path.insert(0, sys.argv[1]); "
                "from scene_lib import generate_document_texture; "
                "kw = json.loads(sys.argv[2]); "
                "generate_document_texture(**kw)"
            )
            env = dict(os.environ)
            env["SCENE_LIB_NO_VENV_DELEGATE"] = "1"
            subprocess.run([venv_py, "-c", runner, script_dir, payload], check=True, env=env)
            return out_path
        raise

    import random

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    dtype = str(doc_type or "form").lower()
    if dtype == "tag" and tuple(paper_rgb) == (236, 233, 224):
        paper_rgb = (228, 122, 46)
        if size == (768, 1024):
            size = (768, 384)
    elif dtype == "plaque" and tuple(paper_rgb) == (236, 233, 224):
        paper_rgb = (46, 36, 22)
        if size == (768, 1024):
            size = (768, 576)

    explicit_lines = [str(ln) for ln in lines] if lines else []
    if not explicit_lines and dtype in ("notice", "form"):
        print(
            f"[DOCUMENT_TEXTURE_WARNING] generate_document_texture('{title}', doc_type='{dtype}') "
            "called without explicit lines=[...]; rendering neutral ruled lines instead of domain-specific copy."
        )

    w, h = int(size[0]), int(size[1])
    img = PILImage.new("RGB", (w, h), tuple(int(c) for c in paper_rgb))
    draw = ImageDraw.Draw(img)

    # Subtle deterministic paper fiber variation
    rng = random.Random(hash(title) & 0xFFFFFFFF)
    for _ in range(min(1800, (w * h) // 350)):
        px = rng.randrange(0, w)
        py = rng.randrange(0, h)
        delta = rng.randint(-9, 7)
        c = tuple(max(0, min(255, int(ch) + delta)) for ch in paper_rgb)
        draw.point((px, py), fill=c)

    def _load_font(px_size: int, bold: bool = False):
        candidates = (
            [
                "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
                "/usr/share/fonts/liberation/LiberationSans-Bold.ttf",
            ]
            if bold
            else [
                "/usr/share/fonts/TTF/DejaVuSansMono.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
                "/usr/share/fonts/TTF/DejaVuSans.ttf",
            ]
        )
        for fp in candidates:
            if os.path.exists(fp):
                try:
                    return ImageFont.truetype(fp, px_size)
                except Exception:
                    continue
        try:
            return ImageFont.load_default(size=px_size)
        except TypeError:
            return ImageFont.load_default()

    def _fit_font(text: str, start_px: int, max_width_px: int, bold: bool = False, min_px: int = 14):
        px = int(start_px)
        font = _load_font(px, bold=bold)
        while px > min_px and draw.textlength(text, font=font) > max_width_px:
            px -= 2
            font = _load_font(px, bold=bold)
        return font

    def _wrap_line(text: str, font, max_width_px: int) -> list[str]:
        s = str(text or "").strip()
        if not s:
            return [""]
        if set(s) == {"_"} and len(s) > 3:
            return [s]
        words = s.split()
        out_lines = []
        cur = ""
        for word in words:
            cand = f"{cur} {word}" if cur else word
            if cur and draw.textlength(cand, font=font) > max_width_px:
                out_lines.append(cur)
                cur = word
            else:
                cur = cand
        if cur:
            out_lines.append(cur)
        return out_lines or [""]

    ink = (24, 26, 28)
    faint_rule = (150, 152, 150)
    margin = max(24, w // 14)

    if dtype == "tag":
        hole_r = min(40, max(14, min(w, h) // 12))
        draw.rectangle([10, 10, w - 10, h - 10], outline=ink, width=4)
        draw.ellipse([28, h // 2 - hole_r, 28 + 2 * hole_r, h // 2 + hole_r], fill=(45, 45, 45), outline=ink, width=4)
        text_x = 28 + 2 * hole_r + 24
        max_tag_w = max(120, w - text_x - 24)
        title_txt = str(title).upper()
        font_hdr = _fit_font(title_txt, max(24, min(h // 9, w // 14)), max_tag_w, bold=True, min_px=14)
        sub_px = min(24, max(16, min(w, h) // 16))
        font_sub = _load_font(sub_px, bold=False)
        draw.text((text_x, h // 4), title_txt, fill=ink, font=font_hdr)
        body_lines = explicit_lines or ["ITEM TAG"]
        y = h // 2 + 10
        step = max(24, sub_px + 10)
        for ln in body_lines[:3]:
            for wln in _wrap_line(str(ln), font_sub, max_tag_w):
                if y + step > h - 16:
                    break
                draw.text((text_x, y), wln, fill=ink, font=font_sub)
                y += step
    elif dtype == "plaque":
        brass_gold = (204, 168, 86)
        brass_dim = (138, 112, 54)
        outer_m = max(18, margin // 2)
        draw.rectangle([outer_m, outer_m, w - outer_m, h - outer_m], outline=brass_gold, width=6)
        draw.rectangle([outer_m + 12, outer_m + 12, w - outer_m - 12, h - outer_m - 12], outline=brass_dim, width=2)

        inner_w = max(160, w - 2 * (outer_m + 36))
        title_txt = str(title).upper()
        font_hdr = _fit_font(title_txt, max(28, w // 18), inner_w, bold=True, min_px=14)
        tb = draw.textbbox((0, 0), title_txt, font=font_hdr)
        tw = tb[2] - tb[0]
        th = tb[3] - tb[1]
        tx = (w - tw) // 2 - tb[0]
        ty = outer_m + 42 - tb[1]
        draw.text((tx, ty), title_txt, fill=brass_gold, font=font_hdr)

        div_y = outer_m + 42 + th + 24
        draw.line([(outer_m + 48, div_y), (w - outer_m - 48, div_y)], fill=brass_gold, width=3)

        body_px = max(20, w // 28)
        font_body = _load_font(body_px, bold=False)
        y = div_y + 32
        line_step = max(34, body_px + 12)
        if explicit_lines:
            for ln in explicit_lines:
                for wln in _wrap_line(ln, font_body, inner_w):
                    if y + line_step > h - outer_m - 30:
                        break
                    lb = draw.textbbox((0, 0), wln, font=font_body)
                    lw = lb[2] - lb[0]
                    draw.text(((w - lw) // 2 - lb[0], y), wln, fill=brass_gold, font=font_body)
                    y += line_step
                y += 8
        else:
            for frac in (0.65, 0.45, 0.55):
                if y + 28 > h - outer_m - 30:
                    break
                half = int((inner_w * frac) / 2)
                draw.line([(w // 2 - half, y), (w // 2 + half, y)], fill=brass_dim, width=2)
                y += 38
    elif dtype == "notice":
        box_m = margin // 2
        draw.rectangle([box_m, box_m, w - box_m, h - box_m], outline=ink, width=6)
        banner_h = max(96, h // 8)
        draw.rectangle([box_m, box_m, w - box_m, box_m + banner_h], fill=(32, 36, 40))
        title_txt = str(title).upper()
        banner_inner_w = max(160, (w - 2 * box_m) - 36)
        font_hdr = _fit_font(title_txt, max(28, w // 20), banner_inner_w, bold=True, min_px=14)
        tb = draw.textbbox((0, 0), title_txt, font=font_hdr)
        tw = tb[2] - tb[0]
        th = tb[3] - tb[1]
        tx = box_m + max(18, ((w - 2 * box_m) - tw) // 2 - tb[0])
        ty = box_m + max(12, (banner_h - th) // 2 - tb[1])
        draw.text((tx, ty), title_txt, fill=(242, 240, 232), font=font_hdr)

        body_px = max(20, w // 32)
        font_body = _load_font(body_px, bold=False)
        body_w = max(160, w - 2 * margin)
        line_step = max(34, body_px + 12)
        y = box_m + banner_h + 44
        footer_y = h - margin - 44
        if explicit_lines:
            for ln in explicit_lines:
                for wln in _wrap_line(str(ln), font_body, body_w):
                    if y + line_step > footer_y - 16:
                        break
                    draw.text((margin, y), wln, fill=ink, font=font_body)
                    y += line_step
                y += 12
        else:
            # Neutral ruled placeholder bars (never inject scene-mismatched boilerplate)
            while y + 36 < footer_y - 24:
                draw.line([(margin, y), (w - margin, y)], fill=faint_rule, width=2)
                y += 40

        draw.line([(margin, footer_y), (w - margin, footer_y)], fill=ink, width=2)
        if footer:
            footer_txt = str(footer).upper()
            font_ftr = _fit_font(footer_txt, max(16, w // 40), body_w, bold=True, min_px=12)
            draw.text((margin, footer_y + 12), footer_txt, fill=ink, font=font_ftr)
    else:
        # Generic printed form / document
        title_txt = str(title).upper()
        box_w = max(160, w - 2 * margin)
        draw.rectangle([margin, margin, w - margin, margin + 74], outline=ink, width=3)
        font_hdr = _fit_font(title_txt, max(22, w // 28), box_w - 32, bold=True, min_px=12)
        hb = draw.textbbox((0, 0), title_txt, font=font_hdr)
        hy = margin + max(10, (74 - (hb[3] - hb[1])) // 2 - hb[1])
        draw.text((margin + 16, hy), title_txt, fill=ink, font=font_hdr)

        body_px = max(16, w // 42)
        font_body = _load_font(body_px, bold=False)
        y = margin + 104
        sig_y = h - 110
        for ln in explicit_lines:
            s = str(ln).strip()
            if set(s) == {"_"} and len(s) > 3:
                if y + 38 < sig_y - 24:
                    draw.line([(margin, y + 18), (w - margin, y + 18)], fill=ink, width=2)
                y += 38
            elif s:
                for wln in _wrap_line(s, font_body, box_w):
                    if y + 34 >= sig_y - 24:
                        break
                    draw.text((margin, y), wln, fill=ink, font=font_body)
                    y += 34
                y += 6
            else:
                y += 28
        # Ruled filler lines + bottom signature block
        while y < h - 180:
            draw.line([(margin, y), (w - margin, y)], fill=faint_rule, width=1)
            y += 34
        draw.line([(margin, sig_y), (w - margin, sig_y)], fill=ink, width=3)
        draw.text((margin, sig_y + 10), "AUTHORIZED SIGNATURE", fill=ink, font=font_body)
        date_w = int(draw.textlength("DATE", font=font_body))
        draw.text((w - margin - date_w, sig_y + 10), "DATE", fill=ink, font=font_body)

    img.save(out_path, format="PNG")
    return out_path


def printed_paper_mat(name: str, texture_path: str, rough: float = 0.78):
    """Creates a matte paper/cardstock material mapped with a generated document PNG."""
    m = textured_mat(name, diffuse_path=texture_path, scale=(1.0, 1.0, 1.0), box_projection=False)
    m["is_full_bleed_decal"] = True
    if getattr(m, "node_tree", None):
        for n in m.node_tree.nodes:
            if hasattr(n, "extension"):
                n.extension = "EXTEND"
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Roughness"].default_value = float(rough)
        bsdf.inputs["Metallic"].default_value = 0.0
    return m


def add_institutional_metal_chair(
    name: str,
    loc,
    rotation_z: float = 0.0,
    frame_mat=None,
    seat_mat=None,
    coll=None,
    face_target=None,
):
    """Builds an ergonomic tubular-steel institutional chair grounded at floor Z with seat pan at Z+0.46m."""
    if coll is None:
        coll = bpy.data.collections.get("04_Furniture") or bpy.context.collection

    x, y, z = float(loc[0]), float(loc[1]), float(loc[2])
    root = add_empty(name, (x, y, z), coll=coll)
    root.rotation_euler = (0.0, 0.0, math.radians(float(rotation_z)))
    if face_target is not None:
        orient_to_face(root, face_target)

    if frame_mat is None:
        m_frame = mat(f"{name}_SteelTubeMat", (0.21, 0.23, 0.24, 1.0), rough=0.44, metal=0.78)
        apply_architectural_weathering(m_frame, floor_z=z, ceiling_z=z + 0.86, grime_strength=0.28, scuff_roughness=0.14)
    else:
        m_frame = frame_mat
    if seat_mat is None:
        m_seat = mat(f"{name}_VinylSeatMat", (0.12, 0.13, 0.14, 1.0), rough=0.58, metal=0.04)
        apply_architectural_weathering(m_seat, floor_z=z + 0.35, ceiling_z=z + 0.86, grime_strength=0.24, scuff_roughness=0.12)
    else:
        m_seat = seat_mat
    m_glide = mat(f"{name}_RubberGlideMat", (0.04, 0.04, 0.04, 1.0), rough=0.85, metal=0.0)

    seat_w, seat_d, seat_h = 0.45, 0.44, 0.46
    seat_t = 0.036
    leg_r = 0.013
    lx, ly = seat_w / 2.0 - 0.03, seat_d / 2.0 - 0.03

    # 4 tubular legs + floor glides
    for idx, (px, py) in enumerate(((-lx, -ly), (lx, -ly), (-lx, ly), (lx, ly)), start=1):
        cylinder(f"{name}_Leg_{idx}", (px, py, (seat_h - seat_t) / 2.0), leg_r, seat_h - seat_t, m_frame, parent=root, coll=coll)
        cylinder(f"{name}_Glide_{idx}", (px, py, 0.008), leg_r * 1.25, 0.016, m_glide, parent=root, coll=coll)

    # Under-seat steel apron rails
    cube(f"{name}_Apron_Front", (0.0, ly, seat_h - seat_t - 0.018), (seat_w - 0.05, 0.022, 0.024), m_frame, parent=root, coll=coll)
    cube(f"{name}_Apron_Rear", (0.0, -ly, seat_h - seat_t - 0.018), (seat_w - 0.05, 0.022, 0.024), m_frame, parent=root, coll=coll)
    cube(f"{name}_SeatPan", (0.0, 0.0, seat_h - seat_t / 2.0), (seat_w, seat_d, seat_t), m_seat, parent=root, coll=coll)

    # Rear uprights (-Y is canonical front in scene_lib / glTF so orient_to_face() aims -Y at target; +Y is backrest)
    back_top_z = 0.84
    upright_h = back_top_z - seat_h + 0.04
    for side_lbl, px in (("L", -lx), ("R", lx)):
        cylinder(
            f"{name}_BackUpright_{side_lbl}",
            (px, ly + 0.01, seat_h + upright_h / 2.0 - 0.02),
            leg_r,
            upright_h,
            m_frame,
            parent=root,
            coll=coll,
        )
    cube(f"{name}_BackrestPad", (0.0, ly + 0.012, 0.72), (seat_w - 0.03, 0.032, 0.21), m_seat, parent=root, coll=coll)

    root["seat_pan_z"] = round(z + seat_h, 3)
    root["directional"] = True
    root["front_axis"] = "-Y"
    root["entity_kind"] = "floor_standing"
    return root



def add_interrogation_table(
    name: str,
    loc=(0.0, 0.0, 0.0),
    rotation_z: float = 0.0,
    size=(1.50, 0.85, 0.75),
    top_mat=None,
    frame_mat=None,
    coll=None,
    bolt_to_floor: bool = True,
):
    """Builds a heavy steel-trimmed institutional interrogation/holding table with top at Z+size[2]."""
    if coll is None:
        coll = bpy.data.collections.get("04_Furniture") or bpy.context.collection

    x, y, z = float(loc[0]), float(loc[1]), float(loc[2])
    tw, td, th = float(size[0]), float(size[1]), float(size[2])
    root = add_empty(name, (x, y, z), coll=coll)
    root.rotation_euler = (0.0, 0.0, math.radians(float(rotation_z)))

    if top_mat is None:
        m_top = mat(f"{name}_LaminateTopMat", (0.16, 0.175, 0.185, 1.0), rough=0.50, metal=0.14)
        apply_architectural_weathering(m_top, floor_z=z, ceiling_z=z + th + 0.05, grime_strength=0.24, scuff_roughness=0.14)
    else:
        m_top = top_mat
    if frame_mat is None:
        m_frame = mat(f"{name}_SteelFrameMat", (0.23, 0.25, 0.27, 1.0), rough=0.42, metal=0.80)
        apply_architectural_weathering(m_frame, floor_z=z, ceiling_z=z + th, grime_strength=0.30, scuff_roughness=0.14)
    else:
        m_frame = frame_mat

    top_t = 0.038
    leg_w = 0.045
    apron_h = 0.055
    cube(f"{name}_TopSlab", (0.0, 0.0, th - top_t / 2.0), (tw, td, top_t), m_top, parent=root, coll=coll, unwrap=True)
    # Brushed steel bumper edge bands
    band_t = 0.008
    cube(f"{name}_Edge_N", (0.0, td / 2.0 + band_t / 2.0, th - top_t / 2.0), (tw + 2 * band_t, band_t, top_t), m_frame, parent=root, coll=coll)
    cube(f"{name}_Edge_S", (0.0, -td / 2.0 - band_t / 2.0, th - top_t / 2.0), (tw + 2 * band_t, band_t, top_t), m_frame, parent=root, coll=coll)
    cube(f"{name}_Edge_E", (tw / 2.0 + band_t / 2.0, 0.0, th - top_t / 2.0), (band_t, td, top_t), m_frame, parent=root, coll=coll)
    cube(f"{name}_Edge_W", (-tw / 2.0 - band_t / 2.0, 0.0, th - top_t / 2.0), (band_t, td, top_t), m_frame, parent=root, coll=coll)

    # Steel apron + 4 heavy square tubular legs
    lx, ly = tw / 2.0 - 0.07, td / 2.0 - 0.07
    cube(f"{name}_Apron_N", (0.0, ly, th - top_t - apron_h / 2.0), (tw - 0.14, 0.025, apron_h), m_frame, parent=root, coll=coll)
    cube(f"{name}_Apron_S", (0.0, -ly, th - top_t - apron_h / 2.0), (tw - 0.14, 0.025, apron_h), m_frame, parent=root, coll=coll)
    leg_h = th - top_t
    for idx, (px, py) in enumerate(((-lx, -ly), (lx, -ly), (-lx, ly), (lx, ly)), start=1):
        cube(f"{name}_Leg_{idx}", (px, py, leg_h / 2.0), (leg_w, leg_w, leg_h), m_frame, parent=root, coll=coll)
        if bolt_to_floor:
            cube(f"{name}_FloorFlange_{idx}", (px, py, 0.005), (leg_w + 0.04, leg_w + 0.04, 0.010), m_frame, parent=root, coll=coll)

    # Central tie-down ring / shackle loop recessed on tabletop if bolted institutional table
    if bolt_to_floor:
        cylinder(f"{name}_CenterAnchorPlate", (0.0, 0.0, th + 0.002), 0.038, 0.004, m_frame, parent=root, coll=coll)

    try:
        bpy.context.view_layer.update()
    except Exception:
        pass
    root["surface_top_z"] = round(z + th, 3)
    root["entity_kind"] = "floor_standing"
    return root



def _is_backless_seat_object(c_obj) -> bool:
    """Returns True for backless seats (stools, benches, ottomans, poufs) without a backrest."""
    if c_obj is None:
        return False
    texts = [
        str(getattr(c_obj, "name", "") or "").lower(),
        str(c_obj.get("asset_file") or "").lower() if hasattr(c_obj, "get") else "",
        str(c_obj.get("furniture_role") or "").lower() if hasattr(c_obj, "get") else "",
    ] + [
        str(getattr(ch, "name", "") or "").lower()
        for ch in getattr(c_obj, "children_recursive", [])
    ]
    joined = " ".join(t for t in texts if t)
    if any(bk in joined for bk in ("backrest", "back_rest", "chairback", "chair_back", "headrest")):
        return False
    return any(kw in joined for kw in ("stool", "bench", "ottoman", "pouf"))


def _measure_chair_seat_pan_z(c_obj, top_z: float) -> float | None:
    """Measure backed-chair seat cushion top Z from upward-facing central mesh polygons."""
    ctx = getattr(bpy, "context", None)
    if ctx is None or not hasattr(ctx, "evaluated_depsgraph_get") or top_z <= 0.45:
        return None
    try:
        depsgraph = ctx.evaluated_depsgraph_get()
        if depsgraph is None:
            return None
        cx = float(c_obj.matrix_world.translation.x)
        cy = float(c_obj.matrix_world.translation.y)
        max_z = min(0.65, top_z - 0.15)
        if max_z < 0.25:
            return None
        up_polys = []
        for node in [c_obj] + list(getattr(c_obj, "children_recursive", [])):
            if getattr(node, "type", None) != "MESH":
                continue
            eval_obj = node.evaluated_get(depsgraph)
            eval_mesh = eval_obj.to_mesh()
            try:
                mw = eval_obj.matrix_world
                rot3 = mw.to_3x3()
                for poly in eval_mesh.polygons:
                    wn = (rot3 @ poly.normal).normalized()
                    if wn.z > 0.80:
                        wc = mw @ poly.center
                        if abs(wc.x - cx) < 0.18 and abs(wc.y - cy) < 0.18 and 0.25 <= wc.z <= max_z:
                            up_polys.append((float(wc.z), float(poly.area)))
            finally:
                eval_obj.to_mesh_clear()
        if len(up_polys) < 4:
            return None
        area_by_bin: dict[float, float] = {}
        for z_val, area_val in up_polys:
            z_bin = round(z_val * 100.0) / 100.0
            area_by_bin[z_bin] = area_by_bin.get(z_bin, 0.0) + area_val
        return float(max(area_by_bin.items(), key=lambda kv: kv[1])[0])
    except Exception:
        return None


def bind_zone_furniture(zone_empty, chair_obj=None, surface_obj=None):
    """Stamps explicit chair_object, surface_object, and seat_pan_z onto an Action Zone Empty for director_setup.py."""
    z_obj = bpy.data.objects.get(zone_empty) if isinstance(zone_empty, str) else zone_empty
    if z_obj is None:
        return None
    if chair_obj is not None:
        c_obj = bpy.data.objects.get(chair_obj) if isinstance(chair_obj, str) else chair_obj
        if c_obj is not None:
            z_obj["chair_object"] = c_obj.name
            if c_obj.get("seat_pan_z") is not None:
                z_obj["seat_pan_z"] = float(c_obj["seat_pan_z"])
            else:
                top_z = get_object_top_z(c_obj)
                bot_z = get_object_bottom_z(c_obj)
                if _is_backless_seat_object(c_obj) and 0.32 <= top_z <= 0.98:
                    est_pan = top_z
                else:
                    meas_pan = _measure_chair_seat_pan_z(c_obj, top_z)
                    if meas_pan is not None:
                        est_pan = meas_pan
                    elif "office_chair" in str(c_obj.get("asset_file") or "").lower():
                        est_pan = bot_z + (top_z - bot_z) * 0.39
                    else:
                        est_pan = bot_z + min(0.50, max(0.42, (top_z - bot_z) * 0.52))
                z_obj["seat_pan_z"] = round(float(est_pan), 3)
    if surface_obj is not None:
        s_obj = bpy.data.objects.get(surface_obj) if isinstance(surface_obj, str) else surface_obj
        if s_obj is not None:
            z_obj["surface_object"] = s_obj.name
    return z_obj


def register_dynamic_prop(prop_id: str, root_obj, default_hidden: bool = False, coll=None):
    """Registers a movable story hero prop under '08_Dynamic_Props' so director_setup.py can keyframe it per beat."""
    clean_id = str(prop_id or "").strip().lstrip("$").upper()
    obj = bpy.data.objects.get(root_obj) if isinstance(root_obj, str) else root_obj
    if obj is None or not clean_id:
        return obj

    dyn_coll = coll or bpy.data.collections.get("08_Dynamic_Props")
    if dyn_coll is None:
        dyn_coll = bpy.data.collections.new("08_Dynamic_Props")
        bpy.context.scene.collection.children.link(dyn_coll)

    # Relink root object and its recursive children into 08_Dynamic_Props
    for member in [obj] + list(obj.children_recursive):
        for existing_c in list(member.users_collection):
            if existing_c.name != "_Prototypes" and existing_c != dyn_coll:
                existing_c.objects.unlink(member)
        if member.name not in dyn_coll.objects:
            dyn_coll.objects.link(member)
        if default_hidden:
            member.hide_render = True
            member.hide_viewport = True

    canonical_name = f"Prop_{clean_id}"
    if obj.name != canonical_name and bpy.data.objects.get(canonical_name) is None:
        obj.name = canonical_name
    obj["prop_id"] = clean_id
    obj["is_movable_prop"] = True
    obj["default_hidden"] = bool(default_hidden)
    if obj.get("entity_kind") not in ("wall_mounted", "ceiling_mounted"):
        obj["entity_kind"] = "hero_prop"
    return obj


def _wrap_material_for_camera_passthrough(mat_obj):
    """Idempotently wraps a Blender material's Surface output with Light Path: Is Camera Ray
    gated by dot(Geometry.Incoming, Object.inward_normal) < -0.02 -> Transparent BSDF.

    Interior camera rays, GI diffuse/glossy bounce rays, shadow rays, and two-way mirror
    reflection rays (Is Camera Ray == 0) evaluate the original opaque shader unchanged.
    """
    if mat_obj is None or not getattr(mat_obj, "use_nodes", False) or getattr(mat_obj, "node_tree", None) is None:
        return False
    nt = mat_obj.node_tree
    if nt.nodes.get("Overlord_CameraPassthrough_Mix") is not None:
        return True

    out_node = None
    for n in nt.nodes:
        if getattr(n, "bl_idname", "") == "ShaderNodeOutputMaterial" or getattr(n, "type", "") == "OUTPUT_MATERIAL":
            out_node = n
            if getattr(n, "is_active_output", True):
                break
    if out_node is None:
        return False

    surf_in = out_node.inputs["Surface"] if "Surface" in out_node.inputs else None
    if surf_in is None:
        return False

    orig_socket = None
    for lk in list(nt.links):
        if getattr(lk, "to_socket", None) == surf_in:
            orig_socket = lk.from_socket
            nt.links.remove(lk)
            break
    if orig_socket is None:
        for n in nt.nodes:
            if n != out_node and hasattr(n, "outputs") and "BSDF" in n.outputs:
                orig_socket = n.outputs["BSDF"]
                break
    if orig_socket is None:
        return False

    geom = nt.nodes.new("ShaderNodeNewGeometry")
    attr = nt.nodes.new("ShaderNodeAttribute")
    if hasattr(attr, "attribute_type"):
        attr.attribute_type = "OBJECT"
    attr.attribute_name = "inward_normal"

    dot_node = nt.nodes.new("ShaderNodeVectorMath")
    dot_node.operation = "DOT_PRODUCT"
    nt.links.new(geom.outputs["Incoming"], dot_node.inputs[0])
    nt.links.new(attr.outputs["Vector"], dot_node.inputs[1])

    lt_node = nt.nodes.new("ShaderNodeMath")
    lt_node.operation = "LESS_THAN"
    lt_node.inputs[1].default_value = -0.02
    nt.links.new(dot_node.outputs["Value"], lt_node.inputs[0])

    lp_node = nt.nodes.new("ShaderNodeLightPath")
    mul_node = nt.nodes.new("ShaderNodeMath")
    mul_node.operation = "MULTIPLY"
    nt.links.new(lp_node.outputs["Is Camera Ray"], mul_node.inputs[0])
    nt.links.new(lt_node.outputs["Value"], mul_node.inputs[1])

    transp_node = nt.nodes.new("ShaderNodeBsdfTransparent")
    transp_node.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)

    mix_node = nt.nodes.new("ShaderNodeMixShader")
    mix_node.name = "Overlord_CameraPassthrough_Mix"
    nt.links.new(mul_node.outputs["Value"], mix_node.inputs["Fac"])
    nt.links.new(orig_socket, mix_node.inputs[1])
    nt.links.new(transp_node.outputs["BSDF"], mix_node.inputs[2])
    nt.links.new(mix_node.outputs["Shader"], surf_in)
    return True


def enable_camera_backface_passthrough(shell_objs=None, room_center=None) -> list[str]:
    """Configures perimeter walls and ceiling as 'breakaway walls' for outside cameras.

    Stamps per-mesh `inward_normal` custom properties on perimeter shell/trim meshes and wraps
    their materials with an `Is Camera Ray * (dot(Incoming, inward_normal) < -0.02)` Transparent BSDF
    passthrough. Cameras backed outside a perimeter wall or ceiling see cleanly into the room,
    while interior bounce lighting, shadows, and two-way mirror reflections remain 100% sealed.
    """
    try:
        bpy.context.view_layer.update()
    except Exception:
        pass

    all_interior_meshes = []
    for o in bpy.data.objects:
        if getattr(o, "type", "") != "MESH":
            continue
        cnames = [getattr(c, "name", "").lower() for c in getattr(o, "users_collection", []) or []]
        if any("07_exterior" in cn or "prototype" in cn or cn.startswith("_") for cn in cnames):
            continue
        all_interior_meshes.append(o)

    if not all_interior_meshes and not shell_objs:
        return []

    xs, ys, zs = [], [], []
    for o in all_interior_meshes:
        for corner in o.bound_box:
            wv = o.matrix_world @ mathutils.Vector(corner)
            xs.append(wv.x)
            ys.append(wv.y)
            zs.append(wv.z)
    min_x = min(xs) if xs else -2.5
    max_x = max(xs) if xs else 2.5
    min_y = min(ys) if ys else -2.5
    max_y = max(ys) if ys else 2.5
    min_z = min(zs) if zs else 0.0
    max_z = max(zs) if zs else 3.0

    if room_center is None:
        rc = ((min_x + max_x) / 2.0, (min_y + max_y) / 2.0, (min_z + max_z) / 2.0)
    else:
        rc = (float(room_center[0]), float(room_center[1]), float(room_center[2]))

    explicit_mode = shell_objs is not None
    if explicit_mode:
        candidates = []
        for item in shell_objs:
            obj = bpy.data.objects.get(item) if isinstance(item, str) else item
            if obj is None:
                continue
            for m in ([obj] + list(getattr(obj, "children_recursive", []) or [])):
                if getattr(m, "type", "") == "MESH" and m not in candidates:
                    candidates.append(m)
    else:
        trim_tokens = ("baseboard", "crown", "wainscot", "molding_", "chairrail", "dado")
        candidates = []
        for m in all_interior_meshes:
            cnames = [getattr(c, "name", "").lower() for c in getattr(m, "users_collection", []) or []]
            ek = resolve_entity_kind(m)
            nl = m.name.lower()
            has_inward = False
            curr = m
            while curr is not None:
                if hasattr(curr, "get") and curr.get("inward_normal") is not None:
                    has_inward = True
                    break
                curr = getattr(curr, "parent", None)
            w_cat = str(m.get("wall_category", "") if hasattr(m, "get") else "").lower()
            is_shell_cand = (
                ek == "shell"
                or has_inward
                or any("01_shell" in cn for cn in cnames)
                or w_cat == "molding_rail"
                or (any("02_architecture" in cn for cn in cnames) and any(tok in nl for tok in trim_tokens))
            )
            if is_shell_cand:
                candidates.append(m)

    configured_names = []
    wrapped_materials = set()
    wall_normals = {
        "North": [0.0, -1.0, 0.0],
        "South": [0.0, 1.0, 0.0],
        "East": [-1.0, 0.0, 0.0],
        "West": [1.0, 0.0, 0.0],
    }

    for m in candidates:
        nl = m.name.lower()
        if any(f_kw in nl for f_kw in ("floor", "ground", "rug", "carpet")):
            continue

        preset_inward = None
        curr = m
        while curr is not None:
            raw_in = curr.get("inward_normal") if hasattr(curr, "get") else None
            if raw_in is not None and len(raw_in) >= 3:
                vx, vy, vz = float(raw_in[0]), float(raw_in[1]), float(raw_in[2])
                vlen = math.sqrt(vx * vx + vy * vy + vz * vz)
                if vlen > 1e-5:
                    preset_inward = [vx / vlen, vy / vlen, vz / vlen]
                    break
            curr = getattr(curr, "parent", None)

        wv_pts = [m.matrix_world @ mathutils.Vector(c) for c in m.bound_box]
        ox0, ox1 = min(p.x for p in wv_pts), max(p.x for p in wv_pts)
        oy0, oy1 = min(p.y for p in wv_pts), max(p.y for p in wv_pts)
        oz0, oz1 = min(p.z for p in wv_pts), max(p.z for p in wv_pts)
        dx, dy, dz = ox1 - ox0, oy1 - oy0, oz1 - oz0

        if not explicit_mode and dz < 0.35 and oz1 <= min_z + 0.25:
            continue

        inward = preset_inward
        if inward is None:
            sup_wall = str(m.get("support_object", "") if hasattr(m, "get") else "")
            if sup_wall in wall_normals:
                inward = wall_normals[sup_wall]
            elif any(ck in nl for ck in ("ceiling", "troffer", "tbar")) or (dz < 0.45 and oz0 >= max_z - 0.45 and dx > 0.4 and dy > 0.4):
                inward = [0.0, 0.0, -1.0]
            else:
                d_n = abs(max_y - oy1)
                d_s = abs(oy0 - min_y)
                d_e = abs(max_x - ox1)
                d_w = abs(ox0 - min_x)
                if dx >= dy * 1.2 and min(d_n, d_s) < 0.45:
                    inward = [0.0, -1.0, 0.0] if d_n <= d_s else [0.0, 1.0, 0.0]
                elif dy >= dx * 1.2 and min(d_e, d_w) < 0.45:
                    inward = [-1.0, 0.0, 0.0] if d_e <= d_w else [1.0, 0.0, 0.0]
                elif min(d_n, d_s, d_e, d_w) < 0.35:
                    m_d = min(d_n, d_s, d_e, d_w)
                    if m_d == d_n:
                        inward = [0.0, -1.0, 0.0]
                    elif m_d == d_s:
                        inward = [0.0, 1.0, 0.0]
                    elif m_d == d_e:
                        inward = [-1.0, 0.0, 0.0]
                    else:
                        inward = [1.0, 0.0, 0.0]
                elif explicit_mode:
                    mcx, mcy = (ox0 + ox1) / 2.0, (oy0 + oy1) / 2.0
                    vx, vy = rc[0] - mcx, rc[1] - mcy
                    if abs(vx) >= abs(vy):
                        inward = [1.0 if vx >= 0 else -1.0, 0.0, 0.0]
                    else:
                        inward = [0.0, 1.0 if vy >= 0 else -1.0, 0.0]

        if inward is None:
            continue

        m["inward_normal"] = [float(inward[0]), float(inward[1]), float(inward[2])]
        if getattr(m, "data", None) is not None and hasattr(m.data, "materials"):
            if len(m.data.materials) == 0:
                m.data.materials.append(mat("ShellDefaultMat", (0.72, 0.72, 0.70, 1.0), rough=0.80))
            for slot_mat in m.data.materials:
                if slot_mat is not None and id(slot_mat) not in wrapped_materials:
                    _wrap_material_for_camera_passthrough(slot_mat)
                    wrapped_materials.add(id(slot_mat))
        configured_names.append(m.name)

    scene = getattr(bpy.context, "scene", None)
    if scene is not None and hasattr(scene, "cycles") and hasattr(scene.cycles, "transparent_max_bounces"):
        try:
            scene.cycles.transparent_max_bounces = max(int(scene.cycles.transparent_max_bounces), 12)
        except Exception:
            pass

    return configured_names


def _aim_camera_euler(loc: tuple[float, float, float], target: tuple[float, float, float]) -> tuple[float, float, float]:
    """Computes standard Blender (-Z forward, +Y up) Euler XYZ rotation pointing from `loc` to `target`."""
    dx = float(target[0]) - float(loc[0])
    dy = float(target[1]) - float(loc[1])
    dz = float(target[2]) - float(loc[2])
    horiz = math.sqrt(dx * dx + dy * dy)
    if horiz < 1e-6 and abs(dz) < 1e-6:
        return (math.radians(90.0), 0.0, 0.0)
    yaw = math.atan2(dx, dy)
    pitch = math.pi / 2.0 + math.atan2(dz, max(horiz, 1e-6))
    return (pitch, 0.0, -yaw)


def build_room_shell_from_spec(
    set_spec="set_spec.json",
    wall_mat=None,
    floor_mat=None,
    ceiling_mat=None,
    wall_thickness: float = 0.15,
    apertures: list | None = None,
    enable_breakaway: bool = True,
) -> dict:
    """Deterministically scaffolds the room shell, optional doorway apertures, action-zone/hero-prop
    06_Markers Empties, master wide/reverse cameras, and camera-ray backface passthrough from `set_spec`.

    Args:
        set_spec: Either a parsed `SetSpec` dict or a path to `set_spec.json`.
        wall_mat: Optional Blender material for perimeter walls (created if None).
        floor_mat: Optional Blender material for the floor slab (created if None).
        ceiling_mat: Optional Blender material for the ceiling slab (created if None).
        wall_thickness: Perimeter wall/slab thickness in meters (default 0.15m).
        apertures: Optional list of doorway/opening dicts, e.g.
            `[{"wall": "East", "offset": 1.2, "width": 0.95, "height": 2.15, "door_style": "commercial_steel"}]`.
        enable_breakaway: When True (default), enables `enable_camera_backface_passthrough()` on shell meshes.

    Returns:
        Dict with keys `dimensions_m`, `collections`, `shell_objects`, `zone_markers`, `hero_prop_markers`, `cameras`.
    """
    if isinstance(set_spec, dict):
        spec = set_spec
    else:
        spec_path = str(set_spec or os.environ.get("OVERLORD_SET_SPEC_PATH") or "set_spec.json")
        if not os.path.isfile(spec_path):
            env_spec = os.environ.get("OVERLORD_SET_SPEC_PATH", "")
            if env_spec and os.path.isfile(env_spec):
                spec_path = env_spec
        with open(spec_path, "r", encoding="utf-8") as f:
            spec = json.load(f)

    colls = setup_collections()
    shell_coll = colls["01_Shell"]
    arch_coll = colls["02_Architecture"]
    cam_coll = colls["05_Camera"]
    marker_coll = colls["06_Markers"]

    raw_dims = spec.get("dimensions_m") or [5.0, 6.0, 3.0]
    room_w = float(raw_dims[0])
    room_l = float(raw_dims[1]) if len(raw_dims) > 1 else 6.0
    room_h = float(raw_dims[2]) if len(raw_dims) > 2 else 3.0
    wt = max(0.05, float(wall_thickness))

    w_mat = wall_mat or mat("Shell_Wall_Mat", (0.52, 0.55, 0.52, 1.0), rough=0.82)
    f_mat = floor_mat or mat("Shell_Floor_Mat", (0.28, 0.28, 0.27, 1.0), rough=0.78)
    c_mat = ceiling_mat or mat("Shell_Ceiling_Mat", (0.78, 0.78, 0.76, 1.0), rough=0.88)

    shell_objs = []
    floor_obj = cube(
        "Floor",
        (0.0, 0.0, -wt / 2.0),
        (room_w + 2.0 * wt, room_l + 2.0 * wt, wt),
        f_mat,
        coll=shell_coll,
        entity_kind="shell",
    )
    shell_objs.append(floor_obj)

    ceil_type = str(spec.get("ceiling_type", "") or "").lower()
    if ceiling_mat is None and any(tok in ceil_type for tok in ("drop", "tile", "acoustic", "troffer")):
        ceil_obj = add_drop_tile_ceiling("Ceiling_DropGrid", room_w, room_l, room_h, coll=shell_coll)
    else:
        ceil_obj = cube(
            "Ceiling",
            (0.0, 0.0, room_h + wt / 2.0),
            (room_w + 2.0 * wt, room_l + 2.0 * wt, wt),
            c_mat,
            coll=shell_coll,
            entity_kind="shell",
        )
        ceil_obj["inward_normal"] = [0.0, 0.0, -1.0]
    shell_objs.append(ceil_obj)

    spec_text = (
        f"{spec.get('set_id', '')} {spec.get('layout_blueprint', '')} {spec.get('description', '')}"
    ).lower()
    default_door_style = (
        "commercial_steel"
        if any(k in spec_text for k in ("interrogation", "holding", "customs", "prison", "cell", "warehouse", "industrial", "hospital", "bunker"))
        else "classic"
    )

    resolved_apertures = apertures if apertures is not None else (spec.get("apertures") if isinstance(spec.get("apertures"), list) else [])
    ap_by_wall: dict[str, dict] = {}
    for ap in resolved_apertures:
        if isinstance(ap, dict) and ap.get("wall"):
            w_key = str(ap["wall"]).strip().capitalize()
            if w_key in ("North", "South", "East", "West") and w_key not in ap_by_wall:
                ap_by_wall[w_key] = ap

    wall_defs = [
        ("North", (0.0, room_l / 2.0 + wt / 2.0), room_w + 2.0 * wt, "X", [0.0, -1.0, 0.0], (0.0, room_l / 2.0)),
        ("South", (0.0, -room_l / 2.0 - wt / 2.0), room_w + 2.0 * wt, "X", [0.0, 1.0, 0.0], (0.0, -room_l / 2.0)),
        ("East", (room_w / 2.0 + wt / 2.0, 0.0), room_l, "Y", [-1.0, 0.0, 0.0], (room_w / 2.0, 0.0)),
        ("West", (-room_w / 2.0 - wt / 2.0, 0.0), room_l, "Y", [1.0, 0.0, 0.0], (-room_w / 2.0, 0.0)),
    ]

    for w_name, (cx, cy), span_len, span_axis, in_norm, (ix, iy) in wall_defs:
        ap = ap_by_wall.get(w_name)
        if not ap:
            dims = (span_len, wt, room_h) if span_axis == "X" else (wt, span_len, room_h)
            w_obj = cube(
                f"{w_name}_Wall",
                (cx, cy, room_h / 2.0),
                dims,
                w_mat,
                coll=shell_coll,
                entity_kind="shell",
            )
            w_obj["inward_normal"] = list(in_norm)
            shell_objs.append(w_obj)
            continue

        op_w = min(float(ap.get("width", 0.95)), span_len - 0.30)
        op_h = min(float(ap.get("height", 2.15)), room_h - 0.15)
        max_off = max(0.0, span_len / 2.0 - op_w / 2.0 - 0.15)
        off = max(-max_off, min(max_off, float(ap.get("offset", 0.0))))

        s_min = -span_len / 2.0
        s_max = span_len / 2.0
        ap_min = off - op_w / 2.0
        ap_max = off + op_w / 2.0

        left_len = ap_min - s_min
        right_len = s_max - ap_max
        lintel_h = room_h - op_h

        if left_len > 0.02:
            s_mid = (s_min + ap_min) / 2.0
            loc = (s_mid, cy, room_h / 2.0) if span_axis == "X" else (cx, s_mid, room_h / 2.0)
            dims = (left_len, wt, room_h) if span_axis == "X" else (wt, left_len, room_h)
            p_left = cube(f"{w_name}_Wall_LeftPier", loc, dims, w_mat, coll=shell_coll, entity_kind="shell")
            p_left["inward_normal"] = list(in_norm)
            shell_objs.append(p_left)

        if right_len > 0.02:
            s_mid = (ap_max + s_max) / 2.0
            loc = (s_mid, cy, room_h / 2.0) if span_axis == "X" else (cx, s_mid, room_h / 2.0)
            dims = (right_len, wt, room_h) if span_axis == "X" else (wt, right_len, room_h)
            p_right = cube(f"{w_name}_Wall_RightPier", loc, dims, w_mat, coll=shell_coll, entity_kind="shell")
            p_right["inward_normal"] = list(in_norm)
            shell_objs.append(p_right)

        if lintel_h > 0.02:
            loc = (off, cy, op_h + lintel_h / 2.0) if span_axis == "X" else (cx, off, op_h + lintel_h / 2.0)
            dims = (op_w, wt, lintel_h) if span_axis == "X" else (wt, op_w, lintel_h)
            lintel = cube(f"{w_name}_Wall_Lintel", loc, dims, w_mat, coll=shell_coll, entity_kind="shell")
            lintel["inward_normal"] = list(in_norm)
            shell_objs.append(lintel)

        if str(ap.get("type", "door")).lower() == "door":
            door_loc = (off, iy, 0.0) if span_axis == "X" else (ix, off, 0.0)
            d_style = str(ap.get("door_style") or default_door_style)
            add_door(
                ap.get("name") or f"Door_{w_name}",
                door_loc,
                normal=tuple(in_norm),
                opening_size=(op_w, op_h),
                wall_thickness=wt,
                door_style=d_style,
                coll=arch_coll,
            )

    facing_map = {"north": 0.0, "east": 90.0, "south": 180.0, "west": 270.0}
    zone_objs = {}
    zones = spec.get("zones", []) if isinstance(spec.get("zones"), list) else []
    for idx, z in enumerate(zones):
        if not isinstance(z, dict):
            continue
        zid = str(z.get("id", "")).strip()
        if not zid:
            continue
        existing = bpy.data.objects.get(zid)
        if existing is not None:
            zone_objs[zid] = existing
            continue
        if isinstance(z.get("location"), (list, tuple)) and len(z["location"]) >= 3:
            z_loc = (float(z["location"][0]), float(z["location"][1]), float(z["location"][2]))
        else:
            zid_low = zid.lower()
            if "detective" in zid_low or ("north" in zid_low and "seat" in zid_low):
                z_loc = (0.0, min(0.85, room_l * 0.16), 0.0)
            elif "suspect" in zid_low or ("south" in zid_low and "seat" in zid_low):
                z_loc = (0.0, -min(0.85, room_l * 0.16), 0.0)
            elif "standing_over" in zid_low or "beside_table" in zid_low:
                z_loc = (-min(0.85, room_w * 0.18), min(0.65, room_l * 0.12), 0.0)
            elif "corner" in zid_low:
                z_loc = (-room_w * 0.34, room_l * 0.34, 0.0)
            elif "door" in zid_low:
                z_loc = (room_w * 0.34, -room_l * 0.22, 0.0)
            else:
                angle = (2.0 * math.pi * idx) / max(len(zones), 1)
                z_loc = (math.cos(angle) * room_w * 0.22, math.sin(angle) * room_l * 0.22, 0.0)

        f_raw = z.get("facing", "south")
        if isinstance(f_raw, (int, float)):
            f_deg = float(f_raw)
        else:
            f_deg = facing_map.get(str(f_raw).strip().lower(), 180.0)
        posture = str(z.get("posture", "standing")).strip().lower()
        tags = ["seated", "chair", "table"] if posture == "seated" else ["standing", "floor"]
        z_empty = add_empty(
            zid,
            z_loc,
            coll=marker_coll,
            is_action_zone=True,
            snap_name=zid,
            facing_deg=f_deg,
            footprint_radius=0.45,
            archetype_tags=tags,
            role=f"{posture} ({z.get('furniture', '')})".strip(),
            entity_kind="action_zone",
        )
        zone_objs[zid] = z_empty

    prop_objs = {}
    hero_props = spec.get("hero_props", []) if isinstance(spec.get("hero_props"), list) else []
    for p_idx, hp in enumerate(hero_props):
        if not isinstance(hp, dict):
            continue
        pid = str(hp.get("id", "")).strip()
        if not pid:
            continue
        placement = hp.get("placement") if isinstance(hp.get("placement"), dict) else {}
        p_type = str(placement.get("type", "surface")).strip().lower()
        if p_type == "held":
            continue
        existing = bpy.data.objects.get(pid)
        if existing is not None:
            prop_objs[pid] = existing
            continue
        ref_zone = zone_objs.get(str(placement.get("zone", "")))
        if ref_zone is not None:
            base_x, base_y, _ = ref_zone.location
            spread_x = ((p_idx % 3) - 1) * 0.18
            pz = 0.76 if p_type == "surface" else 0.0
            py = base_y * 0.45 if p_type == "surface" else base_y
            p_loc = (base_x + spread_x, py, pz)
        else:
            p_loc = (((p_idx % 3) - 1) * 0.22, 0.0, 0.76 if p_type == "surface" else 0.0)

        p_empty = add_empty(
            pid,
            p_loc,
            coll=marker_coll,
            is_hero_prop=True,
            prop_id=pid,
            role=str(hp.get("role", "prop")),
            placement_type=p_type,
            entity_kind="hero_prop",
        )
        prop_objs[pid] = p_empty

    cam_objs = {}
    eye_z = min(1.68, max(1.45, room_h * 0.56))
    cam_specs = [
        ("CAM_master_wide", (-room_w * 0.38, -room_l * 0.38, eye_z), (0.0, 0.15, 1.15), 24.0),
        ("CAM_master_reverse", (room_w * 0.38, room_l * 0.38, eye_z), (0.0, -0.15, 1.15), 24.0),
    ]
    for cname, cloc, ctgt, clens in cam_specs:
        c_obj = bpy.data.objects.get(cname)
        if c_obj is None:
            c_data = bpy.data.cameras.new(cname)
            c_data.lens = clens
            c_obj = bpy.data.objects.new(cname, c_data)
            c_obj.location = cloc
            c_obj.rotation_euler = _aim_camera_euler(cloc, ctgt)
            link_to_coll(c_obj, cam_coll)
        cam_objs[cname] = c_obj

    scene = getattr(bpy.context, "scene", None)
    if scene is not None and getattr(scene, "camera", None) is None and "CAM_master_wide" in cam_objs:
        scene.camera = cam_objs["CAM_master_wide"]

    if enable_breakaway:
        enable_camera_backface_passthrough(room_center=(0.0, 0.0, room_h / 2.0))

    return {
        "dimensions_m": [room_w, room_l, room_h],
        "collections": colls,
        "shell_objects": shell_objs,
        "zone_markers": zone_objs,
        "hero_prop_markers": prop_objs,
        "cameras": cam_objs,
    }





