#!/usr/bin/env python3
"""
scripts/decompose_standing_sets.py
==================================
Decomposes blender/standing_set_builders.py (26.5k lines) into:
  - blender/standing_sets/_common.py (shared lighting, action_zone, geometric macros)
  - blender/standing_sets/<set_id>.py (one file per standing set / dressing asset)
  - blender/standing_sets/__init__.py (auto-discovery registry loader)
  - blender/standing_set_builders.py (lightweight backwards-compatibility shim)
  - blender/sets/<set_id>.json (declarative JSON set descriptors)
"""

import ast
import json
import os
import re
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_HERE)
_BLENDER_DIR = os.path.join(_PROJECT_ROOT, "blender")
_MONOLITH_PATH = os.path.join(_BLENDER_DIR, "standing_set_builders.py")
_TARGET_DIR = os.path.join(_BLENDER_DIR, "standing_sets")
_SETS_DIR = os.path.join(_BLENDER_DIR, "sets")
_CATALOG_PATH = os.path.join(_BLENDER_DIR, "standing_sets_catalog.json")


def main():
    print(f"Reading monolith: {_MONOLITH_PATH}...")
    with open(_MONOLITH_PATH, "r", encoding="utf-8") as f:
        source = f.read()

    lines = source.splitlines()
    tree = ast.parse(source)

    # 1. Find all @register_set decorated functions
    # Store tuples of (set_id, func_name, start_line, end_line)
    builders = []
    
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            set_id = None
            for decorator in node.decorator_list:
                if isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Name) and decorator.func.id == "register_set":
                    if decorator.args and isinstance(decorator.args[0], ast.Constant) and isinstance(decorator.args[0].value, str):
                        set_id = decorator.args[0].value
                        break
            if set_id:
                # Find line range
                # node.lineno is the 'def' line or the decorator line in Python 3.8+
                # In ast, node.decorator_list has decorators. We want to start from the first decorator.
                start_line = node.decorator_list[0].lineno if node.decorator_list else node.lineno
                end_line = node.end_lineno if hasattr(node, "end_lineno") and node.end_lineno else node.lineno
                builders.append({
                    "set_id": set_id,
                    "func_name": node.name,
                    "start_line": start_line,
                    "end_line": end_line,
                    "node": node,
                })

    print(f"Found {len(builders)} standing set / dressing builders.")

    # 2. Extract preamble (everything before the first builder)
    first_builder_start = builders[0]["start_line"] - 1 # 0-indexed
    preamble_lines = lines[:first_builder_start]

    # Clean preamble: remove header comments about monolith registration if desired, keep functions
    os.makedirs(_TARGET_DIR, exist_ok=True)
    os.makedirs(_SETS_DIR, exist_ok=True)

    # Write blender/standing_sets/_common.py
    common_path = os.path.join(_TARGET_DIR, "_common.py")
    print(f"Writing shared primitives and macros to {common_path}...")
    
    common_content = '"""\n_common.py\n==========\nShared lighting primitives, action_zone helpers, and geometric macros for standing sets.\n"""\n\n'
    common_content += "import bpy\nfrom math import radians\nfrom mathutils import Vector\n\n"
    common_content += "from asset_dsl import (\n    AssetCollection,\n    box, cylinder, cone, sphere, torus, plane,\n    origin_empty,\n)\nimport asset_dsl\nfrom registry import register_set\n\n"
    
    # Extract helper code from preamble (from line ~68 onwards in original)
    # Find start of light helpers
    helper_start_idx = 0
    for idx, line in enumerate(preamble_lines):
        if "_link_light" in line or "TEMPORARY: light primitive helpers" in line:
            helper_start_idx = idx
            break

    common_content += "\n".join(preamble_lines[helper_start_idx:]) + "\n"

    with open(common_path, "w", encoding="utf-8") as f:
        f.write(common_content)

    # 3. Write each individual builder file in blender/standing_sets/<set_id>.py
    for b in builders:
        set_id = b["set_id"]
        func_name = b["func_name"]
        start_idx = b["start_line"] - 1
        end_idx = b["end_line"]
        
        # Grab function source lines
        func_lines = lines[start_idx:end_idx]
        
        module_path = os.path.join(_TARGET_DIR, f"{set_id}.py")
        print(f"  Writing set module: {set_id} -> {module_path}")

        module_content = f'"""\nstanding_sets/{set_id}.py\n{"=" * (len(set_id) + 17)}\nStanding set builder for {set_id}.\n"""\n\n'
        module_content += "from math import radians\nfrom mathutils import Vector\nimport bpy\n\n"
        module_content += "from asset_dsl import (\n    AssetCollection,\n    box, cylinder, cone, sphere, torus, plane,\n    origin_empty,\n)\n"
        module_content += "from registry import register_set\n"
        module_content += "from ._common import *\n\n\n"
        module_content += "\n".join(func_lines) + "\n"

        with open(module_path, "w", encoding="utf-8") as f:
            f.write(module_content)

    # 4. Write blender/standing_sets/__init__.py
    init_path = os.path.join(_TARGET_DIR, "__init__.py")
    print(f"Writing package loader to {init_path}...")

    init_content = '"""\nstanding_sets\n=============\nModular registry of all standing set builders.\nEach set lives in its own module and registers via @register_set.\n"""\n\n'
    init_content += "import os\nimport importlib\nfrom registry import STANDING_SET_BUILDERS, register_set\n\n"
    init_content += "# Auto-import all set modules in this directory\n"
    init_content += "_HERE = os.path.dirname(os.path.abspath(__file__))\n"
    init_content += "for _fname in sorted(os.listdir(_HERE)):\n"
    init_content += '    if _fname.endswith(".py") and not _fname.startswith("_"):\n'
    init_content += '        _mod_name = _fname[:-3]\n'
    init_content += '        importlib.import_module(f".{_mod_name}", package=__name__)\n\n'
    init_content += '__all__ = ["STANDING_SET_BUILDERS", "register_set"]\n'

    with open(init_path, "w", encoding="utf-8") as f:
        f.write(init_content)

    # 5. Write lightweight shim to blender/standing_set_builders.py
    print(f"Rewriting backwards-compatibility shim: {_MONOLITH_PATH}...")
    shim_content = '"""\nstanding_set_builders.py\n========================\nBackwards-compatibility shim for standing set builders.\nAll standing sets are now modularized in blender/standing_sets/.\n"""\n\n'
    shim_content += "from registry import STANDING_SET_BUILDERS, register_set\n"
    shim_content += "from standing_sets import *\n"
    shim_content += "from standing_sets._common import (\n"
    shim_content += "    point_light, spot_light, area_light, action_zone,\n"
    shim_content += ")\n\n"
    shim_content += '__all__ = ["STANDING_SET_BUILDERS", "register_set"]\n'

    with open(_MONOLITH_PATH, "w", encoding="utf-8") as f:
        f.write(shim_content)

    # 6. Generate individual blender/sets/<set_id>.json descriptors
    if os.path.exists(_CATALOG_PATH):
        print(f"Exporting declarative set descriptors from {_CATALOG_PATH} to {_SETS_DIR}...")
        with open(_CATALOG_PATH, "r", encoding="utf-8") as f:
            catalog = json.load(f)

        for set_id, set_data in catalog.get("sets", {}).items():
            set_json_path = os.path.join(_SETS_DIR, f"{set_id}.json")
            # Only create if it doesn't already exist or if updating
            descriptor = {
                "set_id": set_id,
                "summary": set_data.get("summary", ""),
                "description": set_data.get("description", ""),
                "dimensions_m": set_data.get("dimensions_m", [10, 10, 3]),
                "lighting_style": set_data.get("lighting_style", "interior natural daylight"),
                "lighting_preset": "warm_indoors",
                "keywords": set_data.get("keywords", [set_id]),
                "compatible_archetypes": set_data.get("compatible_archetypes", []),
                "action_zones": set_data.get("action_zones", []),
                "wall_features": set_data.get("wall_features", {}),
            }
            if "master_cameras" in set_data:
                descriptor["master_cameras"] = set_data["master_cameras"]

            with open(set_json_path, "w", encoding="utf-8") as f:
                json.dump(descriptor, f, indent=2)
                f.write("\n")

    print(" Decomposition complete!")


if __name__ == "__main__":
    main()
