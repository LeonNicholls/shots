import json
import os
import sys
import argparse

def validate_compliance(
    set_json_path: str,
    manifest_path: str,
    target_archetypes: list[str],
    explicit_dimensions: bool = False,
) -> dict:
    """Validates if a standing set JSON satisfies the requirements of a list of archetypes.
    
    Returns a dict with:
      - "passed": bool
      - "report": str (human-readable validation log)
      - "issues": list of str (specific issues/errors)
    """
    issues = []
    report = []
    
    if not os.path.exists(set_json_path):
        return {
            "passed": False,
            "report": f"❌ Error: Set JSON not found at {set_json_path}",
            "issues": [f"Set JSON not found at {set_json_path}"]
        }
        
    if not os.path.exists(manifest_path):
        return {
            "passed": False,
            "report": f"❌ Error: Archetype manifest not found at {manifest_path}",
            "issues": [f"Archetype manifest not found at {manifest_path}"]
        }
        
    try:
        with open(set_json_path, "r", encoding="utf-8") as f:
            set_data = json.load(f)
    except Exception as e:
        return {
            "passed": False,
            "report": f"❌ Error: Failed to parse set JSON: {e}",
            "issues": [f"Failed to parse set JSON: {e}"]
        }
        
    try:
        with open(manifest_path, "r", encoding="utf-8") as f:
            manifest = json.load(f)
    except Exception as e:
        return {
            "passed": False,
            "report": f"❌ Error: Failed to parse archetype manifest: {e}",
            "issues": [f"Failed to parse archetype manifest: {e}"]
        }

    set_id = set_data.get("set_id", "unknown")
    set_dims = set_data.get("dimensions_m", [0.0, 0.0, 0.0])
    set_zones = set_data.get("action_zones", [])
    set_compat = set_data.get("compatible_archetypes", [])
    has_explicit_dims = explicit_dimensions or bool(set_data.get("explicit_dimensions"))
    
    report.append(f"=== Archetype Compliance Report for Set '{set_id}' ===")
    
    all_ok = True
    
    for arch_id in target_archetypes:
        arch = manifest.get(arch_id)
        if not arch:
            msg = f"❌ Archetype '{arch_id}' not found in manifest."
            report.append(msg)
            issues.append(msg)
            all_ok = False
            continue
            
        report.append(f"\nChecking Archetype: {arch_id}")
        report.append(f"Description: {arch.get('description', '')}")
        
        # 1. Check compatibility registration
        if arch_id not in set_compat:
            msg = f"❌ compatible_archetypes in set JSON is missing '{arch_id}'"
            report.append(msg)
            issues.append(msg)
            all_ok = False
        else:
            report.append(f"✅ compatible_archetypes registered: '{arch_id}'")
            
        # 2. Check room dimensions
        arch_dims = arch.get("room_size_m", [0.0, 0.0, 0.0])
        dim_names = ["Width (X)", "Length (Y)", "Height (Z)"]
        for i in range(3):
            # Give a small 5% buffer for slight scaling adjustments
            if set_dims[i] < arch_dims[i] * 0.95:
                if has_explicit_dims and set_dims[i] >= 1.4:
                    report.append(
                        f"⚠️ Warning: Set {dim_names[i]} ({set_dims[i]}m) is under archetype '{arch_id}' standard "
                        f"({arch_dims[i]}m), allowed because SetSpec explicitly defined dimensions."
                    )
                else:
                    # Failure if significantly smaller and not explicitly authored
                    msg = f"❌ Set {dim_names[i]} ({set_dims[i]}m) is too small. Archetype requires at least {arch_dims[i]}m (with 5% buffer)."
                    report.append(msg)
                    issues.append(msg)
                    all_ok = False
            elif set_dims[i] < arch_dims[i]:
                # Warning if slightly smaller
                report.append(f"⚠️ Warning: Set {dim_names[i]} ({set_dims[i]}m) is slightly under archetype standard ({arch_dims[i]}m)")
            else:
                report.append(f"✅ Set {dim_names[i]} ({set_dims[i]}m) matches or exceeds standard ({arch_dims[i]}m)")
                
        # 3. Check zone requirements
        reqs = arch.get("zone_requirements", [])
        report.append(f"Required Zones ({len(reqs)} needed):")
        
        # Match requirements to set zones greedily
        used_zones = set()
        for r_idx, req in enumerate(reqs, start=1):
            slot_id = req.get("slot_id", f"SLOT_{r_idx}")
            req_tags = req.get("zone_tags", [])
            posture = req.get("posture", "standing")
            
            # Find matching zones in set
            matched_zone = None
            for idx, zone in enumerate(set_zones):
                if idx in used_zones:
                    continue
                zone_tags = zone.get("archetype_tags", [])
                
                # Check tags intersection
                intersection = set(req_tags) & set(zone_tags)
                if intersection:
                    matched_zone = (idx, zone)
                    break
                    
            if matched_zone:
                z_idx, zone = matched_zone
                used_zones.add(z_idx)
                report.append(f"  ✅ {slot_id} ({posture}) matched to set zone '{zone.get('name')}' via tag(s): {list(set(req_tags) & set(zone.get('archetype_tags', [])))}")
            else:
                msg = f"❌ {slot_id} ({posture}) has no matching action zone. Needs tags: {req_tags}"
                report.append(f"  {msg}")
                issues.append(msg)
                all_ok = False

    report.append("\nCompliance Check Result: " + ("PASS" if all_ok else "FAIL"))
    
    return {
        "passed": all_ok,
        "report": "\n".join(report),
        "issues": issues
    }

def main():
    parser = argparse.ArgumentParser(description="Validate standing set JSON compliance against target archetypes.")
    parser.add_argument("--set-json", required=True, help="Path to the generated standing set JSON")
    parser.add_argument("--manifest", required=True, help="Path to the archetype manifest JSON")
    parser.add_argument("--archetypes", required=True, help="Comma-separated target archetype IDs")
    
    args = parser.parse_args()
    
    target_archs = [a.strip() for a in args.archetypes.split(",") if a.strip()]
    res = validate_compliance(args.set_json, args.manifest, target_archs)
    print(res["report"])
    
    if not res["passed"]:
        sys.exit(1)

if __name__ == "__main__":
    main()
