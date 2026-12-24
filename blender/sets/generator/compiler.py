"""Deterministic Blender scene compiler for SolvedBlueprint JSON.

Invoked inside headless Blender:
    blender -b --factory-startup -P compiler.py -- solved_blueprint.json output.blend [compile_report.json] [--cycles]

Constructs the full scene cleanly using `scene_lib.py` primitives, catalog GLBs,
parametric architecture modules, `06_Markers` Empties, `08_Dynamic_Props`,
motivated lighting, and master/plan cameras with zero LLM-authored Python.
"""

from __future__ import annotations

import json
import math
import os
import sys

import bpy
import mathutils

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import hero_codegen  # noqa: E402
import scene_lib  # noqa: E402
from solver import infer_semantic_material_params, resolve_surface_style_spec  # noqa: E402


def _aim_euler(cam_loc, target_loc):
    vec = mathutils.Vector(target_loc) - mathutils.Vector(cam_loc)
    return vec.to_track_quat("-Z", "Y").to_euler()


def _build_shell_surface_mat(
    name: str,
    rgb,
    default_rgb: tuple[float, float, float],
    style: str,
    surface: str,
    room_dims: tuple[float, float, float] = (6.0, 7.0, 3.0),
    pbr_textures: dict[str, str] | None = None,
):
    """Builds a PBR-textured or procedural EEVEE-Next surface material from palette.wall_style / floor_style."""
    spec = resolve_surface_style_spec(style, surface)
    rgba = _srgb_rgba(rgb, default_rgb)
    if isinstance(pbr_textures, dict) and pbr_textures.get("diffuse") and os.path.isfile(str(pbr_textures["diffuse"])):
        norm_p = str(pbr_textures["normal"]) if pbr_textures.get("normal") and os.path.isfile(str(pbr_textures["normal"])) else None
        rough_p = str(pbr_textures["roughness"]) if pbr_textures.get("roughness") and os.path.isfile(str(pbr_textures["roughness"])) else None
        del room_dims  # World-space geometry mapping keeps tiling uniform across walls, piers, and floors
        inv_tile = 1.0 / 1.5
        m = scene_lib.textured_mat(
            name,
            str(pbr_textures["diffuse"]),
            normal_path=norm_p,
            roughness_path=rough_p,
            scale=(inv_tile, inv_tile, inv_tile),
            box_projection=True,
            projection_blend=0.08,
            world_space=True,
        )
        pbr_spec = dict(spec)
        pbr_spec["shader"] = "pbr_textured"
        return m, pbr_spec

    shader = spec["shader"]
    rough = float(spec["roughness"])
    metal = float(spec["metallic"])
    bump_strength = float(spec["bump_strength"])
    pattern_scale = float(spec["pattern_scale"])

    if shader == "tile":
        mortar = (
            max(0.0, rgba[0] * 0.55),
            max(0.0, rgba[1] * 0.55),
            max(0.0, rgba[2] * 0.55),
            1.0,
        )
        # grouted_tile_mat reads TexCoord.Object (0..1 across scaled Floor/Wall cubes);
        # normalize tile_size_m by room span so floor tiles read at real ~0.35m scale.
        span_m = max(float(room_dims[0]), float(room_dims[1]), 1.0)
        return (
            scene_lib.grouted_tile_mat(
                name,
                tile_color=rgba,
                mortar_color=mortar,
                tile_size_m=max(0.02, pattern_scale / span_m),
                rough=rough,
                wear=0.22,
            ),
            spec,
        )

    if shader in ("wood_planks", "brick"):
        m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

        geom = nt.nodes.new("ShaderNodeNewGeometry")
        brick = nt.nodes.new("ShaderNodeTexBrick")
        brick.offset = 0.5
        brick.squash = 1.0
        if surface == "floor":
            vec_out = geom.outputs["Position"]
        else:
            # Map vertical walls (X-Z or Y-Z) onto 2D Brick coords (X+Y, Z) in meters
            sep = nt.nodes.new("ShaderNodeSeparateXYZ")
            add_xy = nt.nodes.new("ShaderNodeMath")
            add_xy.operation = "ADD"
            comb = nt.nodes.new("ShaderNodeCombineXYZ")
            nt.links.new(geom.outputs["Position"], sep.inputs["Vector"])
            nt.links.new(sep.outputs["X"], add_xy.inputs[0])
            nt.links.new(sep.outputs["Y"], add_xy.inputs[1])
            nt.links.new(add_xy.outputs["Value"], comb.inputs["X"])
            nt.links.new(sep.outputs["Z"], comb.inputs["Y"])
            vec_out = comb.outputs["Vector"]

        brick.inputs["Scale"].default_value = 1.0
        if shader == "wood_planks":
            is_floor = surface == "floor"
            brick.inputs["Brick Width"].default_value = 1.15 if is_floor else 0.90
            brick.inputs["Row Height"].default_value = 0.18 if is_floor else 2.20
            brick.inputs["Mortar Size"].default_value = 0.006
            brick.inputs["Mortar Smooth"].default_value = 0.15
            c2 = (max(0.0, rgba[0] * 0.92), max(0.0, rgba[1] * 0.91), max(0.0, rgba[2] * 0.90), 1.0)
            cm = (max(0.0, rgba[0] * 0.62), max(0.0, rgba[1] * 0.60), max(0.0, rgba[2] * 0.58), 1.0)
        else:
            brick.inputs["Brick Width"].default_value = 0.24
            brick.inputs["Row Height"].default_value = 0.08
            brick.inputs["Mortar Size"].default_value = 0.010
            brick.inputs["Mortar Smooth"].default_value = 0.20
            c2 = (max(0.0, rgba[0] * 0.86), max(0.0, rgba[1] * 0.86), max(0.0, rgba[2] * 0.86), 1.0)
            cm = (0.52, 0.50, 0.46, 1.0)
        brick.inputs["Color1"].default_value = rgba
        brick.inputs["Color2"].default_value = c2
        brick.inputs["Mortar"].default_value = cm
        nt.links.new(vec_out, brick.inputs["Vector"])
        nt.links.new(brick.outputs["Color"], bsdf.inputs["Base Color"])

        inv = nt.nodes.new("ShaderNodeMath")
        inv.operation = "SUBTRACT"
        inv.inputs[0].default_value = 1.0
        nt.links.new(brick.outputs["Fac"], inv.inputs[1])

        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = bump_strength
        bump.inputs["Distance"].default_value = 0.004
        nt.links.new(inv.outputs["Value"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
        return m, spec

    if shader == "stone_noise":
        m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

        geom = nt.nodes.new("ShaderNodeNewGeometry")
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = pattern_scale
        noise.inputs["Detail"].default_value = 5.0
        noise.inputs["Roughness"].default_value = 0.6
        nt.links.new(geom.outputs["Position"], noise.inputs["Vector"])

        mix_col = nt.nodes.new("ShaderNodeMix")
        mix_col.data_type = "RGBA"
        mix_col.blend_type = "MULTIPLY"
        mix_col.inputs["Factor"].default_value = 0.18
        mix_col.inputs[6].default_value = rgba
        nt.links.new(noise.outputs["Color"], mix_col.inputs[7])
        nt.links.new(mix_col.outputs[2], bsdf.inputs["Base Color"])

        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = bump_strength
        bump.inputs["Distance"].default_value = 0.003
        nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
        return m, spec

    return scene_lib.mat(name, rgba, rough=rough, metal=metal), spec


def _srgb_rgba(rgb, default=(0.5, 0.5, 0.5)):
    vals = list(rgb) if isinstance(rgb, (list, tuple)) and len(rgb) >= 3 else list(default)
    return (
        max(0.0, min(1.0, float(vals[0]))),
        max(0.0, min(1.0, float(vals[1]))),
        max(0.0, min(1.0, float(vals[2]))),
        1.0,
    )


def _create_beveled_box(name, loc, dims, mat_obj, coll, *, bevel_w=0.012, entity_kind="architecture"):
    obj = scene_lib.cube(name, loc, dims, mat_obj, coll=coll, entity_kind=entity_kind)
    try:
        bev = obj.modifiers.new(name="Bevel", type="BEVEL")
        bev.width = min(bevel_w, min(dims) * 0.15)
        bev.segments = 2
    except Exception:
        pass
    return obj


def _build_segmented_wall(
    wall_name: str,
    span_len: float,
    span_axis: str,
    wall_center_perp: float,
    room_h: float,
    wt: float,
    inward_normal: tuple[float, float, float],
    cutouts: list[dict],
    wall_mat,
    shell_coll,
    *,
    trim_mat=None,
) -> list:
    """Builds a perimeter wall segmented cleanly around openings and alcove cutouts (with baseboards)."""
    objs = []
    s_min = -span_len / 2.0
    s_max = span_len / 2.0

    def _add_baseboard(seg_name: str, mid_u: float, seg_len: float) -> None:
        if trim_mat is None or seg_len <= 0.08:
            return
        bb_d = 0.025
        bb_h = 0.10
        in_shift = wt * 0.5 + bb_d * 0.5
        if span_axis == "X":
            loc = (mid_u, wall_center_perp + inward_normal[1] * in_shift, bb_h * 0.5)
            dims = (seg_len, bb_d, bb_h)
        else:
            loc = (wall_center_perp + inward_normal[0] * in_shift, mid_u, bb_h * 0.5)
            dims = (bb_d, seg_len, bb_h)
        bb = scene_lib.cube(seg_name, loc, dims, trim_mat, coll=shell_coll, entity_kind="shell")
        objs.append(bb)

    # Sort non-overlapping cutouts along the wall span
    sorted_cuts = sorted(cutouts, key=lambda c: c["a"])
    cursor = s_min

    for idx, cut in enumerate(sorted_cuts):
        a = max(s_min, min(s_max, float(cut["a"])))
        b = max(a, min(s_max, float(cut["b"])))
        z0 = max(0.0, float(cut.get("z0", 0.0)))
        z1 = min(room_h, float(cut.get("z1", room_h)))

        # Left pier before cutout
        if a - cursor > 0.02:
            seg_len = a - cursor
            mid = (cursor + a) * 0.5
            loc = (mid, wall_center_perp, room_h * 0.5) if span_axis == "X" else (wall_center_perp, mid, room_h * 0.5)
            dims = (seg_len, wt, room_h) if span_axis == "X" else (wt, seg_len, room_h)
            p = scene_lib.cube(f"{wall_name}_Pier_{idx}", loc, dims, wall_mat, coll=shell_coll, entity_kind="shell")
            p["inward_normal"] = list(inward_normal)
            objs.append(p)
            _add_baseboard(f"{wall_name}_Baseboard_{idx}", mid, seg_len)

        cut_len = b - a
        if cut_len > 0.02:
            mid = (a + b) * 0.5
            # Sill below cutout
            if z0 > 0.02:
                loc = (mid, wall_center_perp, z0 * 0.5) if span_axis == "X" else (wall_center_perp, mid, z0 * 0.5)
                dims = (cut_len, wt, z0) if span_axis == "X" else (wt, cut_len, z0)
                sill = scene_lib.cube(f"{wall_name}_Sill_{idx}", loc, dims, wall_mat, coll=shell_coll, entity_kind="shell")
                sill["inward_normal"] = list(inward_normal)
                objs.append(sill)
                if z0 >= 0.14:
                    _add_baseboard(f"{wall_name}_SillBaseboard_{idx}", mid, cut_len)
            # Lintel above cutout
            lintel_h = room_h - z1
            if lintel_h > 0.02:
                loc = (mid, wall_center_perp, z1 + lintel_h * 0.5) if span_axis == "X" else (wall_center_perp, mid, z1 + lintel_h * 0.5)
                dims = (cut_len, wt, lintel_h) if span_axis == "X" else (wt, cut_len, lintel_h)
                lint = scene_lib.cube(f"{wall_name}_Lintel_{idx}", loc, dims, wall_mat, coll=shell_coll, entity_kind="shell")
                lint["inward_normal"] = list(inward_normal)
                objs.append(lint)

        cursor = max(cursor, b)

    # Trailing pier after last cutout
    if s_max - cursor > 0.02:
        seg_len = s_max - cursor
        mid = (cursor + s_max) * 0.5
        loc = (mid, wall_center_perp, room_h * 0.5) if span_axis == "X" else (wall_center_perp, mid, room_h * 0.5)
        dims = (seg_len, wt, room_h) if span_axis == "X" else (wt, seg_len, room_h)
        p = scene_lib.cube(f"{wall_name}_Pier_End", loc, dims, wall_mat, coll=shell_coll, entity_kind="shell")
        p["inward_normal"] = list(inward_normal)
        objs.append(p)
        _add_baseboard(f"{wall_name}_Baseboard_End", mid, seg_len)

    return objs


def _build_alcove_shell(alc: dict, wt: float, wall_mat, floor_mat, ceil_mat, shell_coll) -> list:
    """Builds the recessed alcove floor, ceiling, side walls, and back wall."""
    objs = []
    min_x, max_x, min_y, max_y = [float(v) for v in alc["bounds_xy"]]
    aw = max_x - min_x
    ad = max_y - min_y
    ah = float(alc["height_m"])
    cx = (min_x + max_x) * 0.5
    cy = (min_y + max_y) * 0.5
    aid = alc["id"]
    wall = alc["wall"]

    fl = scene_lib.cube(f"Alcove_{aid}_Floor", (cx, cy, -wt * 0.5), (aw + 2 * wt, ad + 2 * wt, wt), floor_mat, coll=shell_coll, entity_kind="shell")
    ce = scene_lib.cube(f"Alcove_{aid}_Ceiling", (cx, cy, ah + wt * 0.5), (aw + 2 * wt, ad + 2 * wt, wt), ceil_mat, coll=shell_coll, entity_kind="shell")
    ce["inward_normal"] = [0.0, 0.0, -1.0]
    objs.extend([fl, ce])

    if wall in ("north", "south"):
        # Left & right side walls + north/south back wall
        back_y = (max_y + wt * 0.5) if wall == "north" else (min_y - wt * 0.5)
        back_norm = [0.0, -1.0, 0.0] if wall == "north" else [0.0, 1.0, 0.0]
        bw = scene_lib.cube(f"Alcove_{aid}_Back", (cx, back_y, ah * 0.5), (aw + 2 * wt, wt, ah), wall_mat, coll=shell_coll, entity_kind="shell")
        bw["inward_normal"] = back_norm
        lw = scene_lib.cube(f"Alcove_{aid}_West", (min_x - wt * 0.5, cy, ah * 0.5), (wt, ad, ah), wall_mat, coll=shell_coll, entity_kind="shell")
        lw["inward_normal"] = [1.0, 0.0, 0.0]
        rw = scene_lib.cube(f"Alcove_{aid}_East", (max_x + wt * 0.5, cy, ah * 0.5), (wt, ad, ah), wall_mat, coll=shell_coll, entity_kind="shell")
        rw["inward_normal"] = [-1.0, 0.0, 0.0]
        objs.extend([bw, lw, rw])
    else:
        back_x = (max_x + wt * 0.5) if wall == "east" else (min_x - wt * 0.5)
        back_norm = [-1.0, 0.0, 0.0] if wall == "east" else [1.0, 0.0, 0.0]
        bw = scene_lib.cube(f"Alcove_{aid}_Back", (back_x, cy, ah * 0.5), (wt, ad + 2 * wt, ah), wall_mat, coll=shell_coll, entity_kind="shell")
        bw["inward_normal"] = back_norm
        sw = scene_lib.cube(f"Alcove_{aid}_South", (cx, min_y - wt * 0.5, ah * 0.5), (aw, wt, ah), wall_mat, coll=shell_coll, entity_kind="shell")
        sw["inward_normal"] = [0.0, 1.0, 0.0]
        nw = scene_lib.cube(f"Alcove_{aid}_North", (cx, max_y + wt * 0.5, ah * 0.5), (aw, wt, ah), wall_mat, coll=shell_coll, entity_kind="shell")
        nw["inward_normal"] = [0.0, -1.0, 0.0]
        objs.extend([bw, sw, nw])

    return objs


def _build_wing_shell(
    wing: dict,
    wt: float,
    wall_mat,
    floor_mat,
    ceil_mat,
    trim_mat,
    shell_coll,
    arch_coll,
    *,
    is_open_air: bool = False,
) -> list:
    """Builds an L-shape or secondary suite wing floor, optional ceiling, 3 outer walls, and optional doorway partition."""
    objs = []
    min_x, max_x, min_y, max_y = [float(v) for v in wing["bounds_xy"]]
    ww = max_x - min_x
    wd = max_y - min_y
    wh = float(wing["height_m"])
    cx = (min_x + max_x) * 0.5
    cy = (min_y + max_y) * 0.5
    wid = wing["id"]
    wall = wing["wall"]
    part_mode = str(wing.get("partition_mode") or "open").lower()
    door_w = float(wing.get("door_width_m") or 1.0)

    fl = scene_lib.cube(f"Wing_{wid}_Floor", (cx, cy, -wt * 0.5), (ww + 2 * wt, wd + 2 * wt, wt), floor_mat, coll=shell_coll, entity_kind="shell")
    objs.append(fl)
    if not is_open_air:
        ce = scene_lib.cube(f"Wing_{wid}_Ceiling", (cx, cy, wh + wt * 0.5), (ww + 2 * wt, wd + 2 * wt, wt), ceil_mat, coll=shell_coll, entity_kind="shell")
        ce["inward_normal"] = [0.0, 0.0, -1.0]
        objs.append(ce)

    if wall in ("north", "south"):
        back_y = (max_y + wt * 0.5) if wall == "north" else (min_y - wt * 0.5)
        back_norm = [0.0, -1.0, 0.0] if wall == "north" else [0.0, 1.0, 0.0]
        bw = scene_lib.cube(f"Wing_{wid}_Back", (cx, back_y, wh * 0.5), (ww + 2 * wt, wt, wh), wall_mat, coll=shell_coll, entity_kind="shell")
        bw["inward_normal"] = back_norm
        lw = scene_lib.cube(f"Wing_{wid}_West", (min_x - wt * 0.5, cy, wh * 0.5), (wt, wd, wh), wall_mat, coll=shell_coll, entity_kind="shell")
        lw["inward_normal"] = [1.0, 0.0, 0.0]
        rw = scene_lib.cube(f"Wing_{wid}_East", (max_x + wt * 0.5, cy, wh * 0.5), (wt, wd, wh), wall_mat, coll=shell_coll, entity_kind="shell")
        rw["inward_normal"] = [-1.0, 0.0, 0.0]
        objs.extend([bw, lw, rw])
        if part_mode == "doorway":
            seam_y = min_y if wall == "north" else max_y
            seam_norm = (0.0, -1.0, 0.0) if wall == "north" else (0.0, 1.0, 0.0)
            door_h = min(2.15, max(1.8, wh - 0.15))
            pier_w = max(0.10, (ww - door_w) * 0.5)
            p_l = scene_lib.cube(f"Wing_{wid}_PartL", (min_x + pier_w * 0.5, seam_y, wh * 0.5), (pier_w, wt, wh), wall_mat, coll=shell_coll, entity_kind="shell")
            p_l["inward_normal"] = list(seam_norm)
            p_r = scene_lib.cube(f"Wing_{wid}_PartR", (max_x - pier_w * 0.5, seam_y, wh * 0.5), (pier_w, wt, wh), wall_mat, coll=shell_coll, entity_kind="shell")
            p_r["inward_normal"] = list(seam_norm)
            objs.extend([p_l, p_r])
            if wh - door_h > 0.04:
                lint = scene_lib.cube(f"Wing_{wid}_PartLintel", (cx, seam_y, door_h + (wh - door_h) * 0.5), (door_w, wt, wh - door_h), wall_mat, coll=shell_coll, entity_kind="shell")
                lint["inward_normal"] = list(seam_norm)
                objs.append(lint)
            # Clean doorway casing
            scene_lib.cube(f"Wing_{wid}_DoorJambL", (cx - door_w * 0.5, seam_y, door_h * 0.5), (0.05, wt + 0.04, door_h), trim_mat, coll=arch_coll, entity_kind="architecture")
            scene_lib.cube(f"Wing_{wid}_DoorJambR", (cx + door_w * 0.5, seam_y, door_h * 0.5), (0.05, wt + 0.04, door_h), trim_mat, coll=arch_coll, entity_kind="architecture")
            scene_lib.cube(f"Wing_{wid}_DoorHead", (cx, seam_y, door_h), (door_w + 0.10, wt + 0.04, 0.06), trim_mat, coll=arch_coll, entity_kind="architecture")
    else:
        back_x = (max_x + wt * 0.5) if wall == "east" else (min_x - wt * 0.5)
        back_norm = [-1.0, 0.0, 0.0] if wall == "east" else [1.0, 0.0, 0.0]
        bw = scene_lib.cube(f"Wing_{wid}_Back", (back_x, cy, wh * 0.5), (wt, wd + 2 * wt, wh), wall_mat, coll=shell_coll, entity_kind="shell")
        bw["inward_normal"] = back_norm
        sw = scene_lib.cube(f"Wing_{wid}_South", (cx, min_y - wt * 0.5, wh * 0.5), (ww, wt, wh), wall_mat, coll=shell_coll, entity_kind="shell")
        sw["inward_normal"] = [0.0, 1.0, 0.0]
        nw = scene_lib.cube(f"Wing_{wid}_North", (cx, max_y + wt * 0.5, wh * 0.5), (ww, wt, wh), wall_mat, coll=shell_coll, entity_kind="shell")
        nw["inward_normal"] = [0.0, -1.0, 0.0]
        objs.extend([bw, sw, nw])
        if part_mode == "doorway":
            seam_x = min_x if wall == "east" else max_x
            seam_norm = (-1.0, 0.0, 0.0) if wall == "east" else (1.0, 0.0, 0.0)
            door_h = min(2.15, max(1.8, wh - 0.15))
            pier_w = max(0.10, (wd - door_w) * 0.5)
            p_s = scene_lib.cube(f"Wing_{wid}_PartS", (seam_x, min_y + pier_w * 0.5, wh * 0.5), (wt, pier_w, wh), wall_mat, coll=shell_coll, entity_kind="shell")
            p_s["inward_normal"] = list(seam_norm)
            p_n = scene_lib.cube(f"Wing_{wid}_PartN", (seam_x, max_y - pier_w * 0.5, wh * 0.5), (wt, pier_w, wh), wall_mat, coll=shell_coll, entity_kind="shell")
            p_n["inward_normal"] = list(seam_norm)
            objs.extend([p_s, p_n])
            if wh - door_h > 0.04:
                lint = scene_lib.cube(f"Wing_{wid}_PartLintel", (seam_x, cy, door_h + (wh - door_h) * 0.5), (wt, door_w, wh - door_h), wall_mat, coll=shell_coll, entity_kind="shell")
                lint["inward_normal"] = list(seam_norm)
                objs.append(lint)
            scene_lib.cube(f"Wing_{wid}_DoorJambS", (seam_x, cy - door_w * 0.5, door_h * 0.5), (wt + 0.04, 0.05, door_h), trim_mat, coll=arch_coll, entity_kind="architecture")
            scene_lib.cube(f"Wing_{wid}_DoorJambN", (seam_x, cy + door_w * 0.5, door_h * 0.5), (wt + 0.04, 0.05, door_h), trim_mat, coll=arch_coll, entity_kind="architecture")
            scene_lib.cube(f"Wing_{wid}_DoorHead", (seam_x, cy, door_h), (wt + 0.04, door_w + 0.10, 0.06), trim_mat, coll=arch_coll, entity_kind="architecture")

    return objs


def _build_window_assembly(
    op: dict,
    wt: float,
    trim_mat,
    is_night: bool,
    arch_coll,
    ext_coll,
    *,
    contrast: str = "balanced",
) -> None:
    oid = op["id"]
    tx, ty, sill_z = [float(v) for v in op["threshold_xyz"]]
    w = float(op["width_m"])
    h = float(op["height_m"])
    nx, ny, _ = [float(v) for v in op["inward_normal"]]
    yaw = scene_lib._wall_normal_yaw((nx, ny, 0.0))

    root = scene_lib.add_empty(f"Window_{oid}", (tx, ty, sill_z), coll=arch_coll)
    root.rotation_euler = (0.0, 0.0, yaw)
    root["entity_kind"] = "architecture"

    frame_t = 0.05
    frame_d = wt + 0.03
    # Bottom sill, top header, left/right jambs, center mullion
    scene_lib.cube(f"Win_{oid}_Sill", (0.0, -wt * 0.5, frame_t * 0.5), (w + 0.06, frame_d + 0.04, frame_t), trim_mat, parent=root, coll=arch_coll, entity_kind="architecture")
    scene_lib.cube(f"Win_{oid}_Header", (0.0, -wt * 0.5, h - frame_t * 0.5), (w + 0.06, frame_d, frame_t), trim_mat, parent=root, coll=arch_coll, entity_kind="architecture")
    scene_lib.cube(f"Win_{oid}_JambL", (-w * 0.5 + frame_t * 0.5, -wt * 0.5, h * 0.5), (frame_t, frame_d, h), trim_mat, parent=root, coll=arch_coll, entity_kind="architecture")
    scene_lib.cube(f"Win_{oid}_JambR", (w * 0.5 - frame_t * 0.5, -wt * 0.5, h * 0.5), (frame_t, frame_d, h), trim_mat, parent=root, coll=arch_coll, entity_kind="architecture")
    if w >= 1.3:
        scene_lib.cube(f"Win_{oid}_MullionC", (0.0, -wt * 0.5, h * 0.5), (frame_t * 0.7, frame_d * 0.85, h - frame_t), trim_mat, parent=root, coll=arch_coll, entity_kind="architecture")

    # Clean glass pane (shadow disabled so exterior/portal key passes cleanly)
    if op["kind"] == "two_way_mirror":
        g_mat = scene_lib.two_way_mirror_mat(f"TwoWayMirror_{oid}_Mat")
    else:
        g_mat = scene_lib.glass_mat(f"WindowGlass_{oid}_Mat", wet_glass=bool(op.get("wet_glass", False)))
    glass = scene_lib.cube(f"Win_{oid}_Glass", (0.0, -wt * 0.5, h * 0.5), (max(0.1, w - 2 * frame_t), 0.012, max(0.1, h - 2 * frame_t)), g_mat, parent=root, coll=arch_coll, entity_kind="architecture")
    try:
        glass.visible_shadow = False
    except Exception:
        pass

    if op["kind"] == "window":
        win_center = (tx - nx * (wt * 0.5), ty - ny * (wt * 0.5), sill_z + h * 0.5)
        scene_lib.add_window_backdrop(
            f"Backdrop_{oid}",
            win_center,
            (w, h),
            normal=(nx, ny, 0.0),
            is_night=is_night,
            distance=2.2 if is_night else 1.4,
            coll=ext_coll,
        )
        if is_night and contrast in ("dramatic_3_to_1", "noir"):
            for mname, target_emit in (("Mat_Backdrop_NightSky", 0.55), (f"Mat_Backdrop_{oid}_Backdrop", 0.95)):
                bmat = bpy.data.materials.get(mname)
                if bmat and bmat.use_nodes and bmat.node_tree:
                    for node in bmat.node_tree.nodes:
                        if node.type == "BSDF_PRINCIPLED" and "Emission Strength" in node.inputs:
                            node.inputs["Emission Strength"].default_value = min(
                                float(node.inputs["Emission Strength"].default_value), target_emit
                            )


_BAR_GRATE_TOKENS = (
    "bars",
    "cell_bar",
    "prison_bar",
    "jail_bar",
    "barred",
    "grate",
    "grille",
)


def _build_steel_bar_grate(
    parent_root: bpy.types.Object,
    prefix: str,
    span: float,
    height: float,
    perp_offset: float,
    bar_mat,
    arch_coll,
    *,
    long_x: bool = True,
) -> list[bpy.types.Object]:
    """Builds vertical steel prison bars with sill/mid/top rails and sliding door stile/lock."""
    objs: list[bpy.types.Object] = []

    def _p(u: float, v: float, z: float) -> tuple[float, float, float]:
        return (u, v, z) if long_x else (v, u, z)

    def _d(du: float, dv: float, dz: float) -> tuple[float, float, float]:
        return (du, dv, dz) if long_x else (dv, du, dz)

    # Bottom sill, mid tie bar, top header rail (no inward_normal so bars stay visible both ways)
    objs.append(scene_lib.cube(f"{prefix}_RailBot", _p(0.0, perp_offset, 0.025), _d(span, 0.06, 0.05), bar_mat, parent=parent_root, coll=arch_coll, entity_kind="architecture"))
    objs.append(scene_lib.cube(f"{prefix}_RailMid", _p(0.0, perp_offset, height * 0.45), _d(span, 0.045, 0.04), bar_mat, parent=parent_root, coll=arch_coll, entity_kind="architecture"))
    objs.append(scene_lib.cube(f"{prefix}_RailTop", _p(0.0, perp_offset, height - 0.035), _d(span, 0.06, 0.05), bar_mat, parent=parent_root, coll=arch_coll, entity_kind="architecture"))

    bar_h = max(0.2, height - 0.06)
    bar_zc = 0.03 + bar_h * 0.5
    u_start = -span * 0.5 + 0.09
    u_end = span * 0.5 - 0.09
    if u_end >= u_start:
        count = max(2, int(round((u_end - u_start) / 0.14)) + 1)
        for i in range(count):
            u = u_start + (u_end - u_start) * (i / max(1, count - 1))
            objs.append(
                scene_lib.cylinder(
                    f"{prefix}_Bar_{i:02d}",
                    _p(u, perp_offset, bar_zc),
                    0.018,
                    bar_h,
                    bar_mat,
                    parent=parent_root,
                    coll=arch_coll,
                    entity_kind="architecture",
                )
            )

    # Sliding-door vertical stile and lock plate
    u_door = -span * 0.5 + span * 0.35
    objs.append(scene_lib.cube(f"{prefix}_DoorStile", _p(u_door, perp_offset, height * 0.5), _d(0.05, 0.05, height), bar_mat, parent=parent_root, coll=arch_coll, entity_kind="architecture"))
    objs.append(scene_lib.cube(f"{prefix}_LockPlate", _p(u_door, perp_offset, min(1.05, height * 0.55)), _d(0.12, 0.07, 0.24), bar_mat, parent=parent_root, coll=arch_coll, entity_kind="architecture"))
    return objs


def _build_procedural_bunk_bed(
    pid: str,
    loc: tuple[float, float, float],
    dims: tuple[float, float, float],
    yaw_deg: float,
    ent_kind: str,
    frame_mat,
    target_coll,
) -> bpy.types.Object:
    """Builds a welded steel double bunk bed with integrated mattresses, pillows, guardrail, and flush ladder."""
    bw, bd, bh = max(0.7, float(dims[0])), max(0.6, float(dims[1])), max(1.25, float(dims[2]))
    base_z = float(loc[2])
    root = scene_lib.add_empty(pid, (loc[0], loc[1], base_z), coll=target_coll)
    root.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
    root["entity_kind"] = ent_kind

    long_x = bw >= bd
    length = bw if long_x else bd
    depth = bd if long_x else bw
    post_t = 0.045
    deck_t = 0.05
    matt_t = 0.14
    z_bot = min(0.40, bh * 0.24)
    z_top = min(1.32, bh * 0.76)

    def _p(u: float, v: float, z: float) -> tuple[float, float, float]:
        return (u, v, z) if long_x else (v, u, z)

    def _d(du: float, dv: float, dz: float) -> tuple[float, float, float]:
        return (du, dv, dz) if long_x else (dv, du, dz)

    def _box(suffix: str, u: float, v: float, z: float, du: float, dv: float, dz: float, mat):
        part = _create_beveled_box(f"{pid}_{suffix}", _p(u, v, z), _d(du, dv, dz), mat, target_coll, entity_kind=ent_kind)
        part.parent = root
        return part

    # 4 corner steel posts
    pu = max(0.05, length * 0.5 - post_t * 0.5)
    pv = max(0.05, depth * 0.5 - post_t * 0.5)
    for idx, (su, sv) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1))):
        _box(f"Post_{idx}", su * pu, sv * pv, bh * 0.5, post_t, post_t, bh, frame_mat)

    # Lower & upper steel deck frames + end rungs
    inner_l = max(0.2, length - post_t)
    inner_d = max(0.2, depth - post_t)
    _box("DeckBot", 0.0, 0.0, z_bot + deck_t * 0.5, inner_l, inner_d, deck_t, frame_mat)
    _box("DeckTop", 0.0, 0.0, z_top + deck_t * 0.5, inner_l, inner_d, deck_t, frame_mat)
    for end_name, su in (("Foot", -1.0), ("Head", 1.0)):
        _box(f"{end_name}RungBot", su * pu, 0.0, z_bot + 0.26, 0.03, inner_d, 0.035, frame_mat)
        _box(f"{end_name}RungTop", su * pu, 0.0, min(bh - 0.06, z_top + 0.24), 0.03, inner_d, 0.035, frame_mat)

    # Upper front (-Y) safety guardrail leaving foot-end ladder access open
    guard_len = max(0.3, length * 0.62)
    guard_u = length * 0.14
    guard_z = min(bh - 0.04, z_top + deck_t + 0.28)
    _box("GuardRail", guard_u, -pv, guard_z, guard_len, 0.032, 0.032, frame_mat)
    stanch_h = max(0.08, guard_z - (z_top + deck_t))
    for s_idx, su_off in enumerate((-guard_len * 0.35, guard_len * 0.35)):
        _box(f"GuardPost_{s_idx}", guard_u + su_off, -pv, z_top + deck_t + stanch_h * 0.5, 0.03, 0.03, stanch_h, frame_mat)

    # Mattresses & pillows
    matt_mat = scene_lib.mat(f"Bunk_{pid}_MattressMat", (0.48, 0.50, 0.49, 1.0), rough=0.88)
    pil_mat = scene_lib.mat(f"Bunk_{pid}_PillowMat", (0.78, 0.77, 0.73, 1.0), rough=0.92)
    matt_l = max(0.2, length - post_t * 2.0 - 0.02)
    matt_d = max(0.2, depth - post_t * 2.0 - 0.02)
    pil_w = min(0.52, max(0.2, depth - 0.18))
    pil_u = length * 0.5 - post_t - 0.22
    for lvl_name, z_deck in (("Bot", z_bot), ("Top", z_top)):
        m_zc = z_deck + deck_t + matt_t * 0.5
        _box(f"Mattress_{lvl_name}", 0.0, 0.0, m_zc, matt_l, matt_d, matt_t, matt_mat)
        _box(f"Pillow_{lvl_name}", pil_u, 0.0, z_deck + deck_t + matt_t + 0.05, 0.36, pil_w, 0.10, pil_mat)

    # Flush integrated side ladder on front (-Y) edge near foot end (-X)
    lad_u_c = -length * 0.5 + min(0.32, length * 0.24)
    lad_half = min(0.17, max(0.10, length * 0.10))
    lad_h = min(bh, z_top + deck_t + 0.06)
    v_lad = -depth * 0.5 + 0.0225
    _box("LadderRailL", lad_u_c - lad_half, v_lad, lad_h * 0.5, 0.032, 0.032, lad_h, frame_mat)
    _box("LadderRailR", lad_u_c + lad_half, v_lad, lad_h * 0.5, 0.032, 0.032, lad_h, frame_mat)
    for r_idx in range(4):
        rz = 0.30 + (max(0.45, z_top) - 0.30) * (r_idx / 3.0)
        _box(f"LadderRung_{r_idx}", lad_u_c, v_lad, rz, lad_half * 2.0, 0.028, 0.028, frame_mat)

    bpy.context.view_layer.update()
    bot_top = round(base_z + z_bot + deck_t + matt_t, 3)
    root["surface_top_z"] = bot_top
    root["seat_pan_z"] = bot_top
    return root


def _build_arch_module(mod: dict, room_h: float, palette: dict, arch_coll) -> bpy.types.Object:
    """Compiles a parameterized architectural module into clean reference-grade geometry."""
    mid = mod["id"]
    kind = mod["kind"]
    loc = mod["location_xyz"]
    w, d, h = [float(v) for v in mod["dims_m"]]
    yaw_rad = math.radians(float(mod["yaw_deg"]))

    rgb, rough, metal = infer_semantic_material_params(
        kind,
        f"{mid} {mod.get('notes', '')}",
        palette,
        explicit_tint=mod.get("material_tint"),
    )
    primary_mat = scene_lib.mat(f"Arch_{mid}_Mat", _srgb_rgba(rgb), rough=rough, metal=metal)
    trim_mat = scene_lib.mat(f"Arch_{mid}_Trim", _srgb_rgba(palette.get("trim_rgb", [0.42, 0.36, 0.30])), rough=0.42)
    dark_mat = scene_lib.mat(f"Arch_{mid}_Dark", (0.05, 0.05, 0.05, 1.0), rough=0.85)

    root = scene_lib.add_empty(mid, (loc[0], loc[1], 0.0), coll=arch_coll)
    root.rotation_euler = (0.0, 0.0, yaw_rad)
    root["entity_kind"] = "architecture"
    root["arch_kind"] = kind

    if kind == "fireplace":
        # Hearth + left/right surround piers + firebox + mantel shelf + upper chimney breast
        hearth_h = 0.08
        mantel_z = min(max(1.15, h), room_h - 0.5)
        _create_beveled_box(f"{mid}_Hearth", (0.0, -0.08, hearth_h * 0.5), (w + 0.16, d + 0.16, hearth_h), trim_mat, arch_coll).parent = root
        pier_w = max(0.18, w * 0.22)
        fb_h = mantel_z - 0.12 - hearth_h
        _create_beveled_box(f"{mid}_PierL", (-w * 0.5 + pier_w * 0.5, 0.0, hearth_h + fb_h * 0.5), (pier_w, d, fb_h), primary_mat, arch_coll).parent = root
        _create_beveled_box(f"{mid}_PierR", (w * 0.5 - pier_w * 0.5, 0.0, hearth_h + fb_h * 0.5), (pier_w, d, fb_h), primary_mat, arch_coll).parent = root
        _create_beveled_box(f"{mid}_FireboxBack", (0.0, d * 0.25, hearth_h + fb_h * 0.5), (w - 2 * pier_w + 0.04, d * 0.4, fb_h), dark_mat, arch_coll).parent = root
        mantel_d = d + 0.14
        mantel_y = -0.06
        mantel = _create_beveled_box(f"{mid}_Mantel", (0.0, mantel_y, mantel_z - 0.06), (w + 0.14, mantel_d, 0.12), trim_mat, arch_coll)
        mantel.parent = root
        breast_h = max(0.2, room_h - mantel_z)
        breast_d = max(0.18, d * 0.52)
        _create_beveled_box(f"{mid}_ChimneyBreast", (0.0, d * 0.5 - breast_d * 0.5, mantel_z + breast_h * 0.5), (w * 0.86, breast_d, breast_h), primary_mat, arch_coll).parent = root
        mantel_front_y = mantel_y - mantel_d * 0.5
        breast_front_y = d * 0.5 - breast_d
        root["surface_top_z"] = mantel_z
        root["mantel_shelf_local_y"] = [round(mantel_front_y, 4), round(breast_front_y - 0.015, 4)]

    elif kind == "bar_counter":
        base_h = max(0.75, h - 0.06)
        _create_beveled_box(f"{mid}_Body", (0.0, 0.0, base_h * 0.5), (w, d * 0.82, base_h), primary_mat, arch_coll).parent = root
        _create_beveled_box(f"{mid}_CounterTop", (0.0, -0.04, h - 0.03), (w + 0.08, d, 0.06), trim_mat, arch_coll).parent = root
        root["surface_top_z"] = h

    elif kind == "builtin_shelving":
        side_t = 0.04
        _create_beveled_box(f"{mid}_Back", (0.0, d * 0.45, h * 0.5), (w, 0.03, h), primary_mat, arch_coll).parent = root
        _create_beveled_box(f"{mid}_SideL", (-w * 0.5 + side_t * 0.5, 0.0, h * 0.5), (side_t, d, h), primary_mat, arch_coll).parent = root
        _create_beveled_box(f"{mid}_SideR", (w * 0.5 - side_t * 0.5, 0.0, h * 0.5), (side_t, d, h), primary_mat, arch_coll).parent = root
        num_shelves = max(2, min(6, int(round(h / 0.42))))
        for si in range(num_shelves):
            sz = (si + 1) * (h / float(num_shelves + 1))
            _create_beveled_box(f"{mid}_Shelf_{si}", (0.0, 0.0, sz), (w - 2 * side_t, d * 0.94, 0.03), trim_mat, arch_coll).parent = root
        _create_beveled_box(f"{mid}_Top", (0.0, 0.0, h - 0.02), (w, d, 0.04), trim_mat, arch_coll).parent = root
        root["surface_top_z"] = h

    elif kind == "booth_banquette":
        seat_h = min(0.48, h * 0.46)
        back_h = max(0.55, h - seat_h)
        _create_beveled_box(f"{mid}_Plinth", (0.0, 0.0, seat_h * 0.35), (w, d * 0.92, seat_h * 0.70), trim_mat, arch_coll).parent = root
        _create_beveled_box(f"{mid}_Seat", (0.0, -0.02, seat_h * 0.85), (w, d * 0.96, seat_h * 0.30), primary_mat, arch_coll).parent = root
        _create_beveled_box(f"{mid}_Backrest", (0.0, d * 0.38, seat_h + back_h * 0.5), (w, d * 0.24, back_h), primary_mat, arch_coll).parent = root
        root["seat_pan_z"] = round(seat_h, 3)

    elif kind == "column":
        plinth_h = 0.14
        _create_beveled_box(f"{mid}_Plinth", (0.0, 0.0, plinth_h * 0.5), (w * 1.15, d * 1.15, plinth_h), trim_mat, arch_coll).parent = root
        shaft = scene_lib.cylinder(f"{mid}_Shaft", (0.0, 0.0, h * 0.5), min(w, d) * 0.45, h, primary_mat, parent=root, coll=arch_coll, entity_kind="architecture")
        shaft["entity_kind"] = "architecture"

    elif kind == "partition_wall" and any(
        k in f"{mid} {mod.get('notes', '')}".lower()
        for k in _BAR_GRATE_TOKENS
    ):
        long_x = w >= d
        span = w if long_x else d
        bar_mat = scene_lib.mat(f"ArchBars_{mid}_Mat", (0.08, 0.09, 0.10, 1.0), rough=0.35, metal=0.85)
        _build_steel_bar_grate(root, f"{mid}_Grate", span, h, 0.0, bar_mat, arch_coll, long_x=long_x)
        root["surface_top_z"] = h

    elif kind == "partition_wall" and any(
        k in f"{mid} {mod.get('notes', '')}".lower()
        for k in (
            "glass",
            "window",
            "visitation",
            "observation",
            "half-glass",
            "half_glass",
            "mirror",
            "plexiglass",
            "acrylic",
            "glazed",
            "captain_partition",
            "office_partition",
            "booth_partition",
        )
    ):
        long_x = w >= d
        span = w if long_x else d
        thick = max(0.06, min(d if long_x else w, 0.18))
        kick_h = min(0.90, h * 0.45) if h >= 1.6 else 0.0
        if kick_h > 0.0:
            kick_dims = (span, thick, kick_h) if long_x else (thick, span, kick_h)
            _create_beveled_box(
                f"{mid}_KickWall",
                (0.0, 0.0, kick_h * 0.5),
                kick_dims,
                primary_mat,
                arch_coll,
                entity_kind="architecture",
            ).parent = root
        ft = 0.05
        gh = max(0.12, h - kick_h)
        gc_z = kick_h + gh * 0.5
        rail_dims = (span, thick + 0.02, ft) if long_x else (thick + 0.02, span, ft)
        _create_beveled_box(f"{mid}_RailBot", (0.0, 0.0, kick_h + ft * 0.5), rail_dims, trim_mat, arch_coll, entity_kind="architecture").parent = root
        _create_beveled_box(f"{mid}_RailTop", (0.0, 0.0, h - ft * 0.5), rail_dims, trim_mat, arch_coll, entity_kind="architecture").parent = root
        jamb_dims = (ft, thick + 0.02, gh) if long_x else (thick + 0.02, ft, gh)
        half_span = max(0.05, span * 0.5 - ft * 0.5)
        jamb_p1 = (-half_span, 0.0, gc_z) if long_x else (0.0, -half_span, gc_z)
        jamb_p2 = (half_span, 0.0, gc_z) if long_x else (0.0, half_span, gc_z)
        _create_beveled_box(f"{mid}_JambL", jamb_p1, jamb_dims, trim_mat, arch_coll, entity_kind="architecture").parent = root
        _create_beveled_box(f"{mid}_JambR", jamb_p2, jamb_dims, trim_mat, arch_coll, entity_kind="architecture").parent = root
        g_mat = scene_lib.glass_mat(f"ArchGlass_{mid}_Mat")
        glass_span = max(0.10, span - 2.0 * ft)
        glass_h = max(0.08, gh - 0.08)
        glass_dims = (glass_span, 0.016, glass_h) if long_x else (0.016, glass_span, glass_h)
        glass = scene_lib.cube(
            f"{mid}_Glass",
            (0.0, 0.0, kick_h + 0.04 + glass_h * 0.5),
            glass_dims,
            g_mat,
            parent=root,
            coll=arch_coll,
            entity_kind="glass_partition",
        )
        try:
            glass.visible_shadow = False
        except Exception:
            pass
        glass["entity_kind"] = "glass_partition"
        root["surface_top_z"] = kick_h if kick_h > 0.0 else h

    else:
        # partition_wall, platform_stage, overhead_bins, wainscoting
        z_base = (room_h - h) if kind == "overhead_bins" else 0.0
        mod_ek = "shell" if kind == "wainscoting" else "architecture"
        if kind == "wainscoting":
            root["entity_kind"] = "shell"
        _create_beveled_box(f"{mid}_Mass", (0.0, 0.0, z_base + h * 0.5), (w, d, h), primary_mat, arch_coll, entity_kind=mod_ek).parent = root
        root["surface_top_z"] = z_base + h

    return root


def _build_segmented_wainscoting(
    mod: dict,
    wall_def: tuple[str, float, str, float, tuple[float, float, float], str],
    room_w: float,
    room_d: float,
    room_h: float,
    wt: float,
    cutouts: list[dict],
    palette: dict,
    shell_coll,
    trim_mat,
) -> bpy.types.Object:
    """Builds wall-mounted wainscoting segmented cleanly around doors, low windows, alcoves, and wings."""
    mid = mod["id"]
    loc = [float(v) for v in mod["location_xyz"]]
    mw, md, mh = [float(v) for v in mod["dims_m"]]
    mh = min(mh, room_h)
    _wname, _span_len, span_axis, perp_coord, in_norm, _wkey = wall_def

    rgb, rough, metal = infer_semantic_material_params(
        "wainscoting",
        f"{mid} {mod.get('notes', '')}",
        palette,
        explicit_tint=mod.get("material_tint"),
    )
    primary_mat = scene_lib.mat(f"Arch_{mid}_Mat", _srgb_rgba(rgb), rough=rough, metal=metal)

    root = scene_lib.add_empty(mid, (loc[0], loc[1], 0.0), coll=shell_coll)
    root["entity_kind"] = "shell"
    root["arch_kind"] = "wainscoting"
    root["inward_normal"] = list(in_norm)
    root["surface_top_z"] = mh

    half_room_span = (room_w * 0.5) if span_axis == "X" else (room_d * 0.5)
    u_off = loc[0] if span_axis == "X" else loc[1]
    a0 = max(-half_room_span, u_off - mw * 0.5)
    b0 = min(half_room_span, u_off + mw * 0.5)
    if b0 - a0 <= 0.08:
        return root

    jamb_pad = 0.06
    intervals: list[tuple[float, float]] = [(a0, b0)]
    for cut in cutouts or []:
        if float(cut.get("z0", 0.0)) >= mh:
            continue
        ca = float(cut["a"]) - jamb_pad
        cb = float(cut["b"]) + jamb_pad
        if cb <= a0 or ca >= b0:
            continue
        next_intervals: list[tuple[float, float]] = []
        for ia, ib in intervals:
            if cb <= ia or ca >= ib:
                next_intervals.append((ia, ib))
            else:
                if ca > ia:
                    next_intervals.append((ia, ca))
                if cb < ib:
                    next_intervals.append((cb, ib))
        intervals = next_intervals

    in_shift = wt * 0.5 + md * 0.5
    panel_h = max(0.05, mh - 0.04) if mh >= 0.14 else mh
    cap_h = 0.04 if mh >= 0.14 else 0.0

    for idx, (sa, sb) in enumerate(intervals):
        seg_len = sb - sa
        if seg_len <= 0.08:
            continue
        mid_u = (sa + sb) * 0.5
        if span_axis == "X":
            wx = mid_u
            wy = perp_coord + in_norm[1] * in_shift
            p_dims = (seg_len, md, panel_h)
            c_dims = (seg_len + 0.01, md + 0.015, cap_h)
        else:
            wx = perp_coord + in_norm[0] * in_shift
            wy = mid_u
            p_dims = (md, seg_len, panel_h)
            c_dims = (md + 0.015, seg_len + 0.01, cap_h)

        lx = wx - loc[0]
        ly = wy - loc[1]
        panel = _create_beveled_box(
            f"{mid}_Panel_{idx}",
            (lx, ly, panel_h * 0.5),
            p_dims,
            primary_mat,
            shell_coll,
            entity_kind="shell",
        )
        panel["inward_normal"] = list(in_norm)
        panel.parent = root

        if cap_h > 0.0:
            cap = _create_beveled_box(
                f"{mid}_Cap_{idx}",
                (lx, ly, mh - cap_h * 0.5),
                c_dims,
                trim_mat,
                shell_coll,
                bevel_w=0.008,
                entity_kind="shell",
            )
            cap["inward_normal"] = list(in_norm)
            cap.parent = root

    return root


def _build_placement(p: dict, entity_objs: dict, colls: dict, palette: dict | None = None) -> bpy.types.Object:
    pid = p["id"]
    role = p["role"]
    target_coll = colls["08_Dynamic_Props"] if p["is_movable_prop"] else colls["04_Furniture"]

    loc = tuple(float(v) for v in p["location_xyz"])
    yaw_deg = float(p["yaw_deg"])
    scales = tuple(float(v) for v in p["scale_xyz"])
    dims = tuple(float(v) for v in p["dims_m"])
    is_trim_panel = any(
        tok in f"{pid} {p.get('label', '')}".lower()
        for tok in ("wainscot", "baseboard", "crown_molding", "wall_molding")
    )
    is_ceiling_mounted = p.get("anchor_mode") == "ceiling"
    is_wall_mounted = (
        not is_ceiling_mounted
        and (
            role == "wall_fixture"
            or (p.get("anchor_mode") == "wall" and (role == "practical_light" or loc[2] > 0.10))
        )
    )
    ent_kind = (
        "shell"
        if is_trim_panel
        else (
            "ceiling_mounted"
            if is_ceiling_mounted
            else (
                "wall_mounted"
                if is_wall_mounted
                else ("hero_prop" if role in ("hero_prop", "dynamic_prop") else "furniture")
            )
        )
    )

    if p["asset_id"]:
        obj = scene_lib.import_glb_asset(
            p["asset_id"],
            pid,
            loc,
            rotation_z=yaw_deg,
            scale=scales,
            collection_name=target_coll.name,
            entity_kind=ent_kind,
        )
        bpy.context.view_layer.update()
        xy_b = scene_lib.get_object_xy_bounds(obj)
        if xy_b is not None:
            cx = (xy_b[0] + xy_b[1]) * 0.5
            cy = (xy_b[2] + xy_b[3]) * 0.5
            obj.location.x += loc[0] - cx
            obj.location.y += loc[1] - cy
        if not p.get("surface_parent_id"):
            target_bot_z = (
                float(p["desired_bottom_z"])
                if "desired_bottom_z" in p
                else (loc[2] if is_wall_mounted else 0.0)
            )
            bot_z = scene_lib.get_object_bottom_z(obj)
            obj.location.z += target_bot_z - bot_z
        bpy.context.view_layer.update()
        try:
            obj["surface_top_z"] = scene_lib.get_object_top_z(obj)
        except Exception:
            pass
    else:
        rgb, rough, metal = infer_semantic_material_params(
            "",
            f"{pid} {p.get('label', '')}",
            palette,
            explicit_tint=p.get("material_tint"),
            role=role,
        )
        p_mat = scene_lib.mat(f"Proxy_{pid}_Mat", _srgb_rgba(rgb), rough=rough, metal=metal)
        bespoke_path = p.get("bespoke_script_path")
        obj = None
        if bespoke_path and os.path.isfile(str(bespoke_path)):
            trim_p_mat = scene_lib.mat(f"Proxy_{pid}_TrimMat", (0.72, 0.58, 0.30, 1.0), rough=0.35, metal=0.75)
            cand_root = scene_lib.add_empty(pid, (loc[0], loc[1], 0.0), coll=target_coll)
            cand_root["entity_kind"] = ent_kind
            ok_cg, err_cg = hero_codegen.execute_sandboxed_hero_builder(
                str(bespoke_path),
                cand_root,
                dims,
                p_mat,
                trim_p_mat,
                target_coll,
            )
            if ok_cg:
                bpy.context.view_layer.update()
                for ch in cand_root.children_recursive:
                    if getattr(ch, "type", "") == "MESH":
                        ch["entity_kind"] = ent_kind
                xy_b = scene_lib.get_object_xy_bounds(cand_root)
                bot_z = scene_lib.get_object_bottom_z(cand_root)
                top_z = scene_lib.get_object_top_z(cand_root)
                if xy_b is not None:
                    bw = max(0.005, xy_b[1] - xy_b[0])
                    bd = max(0.005, xy_b[3] - xy_b[2])
                    bh = max(0.005, top_z - bot_z)
                    max_ratio = max(bw / max(0.02, dims[0]), bd / max(0.02, dims[1]), bh / max(0.02, dims[2]))
                    if max_ratio > 1.35:
                        shrink = 1.0 / max_ratio
                        cand_root.scale = (shrink, shrink, shrink)
                        bpy.context.view_layer.update()
                        xy_b = scene_lib.get_object_xy_bounds(cand_root)
                        bot_z = scene_lib.get_object_bottom_z(cand_root)
                if xy_b is not None:
                    cx = (xy_b[0] + xy_b[1]) * 0.5
                    cy = (xy_b[2] + xy_b[3]) * 0.5
                    cand_root.location.x += loc[0] - cx
                    cand_root.location.y += loc[1] - cy
                if not p.get("surface_parent_id"):
                    target_bot_z = float(p["desired_bottom_z"]) if "desired_bottom_z" in p else loc[2]
                    cand_root.location.z += target_bot_z - bot_z
                cand_root.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
                bpy.context.view_layer.update()
                try:
                    cand_root["surface_top_z"] = scene_lib.get_object_top_z(cand_root)
                except Exception:
                    pass
                cand_root["bespoke_codegen"] = True
                obj = cand_root
            else:
                print(f"[Compiler] Bespoke codegen fallback for '{pid}': {err_cg}")
                try:
                    bpy.data.objects.remove(cand_root, do_unlink=True)
                except Exception:
                    pass

        if obj is None:
            base_z = float(p["desired_bottom_z"]) if "desired_bottom_z" in p else loc[2]
            if (
                "bunk" in f"{pid} {p.get('label', '')}".lower()
                and dims[2] >= 1.25
                and not any(tok in pid.lower() for tok in ("pillow", "ladder", "mattress", "blanket"))
            ):
                obj = _build_procedural_bunk_bed(
                    pid,
                    (loc[0], loc[1], base_z),
                    dims,
                    yaw_deg,
                    ent_kind,
                    p_mat,
                    target_coll,
                )
            elif p.get("proxy_shape") == "cylinder":
                obj = scene_lib.cylinder(
                    pid,
                    (loc[0], loc[1], base_z + dims[2] * 0.5),
                    max(dims[0], dims[1]) * 0.5,
                    dims[2],
                    p_mat,
                    coll=target_coll,
                    entity_kind=ent_kind,
                )
            else:
                obj = _create_beveled_box(
                    pid,
                    (loc[0], loc[1], base_z + dims[2] * 0.5),
                    dims,
                    p_mat,
                    target_coll,
                    entity_kind=ent_kind,
                )
            obj.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))

    obj["directional"] = bool(p.get("directional", False))
    obj["front_axis"] = str(p.get("front_axis") or "-Y")
    if p.get("directional"):
        obj["operator_face"] = obj["front_axis"]
    if p.get("is_desk"):
        obj["is_desk"] = True
        obj["operator_face"] = obj["front_axis"]
    if p.get("series_persists"):
        obj["series_persists"] = True

    if p.get("is_movable_prop"):
        scene_lib.register_dynamic_prop(p.get("prop_id") or pid, obj, default_hidden=False, coll=colls["08_Dynamic_Props"])

    entity_objs[pid] = obj
    return obj


def _is_exterior_light(obj) -> bool:
    if obj.name.startswith("Backdrop_"):
        return True
    return any("07_exterior" in c.name.lower() or "exterior" in c.name.lower() for c in getattr(obj, "users_collection", ()))


def _compile_lighting(solved: dict, light_coll) -> None:
    lighting = solved.get("lighting") or {}
    preset = str(lighting.get("preset") or "office_day")
    tod = str(lighting.get("time_of_day") or "day").lower()
    contrast = str(lighting.get("contrast_ratio") or "balanced").lower()
    is_night = tod in ("night", "dusk") or "night" in preset.lower()

    w, d, h = [float(v) for v in solved["dimensions_m"]]
    scene_lib.setup_cinematic_lighting(
        preset_name=preset,
        room_size=(w, d, h),
        target_loc=(0.0, 0.0, 1.0),
        is_night=is_night,
        coll=light_coll,
    )

    # Calibrate world ambient without blowing out night / high-contrast moods
    is_open_air = str(solved.get("enclosure_type") or "interior").lower() == "open_air"
    if is_night:
        amb_map = {
            "noir": ((0.02, 0.03, 0.06, 1.0), 0.08),
            "dramatic_3_to_1": ((0.03, 0.04, 0.08, 1.0), 0.14),
            "balanced": ((0.05, 0.06, 0.11, 1.0), 0.20),
        }
        amb_col, amb_str = amb_map.get(contrast, ((0.04, 0.05, 0.09, 1.0), 0.18))
        scene_lib.setup_world(color=amb_col, strength=amb_str)
    elif is_open_air:
        scene_lib.setup_world(color=(0.48, 0.62, 0.85, 1.0), strength=0.65)
    elif contrast in ("dramatic_3_to_1", "noir"):
        scene_lib.setup_world(color=(0.12, 0.14, 0.18, 1.0) if contrast == "noir" else (0.18, 0.20, 0.24, 1.0), strength=0.14 if contrast == "noir" else 0.25)

    if is_open_air:
        scene_lib.add_light(
            "Exterior_SunKey",
            type="SUN",
            location=(0.0, 0.0, max(6.0, h + 3.0)),
            rotation=(math.radians(48.0), 0.0, math.radians(-35.0)),
            energy=0.35 if is_night else 3.2,
            color=(0.45, 0.60, 0.95) if is_night else (1.0, 0.95, 0.86),
            coll=light_coll,
        )

    # Wire switchable Lighting_State_* collections if lighting_state_configs declared
    windows = [op for op in (solved.get("openings") or []) if op.get("kind") == "window"]
    tod_configs = list(lighting.get("lighting_state_configs") or [])
    primary_tod_win_id: str | None = None
    if tod_configs:
        if windows:
            w0 = windows[0]
            primary_tod_win_id = str(w0["id"])
            tx, ty, sill_z = [float(v) for v in w0["threshold_xyz"]]
            nx, ny, _ = [float(v) for v in w0["inward_normal"]]
            win_loc = (tx + nx * 0.15, ty + ny * 0.15, min(h - 0.25, sill_z + float(w0["height_m"]) * 0.55))
            win_size = (float(w0["width_m"]), float(w0["height_m"]))
            inward_norm = (nx, ny, 0.0)
        else:
            win_loc = (0.0, d * 0.5 - 0.15, min(h - 0.35, 1.8))
            win_size = (1.8, 1.4)
            inward_norm = (0.0, -1.0, 0.0)
        scene_lib.setup_time_of_day_lighting(
            tod_configs,
            win_loc,
            win_size,
            normal=inward_norm,
            target_loc=(0.0, 0.0, 1.0),
            coll=light_coll,
        )
        matched_state = next(
            (s["id"] for s in tod_configs if str(s.get("id", "")).lower() == tod or str(s.get("exterior", "")).lower() == tod),
            None,
        )
        if matched_state:
            scene_lib.set_scene_lighting_state(str(matched_state))

    # Add motivated window key area light at remaining (or un-rigged) window openings
    for idx, op in enumerate(windows):
        if primary_tod_win_id and str(op["id"]) == primary_tod_win_id:
            continue
        tx, ty, sill_z = [float(v) for v in op["threshold_xyz"]]
        nx, ny, _ = [float(v) for v in op["inward_normal"]]
        win_z = min(h - 0.25, sill_z + float(op["height_m"]) * 0.55)
        k_loc = (tx + nx * 0.28, ty + ny * 0.28, win_z)
        if is_night:
            win_rgb = (0.42, 0.62, 1.0)
            win_energy = 22.0 if contrast == "noir" else (38.0 if contrast == "dramatic_3_to_1" else 55.0)
        else:
            win_rgb = (1.0, 0.96, 0.88)
            win_energy = 150.0 if contrast == "dramatic_3_to_1" else 210.0
        scene_lib.add_light(
            f"WindowKey_{op['id']}_{idx}",
            type="AREA",
            location=k_loc,
            target=(0.0, 0.0, 0.9),
            energy=win_energy,
            color=win_rgb,
            size=min(2.2, max(0.8, float(op["width_m"]) * 0.85)),
            coll=light_coll,
        )

    # Spawn clamped practical lights
    for pl in solved.get("practicals") or []:
        kind = str(pl.get("kind") or "lamp").lower()
        ltype = "AREA" if kind in ("troffer", "pendant", "screen") else "POINT"
        rgb = scene_lib.kelvin_to_rgb(int(pl.get("color_temp_k", 2900)))
        kwargs = {
            "location": tuple(float(v) for v in pl["location_xyz"]),
            "energy": float(pl.get("intensity", 80.0)),
            "color": rgb,
            "coll": light_coll,
        }
        if ltype == "AREA":
            kwargs["size"] = 0.85
            kwargs["target"] = (pl["location_xyz"][0], pl["location_xyz"][1], 0.0)
        else:
            kwargs["shadow_soft_size"] = 0.18
        scene_lib.add_light(f"Practical_{pl['id']}", type=ltype, **kwargs)

    # Final safety clamp on all interior lights in scene (leave 07_Exterior facade lights outside)
    for obj in bpy.data.objects:
        if obj.type == "LIGHT" and obj.data.type != "SUN" and not _is_exterior_light(obj):
            obj.location.x = max(-w * 0.5 + 0.15, min(w * 0.5 - 0.15, obj.location.x))
            obj.location.y = max(-d * 0.5 + 0.15, min(d * 0.5 - 0.15, obj.location.y))
            obj.location.z = max(0.25, min(h - 0.10, obj.location.z))


def _ensure_zone_face_lighting(zone_objs: list, solved: dict, light_coll) -> None:
    """Adds a soft motivated frontal fill for any Action Zone below face irradiance threshold."""
    if not zone_objs:
        return
    w, d, h = [float(v) for v in solved["dimensions_m"]]
    lighting = solved.get("lighting") or {}
    preset = str(lighting.get("preset") or "")
    tod = str(lighting.get("time_of_day") or "day").lower()
    contrast = str(lighting.get("contrast_ratio") or "balanced").lower()
    is_night = tod in ("night", "dusk") or "night" in preset.lower()

    if is_night:
        if contrast == "noir":
            thresh, fill_energy = 0.30, 14.0
        elif contrast == "dramatic_3_to_1":
            thresh, fill_energy = 0.45, 22.0
        else:
            thresh, fill_energy = 0.60, 32.0
    else:
        thresh, fill_energy = 0.85, 34.0

    color_temp = int(lighting.get("color_temp_k") or 3400)
    fill_rgb = scene_lib.kelvin_to_rgb(color_temp)
    lights = [o for o in bpy.data.objects if o.type == "LIGHT"]

    for z_obj in zone_objs:
        try:
            metrics = scene_lib.compute_action_zone_face_irradiance(z_obj, lights)
        except Exception:
            continue
        face_irr = float(metrics.get("face_irradiance", 1.0))
        total_irr = float(metrics.get("total_irradiance", 0.0))
        frontal_ratio = float(metrics.get("frontal_ratio", 1.0))
        face_z = float(metrics.get("face_z") or 1.55)
        needs_topdown_fix = total_irr >= 2.0 and frontal_ratio < 0.25
        if face_irr >= thresh and not needs_topdown_fix:
            continue
        eff_energy = fill_energy
        if needs_topdown_fix:
            added_needed = max(0.0, (0.28 * total_irr - face_irr) / 0.72)
            eff_energy = max(fill_energy, min(120.0, added_needed / 0.085))
        facing_rad = math.radians(float(z_obj.get("facing_deg") or 0.0))
        fwd_x = math.sin(facing_rad)
        fwd_y = math.cos(facing_rad)
        lx = max(-w * 0.5 + 0.25, min(w * 0.5 - 0.25, float(z_obj.location.x) + fwd_x * 0.85))
        ly = max(-d * 0.5 + 0.25, min(d * 0.5 - 0.25, float(z_obj.location.y) + fwd_y * 0.85))
        lz = max(0.75, min(h - 0.25, face_z + 0.15))
        l_obj = scene_lib.add_motivated_zone_fill(
            f"ZoneFill_{z_obj.name}",
            (float(z_obj.location.x), float(z_obj.location.y), float(z_obj.location.z)),
            target_face_z=face_z,
            light_loc=(lx, ly, lz),
            energy=eff_energy,
            color=fill_rgb,
            coll=light_coll,
        )
        if l_obj is not None:
            lights.append(l_obj)


def _collect_mesh_aabbs() -> list[tuple[str, tuple[float, float, float, float, float, float]]]:
    """Collects world-space AABBs for non-shell, non-exterior, non-luminaire meshes."""
    housing_kw = (
        "lamp", "sconce", "troffer", "fixture", "bulb", "tube", "shade",
        "pendant", "chandelier", "lantern", "cage", "reflector", "diffuser",
        "canopy", "droprod", "glass", "mirror", "wainscot",
    )
    boxes: list[tuple[str, tuple[float, float, float, float, float, float]]] = []
    bpy.context.view_layer.update()
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        colls = [c.name.lower() for c in obj.users_collection]
        if any("01_shell" in c or "07_exterior" in c or "03_lighting" in c for c in colls):
            continue
        if str(obj.get("entity_kind", "")).lower() == "shell":
            continue
        if getattr(obj, "visible_shadow", True) is False:
            continue
        if any(k in obj.name.lower() for k in housing_kw):
            continue
        if obj.parent and any(k in obj.parent.name.lower() for k in housing_kw):
            continue
        xs, ys, zs = [], [], []
        for corner in obj.bound_box:
            pt = obj.matrix_world @ mathutils.Vector(corner)
            xs.append(pt.x)
            ys.append(pt.y)
            zs.append(pt.z)
        if xs:
            boxes.append((obj.name, (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))))
    return boxes


def _nearest_box_distance(px: float, py: float, pz: float, box: tuple[float, float, float, float, float, float]) -> float:
    x0, x1, y0, y1, z0, z1 = box
    cx = min(max(px, x0), x1)
    cy = min(max(py, y0), y1)
    cz = min(max(pz, z0), z1)
    return math.sqrt((cx - px) ** 2 + (cy - py) ** 2 + (cz - pz) ** 2)


def _push_lights_clear_of_meshes(solved: dict, min_clearance: float = 0.25) -> list[str]:
    """Shifts interior lights inward if they sit inside or too close to non-shell meshes."""
    boxes = _collect_mesh_aabbs()
    if not boxes:
        return []
    w, d, h = [float(v) for v in solved["dimensions_m"]]
    housing_kw = ("lamp", "sconce", "troffer", "pendant", "chandelier")
    fixes: list[str] = []

    for obj in bpy.data.objects:
        if obj.type != "LIGHT" or obj.data.type == "SUN" or _is_exterior_light(obj):
            continue
        lname_l = obj.name.lower()
        if any(k in lname_l for k in housing_kw):
            continue
        px, py, pz = float(obj.location.x), float(obj.location.y), float(obj.location.z)
        min_d = min(_nearest_box_distance(px, py, pz, b) for _n, b in boxes)
        if min_d >= min_clearance:
            continue

        # Step inward toward room center (0, 0, pz) until clear
        dx, dy = -px, -py
        norm = math.hypot(dx, dy)
        if norm < 1e-4:
            dx, dy = 0.0, 1.0
        else:
            dx, dy = dx / norm, dy / norm
        moved = False
        for step in range(1, 16):
            cand_x = max(-w * 0.5 + 0.20, min(w * 0.5 - 0.20, px + dx * (step * 0.15)))
            cand_y = max(-d * 0.5 + 0.20, min(d * 0.5 - 0.20, py + dy * (step * 0.15)))
            cand_d = min(_nearest_box_distance(cand_x, cand_y, pz, b) for _n, b in boxes)
            if cand_d >= min_clearance:
                obj.location.x = cand_x
                obj.location.y = cand_y
                fixes.append(f"Shifted light '{obj.name}' clear of nearby geometry (clearance {cand_d:.2f}m).")
                moved = True
                break
        if not moved:
            # Try lifting Z upward
            for z_off in (0.35, 0.70, 1.05):
                cand_z = min(h - 0.18, pz + z_off)
                cand_d = min(_nearest_box_distance(px, py, cand_z, b) for _n, b in boxes)
                if cand_d >= min_clearance:
                    obj.location.z = cand_z
                    fixes.append(f"Raised light '{obj.name}' to Z={cand_z:.2f}m clear of geometry.")
                    break
    return fixes


def _evaluate_light_proximity_warnings() -> list[str]:
    """Ported v1 light-vs-mesh proximity blowout detector."""
    boxes = _collect_mesh_aabbs()
    if not boxes:
        return []
    housing_kw = ("lamp", "sconce", "troffer", "pendant", "chandelier")
    warnings: list[str] = []
    for obj in bpy.data.objects:
        if obj.type != "LIGHT" or obj.data.type not in ("POINT", "SPOT", "AREA") or _is_exterior_light(obj):
            continue
        if any(k in obj.name.lower() for k in housing_kw):
            continue
        energy = float(getattr(obj.data, "energy", 0.0) or 0.0)
        px, py, pz = float(obj.location.x), float(obj.location.y), float(obj.location.z)
        nearest_name, nearest_d = None, float("inf")
        for bname, b in boxes:
            x0, x1, y0, y1, z0, z1 = b
            if x0 <= px <= x1 and y0 <= py <= y1 and z0 <= pz <= z1:
                nearest_name, nearest_d = bname, 0.0
                break
            d = _nearest_box_distance(px, py, pz, b)
            if d < nearest_d:
                nearest_name, nearest_d = bname, d
        if nearest_name is None:
            continue
        if nearest_d == 0.0 or (energy / (4.0 * math.pi * max(nearest_d, 0.01) ** 2)) > 100.0:
            if nearest_d < 0.15:
                warnings.append(
                    f"LIGHT_PROXIMITY_BLOWOUT_WARNING: Light '{obj.name}' ({energy:.1f}W) is {nearest_d:.3f}m from '{nearest_name}'."
                )
    return warnings


def _collect_master_cam_obstacle_aabbs() -> list[tuple[float, float, float, float, float, float]]:
    """Collects world-space AABBs for non-shell, non-exterior tall meshes (including standing lamps)."""
    boxes: list[tuple[float, float, float, float, float, float]] = []
    for obj in bpy.data.objects:
        if obj.type != "MESH" or _is_exterior_light(obj):
            continue
        ent_kind = str(obj.get("entity_kind") or "").lower()
        name_l = obj.name.lower()
        if ent_kind in ("shell", "exterior", "rug") or name_l.startswith(
            ("floor", "ceiling", "wall", "baseboard", "crown", "cornice", "rug", "area_rug", "arearug", "window_", "win_")
        ):
            continue
        pts = [obj.matrix_world @ mathutils.Vector(c) for c in obj.bound_box]
        xs = [float(p.x) for p in pts]
        ys = [float(p.y) for p in pts]
        zs = [float(p.z) for p in pts]
        if max(zs) < 0.45:
            continue
        boxes.append((min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)))
    return boxes


def _pick_unobstructed_master_cam_loc(
    cname: str,
    default_loc: tuple[float, float, float],
    target_loc: tuple[float, float, float],
    w: float,
    d: float,
    h: float,
    obstacle_boxes: list[tuple[float, float, float, float, float, float]],
) -> tuple[float, float, float]:
    """Selects a master camera position in its quadrant that clears foreground occluders (e.g. floor lamps)."""
    scene = bpy.context.scene
    depsgraph = bpy.context.evaluated_depsgraph_get()
    sx = 1.0 if default_loc[0] >= 0.0 else -1.0
    sy = 1.0 if default_loc[1] >= 0.0 else -1.0
    eye_z = default_loc[2]
    high_z = min(h - 0.35, eye_z + 0.25)
    candidates = [
        default_loc,
        (sx * w * 0.24, sy * d * 0.42, eye_z),
        (sx * w * 0.10, sy * d * 0.42, eye_z),
        (sx * w * 0.42, sy * d * 0.24, eye_z),
        (sx * w * 0.42, sy * d * 0.10, eye_z),
        (sx * w * 0.30, sy * d * 0.30, eye_z),
        (sx * w * 0.22, sy * d * 0.28, eye_z),
        (default_loc[0], default_loc[1], high_z),
    ]
    tgt = mathutils.Vector(target_loc)
    best_loc = default_loc
    best_score: tuple[int, float] | None = None

    for cloc in candidates:
        orig = mathutils.Vector(cloc)
        fwd = (tgt - orig).normalized()
        right = fwd.cross(mathutils.Vector((0.0, 0.0, 1.0)))
        right = right.normalized() if right.length > 1e-4 else mathutils.Vector((1.0, 0.0, 0.0))
        up = right.cross(fwd).normalized()
        ray_dirs = [
            fwd,
            (fwd + right * math.tan(math.radians(16.0))).normalized(),
            (fwd - right * math.tan(math.radians(16.0))).normalized(),
            (fwd + up * math.tan(math.radians(10.0))).normalized(),
            (fwd - up * math.tan(math.radians(10.0))).normalized(),
        ]
        hits = 0
        for rdir in ray_dirs:
            h_ok, _hloc, _hnorm, _idx, h_obj, _mat = scene.ray_cast(depsgraph, orig, rdir, distance=1.35)
            if not h_ok or h_obj is None:
                continue
            ek = str(h_obj.get("entity_kind") or "").lower()
            hname_l = h_obj.name.lower()
            if ek in ("shell", "exterior") or hname_l.startswith(
                ("floor", "ceiling", "wall", "baseboard", "crown", "cornice")
            ):
                continue
            hits += 1
        min_d = min((_nearest_box_distance(cloc[0], cloc[1], cloc[2], b) for b in obstacle_boxes), default=99.0)
        if hits == 0 and min_d >= 0.40:
            if cloc != default_loc:
                print(
                    f"[Compiler] Adjusted {cname} from {tuple(round(v, 2) for v in default_loc)} "
                    f"to {tuple(round(v, 2) for v in cloc)} to clear foreground occluder."
                )
            return cloc
        score = (hits, -min_d)
        if best_score is None or score < best_score:
            best_score = score
            best_loc = cloc

    if best_loc != default_loc:
        print(
            f"[Compiler] Adjusted {cname} from {tuple(round(v, 2) for v in default_loc)} "
            f"to {tuple(round(v, 2) for v in best_loc)} to clear foreground occluder."
        )
    return best_loc


def _create_master_cameras(solved: dict, cam_coll) -> dict:
    w, d, h = [float(v) for v in solved["dimensions_m"]]
    eye_z = min(1.60, h * 0.62)
    obstacle_boxes = _collect_master_cam_obstacle_aabbs()
    cam_specs = [
        ("CAM_master_wide", (-w * 0.42, -d * 0.42, eye_z), (0.0, 0.10, 1.05), 24.0, "PERSP"),
        ("CAM_master_reverse", (w * 0.42, d * 0.42, eye_z), (0.0, -0.10, 1.05), 24.0, "PERSP"),
    ]
    cams = {}
    for cname, cloc, ctgt, clens, ctype in cam_specs:
        cloc = _pick_unobstructed_master_cam_loc(cname, cloc, ctgt, w, d, h, obstacle_boxes)
        c_data = bpy.data.cameras.new(cname)
        c_data.type = ctype
        c_data.lens = clens
        c_obj = bpy.data.objects.new(cname, c_data)
        c_obj.location = cloc
        c_obj.rotation_euler = _aim_euler(cloc, ctgt)
        c_obj["shot_type"] = "WS"
        c_obj["use_for"] = json.dumps(["establishing", "master"])
        scene_lib.link_to_coll(c_obj, cam_coll)
        cams[cname] = c_obj

    # Top-down orthographic plan camera placed just below ceiling so ceiling never occludes layout
    p_data = bpy.data.cameras.new("CAM_plan_topdown")
    p_data.type = "ORTHO"
    p_data.ortho_scale = max(w, d) + 2.2
    p_obj = bpy.data.objects.new("CAM_plan_topdown", p_data)
    p_obj.location = (0.0, 0.0, max(1.8, h - 0.15))
    p_obj.rotation_euler = (0.0, 0.0, 0.0)
    p_obj["shot_type"] = "PLAN"
    p_obj["entity_kind"] = "internal_helper"
    scene_lib.link_to_coll(p_obj, cam_coll)
    cams["CAM_plan_topdown"] = p_obj

    bpy.context.scene.camera = cams["CAM_master_wide"]
    return cams


def _check_zone_visibility(cams: dict, zone_objs: list) -> dict:
    """Raycasts from master wide/reverse cameras to each action zone head height (1.4m)."""
    scene = bpy.context.scene
    depsgraph = bpy.context.evaluated_depsgraph_get()
    vis: dict[str, list[str]] = {}
    master_cams = [cams[k] for k in ("CAM_master_wide", "CAM_master_reverse") if k in cams]
    for z in zone_objs:
        visible_from = []
        target_pt = mathutils.Vector((z.location.x, z.location.y, 1.35))
        for cam in master_cams:
            origin = cam.matrix_world.translation
            delta = target_pt - origin
            dist = delta.length
            if dist < 0.1:
                visible_from.append(cam.name)
                continue
            hit, hit_loc, _norm, _idx, hit_obj, _mat = scene.ray_cast(depsgraph, origin, delta.normalized(), distance=dist - 0.15)
            if not hit or (hit_obj and "shell" in str(hit_obj.get("entity_kind", "")).lower()):
                visible_from.append(cam.name)
        vis[z.name] = visible_from
    return vis


def _is_same_or_descendant(obj, root_prefix: str) -> bool:
    cur = obj
    while cur is not None:
        if cur.name == root_prefix or cur.name.startswith(f"{root_prefix}_"):
            return True
        cur = getattr(cur, "parent", None)
    return False


def _check_hero_and_axis_sightlines(
    cams: dict,
    solved: dict,
    zone_objs: list,
) -> tuple[dict[str, list[str]], list[dict], list[str]]:
    """Checks master-camera visibility to focal elements and unobstructed conversational zone axes."""
    scene = bpy.context.scene
    depsgraph = bpy.context.evaluated_depsgraph_get()
    master_cams = [cams[k] for k in ("CAM_master_wide", "CAM_master_reverse") if k in cams]

    focal_targets: list[tuple[str, mathutils.Vector, bool]] = []
    for mod in solved.get("architecture_modules") or []:
        if mod.get("kind") in ("fireplace", "bar_counter", "booth_banquette"):
            loc = mod["location_xyz"]
            tz = min(1.10, float(mod.get("top_surface_z") or 1.2) * 0.75)
            focal_targets.append((mod["id"], mathutils.Vector((float(loc[0]), float(loc[1]), tz)), mod.get("kind") == "fireplace"))
    for op in solved.get("openings") or []:
        if op.get("kind") in ("window", "door"):
            tx, ty, sill = [float(v) for v in op["threshold_xyz"]]
            nx, ny, _ = [float(v) for v in op["inward_normal"]]
            oh = float(op["height_m"])
            prefix = f"Window_{op['id']}" if op["kind"] == "window" else f"Door_{op['id']}"
            focal_targets.append((prefix, mathutils.Vector((tx + nx * 0.14, ty + ny * 0.14, sill + oh * 0.5)), op["kind"] == "window"))
    for p in solved.get("placements") or []:
        if p.get("role") == "furniture" and not p.get("surface_parent_id"):
            blob = f"{p['id']} {p.get('label', '')}".lower()
            if any(k in blob for k in ("table", "desk")):
                loc = p["location_xyz"]
                tz = float(p.get("top_surface_z") or 0.76) + 0.10
                focal_targets.append((p["id"], mathutils.Vector((float(loc[0]), float(loc[1]), tz)), True))

    focal_vis: dict[str, list[str]] = {}
    warnings: list[str] = []
    for fid, tgt, is_primary in focal_targets:
        seen_by: list[str] = []
        for cam in master_cams:
            origin = cam.matrix_world.translation
            delta = tgt - origin
            dist = delta.length
            if dist < 0.25:
                seen_by.append(cam.name)
                continue
            hit, hit_loc, _n, _idx, hit_obj, _m = scene.ray_cast(depsgraph, origin, delta.normalized(), distance=max(0.05, dist - 0.12))
            if not hit or hit_obj is None:
                seen_by.append(cam.name)
            elif (
                "shell" in str(hit_obj.get("entity_kind", "")).lower()
                or getattr(hit_obj, "visible_shadow", True) is False
                or _is_same_or_descendant(hit_obj, fid)
                or (hit_loc - tgt).length <= 0.30
            ):
                seen_by.append(cam.name)
        focal_vis[fid] = seen_by
        if is_primary and master_cams and not seen_by:
            warnings.append(f"FOCAL_SIGHTLINE_WARNING: Primary focal element '{fid}' is occluded from all master cameras.")

    conversational_axes: list[dict] = []
    for i in range(len(zone_objs)):
        za = zone_objs[i]
        fa_rad = math.radians(float(za.get("facing_deg") or 0.0))
        fa_v = mathutils.Vector((math.sin(fa_rad), math.cos(fa_rad), 0.0))
        for j in range(i + 1, len(zone_objs)):
            zb = zone_objs[j]
            fb_rad = math.radians(float(zb.get("facing_deg") or 0.0))
            fb_v = mathutils.Vector((math.sin(fb_rad), math.cos(fb_rad), 0.0))
            delta_xy = mathutils.Vector((zb.location.x - za.location.x, zb.location.y - za.location.y, 0.0))
            dist = delta_xy.length
            if dist < 0.45 or dist > 4.5:
                continue
            u_ab = delta_xy / dist
            if u_ab.dot(fa_v) < 0.25 or (-u_ab).dot(fb_v) < 0.25:
                continue
            eye_z = 1.25
            p_a = mathutils.Vector((za.location.x, za.location.y, eye_z))
            p_b = mathutils.Vector((zb.location.x, zb.location.y, eye_z))
            ray_d = (p_b - p_a).normalized()
            hit, hit_loc, _n, _idx, hit_obj, _m = scene.ray_cast(depsgraph, p_a, ray_d, distance=max(0.1, (p_b - p_a).length - 0.25))
            blocker = None
            clear = True
            if hit and hit_obj is not None:
                ek = str(hit_obj.get("entity_kind", "")).lower()
                if "shell" not in ek and getattr(hit_obj, "visible_shadow", True) is not False:
                    # Check if blocker is actually above desk height (tall obstruction)
                    b_zs = [(hit_obj.matrix_world @ mathutils.Vector(c)).z for c in hit_obj.bound_box]
                    if max(b_zs, default=0.0) >= 1.15:
                        clear = False
                        blocker = hit_obj.name
                        warnings.append(
                            f"CONVERSATION_SIGHTLINE_WARNING: Tall object '{blocker}' blocks line of sight between '{za.name}' and '{zb.name}'."
                        )
            conversational_axes.append(
                {
                    "zones": [za.name, zb.name],
                    "distance_m": round(dist, 2),
                    "clear": clear,
                    "blocker": blocker,
                }
            )

    return focal_vis, conversational_axes, warnings


def _build_area_rugs(solved: dict, arch_coll) -> list:
    objs = []
    for rug in solved.get("rugs") or []:
        rid = str(rug.get("id") or "area_rug")
        cx, cy = [float(v) for v in (rug.get("center_xy") or [0.0, 0.0])[:2]]
        rw, rd = [float(v) for v in (rug.get("dims_m") or [2.0, 1.5])[:2]]
        rgb = rug.get("rgb") or [0.45, 0.40, 0.36]
        r_mat = scene_lib.mat(f"Rug_{rid}_Mat", _srgb_rgba(rgb), rough=0.92)
        slab = _create_beveled_box(
            f"AreaRug_{rid}",
            (cx, cy, 0.006),
            (rw, rd, 0.012),
            r_mat,
            arch_coll,
            bevel_w=0.004,
            entity_kind="shell",
        )
        objs.append(slab)
    return objs


def _build_curtain_rods(solved: dict, room_h: float, arch_coll) -> list:
    """Adds clean metallic curtain rods spanning split *_left / *_right drapery panels."""
    by_id = {p["id"]: p for p in (solved.get("placements") or [])}
    rods = []
    rod_mat = scene_lib.mat("CurtainRod_Brass_Mat", (0.72, 0.56, 0.24, 1.0), rough=0.28, metal=0.85)
    for pid, left_p in by_id.items():
        if not pid.endswith("_left"):
            continue
        base = pid[:-5]
        right_p = by_id.get(f"{base}_right")
        if right_p is None or left_p.get("anchor_mode") != "wall":
            continue
        if not any(k in f"{pid} {left_p.get('label', '')}".lower() for k in ("drape", "curtain", "valance")):
            continue
        lx, ly, _ = [float(v) for v in left_p["location_xyz"]]
        rx, ry, _ = [float(v) for v in right_p["location_xyz"]]
        span_x = abs(lx - rx)
        span_y = abs(ly - ry)
        if max(span_x, span_y) < 0.5:
            continue
        rod_z = min(room_h - 0.06, max(float(left_p["top_surface_z"]), float(right_p["top_surface_z"])) - 0.02)
        rod_z = max(1.8, rod_z)
        mid_x, mid_y = (lx + rx) * 0.5, (ly + ry) * 0.5
        if span_x >= span_y:
            rod_len = span_x + max(float(left_p["dims_m"][0]), float(right_p["dims_m"][0]))
            rot = (0.0, math.radians(90.0), 0.0)
        else:
            rod_len = span_y + max(float(left_p["dims_m"][1]), float(right_p["dims_m"][1]))
            rot = (math.radians(90.0), 0.0, 0.0)
        rod = scene_lib.cylinder(
            f"CurtainRod_{base}",
            (mid_x, mid_y, rod_z),
            0.016,
            rod_len,
            rod_mat,
            coll=arch_coll,
            entity_kind="architecture",
        )
        rod.rotation_euler = rot
        rods.append(rod)
    return rods


def _render_previews_in_process(cams: dict, preview_dir: str, *, use_cycles: bool = False) -> list[str]:
    """Renders master wide, reverse, and top-down plan previews in the same Blender run."""
    os.makedirs(preview_dir, exist_ok=True)
    scene = bpy.context.scene
    orig_cam = scene.camera
    orig_rx = scene.render.resolution_x
    orig_ry = scene.render.resolution_y
    orig_pct = scene.render.resolution_percentage
    orig_path = scene.render.filepath
    orig_samples = getattr(scene.cycles, "samples", 32) if hasattr(scene, "cycles") else 32

    rendered: list[str] = []
    views = [
        ("CAM_master_wide", os.path.join(preview_dir, "preview_master_wide.png")),
        ("CAM_master_reverse", os.path.join(preview_dir, "preview_master_reverse.png")),
        ("CAM_plan_topdown", os.path.join(preview_dir, "preview_plan_topdown.png")),
    ]
    try:
        try:
            scene.view_settings.view_transform = "AgX"
        except Exception:
            pass
        scene.render.resolution_x = 960
        scene.render.resolution_y = 540
        scene.render.resolution_percentage = 100
        if use_cycles and hasattr(scene, "cycles"):
            scene.cycles.samples = 24
        for cam_name, out_png in views:
            cam_obj = cams.get(cam_name)
            if cam_obj is None:
                continue
            scene.camera = cam_obj
            scene.render.filepath = out_png
            bpy.ops.render.render(write_still=True)
            if os.path.isfile(out_png):
                rendered.append(out_png)
        print(f"[Compiler] Rendered {len(rendered)} preview view(s) in-process -> {preview_dir}")
    finally:
        scene.camera = orig_cam
        scene.render.resolution_x = orig_rx
        scene.render.resolution_y = orig_ry
        scene.render.resolution_percentage = orig_pct
        scene.render.filepath = orig_path
        if use_cycles and hasattr(scene, "cycles"):
            scene.cycles.samples = orig_samples
    return rendered


def compile_solved_blueprint(
    solved_path: str,
    out_blend: str,
    report_path: str | None = None,
    *,
    use_cycles: bool = False,
    render_previews_dir: str | None = None,
) -> dict:
    with open(solved_path, "r", encoding="utf-8") as f:
        solved = json.load(f)

    scene_lib.reset_scene()
    colls = scene_lib.setup_collections()
    shell_coll = colls["01_Shell"]
    arch_coll = colls["02_Architecture"]
    light_coll = colls["03_Lighting"]
    marker_coll = colls["06_Markers"]
    ext_coll = colls["07_Exterior"]
    cam_coll = colls["05_Camera"]

    w, d, h = [float(v) for v in solved["dimensions_m"]]
    wt = 0.15
    palette = solved.get("palette") or {}
    enclosure_type = str(solved.get("enclosure_type") or "interior").lower()
    open_walls = {str(ow).lower() for ow in (solved.get("open_walls") or [])}
    parapet_h = float(solved.get("parapet_height_m") or 0.0)
    wings = list(solved.get("wings") or [])

    wall_mat, wall_style_spec = _build_shell_surface_mat(
        "Shell_Wall_Mat",
        palette.get("wall_rgb"),
        (0.68, 0.67, 0.63),
        str(palette.get("wall_style") or "painted"),
        "wall",
        room_dims=(w, d, h),
        pbr_textures=palette.get("wall_textures"),
    )
    floor_mat, floor_style_spec = _build_shell_surface_mat(
        "Shell_Floor_Mat",
        palette.get("floor_rgb"),
        (0.24, 0.20, 0.17),
        str(palette.get("floor_style") or "hardwood"),
        "floor",
        room_dims=(w, d, h),
        pbr_textures=palette.get("floor_textures"),
    )
    ceil_mat = scene_lib.mat("Shell_Ceiling_Mat", _srgb_rgba(palette.get("ceiling_rgb"), (0.80, 0.80, 0.78)), rough=0.88)
    trim_mat = scene_lib.mat("Shell_Trim_Mat", _srgb_rgba(palette.get("trim_rgb"), (0.42, 0.36, 0.30)), rough=0.45)

    lighting_cfg = solved.get("lighting") or {}
    is_night = str(lighting_cfg.get("time_of_day") or "day").lower() in ("night", "dusk") or "night" in str(lighting_cfg.get("preset") or "").lower()

    # 1. Floor, Ceiling & Hull Type
    scene_lib.cube("Floor", (0.0, 0.0, -wt * 0.5), (w + 2 * wt, d + 2 * wt, wt), floor_mat, coll=shell_coll, entity_kind="shell")
    ceil_type = str(solved.get("ceiling_type") or "flat").lower()
    if enclosure_type == "open_air" or ceil_type == "open_sky":
        ceil_type = "open_sky"
        scene_lib.add_exterior_ground_skirt("Exterior_GroundSkirt", w, d, coll=ext_coll)
    elif enclosure_type == "vehicle_tube" or ceil_type == "vaulted_tube":
        ceil_type = "vaulted_tube"
        scene_lib.add_vehicle_tube_shell("Ceiling_VehicleTube", w, d, h, wt=wt, wall_mat=wall_mat, ceil_mat=ceil_mat, trim_mat=trim_mat, coll=shell_coll)
    elif ceil_type == "drop_tile":
        scene_lib.add_drop_tile_ceiling("Ceiling_DropGrid", w, d, h, coll=shell_coll)
    elif ceil_type == "beams":
        scene_lib.add_beamed_ceiling("Ceiling_Beams", w, d, h, wt=wt, ceil_mat=ceil_mat, beam_mat=trim_mat, coll=shell_coll)
    elif ceil_type == "coffered":
        coffer_rgb = [max(0.0, c * 0.94) for c in _srgb_rgba(palette.get("ceiling_rgb"), (0.80, 0.80, 0.78))[:3]]
        coffer_mat = scene_lib.mat("Shell_Coffer_Mat", _srgb_rgba(coffer_rgb), rough=0.84)
        scene_lib.add_coffered_ceiling("Ceiling_Coffered", w, d, h, wt=wt, ceil_mat=ceil_mat, coffer_mat=coffer_mat, coll=shell_coll)
    else:
        ceil_obj = scene_lib.cube("Ceiling", (0.0, 0.0, h + wt * 0.5), (w + 2 * wt, d + 2 * wt, wt), ceil_mat, coll=shell_coll, entity_kind="shell")
        ceil_obj["inward_normal"] = [0.0, 0.0, -1.0]

    # 2. Gather cutouts per wall from openings + alcoves + L-wings
    cutouts_by_wall: dict[str, list[dict]] = {"north": [], "south": [], "east": [], "west": []}
    for alc in solved.get("alcoves") or []:
        aw = float(alc["width_m"])
        off = float(alc["offset_along_m"])
        ah = float(alc["height_m"])
        cutouts_by_wall[alc["wall"]].append({"a": off - aw * 0.5, "b": off + aw * 0.5, "z0": 0.0, "z1": ah, "kind": "alcove"})
        _build_alcove_shell(alc, wt, wall_mat, floor_mat, ceil_mat, shell_coll)

    for wing in wings:
        ww = float(wing["width_m"])
        off = float(wing["offset_along_m"])
        wh = float(wing["height_m"])
        cutouts_by_wall[wing["wall"]].append({"a": off - ww * 0.5, "b": off + ww * 0.5, "z0": 0.0, "z1": wh, "kind": "wing"})
        _build_wing_shell(wing, wt, wall_mat, floor_mat, ceil_mat, trim_mat, shell_coll, arch_coll, is_open_air=(enclosure_type == "open_air"))

    for op in solved.get("openings") or []:
        ow = float(op["width_m"])
        off = float(op["offset_along_m"])
        sill = float(op["sill_z_m"])
        oh = float(op["height_m"])
        cutouts_by_wall[op["wall"]].append({"a": off - ow * 0.5, "b": off + ow * 0.5, "z0": sill, "z1": sill + oh, "kind": op["kind"]})

    wall_defs = [
        ("North", w + 2 * wt, "X", d * 0.5 + wt * 0.5, (0.0, -1.0, 0.0), "north"),
        ("South", w + 2 * wt, "X", -d * 0.5 - wt * 0.5, (0.0, 1.0, 0.0), "south"),
        ("East", d, "Y", w * 0.5 + wt * 0.5, (-1.0, 0.0, 0.0), "east"),
        ("West", d, "Y", -w * 0.5 - wt * 0.5, (1.0, 0.0, 0.0), "west"),
    ]
    for wname, span_len, span_axis, perp_coord, in_norm, wkey in wall_defs:
        if wkey in open_walls:
            if parapet_h > 0.05:
                loc = (0.0, perp_coord, parapet_h * 0.5) if span_axis == "X" else (perp_coord, 0.0, parapet_h * 0.5)
                dims = (span_len, wt, parapet_h) if span_axis == "X" else (wt, span_len, parapet_h)
                pw = scene_lib.cube(f"{wname}_Parapet", loc, dims, wall_mat, coll=shell_coll, entity_kind="shell")
                pw["inward_normal"] = list(in_norm)
                cap_loc = (0.0, perp_coord, parapet_h + 0.025) if span_axis == "X" else (perp_coord, 0.0, parapet_h + 0.025)
                cap_dims = (span_len, wt + 0.04, 0.05) if span_axis == "X" else (wt + 0.04, span_len, 0.05)
                cap = scene_lib.cube(f"{wname}_ParapetCap", cap_loc, cap_dims, trim_mat, coll=shell_coll, entity_kind="shell")
                cap["inward_normal"] = list(in_norm)
            continue
        _build_segmented_wall(
            wname,
            span_len,
            span_axis,
            perp_coord,
            h,
            wt,
            in_norm,
            cutouts_by_wall[wkey],
            wall_mat,
            shell_coll,
            trim_mat=trim_mat,
        )

    wall_def_by_key = {wd[5]: wd for wd in wall_defs}
    entity_objs: dict[str, bpy.types.Object] = {}
    for mod in solved.get("architecture_modules") or []:
        mwall = str(mod.get("wall") or "").strip().lower()
        if mod.get("kind") == "wainscoting" and mwall in wall_def_by_key and mwall not in open_walls:
            entity_objs[mod["id"]] = _build_segmented_wainscoting(
                mod,
                wall_def_by_key[mwall],
                w,
                d,
                h,
                wt,
                cutouts_by_wall[mwall],
                palette,
                shell_coll,
                trim_mat,
            )

    # 3. Doors, windows & exterior backdrops
    for op in solved.get("openings") or []:
        if op["kind"] == "door":
            scene_lib.add_door(
                f"Door_{op['id']}",
                tuple(float(v) for v in op["threshold_xyz"]),
                normal=tuple(float(v) for v in op["inward_normal"]),
                opening_size=(float(op["width_m"]), float(op["height_m"])),
                wall_thickness=wt,
                door_style=op.get("door_style") or "classic",
                trim_material=trim_mat,
                coll=arch_coll,
            )
        elif op["kind"] == "archway":
            # Clean doorway casing without door leaf
            tx, ty, _ = [float(v) for v in op["threshold_xyz"]]
            nx, ny, _ = [float(v) for v in op["inward_normal"]]
            yaw = scene_lib._wall_normal_yaw((nx, ny, 0.0))
            aroot = scene_lib.add_empty(f"Archway_{op['id']}", (tx, ty, 0.0), coll=arch_coll)
            aroot.rotation_euler = (0.0, 0.0, yaw)
            ow, oh = float(op["width_m"]), float(op["height_m"])
            scene_lib.cube(f"Archway_{op['id']}_JambL", (-ow * 0.5, -wt * 0.5, oh * 0.5), (0.06, wt + 0.04, oh), trim_mat, parent=aroot, coll=arch_coll, entity_kind="architecture")
            scene_lib.cube(f"Archway_{op['id']}_JambR", (ow * 0.5, -wt * 0.5, oh * 0.5), (0.06, wt + 0.04, oh), trim_mat, parent=aroot, coll=arch_coll, entity_kind="architecture")
            scene_lib.cube(f"Archway_{op['id']}_Head", (0.0, -wt * 0.5, oh), (ow + 0.12, wt + 0.04, 0.07), trim_mat, parent=aroot, coll=arch_coll, entity_kind="architecture")
            if any(k in f"{op['id']} {op.get('backdrop_description', '')}".lower() for k in _BAR_GRATE_TOKENS):
                bar_mat = scene_lib.mat(f"ArchBars_{op['id']}_Mat", (0.08, 0.09, 0.10, 1.0), rough=0.35, metal=0.85)
                _build_steel_bar_grate(aroot, f"Archway_{op['id']}_Grate", ow, oh, -wt * 0.5, bar_mat, arch_coll, long_x=True)
        else:
            contrast = str(lighting_cfg.get("contrast_ratio") or "balanced").lower()
            _build_window_assembly(op, wt, trim_mat, is_night, arch_coll, ext_coll, contrast=contrast)

    scene_lib.enable_camera_backface_passthrough(room_center=(0.0, 0.0, h * 0.5))

    # 4. Parametric architecture modules, area rugs & curtain rods
    for mod in solved.get("architecture_modules") or []:
        if mod["id"] in entity_objs:
            continue
        entity_objs[mod["id"]] = _build_arch_module(mod, h, palette, arch_coll)
    _build_area_rugs(solved, arch_coll)
    _build_curtain_rods(solved, h, arch_coll)

    # 5. Floor/wall/relative placements first, then on_surface placements
    base_placements = [p for p in (solved.get("placements") or []) if not p.get("surface_parent_id")]
    surface_placements = [p for p in (solved.get("placements") or []) if p.get("surface_parent_id")]

    for p in base_placements:
        _build_placement(p, entity_objs, colls, palette=palette)

    bpy.context.view_layer.update()

    for p in surface_placements:
        obj = _build_placement(p, entity_objs, colls, palette=palette)
        parent_obj = entity_objs.get(p["surface_parent_id"])
        if parent_obj is not None:
            off_xy = tuple(float(v) for v in (p.get("surface_offset_xy") or [0.0, 0.0]))
            is_fp_parent = parent_obj.get("arch_kind") == "fireplace"
            s_xy = scene_lib.get_surface_xy_bounds(parent_obj)
            eff_inset = 0.015 if (is_fp_parent or (s_xy is not None and min(s_xy[1] - s_xy[0], s_xy[3] - s_xy[2]) < 0.35)) else 0.04
            scene_lib.place_on_surface(obj, parent_obj, offset_xy=off_xy, z_padding=0.002, edge_inset=eff_inset)
            bpy.context.view_layer.update()
            p_xy = scene_lib.get_object_xy_bounds(obj)
            if p_xy is not None and s_xy is not None:
                s_cx = (s_xy[0] + s_xy[1]) * 0.5
                s_cy = (s_xy[2] + s_xy[3]) * 0.5
                p_cx = (p_xy[0] + p_xy[1]) * 0.5
                p_cy = (p_xy[2] + p_xy[3]) * 0.5
                phx = (p_xy[1] - p_xy[0]) * 0.5
                phy = (p_xy[3] - p_xy[2]) * 0.5
                des_x = s_cx + off_xy[0]
                des_y = s_cy + off_xy[1]
                if (s_xy[1] - s_xy[0]) > 2.0 * (phx + eff_inset):
                    des_x = max(s_xy[0] + eff_inset + phx, min(s_xy[1] - eff_inset - phx, des_x))
                else:
                    des_x = s_cx
                if (s_xy[3] - s_xy[2]) > 2.0 * (phy + eff_inset):
                    des_y = max(s_xy[2] + eff_inset + phy, min(s_xy[3] - eff_inset - phy, des_y))
                else:
                    des_y = s_cy
                obj.location.x += des_x - p_cx
                obj.location.y += des_y - p_cy

    bpy.context.view_layer.update()

    # 6. Action Zones & Hero Prop Markers in 06_Markers
    zone_objs = []
    for z in solved.get("action_zones") or []:
        zid = z["id"]
        z_empty = scene_lib.add_empty(
            zid,
            tuple(float(v) for v in z["location_xyz"]),
            coll=marker_coll,
            is_action_zone=True,
            snap_name=zid,
            facing_deg=float(z["facing_deg"]),
            footprint_radius=float(z.get("footprint_radius", 0.5)),
            archetype_tags=json.dumps(z.get("archetype_tags") or ["standing_actor"]),
            aliases=",".join(z.get("aliases") or [zid]),
        )
        chair_obj = entity_objs.get(z.get("chair_object")) if z.get("chair_object") else None
        surf_obj = entity_objs.get(z.get("surface_object")) if z.get("surface_object") else None
        if chair_obj is not None or surf_obj is not None:
            scene_lib.bind_zone_furniture(z_empty, chair_obj=chair_obj, surface_obj=surf_obj)
        if z.get("seat_pan_z") is not None and z_empty.get("seat_pan_z") is None:
            z_empty["seat_pan_z"] = float(z["seat_pan_z"])
        zone_objs.append(z_empty)

    for p in solved.get("placements") or []:
        if p["role"] in ("hero_prop", "dynamic_prop") or p.get("is_movable_prop"):
            p_obj = entity_objs.get(p["id"])
            world_loc = tuple(float(v) for v in p_obj.matrix_world.translation) if p_obj else tuple(float(v) for v in p["location_xyz"])
            # Note: register_dynamic_prop() already tags the mesh root in 08_Dynamic_Props;
            # keep HERO_PROP_* Empty as a marker only so extract_metadata doesn't double-count dynamic_props.
            scene_lib.add_empty(
                f"HERO_PROP_{p['id']}",
                world_loc,
                coll=marker_coll,
                is_hero_prop=True,
                snap_name=p["id"],
                prop_id=p.get("prop_id") or p["id"],
                aliases=f"{p['id']},{p['label']}",
            )

    # 7. Lighting & Master Cameras
    _compile_lighting(solved, light_coll)
    _ensure_zone_face_lighting(zone_objs, solved, light_coll)
    _push_lights_clear_of_meshes(solved, min_clearance=0.25)
    cams = _create_master_cameras(solved, cam_coll)

    # 8. Renderer configuration (EEVEE default, Cycles opt-in)
    if use_cycles:
        scene_lib.configure_cycles_renderer(samples=64, use_denoising=True)
    else:
        scene_lib.configure_eevee_renderer(1280, 720)
        try:
            bpy.context.scene.eevee.use_raytracing = False
        except Exception:
            pass

    # 9. Integrity check, orientation validators & visibility audit
    warnings, bounds = scene_lib.validate_scene_integrity()
    desk_warnings: list[str] = []
    prop_orient_warnings: list[str] = []
    try:
        desk_warnings = list(scene_lib.validate_desk_chair_facing(auto_correct=True) or [])
    except Exception as exc:
        print(f"[Compiler] Warning: validate_desk_chair_facing skipped: {exc}")
    try:
        prop_orient_warnings = list(scene_lib.validate_interactive_prop_facing(auto_correct=True) or [])
    except Exception as exc:
        print(f"[Compiler] Warning: validate_interactive_prop_facing skipped: {exc}")
    warnings = (
        list(warnings)
        + desk_warnings
        + prop_orient_warnings
        + _evaluate_light_proximity_warnings()
        + list(solved.get("solver_warnings") or [])
    )
    zone_vis = _check_zone_visibility(cams, zone_objs)
    focal_vis, conv_axes, sight_warnings = _check_hero_and_axis_sightlines(cams, solved, zone_objs)
    warnings = list(warnings) + sight_warnings

    os.makedirs(os.path.dirname(os.path.abspath(out_blend)), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out_blend))

    report = {
        "set_id": solved["set_id"],
        "blend_path": os.path.abspath(out_blend),
        "dimensions_m": [w, d, h],
        "bounds": [round(float(v), 3) for v in bounds] if bounds else [],
        "engine": bpy.context.scene.render.engine,
        "object_count": len(bpy.data.objects),
        "action_zone_count": len(zone_objs),
        "warnings": list(warnings),
        "zone_visibility": zone_vis,
        "focal_visibility": focal_vis,
        "conversational_axes": conv_axes,
        "shell_styles": {
            "wall_style": wall_style_spec["style"],
            "wall_shader": wall_style_spec["shader"],
            "floor_style": floor_style_spec["style"],
            "floor_shader": floor_style_spec["shader"],
            "ceiling_type": ceil_type,
        },
        "enclosure_type": enclosure_type,
        "open_walls": sorted(open_walls),
        "wing_count": len(wings),
        "bespoke_codegen_count": sum(1 for o in entity_objs.values() if o.get("bespoke_codegen")),
    }
    if render_previews_dir:
        report["preview_paths"] = _render_previews_in_process(cams, render_previews_dir, use_cycles=use_cycles)

    if report_path:
        with open(report_path, "w", encoding="utf-8") as rf:
            json.dump(report, rf, indent=2)
            rf.write("\n")

    print(f"[Compiler] Built '{solved['set_id']}' ({len(bpy.data.objects)} objects, {len(warnings)} integrity warnings) -> {out_blend}")
    return report


def main() -> None:
    argv = sys.argv
    extra = argv[argv.index("--") + 1 :] if "--" in argv else []
    if len(extra) < 2:
        print("Usage: blender -b --factory-startup -P compiler.py -- solved_blueprint.json output.blend [compile_report.json] [--cycles] [--render-previews <dir>]")
        sys.exit(1)

    solved_path = extra[0]
    out_blend = extra[1]
    use_cycles = "--cycles" in extra
    render_previews_dir = None
    positional: list[str] = []
    i = 2
    while i < len(extra):
        tok = extra[i]
        if tok == "--cycles":
            i += 1
        elif tok == "--render-previews" and i + 1 < len(extra):
            render_previews_dir = extra[i + 1]
            i += 2
        elif tok.startswith("--render-previews="):
            render_previews_dir = tok.split("=", 1)[1]
            i += 1
        elif tok.startswith("--"):
            i += 1
        else:
            positional.append(tok)
            i += 1
    report_path = positional[0] if positional else None

    compile_solved_blueprint(
        solved_path,
        out_blend,
        report_path,
        use_cycles=use_cycles,
        render_previews_dir=render_previews_dir,
    )


if __name__ == "__main__":
    main()
