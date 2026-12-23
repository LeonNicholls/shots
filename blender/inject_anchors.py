#!/usr/bin/env python3
"""
inject_anchors.py
=================
Automated script to surgically inject anchor camera and target snap points
into all standing sets in standing_set_builders.py.
"""

import os
import json

_HERE = os.path.dirname(os.path.abspath(__file__))
CATALOG_PATH = os.path.join(_HERE, "standing_sets_catalog.json")
BUILDERS_PATH = os.path.join(_HERE, "standing_set_builders.py")

# Dressing assets registered in STANDING_SET_BUILDERS that do not get anchors
DRESSING_ONLY = {
    "steel_barrel", "wooden_pallet", "tire_stack", "railing", "red_velvet_cake",
    "refrigerator", "round_cafe_table", "sink_kitchen", "sink_pedestal",
    "small_envelope", "small_package", "small_table", "sofa_3seat",
    "square_table", "staircase", "stove", "streetlamp", "table_lamp",
    "throw_pillow", "toilet", "trash_can", "tree", "tree_deciduous",
    "tree_evergreen", "tv_flatscreen", "tv_screen", "votive",
    "waiting_room_chairs", "wall_partial", "wardrobe", "wheelchair",
    "whiteboard", "window", "wine_glass", "witness_stand"
}

# Sets that already have manually added anchors
ALREADY_DONE = {"restaurant_main"}

# Anchor camera placement constants
# PULLBACK: how far inside the wall the camera sits (meters from half-dim)
# NARROW_CLAMP_RATIO: for narrow rooms, clamp offset to this fraction of half-dim
# to prevent camera-inside-wall situations.
ANCHOR_CAM_PULLBACK_M = 1.5
ANCHOR_CAM_NARROW_CLAMP_RATIO = 0.33


def anchor_cam_offset(half_dim: float) -> float:
    """Compute anchor camera offset from room center with narrow-room clamping.

    Places the camera PULLBACK meters inside the wall, but for narrow rooms
    (where half_dim - PULLBACK < half_dim * CLAMP_RATIO), clamps to CLAMP_RATIO
    of the half-dimension to avoid clipping into walls."""
    return max(half_dim - ANCHOR_CAM_PULLBACK_M,
               half_dim * ANCHOR_CAM_NARROW_CLAMP_RATIO)


def main():
    print(f"Loading catalog from {CATALOG_PATH}...")
    with open(CATALOG_PATH, "r") as f:
        catalog = json.load(f)

    sets_metadata = catalog.get("sets", {})

    print(f"Reading {BUILDERS_PATH}...")
    with open(BUILDERS_PATH, "r") as f:
        lines = f.readlines()

    updated_lines = []
    i = 0
    total_injected = 0

    while i < len(lines):
        line = lines[i]
        updated_lines.append(line)

        # Look for def build_<set_id>():
        if line.strip().startswith("def build_") and line.strip().endswith("():"):
            func_name = line.strip().split()[1].split("(")[0]
            set_id = func_name[len("build_"):]

            if set_id in sets_metadata and set_id not in DRESSING_ONLY and set_id not in ALREADY_DONE:
                print(f"👉 Processing standing set: {set_id}...")
                
                # Fetch dimensions
                dims = sets_metadata[set_id].get("dimensions_m", [4.0, 4.0, 2.7])
                W = dims[0] if dims[0] > 0 else 4.0
                D = dims[1] if dims[1] > 0 else 4.0
                H = dims[2] if dims[2] > 0 else 2.7

                # Manual override for psych_ward_observation depth
                if set_id == "psych_ward_observation":
                    D = 7.0

                w_half = W / 2.0
                d_half = D / 2.0

                # Compute safe camera distance offsets using named constants
                w_offset = anchor_cam_offset(w_half)
                d_offset = anchor_cam_offset(d_half)

                # Find the 'with AssetCollection' block and its end
                with_block_started = False
                with_block_line_index = -1
                with_block_lines = []
                j = i + 1

                while j < len(lines):
                    sub_line = lines[j]
                    
                    if f'with AssetCollection("{set_id}")' in sub_line:
                        with_block_started = True
                        with_block_line_index = j

                    # If the with block has started, look for the end of the indentation block
                    # The build function has indentation of 4 spaces. The 'with' block has 8.
                    # A line that drops back to <= 4 spaces (unless empty) signals the end of the with block.
                    if with_block_started and j > with_block_line_index:
                        stripped = sub_line.strip()
                        indent = len(sub_line) - len(sub_line.lstrip(' '))
                        
                        if stripped and not stripped.startswith('#') and indent <= 4:
                            # We found the end of the function/with-block!
                            # Let's backtrack to the last non-empty line before it and insert our anchor code
                            insert_index = j
                            while insert_index > i:
                                prev_line = lines[insert_index - 1]
                                if prev_line.strip() and not prev_line.strip().startswith('#'):
                                    break
                                insert_index -= 1
                            
                            # Let's generate the background camera snap points code
                            anchor_code = f"""
        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -{d_offset:.2f}, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if {D:.2f} > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -{d_offset:.2f}, 1.5))
        ac.snap("anchor_target_wall_north", (0, {d_half:.2f}, 1.5))

        ac.snap("anchor_cam_wall_south", (0, {d_offset:.2f}, 1.5))
        ac.snap("anchor_target_wall_south", (0, -{d_half:.2f}, 1.5))

        ac.snap("anchor_cam_wall_east", (-{w_offset:.2f}, 0, 1.5))
        ac.snap("anchor_target_wall_east", ({w_half:.2f}, 0, 1.5))

        ac.snap("anchor_cam_wall_west", ({w_offset:.2f}, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-{w_half:.2f}, 0, 1.5))
"""
                            # Insert the generated code
                            # We will insert it at insert_index in the final output stream,
                            # but we are parsing the original lines. So we'll append the rest of
                            # the lines up to insert_index, then the code, then update i to insert_index.
                            for k in range(i + 1, insert_index):
                                updated_lines.append(lines[k])
                            
                            updated_lines.append(anchor_code)
                            i = insert_index - 1
                            total_injected += 1
                            break
                    j += 1
        i += 1

    print(f"Writing changes to {BUILDERS_PATH}...")
    with open(BUILDERS_PATH, "w") as f:
        f.writelines(updated_lines)

    print(f"✨ Successfully injected background anchors into {total_injected} standing sets!")

if __name__ == "__main__":
    main()

