#!/usr/bin/env python3
"""
sync_object_transform.py

Blender helper script to sync object location, rotation, and scale (world-space or local) from a source .blend file to one or more target .blend files.

Usage via command line:
  # Sync same camera/object to a single target shot:
  blender --background --python blender/sync_object_transform.py -- \
    --source output/.../shot_files/shot_004.blend \
    --target output/.../shot_files/shot_010.blend \
    --object LIEUTENANT.rig \
    --source-frame 10 \
    --target-frame 1

  # Sync camera to ALL subsequent shots matching a pattern (using --subsequent):
  blender --background --python blender/sync_object_transform.py -- \
    --source output/.../shot_files/shot_005.blend \
    --target output/.../shot_files/shot_*.blend \
    --object CAM_cu_b_clean \
    --subsequent \
    --source-frame 1 \
    --target-frame 1

  # Transfer transform between DIFFERENT object names (SOURCE:TARGET):
  blender --background --python blender/sync_object_transform.py -- \
    --source output/.../shot_files/shot_001.blend \
    --target output/.../shot_files/shot_002.blend \
    --object LIEUTENANT.rig:DR_VALENTINE.rig \
    --source-frame 10 \
    --target-frame 1

Arguments:
  --source, -s         Path to source .blend file containing the updated object transform.
  --target, -t         Path(s) to target .blend file(s) to update (supports shell globs like shot_*.blend).
  --object, -o         Name(s) of object(s) to sync. Supports 'SOURCE:TARGET' or 'SOURCE=TARGET' mapping.
  --source-object, -so Explicit source object name.
  --target-object, -to Explicit target object name.
  --source-frame, -sf  Frame number to read transform from in source file (default: 10).
  --target-frame, -tf  Frame number to keyframe transform in target file (default: 1).
  --subsequent         Only apply sync to target shot files numbered AFTER the source shot.
  --local              Sync raw local location instead of world-space matrix.
  --no-keyframe        Update transform without inserting keyframes.
"""

import sys
import os
import re
import argparse
import bpy
import mathutils

def parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    else:
        argv = []

    parser = argparse.ArgumentParser(description="Sync object transforms across Blender shot files.")
    parser.add_argument("--source", "-s", required=True, help="Source .blend file path")
    parser.add_argument("--target", "-t", required=True, nargs="+", help="Target .blend file path(s)")
    parser.add_argument("--object", "-o", nargs="+", help="Object name(s) or 'SOURCE:TARGET' mapping(s)")
    parser.add_argument("--source-object", "-so", help="Explicit source object name")
    parser.add_argument("--target-object", "-to", help="Explicit target object name")
    parser.add_argument("--source-frame", "-sf", type=int, default=10, help="Source frame to copy from (default: 10)")
    parser.add_argument("--target-frame", "-tf", type=int, default=1, help="Target frame to keyframe in (default: 1)")
    parser.add_argument("--subsequent", action="store_true", help="Only apply sync to shot files numbered after the source shot")
    parser.add_argument("--local", action="store_true", help="Sync raw local coordinates instead of world-space matrix")
    parser.add_argument("--no-keyframe", action="store_true", help="Disable inserting keyframes")

    args = parser.parse_args(argv)

    mappings = []
    if args.source_object and args.target_object:
        mappings.append((args.source_object, args.target_object))
    elif args.source_object or args.target_object:
        parser.error("Both --source-object and --target-object must be provided together.")

    if args.object:
        for item in args.object:
            if ":" in item:
                src, tgt = item.split(":", 1)
            elif "=" in item:
                src, tgt = item.split("=", 1)
            else:
                src, tgt = item, item
            mappings.append((src.strip(), tgt.strip()))

    if not mappings:
        parser.error("You must specify either --object or both --source-object and --target-object.")

    args.mappings = mappings
    return args

def extract_shot_num(filepath):
    match = re.search(r"shot_(\d+)", os.path.basename(filepath))
    return int(match.group(1)) if match else None

def get_object_transforms(source_path, mappings, frame):
    if not os.path.exists(source_path):
        raise FileNotFoundError(f"Source file not found: {source_path}")

    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(source_path))
    bpy.context.scene.frame_set(frame)

    transforms = {}
    for src_name, tgt_name in mappings:
        obj = bpy.data.objects.get(src_name)
        if not obj:
            candidates = [o for o in bpy.data.objects if src_name.lower() in o.name.lower()]
            if candidates:
                obj = candidates[0]
                print(f"  ℹ️ Found source object match: '{obj.name}' for query '{src_name}'")

        if not obj:
            print(f"  ⚠️ Warning: Source object '{src_name}' not found in source file {source_path}")
            continue

        # Convert matrix_world to 4x4 tuple for serialization
        matrix_tuple = tuple(tuple(row) for row in obj.matrix_world)

        transforms[tgt_name] = {
            "source_name": obj.name,
            "target_name": tgt_name,
            "matrix_world": matrix_tuple,
            "location": tuple(obj.location),
            "rotation_euler": tuple(obj.rotation_euler),
            "scale": tuple(obj.scale)
        }
        print(f"  📍 Extracted '{obj.name}' at frame {frame}: world_loc={obj.matrix_world.translation.to_tuple()}")

    return transforms

def apply_transforms_to_target(target_path, transforms, target_frame, use_local=False, insert_keyframe=True):
    if not os.path.exists(target_path):
        print(f"  ⚠️ Target file not found: {target_path}")
        return False

    target_abs = os.path.abspath(target_path)
    bpy.ops.wm.open_mainfile(filepath=target_abs)
    bpy.context.scene.frame_set(target_frame)

    updated_count = 0
    for tgt_name, tf in transforms.items():
        obj = bpy.data.objects.get(tgt_name)
        if not obj:
            candidates = [o for o in bpy.data.objects if tgt_name.lower() in o.name.lower()]
            if candidates:
                obj = candidates[0]

        if not obj:
            print(f"  ⚠️ Target object '{tgt_name}' not found in target file {os.path.basename(target_path)}")
            continue

        if getattr(obj, "library", None) is not None:
            print(f"  ⚠️ Target object '{obj.name}' is a read-only linked library object in {os.path.basename(target_path)}. Skipping.")
            continue

        if use_local:
            obj.location = tf["location"]
            obj.rotation_euler = tf["rotation_euler"]
            obj.scale = tf["scale"]
        else:
            # Set world-space matrix directly — Blender computes the local location/rotation relative to parent
            mat = mathutils.Matrix(tf["matrix_world"])
            obj.matrix_world = mat

        if insert_keyframe:
            obj.keyframe_insert(data_path="location", frame=target_frame)
            obj.keyframe_insert(data_path="rotation_euler", frame=target_frame)

        updated_count += 1
        src_label = tf["source_name"]
        print(f"  ✅ Synced '{src_label}' -> '{obj.name}' in {os.path.basename(target_path)} (Frame {target_frame}) -> world_loc={obj.matrix_world.translation.to_tuple()}")

    if updated_count > 0:
        bpy.ops.wm.save_mainfile()
        return True
    return False

def main():
    args = parse_args()
    print(f"🔄 [sync-transform] Extracting object transforms from {args.source}...")

    transforms = get_object_transforms(args.source, args.mappings, args.source_frame)
    if not transforms:
        print("❌ No object transforms extracted. Aborting.")
        sys.exit(1)

    source_shot_num = extract_shot_num(args.source)

    target_paths = args.target
    if args.subsequent and source_shot_num is not None:
        filtered_targets = []
        for t in target_paths:
            t_num = extract_shot_num(t)
            if t_num is not None and t_num <= source_shot_num:
                continue
            filtered_targets.append(t)
        target_paths = filtered_targets

    insert_keyframe = not args.no_keyframe
    print(f"🔄 [sync-transform] Applying world-space transforms to {len(target_paths)} target file(s)...")

    for target_path in target_paths:
        apply_transforms_to_target(target_path, transforms, args.target_frame, use_local=args.local, insert_keyframe=insert_keyframe)

    print("🎉 Sync completed successfully!")

if __name__ == "__main__":
    main()
