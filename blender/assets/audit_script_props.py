#!/usr/bin/env python3
"""audit_script_props.py — Screenplay Prop & Furniture Catalog Audit Tool.

Audits all screenplay (*.nss.md) files in specified directories (evals, output, etc.),
extracts declared $PROP definitions and == ZONES == furniture fixtures, cross-references
against the local 3D asset catalog (asset_catalog.json) and recommended target assets
(recommended_assets.json), and reports catalog coverage, missing items, and priority tiers.

Usage:
    python3 blender/assets/audit_script_props.py
    python3 blender/assets/audit_script_props.py --json audit_results.json
"""

import argparse
import glob
import json
import os
import re
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Set, Tuple


def find_workspace_root() -> str:
    """Resolves the repository workspace root dynamically."""
    current_dir = os.path.dirname(os.path.abspath(__file__))
    # blender/assets/ -> workspace root is two levels up
    return os.path.abspath(os.path.join(current_dir, "..", ".."))


def parse_screenplay_file(fpath: str) -> Dict[str, Any]:
    """Extracts metadata, $PROPS, and ZONES furniture from a single .nss.md file."""
    with open(fpath, "r", encoding="utf-8") as f:
        text = f.read()

    genre = "unknown"
    gm = re.search(r"^Genre:\s*(.+)$", text, re.MULTILINE)
    if gm:
        genre = gm.group(1).strip()
    else:
        # Fallback to directory name heuristic
        parts = os.path.relpath(fpath).split(os.sep)
        for part in parts:
            if not part.startswith("battery_smoke_") and part not in (
                "evals", "output", "tmp_smoke", "genres", "scripts", "writer"
            ):
                genre = part
                break

    title = "UNTITLED"
    tm = re.search(r"^Title:\s*(.+)$", text, re.MULTILINE)
    if tm:
        title = tm.group(1).strip()

    # 1. Parse == PROPS ==
    props: List[Dict[str, Any]] = []
    in_props = False
    cur_prop: Optional[Dict[str, Any]] = None

    for line in text.splitlines():
        ls = line.strip()
        if "== PROPS ==" in ls:
            in_props = True
            continue
        if in_props and (ls.startswith("==") or ls.startswith("/*") or ls.startswith("==*/")):
            in_props = False
            if cur_prop:
                props.append(cur_prop)
                cur_prop = None
            continue
        if in_props:
            if ls.startswith("$"):
                if cur_prop:
                    props.append(cur_prop)
                m = re.match(r"^\$([A-Za-z0-9_]+):\s*(.*)", ls)
                if m:
                    cur_prop = {
                        "id": m.group(1),
                        "desc": m.group(2),
                        "file": fpath,
                        "genre": genre,
                        "role": "prop",
                        "placement": "surface",
                        "placement_type": "surface",
                    }
            elif cur_prop:
                if ls.startswith("role:"):
                    cur_prop["role"] = ls.split(":", 1)[1].strip()
                elif ls.startswith("placement:"):
                    cur_prop["placement"] = ls.split(":", 1)[1].strip()
                    p_lower = cur_prop["placement"].lower()
                    if "held" in p_lower:
                        cur_prop["placement_type"] = "held"
                    elif "floor" in p_lower:
                        cur_prop["placement_type"] = "floor"
                    elif "wall" in p_lower:
                        cur_prop["placement_type"] = "wall"
                    else:
                        cur_prop["placement_type"] = "surface"

    if cur_prop:
        props.append(cur_prop)

    # 2. Parse == ZONES == furniture
    furniture: List[str] = []
    in_zones = False
    for line in text.splitlines():
        ls = line.strip()
        if "== ZONES ==" in ls:
            in_zones = True
            continue
        if in_zones and (ls.startswith("==") or ls.startswith("==*/")):
            in_zones = False
            continue
        if in_zones and ls.startswith("furniture:"):
            furn_desc = ls.split(":", 1)[1].strip()
            furniture.append(furn_desc)

    return {
        "file": fpath,
        "title": title,
        "genre": genre,
        "props": props,
        "furniture": furniture,
    }


def normalize_to_reusable_asset(pid: str, desc: str) -> Tuple[str, str, str, bool]:
    """Maps a specific script prop to an archetypal reusable asset cluster.

    Returns:
        (canonical_id, category, display_name, is_reusable)
    """
    s = (pid + " " + desc).lower()

    # Writing & Desk Tools
    if "fountain_pen" in s or "gold nib" in s or "fountain pen" in s:
        return "fountain_pen", "prop", "Fountain Pen (classic executive)", True
    if "tactical_pen" in s:
        return "tactical_pen", "prop", "Tactical Duty Pen", True
    if "ballpoint" in s or ("pen" in s and "pencil" not in s and "dispenser" not in s):
        return "ballpoint_pen", "prop", "Ballpoint Pen", True
    if "pencil" in s:
        return "pencil", "prop", "Wooden Graphite Pencil", True
    if "ruler" in s:
        return "metal_ruler", "prop", "Drafting / Desk Ruler", True
    if "stapler" in s:
        return "stapler", "prop", "Office Desk Stapler", True
    if "tape_dispenser" in s:
        return "tape_dispenser", "prop", "Desk Tape Dispenser", True
    if "paperweight" in s:
        return "paperweight", "decor", "Desk Paperweight", True
    if "clipboard" in s:
        return "clipboard", "prop", "Clipboard with Paper", True

    # Paper & Documents
    if "legal_pad" in s or "yellow legal" in s:
        return "legal_pad", "prop", "Yellow Legal Writing Pad", True
    if "notepad" in s or "spiral" in s:
        return "spiral_notepad", "prop", "Spiral Desk Notepad", True
    if "notebook" in s or "moleskine" in s or "journal" in s:
        return "leather_notebook", "prop", "Leather Journal Notebook", True
    if "ledger" in s or "logbook" in s or "register" in s:
        return "ledger", "prop", "Accounting / Log Ledger", True
    if "binder" in s:
        return "ring_binder", "prop", "3-Ring Office Binder", True
    if "file_folder" in s or "dossier" in s or "folder" in s:
        return "file_folder", "prop", "Manila File Folder Dossier", True
    if "index_card" in s:
        return "index_cards", "prop", "Stack of Index Cards", True
    if any(k in s for k in ("exhibit", "contract", "stipulation", "transcript", "document", "sheet", "paper")):
        return "documents", "prop", "Loose Document Pages / Contract", True
    if "envelope" in s or "letter" in s:
        return "envelope", "prop", "Postal Envelope", True

    # Drinkware & Vessels
    if "decanter" in s:
        return "whiskey_decanter", "dinnerware", "Cut-Crystal Decanter", True
    if "water_pitcher" in s or "carafe" in s:
        return "carafe", "dinnerware", "Glass Water Carafe / Pitcher", True
    if "thermos" in s or "flask" in s:
        return "thermos_flask", "dinnerware", "Thermal Vacuum Flask", True
    if "water_glass" in s or "glass_tumbler" in s or "tumbler" in s or "rocks_glass" in s or "lowball" in s:
        return "glass_tumbler", "dinnerware", "Heavy Glass Tumbler", True
    if "wine_glass" in s or "goblet" in s:
        return "wine_glass", "dinnerware", "Stemmed Wine Glass", True
    if "coffee_mug" in s or "diner_mug" in s or "mug" in s:
        return "ceramic_mug", "dinnerware", "Ceramic Coffee Mug", True
    if "coaster" in s:
        return "drink_coasters", "dinnerware", "Drink Coasters Set", True
    if "ice_bucket" in s:
        return "ice_bucket", "dinnerware", "Ice Bucket with Tongs", True

    # Audio & Broadcast / Electronics
    if any(k in s for k in ("boom_microphone", "shure", "microphone", "mic")):
        return "boom_microphone", "electronics", "Broadcast Studio Microphone", True
    if "headphone" in s or "headset" in s:
        return "headphones", "electronics", "Studio Over-Ear Headphones", True
    if any(k in s for k in ("audio_mixer", "mixing_console", "audio_console")):
        return "audio_mixer", "electronics", "Audio Mixing Board Console", True
    if any(k in s for k in ("tape_recorder", "cassette", "dictaphone")):
        return "cassette_recorder", "electronics", "Dictaphone Cassette Recorder", True
    if "speakerphone" in s or "conference_phone" in s:
        return "office_phone2", "electronics", "Conference Room Speakerphone", True
    if any(k in s for k in ("rotary_phone", "desk_phone", "telephone")):
        return "office_phone", "electronics", "Landline Desk Telephone", True
    if any(k in s for k in ("walkie", "two-way radio", "transceiver")):
        return "walkie_talkie", "electronics", "Two-Way Tactical Radio", True
    if any(k in s for k in ("monitor", "screen", "display")):
        return "desktop_monitor", "electronics", "Desktop Display Monitor", True

    # Timepieces
    if "mantel_clock" in s or "desk_clock" in s:
        return "desk_clock", "electronics", "Analog Desk / Mantel Clock", True
    if "stopwatch" in s:
        return "stopwatch", "electronics", "Mechanical Stopwatch", True
    if "wristwatch" in s or "watch" in s:
        return "wristwatch", "prop", "Analog Wristwatch", True
    if "wall_clock" in s:
        return "black_clock", "electronics", "Wall Clock", True
    if "timer" in s:
        return "rotary_timer", "prop", "Rotary Countdown Timer", True

    # Portable Lighting & Flame
    if "candle" in s or "candlestick" in s or "taper" in s:
        return "candlestick", "lighting", "Candlestick with Taper Candle", True
    if "votive" in s:
        return "votive_candle", "lighting", "Glass Votive Candle", True
    if "flashlight" in s or "torch" in s:
        return "flashlight", "lighting", "Tactical Flashlight", True
    if "lantern" in s:
        return "oil_lantern", "lighting", "Vintage Oil Lantern", True

    # Storage, Bags & Cases
    if "briefcase" in s or "attache" in s:
        return "briefcase", "prop", "Executive Attache Briefcase", True
    if "satchel" in s or "messenger_bag" in s:
        return "satchel", "prop", "Leather Messenger Satchel", True
    if "luggage" in s or "suitcase" in s:
        return "suitcase", "prop", "Travel Suitcase / Luggage", True
    if any(k in s for k in ("lockbox", "cash_box")):
        return "lockbox", "prop", "Metal Cash Lockbox", True
    if "evidence_bag" in s:
        return "evidence_bag", "prop", "Clear Tamper Evidence Bag", True

    # Security & Keys
    if any(k in s for k in ("skeleton_key", "brass_key", "key")):
        return "keys", "prop", "Keyring with Brass Keys", True
    if any(k in s for k in ("keycard", "badge", "id_card", "lanyard")):
        return "lanyard", "prop", "ID Badge with Lanyard", True
    if "padlock" in s or "lock" in s:
        return "padlock", "prop", "Heavy Steel Padlock", True
    if "handcuffs" in s:
        return "handcuffs", "prop", "Steel Police Handcuffs", True

    # Tableware & Dining
    if "spoon" in s:
        return "table_spoon", "cutlery", "Dinner / Tasting Spoon", True
    if any(k in s for k in ("platter", "serving_tray", "tray")):
        return "serving_tray", "dinnerware", "Silver Serving Platter", True
    if "bowl" in s:
        return "bowl", "dinnerware", "Table Bowl", True
    if "napkin" in s or "linen" in s:
        return "cloth_napkins", "dinnerware", "Folded Cloth Napkins", True

    # Personal Accessories
    if "ashtray" in s:
        return "glass_ashtray", "decor", "Glass Ashtray", True
    if "lighter" in s:
        return "lighter", "prop", "Flip-top Metal Lighter", True
    if "matches" in s or "matchbox" in s:
        return "matchbox", "prop", "Cardboard Matchbox", True
    if any(k in s for k in ("glasses", "spectacles", "eyeglass")):
        return "reading_glasses", "prop", "Reading Glasses", True
    if "magnifying" in s or "loupe" in s:
        return "magnifying_glass", "prop", "Handheld Magnifying Glass", True
    if "coat" in s and "rack" in s:
        return "hanging_coat_grey", "prop", "Overcoat on Coat Rack", True
    if "pillow" in s or "cushion" in s:
        return "small_pillow", "prop", "Throw Pillow", True
    if "umbrella" in s:
        return "umbrella", "prop", "Standing Umbrella", True
    if "whistle" in s:
        return "whistle", "prop", "Metal Pea Whistle", True
    if "bell" in s and "counter" in s:
        return "service_call_bell", "prop", "Brass Service Call Bell", True

    # Scientific & Medical
    if "microscope" in s:
        return "microscope", "electronics", "Laboratory Compound Microscope", True
    if "gauge" in s or "pressure" in s:
        return "pressure_gauge", "prop", "Industrial Dial Pressure Gauge", True
    if any(k in s for k in ("pill_bottle", "medicine")):
        return "pill_bottle", "prop", "Amber Pill Bottle", True
    if "specimen_jar" in s or "vial" in s:
        return "specimen_jar", "prop", "Glass Specimen Jar", True

    # Niche one-off props
    return f"niche__{pid.lower()}", "niche", f"Story-specific prop: {pid}", False


def run_audit(
    workspace_root: str,
    evals_dir: Optional[str] = None,
    output_dir: Optional[str] = None,
    catalog_path: Optional[str] = None,
    recommended_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Runs the audit across all screenplays and compares against catalogs."""
    evals_dir = evals_dir or os.path.join(workspace_root, "scripts", "writer", "evals")
    output_dir = output_dir or os.path.join(workspace_root, "scripts", "writer", "output")
    catalog_path = catalog_path or os.path.join(workspace_root, "blender", "assets", "asset_catalog.json")
    recommended_path = recommended_path or os.path.join(workspace_root, "blender", "assets", "recommended_assets.json")

    # 1. Load asset catalog
    catalog_files: Set[str] = set()
    catalog_tags: Set[str] = set()
    if os.path.exists(catalog_path):
        with open(catalog_path, "r", encoding="utf-8") as f:
            cdata = json.load(f)
        for a in cdata.get("assets", []):
            fn = a.get("filename", "").lower()
            catalog_files.add(fn)
            catalog_files.add(fn.replace(".glb", ""))
            for t in a.get("tags", []):
                catalog_tags.add(t.lower())

    # 2. Load recommended assets specification if available
    recommended_ids: Set[str] = set()
    recommended_targets: Dict[str, Dict[str, Any]] = {}
    if os.path.exists(recommended_path):
        with open(recommended_path, "r", encoding="utf-8") as f:
            rdata = json.load(f)
        for item in rdata.get("target_assets", []):
            cid = item.get("id", "").lower()
            recommended_ids.add(cid)
            recommended_targets[cid] = item

    # 3. Find all .nss.md files
    script_files = glob.glob(os.path.join(evals_dir, "**", "*.nss.md"), recursive=True)
    if os.path.exists(output_dir):
        script_files.extend(glob.glob(os.path.join(output_dir, "**", "*.nss.md"), recursive=True))
    script_files = sorted(list(set(script_files)))

    # 4. Parse all scripts
    parsed_scripts = [parse_screenplay_file(sf) for sf in script_files]

    total_props_count = 0
    all_props: List[Dict[str, Any]] = []
    genre_set: Set[str] = set()
    furniture_counter: Counter = Counter()

    for s in parsed_scripts:
        genre_set.add(s["genre"])
        for p in s["props"]:
            total_props_count += 1
            all_props.append(p)
        for f in s["furniture"]:
            furniture_counter[f] += 1

    # 5. Cluster props into canonical reusable entities vs niche
    cluster_stats: Dict[str, Dict[str, Any]] = defaultdict(lambda: {
        "id": "",
        "category": "",
        "name": "",
        "count": 0,
        "genres": set(),
        "files": set(),
        "roles": Counter(),
        "placements": Counter(),
        "samples": [],
        "is_reusable": True,
    })

    for p in all_props:
        cid, cat, name, is_reusable = normalize_to_reusable_asset(p["id"], p["desc"])
        data = cluster_stats[cid]
        data["id"] = cid
        data["category"] = cat
        data["name"] = name
        data["count"] += 1
        data["genres"].add(p["genre"])
        data["files"].add(p["file"])
        data["roles"][p["role"]] += 1
        data["placements"][p["placement_type"]] += 1
        data["samples"].append(p["id"])
        data["is_reusable"] = is_reusable

    # 6. Status determination
    reusable_clusters = []
    niche_clusters = []

    for cid, data in cluster_stats.items():
        if not data["is_reusable"]:
            niche_clusters.append(data)
            continue

        # Check catalog presence
        in_catalog = cid in catalog_files or f"{cid}.glb" in catalog_files
        # Fallback check for close equivalents
        if not in_catalog:
            in_catalog = any(cid in fn for fn in catalog_files)

        in_recommended = cid in recommended_ids or f"{cid}.glb" in recommended_ids

        status = "IN_CATALOG" if in_catalog else ("RECOMMENDED" if in_recommended else "MISSING")
        data["status"] = status
        reusable_clusters.append(data)

    # Sort clusters by frequency and genre spread
    reusable_clusters.sort(key=lambda x: (x["count"], len(x["genres"])), reverse=True)
    niche_clusters.sort(key=lambda x: x["count"], reverse=True)

    # Metrics
    in_catalog_count = sum(1 for c in reusable_clusters if c["status"] == "IN_CATALOG")
    coverage_pct = (in_catalog_count / len(reusable_clusters) * 100) if reusable_clusters else 0.0

    return {
        "workspace_root": workspace_root,
        "total_scripts": len(parsed_scripts),
        "total_genres": len(genre_set),
        "genres_list": sorted(list(genre_set)),
        "total_prop_references": total_props_count,
        "reusable_clusters_count": len(reusable_clusters),
        "niche_props_count": len(niche_clusters),
        "catalog_coverage_pct": round(coverage_pct, 1),
        "in_catalog_count": in_catalog_count,
        "missing_count": len(reusable_clusters) - in_catalog_count,
        "reusable_clusters": reusable_clusters,
        "niche_clusters": niche_clusters,
        "top_furniture": furniture_counter.most_common(15),
    }


def print_report(results: Dict[str, Any]) -> None:
    """Formats and prints the terminal report."""
    print("=" * 80)
    print("SCREENPLAY PROP & 3D ASSET CATALOG AUDIT REPORT")
    print("=" * 80)
    print(f"Scripts Audited:      {results['total_scripts']} files")
    print(f"Genres Represented:    {results['total_genres']} distinct genres")
    print(f"Total Prop Instances:  {results['total_prop_references']}")
    print(f"Reusable Prop Classes: {results['reusable_clusters_count']} clusters")
    print(f"Niche / One-Off Props: {results['niche_props_count']} instances")
    print(f"Current Catalog Status:{results['in_catalog_count']} / {results['reusable_clusters_count']} in catalog ({results['catalog_coverage_pct']}%)")
    print(f"Missing Reusable Props:{results['missing_count']} assets required")
    print("=" * 80)

    print("\n--- REUSABLE ASSETS RANKED BY DEMAND ---")
    header = f"{'STATUS':<14} | {'ASSET ID':<24} | {'CATEGORY':<12} | {'COUNT':<6} | {'GENRES':<7} | {'SAMPLE PROPS'}"
    print(header)
    print("-" * len(header))

    for c in results["reusable_clusters"]:
        status = c["status"]
        cid = c["id"]
        cat = c["category"]
        count = c["count"]
        genres = len(c["genres"])
        samples = ", ".join(list(set(c["samples"]))[:3])
        if len(c["samples"]) > 3:
            samples += "..."
        print(f"{status:<14} | {cid:<24} | {cat:<12} | {count:<6} | {genres:<7} | {samples}")

    print("\n--- TOP ZONE FURNITURE PATTERNS ---")
    for furn, cnt in results["top_furniture"]:
        print(f"  [{cnt:2d}x] {furn}")

    print("\n" + "=" * 80)


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit screenplay props against Blender asset catalog.")
    parser.add_argument("--evals-dir", help="Path to evals screenplay directory.")
    parser.add_argument("--output-dir", help="Path to output screenplay directory.")
    parser.add_argument("--catalog", help="Path to asset_catalog.json.")
    parser.add_argument("--recommended", help="Path to recommended_assets.json.")
    parser.add_argument("--json", help="Optional output filepath to save results as JSON.")
    args = parser.parse_args()

    workspace_root = find_workspace_root()
    results = run_audit(
        workspace_root=workspace_root,
        evals_dir=args.evals_dir,
        output_dir=args.output_dir,
        catalog_path=args.catalog,
        recommended_path=args.recommended,
    )

    print_report(results)

    if args.json:
        # Convert sets/Counters to serializable structures
        out_data = dict(results)
        serializable_clusters = []
        for c in out_data["reusable_clusters"]:
            c_copy = dict(c)
            c_copy["genres"] = sorted(list(c["genres"]))
            c_copy["files"] = sorted(list(c["files"]))
            c_copy["roles"] = dict(c["roles"])
            c_copy["placements"] = dict(c["placements"])
            serializable_clusters.append(c_copy)
        out_data["reusable_clusters"] = serializable_clusters

        serializable_niche = []
        for c in out_data["niche_clusters"]:
            c_copy = dict(c)
            c_copy["genres"] = sorted(list(c["genres"]))
            c_copy["files"] = sorted(list(c["files"]))
            c_copy["roles"] = dict(c["roles"])
            c_copy["placements"] = dict(c["placements"])
            serializable_niche.append(c_copy)
        out_data["niche_clusters"] = serializable_niche

        with open(args.json, "w", encoding="utf-8") as jf:
            json.dump(out_data, jf, indent=2)
        print(f"Audit results exported to: {args.json}")


if __name__ == "__main__":
    main()
