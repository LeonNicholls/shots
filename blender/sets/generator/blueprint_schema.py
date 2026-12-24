"""Typed declarative blueprint schema, JSON Schema exporter, and patch applier."""

from __future__ import annotations

import copy
from dataclasses import asdict, dataclass, field
import re
from typing import Any

VALID_WALLS = ("north", "south", "east", "west")
VALID_FACINGS = ("north", "south", "east", "west")
VALID_CEILING_TYPES = ("flat", "drop_tile", "beams", "coffered", "open_sky", "vaulted_tube")
VALID_ENCLOSURE_TYPES = ("interior", "open_air", "l_shape", "vehicle_tube")
VALID_WING_PARTITIONS = ("open", "doorway")
VALID_OPENING_KINDS = ("door", "window", "archway", "two_way_mirror")
VALID_DOOR_STYLES = ("classic", "commercial_steel", "glass", "double")
VALID_ARCH_KINDS = (
    "fireplace",
    "bar_counter",
    "builtin_shelving",
    "booth_banquette",
    "partition_wall",
    "column",
    "platform_stage",
    "overhead_bins",
    "wainscoting",
)
VALID_PLACEMENT_ROLES = (
    "furniture",
    "hero_prop",
    "dynamic_prop",
    "wall_fixture",
    "practical_light",
)
VALID_ANCHOR_MODES = ("wall", "floor", "on_surface", "relative_to")
VALID_RELATIONS = ("in_front_of", "behind", "left_of", "right_of", "across_from")
VALID_SURFACES = (
    "center",
    "left",
    "right",
    "front",
    "back",
    "front_left",
    "front_right",
    "back_left",
    "back_right",
)
VALID_CONTRAST_RATIOS = ("flat", "balanced", "dramatic_3_to_1", "noir")


def _norm_str(val: Any, default: str = "") -> str:
    return str(val).strip() if val is not None else default


def _norm_lower(val: Any, default: str = "") -> str:
    return _norm_str(val, default).lower()


def _norm_float(val: Any, default: float) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return float(default)


def _norm_vec(val: Any, length: int, default: list[float]) -> list[float]:
    if not isinstance(val, (list, tuple)) or len(val) < length:
        return list(default)
    out: list[float] = []
    for i in range(length):
        out.append(_norm_float(val[i], default[i]))
    return out


def _norm_rgb(val: Any, default: list[float]) -> list[float]:
    vec = _norm_vec(val, 3, default)
    if any(c > 1.0 for c in vec):
        vec = [c / 255.0 for c in vec]
    return [round(max(0.0, min(1.0, c)), 4) for c in vec]


@dataclass
class PaletteSpec:
    wall_rgb: list[float] = field(default_factory=lambda: [0.68, 0.67, 0.63])
    floor_rgb: list[float] = field(default_factory=lambda: [0.24, 0.20, 0.17])
    ceiling_rgb: list[float] = field(default_factory=lambda: [0.80, 0.80, 0.78])
    trim_rgb: list[float] = field(default_factory=lambda: [0.42, 0.36, 0.30])
    accent_rgb: list[float] = field(default_factory=lambda: [0.32, 0.24, 0.18])
    wall_style: str = "painted"
    floor_style: str = "hardwood"

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> PaletteSpec:
        d = raw if isinstance(raw, dict) else {}
        return cls(
            wall_rgb=_norm_rgb(d.get("wall_rgb"), [0.68, 0.67, 0.63]),
            floor_rgb=_norm_rgb(d.get("floor_rgb"), [0.24, 0.20, 0.17]),
            ceiling_rgb=_norm_rgb(d.get("ceiling_rgb"), [0.80, 0.80, 0.78]),
            trim_rgb=_norm_rgb(d.get("trim_rgb"), [0.42, 0.36, 0.30]),
            accent_rgb=_norm_rgb(d.get("accent_rgb"), [0.32, 0.24, 0.18]),
            wall_style=_norm_lower(d.get("wall_style"), "painted"),
            floor_style=_norm_lower(d.get("floor_style"), "hardwood"),
        )


@dataclass
class AlcoveSpec:
    id: str
    wall: str
    offset_along_m: float = 0.0
    width_m: float = 2.0
    depth_m: float = 1.2
    height_m: float | None = None

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> AlcoveSpec:
        wall = _norm_lower(raw.get("wall"), "north")
        if wall not in VALID_WALLS:
            wall = "north"
        h = raw.get("height_m")
        return cls(
            id=_norm_str(raw.get("id"), "alcove_1"),
            wall=wall,
            offset_along_m=_norm_float(raw.get("offset_along_m"), 0.0),
            width_m=max(0.8, _norm_float(raw.get("width_m"), 2.0)),
            depth_m=max(0.5, _norm_float(raw.get("depth_m"), 1.2)),
            height_m=_norm_float(h, 0.0) if h is not None else None,
        )


@dataclass
class RoomWingSpec:
    id: str
    wall: str
    offset_along_m: float = 0.0
    width_m: float = 3.0
    depth_m: float = 3.0
    height_m: float | None = None
    partition_mode: str = "open"
    door_width_m: float = 1.0

    @classmethod
    def from_dict(cls, raw: dict[str, Any], idx: int = 0) -> RoomWingSpec:
        wall = _norm_lower(raw.get("wall"), "east")
        if wall not in VALID_WALLS:
            wall = "east"
        w = max(1.2, _norm_float(raw.get("width_m"), 3.0))
        d = max(1.0, _norm_float(raw.get("depth_m"), 3.0))
        h = raw.get("height_m")
        part = _norm_lower(raw.get("partition_mode"), "open")
        if part not in VALID_WING_PARTITIONS:
            part = "doorway" if "door" in part else "open"
        dw = _norm_float(raw.get("door_width_m"), 1.0)
        dw = max(0.8, min(max(0.9, w - 0.3), dw))
        return cls(
            id=_norm_str(raw.get("id"), f"wing_{idx + 1}"),
            wall=wall,
            offset_along_m=_norm_float(raw.get("offset_along_m"), 0.0),
            width_m=w,
            depth_m=d,
            height_m=_norm_float(h, 0.0) if h is not None else None,
            partition_mode=part,
            door_width_m=dw,
        )


@dataclass
class RoomSpec:
    dimensions_m: list[float] = field(default_factory=lambda: [6.0, 7.0, 3.0])
    ceiling_type: str = "flat"
    enclosure_type: str = "interior"
    open_walls: list[str] = field(default_factory=list)
    parapet_height_m: float = 0.0
    alcoves: list[AlcoveSpec] = field(default_factory=list)
    wings: list[RoomWingSpec] = field(default_factory=list)
    palette: PaletteSpec = field(default_factory=PaletteSpec)

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> RoomSpec:
        d = raw if isinstance(raw, dict) else {}
        dims = _norm_vec(d.get("dimensions_m"), 3, [6.0, 7.0, 3.0])
        enc = _norm_lower(d.get("enclosure_type"), "interior")
        if enc not in VALID_ENCLOSURE_TYPES:
            if any(k in enc for k in ("exterior", "outdoor", "rooftop", "porch", "courtyard", "patio", "street", "alley", "open_air")):
                enc = "open_air"
            elif any(k in enc for k in ("tube", "cabin", "fuselage", "vehicle", "train", "subway", "airplane", "capsule")):
                enc = "vehicle_tube"
            elif any(k in enc for k in ("l_shape", "l-shape", "l_shaped", "multi_room", "suite", "wing")):
                enc = "l_shape"
            else:
                enc = "interior"
        ceil = _norm_lower(d.get("ceiling_type"), "flat")
        if ceil not in VALID_CEILING_TYPES:
            if "drop" in ceil or "tile" in ceil:
                ceil = "drop_tile"
            elif any(k in ceil for k in ("beam", "timber", "rafter", "joist")):
                ceil = "beams"
            elif any(k in ceil for k in ("coffer", "tray")):
                ceil = "coffered"
            elif any(k in ceil for k in ("open", "sky", "none")):
                ceil = "open_sky"
            elif any(k in ceil for k in ("vault", "tube", "curved", "fuselage")):
                ceil = "vaulted_tube"
            else:
                ceil = "flat"
        raw_open_walls = d.get("open_walls") or []
        open_walls: list[str] = []
        if isinstance(raw_open_walls, list):
            for ow in raw_open_walls:
                ow_l = _norm_lower(ow, "")
                if ow_l in VALID_WALLS and ow_l not in open_walls:
                    open_walls.append(ow_l)
        parapet_h = max(0.0, min(1.4, _norm_float(d.get("parapet_height_m"), 0.0)))
        alcoves = [
            AlcoveSpec.from_dict(a)
            for a in (d.get("alcoves") or [])
            if isinstance(a, dict)
        ]
        wings = [
            RoomWingSpec.from_dict(w, idx=i)
            for i, w in enumerate(d.get("wings") or [])
            if isinstance(w, dict)
        ]
        return cls(
            dimensions_m=dims,
            ceiling_type=ceil,
            enclosure_type=enc,
            open_walls=open_walls,
            parapet_height_m=parapet_h,
            alcoves=alcoves,
            wings=wings,
            palette=PaletteSpec.from_dict(d.get("palette")),
        )


@dataclass
class OpeningSpec:
    id: str
    kind: str
    wall: str
    offset_along_m: float = 0.0
    width_m: float = 1.0
    height_m: float = 2.1
    sill_z_m: float = 0.0
    door_style: str = "classic"
    backdrop_description: str = ""

    @classmethod
    def from_dict(cls, raw: dict[str, Any], idx: int = 0) -> OpeningSpec:
        kind = _norm_lower(raw.get("kind"), "door")
        if kind not in VALID_OPENING_KINDS:
            kind = "window" if "window" in kind else "door"
        wall = _norm_lower(raw.get("wall"), "south")
        if wall not in VALID_WALLS:
            wall = "south"
        door_style = _norm_lower(raw.get("door_style"), "classic")
        if door_style not in VALID_DOOR_STYLES:
            door_style = "classic"
        default_w = 2.2 if kind == "window" else 0.95
        default_h = 1.5 if kind == "window" else 2.15
        default_sill = 0.9 if kind == "window" else 0.0
        return cls(
            id=_norm_str(raw.get("id"), f"{kind}_{idx + 1}"),
            kind=kind,
            wall=wall,
            offset_along_m=_norm_float(raw.get("offset_along_m"), 0.0),
            width_m=max(0.4, _norm_float(raw.get("width_m"), default_w)),
            height_m=max(0.5, _norm_float(raw.get("height_m"), default_h)),
            sill_z_m=max(0.0, _norm_float(raw.get("sill_z_m"), default_sill)),
            door_style=door_style,
            backdrop_description=_norm_str(raw.get("backdrop_description"), ""),
        )


@dataclass
class ArchModuleSpec:
    id: str
    kind: str
    wall: str | None = None
    offset_along_m: float = 0.0
    x_m: float = 0.0
    y_m: float = 0.0
    width_m: float = 1.8
    depth_m: float = 0.6
    height_m: float = 1.2
    facing: str = "south"
    material_tint: list[float] | None = None
    notes: str = ""

    @classmethod
    def from_dict(cls, raw: dict[str, Any], idx: int = 0) -> ArchModuleSpec:
        raw_id = _norm_str(raw.get("id"), "")
        notes = _norm_str(raw.get("notes"), "")
        hint_blob = f"{raw_id} {notes}".lower()

        raw_kind = _norm_lower(raw.get("kind") or raw.get("type"), "")
        if raw_kind in VALID_ARCH_KINDS:
            kind = raw_kind
        elif any(k in hint_blob for k in ("fireplace", "hearth", "mantel")):
            kind = "fireplace"
        elif any(k in hint_blob for k in ("bar", "credenza", "sideboard", "counter")):
            kind = "bar_counter"
        elif any(k in hint_blob for k in ("booth", "banquette")):
            kind = "booth_banquette"
        elif any(k in hint_blob for k in ("column", "pillar")):
            kind = "column"
        elif "partition" in hint_blob:
            kind = "partition_wall"
        elif any(k in hint_blob for k in ("stage", "dais", "platform")):
            kind = "platform_stage"
        elif "wainscot" in hint_blob:
            kind = "wainscoting"
        else:
            kind = "builtin_shelving"

        wall = _norm_lower(raw.get("wall")) if raw.get("wall") else None
        if wall and wall not in VALID_WALLS:
            wall = None
        if wall is None:
            for w in VALID_WALLS:
                if f"_{w}" in hint_blob or f" {w} " in f" {hint_blob} ":
                    wall = w
                    break

        facing = _norm_lower(raw.get("facing"), "south")
        if facing not in VALID_FACINGS:
            facing = "south"
        tint = (
            _norm_rgb(raw.get("material_tint"), [0.45, 0.42, 0.38])
            if raw.get("material_tint") is not None
            else None
        )
        return cls(
            id=raw_id or f"{kind}_{idx + 1}",
            kind=kind,
            wall=wall,
            offset_along_m=_norm_float(raw.get("offset_along_m"), 0.0),
            x_m=_norm_float(raw.get("x_m"), 0.0),
            y_m=_norm_float(raw.get("y_m"), 0.0),
            width_m=max(0.3, _norm_float(raw.get("width_m"), 1.8)),
            depth_m=max(0.15, _norm_float(raw.get("depth_m"), 0.6)),
            height_m=max(0.2, _norm_float(raw.get("height_m"), 1.2)),
            facing=facing,
            material_tint=tint,
            notes=notes,
        )


@dataclass
class AnchorSpec:
    mode: str = "floor"
    # wall mode
    wall: str = "north"
    offset_along_m: float = 0.0
    gap_from_wall_m: float = 0.03
    z_from_floor_m: float = 0.0
    # floor mode
    x_m: float = 0.0
    y_m: float = 0.0
    facing: str = "south"
    # on_surface mode
    parent_id: str = ""
    region: str = "center"
    offset_xy: list[float] = field(default_factory=lambda: [0.0, 0.0])
    # relative_to mode
    target_id: str = ""
    relation: str = "in_front_of"
    distance_m: float = 0.5
    lateral_offset_m: float = 0.0

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> AnchorSpec:
        d = raw if isinstance(raw, dict) else {}
        mode = _norm_lower(d.get("mode"), "floor")
        if mode not in VALID_ANCHOR_MODES:
            mode = "floor"
        wall = _norm_lower(d.get("wall"), "north")
        if wall not in VALID_WALLS:
            wall = "north"
        region = _norm_lower(d.get("region"), "center")
        if region not in VALID_SURFACES:
            region = "center"
        relation = _norm_lower(d.get("relation"), "in_front_of")
        if relation not in VALID_RELATIONS:
            relation = "in_front_of"
        return cls(
            mode=mode,
            wall=wall,
            offset_along_m=_norm_float(d.get("offset_along_m"), 0.0),
            gap_from_wall_m=max(0.0, _norm_float(d.get("gap_from_wall_m"), 0.03)),
            z_from_floor_m=max(0.0, _norm_float(d.get("z_from_floor_m"), 0.0)),
            x_m=_norm_float(d.get("x_m"), 0.0),
            y_m=_norm_float(d.get("y_m"), 0.0),
            facing=_norm_str(d.get("facing"), "south"),
            parent_id=_norm_str(d.get("parent_id"), ""),
            region=region,
            offset_xy=_norm_vec(d.get("offset_xy"), 2, [0.0, 0.0]),
            target_id=_norm_str(d.get("target_id"), ""),
            relation=relation,
            distance_m=_norm_float(d.get("distance_m"), 0.5),
            lateral_offset_m=_norm_float(d.get("lateral_offset_m"), 0.0),
        )


@dataclass
class PlacementSpec:
    id: str
    label: str
    role: str = "furniture"
    asset_id: str | None = None
    proxy_shape: str = "box"
    proxy_dims_m: list[float] | None = None
    material_tint: list[float] | None = None
    anchor: AnchorSpec = field(default_factory=AnchorSpec)
    target_dims_m: list[float] | None = None
    scale: float = 1.0
    is_movable_prop: bool = False
    prop_id: str | None = None
    series_persists: bool = False

    @classmethod
    def from_dict(cls, raw: dict[str, Any], idx: int = 0) -> PlacementSpec:
        role = _norm_lower(raw.get("role"), "furniture")
        if role not in VALID_PLACEMENT_ROLES:
            role = "furniture"
        proxy_shape = _norm_lower(raw.get("proxy_shape"), "box")
        if proxy_shape not in ("box", "cylinder"):
            proxy_shape = "box"
        proxy_dims = (
            _norm_vec(raw.get("proxy_dims_m"), 3, [0.5, 0.5, 0.5])
            if raw.get("proxy_dims_m") is not None
            else None
        )
        target_dims = (
            _norm_vec(raw.get("target_dims_m"), 3, [0.5, 0.5, 0.5])
            if raw.get("target_dims_m") is not None
            else None
        )
        tint = (
            _norm_rgb(raw.get("material_tint"), [0.5, 0.5, 0.5])
            if raw.get("material_tint") is not None
            else None
        )
        asset_id = raw.get("asset_id")
        asset_str = _norm_str(asset_id) if asset_id is not None else None
        if asset_str == "":
            asset_str = None
        pid = _norm_str(raw.get("id"), f"item_{idx + 1}")
        prop_id = _norm_str(raw.get("prop_id")) if raw.get("prop_id") else None
        is_mov = bool(raw.get("is_movable_prop", False) or role == "dynamic_prop")
        return cls(
            id=pid,
            label=_norm_str(raw.get("label"), pid),
            role=role,
            asset_id=asset_str,
            proxy_shape=proxy_shape,
            proxy_dims_m=proxy_dims,
            material_tint=tint,
            anchor=AnchorSpec.from_dict(raw.get("anchor")),
            target_dims_m=target_dims,
            scale=max(0.05, _norm_float(raw.get("scale"), 1.0)),
            is_movable_prop=is_mov,
            prop_id=prop_id or (pid if is_mov or role == "hero_prop" else None),
            series_persists=bool(raw.get("series_persists", False)),
        )


@dataclass
class ActionZoneSpec:
    id: str
    posture: str = "standing"
    archetype_tags: list[str] = field(default_factory=lambda: ["standing_actor"])
    anchor: AnchorSpec = field(default_factory=AnchorSpec)
    facing: str = "south"
    chair_id: str | None = None
    surface_id: str | None = None
    footprint_radius: float = 0.5
    aliases: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, raw: dict[str, Any], idx: int = 0) -> ActionZoneSpec:
        zid = _norm_str(raw.get("id"), f"zone_{idx + 1}_zone")
        posture = _norm_lower(raw.get("posture"), "standing")
        if posture not in ("seated", "standing", "lying"):
            posture = "standing"
        tags = [str(t).strip() for t in (raw.get("archetype_tags") or []) if str(t).strip()]
        if not tags:
            tags = ["seated_actor"] if posture == "seated" else ["standing_actor"]
        aliases = [str(a).strip() for a in (raw.get("aliases") or []) if str(a).strip()]
        if zid not in aliases:
            aliases.insert(0, zid)
        return cls(
            id=zid,
            posture=posture,
            archetype_tags=tags,
            anchor=AnchorSpec.from_dict(raw.get("anchor")),
            facing=_norm_str(raw.get("facing"), "south"),
            chair_id=_norm_str(raw.get("chair_id")) or None,
            surface_id=_norm_str(raw.get("surface_id")) or None,
            footprint_radius=max(0.25, _norm_float(raw.get("footprint_radius"), 0.5)),
            aliases=aliases,
        )


@dataclass
class PracticalLightSpec:
    id: str
    kind: str = "lamp"
    anchor_placement_id: str | None = None
    x_m: float = 0.0
    y_m: float = 0.0
    z_m: float = 1.6
    color_temp_k: int = 2900
    intensity: float = 80.0

    @classmethod
    def from_dict(cls, raw: dict[str, Any], idx: int = 0) -> PracticalLightSpec:
        kind = _norm_lower(raw.get("kind"), "lamp")
        if kind not in ("lamp", "sconce", "pendant", "troffer", "fireplace_glow", "screen"):
            kind = "lamp"
        pid = _norm_str(raw.get("id"), f"practical_{idx + 1}")
        pid_l = pid.lower()
        is_accent = any(k in pid_l for k in ("telltale", "indicator", "led", "candle", "pilot", "nightlight"))
        raw_intensity = _norm_float(raw.get("intensity"), 80.0)
        if 0.0 < raw_intensity <= 3.0:
            intensity = raw_intensity * (12.0 if is_accent else 45.0)
        else:
            intensity = raw_intensity
        if is_accent or kind == "screen":
            floor_w = 5.0
        elif kind in ("pendant", "troffer"):
            floor_w = 45.0
        else:
            floor_w = 25.0
        intensity = min(600.0, max(floor_w, intensity))
        return cls(
            id=pid,
            kind=kind,
            anchor_placement_id=_norm_str(raw.get("anchor_placement_id")) or None,
            x_m=_norm_float(raw.get("x_m"), 0.0),
            y_m=_norm_float(raw.get("y_m"), 0.0),
            z_m=max(0.2, _norm_float(raw.get("z_m"), 1.6)),
            color_temp_k=max(1500, min(10000, int(_norm_float(raw.get("color_temp_k"), 2900)))),
            intensity=intensity,
        )


@dataclass
class LightingSpec:
    preset: str = "office_day"
    time_of_day: str = "day"
    contrast_ratio: str = "balanced"
    key_direction: str = "window"
    color_temp_k: int = 4800
    practicals: list[PracticalLightSpec] = field(default_factory=list)
    lighting_states: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> LightingSpec:
        d = raw if isinstance(raw, dict) else {}
        contrast = _norm_lower(d.get("contrast_ratio"), "balanced")
        if contrast not in VALID_CONTRAST_RATIOS:
            contrast = "balanced"
        practicals = [
            PracticalLightSpec.from_dict(p, i)
            for i, p in enumerate(d.get("practicals") or [])
            if isinstance(p, dict)
        ]
        states = [str(s).strip().lower() for s in (d.get("lighting_states") or []) if str(s).strip()]
        return cls(
            preset=_norm_str(d.get("preset"), "office_day"),
            time_of_day=_norm_lower(d.get("time_of_day"), "day"),
            contrast_ratio=contrast,
            key_direction=_norm_lower(d.get("key_direction"), "window"),
            color_temp_k=max(1800, min(10000, int(_norm_float(d.get("color_temp_k"), 4800)))),
            practicals=practicals,
            lighting_states=states,
        )


@dataclass
class SetBlueprint:
    set_id: str
    room: RoomSpec = field(default_factory=RoomSpec)
    openings: list[OpeningSpec] = field(default_factory=list)
    architecture_modules: list[ArchModuleSpec] = field(default_factory=list)
    placements: list[PlacementSpec] = field(default_factory=list)
    action_zones: list[ActionZoneSpec] = field(default_factory=list)
    lighting: LightingSpec = field(default_factory=LightingSpec)
    schema_version: int = 2

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def parse_blueprint(raw: dict[str, Any], *, default_set_id: str = "") -> tuple[SetBlueprint | None, list[str]]:
    """Validates and normalizes a raw dict into a typed SetBlueprint."""
    errors: list[str] = []
    if not isinstance(raw, dict):
        return None, ["Blueprint root must be a JSON object."]

    set_id = _norm_str(raw.get("set_id"), default_set_id)
    if not set_id:
        errors.append("Missing required 'set_id'.")

    room_raw = raw.get("room")
    if not isinstance(room_raw, dict):
        errors.append("Missing or invalid 'room' object.")
        room = RoomSpec()
    else:
        room = RoomSpec.from_dict(room_raw)

    if len(room.dimensions_m) < 3 or any(d <= 1.2 for d in room.dimensions_m[:2]) or room.dimensions_m[2] < 1.8:
        errors.append(f"Invalid room.dimensions_m={room.dimensions_m}; expected [W>1.2, D>1.2, H>=1.8].")

    openings = [
        OpeningSpec.from_dict(o, i)
        for i, o in enumerate(raw.get("openings") or [])
        if isinstance(o, dict)
    ]
    arch_mods = [
        ArchModuleSpec.from_dict(m, i)
        for i, m in enumerate(raw.get("architecture_modules") or [])
        if isinstance(m, dict)
    ]
    placements = [
        PlacementSpec.from_dict(p, i)
        for i, p in enumerate(raw.get("placements") or [])
        if isinstance(p, dict)
    ]
    zones = [
        ActionZoneSpec.from_dict(z, i)
        for i, z in enumerate(raw.get("action_zones") or [])
        if isinstance(z, dict)
    ]
    lighting = LightingSpec.from_dict(raw.get("lighting"))

    # Ensure unique IDs in placements/openings/zones
    seen_p: set[str] = set()
    for p in placements:
        if p.id in seen_p:
            errors.append(f"Duplicate placement id '{p.id}'.")
        seen_p.add(p.id)

    if errors:
        return None, errors

    return (
        SetBlueprint(
            schema_version=2,
            set_id=set_id,
            room=room,
            openings=openings,
            architecture_modules=arch_mods,
            placements=placements,
            action_zones=zones,
            lighting=lighting,
        ),
        [],
    )


def validate_blueprint_completeness(
    blueprint: SetBlueprint,
    set_spec: dict[str, Any] | None = None,
) -> list[str]:
    """Validates that a Stage-1 synthesized SetBlueprint is populated and free of dangling refs."""
    errors: list[str] = []
    placement_ids = {p.id for p in blueprint.placements}
    arch_ids = {m.id for m in blueprint.architecture_modules}
    seating_arch_ids = {m.id for m in blueprint.architecture_modules if m.kind == "booth_banquette"}
    chair_ids = placement_ids | seating_arch_ids
    opening_ids = {o.id for o in blueprint.openings}
    alcove_ids = {a.id for a in blueprint.room.alcoves}
    surface_ids = placement_ids | arch_ids
    known_ids = surface_ids | opening_ids | alcove_ids

    if len(blueprint.placements) == 0:
        errors.append(
            "placements is empty — you MUST populate the room with furniture, wall fixtures, "
            "practical lamps, and hero props (do not emit an empty placements array)."
        )

    spec_zones = (set_spec.get("zones") or []) if isinstance(set_spec, dict) else []
    has_seated_zone = any(z.posture == "seated" for z in blueprint.action_zones) or any(
        isinstance(z, dict) and str(z.get("posture") or "").lower() == "seated"
        for z in spec_zones
    )
    furniture_count = sum(1 for p in blueprint.placements if p.role == "furniture")
    if has_seated_zone and furniture_count == 0:
        errors.append(
            "Set has seated action zone(s) but 0 furniture placements — add chairs/sofas and tables/desks."
        )

    spec_props = (set_spec.get("hero_props") or []) if isinstance(set_spec, dict) else []
    if len(spec_props) >= 2 and len(blueprint.placements) > 0:
        prop_count = sum(1 for p in blueprint.placements if p.role == "hero_prop" or p.prop_id)
        if prop_count == 0 and len(blueprint.placements) < 4:
            errors.append(
                f"SetSpec defines {len(spec_props)} hero_props but placements has no hero_prop entries — "
                "include the listed hero props."
            )

    for z in blueprint.action_zones:
        if z.chair_id and z.chair_id not in chair_ids:
            errors.append(
                f"action_zone '{z.id}' references missing chair_id '{z.chair_id}' — add it to placements or booth_banquette architecture_modules."
            )
        if z.surface_id and z.surface_id not in surface_ids:
            errors.append(
                f"action_zone '{z.id}' references missing surface_id '{z.surface_id}' — add it to placements or architecture_modules."
            )
        if z.anchor.mode == "relative_to" and (not z.anchor.target_id or z.anchor.target_id not in known_ids):
            errors.append(
                f"action_zone '{z.id}' has mode='relative_to' with missing/empty target_id '{z.anchor.target_id}'."
            )

    for p in blueprint.placements:
        if p.anchor.mode == "on_surface" and (not p.anchor.parent_id or p.anchor.parent_id not in surface_ids):
            errors.append(
                f"placement '{p.id}' has mode='on_surface' with missing/empty parent_id '{p.anchor.parent_id}'."
            )
        if p.anchor.mode == "relative_to" and (not p.anchor.target_id or p.anchor.target_id not in known_ids):
            errors.append(
                f"placement '{p.id}' has mode='relative_to' with missing/empty target_id '{p.anchor.target_id}'."
            )

    if isinstance(set_spec, dict) and isinstance(set_spec.get("walls"), dict):
        fp_exclude = ("chair", "armchair", "sofa", "table", "lamp", "rug", "sconce", "mirror", "clock", "tool", "screen")
        has_fp = any(m.kind == "fireplace" for m in blueprint.architecture_modules) or any(
            p.anchor.mode == "wall"
            and any(k in f"{p.id} {p.label}".lower() for k in ("fireplace", "hearth"))
            and not any(ex in f"{p.id} {p.label}".lower() for ex in fp_exclude)
            for p in blueprint.placements
        )
        for raw_w, desc in set_spec["walls"].items():
            w = str(raw_w).strip().lower()
            d_low = str(desc or "").lower()
            if not any(k in d_low for k in ("fireplace", "hearth")):
                continue
            is_optional_with_window = any(
                opt in d_low
                for opt in (
                    "fireplace or window",
                    "hearth or window",
                    "window or fireplace",
                    "window or hearth",
                    "optional fireplace",
                )
            )
            if is_optional_with_window:
                has_win_on_wall = any(op.wall == w and op.kind == "window" for op in blueprint.openings)
                if has_fp or has_win_on_wall:
                    continue
            if not has_fp:
                errors.append(
                    f"SetSpec wall '{w}' requires a fireplace/hearth — "
                    f"add a 'fireplace' module in architecture_modules on wall='{w}'."
                )
                break

    return errors


def _merge_dict_item(dst: dict[str, Any], updates: dict[str, Any]) -> None:
    for k, v in updates.items():
        if k == "anchor" and isinstance(v, dict) and isinstance(dst.get("anchor"), dict):
            dst["anchor"].update(v)
        else:
            dst[k] = v


def apply_patches(
    blueprint: SetBlueprint,
    patches: list[dict[str, Any]],
    *,
    set_spec: dict[str, Any] | None = None,
    catalog: Any = None,
) -> tuple[SetBlueprint, list[str]]:
    """Applies BlueprintPatch list to a SetBlueprint copy, returning (new_bp, notes)."""
    raw = copy.deepcopy(blueprint.to_dict())
    notes: list[str] = []

    def _strip_invalid_patch_asset(item_dict: dict[str, Any], label_id: str) -> None:
        if catalog is not None and item_dict.get("asset_id"):
            cand_aid = str(item_dict["asset_id"]).strip()
            if cand_aid.lower() not in ("", "none", "null") and catalog.get(cand_aid) is None:
                item_dict.pop("asset_id", None)
                notes.append(f"Ignored unknown asset_id '{cand_aid}' in patch for '{label_id}'.")

    alcove_walls = {
        str(a.get("wall") or "").strip().lower()
        for a in (raw.get("room", {}).get("alcoves") or [])
        if isinstance(a, dict) and a.get("wall")
    }
    spec_walls_map: dict[str, str] = {}
    spec_walls_blob = ""
    if isinstance(set_spec, dict) and isinstance(set_spec.get("walls"), dict):
        spec_walls_map = {
            _norm_lower(k): str(v or "").lower()
            for k, v in set_spec["walls"].items()
            if _norm_lower(k)
        }
        spec_walls_blob = " ".join(spec_walls_map.values())
    batch_adds_window = any(
        isinstance(p, dict)
        and _norm_lower(p.get("section")) == "openings"
        and _norm_lower(p.get("op")) == "add"
        and isinstance(p.get("value"), dict)
        and _norm_lower(p["value"].get("kind")) == "window"
        for p in (patches or [])
    )
    batch_adds_door_walls = {
        _norm_lower(p["value"].get("wall"))
        for p in (patches or [])
        if isinstance(p, dict)
        and _norm_lower(p.get("section")) == "openings"
        and _norm_lower(p.get("op")) == "add"
        and isinstance(p.get("value"), dict)
        and _norm_lower(p["value"].get("kind")) == "door"
        and _norm_lower(p["value"].get("wall"))
    }

    list_sections = ("openings", "architecture_modules", "placements", "action_zones")
    meaningful_add_keys = {"kind", "type", "label", "wall", "anchor", "x_m", "y_m", "asset_id", "preset", "width_m"}

    for patch in patches or []:
        if not isinstance(patch, dict):
            continue
        op = _norm_lower(patch.get("op"), "update")
        section = _norm_lower(patch.get("section"), "")
        target_id = _norm_str(patch.get("target_id"))
        val = patch.get("value")

        if section == "room" and isinstance(val, dict):
            room_d = raw.setdefault("room", {})
            for k, v in val.items():
                if k == "palette" and isinstance(v, dict):
                    room_d.setdefault("palette", {}).update(v)
                else:
                    room_d[k] = v
            notes.append("Updated room specification.")
            continue

        if section == "lighting" and isinstance(val, dict):
            light_d = raw.setdefault("lighting", {})
            for k, v in val.items():
                light_d[k] = v
            notes.append("Updated lighting specification.")
            continue

        if section not in list_sections:
            notes.append(f"Ignored unknown patch section '{section}'.")
            continue

        items: list[dict[str, Any]] = raw.setdefault(section, [])
        if op == "remove":
            if section == "openings":
                target_item = next((it for it in items if str(it.get("id")) == target_id), None)
                if "window" in spec_walls_blob and not batch_adds_window:
                    remaining_windows = [
                        it for it in items
                        if str(it.get("id")) != target_id and _norm_lower(it.get("kind")) == "window"
                    ]
                    if target_item and _norm_lower(target_item.get("kind")) == "window" and not remaining_windows:
                        notes.append(f"Skipped removing last window '{target_id}' required by SetSpec walls.")
                        continue
                if target_item and _norm_lower(target_item.get("kind")) == "door":
                    twall = _norm_lower(target_item.get("wall"))
                    other_doors_on_wall = [
                        it for it in items
                        if str(it.get("id")) != target_id
                        and _norm_lower(it.get("kind")) == "door"
                        and _norm_lower(it.get("wall")) == twall
                    ]
                    other_doors_any = [
                        it for it in items
                        if str(it.get("id")) != target_id and _norm_lower(it.get("kind")) == "door"
                    ]
                    wall_requires_door = (
                        "door" in spec_walls_map.get(twall, "")
                        and not other_doors_on_wall
                        and twall not in batch_adds_door_walls
                    )
                    any_requires_door = (
                        "door" in spec_walls_blob
                        and not other_doors_any
                        and not batch_adds_door_walls
                    )
                    if wall_requires_door or any_requires_door:
                        notes.append(f"Skipped removing door '{target_id}' on {twall or '?'} wall required by SetSpec walls.")
                        continue
            before = len(items)
            raw[section] = [it for it in items if str(it.get("id")) != target_id]
            notes.append(f"Removed '{target_id}' from {section} ({before - len(raw[section])} item).")
        elif op == "add":
            if not isinstance(val, dict) or not (set(val.keys()) & meaningful_add_keys):
                notes.append(f"Skipped empty/incomplete add patch for '{target_id or '?'}' in {section}.")
                continue
            new_item = copy.deepcopy(val)
            if target_id and not new_item.get("id"):
                new_item["id"] = target_id
            new_id = _norm_str(new_item.get("id"))
            if (
                section == "openings"
                and _norm_lower(new_item.get("kind")) == "archway"
                and _norm_lower(new_item.get("wall")) in alcove_walls
            ):
                notes.append(f"Skipped redundant archway '{new_id}' on wall '{new_item.get('wall')}' (already has alcove).")
                continue

            # Block/redirect alcove patches erroneously aimed at architecture_modules
            if section == "architecture_modules":
                raw_kind = _norm_lower(new_item.get("kind") or new_item.get("type"))
                hint_blob = f"{new_id} {new_item.get('notes', '')}".lower()
                structural_tokens = (
                    "shelf", "shelving", "bookcase", "fireplace", "hearth",
                    "bar", "counter", "booth", "column", "pillar", "stage", "wainscot",
                )
                fixture_tokens = (
                    "mirror", "sconce", "lamp", "light", "picture", "frame",
                    "painting", "portrait", "poster", "clock", "plaque",
                    "drape", "curtain", "valance",
                )
                if (
                    raw_kind not in VALID_ARCH_KINDS
                    and any(tok in f"{raw_kind} {new_id.lower()}" for tok in fixture_tokens)
                    and not any(tok in hint_blob for tok in structural_tokens)
                ):
                    notes.append(f"Skipped non-module fixture patch '{new_id}' (kind='{raw_kind}') in architecture_modules.")
                    continue
                if raw_kind == "wainscoting":
                    target_wall = _norm_lower(new_item.get("wall"))
                    if target_wall and any(
                        _norm_lower(it.get("kind")) == "wainscoting" and _norm_lower(it.get("wall")) == target_wall
                        for it in items
                        if isinstance(it, dict)
                    ):
                        notes.append(f"Skipped duplicate wainscoting '{new_id}' on wall '{new_item.get('wall')}' (already present).")
                        continue
                if (
                    raw_kind not in VALID_ARCH_KINDS
                    and any(tok in f"{raw_kind} {hint_blob}" for tok in ("alcove", "recess", "nook", "foyer"))
                    and not any(
                        tok in hint_blob
                        for tok in ("shelf", "shelving", "bookcase", "fireplace", "hearth", "bar", "counter", "booth")
                    )
                ):
                    awall = _norm_lower(new_item.get("wall"))
                    if awall not in VALID_WALLS:
                        awall = next((w for w in VALID_WALLS if f"_{w}" in hint_blob or f" {w} " in f" {hint_blob} "), "")
                    if awall in alcove_walls or awall not in VALID_WALLS:
                        notes.append(
                            f"Skipped alcove patch '{new_id}' in architecture_modules (wall '{awall or '?'}' already has an alcove)."
                        )
                    else:
                        alcs = raw.setdefault("room", {}).setdefault("alcoves", [])
                        alcs.append(
                            {
                                "id": new_id or f"alcove_{awall}",
                                "wall": awall,
                                "offset_along_m": _norm_float(new_item.get("offset_along_m"), 0.0),
                                "width_m": max(0.8, _norm_float(new_item.get("width_m"), 2.0)),
                                "depth_m": max(0.4, _norm_float(new_item.get("depth_m"), 1.0)),
                                "height_m": max(1.8, _norm_float(new_item.get("height_m"), 3.0)),
                            }
                        )
                        alcove_walls.add(awall)
                        notes.append(f"Redirected alcove patch '{new_id}' from architecture_modules to room.alcoves.")
                    continue
                if (
                    raw_kind not in VALID_ARCH_KINDS
                    and any(tok in f"{raw_kind} {hint_blob}" for tok in ("balcony", "window", "door", "doorway", "archway", "curtain", "drape"))
                    and not any(
                        tok in hint_blob
                        for tok in ("shelf", "shelving", "bookcase", "fireplace", "hearth", "bar", "counter", "booth", "column", "pillar", "stage", "wainscot")
                    )
                ):
                    notes.append(f"Skipped non-module opening/fixture patch '{new_id}' (kind='{raw_kind}') in architecture_modules.")
                    continue

            # Block structural doors/windows erroneously placed in placements
            if section == "placements":
                p_blob = f"{new_id} {new_item.get('label', '')}".lower()
                if (
                    re.search(r"\b(door|doors|entry doors|pocket door|window|windows|archway)\b", p_blob.replace("_", " "))
                    and not any(
                        tok in p_blob
                        for tok in (
                            "drape", "curtain", "valance", "sconce", "mirror", "mat", "stop",
                            "wreath", "handle", "lamp", "cabinet", "wardrobe", "bookcase",
                            "cupboard", "fridge", "locker",
                        )
                    )
                ):
                    notes.append(f"Skipped structural opening '{new_id}' in placements (doors/windows belong in openings).")
                    continue

            existing = next((it for it in items if new_id and str(it.get("id")) == new_id), None)

            # Deduplicate wall mirrors on the same wall
            if existing is None and section == "placements" and "mirror" in f"{new_id} {new_item.get('label', '')}".lower():
                mwall = _norm_lower((new_item.get("anchor") or {}).get("wall"))
                if mwall not in VALID_WALLS:
                    mwall = next((w for w in VALID_WALLS if f"_{w}" in f"{new_id} {new_item.get('label', '')}".lower() or f" {w} " in f" {new_id} {new_item.get('label', '')} ".lower()), "")
                if mwall in VALID_WALLS:
                    existing = next(
                        (
                            it for it in items
                            if "mirror" in f"{it.get('id', '')} {it.get('label', '')}".lower()
                            and _norm_lower((it.get("anchor") or {}).get("wall")) == mwall
                        ),
                        None,
                    )

            # Semantic singleton deduplication (different IDs for same architectural role/location)
            if section == "architecture_modules":
                parsed_mod = ArchModuleSpec.from_dict(new_item)
                if existing is None and parsed_mod.kind == "fireplace" and parsed_mod.wall:
                    existing = next(
                        (
                            it for it in items
                            if ArchModuleSpec.from_dict(it).kind == "fireplace"
                            and ArchModuleSpec.from_dict(it).wall == parsed_mod.wall
                        ),
                        None,
                    )
                    # Also strip any proxy fireplace in placements on the same wall
                    placements_list = raw.get("placements") or []
                    cleaned_p = []
                    for pl in placements_list:
                        pl_anch = pl.get("anchor") or {}
                        pl_blob = f"{pl.get('id', '')} {pl.get('label', '')}".lower()
                        is_dup_fp = (
                            pl.get("asset_id") is None
                            and _norm_lower(pl_anch.get("mode")) == "wall"
                            and _norm_lower(pl_anch.get("wall")) == parsed_mod.wall
                            and any(k in pl_blob for k in ("fireplace", "hearth"))
                        )
                        if is_dup_fp:
                            notes.append(f"Removed redundant proxy fireplace '{pl.get('id')}' on {parsed_mod.wall} wall.")
                        else:
                            cleaned_p.append(pl)
                    raw["placements"] = cleaned_p
                elif parsed_mod.kind == "bar_counter" and parsed_mod.wall:
                    bar_mod_id = str((existing or {}).get("id") or parsed_mod.id or new_id)
                    placements_list = raw.get("placements") or []
                    cleaned_p = []
                    reparent_bar: dict[str, str] = {}
                    for pl in placements_list:
                        pl_id = str(pl.get("id") or "")
                        pl_anch = pl.get("anchor") or {}
                        pl_blob = f"{pl_id} {pl.get('label', '')}".lower()
                        is_same_wall = _norm_lower(pl_anch.get("mode")) == "wall" and _norm_lower(pl_anch.get("wall")) == parsed_mod.wall
                        is_dup_bar = is_same_wall and (
                            (new_id and pl_id == new_id)
                            or (_norm_lower(pl.get("role")) == "furniture" and any(k in pl_blob for k in ("bar", "credenza", "sideboard", "buffet")))
                        )
                        if is_dup_bar:
                            reparent_bar[pl_id] = bar_mod_id
                            notes.append(
                                f"Removed redundant placement '{pl_id}' on {parsed_mod.wall} wall (covered by bar_counter '{bar_mod_id}')."
                            )
                        else:
                            cleaned_p.append(pl)
                    if reparent_bar:
                        for pl in cleaned_p:
                            anch = pl.get("anchor")
                            if isinstance(anch, dict):
                                if anch.get("parent_id") in reparent_bar:
                                    anch["parent_id"] = reparent_bar[anch["parent_id"]]
                                if anch.get("target_id") in reparent_bar:
                                    anch["target_id"] = reparent_bar[anch["target_id"]]
                        for az in raw.get("action_zones") or []:
                            if isinstance(az, dict) and az.get("surface_id") in reparent_bar:
                                az["surface_id"] = reparent_bar[az["surface_id"]]
                    raw["placements"] = cleaned_p

            if existing is None and section == "openings":
                parsed_op = OpeningSpec.from_dict(new_item)
                if parsed_op.kind == "door":
                    new_is_entry = "entry" in f"{new_id} {parsed_op.id}".lower()
                    for it in items:
                        it_op = OpeningSpec.from_dict(it)
                        if it_op.kind != "door" or it_op.wall != parsed_op.wall:
                            continue
                        it_is_entry = "entry" in it_op.id.lower()
                        if abs(it_op.offset_along_m - parsed_op.offset_along_m) <= 1.2 or (
                            parsed_op.wall == "south" and new_is_entry and it_is_entry
                        ):
                            existing = it
                            break
                    if existing is None:
                        new_door_blob = f"{new_id} {new_item.get('notes', '')} {parsed_op.backdrop_description}".lower()
                        if "pocket" in new_door_blob:
                            for it in items:
                                it_op = OpeningSpec.from_dict(it)
                                if it_op.kind != "door" or it_op.wall == parsed_op.wall:
                                    continue
                                it_blob = f"{it_op.id} {it.get('notes', '')} {it_op.backdrop_description}".lower()
                                if "pocket" in it_blob and "door" not in spec_walls_map.get(it_op.wall, ""):
                                    existing = it
                                    break

            if existing is not None:
                orig_id = existing.get("id")
                if section == "placements":
                    _strip_invalid_patch_asset(new_item, new_id or str(orig_id or ""))
                _merge_dict_item(existing, new_item)
                if orig_id:
                    existing["id"] = orig_id
                notes.append(f"Merged duplicate add '{new_id}' into existing {section} entry.")
            else:
                items.append(new_item)
                notes.append(f"Added '{new_id or '?'}' to {section}.")
        elif op == "update" and isinstance(val, dict):
            if section == "placements":
                u_blob = f"{target_id} {val.get('id', '')} {val.get('label', '')}".lower()
                if (
                    not val.get("asset_id")
                    and re.search(r"\b(door|doors|entry doors|pocket door|window|windows|archway)\b", u_blob.replace("_", " "))
                    and not any(tok in u_blob for tok in ("drape", "curtain", "valance", "sconce", "mirror", "mat", "stop", "wreath", "handle", "lamp"))
                ):
                    notes.append(f"Skipped structural opening '{target_id or val.get('id')}' in placements (doors/windows belong in openings).")
                    continue
            matched = False
            for it in items:
                if str(it.get("id")) == target_id:
                    val_copy = copy.deepcopy(val)
                    if section == "placements":
                        _strip_invalid_patch_asset(val_copy, target_id)
                    _merge_dict_item(it, val_copy)
                    matched = True
                    notes.append(f"Updated '{target_id}' in {section}.")
                    break
            if not matched and target_id and (set(val.keys()) & meaningful_add_keys):
                new_item = copy.deepcopy(val)
                new_item.setdefault("id", target_id)
                items.append(new_item)
                notes.append(f"Upserted '{target_id}' into {section}.")

    parsed, errs = parse_blueprint(raw, default_set_id=blueprint.set_id)
    if parsed is None:
        notes.append(f"Patch validation fallback: {'; '.join(errs)}")
        return blueprint, notes
    return parsed, notes


def _anchor_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "mode": {"type": "string", "enum": list(VALID_ANCHOR_MODES)},
            "wall": {"type": "string", "enum": list(VALID_WALLS)},
            "offset_along_m": {"type": "number"},
            "gap_from_wall_m": {"type": "number"},
            "z_from_floor_m": {"type": "number"},
            "x_m": {"type": "number"},
            "y_m": {"type": "number"},
            "facing": {"type": "string"},
            "parent_id": {"type": "string"},
            "region": {"type": "string", "enum": list(VALID_SURFACES)},
            "offset_xy": {"type": "array", "items": {"type": "number"}},
            "target_id": {"type": "string"},
            "relation": {"type": "string", "enum": list(VALID_RELATIONS)},
            "distance_m": {"type": "number"},
            "lateral_offset_m": {"type": "number"},
        },
        "required": ["mode"],
    }


def blueprint_json_schema() -> dict[str, Any]:
    """Flat, $ref-free JSON Schema compatible with Gemini, local Ollama, and Ollama Cloud."""
    return {
        "type": "object",
        "properties": {
            "schema_version": {"type": "integer"},
            "set_id": {"type": "string"},
            "room": {
                "type": "object",
                "properties": {
                    "dimensions_m": {"type": "array", "items": {"type": "number"}},
                    "ceiling_type": {"type": "string", "enum": list(VALID_CEILING_TYPES)},
                    "enclosure_type": {"type": "string", "enum": list(VALID_ENCLOSURE_TYPES)},
                    "open_walls": {"type": "array", "items": {"type": "string", "enum": list(VALID_WALLS)}},
                    "parapet_height_m": {"type": "number"},
                    "alcoves": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "string"},
                                "wall": {"type": "string", "enum": list(VALID_WALLS)},
                                "offset_along_m": {"type": "number"},
                                "width_m": {"type": "number"},
                                "depth_m": {"type": "number"},
                                "height_m": {"type": "number"},
                            },
                            "required": ["id", "wall", "width_m", "depth_m"],
                        },
                    },
                    "wings": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "string"},
                                "wall": {"type": "string", "enum": list(VALID_WALLS)},
                                "offset_along_m": {"type": "number"},
                                "width_m": {"type": "number"},
                                "depth_m": {"type": "number"},
                                "height_m": {"type": "number"},
                                "partition_mode": {"type": "string", "enum": list(VALID_WING_PARTITIONS)},
                                "door_width_m": {"type": "number"},
                            },
                            "required": ["id", "wall", "width_m", "depth_m"],
                        },
                    },
                    "palette": {
                        "type": "object",
                        "properties": {
                            "wall_rgb": {"type": "array", "items": {"type": "number"}},
                            "floor_rgb": {"type": "array", "items": {"type": "number"}},
                            "ceiling_rgb": {"type": "array", "items": {"type": "number"}},
                            "trim_rgb": {"type": "array", "items": {"type": "number"}},
                            "accent_rgb": {"type": "array", "items": {"type": "number"}},
                            "wall_style": {"type": "string"},
                            "floor_style": {"type": "string"},
                        },
                    },
                },
                "required": ["dimensions_m", "ceiling_type"],
            },
            "openings": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "kind": {"type": "string", "enum": list(VALID_OPENING_KINDS)},
                        "wall": {"type": "string", "enum": list(VALID_WALLS)},
                        "offset_along_m": {"type": "number"},
                        "width_m": {"type": "number"},
                        "height_m": {"type": "number"},
                        "sill_z_m": {"type": "number"},
                        "door_style": {"type": "string", "enum": list(VALID_DOOR_STYLES)},
                        "backdrop_description": {"type": "string"},
                    },
                    "required": ["id", "kind", "wall"],
                },
            },
            "architecture_modules": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "kind": {"type": "string", "enum": list(VALID_ARCH_KINDS)},
                        "wall": {"type": "string", "enum": list(VALID_WALLS)},
                        "offset_along_m": {"type": "number"},
                        "x_m": {"type": "number"},
                        "y_m": {"type": "number"},
                        "width_m": {"type": "number"},
                        "depth_m": {"type": "number"},
                        "height_m": {"type": "number"},
                        "facing": {"type": "string", "enum": list(VALID_FACINGS)},
                        "material_tint": {"type": "array", "items": {"type": "number"}},
                        "notes": {"type": "string"},
                    },
                    "required": ["id", "kind"],
                },
            },
            "placements": {
                "type": "array",
                "minItems": 1,
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "label": {"type": "string"},
                        "role": {"type": "string", "enum": list(VALID_PLACEMENT_ROLES)},
                        "asset_id": {"type": "string"},
                        "proxy_shape": {"type": "string", "enum": ["box", "cylinder"]},
                        "proxy_dims_m": {"type": "array", "items": {"type": "number"}},
                        "material_tint": {"type": "array", "items": {"type": "number"}},
                        "anchor": _anchor_schema(),
                        "target_dims_m": {"type": "array", "items": {"type": "number"}},
                        "scale": {"type": "number"},
                        "is_movable_prop": {"type": "boolean"},
                        "prop_id": {"type": "string"},
                        "series_persists": {"type": "boolean"},
                    },
                    "required": ["id", "label", "role", "anchor"],
                },
            },
            "action_zones": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "posture": {"type": "string", "enum": ["seated", "standing", "lying"]},
                        "archetype_tags": {"type": "array", "items": {"type": "string"}},
                        "anchor": _anchor_schema(),
                        "facing": {"type": "string"},
                        "chair_id": {"type": "string"},
                        "surface_id": {"type": "string"},
                        "footprint_radius": {"type": "number"},
                        "aliases": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["id", "posture", "anchor", "facing"],
                },
            },
            "lighting": {
                "type": "object",
                "properties": {
                    "preset": {"type": "string"},
                    "time_of_day": {"type": "string"},
                    "contrast_ratio": {"type": "string", "enum": list(VALID_CONTRAST_RATIOS)},
                    "key_direction": {"type": "string"},
                    "color_temp_k": {"type": "integer"},
                    "practicals": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "string"},
                                "kind": {"type": "string"},
                                "anchor_placement_id": {"type": "string"},
                                "x_m": {"type": "number"},
                                "y_m": {"type": "number"},
                                "z_m": {"type": "number"},
                                "color_temp_k": {"type": "integer"},
                                "intensity": {
                                    "type": "number",
                                    "description": "Blender light energy in Watts (typically 35-100W for lamps/sconces, 80-180W for pendants/troffers; not a 0-1 scalar).",
                                },
                            },
                            "required": ["id", "kind"],
                        },
                    },
                    "lighting_states": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["preset", "time_of_day", "contrast_ratio"],
            },
        },
        "required": ["set_id", "room", "openings", "placements", "action_zones", "lighting"],
    }


def review_verdict_json_schema() -> dict[str, Any]:
    """JSON Schema for the single-checkpoint VLM spatial staging review."""
    patch_value_schema = {
        "type": "object",
        "properties": {
            "id": {"type": "string"},
            "kind": {"type": "string"},
            "wall": {"type": "string", "enum": list(VALID_WALLS)},
            "offset_along_m": {"type": "number"},
            "x_m": {"type": "number"},
            "y_m": {"type": "number"},
            "width_m": {"type": "number"},
            "depth_m": {"type": "number"},
            "height_m": {"type": "number"},
            "sill_z_m": {"type": "number"},
            "door_style": {"type": "string", "enum": list(VALID_DOOR_STYLES)},
            "facing": {"type": "string"},
            "label": {"type": "string"},
            "role": {"type": "string", "enum": list(VALID_PLACEMENT_ROLES)},
            "asset_id": {"type": "string"},
            "target_dims_m": {"type": "array", "items": {"type": "number"}},
            "material_tint": {"type": "array", "items": {"type": "number"}},
            "notes": {"type": "string"},
            "ceiling_type": {"type": "string", "enum": list(VALID_CEILING_TYPES)},
            "palette": {
                "type": "object",
                "properties": {
                    "wall_rgb": {"type": "array", "items": {"type": "number"}},
                    "floor_rgb": {"type": "array", "items": {"type": "number"}},
                    "ceiling_rgb": {"type": "array", "items": {"type": "number"}},
                    "trim_rgb": {"type": "array", "items": {"type": "number"}},
                    "accent_rgb": {"type": "array", "items": {"type": "number"}},
                },
            },
            "preset": {"type": "string"},
            "time_of_day": {"type": "string"},
            "contrast_ratio": {"type": "string", "enum": list(VALID_CONTRAST_RATIOS)},
            "key_direction": {"type": "string"},
            "color_temp_k": {"type": "integer"},
            "anchor": _anchor_schema(),
            "practicals": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "kind": {"type": "string"},
                        "anchor_placement_id": {"type": "string"},
                        "x_m": {"type": "number"},
                        "y_m": {"type": "number"},
                        "z_m": {"type": "number"},
                        "color_temp_k": {"type": "integer"},
                        "intensity": {
                            "type": "number",
                            "description": "Blender light energy in Watts (typically 35-100W for lamps/sconces, 80-180W for pendants/troffers; not a 0-1 scalar).",
                        },
                    },
                    "required": ["id", "kind"],
                },
            },
        },
    }
    return {
        "type": "object",
        "properties": {
            "status": {"type": "string", "enum": ["PASS", "REVISE"]},
            "summary": {"type": "string"},
            "issues": {"type": "array", "items": {"type": "string"}},
            "patches": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "op": {"type": "string", "enum": ["add", "update", "remove"]},
                        "section": {
                            "type": "string",
                            "enum": [
                                "room",
                                "openings",
                                "architecture_modules",
                                "placements",
                                "action_zones",
                                "lighting",
                            ],
                        },
                        "target_id": {"type": "string"},
                        "value": patch_value_schema,
                    },
                    "required": ["op", "section"],
                },
            },
        },
        "required": ["status", "summary", "issues", "patches"],
    }
