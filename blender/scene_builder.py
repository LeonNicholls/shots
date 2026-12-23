"""
scene_builder.py (Legacy Wrapper)
================================

Redirects to scene_builder_v2.py for relational blocking.
Legacy coordinate-based blocking is deprecated.
"""

import os
import sys

# Redirect to v2
from . import scene_builder_v2 as sb2

def build_scene(json_path, props_lib, out_path):
    """Legacy entry point, now uses v2."""
    print("⚠️ [legacy] scene_builder.py is deprecated. Using scene_builder_v2.py...")
    return sb2.build_scene(json_path, props_lib, out_path)

def load_scene_from_json(json_path):
    """Legacy helper, no longer supported for coordinate data."""
    raise NotImplementedError("load_scene_from_json is deprecated. Use relational schema and build_scene.")

def main():
    sb2.main()

if __name__ == "__main__":
    main()
