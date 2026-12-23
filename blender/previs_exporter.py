"""
previs_exporter.py
==================

Exports reference images (beauty.png, depth.png, id_pass.png) and metadata.json
for each shot from a finalized previs_scene.blend.

Runs headlessly or interactively in Blender.
"""

import bpy
import json
import os
import sys

# Ensure blender directory is in Python path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from render_scene import (
    _ensure_scene_materials,
    get_or_create_depth_material,
    _render_id_pass,
    _build_characters_in_frame,
    _is_hierarchy_hidden,
)


def export_previs_renders(
    manifest_path: str,
    binding_path: str,
    out_dir: str,
    target_shot: str = None,
    force_render: bool = False,
):
    out_dir = os.path.abspath(out_dir)
    manifest_path = os.path.abspath(manifest_path)
    if binding_path:
        binding_path = os.path.abspath(binding_path)
    print(f"🎬 Exporting Previs Renders from manifest: {manifest_path}")

    with open(manifest_path, "r") as f:
        manifest = json.load(f)

    binding = {}
    if binding_path and os.path.exists(binding_path):
        with open(binding_path, "r") as f:
            binding = json.load(f)

    scene_id = manifest.get("scene_id", "scene_01")
    shots_manifest = manifest.get("shots", [])
    actors_manifest = manifest.get("actors", {})

    # Build slot <-> character mappings
    slot_to_character = {slot_id: info["character_id"] for slot_id, info in actors_manifest.items()}
    slot_to_obj_name = {slot_id: info.get("blend_object", info["character_id"]) for slot_id, info in actors_manifest.items()}

    # Open blend file if specified in manifest and not already open
    blend_file = manifest.get("blend_file", "previs_scene.blend")
    blend_full_path = os.path.join(os.path.dirname(manifest_path), blend_file)
    if os.path.exists(blend_full_path) and bpy.data.filepath != blend_full_path:
        bpy.ops.wm.open_mainfile(filepath=blend_full_path)
        print(f"  📂 Opened previs blend: {blend_full_path}")

    # Ensure textures and fallback materials
    _ensure_scene_materials()

    # Pre-get depth material
    depth_mat = get_or_create_depth_material()

    for shot_entry in shots_manifest:
        shot_id = shot_entry["shot_id"]
        if target_shot and shot_id != target_shot:
            continue

        shot_dir = os.path.join(out_dir, "shots", shot_id)
        os.makedirs(shot_dir, exist_ok=True)

        cam_name = shot_entry.get("camera", "CAM_master")
        cam_obj = bpy.data.objects.get(cam_name)
        if not cam_obj:
            cam_obj = bpy.context.scene.camera or next((o for o in bpy.data.objects if o.type == 'CAMERA'), None)

        if not cam_obj:
            print(f"  ⚠️ No camera found for {shot_id}. Skipping.")
            continue

        bpy.context.scene.camera = cam_obj

        # Render Start Frame and End Frame for every shot
        frames_to_render = [("start", shot_entry["start_frame"])]
        if shot_entry["end_frame"] > shot_entry["start_frame"]:
            frames_to_render.append(("end", shot_entry["end_frame"]))

        for frame_type, frame_num in frames_to_render:
            is_end_frame = (frame_type == "end")
            beauty_fn = "beauty_end.png" if is_end_frame else "beauty.png"
            depth_fn = "depth_end.png" if is_end_frame else "depth.png"
            id_fn = "id_pass_end.png" if is_end_frame else "id_pass.png"
            meta_fn = "metadata_end.json" if is_end_frame else "metadata.json"

            beauty_path = os.path.join(shot_dir, beauty_fn)
            depth_path = os.path.join(shot_dir, depth_fn)
            meta_path = os.path.join(shot_dir, meta_fn)

            # Jump to timeline frame
            bpy.context.scene.frame_set(frame_num)
            bpy.context.view_layer.update()

            # --- Compute Characters in Frame & Metadata ---
            cam_entry = {"name": cam_obj.name, "type": "previs"}
            chars_in_frame = _build_characters_in_frame(
                binding, cam_obj, cam_entry,
                hidden_slot_ids=set(),
                slot_to_character=slot_to_character,
                slot_to_obj_name=slot_to_obj_name
            )

            # --- Render Beauty Pass ---
            original_filepath = bpy.context.scene.render.filepath
            bpy.context.scene.render.filepath = beauty_path
            bpy.context.scene.view_layers[0].material_override = None

            print(f"  📸 Rendering {shot_id} ({frame_type.capitalize()} Frame) -> {beauty_fn}")
            try:
                bpy.ops.render.render(write_still=True)
            except Exception as e:
                print(f"  ❌ Error rendering beauty pass for {shot_id}: {e}")

            # --- Render Depth Pass ---
            bpy.context.scene.render.filepath = depth_path
            bpy.context.scene.view_layers[0].material_override = depth_mat
            try:
                bpy.ops.render.render(write_still=True)
            except Exception as e:
                print(f"  ❌ Error rendering depth pass for {shot_id}: {e}")

            bpy.context.scene.view_layers[0].material_override = None
            bpy.context.scene.render.filepath = original_filepath

            # --- Render ID Pass ---
            try:
                _render_id_pass(shot_dir, id_fn, binding, slot_to_obj_name)
            except Exception as e:
                print(f"  ⚠️ Error rendering ID pass for {shot_id}: {e}")

            shot_binding_entry = next((s for s in binding.get("shots", []) if s.get("shot_id") == shot_id), {})

            metadata = {
                "scene_id": scene_id,
                "shot_id": shot_id,
                "camera": cam_obj.name,
                "camera_type": shot_binding_entry.get("shot_type", "WS"),
                "archetype_id": binding.get("archetype_id", ""),
                "slots": binding.get("slots", {}),
                "characters_in_frame": chars_in_frame,
                "beauty_render_path": beauty_fn,
                "depth_render_path": depth_fn,
                "id_pass_path": id_fn,
                "frame_number": frame_num,
                "frame_type": frame_type,
            }

            with open(meta_path, "w") as f:
                json.dump(metadata, f, indent=2)

            print(f"  ✅ Saved metadata for {shot_id} ({frame_type}): {meta_path}")

    print(f"🏁 Previs render export complete for {scene_id}")


def _parse_argv():
    import argparse
    if "--" in sys.argv:
        argv = sys.argv[sys.argv.index("--") + 1:]
    else:
        argv = []

    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True, help="Path to previs_manifest.json")
    parser.add_argument("--binding", default=None, help="Path to binding.json")
    parser.add_argument("--out-dir", required=True, help="Output directory")
    parser.add_argument("--shot", default=None, help="Target shot ID")
    parser.add_argument("--force-render", action="store_true")

    return parser.parse_args(argv)


if __name__ == "__main__":
    args = _parse_argv()
    export_previs_renders(
        manifest_path=args.manifest,
        binding_path=args.binding,
        out_dir=args.out_dir,
        target_shot=args.shot,
        force_render=args.force_render,
    )
