# Blender Python
# Pose a Mixamo armature from an OpenPose JSON file.
#
# Works best as a first-pass 2D pose transfer:
# OpenPose 2D has no depth or bone twist, so hands/feet/head may need polish.

import bpy
import json
from mathutils import Vector, Matrix

# ------------------------------------------------------------
# USER SETTINGS
# ------------------------------------------------------------

JSON_PATH = "/media/leon/oldlarge/Downloads/shots/poses/dance_01.json"

# Leave as None to use the selected armature.
# Or set this to "MARK_armature", "SARAH_armature", etc.
ARMATURE_OBJECT_NAME = None

FRAME_INDEX = 0
PERSON_INDEX = 0

CONFIDENCE_MIN = 0.15

# OpenPose image X maps to this armature-local direction.
# OpenPose image Y-up maps to this armature-local direction.
# For a normal Mixamo character, X/Z is usually the right choice.
ARMATURE_RIGHT_AXIS = Vector((1, 0, 0))
ARMATURE_UP_AXIS    = Vector((0, 0, 1))

# Flip these if the pose appears mirrored or backwards.
MIRROR_X = False
SWAP_LEFT_RIGHT_LABELS = False

# If True, remove the current action/animation and reset the pose first.
CLEAR_EXISTING_ANIMATION = True
RESET_POSE_FIRST = True

# Optional visual markers for debugging OpenPose joint placement.
CREATE_DEBUG_MARKERS = True
DEBUG_MARKER_PREFIX = "OPENPOSE_TARGET_"

# Optional keyframing.
KEYFRAME_POSE = False
KEYFRAME_FRAME = 1


# ------------------------------------------------------------
# OPENPOSE JOINT DEFINITIONS
# ------------------------------------------------------------

BODY_18 = [
    "Nose", "Neck",
    "RShoulder", "RElbow", "RWrist",
    "LShoulder", "LElbow", "LWrist",
    "RHip", "RKnee", "RAnkle",
    "LHip", "LKnee", "LAnkle",
    "REye", "LEye", "REar", "LEar",
]

BODY_25 = [
    "Nose", "Neck",
    "RShoulder", "RElbow", "RWrist",
    "LShoulder", "LElbow", "LWrist",
    "MidHip",
    "RHip", "RKnee", "RAnkle",
    "LHip", "LKnee", "LAnkle",
    "REye", "LEye", "REar", "LEar",
    "LBigToe", "LSmallToe", "LHeel",
    "RBigToe", "RSmallToe", "RHeel",
]

LEFT_RIGHT_SWAP = {
    "LShoulder": "RShoulder",
    "LElbow": "RElbow",
    "LWrist": "RWrist",
    "LHip": "RHip",
    "LKnee": "RKnee",
    "LAnkle": "RAnkle",
    "LEye": "REye",
    "LEar": "REar",
    "LBigToe": "RBigToe",
    "LSmallToe": "RSmallToe",
    "LHeel": "RHeel",

    "RShoulder": "LShoulder",
    "RElbow": "LElbow",
    "RWrist": "LWrist",
    "RHip": "LHip",
    "RKnee": "LKnee",
    "RAnkle": "LAnkle",
    "REye": "LEye",
    "REar": "LEar",
    "RBigToe": "LBigToe",
    "RSmallToe": "LSmallToe",
    "RHeel": "LHeel",
}

# Mixamo bone suffix -> OpenPose joint A -> OpenPose joint B.
# The script ignores the Mixamo prefix, so both mixamorig:Hips and
# mixamorig1:Hips work.
MIXAMO_SEGMENTS = [
    # Torso
    ("Spine",  "MidHip", "Neck"),
    ("Spine1", "MidHip", "Neck"),
    ("Spine2", "MidHip", "Neck"),

    # Shoulders / arms
    ("LeftShoulder",  "Neck",      "LShoulder"),
    ("LeftArm",       "LShoulder", "LElbow"),
    ("LeftForeArm",   "LElbow",    "LWrist"),

    ("RightShoulder", "Neck",      "RShoulder"),
    ("RightArm",      "RShoulder", "RElbow"),
    ("RightForeArm",  "RElbow",    "RWrist"),

    # Legs
    ("LeftUpLeg",  "LHip",   "LKnee"),
    ("LeftLeg",    "LKnee",  "LAnkle"),

    ("RightUpLeg", "RHip",   "RKnee"),
    ("RightLeg",   "RKnee",  "RAnkle"),

    # Head / neck approximation
    ("Neck", "Neck", "Nose"),
    ("Head", "Neck", "Nose"),

    # Feet, only available in BODY_25 files.
    ("LeftFoot",  "LAnkle", "LBigToe"),
    ("RightFoot", "RAnkle", "RBigToe"),
]


# ------------------------------------------------------------
# ARMATURE HELPERS
# ------------------------------------------------------------

def get_armature_object(name=None):
    if name:
        obj = bpy.data.objects.get(name)
        if not obj:
            raise RuntimeError(f"Could not find object named {name!r}")
        if obj.type != "ARMATURE":
            raise RuntimeError(f"Object {name!r} is not an armature")
        return obj

    obj = bpy.context.object
    if obj and obj.type == "ARMATURE":
        return obj

    selected = [o for o in bpy.context.selected_objects if o.type == "ARMATURE"]
    if selected:
        return selected[0]

    armatures = [o for o in bpy.context.scene.objects if o.type == "ARMATURE"]
    if len(armatures) == 1:
        return armatures[0]

    raise RuntimeError(
        "Select an armature or set ARMATURE_OBJECT_NAME at the top of the script."
    )


def find_pose_bone_by_suffix(arm_obj, suffix):
    wanted = suffix.lower()

    for pb in arm_obj.pose.bones:
        clean = pb.name.split(":")[-1].lower()
        if clean == wanted:
            return pb

    # Fallback: useful for minor naming variants.
    for pb in arm_obj.pose.bones:
        clean = pb.name.split(":")[-1].lower()
        if clean.endswith(wanted):
            return pb

    return None


def bone_depth(pb):
    depth = 0
    p = pb.parent
    while p:
        depth += 1
        p = p.parent
    return depth


def reset_pose(arm_obj):
    for pb in arm_obj.pose.bones:
        pb.location = (0, 0, 0)
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.scale = (1, 1, 1)


def clear_debug_markers():
    for obj in list(bpy.data.objects):
        if obj.name.startswith(DEBUG_MARKER_PREFIX):
            bpy.data.objects.remove(obj, do_unlink=True)


def make_debug_marker(name, arm_obj, local_pos):
    empty = bpy.data.objects.new(DEBUG_MARKER_PREFIX + name, None)
    empty.empty_display_type = "SPHERE"
    empty.empty_display_size = 0.035
    bpy.context.collection.objects.link(empty)

    empty.parent = arm_obj
    empty.location = local_pos
    return empty


def rest_extent_along_axis(arm_obj, axis):
    axis = axis.normalized()
    values = []

    for b in arm_obj.data.bones:
        values.append(b.head_local.dot(axis))
        values.append(b.tail_local.dot(axis))

    if not values:
        return 1.0

    extent = max(values) - min(values)
    return max(extent, 0.001)


# ------------------------------------------------------------
# OPENPOSE PARSING
# ------------------------------------------------------------

def load_openpose_frame(json_path, frame_index=0, person_index=0):
    with open(json_path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    # Supports either:
    #   [ { frame }, { frame } ... ]
    # or:
    #   { people: [...] }
    if isinstance(raw, list):
        frame = raw[frame_index]
    else:
        frame = raw

    people = frame.get("people", [])
    if not people:
        raise RuntimeError("No people found in OpenPose JSON")

    person = people[person_index]
    values = person.get("pose_keypoints_2d")
    if not values:
        raise RuntimeError("No pose_keypoints_2d found for selected person")

    if len(values) == 54:
        joint_names = BODY_18
    elif len(values) == 75:
        joint_names = BODY_25
    else:
        raise RuntimeError(
            f"Unsupported pose_keypoints_2d length: {len(values)}. "
            "Expected 54 for BODY_18 or 75 for BODY_25."
        )

    points = {}
    for i, name in enumerate(joint_names):
        x = values[i * 3 + 0]
        y = values[i * 3 + 1]
        c = values[i * 3 + 2]
        points[name] = {"x": x, "y": y, "c": c}

    canvas_w = frame.get("canvas_width", 1)
    canvas_h = frame.get("canvas_height", 1)

    add_derived_joints(points)

    return points, canvas_w, canvas_h


def is_visible(points, name):
    p = points.get(name)
    return p is not None and p["c"] >= CONFIDENCE_MIN


def add_midpoint(points, out_name, a_name, b_name):
    if is_visible(points, a_name) and is_visible(points, b_name):
        a = points[a_name]
        b = points[b_name]
        points[out_name] = {
            "x": (a["x"] + b["x"]) * 0.5,
            "y": (a["y"] + b["y"]) * 0.5,
            "c": min(a["c"], b["c"]),
        }


def add_derived_joints(points):
    if "MidHip" not in points:
        add_midpoint(points, "MidHip", "LHip", "RHip")

    if "MidShoulder" not in points:
        add_midpoint(points, "MidShoulder", "LShoulder", "RShoulder")


def maybe_swap_joint_name(name):
    if not SWAP_LEFT_RIGHT_LABELS:
        return name
    return LEFT_RIGHT_SWAP.get(name, name)


def estimate_openpose_height_pixels(points):
    top_candidates = ["Nose", "LEye", "REye", "LEar", "REar", "Neck"]
    bottom_candidates = [
        "LAnkle", "RAnkle",
        "LHeel", "RHeel",
        "LBigToe", "RBigToe",
    ]

    tops = [points[n]["y"] for n in top_candidates if is_visible(points, n)]
    bottoms = [points[n]["y"] for n in bottom_candidates if is_visible(points, n)]

    if tops and bottoms:
        return max(bottoms) - min(tops)

    # Fallback to all visible points.
    ys = [p["y"] for p in points.values() if p["c"] >= CONFIDENCE_MIN]
    if len(ys) >= 2:
        return max(ys) - min(ys)

    return 1.0


def convert_points_to_armature_space(points, arm_obj, canvas_w, canvas_h):
    right_axis = ARMATURE_RIGHT_AXIS.normalized()
    up_axis = ARMATURE_UP_AXIS.normalized()

    if MIRROR_X:
        right_axis = -right_axis

    hips_pb = find_pose_bone_by_suffix(arm_obj, "Hips")
    if hips_pb:
        anchor = hips_pb.bone.head_local.copy()
    else:
        anchor = Vector((0, 0, 0))

    if is_visible(points, "MidHip"):
        origin_x = points["MidHip"]["x"]
        origin_y = points["MidHip"]["y"]
    else:
        origin_x = canvas_w * 0.5
        origin_y = canvas_h * 0.5

    openpose_height_px = max(estimate_openpose_height_pixels(points), 1.0)
    armature_height = rest_extent_along_axis(arm_obj, up_axis)
    world_per_pixel = armature_height / openpose_height_px

    converted = {}

    for name, p in points.items():
        if p["c"] < CONFIDENCE_MIN:
            continue

        dx = (p["x"] - origin_x) * world_per_pixel
        dy_up = (origin_y - p["y"]) * world_per_pixel

        converted[name] = anchor + right_axis * dx + up_axis * dy_up

    return converted


# ------------------------------------------------------------
# POSE TRANSFER
# ------------------------------------------------------------

def rotate_pose_bone_toward_direction(pb, target_dir):
    if target_dir.length < 0.0001:
        return False

    current_dir = pb.tail - pb.head
    if current_dir.length < 0.0001:
        return False

    current_dir.normalize()
    target_dir = target_dir.normalized()

    q_delta = current_dir.rotation_difference(target_dir)

    pivot = pb.head.copy()
    rot = q_delta.to_matrix().to_4x4()

    # Rotate the pose bone in armature/object space around its head.
    pb.matrix = (
        Matrix.Translation(pivot)
        @ rot
        @ Matrix.Translation(-pivot)
        @ pb.matrix
    )

    return True


def apply_openpose_pose(arm_obj, target_points):
    resolved = []

    for index, (bone_suffix, joint_a, joint_b) in enumerate(MIXAMO_SEGMENTS):
        pb = find_pose_bone_by_suffix(arm_obj, bone_suffix)
        if not pb:
            continue

        a = maybe_swap_joint_name(joint_a)
        b = maybe_swap_joint_name(joint_b)

        if a not in target_points or b not in target_points:
            continue

        resolved.append((bone_depth(pb), index, pb, a, b))

    resolved.sort(key=lambda item: (item[0], item[1]))

    posed = []
    skipped = []

    for _, _, pb, joint_a, joint_b in resolved:
        target_dir = target_points[joint_b] - target_points[joint_a]

        ok = rotate_pose_bone_toward_direction(pb, target_dir)
        bpy.context.view_layer.update()

        if ok:
            posed.append(pb.name)
        else:
            skipped.append(pb.name)

    return posed, skipped


def keyframe_pose(arm_obj, frame):
    for pb in arm_obj.pose.bones:
        pb.keyframe_insert(data_path="location", frame=frame)
        pb.keyframe_insert(data_path="rotation_quaternion", frame=frame)
        pb.keyframe_insert(data_path="scale", frame=frame)


# ------------------------------------------------------------
# MAIN
# ------------------------------------------------------------

def main():
    arm_obj = get_armature_object(ARMATURE_OBJECT_NAME)

    bpy.context.view_layer.objects.active = arm_obj
    arm_obj.select_set(True)
    arm_obj.data.pose_position = "POSE"

    if CLEAR_EXISTING_ANIMATION and arm_obj.animation_data:
        arm_obj.animation_data_clear()

    if RESET_POSE_FIRST:
        reset_pose(arm_obj)
        bpy.context.view_layer.update()

    points, canvas_w, canvas_h = load_openpose_frame(
        JSON_PATH,
        frame_index=FRAME_INDEX,
        person_index=PERSON_INDEX,
    )

    target_points = convert_points_to_armature_space(
        points,
        arm_obj,
        canvas_w,
        canvas_h,
    )

    if CREATE_DEBUG_MARKERS:
        clear_debug_markers()
        for name, local_pos in target_points.items():
            make_debug_marker(name, arm_obj, local_pos)

    posed, skipped = apply_openpose_pose(arm_obj, target_points)

    if KEYFRAME_POSE:
        keyframe_pose(arm_obj, KEYFRAME_FRAME)

    print("OpenPose pose transfer complete.")
    print(f"Armature: {arm_obj.name}")
    print(f"Posed bones: {len(posed)}")
    for name in posed:
        print(f"  posed: {name}")

    if skipped:
        print(f"Skipped bones: {len(skipped)}")
        for name in skipped:
            print(f"  skipped: {name}")


main()
