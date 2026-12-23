"""
camera_matcher.py
=================

Matches a shot's declared intent (subject, type, angle, height) to the best camera
from the set of dynamically generated cameras for a beat, using a weighted scoring system.
"""

from __future__ import annotations
from typing import Optional, Any

def get_simplified_angle(angle_str: str) -> str:
    if not angle_str:
        return "frontal"
    a = angle_str.lower()
    if "back" in a or "rear" in a or "behind" in a:
        return "back"
    if "profile" in a:
        return "profile"
    if "3q" in a or "three_quarter" in a or "dirty" in a:
        return "3q"
    if "ots" in a:
        return "ots"
    return "frontal"

def get_camera_angle(cam_name: str) -> str:
    name_lower = cam_name.lower()
    if "behind" in name_lower or "rear" in name_lower:
        return "back"
    if "profile" in name_lower:
        return "profile"
    if "dirty" in name_lower or "3q" in name_lower:
        return "3q"
    if "ots" in name_lower:
        return "ots"
    return "frontal"

def get_simplified_height(height_str: str) -> str:
    if not height_str:
        return "eye_level"
    h = height_str.lower()
    if "low" in h:
        return "low"
    if "high" in h:
        return "high"
    return "eye_level"

def get_camera_height(cam_name: str) -> str:
    name_lower = cam_name.lower()
    if "low" in name_lower:
        return "low"
    if "high" in name_lower:
        return "high"
    return "eye_level"

def get_use_for_score(cam_use_for: list[str], shot_type: str, intent_angle: str = None) -> float:
    st = shot_type.lower()
    tags = [t.lower() for t in cam_use_for]

    # Direct match
    if st in tags:
        return 1.0

    # Angle match helper if matching intent angle directly (e.g. "profile" or "ots")
    if intent_angle and intent_angle.lower() in tags:
        return 0.9

    # Mapping of shot types to common use_for tags
    mapping = {
        "mcu": ["isolation", "internal_moment", "dialogue_exchange", "reaction"],
        "cu": ["emotional_climax", "revelation", "intimate"],
        "ots": ["ots", "confrontation", "dialogue_exchange"],
        "ws": ["establishing", "master"],
        "ms": ["dialogue_exchange", "establishing", "two_shot"]
    }

    expected_tags = mapping.get(st, [])
    for tag in expected_tags:
        if tag in tags:
            return 0.8

    return 0.0

def parse_camera_subject(cam_name: str, slot_to_character: dict) -> Optional[str]:
    name_lower = cam_name.lower()

    # Check if courtroom roles match
    if "witness" in name_lower:
        return slot_to_character.get("ACTOR_WITNESS")
    if "judge" in name_lower:
        return slot_to_character.get("ACTOR_JUDGE")
    if "lawyer" in name_lower:
        return slot_to_character.get("ACTOR_LAWYER")
    if "prosecutor" in name_lower:
        return slot_to_character.get("ACTOR_OPPOSING_COUNSEL")
    if "defendant" in name_lower:
        return slot_to_character.get("ACTOR_DEFENDANT")
    if "lectern" in name_lower:
        return slot_to_character.get("ACTOR_LECTERN")

    # Check specific patterns first to avoid endswith/substring conflicts
    if "a_over_b" in name_lower:
        return slot_to_character.get("ACTOR_A") or slot_to_character.get("ACTOR_LAWYER")
    if "b_over_a" in name_lower:
        return slot_to_character.get("ACTOR_B") or slot_to_character.get("ACTOR_OPPOSING_COUNSEL")
    if "behind_a" in name_lower:
        return slot_to_character.get("ACTOR_A") or slot_to_character.get("ACTOR_LAWYER")
    if "behind_b" in name_lower:
        return slot_to_character.get("ACTOR_B") or slot_to_character.get("ACTOR_OPPOSING_COUNSEL")

    # Check standard ACTOR_A / ACTOR_B naming
    if "_a_" in name_lower or name_lower.endswith("_a") or "_a_dirty" in name_lower or "_a_clean" in name_lower:
        return slot_to_character.get("ACTOR_A") or slot_to_character.get("ACTOR_LAWYER")
    if "_b_" in name_lower or name_lower.endswith("_b") or "_b_dirty" in name_lower or "_b_clean" in name_lower:
        return slot_to_character.get("ACTOR_B") or slot_to_character.get("ACTOR_OPPOSING_COUNSEL")

    # If only one character exists in the scene, default to that character
    unique_chars = list(set(slot_to_character.values()))
    if len(unique_chars) == 1:
        return unique_chars[0]

    return None

def normalize_subject(subj: Optional[str], zone_assignments: Optional[dict] = None, slot_to_character: Optional[dict] = None) -> Optional[str]:
    if not subj:
        return None
    
    subj_lower = subj.lower().split(".")[0]
    
    # If the subject is a zone name or references a set structure, try to resolve it to a character ID
    if zone_assignments and slot_to_character:
        # Clean the subject zone name (remove snap_ prefix if any)
        clean_subj = subj_lower.replace("snap_", "")
        
        # 1. Direct or substring match
        for slot, zone_name in zone_assignments.items():
            if not zone_name:
                continue
            clean_zone_name = zone_name.lower().replace("snap_", "")
            if clean_subj in clean_zone_name or clean_zone_name in clean_subj:
                char_id = slot_to_character.get(slot)
                if char_id:
                    print(f"  🔍 [camera-matcher] Resolved subject '{subj}' to character '{char_id}' via slot '{slot}' (substring match)")
                    return char_id.lower()
                    
        # 2. Keyword-based match for distinct areas (e.g. coffee, door, freezer, etc.)
        DISTINCTIVE_KEYWORDS = ["coffee", "door", "entrance", "exit", "freezer", "fridge", "cooler", "grill", "witness", "judge"]
        for kw in DISTINCTIVE_KEYWORDS:
            if kw in clean_subj:
                for slot, zone_name in zone_assignments.items():
                    if not zone_name:
                        continue
                    clean_zone_name = zone_name.lower().replace("snap_", "")
                    if kw in clean_zone_name:
                        char_id = slot_to_character.get(slot)
                        if char_id:
                            print(f"  🔍 [camera-matcher] Resolved subject '{subj}' to character '{char_id}' via slot '{slot}' (keyword '{kw}' match)")
                            return char_id.lower()
                            
    return subj.split(".")[0].lower()


def match_camera(shot_intent: dict,
                 available_cameras: list[dict],
                 slot_to_character: dict) -> dict:
    """Matches a shot's declared intent to the best available camera.

    Returns the best matching camera dict from available_cameras.
    """
    if not available_cameras:
        raise ValueError("No available cameras to match against.")

    intent_type = shot_intent.get("shot_type", "MCU")
    intent_subject = shot_intent.get("subject")
    intent_angle = get_simplified_angle(shot_intent.get("angle"))
    intent_height = get_simplified_height(shot_intent.get("height"))

    # Check if there are any cameras specifically matching the intent subject
    has_subject_specific_cam = False
    zone_assign = shot_intent.get("zone_assignments")
    intent_subject_norm = normalize_subject(intent_subject, zone_assign, slot_to_character)
    if intent_subject_norm:
        for cam in available_cameras:
            cam_sub = parse_camera_subject(cam["name"], slot_to_character)
            if cam_sub and normalize_subject(cam_sub, zone_assign, slot_to_character) == intent_subject_norm:
                has_subject_specific_cam = True
                break

    best_cam = None
    best_score = -999.0

    for cam in available_cameras:
        cam_name = cam["name"]

        # 1. Type match
        cam_type_lower = cam.get("type", "MCU").lower()
        intent_type_lower = intent_type.lower()
        if cam_type_lower == intent_type_lower:
            type_score = 1.0
        elif (cam_type_lower in ["mcu", "cu", "ecu"] and intent_type_lower in ["mcu", "cu", "ecu"]):
            type_score = 0.5
        elif (cam_type_lower in ["ms", "mws", "ots"] and intent_type_lower in ["ms", "mws", "ots"]):
            type_score = 0.5
        elif (cam_type_lower in ["ws", "mws", "ews"] and intent_type_lower in ["ws", "mws", "ews"]):
            type_score = 0.5
        elif (cam_type_lower in ["ms", "mws"] and intent_type_lower in ["mcu", "cu"]) or \
             (cam_type_lower in ["mcu", "cu"] and intent_type_lower in ["ms", "mws"]):
            # Allow fallback between medium and close/close-up shots
            type_score = 0.3
        else:
            type_score = 0.0

        # 2. Subject match
        cam_subject = parse_camera_subject(cam_name, slot_to_character)
        speaker = shot_intent.get("speaker")
        speaker_norm = normalize_subject(speaker, zone_assign, slot_to_character)
        cam_subject_norm = normalize_subject(cam_subject, zone_assign, slot_to_character)

        if intent_subject_norm:
            if cam_subject_norm:
                if cam_subject_norm == intent_subject_norm:
                    subject_score = 1.0
                elif speaker_norm and cam_subject_norm == speaker_norm:
                    # If the camera subject matches the active speaker, favor it with a strong fallback score (0.8)
                    subject_score = 0.8
                else:
                    subject_score = 0.0
            else:
                # Intent has a specific subject, but this camera has no subject (e.g. group/master/two-shot).
                # If a subject-specific camera exists, penalize this group camera heavily.
                # Otherwise, allow as weak fallback.
                subject_score = 0.0 if has_subject_specific_cam else 0.3
        else:
            if speaker_norm and cam_subject_norm == speaker_norm:
                subject_score = 1.0
            else:
                subject_score = 0.5

        # 3. Angle match
        cam_angle = get_camera_angle(cam_name)
        if cam_angle == intent_angle:
            angle_score = 1.0
        elif (cam_angle in ["3q", "ots"] and intent_angle in ["3q", "ots"]):
            angle_score = 0.5
        elif (cam_angle in ["frontal", "3q"] and intent_angle in ["frontal", "3q"]):
            angle_score = 0.5
        else:
            angle_score = 0.0

        # 4. Height match
        cam_height = get_camera_height(cam_name)
        if cam_height == intent_height:
            height_score = 1.0
        elif (cam_height == "eye_level" or intent_height == "eye_level"):
            height_score = 0.5
        else:
            height_score = 0.0

        # 5. Use-for match
        use_for_score = get_use_for_score(cam.get("use_for", []), intent_type, intent_angle)

        # Total weighted score
        score = (type_score * 8.0 +
                 subject_score * 8.0 +
                 angle_score * 12.0 +
                 height_score * 2.0 +
                 use_for_score * 4.0)

        # Action/Non-dialogue score adjustments to favor environmental/action framing
        has_dialogue = shot_intent.get("has_dialogue", True)
        if not has_dialogue:
            action_adjust = 0.0
            
            # Only penalize tight close-ups if the director didn't explicitly ask for one
            is_explicit_close = intent_type_lower in ["cu", "ecu", "insert"]
            is_explicit_medium = intent_type_lower in ["mcu"]
            
            if cam_type_lower in ["cu", "ecu"] and not is_explicit_close:
                action_adjust -= 5.0
            elif cam_type_lower == "mcu" and not (is_explicit_medium or is_explicit_close):
                action_adjust -= 3.0
                
            # Only penalize clean singles if the director didn't explicitly ask for an angle that is clean by default (like profile)
            is_explicit_clean_angle = intent_angle in ["profile"]
            if cam.get("clean", False) and not is_explicit_clean_angle:
                action_adjust -= 3.0
                
            # Only boost behind/rear action shots if the director didn't ask for a specific non-behind angle
            is_explicit_other_angle = intent_angle in ["profile", "ots", "frontal", "3q"]
            if "behind" in cam_name.lower() and not is_explicit_other_angle:
                action_adjust += 3.0
            
            score += action_adjust
            print(f"    🎬 Non-dialogue adjustment for '{cam_name}': {action_adjust:+.1f} | Adjusted Total={score:.2f}")

        # Doorway beat adjustments to favor doorway framing
        is_door_beat = shot_intent.get("is_door_beat", False)
        if is_door_beat:
            doorway_adjust = 0.0
            if "door" in cam_name.lower():
                doorway_adjust += 8.0
            if "behind" in cam_name.lower():
                doorway_adjust -= 5.0
            
            score += doorway_adjust
            print(f"    🎬 Doorway beat adjustment for '{cam_name}': {doorway_adjust:+.1f} | Adjusted Total={score:.2f}")

        print(f"  📷 Scored camera '{cam_name}': type_score={type_score}, subj_score={subject_score}, angle_score={angle_score}, height_score={height_score}, use_for_score={use_for_score} | Total={score:.2f}")

        if score > best_score:
            best_score = score
            best_cam = cam

    print(f"  🏆 Selected camera '{best_cam['name']}' with score {best_score:.2f}")
    return best_cam
