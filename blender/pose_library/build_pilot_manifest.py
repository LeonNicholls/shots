"""Build pilot_manifest.json (or narrative_manifest.json with --all-narrative) from poses/manifest.json."""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent
POSES_DIR = REPO_ROOT / "poses"
SOURCE_MANIFEST = POSES_DIR / "manifest.json"
DEFAULT_OUT = SCRIPT_DIR / "pilot_manifest.json"

PILOT_STEMS: list[tuple[str, str, str, str]] = [
    # (stem, pose_id, layer, base_posture)
    # Standing (12)
    ("standing/neutral_stance", "standing_neutral_stance", "full_body", "standing"),
    ("standing/classic_contrapposto", "standing_classic_contrapposto", "full_body", "standing"),
    ("standing/arms_crossed", "standing_arms_crossed", "full_body", "standing"),
    ("standing/hands_on_hips", "standing_hands_on_hips", "full_body", "standing"),
    ("standing/hand_in_pocket", "standing_hand_in_pocket", "full_body", "standing"),
    ("standing/hands_clasped_in_front", "standing_hands_clasped_in_front", "full_body", "standing"),
    ("standing/hands_behind_back", "standing_hands_behind_back", "full_body", "standing"),
    ("standing/hand_on_chin", "standing_hand_on_chin", "full_body", "standing"),
    ("standing/pointing_forward", "standing_pointing_forward", "full_body", "standing"),
    ("standing/shrugging_shoulders", "standing_shrugging_shoulders", "full_body", "standing"),
    ("standing/looking_back_over_shoulder", "standing_looking_back_over_shoulder", "full_body", "standing"),
    ("standing/leaning_on_wall", "standing_leaning_on_wall", "full_body", "standing"),
    # Sitting on a chair (8)
    ("sitting_on_a_chair/upright_neutral", "sitting_upright_neutral", "full_body", "sitting"),
    ("sitting_on_a_chair/elbows_on_knees", "sitting_elbows_on_knees", "full_body", "sitting"),
    ("sitting_on_a_chair/ankle_on_knee", "sitting_ankle_on_knee", "full_body", "sitting"),
    ("sitting_on_a_chair/hands_clasped_in_lap", "sitting_hands_clasped_in_lap", "full_body", "sitting"),
    ("sitting_on_a_chair/chin_on_hand", "sitting_chin_on_hand", "full_body", "sitting"),
    ("sitting_on_a_chair/seated_with_arms_crossed", "sitting_seated_with_arms_crossed", "full_body", "sitting"),
    ("sitting_on_a_chair/slouched_back", "sitting_slouched_back", "full_body", "sitting"),
    ("sitting_on_a_chair/typing_at_desk", "sitting_typing_at_desk", "full_body", "sitting"),
    # Upper-body overlays (6)
    ("upper_body/arms_folded", "upper_arms_folded", "upper_body", "any"),
    ("upper_body/adjusting_glasses", "upper_adjusting_glasses", "upper_body", "any"),
    ("upper_body/hand_over_mouth", "upper_hand_over_mouth", "upper_body", "any"),
    ("upper_body/phone_to_ear", "upper_phone_to_ear", "upper_body", "any"),
    ("upper_body/shrug_palms_up", "upper_shrug_palms_up", "upper_body", "any"),
    ("upper_body/thinking_finger_on_temple", "upper_thinking_finger_on_temple", "upper_body", "any"),
    # Lying down (1)
    ("lying_down/flat_and_still", "lying_flat_and_still", "full_body", "lying"),
    # Kneeling & squatting (1)
    ("kneeling_and_squatting/one_knee_down", "kneeling_one_knee_down", "full_body", "kneeling"),
]

NARRATIVE_CATEGORY_META: dict[str, tuple[str, str, str]] = {
    # dir_name -> (id_prefix, layer, base_posture)
    "standing": ("standing", "full_body", "standing"),
    "sitting_on_a_chair": ("sitting", "full_body", "sitting"),
    "upper_body": ("upper", "upper_body", "any"),
    "everyday": ("everyday", "full_body", "standing"),
    "lying_down": ("lying", "full_body", "lying"),
    "kneeling_and_squatting": ("kneeling", "full_body", "kneeling"),
}

EXCLUDED_STEMS: set[str] = {
    "lying_down/curled_on_side",
    "kneeling_and_squatting/crouch_one_hand_down",
}

TITLE_STOPWORDS: set[str] = {
    "the", "and", "with", "from", "for", "into", "onto",
    "her", "his", "their", "its", "one", "two", "figure", "pose",
}

VIEW_KEY_MAP = {
    "front": "front",
    "3/4": "three_quarter",
    "side": "side",
}


def _infer_tags(category: str, title: str, description: str, base_posture: str, layer: str) -> list[str]:
    text = f"{title} {description}".lower()
    tags = {base_posture, layer, category.lower().replace(" & ", "_").replace(" ", "_")}
    keyword_tags = {
        "arms_crossed": ["arms crossed", "arms folded", "fold"],
        "hips": ["hand on hip", "hands on hips", "fists on hips"],
        "pocket": ["pocket"],
        "clasped": ["clasped"],
        "chin": ["chin"],
        "pointing": ["point", "pointing"],
        "shrug": ["shrug"],
        "wall": ["wall"],
        "over_shoulder": ["over shoulder", "over the shoulder", "looking back"],
        "typing": ["typing", "laptop", "desk"],
        "phone": ["phone"],
        "glasses": ["glasses"],
        "mouth": ["mouth"],
        "temple": ["temple", "thinking"],
        "slouched": ["slouch", "recline"],
        "leaning_forward": ["leaning forward", "elbows on knees"],
        "crossed_legs": ["ankle rests on", "crossed", "ankle on knee"],
        "kneeling": ["kneel"],
        "crouching": ["crouch", "squat"],
        "lying": ["lies", "lying"],
        "behind_back": ["behind back", "behind the back"],
        "contrapposto": ["contrapposto", "weight shifted"],
        "neutral": ["neutral"],
    }
    for tag, needles in keyword_tags.items():
        if any(re.search(r"\b" + re.escape(n) + r"\b", text) for n in needles):
            tags.add(tag)
    for tok in re.findall(r"[a-z]+", title.lower()):
        if len(tok) >= 3 and tok not in TITLE_STOPWORDS:
            tags.add(tok)
    tags.discard("lying") if base_posture != "lying" else None
    return sorted(tags)


def _group_source_manifest(source_path: Path) -> dict[str, dict]:
    raw = json.loads(source_path.read_text(encoding="utf-8"))
    grouped: dict[str, dict] = defaultdict(lambda: {"views": {}})
    for entry in raw:
        if entry.get("style") != "3d":
            continue
        rel = entry["output_relpath"]
        stem = re.sub(r"_3d_(?:front|3_4|side)\.webp$", "", rel)
        view_key = VIEW_KEY_MAP.get(entry.get("view", ""))
        if not view_key:
            continue
        rec = grouped[stem]
        rec.setdefault("stem", stem)
        rec.setdefault("category", entry["category"])
        rec.setdefault("title", entry["title"])
        rec.setdefault("description", entry.get("description", ""))
        rec["views"][view_key] = rel
    return grouped


def build_manifest(all_narrative: bool = False, out_path: Path = DEFAULT_OUT) -> list[dict]:
    grouped = _group_source_manifest(SOURCE_MANIFEST)
    entries: list[dict] = []

    if all_narrative:
        selected = []
        for stem in sorted(grouped.keys()):
            if stem in EXCLUDED_STEMS:
                continue
            dir_name = stem.split("/", 1)[0]
            if dir_name not in NARRATIVE_CATEGORY_META:
                continue
            prefix, layer, base_posture = NARRATIVE_CATEGORY_META[dir_name]
            name_part = stem.split("/", 1)[1]
            if dir_name == "everyday":
                first_sent = grouped[stem]["description"].lower().split(".", 1)[0]
                if "sits " in first_sent or "seated" in first_sent:
                    base_posture = "sitting"
                elif "kneels " in first_sent or "crouches " in first_sent or "squats " in first_sent:
                    base_posture = "kneeling"
                elif "lies " in first_sent or "lying " in first_sent:
                    base_posture = "lying"
                else:
                    base_posture = "standing"
            selected.append((stem, f"{prefix}_{name_part}", layer, base_posture))
    else:
        selected = PILOT_STEMS

    seen_ids: set[str] = set()
    for stem, pose_id, layer, base_posture in selected:
        if stem not in grouped:
            raise KeyError(f"Stem not found in {SOURCE_MANIFEST}: {stem}")
        if pose_id in seen_ids:
            raise ValueError(f"Duplicate pose_id: {pose_id}")
        seen_ids.add(pose_id)

        rec = grouped[stem]
        for vk in ("front", "three_quarter", "side"):
            if vk not in rec["views"]:
                raise ValueError(f"Missing view '{vk}' for stem '{stem}'")
            img_path = POSES_DIR / rec["views"][vk]
            if not img_path.is_file():
                raise FileNotFoundError(f"Missing image file: {img_path}")
        if not rec["description"].strip():
            raise ValueError(f"Empty description for stem '{stem}'")

        entries.append(
            {
                "pose_id": pose_id,
                "stem": stem,
                "category": rec["category"],
                "title": rec["title"],
                "description": rec["description"].strip(),
                "layer": layer,
                "base_posture": base_posture,
                "views": {
                    "front": f"poses/{rec['views']['front']}",
                    "three_quarter": f"poses/{rec['views']['three_quarter']}",
                    "side": f"poses/{rec['views']['side']}",
                },
                "tags": _infer_tags(
                    rec["category"], rec["title"], rec["description"], base_posture, layer
                ),
            }
        )

    out_path.write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(entries)} entries to {out_path}")
    return entries


def main() -> int:
    parser = argparse.ArgumentParser(description="Build pose library manifest.")
    parser.add_argument(
        "--all-narrative",
        action="store_true",
        help="Emit all single-actor narrative poses instead of the 30-pose pilot.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output JSON path (defaults to pilot_manifest.json or narrative_manifest.json).",
    )
    args = parser.parse_args()
    out_path = args.out or (
        SCRIPT_DIR / ("narrative_manifest.json" if args.all_narrative else "pilot_manifest.json")
    )
    build_manifest(all_narrative=args.all_narrative, out_path=out_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
