"""Pure-Python deterministic spatial constraint solver & auto-repair for SetBlueprint."""

from __future__ import annotations

import copy
from dataclasses import asdict, dataclass, field
import json
import math
import os
import re
from typing import Any

from blueprint_schema import (
    ActionZoneSpec,
    AlcoveSpec,
    AnchorSpec,
    ArchModuleSpec,
    OpeningSpec,
    PlacementSpec,
    SetBlueprint,
    VALID_WALLS,
)
from catalog_index import CatalogAsset, CatalogIndex, _strip_prepositional_tail
from hero_prop_slots import build_slot_expectations, evaluate_slot_expectations

# Compass bearing: 0=North (+Y), 90=East (+X), 180=South (-Y), 270=West (-X)
COMPASS_MAP = {"north": 0.0, "east": 90.0, "south": 180.0, "west": 270.0}

# Wall inward normal in (nx, ny) and compass facing into the room
WALL_INWARD_NORMAL = {
    "north": (0.0, -1.0),
    "south": (0.0, 1.0),
    "east": (-1.0, 0.0),
    "west": (1.0, 0.0),
}
WALL_INWARD_COMPASS = {
    "north": 180.0,  # facing South into room
    "south": 0.0,    # facing North into room
    "east": 270.0,   # facing West into room
    "west": 90.0,    # facing East into room
}


def compass_to_vec(compass_deg: float) -> tuple[float, float]:
    rad = math.radians(compass_deg)
    return (math.sin(rad), math.cos(rad))


def vec_to_compass(dx: float, dy: float) -> float:
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return 180.0
    deg = math.degrees(math.atan2(dx, dy)) % 360.0
    return deg


def snap_cardinal_compass(compass_deg: float) -> float:
    deg = compass_deg % 360.0
    best = min(COMPASS_MAP.values(), key=lambda c: min(abs(deg - c), 360.0 - abs(deg - c)))
    return best


def compass_to_blender_yaw(compass_deg: float, front_axis: str = "-Y") -> float:
    """Converts compass bearing (0=N, 90=E, 180=S, 270=W) to Blender Z rotation (deg)."""
    axis = (front_axis or "-Y").strip().upper()
    base_yaw = (180.0 - compass_deg) % 360.0
    if axis == "+Y":
        return (base_yaw + 180.0) % 360.0
    if axis == "+X":
        return (base_yaw + 90.0) % 360.0
    if axis == "-X":
        return (base_yaw - 90.0) % 360.0
    return base_yaw


@dataclass
class SolvedAlcove:
    id: str
    wall: str
    offset_along_m: float
    width_m: float
    depth_m: float
    height_m: float
    bounds_xy: list[float]  # [min_x, max_x, min_y, max_y]


@dataclass
class SolvedWing:
    id: str
    wall: str
    offset_along_m: float
    width_m: float
    depth_m: float
    height_m: float
    partition_mode: str
    door_width_m: float
    bounds_xy: list[float]  # [min_x, max_x, min_y, max_y]
    cutout_ab: list[float]  # [a, b] along host wall span


@dataclass
class SolvedOpening:
    id: str
    kind: str
    wall: str
    offset_along_m: float
    width_m: float
    height_m: float
    sill_z_m: float
    door_style: str
    backdrop_description: str
    threshold_xyz: list[float]
    inward_normal: list[float]
    wet_glass: bool = False


@dataclass
class SolvedArchModule:
    id: str
    kind: str
    location_xyz: list[float]
    dims_m: list[float]
    compass_deg: float
    yaw_deg: float
    wall: str | None
    material_tint: list[float] | None
    top_surface_z: float
    notes: str = ""


@dataclass
class SolvedPlacement:
    id: str
    label: str
    role: str
    asset_id: str | None
    resolution_mode: str
    proxy_shape: str
    location_xyz: list[float]
    dims_m: list[float]
    scale_xyz: list[float]
    compass_deg: float
    yaw_deg: float
    front_axis: str
    directional: bool
    is_desk: bool
    is_movable_prop: bool
    prop_id: str | None
    series_persists: bool
    material_tint: list[float] | None
    surface_parent_id: str | None = None
    surface_offset_xy: list[float] | None = None
    top_surface_z: float = 0.0
    bottom_z_offset: float = 0.0
    desired_bottom_z: float = 0.0
    anchor_mode: str = "floor"
    bespoke_script_path: str | None = None


@dataclass
class SolvedActionZone:
    id: str
    posture: str
    archetype_tags: list[str]
    location_xyz: list[float]
    facing_deg: float
    chair_object: str | None
    surface_object: str | None
    seat_pan_z: float | None
    footprint_radius: float
    aliases: list[str]


@dataclass
class SolvedPracticalLight:
    id: str
    kind: str
    location_xyz: list[float]
    color_temp_k: int
    intensity: float


@dataclass
class SolvedBlueprint:
    schema_version: int
    set_id: str
    dimensions_m: list[float]
    ceiling_type: str
    palette: dict[str, Any]
    alcoves: list[SolvedAlcove]
    openings: list[SolvedOpening]
    architecture_modules: list[SolvedArchModule]
    placements: list[SolvedPlacement]
    action_zones: list[SolvedActionZone]
    lighting: dict[str, Any]
    practicals: list[SolvedPracticalLight]
    rugs: list[dict[str, Any]] = field(default_factory=list)
    solver_warnings: list[str] = field(default_factory=list)
    enclosure_type: str = "interior"
    open_walls: list[str] = field(default_factory=list)
    parapet_height_m: float = 0.0
    wings: list[SolvedWing] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SolveResult:
    solved: SolvedBlueprint | None
    auto_fixes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    hard_errors: list[str] = field(default_factory=list)


class _WallIntervalTracker:
    """Tracks dual-band occupied 1D intervals [a, b] (floor vs upper wall) and resolves collisions."""

    def __init__(self, wall_spans: dict[str, float], margin: float = 0.20, min_gap: float = 0.15) -> None:
        self.wall_spans = wall_spans
        self.margin = margin
        self.min_gap = min_gap
        self.occupied_floor: dict[str, list[tuple[float, float, str]]] = {w: [] for w in VALID_WALLS}
        self.occupied_upper: dict[str, list[tuple[float, float, str]]] = {w: [] for w in VALID_WALLS}
        self._z_entries: dict[str, list[tuple[float, float, float, float, str]]] = {w: [] for w in VALID_WALLS}
        # Preserve .occupied as floor-band alias for any external readers
        self.occupied = self.occupied_floor

    @staticmethod
    def _band_z_range(band: str) -> tuple[float, float]:
        b = (band or "both").lower()
        if b == "floor":
            return (0.0, 1.15)
        if b == "upper":
            return (1.15, 10.0)
        return (0.0, 10.0)

    def _bands_for(self, band: str) -> list[dict[str, list[tuple[float, float, str]]]]:
        b = (band or "both").lower()
        if b == "floor":
            return [self.occupied_floor]
        if b == "upper":
            return [self.occupied_upper]
        return [self.occupied_floor, self.occupied_upper]

    def reserve_fixed(
        self,
        wall: str,
        center: float,
        width: float,
        tag: str,
        *,
        band: str = "both",
        z_range: tuple[float, float] | None = None,
    ) -> float:
        half_span = self.wall_spans[wall] / 2.0
        half_w = width / 2.0
        lo_bound = -half_span + self.margin + half_w
        hi_bound = half_span - self.margin - half_w
        if lo_bound > hi_bound:
            clamped = 0.0
        else:
            clamped = max(lo_bound, min(hi_bound, center))
        z0, z1 = z_range if z_range is not None else self._band_z_range(band)
        for occ in self._bands_for(band):
            occ[wall].append((clamped - half_w, clamped + half_w, tag))
        self._z_entries[wall].append((clamped - half_w, clamped + half_w, z0, z1, tag))
        return clamped

    def place_disjoint(
        self,
        wall: str,
        desired_center: float,
        width: float,
        tag: str,
        *,
        band: str = "both",
        max_slide_m: float | None = None,
        z_range: tuple[float, float] | None = None,
    ) -> tuple[float, bool, bool]:
        """Places [c - w/2, c + w/2] along `wall` in `band` (and optional `z_range`) avoiding existing intervals + min_gap.

        Returns:
            (center, moved, fit_ok) where fit_ok=False means no non-overlapping slot existed.
        """
        half_span = self.wall_spans[wall] / 2.0
        half_w = width / 2.0
        lo_bound = -half_span + self.margin + half_w
        hi_bound = half_span - self.margin - half_w
        if lo_bound > hi_bound:
            return 0.0, False, False

        z0, z1 = z_range if z_range is not None else self._band_z_range(band)
        clamped_desired = max(lo_bound, min(hi_bound, desired_center))
        slide_limit = float(max_slide_m) if max_slide_m is not None else float("inf")
        if abs(clamped_desired - desired_center) <= slide_limit and self._is_free(
            wall, clamped_desired - half_w, clamped_desired + half_w, band=band, z_range=(z0, z1)
        ):
            for occ in self._bands_for(band):
                occ[wall].append((clamped_desired - half_w, clamped_desired + half_w, tag))
            self._z_entries[wall].append((clamped_desired - half_w, clamped_desired + half_w, z0, z1, tag))
            return clamped_desired, abs(clamped_desired - desired_center) > 1e-3, True

        # Search outward in 0.10m steps from clamped_desired
        best_c: float | None = None
        step = 0.10
        max_delta = min(half_span * 2.0, max_slide_m) if max_slide_m is not None else (half_span * 2.0)
        d = step
        while d <= max_delta:
            for cand in (clamped_desired + d, clamped_desired - d):
                if (
                    lo_bound <= cand <= hi_bound
                    and abs(cand - desired_center) <= slide_limit
                    and self._is_free(wall, cand - half_w, cand + half_w, band=band, z_range=(z0, z1))
                ):
                    best_c = cand
                    break
            if best_c is not None:
                break
            d += step

        if best_c is None:
            return clamped_desired, False, False

        for occ in self._bands_for(band):
            occ[wall].append((best_c - half_w, best_c + half_w, tag))
        self._z_entries[wall].append((best_c - half_w, best_c + half_w, z0, z1, tag))
        return best_c, True, True

    def is_interval_free(
        self,
        wall: str,
        a: float,
        b: float,
        *,
        band: str = "both",
        z_range: tuple[float, float] | None = None,
    ) -> bool:
        half_span = self.wall_spans[wall] / 2.0
        if a < (-half_span + self.margin - 1e-4) or b > (half_span - self.margin + 1e-4):
            return False
        return self._is_free(wall, a, b, band=band, z_range=z_range)

    def _is_free(
        self,
        wall: str,
        a: float,
        b: float,
        *,
        band: str = "both",
        z_range: tuple[float, float] | None = None,
    ) -> bool:
        z0, z1 = z_range if z_range is not None else self._band_z_range(band)
        for oa, ob, oz0, oz1, _tag in self._z_entries[wall]:
            if (a < (ob + self.min_gap) and b > (oa - self.min_gap)) and (z0 < (oz1 - 0.02) and z1 > (oz0 + 0.02)):
                return False
        return True


def _wall_to_world_xy(wall: str, offset_along: float, inward_dist: float, room_w: float, room_d: float) -> tuple[float, float]:
    """Maps wall name + 1D offset along wall + distance inward from wall inner face to world (x, y)."""
    if wall == "north":
        return (offset_along, room_d / 2.0 - inward_dist)
    if wall == "south":
        return (offset_along, -room_d / 2.0 + inward_dist)
    if wall == "east":
        return (room_w / 2.0 - inward_dist, offset_along)
    return (-room_w / 2.0 + inward_dist, offset_along)


def _oriented_xy_footprint(w: float, d: float, compass_deg: float) -> tuple[float, float]:
    rad = math.radians(compass_deg)
    c = abs(math.cos(rad))
    s = abs(math.sin(rad))
    return (w * c + d * s, w * s + d * c)


def _point_in_any_box(x: float, y: float, boxes: list[tuple[float, float, float, float]], margin: float = 0.08) -> bool:
    for min_x, max_x, min_y, max_y in boxes:
        if (min_x + margin) <= x <= (max_x - margin) and (min_y + margin) <= y <= (max_y - margin):
            return True
    return False


def _clamp_box_to_interior(
    x: float,
    y: float,
    half_x: float,
    half_y: float,
    room_w: float,
    room_d: float,
    alcoves: list[SolvedAlcove],
    margin: float = 0.06,
) -> tuple[float, float, bool]:
    """Clamps (x, y) so [x-hx, x+hx] x [y-hy, y+hy] stays inside main room or an alcove."""
    # If center falls inside an alcove rectangle, clamp inside that alcove
    for alc in alcoves:
        ax0, ax1, ay0, ay1 = alc.bounds_xy
        if ax0 <= x <= ax1 and ay0 <= y <= ay1:
            nx = max(ax0 + half_x + margin, min(ax1 - half_x - margin, x)) if (ax1 - ax0) > 2 * (half_x + margin) else (ax0 + ax1) * 0.5
            ny = max(ay0 + half_y + margin, min(ay1 - half_y - margin, y)) if (ay1 - ay0) > 2 * (half_y + margin) else (ay0 + ay1) * 0.5
            changed = abs(nx - x) > 1e-3 or abs(ny - y) > 1e-3
            return nx, ny, changed

    rx0, rx1 = -room_w / 2.0, room_w / 2.0
    ry0, ry1 = -room_d / 2.0, room_d / 2.0
    nx = max(rx0 + half_x + margin, min(rx1 - half_x - margin, x)) if (rx1 - rx0) > 2 * (half_x + margin) else 0.0
    ny = max(ry0 + half_y + margin, min(ry1 - half_y - margin, y)) if (ry1 - ry0) > 2 * (half_y + margin) else 0.0
    changed = abs(nx - x) > 1e-3 or abs(ny - y) > 1e-3
    return nx, ny, changed


def _nudge_out_of_boxes(
    x: float,
    y: float,
    half_x: float,
    half_y: float,
    keepouts: list[tuple[float, float, float, float]],
    room_w: float,
    room_d: float,
    alcoves: list[SolvedAlcove],
) -> tuple[float, float, bool]:
    changed = False
    cx, cy = x, y
    for kx0, kx1, ky0, ky1 in keepouts:
        if (cx - half_x) < kx1 and (cx + half_x) > kx0 and (cy - half_y) < ky1 and (cy + half_y) > ky0:
            # Push out along shortest axis
            push_left = (cx + half_x) - kx0
            push_right = kx1 - (cx - half_x)
            push_down = (cy + half_y) - ky0
            push_up = ky1 - (cy - half_y)
            moves = [
                (push_left, (-push_left - 0.05, 0.0)),
                (push_right, (push_right + 0.05, 0.0)),
                (push_down, (0.0, -push_down - 0.05)),
                (push_up, (0.0, push_up + 0.05)),
            ]
            moves.sort(key=lambda m: m[0])
            for _dist, (dx, dy) in moves:
                cand_x, cand_y, _ = _clamp_box_to_interior(cx + dx, cy + dy, half_x, half_y, room_w, room_d, alcoves)
                if not ((cand_x - half_x) < kx1 and (cand_x + half_x) > kx0 and (cand_y - half_y) < ky1 and (cand_y + half_y) > ky0):
                    cx, cy = cand_x, cand_y
                    changed = True
                    break
    return cx, cy, changed


def _is_trim_placement(id_str: str, label_str: str) -> bool:
    blob = f"{id_str} {label_str}".lower()
    return any(tok in blob for tok in ("wainscot", "baseboard", "crown_molding", "wall_molding"))


def _is_drape_placement(id_str: str, label_str: str) -> bool:
    blob = f"{id_str} {label_str}".lower().replace("_", " ")
    if re.search(
        r"\b(?:table|desk|console|ledge|counter|cabinet|credenza|sideboard|bed|sofa|chair|bench|stool|cart|trolley|cloth|tablecloth)\b",
        blob,
    ):
        return False
    return re.search(r"\b(?:drapes?|drapery|curtains?|valances?)\b", blob) is not None


def _is_window_blind_placement(id_str: str, label_str: str, asset_filename: str = "") -> bool:
    if (asset_filename or "").strip().lower() == "window_blinds.glb":
        return True
    blob = f"{id_str} {label_str}".lower()
    return any(tok in blob for tok in ("blind", "blinds", "venetian", "window_shade", "window shade", "roller_shade", "roller shade"))


def _is_ceiling_fixture(id_str: str, label_str: str, asset_filename: str = "") -> bool:
    blob = f"{id_str} {label_str} {asset_filename}".lower()
    if any(
        ex in blob
        for ex in (
            "standing",
            "floor_lamp",
            "floor lamp",
            "table_lamp",
            "table lamp",
            "desk_lamp",
            "desk lamp",
            "wall_lamp",
            "wall lamp",
            "wall_light",
            "wall light",
            "sconce",
        )
    ):
        return False
    if "ceiling" in blob and any(
        tok in blob
        for tok in (
            "light",
            "lamp",
            "cove",
            "dome",
            "panel",
            "fixture",
            "fan",
            "vent",
            "hood",
            "chandelier",
            "pendant",
            "troffer",
            "fluorescent",
            "strip",
            "diffuser",
            "lantern",
        )
    ):
        return True
    return any(
        tok in blob
        for tok in (
            "pendant",
            "chandelier",
            "fluorescent",
            "troffer",
            "cove_light",
            "cove light",
            "dome_light",
            "dome light",
            "flush_mount",
            "flush-mount",
            "flush mount",
            "semi-flush",
            "semi_flush",
            "recessed_light",
            "recessed light",
            "downlight",
            "overhead_light",
            "overhead light",
            "overhead_lamp",
            "overhead lamp",
            "flut_light",
            "flut light",
            "hood_vent",
            "ventilation hood",
            "range hood",
        )
    )


_RAIN_TOKENS = ("rain", "storm", "wet", "drizzle", "downpour", "streaking")

_SEMANTIC_MATERIAL_RULES: tuple[tuple[tuple[str, ...], tuple[list[float], float, float]], ...] = (
    (("marble", "alabaster", "limestone", "travertine"), ([0.84, 0.82, 0.78], 0.28, 0.0)),
    (("stone", "slate", "granite", "concrete"), ([0.42, 0.41, 0.39], 0.78, 0.0)),
    (("brick", "terracotta"), ([0.48, 0.24, 0.18], 0.85, 0.0)),
    (("mahogany", "walnut", "cherry", "dark wood", "ebony"), ([0.24, 0.14, 0.09], 0.42, 0.0)),
    (("oak", "wood", "teak", "timber", "wainscot", "lacquered"), ([0.46, 0.32, 0.20], 0.48, 0.0)),
    (("brass", "gold", "gilt", "bronze"), ([0.76, 0.58, 0.22], 0.26, 0.85)),
    (("silver", "steel", "chrome", "nickel", "iron", "metal", "stainless", "aluminum", "aluminium", "brushed"), ([0.66, 0.68, 0.71], 0.25, 0.85)),
    (("emerald", "forest green"), ([0.08, 0.32, 0.22], 0.82, 0.0)),
    (("crimson", "burgundy"), ([0.45, 0.10, 0.12], 0.75, 0.0)),
    (("navy",), ([0.12, 0.18, 0.32], 0.75, 0.0)),
    (("leather",), ([0.30, 0.17, 0.10], 0.45, 0.0)),
    (("cream", "ivory", "paper", "document", "deed", "folio", "receipt", "linen", "silk"), ([0.86, 0.83, 0.76], 0.78, 0.0)),
)


def infer_semantic_material_params(
    kind: str,
    text: str,
    palette: dict[str, Any] | None = None,
    *,
    explicit_tint: list[float] | None = None,
    role: str = "",
) -> tuple[list[float], float, float]:
    """Infers realistic (rgb, roughness, metallic) from material keywords and architectural kind."""
    pal = palette or {}
    blob = (text or "").lower()
    matched_params: tuple[list[float], float, float] | None = None
    for keywords, params in _SEMANTIC_MATERIAL_RULES:
        if any(kw in blob for kw in keywords):
            matched_params = (list(params[0]), params[1], params[2])
            break

    if explicit_tint is not None and len(explicit_tint) >= 3:
        rgb = [max(0.0, min(1.0, float(c))) for c in explicit_tint[:3]]
        if matched_params is not None:
            return rgb, matched_params[1], matched_params[2]
        return rgb, 0.55, 0.0

    if matched_params is not None:
        return matched_params

    k_low = (kind or "").strip().lower()
    if k_low == "fireplace":
        return ([0.78, 0.75, 0.70], 0.45, 0.0)
    if k_low in ("bar_counter", "builtin_shelving", "wainscoting"):
        trim = pal.get("trim_rgb") or [0.36, 0.26, 0.18]
        return ([float(c) for c in trim[:3]], 0.48, 0.0)
    if k_low in ("column", "partition_wall", "platform_stage"):
        wall = pal.get("wall_rgb") or [0.68, 0.66, 0.62]
        return ([float(c) for c in wall[:3]], 0.75, 0.0)
    if k_low == "booth_banquette":
        accent = pal.get("accent_rgb") or [0.35, 0.22, 0.18]
        return ([float(c) for c in accent[:3]], 0.70, 0.0)
    if role in ("hero_prop", "dynamic_prop"):
        return ([0.62, 0.46, 0.30], 0.55, 0.0)
    return ([0.46, 0.42, 0.38], 0.55, 0.0)


def resolve_surface_style_spec(style: str, surface: str = "wall") -> dict[str, Any]:
    """Maps palette wall_style/floor_style strings to deterministic shader parameters."""
    s = (style or "").strip().lower()
    surf = (surface or "wall").strip().lower()
    is_floor = surf == "floor"

    if any(k in s for k in ("tile", "ceramic", "porcelain", "subway", "checkered", "terrazzo", "linoleum")):
        return {
            "style": s or "tile",
            "shader": "tile",
            "roughness": 0.34,
            "metallic": 0.0,
            "bump_strength": 0.16,
            "pattern_scale": 0.35 if is_floor else 0.22,
        }
    if any(
        k in s
        for k in (
            "hardwood",
            "wood",
            "parquet",
            "plank",
            "oak",
            "walnut",
            "mahogany",
            "panel",
            "wainscot",
            "boiserie",
        )
    ):
        return {
            "style": s or "hardwood",
            "shader": "wood_planks",
            "roughness": 0.46 if is_floor else 0.54,
            "metallic": 0.0,
            "bump_strength": 0.06,
            "pattern_scale": 0.14 if is_floor else 0.45,
        }
    if any(k in s for k in ("brick", "masonry", "cinderblock", "cmu")):
        return {
            "style": s or "brick",
            "shader": "brick",
            "roughness": 0.84,
            "metallic": 0.0,
            "bump_strength": 0.14,
            "pattern_scale": 0.22,
        }
    if any(k in s for k in ("marble", "granite", "travertine", "polished_stone")):
        return {
            "style": s or "marble",
            "shader": "stone_noise",
            "roughness": 0.24,
            "metallic": 0.0,
            "bump_strength": 0.04,
            "pattern_scale": 1.8,
        }
    if any(k in s for k in ("concrete", "cement", "slate", "stone")):
        return {
            "style": s or "concrete",
            "shader": "stone_noise",
            "roughness": 0.78,
            "metallic": 0.0,
            "bump_strength": 0.10,
            "pattern_scale": 2.2,
        }
    if any(k in s for k in ("carpet", "rug", "velvet", "fabric", "acoustic", "felt", "wallpaper", "damask", "silk")):
        soft_fabric = any(k in s for k in ("carpet", "rug", "velvet", "fabric", "felt", "acoustic"))
        return {
            "style": s or "wallpaper",
            "shader": "stone_noise",
            "roughness": 0.90 if soft_fabric else 0.76,
            "metallic": 0.0,
            "bump_strength": 0.04,
            "pattern_scale": 8.0,
        }
    if any(k in s for k in ("metal", "steel", "aluminum", "corrugated")):
        return {
            "style": s or "metal",
            "shader": "flat",
            "roughness": 0.38,
            "metallic": 0.55,
            "bump_strength": 0.0,
            "pattern_scale": 1.0,
        }
    return {
        "style": s or ("hardwood" if is_floor else "painted"),
        "shader": "flat",
        "roughness": 0.68 if is_floor else 0.82,
        "metallic": 0.0,
        "bump_strength": 0.0,
        "pattern_scale": 1.0,
    }


def _clamp_small_surface_proxy_dims(
    pid: str,
    label: str,
    dims: tuple[float, float, float],
) -> tuple[tuple[float, float, float], bool]:
    """Caps oversized small-prop and lamp proxies placed on tabletops/credenzas."""
    blob = f"{pid} {label}".lower()
    if any(k in blob for k in ("monitor", "tv", "television", "screen", "console")):
        return dims, False
    w, d, h = dims
    if any(k in blob for k in ("lamp", "candelabra", "candlestick", "lantern")):
        nw, nd, nh = min(w, 0.32), min(d, 0.32), min(h, 0.45)
    elif any(k in blob for k in ("usb", "flash", "drive", "key", "coin", "ring", "cufflink", "pen", "magnifying", "card", "badge")):
        nw, nd, nh = max(0.03, min(w, 0.12)), max(0.03, min(d, 0.12)), max(0.02, min(h, 0.06))
    elif any(k in blob for k in ("deed", "document", "paper", "folio", "ledger", "receipt", "folder", "notebook", "book", "file", "menu", "letter")):
        nw, nd, nh = max(0.05, min(w, 0.32)), max(0.05, min(d, 0.32)), max(0.02, min(h, 0.05))
    elif any(k in blob for k in ("flute", "glass", "cup", "mug", "bottle", "bucket", "phone", "speakerphone", "kit", "box", "case", "tray", "salver")):
        nw, nd, nh = min(w, 0.28), min(d, 0.28), min(h, 0.26)
    else:
        nw, nd, nh = min(w, 0.42), min(d, 0.42), min(h, 0.40)
    changed = abs(nw - w) > 1e-4 or abs(nd - d) > 1e-4 or abs(nh - h) > 1e-4
    return (nw, nd, nh), changed


_ELECTRICAL_CONTROL_KW = (
    "switch",
    "outlet",
    "socket",
    "thermostat",
    "dimmer",
    "breaker",
    "keypad",
)


def _placement_subtype(p: PlacementSpec) -> str:
    head = _strip_prepositional_tail(p.label)
    blob = f"{p.id.lower().replace('_', ' ')} {head} {(p.asset_id or '').lower().replace('_', ' ')}"
    if p.role == "furniture":
        if any(k in blob for k in ("armchair", "club chair", "wingback", "lounge chair")):
            return "armchair"
        if any(k in blob for k in ("sofa", "couch", "settee", "loveseat")):
            return "sofa"
        if any(k in blob for k in ("chair", "stool", "bench", "banquette", "booth")):
            return "chair"
        if any(k in blob for k in ("coffee table",)):
            return "coffee_table"
        if any(k in blob for k in ("side table", "end table", "nightstand", "bedside")):
            return "side_table"
        if (
            any(k in blob for k in ("dining table", "supper table", "banquet table", "conference table", "restaurant table", "ikea table"))
            or ("table" in head and not any(k in head for k in ("lamp", "light", "candelabra", "side", "coffee")))
        ) and not any(k in blob for k in ("chair", "stool", "bench", "seat", "banquette", "booth")):
            return "dining_table"
        if any(k in blob for k in ("credenza", "sideboard", "buffet", "dresser", "tv stand")):
            return "credenza"
    if any(k in blob for k in ("standing lamp", "floor lamp")):
        return "standing_lamp"
    if any(k in blob for k in ("candelabra", "candlestick")):
        return "candlestick"
    if not any(k in blob for k in _ELECTRICAL_CONTROL_KW) and any(k in blob for k in ("sconce", "wall lamp", "wall light")):
        return "sconce"
    if "lamp" in blob or "table light" in blob:
        return "table_lamp"
    if "mirror" in blob:
        return "mirror"
    if any(k in blob for k in ("speakerphone", "telephone", "phone")):
        return "speakerphone"
    if "napkin" in blob:
        return "napkins"
    if "document" in blob or "ref 1010" in blob:
        return "documents"
    return ""


def _base_stem(pid: str) -> str:
    s = pid.lower()
    for suf in ("_asset", "_prop", "_surface", "_proxy", "_corner"):
        if s.endswith(suf):
            s = s[: -len(suf)]
    return s


def _deduplicate_shadow_placements(
    placements: list[PlacementSpec],
    zones: list[ActionZoneSpec],
    practicals: list[Any],
    *,
    allow_multi_table: bool = False,
) -> tuple[list[PlacementSpec], list[str]]:
    """Removes redundant dining tables and proxy+GLB shadow duplicates, repointing children/zones."""
    fixes: list[str] = []
    work = list(placements)

    def _repoint(old_id: str, new_id: str) -> None:
        if not old_id or not new_id or old_id == new_id:
            return
        for item in work:
            if item.anchor.parent_id == old_id:
                item.anchor.parent_id = new_id
            if item.anchor.target_id == old_id:
                item.anchor.target_id = new_id
        for z in zones:
            if z.chair_id == old_id:
                z.chair_id = new_id
            if z.surface_id == old_id:
                z.surface_id = new_id
            if z.anchor.target_id == old_id:
                z.anchor.target_id = new_id
        for pl in practicals:
            if getattr(pl, "anchor_placement_id", None) == old_id:
                pl.anchor_placement_id = new_id

    # Rule B first: consolidate duplicate dining/supper tables (single-table residential/office sets only)
    if not allow_multi_table:
        dining_tables = [p for p in work if _placement_subtype(p) == "dining_table"]
        if len(dining_tables) >= 2:
            def _table_score(tp: PlacementSpec) -> tuple[int, int, int, int]:
                child_cnt = sum(1 for c in work if c.anchor.parent_id == tp.id or c.anchor.target_id == tp.id)
                has_glb = 1 if tp.asset_id else 0
                has_dims = 1 if (tp.target_dims_m or tp.proxy_dims_m) else 0
                non_tiny = 0 if (tp.asset_id or "").lower() == "white_dining_table.glb" else 1
                return (non_tiny, has_glb + has_dims, child_cnt, 1 if tp.anchor.x_m != 0.0 or tp.anchor.y_m != 0.0 else 0)

            keep_tbl = max(dining_tables, key=_table_score)
            drop_ids = {t.id for t in dining_tables if t.id != keep_tbl.id}
            dropped_chair_ids: set[str] = set()
            keep_chairs = [
                p for p in work
                if p.anchor.mode == "relative_to"
                and p.anchor.target_id == keep_tbl.id
                and _placement_subtype(p) in ("chair", "armchair")
            ]
            for did in drop_ids:
                dup_chairs = [
                    p for p in work
                    if p.anchor.mode == "relative_to"
                    and p.anchor.target_id == did
                    and _placement_subtype(p) in ("chair", "armchair")
                ]
                if len(keep_chairs) >= 2 and dup_chairs:
                    dup_chair_set = {c.id for c in dup_chairs}
                    for z in zones:
                        if z.chair_id in dup_chair_set and z.surface_id in (did, keep_tbl.id, None):
                            z.chair_id = keep_chairs[0].id
                    dropped_chair_ids.update(dup_chair_set)
                    fixes.append(f"Dropped {len(dup_chairs)} redundant chair(s) from consolidated table '{did}'.")
                _repoint(did, keep_tbl.id)
                fixes.append(f"Consolidated duplicate dining table '{did}' into '{keep_tbl.id}'.")
            work = [p for p in work if p.id not in drop_ids and p.id not in dropped_chair_ids]

    # Rule A: deduplicate proxy (asset_id is None) + GLB (asset_id is not None) shadow pairs
    singleton_subtypes = {"dining_table", "side_table", "coffee_table", "credenza", "sofa", "standing_lamp", "mirror", "speakerphone"}
    subtypes = {p.id: _placement_subtype(p) for p in work}
    dropped: set[str] = set()
    for pa in work:
        if pa.id in dropped or pa.asset_id is not None:
            continue
        sub = subtypes[pa.id]
        if not sub:
            continue
        stem_a = _base_stem(pa.id)
        for pb in work:
            if pb.id == pa.id or pb.id in dropped or pb.asset_id is None:
                continue
            if (pa.anchor.mode == "on_surface") != (pb.anchor.mode == "on_surface"):
                continue
            if subtypes[pb.id] != sub:
                # Also match candelabra vs candlestick
                if not ({sub, subtypes[pb.id]} == {"candlestick"}):
                    continue
            matched = False
            if stem_a and stem_a == _base_stem(pb.id):
                matched = True
            elif pa.anchor.mode == "wall" and pb.anchor.mode == "wall" and pa.anchor.wall == pb.anchor.wall:
                if sub in singleton_subtypes or abs(pa.anchor.offset_along_m - pb.anchor.offset_along_m) <= 0.65:
                    matched = True
            elif pa.anchor.mode == "on_surface" and pb.anchor.mode == "on_surface" and pa.anchor.parent_id == pb.anchor.parent_id:
                matched = True
            elif sub in singleton_subtypes:
                if sub in ("standing_lamp", "mirror", "sofa", "credenza", "speakerphone") or (
                    sub == "dining_table" and not allow_multi_table
                ):
                    matched = True
                elif math.hypot(pa.anchor.x_m - pb.anchor.x_m, pa.anchor.y_m - pb.anchor.y_m) <= (
                    0.85 if (sub == "dining_table" and allow_multi_table) else 2.5
                ) or (
                    "hearth" in f"{pa.id} {pa.label}".lower() and "hearth" in f"{pb.id} {pb.label}".lower()
                ):
                    matched = True
            elif pa.anchor.mode == "floor" and pb.anchor.mode == "floor":
                if math.hypot(pa.anchor.x_m - pb.anchor.x_m, pa.anchor.y_m - pb.anchor.y_m) <= 0.85:
                    matched = True

            if matched:
                _repoint(pa.id, pb.id)
                dropped.add(pa.id)
                fixes.append(f"Deduplicated proxy placement '{pa.id}' in favor of catalog asset '{pb.id}' ({pb.asset_id}).")
                break

    if dropped:
        work = [p for p in work if p.id not in dropped]
    return work, fixes


def _resolve_surface_overlaps(
    placements: list[SolvedPlacement],
    entity_lookup: dict[str, dict[str, Any]],
) -> list[str]:
    """Separates multiple on_surface props on the same parent surface inside usable top bounds."""
    by_parent: dict[str, list[SolvedPlacement]] = {}
    for sp in placements:
        if sp.surface_parent_id and sp.surface_parent_id in entity_lookup and sp.id in entity_lookup:
            by_parent.setdefault(sp.surface_parent_id, []).append(sp)

    fixes: list[str] = []
    edge = 0.04
    gap = 0.03

    for parent_id, children in by_parent.items():
        if len(children) < 2:
            continue
        parent = entity_lookup[parent_id]
        pw, pd = float(parent["ox"]), float(parent["od"])
        items: list[dict[str, Any]] = []
        for idx, sp in enumerate(children):
            ow, od = _oriented_xy_footprint(sp.dims_m[0], sp.dims_m[1], sp.compass_deg)
            hx = min(max(0.02, ow * 0.5), max(0.03, pw * 0.28))
            hy = min(max(0.02, od * 0.5), max(0.03, pd * 0.28))
            max_dx = max(0.0, pw * 0.5 - edge - hx)
            max_dy = max(0.0, pd * 0.5 - edge - hy)
            off = sp.surface_offset_xy or [0.0, 0.0]
            items.append(
                {
                    "idx": idx,
                    "sp": sp,
                    "dx": max(-max_dx, min(max_dx, float(off[0]))),
                    "dy": max(-max_dy, min(max_dy, float(off[1]))),
                    "init_dx": float(off[0]),
                    "init_dy": float(off[1]),
                    "hx": hx,
                    "hy": hy,
                    "max_dx": max_dx,
                    "max_dy": max_dy,
                }
            )

        def _has_overlaps() -> bool:
            for i in range(len(items)):
                a = items[i]
                for j in range(i + 1, len(items)):
                    b = items[j]
                    if (a["hx"] + b["hx"] + gap - abs(a["dx"] - b["dx"])) > 0.005 and (
                        a["hy"] + b["hy"] + gap - abs(a["dy"] - b["dy"])
                    ) > 0.005:
                        return True
            return False

        if not _has_overlaps():
            continue

        # Phase A: iterative 2D pairwise repulsion inside parent surface bounds
        for _it in range(16):
            moved_any = False
            for i in range(len(items)):
                a = items[i]
                for j in range(i + 1, len(items)):
                    b = items[j]
                    ov_x = (a["hx"] + b["hx"] + gap) - abs(a["dx"] - b["dx"])
                    ov_y = (a["hy"] + b["hy"] + gap) - abs(a["dy"] - b["dy"])
                    if ov_x <= 0.005 or ov_y <= 0.005:
                        continue
                    diff_x = a["dx"] - b["dx"]
                    diff_y = a["dy"] - b["dy"]
                    if abs(diff_x) < 1e-4 and abs(diff_y) < 1e-4:
                        sx = 1.0 if ((i + j) % 2 == 0) else -1.0
                        sy = 1.0 if (i % 2 == 0) else -1.0
                    else:
                        sx = 1.0 if diff_x >= 0.0 else -1.0
                        sy = 1.0 if diff_y >= 0.0 else -1.0

                    axes = (
                        [(sx * ov_x * 0.55, 0.0), (0.0, sy * ov_y * 0.55)]
                        if ov_x <= ov_y
                        else [(0.0, sy * ov_y * 0.55), (sx * ov_x * 0.55, 0.0)]
                    )
                    for step_x, step_y in axes:
                        nax = max(-a["max_dx"], min(a["max_dx"], a["dx"] + step_x))
                        nay = max(-a["max_dy"], min(a["max_dy"], a["dy"] + step_y))
                        nbx = max(-b["max_dx"], min(b["max_dx"], b["dx"] - step_x))
                        nby = max(-b["max_dy"], min(b["max_dy"], b["dy"] - step_y))
                        new_ov_x = (a["hx"] + b["hx"] + gap) - abs(nax - nbx)
                        new_ov_y = (a["hy"] + b["hy"] + gap) - abs(nay - nby)
                        if min(new_ov_x, new_ov_y) < min(ov_x, ov_y) - 1e-4:
                            a["dx"], a["dy"] = nax, nay
                            b["dx"], b["dy"] = nbx, nby
                            moved_any = True
                            break
            if not moved_any:
                break

        # Phase B: deterministic grid fallback if surface is still congested
        if _has_overlaps():
            n = len(items)
            usable_w = max(0.20, pw - 2.0 * edge)
            usable_d = max(0.20, pd - 2.0 * edge)
            ratio = usable_w / max(0.05, usable_d)
            cols = max(1, int(math.ceil(math.sqrt(n * ratio))))
            rows = max(1, int(math.ceil(n / float(cols))))
            while cols * rows < n:
                if pw >= pd:
                    cols += 1
                else:
                    rows += 1
            slots: list[tuple[float, float]] = []
            max_hx = max(it["hx"] for it in items)
            max_hy = max(it["hy"] for it in items)
            span_x = max(0.0, pw * 0.5 - edge - min(max_hx, usable_w * 0.25))
            span_y = max(0.0, pd * 0.5 - edge - min(max_hy, usable_d * 0.25))
            for r in range(rows):
                gy = 0.0 if rows == 1 else (-span_y + 2.0 * span_y * (r / float(rows - 1)))
                for c in range(cols):
                    gx = 0.0 if cols == 1 else (-span_x + 2.0 * span_x * (c / float(cols - 1)))
                    slots.append((gx, gy))

            used_slots: set[int] = set()
            for it in sorted(items, key=lambda x: (-max(x["hx"], x["hy"]), x["idx"])):
                best_si = min(
                    (si for si in range(len(slots)) if si not in used_slots),
                    key=lambda si: (slots[si][0] - it["init_dx"]) ** 2 + (slots[si][1] - it["init_dy"]) ** 2,
                )
                used_slots.add(best_si)
                gx, gy = slots[best_si]
                it["dx"] = max(-it["max_dx"], min(it["max_dx"], gx))
                it["dy"] = max(-it["max_dy"], min(it["max_dy"], gy))

        for it in items:
            sp = it["sp"]
            ndx = round(it["dx"], 3)
            ndy = round(it["dy"], 3)
            sp.surface_offset_xy = [ndx, ndy]
            sp.location_xyz[0] = round(parent["x"] + ndx, 3)
            sp.location_xyz[1] = round(parent["y"] + ndy, 3)
            entity_lookup[sp.id]["x"] = sp.location_xyz[0]
            entity_lookup[sp.id]["y"] = sp.location_xyz[1]
        fixes.append(f"Packed {len(items)} surface prop(s) cleanly on '{parent_id}'.")

    return fixes


def _enforce_seating_ergonomics(
    placements: list[SolvedPlacement],
    placements_by_id: dict[str, PlacementSpec],
    entity_lookup: dict[str, dict[str, Any]],
    solved_arch: list[SolvedArchModule],
    door_keepouts: list[tuple[float, float, float, float]],
    room_w: float,
    room_d: float,
    solved_alcoves: list[SolvedAlcove],
    *,
    window_intervals_by_wall: dict[str, list[tuple[float, float]]] | None = None,
) -> list[str]:
    """Enforces focal-point / conversational facing, L/U spacing, bedroom priors, and table-facing."""
    fixes: list[str] = []
    lounge_kw = ("sofa", "couch", "settee", "loveseat", "armchair", "club chair", "wingback", "lounge chair")
    lounge_seats: list[SolvedPlacement] = []
    coffee_tables: list[tuple[float, float]] = []
    tv_focals: list[tuple[float, float]] = []
    beds: list[SolvedPlacement] = []
    nightstands: list[SolvedPlacement] = []
    fireplaces: list[tuple[float, float]] = [
        (mod.location_xyz[0], mod.location_xyz[1]) for mod in solved_arch if mod.kind == "fireplace"
    ]

    for sp in placements:
        if sp.role != "furniture" or sp.surface_parent_id is not None or sp.id not in entity_lookup:
            continue
        blob = f"{sp.id} {sp.label} {sp.asset_id or ''}".lower()
        if any(k in blob for k in lounge_kw):
            lounge_seats.append(sp)
        elif "coffee table" in blob or "coffee_table" in blob:
            coffee_tables.append((sp.location_xyz[0], sp.location_xyz[1]))
        elif any(k in blob for k in ("nightstand", "bedside")):
            nightstands.append(sp)
        elif re.search(r"\b(bed|double_bed|single_bed|mattress)\b", blob.replace(".", " ").replace("_", " ")):
            beds.append(sp)
        elif re.search(r"\b(tv|television|tv_stand)\b", blob.replace(".", " ").replace("_", " ")):
            tv_focals.append((sp.location_xyz[0], sp.location_xyz[1]))

    focal_points: list[tuple[float, float]] = list(fireplaces) + list(coffee_tables) + list(tv_focals) + [(0.0, 0.0)]
    needs_overlap_pass = False

    def _set_compass(sp: SolvedPlacement, new_compass: float, reason: str) -> None:
        nonlocal needs_overlap_pass
        old_compass = sp.compass_deg
        diff = abs(((new_compass - old_compass + 180.0) % 360.0) - 180.0)
        if diff < 5.0:
            return
        if abs(diff - 90.0) < 15.0:
            needs_overlap_pass = True
        sp.compass_deg = round(new_compass % 360.0, 2)
        sp.yaw_deg = round(compass_to_blender_yaw(sp.compass_deg, sp.front_axis), 2)
        ent = entity_lookup[sp.id]
        ent["compass_deg"] = sp.compass_deg
        ow, od = _oriented_xy_footprint(ent["w"], ent["d"], sp.compass_deg)
        ent["ox"], ent["od"] = ow, od
        fixes.append(reason)

    # Rule 0: Bedroom priors — keep bed clear of windows; flank headboard with nightstands
    win_ivs_map = window_intervals_by_wall or {w: [] for w in VALID_WALLS}
    for bed in beds:
        ent = entity_lookup[bed.id]
        bx, by = ent["x"], ent["y"]
        wall_dist = {
            "north": abs((room_d * 0.5) - (by + ent["od"] * 0.5)),
            "south": abs((-room_d * 0.5) - (by - ent["od"] * 0.5)),
            "east": abs((room_w * 0.5) - (bx + ent["ox"] * 0.5)),
            "west": abs((-room_w * 0.5) - (bx - ent["ox"] * 0.5)),
        }
        near_wall = min(wall_dist, key=lambda wk: wall_dist[wk])
        if wall_dist[near_wall] <= 0.45 and win_ivs_map.get(near_wall):
            b_off = bx if near_wall in ("north", "south") else by
            b_half = (ent["ox"] if near_wall in ("north", "south") else ent["od"]) * 0.5
            overlaps_win = any((b_off - b_half) < wb and (b_off + b_half) > wa for wa, wb in win_ivs_map[near_wall])
            if overlaps_win:
                # Pick wall with fewest window intervals (preferring longest span)
                target_wall = min(
                    VALID_WALLS,
                    key=lambda wk: (len(win_ivs_map.get(wk, [])), -(room_w if wk in ("north", "south") else room_d)),
                )
                t_compass = WALL_INWARD_COMPASS[target_wall]
                now_ox, now_od = _oriented_xy_footprint(ent["w"], ent["d"], t_compass)
                inward_d = (now_od * 0.5 if target_wall in ("north", "south") else now_ox * 0.5) + 0.04
                nx, ny = _wall_to_world_xy(target_wall, 0.0, inward_d, room_w, room_d)
                nx, ny, _ = _clamp_box_to_interior(nx, ny, now_ox * 0.5, now_od * 0.5, room_w, room_d, solved_alcoves)
                nx, ny, _ = _nudge_out_of_boxes(nx, ny, now_ox * 0.5, now_od * 0.5, door_keepouts, room_w, room_d, solved_alcoves)
                ent["x"], ent["y"] = nx, ny
                bed.location_xyz[0], bed.location_xyz[1] = round(nx, 3), round(ny, 3)
                _set_compass(bed, t_compass, f"Moved bed '{bed.id}' off window wall to {target_wall} wall.")
                needs_overlap_pass = True

    if beds and nightstands:
        primary_bed = beds[0]
        b_ent = entity_lookup[primary_bed.id]
        bfx, bfy = compass_to_vec(primary_bed.compass_deg)
        brx, bry = bfy, -bfx
        bed_lat_half = (b_ent["ox"] if abs(brx) >= abs(bry) else b_ent["od"]) * 0.5
        bed_fwd_half = (b_ent["od"] if abs(bfy) >= abs(bfx) else b_ent["ox"]) * 0.5
        for idx, ns in enumerate(nightstands[:2]):
            ns_ent = entity_lookup[ns.id]
            ns_lat_half = (ns_ent["ox"] if abs(brx) >= abs(bry) else ns_ent["od"]) * 0.5
            ns_fwd_half = (ns_ent["od"] if abs(bfy) >= abs(bfx) else ns_ent["ox"]) * 0.5
            sign = -1.0 if idx == 0 else 1.0
            lat_d = sign * (bed_lat_half + ns_lat_half + 0.12)
            head_shift = -(bed_fwd_half - ns_fwd_half)
            tx = b_ent["x"] + brx * lat_d + bfx * head_shift
            ty = b_ent["y"] + bry * lat_d + bfy * head_shift
            tx, ty, _ = _clamp_box_to_interior(tx, ty, ns_ent["ox"] * 0.5, ns_ent["od"] * 0.5, room_w, room_d, solved_alcoves)
            tx, ty, _ = _nudge_out_of_boxes(tx, ty, ns_ent["ox"] * 0.5, ns_ent["od"] * 0.5, door_keepouts, room_w, room_d, solved_alcoves)
            if math.hypot(tx - ns_ent["x"], ty - ns_ent["y"]) > 0.12:
                ns_ent["x"], ns_ent["y"] = tx, ty
                ns.location_xyz[0], ns.location_xyz[1] = round(tx, 3), round(ty, 3)
                _set_compass(ns, primary_bed.compass_deg, f"Aligned nightstand '{ns.id}' beside bed '{primary_bed.id}'.")
                needs_overlap_pass = True

    # Rule A: Anti-back-to-back lounge pairs within 1.8m
    for i in range(len(lounge_seats)):
        a = lounge_seats[i]
        ax, ay = entity_lookup[a.id]["x"], entity_lookup[a.id]["y"]
        for j in range(i + 1, len(lounge_seats)):
            b = lounge_seats[j]
            bx, by = entity_lookup[b.id]["x"], entity_lookup[b.id]["y"]
            dist = math.hypot(bx - ax, by - ay)
            if dist > 1.8 or dist < 1e-3:
                continue
            fax, fay = compass_to_vec(a.compass_deg)
            fbx, fby = compass_to_vec(b.compass_deg)
            if (fax * fbx + fay * fby) < -0.5:
                abx, aby = (bx - ax) / dist, (by - ay) / dist
                if (abx * fax + aby * fay) < -0.2:
                    for seat in (a, b):
                        sx, sy = entity_lookup[seat.id]["x"], entity_lookup[seat.id]["y"]
                        sfx, sfy = compass_to_vec(seat.compass_deg)
                        near_foc = [fp for fp in focal_points[:-1] if math.hypot(fp[0] - sx, fp[1] - sy) <= 4.0]
                        tgt_pt = min(near_foc, key=lambda fp: math.hypot(fp[0] - sx, fp[1] - sy)) if near_foc else (0.0, 0.0)
                        dx, dy = tgt_pt[0] - sx, tgt_pt[1] - sy
                        d_norm = math.hypot(dx, dy)
                        if d_norm > 0.2 and (dx * sfx + dy * sfy) / d_norm < 0.2:
                            new_c = snap_cardinal_compass(vec_to_compass(dx, dy))
                            _set_compass(seat, new_c, f"Re-oriented back-to-back seat '{seat.id}' toward focal point.")

    # Rule B: Lounge seating near a fireplace or TV/media should face focal axis unless facing a coffee table
    hearth_media = list(fireplaces) + list(tv_focals)
    if hearth_media:
        for seat in lounge_seats:
            sx, sy = entity_lookup[seat.id]["x"], entity_lookup[seat.id]["y"]
            sfx, sfy = compass_to_vec(seat.compass_deg)
            fp_x, fp_y = min(hearth_media, key=lambda fp: math.hypot(fp[0] - sx, fp[1] - sy))
            fp_dist = math.hypot(fp_x - sx, fp_y - sy)
            if 0.2 < fp_dist <= 3.8:
                dot_fp = ((fp_x - sx) * sfx + (fp_y - sy) * sfy) / fp_dist
                if dot_fp < -0.3:
                    faces_coffee = any(
                        0.2 < math.hypot(ct[0] - sx, ct[1] - sy) <= 1.8
                        and ((ct[0] - sx) * sfx + (ct[1] - sy) * sfy) / math.hypot(ct[0] - sx, ct[1] - sy) > 0.5
                        for ct in coffee_tables
                    )
                    if not faces_coffee:
                        new_c = snap_cardinal_compass(vec_to_compass(fp_x - sx, fp_y - sy))
                        _set_compass(seat, new_c, f"Turned seat '{seat.id}' toward hearth/media focal point.")

    # Rule B2: Conservative L/U hearth/media grouping — keep chairs off direct sofa-to-focal sightline
    if hearth_media and len(lounge_seats) >= 2:
        sofas = [
            s for s in lounge_seats
            if any(k in f"{s.id} {s.label}".lower() for k in ("sofa", "couch", "settee", "loveseat"))
            or max(entity_lookup[s.id]["ox"], entity_lookup[s.id]["od"]) >= 1.35
        ]
        chairs = [s for s in lounge_seats if s not in sofas]
        for sofa in sofas:
            sx, sy = entity_lookup[sofa.id]["x"], entity_lookup[sofa.id]["y"]
            fx, fy = min(hearth_media, key=lambda fp: math.hypot(fp[0] - sx, fp[1] - sy))
            df = math.hypot(fx - sx, fy - sy)
            if df < 0.8 or df > 4.0:
                continue
            ux, uy = (fx - sx) / df, (fy - sy) / df
            vx, vy = -uy, ux
            for ch in chairs:
                c_ent = entity_lookup[ch.id]
                cx, cy = c_ent["x"], c_ent["y"]
                proj = (cx - sx) * ux + (cy - sy) * uy
                lat = (cx - sx) * vx + (cy - sy) * vy
                if 0.25 < proj < (df - 0.15) and abs(lat) < 0.78:
                    lat_span = max(entity_lookup[sofa.id]["ox"], entity_lookup[sofa.id]["od"]) * 0.5 + max(c_ent["ox"], c_ent["od"]) * 0.5 + 0.30
                    sign = 1.0 if (lat >= 0.0) else -1.0
                    # Try clearer lateral side first
                    best_pt: tuple[float, float] | None = None
                    for s_try in (sign, -sign):
                        cand_x = sx + ux * (df * 0.55) + vx * (s_try * lat_span)
                        cand_y = sy + uy * (df * 0.55) + vy * (s_try * lat_span)
                        cand_x, cand_y, _ = _clamp_box_to_interior(cand_x, cand_y, c_ent["ox"] * 0.5, c_ent["od"] * 0.5, room_w, room_d, solved_alcoves, margin=0.18)
                        cand_x, cand_y, _ = _nudge_out_of_boxes(cand_x, cand_y, c_ent["ox"] * 0.5, c_ent["od"] * 0.5, door_keepouts, room_w, room_d, solved_alcoves)
                        new_lat = abs((cand_x - sx) * vx + (cand_y - sy) * vy)
                        if new_lat >= 0.85:
                            best_pt = (cand_x, cand_y)
                            break
                    if best_pt is not None:
                        c_ent["x"], c_ent["y"] = best_pt
                        ch.location_xyz[0], ch.location_xyz[1] = round(best_pt[0], 3), round(best_pt[1], 3)
                        mid_x, mid_y = (sx + fx) * 0.5, (sy + fy) * 0.5
                        inward_c = snap_cardinal_compass(vec_to_compass(mid_x - best_pt[0], mid_y - best_pt[1]))
                        _set_compass(ch, inward_c, f"Repositioned '{ch.id}' into L/U focal grouping clear of '{sofa.id}' axis.")
                        needs_overlap_pass = True

    # Rule C: Dining/task chairs anchored relative_to a table/desk keep facing their table after overlap separation
    for sp in placements:
        spec_p = placements_by_id.get(sp.id)
        if spec_p is None or spec_p.anchor.mode != "relative_to":
            continue
        blob = f"{sp.id} {sp.label}".lower()
        if not any(k in blob for k in ("chair", "stool", "bench", "armchair")):
            continue
        tgt_id = spec_p.anchor.target_id
        tgt_ent = entity_lookup.get(tgt_id)
        if tgt_ent is None or tgt_ent.get("id_hint") != "table":
            continue
        sx, sy = entity_lookup[sp.id]["x"], entity_lookup[sp.id]["y"]
        dx, dy = tgt_ent["x"] - sx, tgt_ent["y"] - sy
        dist = math.hypot(dx, dy)
        if dist > 0.15:
            sfx, sfy = compass_to_vec(sp.compass_deg)
            if (dx * sfx + dy * sfy) / dist < 0.3:
                new_c = snap_cardinal_compass(vec_to_compass(dx, dy))
                _set_compass(sp, new_c, f"Re-aimed chair '{sp.id}' toward table '{tgt_id}'.")

    if needs_overlap_pass:
        fixes.extend(
            _resolve_floor_overlaps(
                placements,
                entity_lookup,
                door_keepouts,
                room_w,
                room_d,
                solved_alcoves,
                max_iters=6,
            )
        )
    return fixes


def _synthesize_area_rugs(
    placements: list[SolvedPlacement],
    entity_lookup: dict[str, dict[str, Any]],
    door_keepouts: list[tuple[float, float, float, float]],
    room_w: float,
    room_d: float,
    palette: dict[str, Any],
) -> list[dict[str, Any]]:
    """Synthesizes muted area rugs beneath lounge and dining clusters when not explicitly placed."""
    if any(any(k in f"{sp.id} {sp.label}".lower() for k in ("rug", "carpet")) for sp in placements):
        return []

    lounge_kw = ("sofa", "couch", "settee", "loveseat", "armchair", "club chair", "wingback", "lounge chair", "coffee table", "coffee_table")
    lounge_ents: list[dict[str, Any]] = []
    dining_table: dict[str, Any] | None = None
    dining_chairs: list[dict[str, Any]] = []

    for sp in placements:
        if sp.role != "furniture" or sp.surface_parent_id is not None or sp.id not in entity_lookup:
            continue
        blob = f"{sp.id} {sp.label}".lower()
        ent = entity_lookup[sp.id]
        if any(k in blob for k in lounge_kw):
            lounge_ents.append(ent)
        elif any(k in blob for k in ("dining table", "supper table", "banquet table", "dining_table")):
            dining_table = ent
        elif "chair" in blob and "office" not in blob:
            dining_chairs.append(ent)

    def _fit_rug(ents: list[dict[str, Any]], pad: float, min_size: tuple[float, float], max_size: tuple[float, float]) -> tuple[float, float, float, float] | None:
        if not ents:
            return None
        x0 = min(e["x"] - e["ox"] * 0.5 for e in ents) - pad
        x1 = max(e["x"] + e["ox"] * 0.5 for e in ents) + pad
        y0 = min(e["y"] - e["od"] * 0.5 for e in ents) - pad
        y1 = max(e["y"] + e["od"] * 0.5 for e in ents) + pad
        # Enforce max footprint around centroid
        cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
        w = max(min_size[0], min(max_size[0], x1 - x0))
        d = max(min_size[1], min(max_size[1], y1 - y0))
        x0, x1 = max(-room_w * 0.5 + 0.25, cx - w * 0.5), min(room_w * 0.5 - 0.25, cx + w * 0.5)
        y0, y1 = max(-room_d * 0.5 + 0.25, cy - d * 0.5), min(room_d * 0.5 - 0.25, cy + d * 0.5)
        for kx0, kx1, ky0, ky1 in door_keepouts:
            if x0 < kx1 + 0.08 and x1 > kx0 - 0.08 and y0 < ky1 + 0.08 and y1 > ky0 - 0.08:
                # Trim shallowest side clear of door keepout
                trims = [
                    (max(0.0, x1 - (kx0 - 0.08)), "right", kx0 - 0.08),
                    (max(0.0, (kx1 + 0.08) - x0), "left", kx1 + 0.08),
                    (max(0.0, y1 - (ky0 - 0.08)), "top", ky0 - 0.08),
                    (max(0.0, (ky1 + 0.08) - y0), "bottom", ky1 + 0.08),
                ]
                _amt, side, val = min(trims, key=lambda t: t[0])
                if side == "right":
                    x1 = min(x1, val)
                elif side == "left":
                    x0 = max(x0, val)
                elif side == "top":
                    y1 = min(y1, val)
                else:
                    y0 = max(y0, val)
        if (x1 - x0) < 1.1 or (y1 - y0) < 0.9:
            return None
        return (x0, x1, y0, y1)

    rugs: list[dict[str, Any]] = []
    wall_rgb = palette.get("wall_rgb") or [0.68, 0.66, 0.62]
    floor_rgb = palette.get("floor_rgb") or [0.24, 0.20, 0.17]
    # Soft muted wool tone between wall and floor
    lounge_rgb = [round(max(0.12, min(0.78, wall_rgb[i] * 0.55 + floor_rgb[i] * 0.45)), 3) for i in range(3)]
    dining_rgb = [round(max(0.10, min(0.72, lounge_rgb[i] * 0.88)), 3) for i in range(3)]

    lounge_rect: tuple[float, float, float, float] | None = None
    if len(lounge_ents) >= 2:
        lounge_rect = _fit_rug(lounge_ents, 0.35, (1.8, 1.4), (4.2, 3.4))
        if lounge_rect is not None:
            rx0, rx1, ry0, ry1 = lounge_rect
            rugs.append(
                {
                    "id": "rug_lounge",
                    "center_xy": [round((rx0 + rx1) * 0.5, 3), round((ry0 + ry1) * 0.5, 3)],
                    "dims_m": [round(rx1 - rx0, 3), round(ry1 - ry0, 3)],
                    "rgb": lounge_rgb,
                }
            )

    if dining_table is not None:
        near_chairs = [
            ch for ch in dining_chairs
            if math.hypot(ch["x"] - dining_table["x"], ch["y"] - dining_table["y"]) <= max(dining_table["ox"], dining_table["od"]) + 0.9
        ]
        d_rect = _fit_rug([dining_table] + near_chairs, 0.30, (1.6, 1.3), (3.8, 3.2))
        if d_rect is not None:
            dx0, dx1, dy0, dy1 = d_rect
            if lounge_rect is not None:
                lx0, lx1, ly0, ly1 = lounge_rect
                ix = max(0.0, min(dx1, lx1) - max(dx0, lx0))
                iy = max(0.0, min(dy1, ly1) - max(dy0, ly0))
                inter_area = ix * iy
                smaller_area = min((dx1 - dx0) * (dy1 - dy0), (lx1 - lx0) * (ly1 - ly0))
                if smaller_area > 0.0 and (inter_area / smaller_area) > 0.35:
                    d_rect = None
                elif dx0 < lx1 + 0.12 and dx1 > lx0 - 0.12 and dy0 < ly1 + 0.12 and dy1 > ly0 - 0.12:
                    # Trim dining rug along shallowest axis so two rugs never Z-fight
                    trims = [
                        (max(0.0, dx1 - (lx0 - 0.12)), "right", lx0 - 0.12),
                        (max(0.0, (lx1 + 0.12) - dx0), "left", lx1 + 0.12),
                        (max(0.0, dy1 - (ly0 - 0.12)), "top", ly0 - 0.12),
                        (max(0.0, (ly1 + 0.12) - dy0), "bottom", ly1 + 0.12),
                    ]
                    _amt, side, val = min(trims, key=lambda t: t[0])
                    if side == "right":
                        dx1 = min(dx1, val)
                    elif side == "left":
                        dx0 = max(dx0, val)
                    elif side == "top":
                        dy1 = min(dy1, val)
                    else:
                        dy0 = max(dy0, val)
                    d_rect = (dx0, dx1, dy0, dy1) if ((dx1 - dx0) >= 1.1 and (dy1 - dy0) >= 0.9) else None
            if d_rect is not None:
                rx0, rx1, ry0, ry1 = d_rect
                rugs.append(
                    {
                        "id": "rug_dining",
                        "center_xy": [round((rx0 + rx1) * 0.5, 3), round((ry0 + ry1) * 0.5, 3)],
                        "dims_m": [round(rx1 - rx0, 3), round(ry1 - ry0, 3)],
                        "rgb": dining_rgb,
                    }
                )
    return rugs


def _check_and_repair_walkability(
    solved_openings: list[SolvedOpening],
    solved_zones: list[SolvedActionZone],
    solved_placements: list[SolvedPlacement],
    entity_lookup: dict[str, dict[str, Any]],
    solved_arch: list[SolvedArchModule],
    door_keepouts: list[tuple[float, float, float, float]],
    room_w: float,
    room_d: float,
    solved_alcoves: list[SolvedAlcove],
) -> tuple[list[str], list[str]]:
    """Checks 2D walking paths (0.15m grid BFS) from doors to every action zone; attempts 1 nudge repair."""
    doors = [op for op in solved_openings if op.kind in ("door", "archway")]
    if not doors or not solved_zones:
        return [], []

    cell = 0.15
    pad = 0.25
    bound_chairs = {z.chair_object for z in solved_zones if z.chair_object}

    min_x, max_x = -room_w * 0.5, room_w * 0.5
    min_y, max_y = -room_d * 0.5, room_d * 0.5
    for alc in solved_alcoves:
        ax0, ax1, ay0, ay1 = alc.bounds_xy
        min_x, max_x = min(min_x, ax0), max(max_x, ax1)
        min_y, max_y = min(min_y, ay0), max(max_y, ay1)

    nx_cells = max(4, int(math.ceil((max_x - min_x) / cell)))
    ny_cells = max(4, int(math.ceil((max_y - min_y) / cell)))

    def _in_interior(wx: float, wy: float) -> bool:
        m = 0.12
        if (-room_w * 0.5 + m) <= wx <= (room_w * 0.5 - m) and (-room_d * 0.5 + m) <= wy <= (room_d * 0.5 - m):
            return True
        for alc in solved_alcoves:
            ax0, ax1, ay0, ay1 = alc.bounds_xy
            wall = str(getattr(alc, "wall", "") or "").lower()
            part_mode = str(getattr(alc, "partition_mode", "open") or "open").lower()
            door_w = float(getattr(alc, "door_width_m", 1.0) or 1.0)
            off = float(getattr(alc, "offset_along_m", 0.0) or 0.0)
            x0, x1 = ax0 + m * 0.5, ax1 - m * 0.5
            y0, y1 = ay0 + m * 0.5, ay1 - m * 0.5
            seam_bridge = 0.20
            in_seam = False
            along_coord = 0.0
            if wall == "east":
                x0 = ax0 - seam_bridge
                in_seam = abs(wx - ax0) <= 0.22
                along_coord = wy
            elif wall == "west":
                x1 = ax1 + seam_bridge
                in_seam = abs(wx - ax1) <= 0.22
                along_coord = wy
            elif wall == "north":
                y0 = ay0 - seam_bridge
                in_seam = abs(wy - ay0) <= 0.22
                along_coord = wx
            elif wall == "south":
                y1 = ay1 + seam_bridge
                in_seam = abs(wy - ay1) <= 0.22
                along_coord = wx
            if x0 <= wx <= x1 and y0 <= wy <= y1:
                if part_mode == "doorway" and in_seam:
                    if abs(along_coord - off) > max(0.20, door_w * 0.5 - 0.08):
                        continue
                return True
        return False

    def _build_obstacles() -> list[tuple[str, bool, float, float, float, float]]:
        obs: list[tuple[str, bool, float, float, float, float]] = []
        for mod in solved_arch:
            if mod.kind in ("wainscoting", "overhead_bins", "platform_stage"):
                continue
            ent = entity_lookup.get(mod.id)
            if ent:
                obs.append((mod.id, False, ent["x"] - ent["ox"] * 0.5 - pad, ent["x"] + ent["ox"] * 0.5 + pad, ent["y"] - ent["od"] * 0.5 - pad, ent["y"] + ent["od"] * 0.5 + pad))
        for sp in solved_placements:
            if sp.role != "furniture" or sp.surface_parent_id is not None or sp.id not in entity_lookup:
                continue
            if sp.id in bound_chairs:
                continue
            if _is_flat_rug_placement(sp):
                continue
            ent = entity_lookup[sp.id]
            if ent.get("anchor_mode", "floor") == "ceiling":
                continue
            movable = ent.get("anchor_mode", "floor") != "wall"
            obs.append((sp.id, movable, ent["x"] - ent["ox"] * 0.5 - pad, ent["x"] + ent["ox"] * 0.5 + pad, ent["y"] - ent["od"] * 0.5 - pad, ent["y"] + ent["od"] * 0.5 + pad))
        return obs

    def _run_bfs(obstacles: list[tuple[str, bool, float, float, float, float]]) -> set[tuple[int, int]]:
        from collections import deque

        seeds: list[tuple[float, float]] = []
        for d in doors:
            sx = float(d.threshold_xyz[0]) + float(d.inward_normal[0]) * 0.45
            sy = float(d.threshold_xyz[1]) + float(d.inward_normal[1]) * 0.45
            seeds.append((sx, sy))

        def _is_walkable(ix: int, iy: int) -> bool:
            if ix < 0 or ix >= nx_cells or iy < 0 or iy >= ny_cells:
                return False
            wx = min_x + (ix + 0.5) * cell
            wy = min_y + (iy + 0.5) * cell
            # Allow small 0.35m clearance pocket at door threshold seeds
            for sx, sy in seeds:
                if math.hypot(wx - sx, wy - sy) <= 0.35 and _in_interior(wx, wy):
                    return True
            if not _in_interior(wx, wy):
                return False
            for _oid, _mov, x0, x1, y0, y1 in obstacles:
                if x0 <= wx <= x1 and y0 <= wy <= y1:
                    return False
            return True

        visited: set[tuple[int, int]] = set()
        q: deque[tuple[int, int]] = deque()
        for sx, sy in seeds:
            ix = max(0, min(nx_cells - 1, int((sx - min_x) / cell)))
            iy = max(0, min(ny_cells - 1, int((sy - min_y) / cell)))
            if (ix, iy) not in visited and _in_interior(min_x + (ix + 0.5) * cell, min_y + (iy + 0.5) * cell):
                visited.add((ix, iy))
                q.append((ix, iy))
        while q:
            cx, cy = q.popleft()
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = cx + dx, cy + dy
                if (nx, ny) not in visited and _is_walkable(nx, ny):
                    visited.add((nx, ny))
                    q.append((nx, ny))
        return visited

    def _unreachable(visited: set[tuple[int, int]]) -> list[SolvedActionZone]:
        if not visited:
            return list(solved_zones)
        missed: list[SolvedActionZone] = []
        for z in solved_zones:
            zx, zy = float(z.location_xyz[0]), float(z.location_xyz[1])
            reach_r = max(0.65, float(z.footprint_radius) + 0.25)
            ix0 = max(0, int((zx - reach_r - min_x) / cell))
            ix1 = min(nx_cells - 1, int((zx + reach_r - min_x) / cell))
            iy0 = max(0, int((zy - reach_r - min_y) / cell))
            iy1 = min(ny_cells - 1, int((zy + reach_r - min_y) / cell))
            ok = False
            for ix in range(ix0, ix1 + 1):
                wx = min_x + (ix + 0.5) * cell
                for iy in range(iy0, iy1 + 1):
                    if (ix, iy) in visited:
                        wy = min_y + (iy + 0.5) * cell
                        if math.hypot(wx - zx, wy - zy) <= reach_r:
                            ok = True
                            break
                if ok:
                    break
            if not ok:
                missed.append(z)
        return missed

    fixes: list[str] = []
    warnings: list[str] = []
    by_id = {sp.id: sp for sp in solved_placements}

    obstacles = _build_obstacles()
    visited = _run_bfs(obstacles)
    missed = _unreachable(visited)
    if missed:
        nudged_any = False
        for z in missed:
            zx, zy = float(z.location_xyz[0]), float(z.location_xyz[1])
            best_door = min(doors, key=lambda d: math.hypot(d.threshold_xyz[0] - zx, d.threshold_xyz[1] - zy))
            dx0 = float(best_door.threshold_xyz[0]) + float(best_door.inward_normal[0]) * 0.45
            dy0 = float(best_door.threshold_xyz[1]) + float(best_door.inward_normal[1]) * 0.45
            seg_len = max(0.2, math.hypot(zx - dx0, zy - dy0))
            perp_x, perp_y = -(zy - dy0) / seg_len, (zx - dx0) / seg_len
            # Find nearest movable obstacle blocking midpoint of door -> zone path
            mid_x, mid_y = (dx0 + zx) * 0.5, (dy0 + zy) * 0.5
            mov_cands = [o for o in obstacles if o[1]]
            if not mov_cands:
                continue
            blocker = min(mov_cands, key=lambda o: math.hypot(((o[2] + o[3]) * 0.5) - mid_x, ((o[4] + o[5]) * 0.5) - mid_y))
            sp = by_id.get(blocker[0])
            ent = entity_lookup.get(blocker[0])
            if sp is None or ent is None:
                continue
            orig_x, orig_y = ent["x"], ent["y"]
            for sign in (1.0, -1.0):
                cx, cy, _ = _clamp_box_to_interior(orig_x + sign * perp_x * 0.45, orig_y + sign * perp_y * 0.45, ent["ox"] * 0.5, ent["od"] * 0.5, room_w, room_d, solved_alcoves)
                cx, cy, _ = _nudge_out_of_boxes(cx, cy, ent["ox"] * 0.5, ent["od"] * 0.5, door_keepouts, room_w, room_d, solved_alcoves)
                ddx, ddy = cx - orig_x, cy - orig_y
                if math.hypot(ddx, ddy) > 0.10:
                    ent["x"], ent["y"] = cx, cy
                    sp.location_xyz[0] = round(cx, 3)
                    sp.location_xyz[1] = round(cy, 3)
                    for child in solved_placements:
                        if child.surface_parent_id == sp.id:
                            child.location_xyz[0] = round(child.location_xyz[0] + ddx, 3)
                            child.location_xyz[1] = round(child.location_xyz[1] + ddy, 3)
                            if child.id in entity_lookup:
                                entity_lookup[child.id]["x"] = child.location_xyz[0]
                                entity_lookup[child.id]["y"] = child.location_xyz[1]
                    fixes.append(f"Nudged '{sp.id}' by {math.hypot(ddx, ddy):.2f}m to clear walking path to '{z.id}'.")
                    nudged_any = True
                    break
        if nudged_any:
            visited = _run_bfs(_build_obstacles())
            missed = _unreachable(visited)

    for z in missed:
        warnings.append(
            f"WALKABILITY_WARNING: Action zone '{z.id}' has no clear walking path from door '{doors[0].id}'."
        )
    return fixes, warnings


def _normalize_lighting_states(raw_states: list[Any] | None, *, default_tod: str = "day") -> list[dict[str, Any]]:
    """Normalizes blueprint/spec lighting_states into setup_time_of_day_lighting() dicts."""
    defaults = {
        "day": (5600, "day"),
        "daylight": (5600, "day"),
        "afternoon": (5200, "day"),
        "morning": (5000, "day"),
        "dusk": (3600, "dusk"),
        "golden_hour": (3400, "dusk"),
        "dawn": (3800, "dusk"),
        "night": (4200, "night"),
        "blue_hour": (5200, "night"),
        "streetlight": (3000, "night"),
        "late_night": (3800, "night"),
    }
    tod_l = (default_tod or "day").strip().lower()
    if any(tok in tod_l for tok in ("night", "evening", "midnight", "blue_hour", "noir", "late")):
        fallback_ext, fallback_k = "night", 3800
    elif any(tok in tod_l for tok in ("dusk", "dawn", "sunset", "sunrise", "golden", "twilight")):
        fallback_ext, fallback_k = "dusk", 3600
    else:
        fallback_ext, fallback_k = "day", 5500

    def _infer_ext_and_k(key: str) -> tuple[int, str]:
        if key in defaults:
            return defaults[key]
        if any(tok in key for tok in ("day", "daylight", "morning", "noon", "afternoon", "sun", "sunny")):
            return (5500, "day")
        if any(tok in key for tok in ("dusk", "dawn", "sunset", "sunrise", "golden", "twilight")):
            return (3600, "dusk")
        if any(tok in key for tok in ("night", "moon", "midnight", "evening", "candle", "noir", "streetlight", "late")):
            return (2700 if "candle" in key else 3800, "night")
        return (fallback_k, fallback_ext)

    configs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw_states or []:
        if isinstance(item, dict):
            sid = str(item.get("id") or "").strip()
            if not sid or sid.lower() in seen:
                continue
            key = sid.lower()
            inferred_k, inferred_ext = _infer_ext_and_k(key)
            ext = str(item.get("exterior") or "").strip().lower()
            if ext not in ("day", "dusk", "night"):
                ext = inferred_ext
            kelvin = int(item.get("window_kelvin") or inferred_k)
            configs.append({"id": sid, "window_kelvin": kelvin, "exterior": ext})
            seen.add(key)
        elif isinstance(item, str) and item.strip():
            sid = item.strip()
            key = sid.lower()
            if key in seen:
                continue
            kelvin, ext = _infer_ext_and_k(key)
            configs.append({"id": sid, "window_kelvin": kelvin, "exterior": ext})
            seen.add(key)
    return configs


def _push_pair_apart(
    ax: float,
    ay: float,
    ahx: float,
    ahy: float,
    bx: float,
    by: float,
    bhx: float,
    bhy: float,
    wa: float,
    wb: float,
    min_gap: float,
    door_keepouts: list[tuple[float, float, float, float]],
    room_w: float,
    room_d: float,
    alcoves: list[SolvedAlcove],
) -> tuple[float, float, float, float, bool]:
    ov_x = (ahx + bhx + min_gap) - abs(ax - bx)
    ov_y = (ahy + bhy + min_gap) - abs(ay - by)
    if ov_x <= 0.01 or ov_y <= 0.01:
        return ax, ay, bx, by, False

    sx = 1.0 if ax >= bx else -1.0
    sy = 1.0 if ay >= by else -1.0
    candidates = (
        [(sx * (ov_x * 0.55), 0.0), (0.0, sy * (ov_y * 0.55))]
        if ov_x <= ov_y
        else [(0.0, sy * (ov_y * 0.55)), (sx * (ov_x * 0.55), 0.0)]
    )

    for dx, dy in candidates:
        nax, nay, _ = _clamp_box_to_interior(ax + dx * wa, ay + dy * wa, ahx, ahy, room_w, room_d, alcoves)
        nax, nay, _ = _nudge_out_of_boxes(nax, nay, ahx, ahy, door_keepouts, room_w, room_d, alcoves)
        nbx, nby, _ = _clamp_box_to_interior(bx - dx * wb, by - dy * wb, bhx, bhy, room_w, room_d, alcoves)
        nbx, nby, _ = _nudge_out_of_boxes(nbx, nby, bhx, bhy, door_keepouts, room_w, room_d, alcoves)
        # Accept if overlap strictly shrank
        new_ov_x = (ahx + bhx + min_gap) - abs(nax - nbx)
        new_ov_y = (ahy + bhy + min_gap) - abs(nay - nby)
        if min(new_ov_x, new_ov_y) < min(ov_x, ov_y) - 1e-3:
            return nax, nay, nbx, nby, True

    return ax, ay, bx, by, False


def _is_flat_rug_info(pid: str, label: str, height_m: float) -> bool:
    if float(height_m) > 0.08:
        return False
    blob = f"{pid} {label}".lower()
    if "area rug" in blob or "floor mat" in blob:
        return True
    return (
        re.search(
            r"(?:^|[^a-z0-9])(?:rug|carpet|floor_mat|doormat|bath_mat|runner)(?:$|[^a-z0-9])",
            blob,
        )
        is not None
    )


def _is_flat_rug_placement(p: SolvedPlacement) -> bool:
    return _is_flat_rug_info(p.id, p.label, float(p.dims_m[2]))


def _resolve_floor_overlaps(
    placements: list[SolvedPlacement],
    entity_lookup: dict[str, dict[str, Any]],
    door_keepouts: list[tuple[float, float, float, float]],
    room_w: float,
    room_d: float,
    alcoves: list[SolvedAlcove],
    *,
    static_obstacles: list[tuple[str, float, float, float, float]] | None = None,
    min_gap: float = 0.12,
    max_iters: int = 16,
) -> list[str]:
    """Iteratively separates floor furniture from each other and from static wall/arch obstacles."""
    fixes: list[str] = []
    by_id = {p.id: p for p in placements}
    floor_items = [
        p for p in placements
        if p.surface_parent_id is None
        and (p.id in entity_lookup)
        and entity_lookup[p.id].get("anchor_mode", "floor") not in ("wall", "ceiling")
        and not _is_flat_rug_placement(p)
        and (
            p.role == "furniture"
            or (p.role in ("practical_light", "hero_prop", "dynamic_prop") and max(p.dims_m) >= 0.30)
        )
    ]
    if not floor_items:
        return fixes

    obstacles = list(static_obstacles or [])
    deltas: dict[str, list[float]] = {p.id: [0.0, 0.0] for p in floor_items}
    separated_pairs: set[tuple[str, str]] = set()

    for _it in range(max_iters):
        moved_any = False
        # 1. Movable vs static obstacles (arch modules, wall-mode tables/credenzas, wall fixtures)
        for a in floor_items:
            ea = entity_lookup[a.id]
            ax, ay = ea["x"], ea["y"]
            ahx, ahy = ea["ox"] * 0.5, ea["od"] * 0.5
            for obs_id, bx, by, bhx, bhy in obstacles:
                if obs_id == a.id:
                    continue
                nax, nay, _, _, moved = _push_pair_apart(
                    ax, ay, ahx, ahy, bx, by, bhx, bhy, 2.0, 0.0,
                    min_gap, door_keepouts, room_w, room_d, alcoves,
                )
                if moved:
                    deltas[a.id][0] += nax - ax
                    deltas[a.id][1] += nay - ay
                    ea["x"], ea["y"] = nax, nay
                    ax, ay = nax, nay
                    moved_any = True
                    pair_key = tuple(sorted((a.id, obs_id)))
                    if pair_key not in separated_pairs:
                        separated_pairs.add(pair_key)
                        fixes.append(f"Separated '{a.id}' from obstacle '{obs_id}'.")

        # 2. Movable vs movable pairs
        for i in range(len(floor_items)):
            a = floor_items[i]
            ea = entity_lookup[a.id]
            ax, ay = ea["x"], ea["y"]
            ahx, ahy = ea["ox"] * 0.5, ea["od"] * 0.5
            for j in range(i + 1, len(floor_items)):
                b = floor_items[j]
                eb = entity_lookup[b.id]
                bx, by = eb["x"], eb["y"]
                bhx, bhy = eb["ox"] * 0.5, eb["od"] * 0.5

                area_a = ea["ox"] * ea["od"]
                area_b = eb["ox"] * eb["od"]
                if area_a > area_b * 1.8:
                    wa, wb = 0.15, 1.85
                elif area_b > area_a * 1.8:
                    wa, wb = 1.85, 0.15
                else:
                    wa, wb = 1.0, 1.0

                nax, nay, nbx, nby, moved = _push_pair_apart(
                    ax, ay, ahx, ahy, bx, by, bhx, bhy, wa, wb,
                    min_gap, door_keepouts, room_w, room_d, alcoves,
                )
                if moved:
                    deltas[a.id][0] += nax - ax
                    deltas[a.id][1] += nay - ay
                    deltas[b.id][0] += nbx - bx
                    deltas[b.id][1] += nby - by
                    ea["x"], ea["y"] = nax, nay
                    eb["x"], eb["y"] = nbx, nby
                    ax, ay = nax, nay
                    moved_any = True
                    pair_key = tuple(sorted((a.id, b.id)))
                    if pair_key not in separated_pairs:
                        separated_pairs.add(pair_key)
                        fixes.append(f"Separated overlapping floor furniture '{a.id}' and '{b.id}'.")
        if not moved_any:
            break

    # Sync moved positions back to SolvedPlacement + dependent on_surface children
    for pid, (dx, dy) in deltas.items():
        if abs(dx) <= 1e-3 and abs(dy) <= 1e-3:
            continue
        sp = by_id[pid]
        sp.location_xyz[0] = round(entity_lookup[pid]["x"], 3)
        sp.location_xyz[1] = round(entity_lookup[pid]["y"], 3)

    for sp in placements:
        if sp.surface_parent_id and sp.surface_parent_id in deltas:
            dx, dy = deltas[sp.surface_parent_id]
            if abs(dx) > 1e-3 or abs(dy) > 1e-3:
                sp.location_xyz[0] = round(sp.location_xyz[0] + dx, 3)
                sp.location_xyz[1] = round(sp.location_xyz[1] + dy, 3)
                if sp.id in entity_lookup:
                    entity_lookup[sp.id]["x"] = sp.location_xyz[0]
                    entity_lookup[sp.id]["y"] = sp.location_xyz[1]

    return fixes


def solve_blueprint(
    blueprint: SetBlueprint,
    set_spec: dict[str, Any] | None = None,
    catalog: CatalogIndex | None = None,
) -> SolveResult:
    """Deterministically resolves all coordinates, orientations, and constraints for a SetBlueprint."""
    spec = set_spec if isinstance(set_spec, dict) else {}
    cat = catalog or CatalogIndex.from_file()
    auto_fixes: list[str] = []
    warnings: list[str] = []
    hard_errors: list[str] = []

    room_w, room_d, room_h = [float(v) for v in blueprint.room.dimensions_m[:3]]
    if room_w < 1.5 or room_d < 1.5 or room_h < 1.8:
        hard_errors.append(f"Room dimensions {blueprint.room.dimensions_m} are below physical minimum [1.5, 1.5, 1.8].")
        return SolveResult(solved=None, auto_fixes=auto_fixes, warnings=warnings, hard_errors=hard_errors)

    wall_spans = {"north": room_w, "south": room_w, "east": room_d, "west": room_d}
    wall_tracker = _WallIntervalTracker(wall_spans, margin=0.20, min_gap=0.15)

    wall_below_tops: dict[str, list[tuple[float, float, float]]] = {w: [] for w in VALID_WALLS}
    wall_focal_anchors: dict[str, list[tuple[int, float, float]]] = {w: [] for w in VALID_WALLS}

    # 0a. Resolve enclosure hull type, open walls, and ceiling mode
    enclosure_type = blueprint.room.enclosure_type or "interior"
    ceiling_type = blueprint.room.ceiling_type or "flat"
    open_walls: list[str] = list(blueprint.room.open_walls)
    parapet_h = float(blueprint.room.parapet_height_m or 0.0)
    spec_hull_blob = " ".join(
        str(v or "")
        for v in (blueprint.set_id, spec.get("set_id"), spec.get("slug"), spec.get("cinematic_trope"))
    ).lower()
    slug_l = str(spec.get("slug") or "").strip().lower()
    if enclosure_type == "interior":
        if slug_l.startswith("ext.") or any(
            tok in spec_hull_blob
            for tok in ("rooftop", "front_porch", "driveway", "courtyard", "patio", "alley", "parking_lot")
        ):
            enclosure_type = "open_air"
            ceiling_type = "open_sky"
            auto_fixes.append(f"Auto-inferred open_air hull & open_sky ceiling for '{blueprint.set_id}'.")
            if not open_walls:
                if any(tok in spec_hull_blob for tok in ("rooftop", "patio", "courtyard")):
                    open_walls = ["north", "south", "east", "west"]
                    parapet_h = max(parapet_h, 0.95)
                elif any(tok in spec_hull_blob for tok in ("porch", "driveway")):
                    open_walls = ["south", "east", "west"]
        elif any(
            tok in spec_hull_blob
            for tok in ("airplane_cabin", "subway_car", "train_car", "space_capsule", "bathysphere", "transit_cabin")
        ):
            enclosure_type = "vehicle_tube"
            ceiling_type = "vaulted_tube"
            auto_fixes.append(f"Auto-inferred vehicle_tube hull & vaulted_tube ceiling for '{blueprint.set_id}'.")
    if blueprint.room.wings and enclosure_type == "interior":
        enclosure_type = "l_shape"
    if enclosure_type == "open_air" and ceiling_type != "open_sky":
        ceiling_type = "open_sky"
    open_walls_set = set(open_walls)
    solid_walls = [w for w in VALID_WALLS if w not in open_walls_set]

    # 0b. Convert duplicate foyer/alcove-named doors (without 'door' in id) into alcoves
    working_alcoves: list[AlcoveSpec] = list(blueprint.room.alcoves)
    working_openings: list[OpeningSpec] = []
    door_openings_by_wall: dict[str, int] = {}
    for op in blueprint.openings:
        if op.kind == "door":
            door_openings_by_wall[op.wall] = door_openings_by_wall.get(op.wall, 0) + 1
    alc_walls = {a.wall for a in working_alcoves}
    spec_walls_l = (
        {str(k).strip().lower(): str(v or "").lower() for k, v in spec["walls"].items()}
        if isinstance(spec.get("walls"), dict)
        else {}
    )
    valid_door_walls = {
        op.wall for op in blueprint.openings
        if op.kind == "door" and "door" in spec_walls_l.get(op.wall, "")
    }
    has_spec_pocket_door = any(
        w in valid_door_walls and "pocket" in spec_walls_l.get(w, "")
        for w in valid_door_walls
    )
    for op in blueprint.openings:
        if op.wall in open_walls_set:
            auto_fixes.append(f"Dropped opening '{op.id}' on open/exterior {op.wall} side.")
            continue
        op_id_l = op.id.lower()
        if (
            op.kind == "door"
            and door_openings_by_wall.get(op.wall, 0) >= 2
            and any(tok in op_id_l for tok in ("foyer", "alcove", "nook", "vestibule", "recess"))
            and "door" not in op_id_l
        ):
            if op.wall not in alc_walls:
                working_alcoves.append(
                    AlcoveSpec(
                        id=op.id,
                        wall=op.wall,
                        offset_along_m=op.offset_along_m,
                        width_m=max(1.4, op.width_m),
                        depth_m=0.9,
                        height_m=room_h,
                    )
                )
                alc_walls.add(op.wall)
                auto_fixes.append(f"Converted foyer/recess opening '{op.id}' on {op.wall} wall into recessed alcove.")
            else:
                auto_fixes.append(f"Dropped duplicate foyer/recess door '{op.id}' on {op.wall} wall.")
            continue
        if (
            op.kind == "door"
            and has_spec_pocket_door
            and "pocket" in f"{op_id_l} {op.backdrop_description}".lower()
            and "door" not in spec_walls_l.get(op.wall, "")
        ):
            auto_fixes.append(
                f"Dropped misplaced pocket door '{op.id}' on {op.wall} wall (covered by door on SetSpec pocket-door wall)."
            )
            continue
        if op.kind == "door":
            op_blob = f"{op_id_l} {op.backdrop_description} {op.door_style}".lower()
            wall_spec_str = spec_walls_l.get(op.wall, "")
            is_interior_door_id = any(
                tok in op_id_l
                for tok in (
                    "bedroom",
                    "closet",
                    "hallway",
                    "corridor",
                    "pocket",
                    "bathroom",
                    "kitchen",
                    "entry",
                    "front_door",
                    "main_door",
                )
            )
            is_exterior_french_balcony = (
                any(tok in op_blob for tok in ("balcony", "terrace", "patio", "veranda", "juliet", "skylight"))
                or ("french" in op_blob and not is_interior_door_id)
                or ("window" in wall_spec_str and "door" not in wall_spec_str and not is_interior_door_id)
            )
            if is_exterior_french_balcony:
                op = copy.deepcopy(op)
                op.kind = "window"
                op.sill_z_m = max(0.04, float(op.sill_z_m or 0.0))
                auto_fixes.append(
                    f"Converted exterior French/balcony opening '{op.id}' on {op.wall} wall from solid door to floor-to-ceiling glazed window."
                )
        working_openings.append(op)

    # 1. Alcoves
    solved_alcoves: list[SolvedAlcove] = []
    for alc in working_alcoves:
        max_w = max(0.8, wall_spans[alc.wall] - 0.50)
        aw = min(alc.width_m, max_w)
        if abs(aw - alc.width_m) > 1e-3:
            auto_fixes.append(f"Clamped alcove '{alc.id}' width from {alc.width_m:.2f}m to {aw:.2f}m.")
        off, moved, _fit_ok = wall_tracker.place_disjoint(alc.wall, alc.offset_along_m, aw, f"alcove:{alc.id}", band="both")
        if moved:
            auto_fixes.append(f"Slid alcove '{alc.id}' along {alc.wall} wall to offset {off:.2f}m.")
        ah = min(room_h, alc.height_m) if alc.height_m else room_h
        wall_focal_anchors[alc.wall].append((2, off, aw))
        if alc.wall == "north":
            bounds = [off - aw / 2.0, off + aw / 2.0, room_d / 2.0, room_d / 2.0 + alc.depth_m]
        elif alc.wall == "south":
            bounds = [off - aw / 2.0, off + aw / 2.0, -room_d / 2.0 - alc.depth_m, -room_d / 2.0]
        elif alc.wall == "east":
            bounds = [room_w / 2.0, room_w / 2.0 + alc.depth_m, off - aw / 2.0, off + aw / 2.0]
        else:
            bounds = [-room_w / 2.0 - alc.depth_m, -room_w / 2.0, off - aw / 2.0, off + aw / 2.0]
        solved_alcoves.append(
            SolvedAlcove(
                id=alc.id,
                wall=alc.wall,
                offset_along_m=round(off, 3),
                width_m=round(aw, 3),
                depth_m=round(alc.depth_m, 3),
                height_m=round(ah, 3),
                bounds_xy=[round(v, 3) for v in bounds],
            )
        )

    # 1b. Non-rectangular L-shape / multi-room wings
    solved_wings: list[SolvedWing] = []
    for wing in blueprint.room.wings:
        if wing.wall in open_walls_set:
            auto_fixes.append(f"Skipped wing '{wing.id}' on open {wing.wall} edge.")
            continue
        max_w = max(1.2, wall_spans[wing.wall] - 0.30)
        ww = min(wing.width_m, max_w)
        if abs(ww - wing.width_m) > 1e-3:
            auto_fixes.append(f"Clamped wing '{wing.id}' width from {wing.width_m:.2f}m to {ww:.2f}m.")
        off, moved, _fit_ok = wall_tracker.place_disjoint(wing.wall, wing.offset_along_m, ww, f"wing:{wing.id}", band="both")
        if moved:
            auto_fixes.append(f"Slid wing '{wing.id}' along {wing.wall} wall to offset {off:.2f}m.")
        wh = min(room_h, wing.height_m) if wing.height_m else room_h
        if wing.wall == "north":
            wbounds = [off - ww / 2.0, off + ww / 2.0, room_d / 2.0, room_d / 2.0 + wing.depth_m]
        elif wing.wall == "south":
            wbounds = [off - ww / 2.0, off + ww / 2.0, -room_d / 2.0 - wing.depth_m, -room_d / 2.0]
        elif wing.wall == "east":
            wbounds = [room_w / 2.0, room_w / 2.0 + wing.depth_m, off - ww / 2.0, off + ww / 2.0]
        else:
            wbounds = [-room_w / 2.0 - wing.depth_m, -room_w / 2.0, off - ww / 2.0, off + ww / 2.0]
        dw = min(wing.door_width_m, max(0.8, ww - 0.30))
        solved_wings.append(
            SolvedWing(
                id=wing.id,
                wall=wing.wall,
                offset_along_m=round(off, 3),
                width_m=round(ww, 3),
                depth_m=round(wing.depth_m, 3),
                height_m=round(wh, 3),
                partition_mode=wing.partition_mode,
                door_width_m=round(dw, 3),
                bounds_xy=[round(v, 3) for v in wbounds],
                cutout_ab=[round(off - ww * 0.5, 3), round(off + ww * 0.5, 3)],
            )
        )
    interior_regions: list[Any] = list(solved_alcoves) + list(solved_wings)

    # 2. Openings & doorway keep-out zones
    solved_openings: list[SolvedOpening] = []
    door_keepouts: list[tuple[float, float, float, float]] = []
    window_intervals_by_wall: dict[str, list[tuple[float, float]]] = {w: [] for w in VALID_WALLS}
    windows_by_wall: dict[str, list[SolvedOpening]] = {w: [] for w in VALID_WALLS}
    for op in working_openings:
        max_w = max(0.5, wall_spans[op.wall] - 0.40)
        ow = min(op.width_m, max_w)
        sill = 0.0 if op.kind in ("door", "archway") else min(op.sill_z_m, max(0.0, room_h - 0.6))
        oh = min(op.height_m, max(0.5, room_h - sill - 0.12))
        if abs(ow - op.width_m) > 1e-3 or abs(oh - op.height_m) > 1e-3:
            auto_fixes.append(f"Clamped opening '{op.id}' size to {ow:.2f}x{oh:.2f}m.")
        off, moved, fit_ok = wall_tracker.place_disjoint(op.wall, op.offset_along_m, ow, f"opening:{op.id}", band="both")
        if not fit_ok:
            # Force reserve if wall is tight
            off = wall_tracker.reserve_fixed(op.wall, op.offset_along_m, ow, f"opening:{op.id}", band="both")
        if moved:
            auto_fixes.append(f"Adjusted opening '{op.id}' along {op.wall} wall to {off:.2f}m to avoid overlap.")
        wall_focal_anchors[op.wall].append((3 if op.kind in ("door", "archway") else 5, off, ow))
        if op.kind in ("window", "two_way_mirror"):
            window_intervals_by_wall[op.wall].append((off - ow * 0.5, off + ow * 0.5))
        tx, ty = _wall_to_world_xy(op.wall, off, 0.0, room_w, room_d)
        nx, ny = WALL_INWARD_NORMAL[op.wall]
        wet_glass = False
        if op.kind == "window":
            wall_desc = ""
            if isinstance(spec.get("walls"), dict):
                wall_desc = str(spec["walls"].get(op.wall) or "")
            rain_blob = " ".join(
                str(v or "")
                for v in (
                    op.backdrop_description,
                    spec.get("description"),
                    spec.get("slug"),
                    spec.get("atmosphere"),
                    wall_desc,
                )
            ).lower()
            wet_glass = any(tok in rain_blob for tok in _RAIN_TOKENS)
        solved_op = SolvedOpening(
            id=op.id,
            kind=op.kind,
            wall=op.wall,
            offset_along_m=round(off, 3),
            width_m=round(ow, 3),
            height_m=round(oh, 3),
            sill_z_m=round(sill, 3),
            door_style=op.door_style,
            backdrop_description=op.backdrop_description,
            threshold_xyz=[round(tx, 3), round(ty, 3), round(sill, 3)],
            inward_normal=[nx, ny, 0.0],
            wet_glass=wet_glass,
        )
        solved_openings.append(solved_op)
        if op.kind == "window":
            windows_by_wall[op.wall].append(solved_op)
        if op.kind in ("door", "archway"):
            # 0.9m deep interior swing clearance keepout inside room
            if op.wall == "north":
                door_keepouts.append((off - ow / 2.0, off + ow / 2.0, room_d / 2.0 - 0.95, room_d / 2.0))
            elif op.wall == "south":
                door_keepouts.append((off - ow / 2.0, off + ow / 2.0, -room_d / 2.0, -room_d / 2.0 + 0.95))
            elif op.wall == "east":
                door_keepouts.append((room_w / 2.0 - 0.95, room_w / 2.0, off - ow / 2.0, off + ow / 2.0))
            else:
                door_keepouts.append((-room_w / 2.0, -room_w / 2.0 + 0.95, off - ow / 2.0, off + ow / 2.0))

    # Track resolved entity rects/centers for relative_to, on_surface, and zone binding
    entity_lookup: dict[str, dict[str, Any]] = {}

    # 2b. Auto-promote wall-anchored proxy fireplaces and architectural divider/booth/counter proxies
    working_arch_mods: list[ArchModuleSpec] = list(blueprint.architecture_modules)
    existing_fp_walls = {m.wall for m in working_arch_mods if m.kind == "fireplace" and m.wall}
    existing_bar_walls = {m.wall for m in working_arch_mods if m.kind == "bar_counter" and m.wall}
    promoted_fp_ids: set[str] = set()
    fp_exclude = ("chair", "armchair", "sofa", "table", "lamp", "rug", "sconce", "mirror", "clock", "tool", "screen")
    for p in blueprint.placements:
        p_blob_l = f"{p.id} {p.label}".lower()
        if (
            p.asset_id is None
            and p.anchor.mode == "wall"
            and p.anchor.wall
            and p.anchor.wall not in existing_fp_walls
            and any(k in p_blob_l for k in ("fireplace", "hearth"))
            and not any(ex in p_blob_l for ex in fp_exclude)
        ):
            raw_d = p.target_dims_m or p.proxy_dims_m or [1.5, 0.55, 1.2]
            working_arch_mods.append(
                ArchModuleSpec(
                    id=p.id,
                    kind="fireplace",
                    wall=p.anchor.wall,
                    offset_along_m=p.anchor.offset_along_m,
                    width_m=max(0.9, float(raw_d[0])),
                    depth_m=max(0.35, min(0.85, float(raw_d[1]))),
                    height_m=max(0.9, float(raw_d[2])),
                    material_tint=p.material_tint,
                    notes=p.label,
                )
            )
            existing_fp_walls.add(p.anchor.wall)
            promoted_fp_ids.add(p.id)
            auto_fixes.append(f"Promoted wall proxy fireplace '{p.id}' on {p.anchor.wall} wall to sculpted fireplace module.")
        elif (
            p.asset_id is None
            and p.role == "furniture"
            and p.anchor.mode in ("wall", "floor")
            and any(
                k in p_blob_l for k in ("half_wall", "half-wall", "half wall", "partition_wall", "partition wall", "room divider", "divider wall")
            )
        ):
            raw_d = p.target_dims_m or p.proxy_dims_m or [2.0, 0.18, 1.35]
            is_wall_m = p.anchor.mode == "wall" and p.anchor.wall in VALID_WALLS
            working_arch_mods.append(
                ArchModuleSpec(
                    id=p.id,
                    kind="partition_wall",
                    wall=p.anchor.wall if is_wall_m else None,
                    offset_along_m=p.anchor.offset_along_m if is_wall_m else 0.0,
                    x_m=0.0 if is_wall_m else p.anchor.x_m,
                    y_m=0.0 if is_wall_m else p.anchor.y_m,
                    width_m=max(0.5, float(raw_d[0])),
                    depth_m=max(0.12, float(raw_d[1])),
                    height_m=max(0.5, float(raw_d[2])),
                    facing=p.anchor.facing if not is_wall_m else "south",
                    material_tint=p.material_tint,
                    notes=p.label,
                )
            )
            promoted_fp_ids.add(p.id)
            auto_fixes.append(f"Promoted proxy '{p.id}' to sculpted partition_wall architecture module.")
        elif (
            p.asset_id is None
            and p.role == "furniture"
            and p.anchor.mode in ("wall", "floor")
            and any(k in p_blob_l for k in ("booth", "banquette"))
            and not any(ex in p_blob_l for ex in ("chair", "table", "lamp", "pendant", "chandelier", "light", "sconce"))
        ):
            raw_d = p.target_dims_m or p.proxy_dims_m or [1.2, 0.65, 1.1]
            is_wall_m = p.anchor.mode == "wall" and p.anchor.wall in VALID_WALLS
            working_arch_mods.append(
                ArchModuleSpec(
                    id=p.id,
                    kind="booth_banquette",
                    wall=p.anchor.wall if is_wall_m else None,
                    offset_along_m=p.anchor.offset_along_m if is_wall_m else 0.0,
                    x_m=0.0 if is_wall_m else p.anchor.x_m,
                    y_m=0.0 if is_wall_m else p.anchor.y_m,
                    width_m=max(0.6, float(raw_d[0])),
                    depth_m=max(0.45, float(raw_d[1])),
                    height_m=max(0.75, float(raw_d[2])),
                    facing=p.anchor.facing if not is_wall_m else "south",
                    material_tint=p.material_tint,
                    notes=p.label,
                )
            )
            promoted_fp_ids.add(p.id)
            auto_fixes.append(f"Promoted proxy '{p.id}' to sculpted booth_banquette architecture module.")
        elif (
            p.asset_id is None
            and p.role == "furniture"
            and p.anchor.mode in ("wall", "floor")
            and (
                any(k in p_blob_l for k in ("kitchen_island", "kitchen island"))
                or (
                    any(k in p_blob_l for k in ("bar_counter", "bar counter", "diner_counter", "diner counter", "main counter", "counter"))
                    and not any(ex in p_blob_l for ex in ("kitchen", "stool", "chair", "lamp", "pendant", "bell", "register", "napkin", "display", "dome", "under", "across"))
                )
            )
        ):
            raw_d = p.target_dims_m or p.proxy_dims_m or [2.0, 0.6, 1.0]
            max_span = max(float(raw_d[0]), float(raw_d[1]))
            is_wall_m = (
                p.anchor.mode == "wall"
                and p.anchor.wall in VALID_WALLS
                and p.anchor.wall not in existing_bar_walls
                and float(p.anchor.gap_from_wall_m) <= 0.25
            )
            if is_wall_m or max_span >= 1.8:
                if not is_wall_m and p.anchor.mode == "wall" and p.anchor.wall in VALID_WALLS:
                    fx, fy = _wall_to_world_xy(
                        p.anchor.wall,
                        p.anchor.offset_along_m,
                        float(raw_d[1]) * 0.5 + float(p.anchor.gap_from_wall_m),
                        room_w,
                        room_d,
                    )
                    inward_face = {"north": "south", "south": "north", "east": "west", "west": "east"}[p.anchor.wall]
                else:
                    fx, fy = p.anchor.x_m, p.anchor.y_m
                    inward_face = p.anchor.facing
                working_arch_mods.append(
                    ArchModuleSpec(
                        id=p.id,
                        kind="bar_counter",
                        wall=p.anchor.wall if is_wall_m else None,
                        offset_along_m=p.anchor.offset_along_m if is_wall_m else 0.0,
                        x_m=0.0 if is_wall_m else fx,
                        y_m=0.0 if is_wall_m else fy,
                        width_m=max(0.9, float(raw_d[0])),
                        depth_m=max(0.4, float(raw_d[1])),
                        height_m=max(0.75, float(raw_d[2])),
                        facing="south" if is_wall_m else inward_face,
                        material_tint=p.material_tint,
                        notes=p.label,
                    )
                )
                if is_wall_m:
                    existing_bar_walls.add(p.anchor.wall)
                promoted_fp_ids.add(p.id)
                auto_fixes.append(f"Promoted proxy '{p.id}' to sculpted bar_counter architecture module.")

    # 3. Architecture modules
    solved_arch: list[SolvedArchModule] = []
    wall_wainscot_profile: dict[str, tuple[float, float]] = {}
    solid_boxes: list[tuple[float, float, float, float]] = []
    static_obstacles: list[tuple[str, float, float, float, float]] = []
    fireplace_walls: set[str] = set()
    bar_counter_by_wall: dict[str, str] = {}
    alcove_walls_set = {a.wall for a in solved_alcoves}
    for mod in working_arch_mods:
        if mod.wall and mod.wall in open_walls_set:
            if solid_walls:
                mod = copy.deepcopy(mod)
                old_w = mod.wall
                mod.wall = solid_walls[0]
                auto_fixes.append(f"Relocated architecture module '{mod.id}' from open {old_w} edge to solid {mod.wall} wall.")
            else:
                mod = copy.deepcopy(mod)
                mod.wall = None
                mod.x_m, mod.y_m = 0.0, 0.0
                auto_fixes.append(f"Converted open-wall architecture module '{mod.id}' to freestanding floor placement.")
        mod_blob = f"{mod.id} {mod.notes}".lower()
        if (
            mod.kind == "builtin_shelving"
            and mod.wall in alcove_walls_set
            and any(k in mod_blob for k in ("alcove", "recess", "nook"))
            and not any(k in mod_blob for k in ("shelf", "shelving", "bookcase"))
        ):
            auto_fixes.append(f"Dropped solid shelving module '{mod.id}' overlapping existing alcove on {mod.wall} wall.")
            continue
        if (
            mod.kind == "builtin_shelving"
            and any(k in mod_blob for k in ("mirror", "observation", "two_way", "two-way", "window", "door", "doorway", "archway"))
            and not any(k in mod_blob for k in ("shelf", "shelving", "bookcase", "cabinet"))
        ):
            auto_fixes.append(
                f"Dropped bogus shelving module '{mod.id}' (structural opening/mirror misclassified as builtin_shelving)."
            )
            continue
        mw, md, mh = mod.width_m, mod.depth_m, min(mod.height_m, room_h)
        if mod.wall:
            if mod.kind == "wainscoting":
                off = mod.offset_along_m
                if md > 0.035:
                    md = 0.035
                    auto_fixes.append(f"Capped wainscoting '{mod.id}' thickness to {md:.3f}m.")
                max_dado_h = round(min(1.20, room_h * 0.45), 3)
                if mh > max_dado_h:
                    mh = max_dado_h
                    auto_fixes.append(
                        f"Capped wainscoting '{mod.id}' height to dado height ({mh:.2f}m) so upper walls and fixtures stay exposed."
                    )
                prev_wd, prev_wh = wall_wainscot_profile.get(mod.wall, (0.0, 0.0))
                wall_wainscot_profile[mod.wall] = (max(prev_wd, md), max(prev_wh, mh))
            else:
                mod_band = "both" if (mod.kind == "fireplace" or mh >= 1.25) else "floor"
                off, moved, fit_ok = wall_tracker.place_disjoint(mod.wall, mod.offset_along_m, mw, f"arch:{mod.id}", band=mod_band)
                if not fit_ok:
                    for frac in (0.85, 0.72, 0.60, 0.50):
                        cand_w = round(mw * frac, 3)
                        if cand_w < 0.85:
                            break
                        c_off, c_moved, c_ok = wall_tracker.place_disjoint(
                            mod.wall,
                            mod.offset_along_m,
                            cand_w,
                            f"arch:{mod.id}",
                            band=mod_band,
                        )
                        if c_ok:
                            mw = cand_w
                            off = c_off
                            moved = c_moved
                            fit_ok = True
                            auto_fixes.append(
                                f"Scaled architecture module '{mod.id}' width to {int(round(frac * 100))}% ({mw:.2f}m) to fit {mod.wall} wall cleanly."
                            )
                            break
                if not fit_ok:
                    off = wall_tracker.reserve_fixed(mod.wall, mod.offset_along_m, mw, f"arch:{mod.id}", band=mod_band)
                    warnings.append(
                        f"WALL_MODULE_OVERFLOW_WARNING: Architecture module '{mod.id}' ({mw:.2f}m) could not fit disjointly on {mod.wall} wall."
                    )
                if moved:
                    auto_fixes.append(f"Slid architecture module '{mod.id}' along {mod.wall} wall to {off:.2f}m.")
            if mod.kind in ("fireplace", "bar_counter", "booth_banquette", "builtin_shelving"):
                wall_below_tops[mod.wall].append((off - mw * 0.5, off + mw * 0.5, mh))
            if mod.kind == "fireplace":
                fireplace_walls.add(mod.wall)
                wall_focal_anchors[mod.wall].append((1, off, mw))
            elif mod.kind in ("bar_counter", "booth_banquette"):
                wall_focal_anchors[mod.wall].append((4, off, mw))
                if mod.kind == "bar_counter":
                    bar_counter_by_wall[mod.wall] = mod.id
            x, y = _wall_to_world_xy(mod.wall, off, md / 2.0, room_w, room_d)
            compass = WALL_INWARD_COMPASS[mod.wall]
        else:
            compass = COMPASS_MAP.get(mod.facing, 180.0)
            ow, od = _oriented_xy_footprint(mw, md, compass)
            x, y, clamped = _clamp_box_to_interior(mod.x_m, mod.y_m, ow / 2.0, od / 2.0, room_w, room_d, interior_regions, margin=0.02)
            if clamped:
                auto_fixes.append(f"Clamped architecture module '{mod.id}' inside room bounds.")
        yaw = compass_to_blender_yaw(compass, "-Y")
        ow, od = _oriented_xy_footprint(mw, md, compass)
        solved_mod = SolvedArchModule(
            id=mod.id,
            kind=mod.kind,
            location_xyz=[round(x, 3), round(y, 3), 0.0],
            dims_m=[round(mw, 3), round(md, 3), round(mh, 3)],
            compass_deg=round(compass, 2),
            yaw_deg=round(yaw, 2),
            wall=mod.wall,
            material_tint=mod.material_tint,
            top_surface_z=round(mh, 3),
            notes=mod.notes,
        )
        solved_arch.append(solved_mod)
        entity_lookup[mod.id] = {
            "x": x,
            "y": y,
            "z": 0.0,
            "w": mw,
            "d": md,
            "h": mh,
            "ox": ow,
            "od": od,
            "compass_deg": compass,
            "top_z": mh,
            "kind": "arch",
        }
        if mod.kind not in ("wainscoting", "overhead_bins", "platform_stage"):
            solid_boxes.append((x - ow / 2.0, x + ow / 2.0, y - od / 2.0, y + od / 2.0))
            static_obstacles.append((mod.id, x, y, ow * 0.5, od * 0.5))

    # 3b. Preprocess wall drapes spanning windows & deduplicate proxy fireplaces / structural openings
    wall_drape_counts: dict[str, int] = {}
    for _p in blueprint.placements:
        if _p.anchor.mode == "wall" and _is_drape_placement(_p.id, _p.label):
            wall_drape_counts[_p.anchor.wall] = wall_drape_counts.get(_p.anchor.wall, 0) + 1
    preprocessed_placements: list[PlacementSpec] = []
    bar_reparent: dict[str, str] = {}
    has_real_openings = any(op.kind in ("door", "window", "archway") for op in solved_openings)
    for p in blueprint.placements:
        if p.id in promoted_fp_ids:
            continue
        p_id_lbl_l = f"{p.id} {p.label}".lower()
        if (
            p.anchor.mode == "wall"
            and p.anchor.wall in bar_counter_by_wall
            and (
                p.id == bar_counter_by_wall[p.anchor.wall]
                or (
                    p.role == "furniture"
                    and any(k in p_id_lbl_l for k in ("bar", "credenza", "sideboard", "buffet"))
                )
            )
        ):
            target_bar_id = bar_counter_by_wall[p.anchor.wall]
            bar_reparent[p.id] = target_bar_id
            auto_fixes.append(
                f"Dropped duplicate wall bar/credenza placement '{p.id}' on {p.anchor.wall} wall (covered by architecture module '{target_bar_id}')."
            )
            continue
        is_door_asset = bool(
            p.asset_id and "door" in str(p.asset_id).replace("\\", "/").rsplit("/", 1)[-1].lower()
        )
        if (
            (p.asset_id is None or cat.get(p.asset_id) is None or is_door_asset)
            and has_real_openings
            and re.search(
                r"\b(door|doors|entry doors|pocket door|window|windows|archway)\b",
                f"{p_id_lbl_l} {p.asset_id or ''}".lower().replace("_", " "),
            )
            and not any(
                k in p_id_lbl_l
                for k in (
                    "drape", "curtain", "valance", "sconce", "mirror", "mat", "stop",
                    "wreath", "handle", "lamp", "cabinet", "wardrobe", "bookcase",
                    "cupboard", "fridge", "locker", "blind", "blinds",
                )
            )
        ):
            auto_fixes.append(f"Dropped bogus structural opening proxy '{p.id}' from placements.")
            continue

        is_fp_proxy = (
            p.asset_id is None
            and p.anchor.mode == "wall"
            and p.anchor.wall in fireplace_walls
            and any(k in f"{p.id} {p.label}".lower() for k in ("fireplace", "hearth"))
        )
        if is_fp_proxy:
            auto_fixes.append(f"Dropped duplicate proxy fireplace '{p.id}' on {p.anchor.wall} wall (covered by architecture_modules).")
            continue

        win_ivs = window_intervals_by_wall.get(p.anchor.wall, []) if p.anchor.mode == "wall" else []
        if p.anchor.mode == "wall" and win_ivs and _is_drape_placement(p.id, p.label):
            raw_dims = p.target_dims_m or p.proxy_dims_m or [1.5, 0.12, room_h]
            pw = float(raw_dims[0])
            pd = min(0.16, max(0.06, float(raw_dims[1])))
            ph = min(room_h, max(1.0, float(raw_dims[2])))
            pa = p.anchor.offset_along_m - pw * 0.5
            pb = p.anchor.offset_along_m + pw * 0.5
            overlaps_win = any(pa < wb and pb > wa for wa, wb in win_ivs)
            if overlaps_win or pw > 0.85:
                win_min = min(wa for wa, _wb in win_ivs)
                win_max = max(wb for _wa, wb in win_ivs)
                half_span = wall_spans[p.anchor.wall] * 0.5
                if wall_drape_counts.get(p.anchor.wall, 0) >= 2:
                    panel_w = min(pw, 0.42)
                    left_off = max(-half_span + 0.25 + panel_w * 0.5, win_min - panel_w * 0.5 - 0.18)
                    right_off = min(half_span - 0.25 - panel_w * 0.5, win_max + panel_w * 0.5 + 0.18)
                    win_mid = (win_min + win_max) * 0.5
                    use_left = ("left" in p_id_lbl_l) or ("right" not in p_id_lbl_l and p.anchor.offset_along_m <= win_mid)
                    target_off = left_off if use_left else right_off
                    sub_p = copy.deepcopy(p)
                    sub_p.proxy_dims_m = [panel_w, pd, ph]
                    sub_p.target_dims_m = [panel_w, pd, ph] if p.target_dims_m else None
                    sub_p.anchor = AnchorSpec(
                        mode="wall",
                        wall=p.anchor.wall,
                        offset_along_m=round(target_off, 3),
                        gap_from_wall_m=p.anchor.gap_from_wall_m,
                        z_from_floor_m=p.anchor.z_from_floor_m,
                    )
                    preprocessed_placements.append(sub_p)
                    auto_fixes.append(f"Positioned flanking drapery '{p.id}' beside {p.anchor.wall} window.")
                    continue
                panel_w = 0.35
                left_off = max(-half_span + 0.25 + panel_w * 0.5, win_min - panel_w * 0.5 - 0.18)
                right_off = min(half_span - 0.25 - panel_w * 0.5, win_max + panel_w * 0.5 + 0.18)
                for suffix, p_off in (("left", left_off), ("right", right_off)):
                    sub_p = copy.deepcopy(p)
                    sub_p.id = f"{p.id}_{suffix}"
                    sub_p.label = f"{p.label} ({suffix} panel)"
                    sub_p.proxy_dims_m = [panel_w, pd, ph]
                    sub_p.target_dims_m = [panel_w, pd, ph] if p.target_dims_m else None
                    sub_p.anchor = AnchorSpec(
                        mode="wall",
                        wall=p.anchor.wall,
                        offset_along_m=round(p_off, 3),
                        gap_from_wall_m=p.anchor.gap_from_wall_m,
                        z_from_floor_m=p.anchor.z_from_floor_m,
                    )
                    preprocessed_placements.append(sub_p)
                auto_fixes.append(f"Split window-blocking drapery '{p.id}' into left/right flanking panels.")
                continue

        # Convert full-height rolling carts/trolleys wrongly marked on_surface to floor beside their parent table
        if p.anchor.mode == "on_surface" and p.anchor.parent_id:
            lbl_cart_l = str(p.label or "").lower()
            raw_cart_dims = p.target_dims_m or p.proxy_dims_m or [0.0, 0.0, 0.0]
            cart_h = float(raw_cart_dims[2]) if len(raw_cart_dims) >= 3 else 0.0
            if (
                any(k in lbl_cart_l for k in ("trolley", "cart"))
                and "tray" not in lbl_cart_l
                and cart_h >= 0.50
            ):
                p = copy.deepcopy(p)
                p.anchor = AnchorSpec(
                    mode="relative_to",
                    target_id=p.anchor.parent_id,
                    relation="right_of",
                    distance_m=0.45,
                    facing=p.anchor.facing or "south",
                )
                auto_fixes.append(f"Converted floor cart/trolley '{p.id}' from on_surface to beside '{p.anchor.target_id}'.")

        preprocessed_placements.append(copy.deepcopy(p))

    # 3c. Reparent children of dropped bar placements & deduplicate shadow pairs (on working copies)
    working_zones = copy.deepcopy(list(blueprint.action_zones))
    working_practicals = copy.deepcopy(list(blueprint.lighting.practicals))
    if bar_reparent:
        for p in preprocessed_placements:
            if p.anchor.parent_id in bar_reparent:
                p.anchor.parent_id = bar_reparent[p.anchor.parent_id]
            if p.anchor.target_id in bar_reparent:
                p.anchor.target_id = bar_reparent[p.anchor.target_id]
        for z in working_zones:
            if z.surface_id in bar_reparent:
                z.surface_id = bar_reparent[z.surface_id]
    spec_text_blob = f"{blueprint.set_id} {spec.get('set_id', '')} {spec.get('slug', '')} {spec.get('description', '')}".lower()
    allow_multi_table = any(
        k in spec_text_blob
        for k in ("diner", "restaurant", "cafe", "bistro", "bar", "pizzeria", "cafeteria", "pub", "tavern", "classroom", "banquet", "canteen", "food court")
    )
    allow_restaurant_table = any(k in spec_text_blob for k in ("restaurant", "diner", "pizzeria", "cafe", "bistro", "trattoria"))
    preprocessed_placements, dedup_fixes = _deduplicate_shadow_placements(
        preprocessed_placements,
        working_zones,
        working_practicals,
        allow_multi_table=allow_multi_table,
    )
    auto_fixes.extend(dedup_fixes)

    # 4. Pre-resolve catalog assets & dependency graph for placements
    placements_by_id = {p.id: p for p in preprocessed_placements}
    asset_info: dict[str, tuple[CatalogAsset | None, str, tuple[float, float, float], tuple[float, float, float]]] = {}
    swapped_90_ids: set[str] = set()
    for p in preprocessed_placements:
        is_on_surface = p.anchor.mode == "on_surface"
        cat_hint = (
            "seating"
            if (not is_on_surface and any(k in f"{p.id} {p.label}".lower() for k in ("chair", "sofa", "couch", "settee", "loveseat")))
            else ""
        )
        asset, res_mode = cat.resolve_asset(
            p.asset_id,
            label=p.label if p.label.strip() else p.id,
            placement_id=p.id,
            category_hint=cat_hint,
            role=p.role,
            allow_restaurant_table=allow_restaurant_table,
            on_surface=is_on_surface,
        )
        if p.asset_id and res_mode == "primitive_proxy":
            auto_fixes.append(f"Asset '{p.asset_id}' for '{p.id}' missing in catalog; using primitive_proxy.")
        elif res_mode == "curated_remap" and asset is not None:
            auto_fixes.append(f"Curated remap '{p.asset_id}' -> '{asset.filename}' for '{p.id}'.")
        elif res_mode == "label_match" and asset is not None:
            auto_fixes.append(f"Matched {p.role} '{p.id}' ({p.label}) -> '{asset.filename}'.")
        elif p.asset_id and res_mode in ("stem_match", "fuzzy_match") and asset is not None:
            auto_fixes.append(f"Resolved asset '{p.asset_id}' -> '{asset.filename}' ({res_mode}).")

        if asset is not None:
            aw, ad, ah = asset.dimensions_m
            eff_target_dims = p.target_dims_m or (p.proxy_dims_m if res_mode in ("label_match", "curated_remap") else None)
            if eff_target_dims and len(eff_target_dims) >= 3:
                tw, td, th = [max(0.03, float(v)) for v in eff_target_dims[:3]]
                id_head_tbl = f"{p.id} {_strip_prepositional_tail(p.label)}".lower()
                if (
                    p.role == "furniture"
                    and p.anchor.mode in ("floor", "relative_to")
                    and asset.category == "table"
                    and "desk" not in asset.filename.lower()
                    and not any(k in id_head_tbl for k in ("desk", "workstation", "chair", "stool", "armchair", "sofa"))
                    and (
                        (aw / max(0.01, ad) > 1.25 and td / max(0.01, tw) > 1.25)
                        or (ad / max(0.01, aw) > 1.25 and tw / max(0.01, td) > 1.25)
                    )
                ):
                    tw, td = td, tw
                    swapped_90_ids.add(p.id)
                    auto_fixes.append(
                        f"Rotated rectangular table '{p.id}' ({asset.filename}) by 90 deg to match long axis."
                    )
                sx = tw / max(0.01, aw)
                sy = td / max(0.01, ad)
                sz = th / max(0.01, ah)
                if p.role == "furniture" and p.anchor.mode != "on_surface":
                    s_min, s_med, s_max = sorted((sx, sy, sz))
                    if s_max / max(1e-4, s_min) > 2.2:
                        lo_s = s_med / 1.75
                        hi_s = s_med * 1.75
                        sx = max(lo_s, min(hi_s, sx))
                        sy = max(lo_s, min(hi_s, sy))
                        sz = max(lo_s, min(hi_s, sz))
                        tw, td, th = aw * sx, ad * sy, ah * sz
                        auto_fixes.append(f"Preserved GLB aspect ratio for '{p.id}' ({asset.filename}).")
                    id_lbl_l = f"{p.id} {_strip_prepositional_tail(p.label)}".lower()
                    lbl_l = f"{id_lbl_l} {asset.filename}".lower()
                    is_sofa = any(k in id_lbl_l for k in ("sofa", "couch", "settee", "loveseat")) and "table" not in id_lbl_l
                    cap_bounds: tuple[float, float] | None = None
                    if is_sofa:
                        cap_bounds = None
                    elif (
                        "office_chair" in asset.filename.lower()
                        or any(
                            k in lbl_l
                            for k in (
                                "office chair",
                                "office_chair",
                                "swivel chair",
                                "desk chair",
                                "executive chair",
                                "task chair",
                                "captain_chair",
                                "judge_chair",
                                "officer_chair",
                                "receptionist_chair",
                            )
                        )
                    ):
                        cap_bounds = (1.30, 1.18)
                    elif any(k in lbl_l for k in ("armchair", "club chair", "wingback", "lounge chair")):
                        cap_bounds = (1.18, 0.96)
                    elif any(k in lbl_l for k in ("chair", "stool")):
                        cap_bounds = (1.12, 0.90)
                    elif any(k in id_lbl_l for k in ("side table", "side_table", "end table", "nightstand", "bedside")):
                        cap_bounds = (0.85, 0.62)
                    if cap_bounds is not None and max(tw, td, th) > cap_bounds[0]:
                        cap_factor = cap_bounds[1] / max(0.001, max(tw, td, th))
                        tw *= cap_factor
                        td *= cap_factor
                        th *= cap_factor
                        sx *= cap_factor
                        sy *= cap_factor
                        sz *= cap_factor
                        auto_fixes.append(f"Capped oversized furniture '{p.id}' ({asset.filename}) to max {cap_bounds[1]:.2f}m.")
                    dims = (tw, td, th)
                    scales = (sx, sy, sz)
                else:
                    s_min, _s_med, s_max = sorted((sx, sy, sz))
                    is_blind = "blind" in asset.filename.lower()
                    max_scale_lim = 4.5 if is_blind else 4.0
                    max_ratio_lim = 6.0 if is_blind else 4.0
                    if s_max > max_scale_lim or (s_max / max(1e-4, s_min)) > max_ratio_lim:
                        orig_fn = asset.filename
                        asset = None
                        res_mode = "primitive_proxy"
                        auto_fixes.append(
                            f"Rejected mismatched GLB '{orig_fn}' for '{p.id}' (extreme scale {[round(v, 2) for v in (sx, sy, sz)]}); using primitive_proxy."
                        )
                    else:
                        dims = (tw, td, th)
                        scales = (sx, sy, sz)
            if asset is not None and not (eff_target_dims and len(eff_target_dims) >= 3):
                s = p.scale * asset.recommended_scale
                dims = (aw * s, ad * s, ah * s)
                # Guard against raw centimeter exports AND oversized native GLB bounds (e.g. 1.90m leather_armchair)
                if p.role == "furniture" and p.anchor.mode != "on_surface":
                    id_lbl_l = f"{p.id} {_strip_prepositional_tail(p.label)}".lower()
                    lbl_l = f"{id_lbl_l} {asset.filename}".lower()
                    is_sofa = any(k in id_lbl_l for k in ("sofa", "couch", "settee", "loveseat")) and "table" not in id_lbl_l
                    if is_sofa:
                        lo_m, hi_m, target_max = 1.10, 2.45, 1.90
                    elif (
                        "office_chair" in asset.filename.lower()
                        or any(
                            k in lbl_l
                            for k in (
                                "office chair",
                                "office_chair",
                                "swivel chair",
                                "desk chair",
                                "executive chair",
                                "task chair",
                                "captain_chair",
                                "judge_chair",
                                "officer_chair",
                                "receptionist_chair",
                            )
                        )
                    ):
                        lo_m, hi_m, target_max = 0.45, 1.30, 1.18
                    elif any(k in lbl_l for k in ("armchair", "club chair", "wingback", "lounge chair")):
                        lo_m, hi_m, target_max = 0.45, 1.12, 0.96
                    elif any(k in lbl_l for k in ("chair", "stool")):
                        lo_m, hi_m, target_max = 0.35, 1.12, 0.90
                    elif any(k in id_lbl_l for k in ("side table", "side_table", "end table", "nightstand", "bedside")):
                        lo_m, hi_m, target_max = 0.25, 0.78, 0.58
                    elif any(k in lbl_l for k in ("coffee table", "coffee_table")):
                        lo_m, hi_m, target_max = 0.45, 1.50, 1.15
                    elif any(k in lbl_l for k in ("sofa", "couch", "settee", "loveseat")):
                        lo_m, hi_m, target_max = 1.10, 2.45, 1.90
                    elif "table" in lbl_l or "desk" in lbl_l:
                        lo_m, hi_m, target_max = 0.60, 2.35, 1.65
                    else:
                        lo_m, hi_m, target_max = 0.25, 2.60, 1.40
                    if max(dims) > hi_m or max(dims) < lo_m:
                        fix_factor = target_max / max(0.001, max(dims))
                        s = s * fix_factor
                        dims = (aw * s, ad * s, ah * s)
                        auto_fixes.append(f"Normalized GLB scale for '{p.id}' ({asset.filename}) to max {target_max:.2f}m.")
                elif p.role == "practical_light":
                    pl_l = f"{p.id} {_strip_prepositional_tail(p.label)} {asset.filename}".lower()
                    if "sconce" in pl_l and max(dims) > 0.40:
                        fix_factor = 0.28 / max(0.001, max(dims))
                        s = s * fix_factor
                        dims = (aw * s, ad * s, ah * s)
                        auto_fixes.append(f"Normalized sconce GLB '{p.id}' ({asset.filename}) to max 0.28m.")
                    elif any(k in pl_l for k in ("standing", "floor")) and (max(dims) > 1.85 or max(dims) < 1.10):
                        fix_factor = 1.60 / max(0.001, max(dims))
                        s = s * fix_factor
                        dims = (aw * s, ad * s, ah * s)
                        auto_fixes.append(f"Normalized standing lamp GLB '{p.id}' ({asset.filename}) to 1.60m.")
                    elif "lamp" in pl_l and not any(k in pl_l for k in ("standing", "floor", "sconce")) and max(dims) > 0.55:
                        fix_factor = 0.42 / max(0.001, max(dims))
                        s = s * fix_factor
                        dims = (aw * s, ad * s, ah * s)
                        auto_fixes.append(f"Normalized table lamp GLB '{p.id}' ({asset.filename}) to max 0.42m.")
                elif p.anchor.mode == "on_surface":
                    prop_l = f"{p.id} {p.label} {asset.filename}".lower()
                    if max(dims) > 0.45 and any(
                        k in prop_l
                        for k in (
                            "document",
                            "paper",
                            "folder",
                            "folio",
                            "book",
                            "ledger",
                            "phone",
                            "glass",
                            "flute",
                            "cup",
                            "mug",
                            "case",
                            "kit",
                            "clock",
                            "pad",
                            "pen",
                            "briefcase",
                            "lamp",
                        )
                    ):
                        fix_factor = 0.36 / max(0.001, max(dims))
                        s = s * fix_factor
                        dims = (aw * s, ad * s, ah * s)
                        auto_fixes.append(f"Normalized oversized tabletop prop GLB '{p.id}' ({asset.filename}) to max 0.36m.")
                elif p.role == "wall_fixture":
                    wf_l = f"{p.id} {_strip_prepositional_tail(p.label)} {asset.filename}".lower()
                    if "mirror" in wf_l and max(dims) > 1.25:
                        fix_factor = 1.10 / max(0.001, max(dims))
                        s = s * fix_factor
                        dims = (aw * s, ad * s, ah * s)
                        auto_fixes.append(f"Normalized wall mirror GLB '{p.id}' ({asset.filename}) to max 1.10m.")
                    elif "sconce" in wf_l and max(dims) > 0.40:
                        fix_factor = 0.28 / max(0.001, max(dims))
                        s = s * fix_factor
                        dims = (aw * s, ad * s, ah * s)
                        auto_fixes.append(f"Normalized wall sconce GLB '{p.id}' ({asset.filename}) to max 0.28m.")
                scales = (s, s, s)
        if asset is None:
            if p.target_dims_m or p.proxy_dims_m:
                raw_dims = p.target_dims_m or p.proxy_dims_m
            elif p.anchor.mode == "on_surface":
                raw_dims = [0.24, 0.24, 0.32] if p.role == "practical_light" else [0.25, 0.25, 0.25]
            elif p.role == "practical_light":
                pl_l = f"{p.id} {p.label}".lower()
                if any(k in pl_l for k in ("standing", "floor")):
                    raw_dims = [0.35, 0.35, 1.55]
                elif "sconce" in pl_l:
                    raw_dims = [0.16, 0.14, 0.28]
                else:
                    raw_dims = [0.24, 0.24, 0.38]
            elif p.role in ("hero_prop", "dynamic_prop"):
                raw_dims = [0.25, 0.25, 0.25]
            else:
                raw_dims = [0.9, 0.6, 0.75]
            dims = (max(0.04, float(raw_dims[0])), max(0.04, float(raw_dims[1])), max(0.04, float(raw_dims[2])))
            if p.anchor.mode == "on_surface" and p.role in ("hero_prop", "dynamic_prop", "decor", "practical_light", "wall_fixture"):
                dims, capped = _clamp_small_surface_proxy_dims(p.id, p.label, dims)
                if capped:
                    auto_fixes.append(f"Clamped oversized surface proxy '{p.id}' to {[round(v, 3) for v in dims]}m.")
            pole_blob = f"{p.id} {p.label}".lower()
            if any(
                k in pole_blob
                for k in ("iv_pole", "iv pole", "iv_stand", "iv stand", "coat_rack", "coat rack", "mic_stand", "mic stand")
            ) and (dims[0] > 0.12 or dims[1] > 0.12):
                dims = (min(dims[0], 0.12), min(dims[1], 0.12), dims[2])
                auto_fixes.append(f"Capped slender pole/stand proxy '{p.id}' XY footprint to {[round(v, 3) for v in dims]}m.")
            scales = (1.0, 1.0, 1.0)
        asset_info[p.id] = (asset, res_mode, dims, scales)

    # Topological sort for relative_to and on_surface placements (with cycle auto-breaking)
    def _pick_cycle_victim(cycle_ids: list[str]) -> str:
        if len(cycle_ids) <= 1:
            return cycle_ids[0]
        seat_kw = ("chair", "stool", "bench")
        primary_kw = ("table", "desk", "counter", "bar", "booth", "bed", "sofa", "couch", "island")
        for cid in cycle_ids:
            cp = placements_by_id[cid]
            c_blob = f"{cp.id} {cp.label}".lower()
            if any(k in c_blob for k in primary_kw) and not any(sk in c_blob for sk in seat_kw):
                return cid
        for cid in cycle_ids:
            cp = placements_by_id[cid]
            c_blob = f"{cp.id} {cp.label}".lower()
            if cp.role == "furniture" and not any(sk in c_blob for sk in seat_kw):
                return cid
        return cycle_ids[0]

    order: list[PlacementSpec] = []
    max_topo_passes = max(2, len(preprocessed_placements) + 1)
    for _topo_pass in range(max_topo_passes):
        order = []
        visiting: set[str] = set()
        visited: set[str] = set()
        stack: list[str] = []
        broke_cycle = False
        remaining_cycle: str | None = None

        def _visit(pid: str) -> None:
            nonlocal broke_cycle, remaining_cycle
            if broke_cycle or remaining_cycle or pid in visited:
                return
            if pid in visiting:
                cycle_ids = stack[stack.index(pid):]
                cycle_chain = " -> ".join(cycle_ids + [pid])
                if _topo_pass < max_topo_passes - 1:
                    victim_id = _pick_cycle_victim(cycle_ids)
                    orig_p = placements_by_id[victim_id]
                    new_p = copy.copy(orig_p)
                    new_p.anchor = AnchorSpec(
                        mode="floor",
                        x_m=orig_p.anchor.x_m,
                        y_m=orig_p.anchor.y_m,
                        facing=orig_p.anchor.facing or "south",
                    )
                    placements_by_id[victim_id] = new_p
                    for idx_pp, pp_item in enumerate(preprocessed_placements):
                        if pp_item.id == victim_id:
                            preprocessed_placements[idx_pp] = new_p
                            break
                    auto_fixes.append(
                        f"Broke circular anchor dependency ({cycle_chain}) by promoting '{victim_id}' to floor anchor."
                    )
                    broke_cycle = True
                else:
                    remaining_cycle = cycle_chain
                return
            visiting.add(pid)
            stack.append(pid)
            p = placements_by_id[pid]
            dep = None
            if p.anchor.mode == "relative_to":
                dep = p.anchor.target_id
            elif p.anchor.mode == "on_surface":
                dep = p.anchor.parent_id
            if dep and dep in placements_by_id:
                _visit(dep)
            stack.pop()
            visiting.remove(pid)
            visited.add(pid)
            order.append(p)

        for p in preprocessed_placements:
            _visit(p.id)
            if broke_cycle or remaining_cycle:
                break
        if remaining_cycle:
            hard_errors.append(f"Circular anchor dependency: {remaining_cycle}.")
            break
        if not broke_cycle:
            break
    if hard_errors:
        return SolveResult(solved=None, auto_fixes=auto_fixes, warnings=warnings, hard_errors=hard_errors)

    def _resolve_facing_str(facing_str: str, px: float, py: float, default_compass: float = 180.0) -> float:
        low = (facing_str or "").strip().lower()
        if low in COMPASS_MAP:
            return COMPASS_MAP[low]
        if low in entity_lookup:
            tgt = entity_lookup[low]
            return vec_to_compass(tgt["x"] - px, tgt["y"] - py)
        for eid, edata in entity_lookup.items():
            if eid.lower() == low:
                return vec_to_compass(edata["x"] - px, edata["y"] - py)
        return default_compass

    # Pre-compute paired wall sconces/lamps flanking a wall's primary focal anchor
    paired_sconce_offsets: dict[str, float] = {}
    sconces_by_wall: dict[str, list[PlacementSpec]] = {w: [] for w in VALID_WALLS}
    for p in preprocessed_placements:
        if p.anchor.mode == "wall":
            p_l = f"{p.id} {p.label}".lower()
            if any(k in p_l for k in ("sconce", "wall_lamp", "wall lamp", "wall_light", "wall light")):
                sconces_by_wall[p.anchor.wall].append(p)
    for swall, s_list in sconces_by_wall.items():
        if len(s_list) == 2 and wall_focal_anchors.get(swall):
            _prio, f_off, f_w = min(wall_focal_anchors[swall], key=lambda item: item[0])
            s_spans = []
            for sp_item in s_list:
                _a, _rm, (sw_i, sd_i, _sh_i), _sc = asset_info[sp_item.id]
                sow, sod = _oriented_xy_footprint(sw_i, sd_i, WALL_INWARD_COMPASS[swall])
                s_spans.append(sow if swall in ("north", "south") else sod)
            max_sw = max(s_spans)
            step = f_w * 0.5 + 0.30 + max_sw * 0.5
            c_left = f_off - step
            c_right = f_off + step
            if wall_tracker.is_interval_free(swall, c_left - max_sw * 0.5, c_left + max_sw * 0.5, band="upper") and wall_tracker.is_interval_free(
                swall, c_right - max_sw * 0.5, c_right + max_sw * 0.5, band="upper"
            ):
                ordered_pair = sorted(s_list, key=lambda sp_item: sp_item.anchor.offset_along_m)
                paired_sconce_offsets[ordered_pair[0].id] = c_left
                paired_sconce_offsets[ordered_pair[1].id] = c_right

    solved_placements: list[SolvedPlacement] = []
    blinds_by_window: dict[str, SolvedPlacement] = {}
    alcove_band_intervals: dict[tuple[str, str], list[tuple[float, float]]] = {}
    _PASS_THROUGH_ALCOVE_KW = ("foyer", "entry", "vestibule", "doorway", "hallway", "corridor")
    placed_drapes_by_wall: dict[str, int] = {}
    for p in order:
        asset, res_mode, (w, d, h), (sx, sy, sz) = asset_info[p.id]
        front_axis = asset.front_axis if asset else "-Y"
        directional = asset.directional if asset else (p.role == "furniture")
        p_blob = f"{p.id} {p.label}".lower()
        id_head = f"{p.id} {_strip_prepositional_tail(p.label)}".replace("_", " ").lower()
        is_non_exec_furniture = any(
            k in id_head
            for k in (
                "chair",
                "stool",
                "armchair",
                "sofa",
                "bench",
                "console",
                "surveillance",
                "cctv",
                "vanity",
                "makeup",
                "dressing",
                "counter",
                "island",
                "lab bench",
                "workbench",
                "credenza",
                "sideboard",
                "buffet",
                "dining",
                "supper",
                "banquet",
                "conference",
                "coffee",
                "side table",
                "end table",
            )
        )
        is_explicit_desk = re.search(r"\b(?:desk|workstation)\b", id_head) is not None
        is_desk = bool(
            p.role == "furniture"
            and p.anchor.mode != "on_surface"
            and not is_non_exec_furniture
            and (
                is_explicit_desk
                or (asset and asset.category == "table" and "desk" in asset.tags)
            )
        )
        is_major_furniture = p.role == "furniture" and max(w, d) >= 0.42
        bottom_z_off = asset.bottom_z_offset * sz if asset else 0.0

        anchor = p.anchor
        surface_parent_id: str | None = None
        surface_offset_xy: list[float] | None = None
        desired_bottom_z = 0.0
        z = max(0.0, -bottom_z_off)
        compass = 180.0
        is_window_blind = False
        is_drape = False
        placed_drape_wall: str | None = None
        win_op: SolvedOpening | None = None

        eff_anchor_mode = anchor.mode
        if eff_anchor_mode in ("floor", "relative_to") and _is_ceiling_fixture(
            p.id, p.label, asset.filename if asset else ""
        ):
            eff_anchor_mode = "ceiling"
        if eff_anchor_mode == "wall" and anchor.wall in open_walls_set:
            if solid_walls:
                new_wall = solid_walls[0]
                anchor = copy.deepcopy(anchor)
                auto_fixes.append(f"Relocated '{p.id}' from open {anchor.wall} edge to solid {new_wall} wall.")
                anchor.wall = new_wall
            else:
                eff_anchor_mode = "floor"
                compass = WALL_INWARD_COMPASS.get(anchor.wall, 180.0)
                ow, od = _oriented_xy_footprint(w, d, compass)
                x, y = _wall_to_world_xy(anchor.wall, anchor.offset_along_m, max(0.35, anchor.gap_from_wall_m), room_w, room_d)
                x, y, _ = _clamp_box_to_interior(x, y, ow / 2.0, od / 2.0, room_w, room_d, interior_regions)
                x, y, _ = _nudge_out_of_boxes(x, y, ow / 2.0, od / 2.0, door_keepouts, room_w, room_d, interior_regions)
                auto_fixes.append(f"Converted '{p.id}' from open {anchor.wall} edge to interior floor placement.")
        if eff_anchor_mode == "wall":
            wall = anchor.wall
            compass = WALL_INWARD_COMPASS[wall]
            if asset is None and "bunk" in p_blob and d > w and d >= 1.4:
                w, d = d, w
                auto_fixes.append(
                    f"Aligned wall-anchored bunk '{p.id}' lengthwise along {wall} wall ({w:.2f}m x {d:.2f}m)."
                )
            ow, od = _oriented_xy_footprint(w, d, compass)
            along_span = ow if wall in ("north", "south") else od
            inward_dist = (od / 2.0 if wall in ("north", "south") else ow / 2.0) + anchor.gap_from_wall_m
            is_trim = _is_trim_placement(p.id, p.label)
            is_drape = _is_drape_placement(p.id, p.label)
            is_window_blind = _is_window_blind_placement(p.id, p.label, asset.filename if asset else "")
            if is_drape:
                wall_wins = windows_by_wall.get(wall, [])
                max_wall_drapes = 2 * len(wall_wins)
                if not wall_wins or placed_drapes_by_wall.get(wall, 0) >= max_wall_drapes:
                    alt_win_wall = next(
                        (
                            w_k
                            for w_k in VALID_WALLS
                            if w_k != wall
                            and windows_by_wall.get(w_k)
                            and placed_drapes_by_wall.get(w_k, 0) < 2 * len(windows_by_wall[w_k])
                        ),
                        None,
                    )
                    if alt_win_wall is not None:
                        wall = alt_win_wall
                        compass = WALL_INWARD_COMPASS[wall]
                        ow, od = _oriented_xy_footprint(w, d, compass)
                        along_span = ow if wall in ("north", "south") else od
                        inward_dist = (od / 2.0 if wall in ("north", "south") else ow / 2.0) + anchor.gap_from_wall_m
                    elif not wall_wins:
                        auto_fixes.append(
                            f"Dropped stray drapery '{p.id}' because {wall} wall has no window opening."
                        )
                        continue
                    else:
                        auto_fixes.append(
                            f"Dropped excess drapery '{p.id}' on {wall} wall "
                            f"(already has {placed_drapes_by_wall.get(wall, 0)} flanking drapes)."
                        )
                        continue
            if is_window_blind:
                wall_wins = windows_by_wall.get(wall, [])
                win_op: SolvedOpening | None = None
                if wall_wins:
                    win_op = min(wall_wins, key=lambda wo: abs(wo.offset_along_m - anchor.offset_along_m))
                else:
                    all_win_walls = [w_k for w_k, w_list in windows_by_wall.items() if w_list]
                    for cand_w in all_win_walls:
                        if cand_w in f"{p.id} {p.label}".lower():
                            win_op = windows_by_wall[cand_w][0]
                            break
                    if win_op is None and len(all_win_walls) == 1:
                        win_op = windows_by_wall[all_win_walls[0]][0]
                if win_op is None:
                    auto_fixes.append(
                        f"Dropped stray window blind '{p.id}' because {wall} wall has no window opening."
                    )
                    continue
                if win_op.id in blinds_by_window:
                    first_blind = blinds_by_window[win_op.id]
                    fb_axis_x = first_blind.front_axis.strip().upper() in ("+X", "-X")
                    fb_along_idx = 1 if fb_axis_x else 0
                    fb_along = float(first_blind.dims_m[fb_along_idx])
                    if fb_along < 0.85 * win_op.width_m and fb_along > 1e-3:
                        exp_factor = win_op.width_m / fb_along
                        first_blind.dims_m[fb_along_idx] = round(win_op.width_m, 3)
                        first_blind.scale_xyz[fb_along_idx] = round(first_blind.scale_xyz[fb_along_idx] * exp_factor, 4)
                        fb_ent = entity_lookup.get(first_blind.id)
                        if fb_ent:
                            if fb_axis_x:
                                fb_ent["d"] = win_op.width_m
                            else:
                                fb_ent["w"] = win_op.width_m
                            f_ow, f_od = _oriented_xy_footprint(fb_ent["w"], fb_ent["d"], first_blind.compass_deg)
                            fb_ent["ox"], fb_ent["od"] = f_ow, f_od
                    auto_fixes.append(
                        f"Dropped duplicate window blind '{p.id}' on window '{win_op.id}' (covered by '{first_blind.id}')."
                    )
                    continue
                wall = win_op.wall
                compass = WALL_INWARD_COMPASS[wall]
                off = win_op.offset_along_m
                axis_x = front_axis.strip().upper() in ("+X", "-X")
                along_w = d if axis_x else w
                if along_w > win_op.width_m and along_w > 1e-3:
                    w_factor = win_op.width_m / along_w
                    if axis_x:
                        d *= w_factor
                        sy *= w_factor
                    else:
                        w *= w_factor
                        sx *= w_factor
                if h > win_op.height_m and h > 1e-3:
                    h_factor = win_op.height_m / h
                    h *= h_factor
                    sz *= h_factor
                ow, od = _oriented_xy_footprint(w, d, compass)
                along_span = ow if wall in ("north", "south") else od
                inward_dist = (od / 2.0 if wall in ("north", "south") else ow / 2.0) + max(
                    0.02, min(0.06, anchor.gap_from_wall_m)
                )
                x, y = _wall_to_world_xy(wall, off, inward_dist, room_w, room_d)
                desired_bottom_z = round(win_op.sill_z_m + max(0.0, win_op.height_m - h), 3)
                z = max(0.0, desired_bottom_z - bottom_z_off)
                auto_fixes.append(f"Snapped window blind '{p.id}' onto window '{win_op.id}' on {wall} wall.")
            else:
                is_art_mirror = any(k in p_blob for k in ("mirror", "painting", "portrait", "poster", "wall art", "wall_art", "picture frame", "framed"))
                is_sconce = not any(k in p_blob for k in _ELECTRICAL_CONTROL_KW) and any(
                    k in p_blob for k in ("sconce", "wall_lamp", "wall lamp", "wall_light", "wall light")
                )
                is_upper_fixture = (
                    not is_trim
                    and not is_drape
                    and (
                        is_art_mirror
                        or is_sconce
                        or any(k in p_blob for k in ("clock", "plaque", "sign"))
                        or (
                            p.role in ("wall_fixture", "practical_light", "decor")
                            and (anchor.z_from_floor_m >= 0.85 or (anchor.z_from_floor_m <= 0.10 and h <= 1.15))
                        )
                    )
                )
                wall_band = "upper" if is_upper_fixture else ("floor" if (anchor.z_from_floor_m + h) <= 1.15 else "both")
                is_hood = any(
                    k in p_blob
                    for k in ("exhaust hood", "exhaust_hood", "range hood", "range_hood", "vent hood", "vent_hood", "hood vent", "hood_vent")
                )
                if anchor.z_from_floor_m > 0.10:
                    wall_z0 = anchor.z_from_floor_m
                elif is_sconce:
                    wall_z0 = max(1.45, min(room_h - h - 0.15, 1.75 - h * 0.5))
                elif is_art_mirror:
                    wall_z0 = max(0.95, min(room_h - h - 0.15, 1.52 - h * 0.5))
                elif is_upper_fixture:
                    wall_z0 = 1.15
                else:
                    wall_z0 = 0.0
                wall_z_range = (wall_z0, wall_z0 + max(0.05, h))
                desired_off = paired_sconce_offsets.get(p.id, anchor.offset_along_m)
                if is_trim:
                    off = anchor.offset_along_m
                    x, y = _wall_to_world_xy(wall, off, inward_dist, room_w, room_d)
                else:
                    recessed_alcove: SolvedAlcove | None = None
                    if not is_drape:
                        for alc in solved_alcoves:
                            if alc.wall != wall:
                                continue
                            if any(kw in alc.id.lower() for kw in _PASS_THROUGH_ALCOVE_KW):
                                continue
                            if abs(desired_off - alc.offset_along_m) > alc.width_m * 0.5:
                                continue
                            if along_span > alc.width_m - 0.02:
                                continue
                            if (anchor.z_from_floor_m + h) > alc.height_m + 0.05:
                                continue
                            half_slack = max(0.0, (alc.width_m - along_span) * 0.5 - 0.02)
                            cand_off = max(
                                alc.offset_along_m - half_slack,
                                min(alc.offset_along_m + half_slack, desired_off),
                            )
                            a0 = cand_off - along_span * 0.5
                            a1 = cand_off + along_span * 0.5
                            bands = ("floor", "upper") if wall_band == "both" else (wall_band,)
                            blocked = False
                            for bname in bands:
                                for e0, e1 in alcove_band_intervals.get((alc.id, bname), ()):
                                    if a0 < e1 - 1e-3 and a1 > e0 + 1e-3:
                                        blocked = True
                                        break
                                if blocked:
                                    break
                            if not blocked:
                                for bname in bands:
                                    alcove_band_intervals.setdefault((alc.id, bname), []).append((a0, a1))
                                off = cand_off
                                x, y = _wall_to_world_xy(wall, off, inward_dist - alc.depth_m, room_w, room_d)
                                recessed_alcove = alc
                                auto_fixes.append(
                                    f"Recessed wall item '{p.id}' inside alcove '{alc.id}' on {wall} wall."
                                )
                                break
                    if recessed_alcove is None:
                        drape_max_slide = 0.50 if is_drape else None
                        off, moved, fit_ok = wall_tracker.place_disjoint(
                            wall, desired_off, along_span, f"prop:{p.id}", band=wall_band, max_slide_m=drape_max_slide, z_range=wall_z_range
                        )
                        if not fit_ok and along_span > 0.55:
                            # Progressively shrink along-wall span (keeping >= 0.95m for built-in storage) to stay flush on wall
                            is_wall_storage = any(
                                k in p_blob for k in ("credenza", "sideboard", "buffet", "bookcase", "bookshelf", "cabinet", "dresser", "bar")
                            )
                            min_keep = 0.95 if is_wall_storage else 0.50
                            shrink_candidates = (0.80, 0.70, 0.60) if is_wall_storage else (0.80,)
                            for factor in shrink_candidates:
                                shrunk_span = along_span * factor
                                if shrunk_span < min_keep:
                                    continue
                                off, moved, fit_ok = wall_tracker.place_disjoint(wall, desired_off, shrunk_span, f"prop:{p.id}", band=wall_band, z_range=wall_z_range)
                                if fit_ok:
                                    if front_axis.strip().upper() in ("+X", "-X"):
                                        d *= factor
                                        sy *= factor
                                    else:
                                        w *= factor
                                        sx *= factor
                                    along_span = shrunk_span
                                    auto_fixes.append(
                                        f"Scaled wall item '{p.id}' width to {int(round(factor * 100))}% to fit {wall} wall cleanly."
                                    )
                                    break
                        if fit_ok:
                            if moved or (p.id in paired_sconce_offsets and abs(off - anchor.offset_along_m) > 0.05):
                                msg = (
                                    f"Centered paired sconce '{p.id}' on {wall} wall at {off:.2f}m."
                                    if p.id in paired_sconce_offsets
                                    else f"Slid wall item '{p.id}' along {wall} wall to {off:.2f}m to clear collision."
                                )
                                auto_fixes.append(msg)
                            x, y = _wall_to_world_xy(wall, off, inward_dist, room_w, room_d)
                        elif p.role == "furniture":
                            # Move furniture inward off congested wall so _resolve_floor_overlaps separates it cleanly
                            eff_anchor_mode = "floor"
                            x, y = _wall_to_world_xy(wall, off, inward_dist + 0.65, room_w, room_d)
                            x, y, _ = _clamp_box_to_interior(x, y, ow * 0.5, od * 0.5, room_w, room_d, interior_regions)
                            x, y, _ = _nudge_out_of_boxes(x, y, ow * 0.5, od * 0.5, door_keepouts, room_w, room_d, interior_regions)
                            if anchor.z_from_floor_m > 0.15:
                                if asset is None and h <= 0.25:
                                    h = round(min(1.10, anchor.z_from_floor_m + h), 3)
                                    auto_fixes.append(
                                        f"Converted floating wall shelf '{p.id}' into grounded console (h={h:.2f}m) off congested {wall} wall."
                                    )
                                else:
                                    auto_fixes.append(f"Grounded '{p.id}' moved inward off congested {wall} wall.")
                                desired_bottom_z = 0.0
                                z = max(0.0, -bottom_z_off)
                            else:
                                auto_fixes.append(f"Moved '{p.id}' inward off congested {wall} wall.")
                        else:
                            # Try placing non-furniture wall item on an adjacent free wall (preserving its vertical band)
                            placed_alt = False
                            for alt_wall in (() if is_hood else VALID_WALLS):
                                if alt_wall == wall:
                                    continue
                                if is_drape:
                                    alt_wins = windows_by_wall.get(alt_wall, [])
                                    if not alt_wins or placed_drapes_by_wall.get(alt_wall, 0) >= 2 * len(alt_wins):
                                        continue
                                alt_compass = WALL_INWARD_COMPASS[alt_wall]
                                aow, aod = _oriented_xy_footprint(w, d, alt_compass)
                                aspan = aow if alt_wall in ("north", "south") else aod
                                if is_drape:
                                    alt_win = windows_by_wall[alt_wall][0]
                                    flank_dist = alt_win.width_m * 0.5 + aspan * 0.5 + 0.15
                                    aoff, _amoved, afit = 0.0, False, False
                                    for flank_sign in (-1.0, 1.0):
                                        cand_off = alt_win.offset_along_m + flank_sign * flank_dist
                                        aoff, _amoved, afit = wall_tracker.place_disjoint(
                                            alt_wall, cand_off, aspan, f"prop:{p.id}", band=wall_band, max_slide_m=0.50, z_range=wall_z_range
                                        )
                                        if afit:
                                            break
                                else:
                                    aoff, _amoved, afit = wall_tracker.place_disjoint(alt_wall, 0.0, aspan, f"prop:{p.id}", band=wall_band, z_range=wall_z_range)
                                if afit:
                                    wall = alt_wall
                                    off = aoff
                                    along_span = aspan
                                    compass = alt_compass
                                    ainward = (aod / 2.0 if alt_wall in ("north", "south") else aow / 2.0) + anchor.gap_from_wall_m
                                    inward_dist = ainward
                                    x, y = _wall_to_world_xy(alt_wall, aoff, ainward, room_w, room_d)
                                    placed_alt = True
                                    auto_fixes.append(f"Relocated wall item '{p.id}' from full {anchor.wall} wall to {alt_wall} wall.")
                                    break
                            if not placed_alt:
                                if is_drape:
                                    auto_fixes.append(f"Dropped excess drapery '{p.id}' (no free window flank available).")
                                    continue
                                wall_tracker.reserve_fixed(wall, off, along_span, f"prop:{p.id}", band=wall_band, z_range=wall_z_range)
                                x, y = _wall_to_world_xy(wall, off, inward_dist, room_w, room_d)

                if eff_anchor_mode == "wall" and (is_upper_fixture or p.role == "wall_fixture" or anchor.z_from_floor_m > 0.0):
                    eff_z = anchor.z_from_floor_m
                    if not is_trim and not is_drape:
                        if is_sconce:
                            center_z = eff_z + h * 0.5
                            if eff_z <= 0.10 or center_z < 1.40 or center_z > 2.15:
                                eff_z = max(1.45, min(room_h - h - 0.15, 1.75 - h * 0.5))
                                auto_fixes.append(f"Set wall sconce '{p.id}' to standard mounting height ({eff_z + h * 0.5:.2f}m center).")
                        elif is_art_mirror:
                            center_z = eff_z + h * 0.5
                            if eff_z <= 0.10 or center_z > room_h - 0.15:
                                eff_z = max(0.95, min(room_h - h - 0.15, 1.52 - h * 0.5))
                                auto_fixes.append(f"Set mirror/art '{p.id}' to eye-level height ({eff_z + h * 0.5:.2f}m center).")
                        # Enforce vertical clearance above overlapping credenza/mantel on same wall
                        pad_above = 0.10 if (is_art_mirror or is_sconce) else 0.0
                        fx_a, fx_b = off - along_span * 0.5, off + along_span * 0.5
                        for ba, bb, btop in wall_below_tops.get(wall, []):
                            if fx_a < bb and fx_b > ba and 0.25 < btop < 1.45:
                                min_clear_z = min(room_h - h - 0.10, btop + pad_above)
                                if eff_z < min_clear_z - 1e-3:
                                    eff_z = min_clear_z
                                    if pad_above > 0.0:
                                        auto_fixes.append(f"Raised wall item '{p.id}' clear (+{pad_above:.2f}m) above furniture below.")
                                    else:
                                        auto_fixes.append(f"Aligned wall item '{p.id}' flush above furniture below.")
                    desired_bottom_z = round(max(0.0, min(room_h - h - 0.05, eff_z)), 3)
                    z = max(0.0, desired_bottom_z - bottom_z_off)
                if (
                    eff_anchor_mode == "wall"
                    and not is_trim
                    and recessed_alcove is None
                    and wall in wall_wainscot_profile
                ):
                    w_depth, w_height = wall_wainscot_profile[wall]
                    if desired_bottom_z < w_height - 0.01:
                        x, y = _wall_to_world_xy(wall, off, inward_dist + w_depth, room_w, room_d)
                if wall_band == "floor" and not is_trim and eff_anchor_mode == "wall":
                    wall_below_tops[wall].append((off - along_span * 0.5, off + along_span * 0.5, desired_bottom_z + h))
                if is_drape and eff_anchor_mode == "wall":
                    placed_drape_wall = wall

        elif anchor.mode == "on_surface":
            parent = entity_lookup.get(anchor.parent_id)
            if parent is None:
                warnings.append(f"Surface parent '{anchor.parent_id}' not found for '{p.id}'; placing on floor.")
                x, y = 0.0, 0.0
                compass = 180.0
            else:
                surface_parent_id = anchor.parent_id
                pw, pd = parent["ox"], parent["od"]
                prop_rx = min(w / 2.0, pw * 0.35)
                prop_ry = min(d / 2.0, pd * 0.35)
                max_dx = max(0.0, pw / 2.0 - max(0.04, prop_rx))
                max_dy = max(0.0, pd / 2.0 - max(0.04, prop_ry))
                region_offsets = {
                    "center": (0.0, 0.0),
                    "left": (-max_dx * 0.65, 0.0),
                    "right": (max_dx * 0.65, 0.0),
                    "front": (0.0, -max_dy * 0.60),
                    "back": (0.0, max_dy * 0.60),
                    "front_left": (-max_dx * 0.60, -max_dy * 0.55),
                    "front_right": (max_dx * 0.60, -max_dy * 0.55),
                    "back_left": (-max_dx * 0.60, max_dy * 0.55),
                    "back_right": (max_dx * 0.60, max_dy * 0.55),
                }
                base_dx, base_dy = region_offsets.get(anchor.region, (0.0, 0.0))
                raw_dx = base_dx + anchor.offset_xy[0]
                raw_dy = base_dy + anchor.offset_xy[1]
                clamped_dx = max(-max_dx, min(max_dx, raw_dx))
                clamped_dy = max(-max_dy, min(max_dy, raw_dy))
                if abs(clamped_dx - raw_dx) > 1e-3 or abs(clamped_dy - raw_dy) > 1e-3:
                    auto_fixes.append(f"Clamped on_surface prop '{p.id}' inside '{anchor.parent_id}' bounds.")
                surface_offset_xy = [round(clamped_dx, 3), round(clamped_dy, 3)]
                x = parent["x"] + clamped_dx
                y = parent["y"] + clamped_dy
                desired_bottom_z = round(parent["top_z"], 3)
                z = desired_bottom_z - bottom_z_off
                compass = parent["compass_deg"]

        elif anchor.mode == "relative_to":
            tgt = entity_lookup.get(anchor.target_id)
            if tgt is None:
                warnings.append(f"Target '{anchor.target_id}' not found for '{p.id}'; placing on floor.")
                x, y = anchor.x_m, anchor.y_m
                compass = _resolve_facing_str(anchor.facing, x, y, 180.0)
            else:
                tx, ty = tgt["x"], tgt["y"]
                tfx, tfy = compass_to_vec(tgt["compass_deg"])
                # Target right vector (clockwise 90 deg from forward)
                trx, rty = (tfy, -tfx)
                rel = anchor.relation
                dist = max(0.05, anchor.distance_m)
                lat = anchor.lateral_offset_m
                # Compute offset along target local frame
                if rel in ("in_front_of", "across_from"):
                    fwd_sign = 1.0
                    span_t = tgt["od"] * 0.5 if abs(tfy) >= abs(tfx) else tgt["ox"] * 0.5
                    span_p = d * 0.5
                elif rel == "behind":
                    fwd_sign = -1.0
                    span_t = tgt["od"] * 0.5 if abs(tfy) >= abs(tfx) else tgt["ox"] * 0.5
                    span_p = d * 0.5
                elif rel == "right_of":
                    fwd_sign = 0.0
                    lat = abs(dist) + tgt["ox"] * 0.5 + w * 0.5
                    span_t = 0.0
                    span_p = 0.0
                else:  # left_of
                    fwd_sign = 0.0
                    lat = -(abs(dist) + tgt["ox"] * 0.5 + w * 0.5)
                    span_t = 0.0
                    span_p = 0.0

                step_fwd = fwd_sign * (span_t + span_p + dist) if fwd_sign != 0.0 else 0.0
                x = tx + tfx * step_fwd + trx * lat
                y = ty + tfy * step_fwd + rty * lat

                f_low = (anchor.facing or "toward_target").strip().lower()
                is_seat_around_table = any(k in f"{p.id} {p.label}".lower() for k in ("chair", "stool", "armchair", "bench")) and tgt.get("kind") in ("furniture", "arch")
                if f_low == "toward_target" or (is_seat_around_table and tgt.get("id_hint", "") in ("table", "desk") and f_low in ("", "south", "north", "east", "west") and rel in ("in_front_of", "behind", "left_of", "right_of", "across_from")):
                    compass = vec_to_compass(tx - x, ty - y)
                elif f_low == "opposite_target":
                    compass = (tgt["compass_deg"] + 180.0) % 360.0
                elif f_low == "same_as_target":
                    compass = tgt["compass_deg"]
                else:
                    compass = _resolve_facing_str(anchor.facing, x, y, vec_to_compass(tx - x, ty - y))

                if is_major_furniture or directional:
                    compass = snap_cardinal_compass(compass)
                if p.id in swapped_90_ids:
                    compass = (compass + 90.0) % 360.0
                ow, od = _oriented_xy_footprint(w, d, compass)
                x, y, clamped = _clamp_box_to_interior(x, y, ow / 2.0, od / 2.0, room_w, room_d, interior_regions)
                if clamped:
                    auto_fixes.append(f"Clamped '{p.id}' inside room bounds.")
                x, y, nudged = _nudge_out_of_boxes(x, y, ow / 2.0, od / 2.0, door_keepouts, room_w, room_d, interior_regions)
                if nudged:
                    auto_fixes.append(f"Nudged '{p.id}' out of doorway clearance.")

        elif eff_anchor_mode == "ceiling":
            if anchor.mode == "relative_to" and anchor.target_id in entity_lookup:
                tgt = entity_lookup[anchor.target_id]
                x, y = tgt["x"], tgt["y"]
                compass = tgt["compass_deg"]
            else:
                x, y = anchor.x_m, anchor.y_m
                compass = _resolve_facing_str(anchor.facing, x, y, 180.0)
            ow, od = _oriented_xy_footprint(w, d, compass)
            x, y, _ = _clamp_box_to_interior(x, y, ow / 2.0, od / 2.0, room_w, room_d, interior_regions)
            ceil_blob = f"{p.id} {p.label} {asset.filename if asset else ''}".lower()
            if any(k in ceil_blob for k in ("pendant", "chandelier")):
                desired_bottom_z = round(max(2.10, room_h - 0.55 - h), 3)
            elif "hood" in ceil_blob:
                desired_bottom_z = round(max(1.85, min(room_h - h - 0.05, 2.05)), 3)
            else:
                desired_bottom_z = round(max(2.05, room_h - h - 0.03), 3)
            z = desired_bottom_z - bottom_z_off
            auto_fixes.append(f"Mounted ceiling fixture '{p.id}' at Z={desired_bottom_z:.2f}m instead of floor.")

        else:  # floor
            if (
                abs(anchor.x_m) < 1e-4
                and abs(anchor.y_m) < 1e-4
                and (anchor.gap_from_wall_m > 0.20 or abs(anchor.offset_along_m) > 1e-3)
            ):
                x, y = _wall_to_world_xy(
                    anchor.wall,
                    anchor.offset_along_m,
                    max(0.35, anchor.gap_from_wall_m),
                    room_w,
                    room_d,
                )
                is_seating_item = any(k in p_blob for k in ("chair", "armchair", "sofa", "stool", "bench"))
                if is_seating_item and anchor.wall in fireplace_walls:
                    compass = (WALL_INWARD_COMPASS[anchor.wall] + 180.0) % 360.0
                else:
                    compass = WALL_INWARD_COMPASS[anchor.wall]
                auto_fixes.append(
                    f"Resolved wall-offset floor anchor for '{p.id}' ({anchor.wall} wall, gap={anchor.gap_from_wall_m:.2f}m, off={anchor.offset_along_m:.2f}m)."
                )
            else:
                x, y = anchor.x_m, anchor.y_m
                compass = _resolve_facing_str(anchor.facing, x, y, 180.0)
            if is_major_furniture or directional:
                compass = snap_cardinal_compass(compass)
            if p.id in swapped_90_ids:
                compass = (compass + 90.0) % 360.0
            ow, od = _oriented_xy_footprint(w, d, compass)
            x, y, clamped = _clamp_box_to_interior(x, y, ow / 2.0, od / 2.0, room_w, room_d, interior_regions)
            if clamped:
                auto_fixes.append(f"Clamped floor item '{p.id}' inside room bounds.")
            if not _is_flat_rug_info(p.id, p.label, h):
                x, y, nudged = _nudge_out_of_boxes(x, y, ow / 2.0, od / 2.0, door_keepouts, room_w, room_d, interior_regions)
                if nudged:
                    auto_fixes.append(f"Nudged floor item '{p.id}' out of doorway clearance.")

        ow, od = _oriented_xy_footprint(w, d, compass)
        yaw = compass_to_blender_yaw(compass, front_axis)
        top_z = desired_bottom_z + h
        solved_placements.append(
            SolvedPlacement(
                id=p.id,
                label=p.label if p.label.strip() else p.id,
                role=p.role,
                asset_id=asset.filename if asset else None,
                resolution_mode=res_mode,
                proxy_shape=p.proxy_shape,
                location_xyz=[round(x, 3), round(y, 3), round(z, 3)],
                dims_m=[round(w, 3), round(d, 3), round(h, 3)],
                scale_xyz=[round(sx, 4), round(sy, 4), round(sz, 4)],
                compass_deg=round(compass, 2),
                yaw_deg=round(yaw, 2),
                front_axis=front_axis,
                directional=directional,
                is_desk=is_desk,
                is_movable_prop=p.is_movable_prop,
                prop_id=p.prop_id,
                series_persists=p.series_persists,
                material_tint=p.material_tint,
                surface_parent_id=surface_parent_id,
                surface_offset_xy=surface_offset_xy,
                top_surface_z=round(top_z, 3),
                bottom_z_offset=round(bottom_z_off, 4),
                desired_bottom_z=desired_bottom_z,
                anchor_mode=eff_anchor_mode,
            )
        )
        if is_window_blind and win_op is not None:
            blinds_by_window[win_op.id] = solved_placements[-1]
        if is_drape and placed_drape_wall is not None:
            placed_drapes_by_wall[placed_drape_wall] = placed_drapes_by_wall.get(placed_drape_wall, 0) + 1
        entity_lookup[p.id] = {
            "x": x,
            "y": y,
            "z": z,
            "w": w,
            "d": d,
            "h": h,
            "ox": ow,
            "od": od,
            "compass_deg": compass,
            "top_z": top_z,
            "kind": p.role,
            "anchor_mode": eff_anchor_mode,
            "id_hint": "table" if any(k in f"{p.id} {p.label}".lower() for k in ("table", "desk")) else "",
        }
        if eff_anchor_mode == "wall" and not _is_trim_placement(p.id, p.label) and z < 1.2:
            static_obstacles.append((p.id, x, y, ow * 0.5, od * 0.5))

    # Separate overlapping floor furniture AABBs (against each other + static obstacles) and rebuild solid_boxes
    auto_fixes.extend(
        _resolve_floor_overlaps(
            solved_placements,
            entity_lookup,
            door_keepouts,
            room_w,
            room_d,
            interior_regions,
            static_obstacles=static_obstacles,
        )
    )
    auto_fixes.extend(
        _enforce_seating_ergonomics(
            solved_placements,
            placements_by_id,
            entity_lookup,
            solved_arch,
            door_keepouts,
            room_w,
            room_d,
            interior_regions,
            window_intervals_by_wall=window_intervals_by_wall,
        )
    )
    auto_fixes.extend(_resolve_surface_overlaps(solved_placements, entity_lookup))
    solved_rugs = _synthesize_area_rugs(
        solved_placements,
        entity_lookup,
        door_keepouts,
        room_w,
        room_d,
        asdict(blueprint.room.palette),
    )
    for sp in solved_placements:
        if sp.role == "furniture" and sp.surface_parent_id is None and sp.anchor_mode != "ceiling" and not _is_flat_rug_placement(sp):
            ent = entity_lookup.get(sp.id)
            if ent:
                solid_boxes.append((ent["x"] - ent["ox"] / 2.0, ent["x"] + ent["ox"] / 2.0, ent["y"] - ent["od"] / 2.0, ent["y"] + ent["od"] / 2.0))

    # 5. Action Zones (including auto-synthesis for any missing SetSpec zones)
    zones_in = list(working_zones)
    existing_zids = {z.id for z in zones_in}
    for sz in spec.get("zones") or []:
        if not isinstance(sz, dict):
            continue
        sz_id = str(sz.get("id") or "").strip()
        if sz_id and sz_id not in existing_zids:
            posture = str(sz.get("posture") or "standing").strip().lower()
            facing = str(sz.get("facing") or "south").strip().lower()
            wall = str(sz.get("wall") or "").strip().lower()
            anchor_dict = {"mode": "wall", "wall": wall, "gap_from_wall_m": 0.6} if wall in VALID_WALLS else {"mode": "floor", "x_m": 0.0, "y_m": 0.0}
            zones_in.append(
                ActionZoneSpec.from_dict(
                    {
                        "id": sz_id,
                        "posture": posture,
                        "facing": facing,
                        "anchor": anchor_dict,
                        "archetype_tags": ["seated_actor"] if posture == "seated" else ["standing_actor"],
                    }
                )
            )
            existing_zids.add(sz_id)
            auto_fixes.append(f"Auto-synthesized missing SetSpec action zone '{sz_id}'.")

    solved_zones: list[SolvedActionZone] = []
    for z in zones_in:
        chair_obj_name: str | None = None
        surface_obj_name: str | None = None
        seat_pan_z: float | None = None

        if z.chair_id and z.chair_id in entity_lookup:
            ch = entity_lookup[z.chair_id]
            zx, zy = ch["x"], ch["y"]
            zz = 0.0
            facing_deg = ch["compass_deg"]
            chair_obj_name = z.chair_id
            seat_pan_z = round(min(0.52, max(0.42, ch["h"] * 0.50)), 3)
        elif z.anchor.mode == "relative_to" and z.anchor.target_id in entity_lookup:
            tgt = entity_lookup[z.anchor.target_id]
            tx, ty = tgt["x"], tgt["y"]
            tfx, tfy = compass_to_vec(tgt["compass_deg"])
            trx, try_ = (tfy, -tfx)
            rel = (z.anchor.relation or "in_front_of").strip().lower()
            if rel == "behind":
                dx_u, dy_u = -tfx, -tfy
            elif rel == "left_of":
                dx_u, dy_u = -trx, -try_
            elif rel == "right_of":
                dx_u, dy_u = trx, try_
            else:
                dx_u, dy_u = tfx, tfy
            dist = max(0.45, z.anchor.distance_m)
            z_margin = max(0.35, z.footprint_radius * 0.5)

            def _cand_xy(ux: float, uy: float) -> tuple[float, float]:
                half_ext = abs(ux) * tgt["ox"] * 0.5 + abs(uy) * tgt["od"] * 0.5
                return (tx + ux * (half_ext + dist), ty + uy * (half_ext + dist))

            def _in_clear_interior(px: float, py: float) -> bool:
                cx, cy, clamped = _clamp_box_to_interior(
                    px, py, 0.0, 0.0, room_w, room_d, interior_regions, margin=z_margin
                )
                return not clamped and math.hypot(cx - px, cy - py) <= 1e-3

            zx, zy = _cand_xy(dx_u, dy_u)
            used_fallback = False
            if not _in_clear_interior(zx, zy):
                rc_len = math.hypot(-tx, -ty)
                center_dir = (-tx / rc_len, -ty / rc_len) if rc_len > 1e-4 else (tfx, tfy)
                for fx_u, fy_u in ((-dx_u, -dy_u), (tfx, tfy), center_dir):
                    cx, cy = _cand_xy(fx_u, fy_u)
                    if _in_clear_interior(cx, cy):
                        zx, zy = cx, cy
                        used_fallback = True
                        auto_fixes.append(
                            f"Flipped relative_to zone '{z.id}' inward from wall to stay clear of room bounds."
                        )
                        break
            zz = 0.0
            default_facing = vec_to_compass(tx - zx, ty - zy) if used_fallback else ((tgt["compass_deg"] + 180.0) % 360.0)
            facing_deg = default_facing if used_fallback else _resolve_facing_str(z.facing, zx, zy, default_facing)
        elif z.anchor.mode == "wall":
            zx, zy = _wall_to_world_xy(z.anchor.wall, z.anchor.offset_along_m, max(0.55, z.anchor.gap_from_wall_m), room_w, room_d)
            zz = 0.0
            facing_deg = _resolve_facing_str(z.facing, zx, zy, WALL_INWARD_COMPASS[z.anchor.wall])
        else:
            zx, zy = z.anchor.x_m, z.anchor.y_m
            zz = 0.0
            facing_deg = _resolve_facing_str(z.facing, zx, zy, 180.0)

        if z.surface_id and z.surface_id in entity_lookup:
            surface_obj_name = z.surface_id

        # Clamp zone inside room/alcove bounds; nudge standing zones out of solid furniture
        rad = z.footprint_radius * 0.65
        zx, zy, z_clamped = _clamp_box_to_interior(zx, zy, rad, rad, room_w, room_d, interior_regions, margin=0.20)
        if z_clamped:
            auto_fixes.append(f"Clamped action zone '{z.id}' inside room bounds.")
        if z.posture != "seated" and chair_obj_name is None:
            zx, zy, z_nudged = _nudge_out_of_boxes(zx, zy, rad, rad, solid_boxes, room_w, room_d, interior_regions)
            if z_nudged:
                auto_fixes.append(f"Nudged standing zone '{z.id}' clear of solid furniture.")

        solved_zones.append(
            SolvedActionZone(
                id=z.id,
                posture=z.posture,
                archetype_tags=list(z.archetype_tags),
                location_xyz=[round(zx, 3), round(zy, 3), round(zz, 3)],
                facing_deg=round(facing_deg % 360.0, 2),
                chair_object=chair_obj_name,
                surface_object=surface_obj_name,
                seat_pan_z=seat_pan_z,
                footprint_radius=round(z.footprint_radius, 3),
                aliases=list(z.aliases),
            )
        )

    # 5a. Ensure enough seated action zones exist for required compatible_archetypes
    compat_archs = [str(a).strip() for a in (spec.get("compatible_archetypes") or []) if str(a).strip()]
    if compat_archs:
        manifest_path = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "..", "archetype_manifest.json")
        )
        if os.path.isfile(manifest_path):
            try:
                with open(manifest_path, "r", encoding="utf-8") as mf:
                    manifest = json.load(mf)
            except Exception:
                manifest = {}
            req_seated = 0
            for arch_id in compat_archs:
                arch = manifest.get(arch_id)
                if not isinstance(arch, dict):
                    continue
                cnt = sum(
                    1
                    for req in (arch.get("zone_requirements") or [])
                    if isinstance(req, dict) and str(req.get("posture") or "").strip().lower() == "seated"
                )
                req_seated = max(req_seated, cnt)
            bound_chairs = {z.chair_object for z in solved_zones if z.chair_object}
            seated_count = sum(1 for z in solved_zones if z.posture == "seated" or z.chair_object is not None)
            existing_zone_ids = {z.id for z in solved_zones}
            if seated_count < req_seated:
                seat_kw = ("chair", "armchair", "stool", "sofa", "couch", "bench", "settee", "recliner")
                seat_ex = ("table", "desk", "cart", "lamp", "rack")
                for sp in solved_placements:
                    if seated_count >= req_seated:
                        break
                    if sp.role != "furniture" or sp.surface_parent_id is not None or sp.id in bound_chairs:
                        continue
                    ent = entity_lookup.get(sp.id)
                    if ent is None or ent.get("anchor_mode", "floor") == "ceiling":
                        continue
                    sp_blob = f"{sp.id} {_strip_prepositional_tail(sp.label)}".lower()
                    if any(k in sp_blob for k in seat_kw) and not any(k in sp_blob for k in seat_ex):
                        zid = f"{sp.id}_zone"
                        if zid in existing_zone_ids:
                            suffix = 2
                            while f"{zid}_{suffix}" in existing_zone_ids:
                                suffix += 1
                            zid = f"{zid}_{suffix}"
                        solved_zones.append(
                            SolvedActionZone(
                                id=zid,
                                posture="seated",
                                archetype_tags=[
                                    "single_seated",
                                    "two_shot_seated",
                                    "face_to_face_OTS_2P",
                                    "interior_standing",
                                ],
                                location_xyz=[round(ent["x"], 3), round(ent["y"], 3), 0.0],
                                facing_deg=round(ent["compass_deg"] % 360.0, 2),
                                chair_object=sp.id,
                                surface_object=None,
                                seat_pan_z=round(min(0.52, max(0.42, ent["h"] * 0.50)), 3),
                                footprint_radius=0.55,
                                aliases=[zid],
                            )
                        )
                        bound_chairs.add(sp.id)
                        existing_zone_ids.add(zid)
                        seated_count += 1
                        auto_fixes.append(
                            f"Bound unbound chair '{sp.id}' as seated action zone '{zid}' to satisfy compatible_archetypes."
                        )

    # 5b. 2D Walkability BFS + Actor-handedness Hero Prop Slot checks
    walk_fixes, walk_warnings = _check_and_repair_walkability(
        solved_openings,
        solved_zones,
        solved_placements,
        entity_lookup,
        solved_arch,
        door_keepouts,
        room_w,
        room_d,
        interior_regions,
    )
    auto_fixes.extend(walk_fixes)
    warnings.extend(walk_warnings)

    if spec.get("hero_props") and spec.get("zones"):
        slot_exps = build_slot_expectations(spec)
        if slot_exps:
            slot_pos: dict[str, tuple[float, float]] = {}
            for sp in solved_placements:
                xy = (float(sp.location_xyz[0]), float(sp.location_xyz[1]))
                for key in (sp.id, sp.id.upper(), (sp.prop_id or "").lstrip("$"), (sp.prop_id or "").lstrip("$").upper()):
                    if key:
                        slot_pos[key] = xy
            warnings.extend(evaluate_slot_expectations(slot_exps, slot_pos))

    # 6. Practical lights (clamped strictly inside room & clear of surfaces/walls)
    solved_practicals: list[SolvedPracticalLight] = []
    for pl in working_practicals:
        if pl.anchor_placement_id and pl.anchor_placement_id in entity_lookup:
            ent = entity_lookup[pl.anchor_placement_id]
            lx = ent["x"]
            ly = ent["y"]
            if ent.get("anchor_mode") == "ceiling":
                lz = max(0.35, min(room_h - 0.18, ent["top_z"] - ent["h"] - 0.20))
            else:
                lz = max(0.35, min(room_h - 0.18, ent["top_z"] + 0.12))
        else:
            lx, ly, lz = pl.x_m, pl.y_m, pl.z_m
        lx_c = max(-room_w / 2.0 + 0.25, min(room_w / 2.0 - 0.25, lx))
        ly_c = max(-room_d / 2.0 + 0.25, min(room_d / 2.0 - 0.25, ly))
        lz_c = max(0.35, min(room_h - 0.18, lz))
        if abs(lx_c - lx) > 1e-3 or abs(ly_c - ly) > 1e-3 or abs(lz_c - lz) > 1e-3:
            auto_fixes.append(f"Clamped practical light '{pl.id}' inside safe room bounds.")
        solved_practicals.append(
            SolvedPracticalLight(
                id=pl.id,
                kind=pl.kind,
                location_xyz=[round(lx_c, 3), round(ly_c, 3), round(lz_c, 3)],
                color_temp_k=pl.color_temp_k,
                intensity=pl.intensity,
            )
        )

    lighting_state_configs = _normalize_lighting_states(
        blueprint.lighting.lighting_states or spec.get("lighting_states"),
        default_tod=blueprint.lighting.time_of_day,
    )

    solved = SolvedBlueprint(
        schema_version=2,
        set_id=blueprint.set_id,
        dimensions_m=[round(room_w, 3), round(room_d, 3), round(room_h, 3)],
        ceiling_type=ceiling_type,
        palette=asdict(blueprint.room.palette),
        alcoves=solved_alcoves,
        openings=solved_openings,
        architecture_modules=solved_arch,
        placements=solved_placements,
        action_zones=solved_zones,
        lighting={
            "preset": blueprint.lighting.preset,
            "time_of_day": blueprint.lighting.time_of_day,
            "contrast_ratio": blueprint.lighting.contrast_ratio,
            "key_direction": blueprint.lighting.key_direction,
            "color_temp_k": blueprint.lighting.color_temp_k,
            "lighting_states": list(blueprint.lighting.lighting_states),
            "lighting_state_configs": lighting_state_configs,
        },
        practicals=solved_practicals,
        rugs=solved_rugs,
        solver_warnings=list(warnings),
        enclosure_type=enclosure_type,
        open_walls=open_walls,
        parapet_height_m=round(parapet_h, 3),
        wings=solved_wings,
    )
    return SolveResult(solved=solved, auto_fixes=auto_fixes, warnings=warnings, hard_errors=hard_errors)
