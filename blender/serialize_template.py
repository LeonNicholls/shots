"""
serialize_template.py
=====================

Tool for synchronizing Blender (.blend) data with template metadata (template.json).
Also supports emitting a Python representation (source.py) for git diffing.
"""

import bpy
import json
import os
import sys
import math
from mathutils import Vector, Euler
from typing import List, Dict, Any, Optional, Tuple

def serialize_template(blend_path: str, json_path: str, emit_python: bool = False):
    print(f"📦 Serializing template: {blend_path}")
    
    # 1. Load the template metadata
    with open(json_path, 'r') as f:
        template_data = json.load(f)
    
    # 2. Iterate through cameras in Blender and update manifest
    cameras_manifest = []
    for obj in bpy.data.objects:
        if obj.type == 'CAMERA' and obj.name.startswith("CAM_"):
            cam_entry = {
                "name": obj.name,
                "type": obj.get("shot_type", "MS"), # Default if missing
                "use_for": list(obj.get("use_for", ["dialogue_exchange"])),
                "hide": list(obj.get("hide", []))
            }
            # Handle string-stored hide manifest (comma separated)
            hide_prop = obj.get("hide_for_render", "")
            if hide_prop:
                cam_entry["hide"] = [s.strip() for s in hide_prop.split(",")]
                
            cameras_manifest.append(cam_entry)
    
    template_data["cameras"] = cameras_manifest
    
    # 3. Save updated template.json
    with open(json_path, 'w') as f:
        json.dump(template_data, f, indent=2)
    print(f"✅ Updated {json_path}")
    
    # 4. Emit source.py if requested
    if emit_python:
        source_py_path = os.path.join(os.path.dirname(json_path), "source.py")
        _emit_source_py(source_py_path)
        print(f"✅ Emitted {source_py_path}")

def _emit_source_py(path: str):
    """Generates a Python script that represents the current scene state."""
    with open(path, 'w') as f:
        f.write('"""\nGenerated source record for archetype.\n"""\n\n')
        f.write('import bpy\n')
        f.write('from mathutils import Vector, Euler\n\n')
        f.write('# Object State:\n')
        for obj in bpy.data.objects:
            if obj.type in ['EMPTY', 'CAMERA', 'LIGHT', 'MESH']:
                f.write(f'# {obj.name} ({obj.type})\n')
                f.write(f'#   location: {tuple(obj.location)}\n')
                f.write(f'#   rotation: {tuple(obj.rotation_euler)}\n')
                if obj.type == 'CAMERA':
                    f.write(f'#   lens: {obj.data.lens}\n')
                    for key, val in obj.items():
                        if key not in ['_RNA_UI']:
                            f.write(f'#   custom_prop: {key} = {val}\n')
                f.write('\n')

def _parse_argv():
    import argparse
    if "--" in sys.argv:
        argv = sys.argv[sys.argv.index("--") + 1:]
    else:
        argv = []
    
    parser = argparse.ArgumentParser()
    parser.add_argument("--blend", required=True)
    parser.add_argument("--json", required=True)
    parser.add_argument("--emit-python", action="store_true")
    
    args = parser.parse_args(argv)
    return args

if __name__ == "__main__":
    args = _parse_argv()
    # If blend file is not the current one, open it
    if os.path.exists(args.blend) and os.path.abspath(args.blend) != bpy.data.filepath:
        bpy.ops.wm.open_mainfile(filepath=args.blend)
        
    serialize_template(args.blend, args.json, args.emit_python)
