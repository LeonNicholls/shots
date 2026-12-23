import os
import json

POSE_DIR = "poses"

def find_pose_file(posture):
    """
    Finds a pose JSON file based on the posture string.
    Semantic matching: looks for keywords in filenames.
    """
    if not os.path.exists(POSE_DIR):
        print(f"  ⚠️ Pose directory '{POSE_DIR}' not found. Using default posture.")
        return None

    posture = posture.lower()
    files = os.listdir(POSE_DIR)
    json_files = [f for f in files if f.endswith('.json')]
    
    # Direct match
    for f in json_files:
        if posture in f.lower():
            return os.path.join(POSE_DIR, f)
            
    # Keyword match fallback
    keywords = {
        "standing": "standing_01.json",
        "sitting": "sitting_01.json",
        "dancing": "dance_01.json",
        "flexing": "flexing_01.json",
        "jumping": "jumping_01.json",
        "laying": "laying_02.json",
        "tpose": "tpose_01.json"
    }
    
    for kw, filename in keywords.items():
        if kw in posture:
            return os.path.join(POSE_DIR, filename)
            
    return os.path.join(POSE_DIR, "standing_01.json") # Default

def apply_pose(obj, pose_file):
    """
    Stubs for retargeting OpenPose keypoints to a Blender armature.
    In v1, we just log that we found the file and read keypoints.
    """
    if not pose_file:
        return
        
    print(f"  Posing {obj.name} using {pose_file}")
    
    try:
        with open(pose_file, 'r') as f:
            data = json.load(f)
            
        if isinstance(data, list) and len(data) > 0:
            people = data[0].get('people', [])
        else:
            people = data.get('people', [])

        if not people:
            print(f"  ⚠️ No people found in pose file: {pose_file}")
            return
            
        keypoints = people[0].get('pose_keypoints_2d', [])
        print(f"  Read {len(keypoints) // 3} keypoints from {pose_file}")
        
    except Exception as e:
        print(f"  ❌ Error applying pose: {e}")
