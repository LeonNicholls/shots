#!/usr/bin/env python3
"""generate_all_specs.py — Compiles audited, canonical set_spec.json files for all standing sets.

Reads standing sets from blender/standing_sets_catalog.json, maps them to canonical blueprints
in references/location_layouts.json, enforces Command Position rules and spatial ergonomics,
and exports validated set_spec.json files to blender/sets/generator/specs/.
"""

import os
import sys
import json
import argparse
from typing import Dict, Any, List

_HERE = os.path.dirname(os.path.abspath(__file__))
_WORKSPACE_DIR = os.path.abspath(os.path.join(_HERE, "..", "..", ".."))
sys.path.append(_HERE)

from location_layouts import resolve_location_layout, audit_and_normalize_set_spec

_CATALOG_PATH = os.path.join(_WORKSPACE_DIR, "blender", "standing_sets_catalog.json")
_MANIFEST_PATH = os.path.join(_WORKSPACE_DIR, "blender", "archetype_manifest.json")
_SPECS_OUTPUT_DIR = os.path.join(_HERE, "specs")


def derive_scene_slug(set_id: str) -> str:
    """Generates an authentic cinematic screenplay slug for a standing set."""
    slug_tokens = set_id.upper().replace("_", " ")
    if "HOUSE" in slug_tokens:
        slug_tokens = slug_tokens.replace("HOUSE", "RESIDENCE")
    if "POLICE" in slug_tokens:
        slug_tokens = slug_tokens.replace("POLICE", "POLICE PRECINCT")
    return f"INT. {slug_tokens} - DAY"


def derive_hero_props_for_set(set_id: str, blueprint: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Derives 2-3 motivated hero props grounded on set surfaces."""
    b_type = blueprint.get("location_type", "")

    if "office" in b_type or "office" in set_id:
        return [
            {
                "id": "$CASE_DOSSIER",
                "placement_type": "surface",
                "zone": "captain_at_desk_zone",
                "surface": "executive_desk",
                "character": None,
                "prompt": "Thick manila case file dossier with red urgent stamp",
                "role": "solving_clue"
            },
            {
                "id": "$DESK_LAMP",
                "placement_type": "surface",
                "zone": "captain_at_desk_zone",
                "surface": "executive_desk",
                "character": None,
                "prompt": "Vintage green glass banker lamp casting warm pool",
                "role": "atmosphere"
            }
        ]
    elif "interrogation" in b_type or "interrogation" in set_id:
        return [
            {
                "id": "$EVIDENCE_BAG",
                "placement_type": "surface",
                "zone": "interrogator_table_zone",
                "surface": "interrogation_table",
                "character": None,
                "prompt": "Sealed plastic evidence bag containing forensic audio cassette",
                "role": "solving_clue"
            },
            {
                "id": "$WATER_CUP",
                "placement_type": "surface",
                "zone": "suspect_chair_zone",
                "surface": "interrogation_table",
                "character": None,
                "prompt": "Crinkled paper water cup with trembling water surface",
                "role": "atmosphere"
            }
        ]
    elif "hospital" in b_type or "hospital" in set_id:
        return [
            {
                "id": "$VITALS_MONITOR",
                "placement_type": "surface",
                "zone": "patient_in_bed_zone",
                "surface": "bedside_table",
                "character": None,
                "prompt": "Digital hospital vitals telemetry monitor with glowing green EKG pulse",
                "role": "atmosphere"
            },
            {
                "id": "$MEDICAL_CLIPBOARD",
                "placement_type": "surface",
                "zone": "bedside_standing_zone",
                "surface": "bedside_table",
                "character": None,
                "prompt": "Stainless steel medical clipboard with diagnostic charts",
                "role": "solving_clue"
            }
        ]
    elif "dining" in b_type or "restaurant" in set_id or "diner" in set_id or "coffee" in set_id:
        return [
            {
                "id": "$TABLE_CANDLE",
                "placement_type": "surface",
                "zone": "host_seated_zone",
                "surface": "dining_table",
                "character": None,
                "prompt": "Glass votive candle casting flickering golden reflection on polished table",
                "role": "atmosphere"
            },
            {
                "id": "$CERAMIC_MUG",
                "placement_type": "surface",
                "zone": "guest_seated_zone",
                "surface": "dining_table",
                "character": None,
                "prompt": "White ceramic diner coffee mug with rising steam",
                "role": "hero"
            }
        ]
    elif "transit" in b_type or "airplane" in set_id or "subway" in set_id:
        return [
            {
                "id": "$PASSENGER_BRIEFCASE",
                "placement_type": "floor",
                "zone": "window_seat_W_zone",
                "surface": "cabin_floor",
                "character": None,
                "prompt": "Leather attaché case stowed beneath seat",
                "role": "solving_clue"
            }
        ]
    else:
        return [
            {
                "id": "$HERO_ITEM",
                "placement_type": "surface",
                "zone": "center_floor_zone" if "warehouse" in set_id else "primary_station_zone",
                "surface": "primary_surface",
                "character": None,
                "prompt": "Motivated location prop with dramatic visual presence",
                "role": "hero"
            }
        ]


def compile_set_spec(set_id: str, catalog_entry: Dict[str, Any], manifest: Dict[str, Any]) -> Dict[str, Any]:
    """Compiles a complete, normalized set_spec dictionary for a standing set."""
    blueprint = resolve_location_layout(set_id)
    if not blueprint:
        raise ValueError(f"No location blueprint found for '{set_id}'")

    # 1. Proportions: Take maximum across catalog and blueprint
    cat_dims = catalog_entry.get("dimensions_m", [5.0, 5.0, 2.8])
    bp_dims = blueprint.get("room_proportions", [5.0, 5.0, 2.8])
    dims = [
        max(float(cat_dims[0]), float(bp_dims[0])),
        max(float(cat_dims[1]), float(bp_dims[1])),
        max(float(cat_dims[2]), float(bp_dims[2])),
    ]

    # 2. Compatible Archetypes: Catalog archetypes validated against manifest
    comp_arch = []
    for a in catalog_entry.get("compatible_archetypes", []):
        if a in manifest and a not in comp_arch:
            comp_arch.append(a)
    for a in blueprint.get("compatible_archetypes", []):
        if a in manifest and a not in comp_arch:
            comp_arch.append(a)

    if not comp_arch:
        comp_arch = ["monologue_solo"]

    # 3. Walls: Merge catalog wall features with blueprint semantics
    wall_features = catalog_entry.get("wall_features", {})
    wall_semantics = blueprint.get("wall_semantics", {})
    walls = {}
    for d in ["north", "south", "east", "west"]:
        cat_w = wall_features.get(d, "").strip()
        bp_w = wall_semantics.get(d, "").replace("_", " ").strip()
        if cat_w and bp_w:
            walls[d] = f"{cat_w.capitalize()} with {bp_w}"
        elif cat_w:
            walls[d] = cat_w.capitalize()
        elif bp_w:
            walls[d] = f"Solid painted wall featuring {bp_w}"
        else:
            walls[d] = "Solid painted wall"

    # 4. Action Zones: Synthesize from canonical blueprint action zones
    zones = []
    canonical_zones = blueprint.get("canonical_action_zones", [])
    primary_furn = blueprint.get("primary_furniture", {}).get("type", "primary furniture").replace("_", " ")

    for cz in canonical_zones:
        zid = cz.get("id")
        posture = cz.get("posture", "standing")
        facing = cz.get("facing", "south")
        role = cz.get("role", "actor")
        desc = cz.get("description", "")
        furniture = primary_furn if ("desk" in zid or "table" in zid or "bunk" in zid or "bed" in zid) else "floor area"
        if "chair" in zid or "seat" in zid:
            furniture = f"{primary_furn} chair"
        elif "door" in zid or "entrance" in zid or "threshold" in zid:
            furniture = "doorway entrance threshold"
        elif "window" in zid:
            furniture = "window sill area"

        wall = "center"
        if "north" in facing or "south" in zid or "entrance" in zid:
            wall = "south"
        elif "south" in facing or "north" in zid:
            wall = "north"
        elif "east" in facing:
            wall = "west"
        elif "west" in facing:
            wall = "east"

        zones.append({
            "id": zid,
            "posture": posture,
            "furniture": furniture,
            "facing": facing,
            "wall": wall,
            "role": role,
            "description": desc
        })

    # Also keep any specialized action zones from catalog if not duplicated
    existing_zids = {z["id"].lower() for z in zones}
    for cat_z in catalog_entry.get("action_zones", []):
        zname = cat_z.get("name", "")
        if zname and zname.lower() not in existing_zids and len(zones) < 8:
            posture = "seated" if any("seat" in t for t in cat_z.get("archetype_tags", [])) else "standing"
            zones.append({
                "id": zname,
                "posture": posture,
                "furniture": "specialized area",
                "facing": "south" if posture == "seated" else "north",
                "wall": "center",
                "role": "coverage"
            })
            existing_zids.add(zname.lower())

    # 5. Hero Props
    hero_props = derive_hero_props_for_set(set_id, blueprint)

    # 6. Lighting
    lighting_style = catalog_entry.get("lighting_style", "interior natural daylight")
    lighting = {
        "ambient": "0.2 lux cool ambient fill",
        "key": "0.85 lux motivated primary source",
        "fill": "0.4 lux soft indirect bounce",
        "practical": f"Motivated practical lighting matching {lighting_style}"
    }

    spec = {
        "set_id": set_id,
        "slug": derive_scene_slug(set_id),
        "description": catalog_entry.get("description", blueprint.get("description", "")),
        "dimensions_m": [round(dims[0], 2), round(dims[1], 2), round(dims[2], 2)],
        "walls": walls,
        "zones": zones,
        "hero_props": hero_props,
        "lighting": lighting,
        "compatible_archetypes": comp_arch,
        "cinematic_trope": blueprint.get("location_type", set_id),
        "lighting_preset": set_id,
        "dressing_kits": [
            f"{set_id}_kit",
            "cable_run_bundle" if "tech" in set_id or "office" in set_id else "architectural_trim"
        ]
    }

    # 7. Audit and normalize via canonical layout blueprint
    normalized_spec, _ = audit_and_normalize_set_spec(spec, strict=False)
    return normalized_spec


def main():
    parser = argparse.ArgumentParser(description="Generate audited set_spec.json files for all standing sets")
    parser.add_argument("--out-dir", default=_SPECS_OUTPUT_DIR, help="Output directory for generated set specs")
    parser.add_argument("--validate", action="store_true", help="Validate all generated set specs against archetype manifest")
    args = parser.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)

    if not os.path.exists(_CATALOG_PATH):
        print(f"❌ Error: Catalog not found at {_CATALOG_PATH}")
        sys.exit(1)

    with open(_CATALOG_PATH, "r", encoding="utf-8") as f:
        catalog = json.load(f)

    if not os.path.exists(_MANIFEST_PATH):
        print(f"❌ Error: Archetype manifest not found at {_MANIFEST_PATH}")
        sys.exit(1)

    with open(_MANIFEST_PATH, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    sets = catalog.get("sets", {})
    print(f"📋 Compiling audited set specifications for {len(sets)} standing sets...")

    generated = 0
    errors = 0

    for set_id, entry in sorted(sets.items()):
        try:
            spec = compile_set_spec(set_id, entry, manifest)
            out_file = os.path.join(args.out_dir, f"{set_id}_spec.json")
            with open(out_file, "w", encoding="utf-8") as f:
                json.dump(spec, f, indent=2)
                f.write("\n")
            generated += 1
            print(f"  ✅ {set_id:30s} -> {spec['cinematic_trope']:22s} ({len(spec['zones'])} zones, {spec['dimensions_m']})")
        except Exception as e:
            errors += 1
            print(f"  ❌ {set_id:30s} -> Error: {e}")

    print(f"\n🎉 Finished: {generated} set specs compiled into {args.out_dir} ({errors} errors).")

    if args.validate or errors == 0:
        print("\n🔍 Running Validation Checks Across Generated Specs...")
        val_errors = 0
        for set_id in sets.keys():
            spec_path = os.path.join(args.out_dir, f"{set_id}_spec.json")
            if not os.path.exists(spec_path):
                print(f"  ❌ Missing spec file: {spec_path}")
                val_errors += 1
                continue
            with open(spec_path, "r", encoding="utf-8") as f:
                s = json.load(f)
            # Validate required fields
            for req in ["set_id", "dimensions_m", "walls", "zones", "compatible_archetypes"]:
                if req not in s:
                    print(f"  ❌ {set_id}: Missing required key '{req}'")
                    val_errors += 1
            # Validate archetypes
            for a in s.get("compatible_archetypes", []):
                if a not in manifest:
                    print(f"  ❌ {set_id}: Invalid archetype '{a}'")
                    val_errors += 1
            # Validate walls
            for d in ["north", "south", "east", "west"]:
                if d not in s.get("walls", {}):
                    print(f"  ❌ {set_id}: Missing cardinal wall '{d}'")
                    val_errors += 1

        if val_errors == 0:
            print(f"✅ All {generated} set specs PASSED validation with zero errors!")
        else:
            print(f"⚠️ Validation encountered {val_errors} issue(s).")
            sys.exit(1)


if __name__ == "__main__":
    main()

