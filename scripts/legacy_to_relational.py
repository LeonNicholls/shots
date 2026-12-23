"""
legacy_to_relational.py
======================

Heuristic-based converter from legacy coordinate blocking to 
new relational blocking schema.
"""

import json
from typing import Dict, Any, List

HAND_PROP_KEYWORDS = ("CAKE", "ENVELOPE", "GLASS", "MUG", "BOTTLE", "PLATE", "BOOK", "PHONE", "LAPTOP", "KNIFE", "PEN", "NOTEPAD", "KEYS", "PHOTO", "CIGARETTE", "LIGHTER", "CAMERA")

def convert_scene(scene: Dict[str, Any]) -> Dict[str, Any]:
    bible = scene.get("scene_bible", {})
    blocking = scene.get("blocking_data", {})
    
    res = {
        "scene_id": scene.get("scene_id", "SCENE_01"),
        "room": {
            "size_m": bible.get("room_size_m", [12, 12, 4]),
            "wall_anchors": bible.get("wall_anchors", {"north": [], "south": [], "east": [], "west": []}),
            "loc_tag": bible.get("loc_tag", "unknown location")
        },
        "furniture": [],
        "actors": [],
        "hand_props": [],
        "shots": []
    }
    
    # 1. Identify Table
    table_id = "table_1"
    has_table = False
    for p in blocking.get("props", []):
        if "TABLE" in p["id"].upper():
            res["furniture"].append({
                "id": table_id,
                "asset": "dining_table",
                "anchor": "room.center",
                "yaw_deg": p.get("yaw", 0)
            })
            has_table = True
            break
            
    # 2. Actors & Chairs
    for i, a in enumerate(blocking.get("actors", [])):
        posture = "standing"
        # Find posture in bible
        for c in bible.get("cast", []):
            if c["id"] == a["id"]:
                posture = c.get("posture", "standing")
                break
        
        actor_entry = {
            "id": a["id"],
            "posture": posture,
            "acting_note": ""
        }
        
        if "seated" in posture.lower():
            chair_id = f"chair_{i+1}"
            actor_entry["posture"] = "seated_at_table" if has_table else "seated"
            actor_entry["seated_on"] = chair_id
            if has_table:
                actor_entry["table"] = table_id
            
            # Add chair to furniture
            res["furniture"].append({
                "id": chair_id,
                "asset": "dining_chair",
                "anchor": f"{table_id}.seat_S1" if has_table else "room.center",
                "face": table_id if has_table else None
            })
        else:
            actor_entry["anchor"] = "room.center"
            
        res["actors"].append(actor_entry)
        
    # 3. Hand Props
    for p in blocking.get("props", []):
        pid_upper = p["id"].upper()
        if any(k in pid_upper for k in HAND_PROP_KEYWORDS):
            res["hand_props"].append({
                "id": p["id"],
                "asset": "cake" if "CAKE" in pid_upper else "drinking_glass", # placeholder
                "on": f"{table_id}.surface" if has_table else "room.center"
            })
            
    # 4. Shots
    for s in scene.get("shots", []):
        res["shots"].append({
            "shot_id": s["shot_id"],
            "shot_type": "MS", # best effort
            "subject": res["actors"][0]["id"] if res["actors"] else "room",
            "framing": "head_and_shoulders",
            "angle": "frontal",
            "height": "eye_level"
        })
        
    return res

if __name__ == "__main__":
    pass
