import ast
import math
from pathlib import Path
from types import SimpleNamespace


RENDER_MARKERS_PATH = Path(__file__).resolve().parents[2] / "blender" / "render_markers.py"


def _load_has_camera_movement():
    source = RENDER_MARKERS_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(RENDER_MARKERS_PATH))
    func_node = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "_has_camera_movement"
    )
    mod = ast.Module(body=[func_node], type_ignores=[])
    ns = {"math": math}
    exec(compile(mod, str(RENDER_MARKERS_PATH), "exec"), ns)
    return ns["_has_camera_movement"]


class _Vec:
    def __init__(self, x, y, z):
        self.x, self.y, self.z = x, y, z

    def __sub__(self, other):
        return _Vec(self.x - other.x, self.y - other.y, self.z - other.z)

    @property
    def length(self):
        return math.sqrt(self.x ** 2 + self.y ** 2 + self.z ** 2)

    def angle(self, other, fallback=0.0):
        denom = self.length * other.length
        if denom == 0:
            return fallback
        dot = max(-1.0, min(1.0, (self.x * other.x + self.y * other.y + self.z * other.z) / denom))
        return math.acos(dot)


def test_render_markers_defines_previz_flag_and_manifest_field():
    source = RENDER_MARKERS_PATH.read_text(encoding="utf-8")
    assert '"--export-previz-video"' in source
    assert '"previz_video_path": previz_video_rel' in source
    assert "def _render_previz_video(" in source
    assert 'media_type' in source
    assert 'finally:' in source


def test_has_camera_movement_thresholds():
    has_cam_move = _load_has_camera_movement()
    p0 = _Vec(0.0, 0.0, 1.5)
    f0 = _Vec(0.0, 1.0, 0.0)

    # Static camera
    assert has_cam_move(p0, f0, _Vec(0.05, 0.0, 1.5), _Vec(0.02, 1.0, 0.0)) is False
    # Significant translation (> 0.25m)
    assert has_cam_move(p0, f0, _Vec(0.6, 0.0, 1.5), f0) is True
    # Significant pan (> 8 deg)
    rad = math.radians(15.0)
    assert has_cam_move(p0, f0, p0, _Vec(math.sin(rad), math.cos(rad), 0.0)) is True
