import os
import sys
import argparse
import json
import bpy
import math
from mathutils import Vector, Euler

# Add current script directory and blender dir to sys.path
script_dir = os.path.dirname(os.path.realpath(__file__))
sys.path.append(script_dir)
project_root = os.path.abspath(os.path.join(script_dir, '..', '..', '..', '..'))
sys.path.append(os.path.join(project_root, 'blender'))

import scene_builder_v2 as sb2
import pose_retarget
import passes

def main():
    if "--" not in sys.argv: return
    argv = sys.argv[sys.argv.index("--") + 1:]
    parser = argparse.ArgumentParser()
    parser.add_argument("--spec", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--phases", default="block,render,style,motion")
    args = parser.parse_args(argv)

    with open(args.spec, 'r') as f:
        spec = json.load(f)

    os.makedirs(args.out_dir, exist_ok=True)
    
    lib_path = os.path.join(project_root, 'blender', 'props_library.blend')
    blend_path = os.path.join(args.out_dir, "scene.blend")
    
    print(f"🎬 [relational] Compiling scene {spec.get('scene_id')}...")
    
    # Use the new relational resolver
    temp_json = os.path.join(args.out_dir, "temp_relational.json")
    relational_data = spec.get('relational_blocking') or spec
    
    with open(temp_json, 'w') as f:
        json.dump(relational_data, f)
        
    sb2.build_scene(temp_json, lib_path, blend_path)

    active_phases = args.phases.split(',')
    if 'render' in active_phases:
        # 1. Render Cinematic Shots
        for shot in relational_data.get('shots', []):
            cam_name = f"CAM_{shot['shot_id']}"
            passes.render_shot(shot['shot_id'], args.out_dir, camera_name=cam_name)
            
        # 2. Render Orthographic Debug Views
        # Create debug cameras
        sb2.create_debug_cameras(relational_data["room"]["size_m"])
        
        # Hide room shell for debug renders
        sb2.hide_room_shell(True)
        
        debug_dir = os.path.join(args.out_dir, "debug")
        os.makedirs(debug_dir, exist_ok=True)
        for debug_cam in ["DEBUG_Top", "DEBUG_Front", "DEBUG_Right", "DEBUG_Left"]:
             # Render debug view to a specific path
             # Note: render_shot currently saves to shots/<shot_id>/beauty.png
             # We'll adapt it to save to debug/ folder if name starts with DEBUG
             passes.render_shot(debug_cam, args.out_dir, camera_name=debug_cam)
             
        # Restore room shell
        sb2.hide_room_shell(False)

    print(f"✅ Scene setup complete. Saved to {blend_path}")

if __name__ == "__main__":
    main()
