"""nss_compiler.py — Deterministic NSS v0.2 Boneyard & Title Page Compiler.

Decouples macro-narrative planning (StoryOutline) from micro-textual formatting.
Emits 100% linter-compliant Title Page, /*== CAST == ... == PROPS == ... == ZONES == ... == SETS == ... ==*/
and genre-specific boneyard declaration blocks (== LOOP ==, == CAMERAS ==, == GRAPHICS ==, == SERIES ==, == MOTIFS ==)
plus an optional == COVERAGE == block for explicit camera-coverage requirements
without spending LLM tokens.
"""

import os
import re
import json
import difflib
from datetime import datetime
from typing import Optional, Dict, Any, List

from schemas import (
    StoryOutline,
    CharacterSpec,
    PropSpec,
    ZoneSpec,
    SetSpec,
    CoverageSpec,
    ProductionConstraintsSpec,
)


def normalize_entity_name(name: str, prefix: str = "") -> str:
    """Strip existing sigils and whitespace, uppercase, and optionally prepend sigil."""
    clean = re.sub(r"^[@\$\#\%\{\}\^&]+", "", name.strip())
    clean = re.sub(r"['’][sS]\b", "", clean)
    clean = re.sub(r"[^A-Za-z0-9_]+", "_", clean).strip("_").upper()
    return f"{prefix}{clean}"


def normalize_zone_name(name: str) -> str:
    """Normalize zone name inside braces, e.g. '{table}' -> 'table'."""
    clean = name.strip().strip("{}")
    clean = re.sub(r"[^a-zA-Z0-9_]+", "_", clean).strip("_").lower()
    return clean


_VALID_ZONE_POSTURES = {"standing", "seated", "leaning", "lying", "crouching"}
_ZONE_POSTURE_ALIASES = {
    "stand": "standing",
    "standing": "standing",
    "sit": "seated",
    "sitting": "seated",
    "seated": "seated",
    "lean": "leaning",
    "leaning": "leaning",
    "lie": "lying",
    "reclining": "lying",
    "lying": "lying",
    "crouch": "crouching",
    "crouching": "crouching",
    "kneel": "crouching",
    "kneeling": "crouching",
    "squatting": "crouching",
}
_ZONE_POSTURE_RE = re.compile(
    r"\b(" + "|".join(sorted(_ZONE_POSTURE_ALIASES.keys(), key=len, reverse=True)) + r")\b",
    flags=re.IGNORECASE,
)


def normalize_zone_posture(raw_posture: Optional[str]) -> str:
    """Normalizes free-text/compound zone postures into the 5-value NSS enum."""
    s = (raw_posture or "").strip().lower()
    if s in _VALID_ZONE_POSTURES:
        return s
    m = _ZONE_POSTURE_RE.search(s)
    if m:
        return _ZONE_POSTURE_ALIASES[m.group(1).lower()]
    return "standing"


_NON_PLAYABLE_ANCHOR_KEYWORDS = (
    "baffle",
    "overhead",
    "troffer",
    "umbilical",
    "cable_bundle",
    "backdrop",
    "venetian_blinds",
    "blinds_anchor",
)


def select_playable_catalog_zones(
    action_zones: List[Dict[str, Any]],
    limit: int = 16,
    wall_features: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Selects and ranks human-playable standing-set zones ahead of rig/camera/archetype anchors.

    Filters out camera/target anchors (`anchor_cam_*`, `anchor_target_*`), template `{tag}`
    placeholders, overhead/baffle/cable rig anchors, and `at_window_zone` on windowless sets.
    Ranks semantic named room zones (Tier 0) ahead of `ACTOR_*` archetype slots (Tier 1) and
    `Snap_*` / remaining architectural anchors (Tier 2).
    """
    if not action_zones:
        return []

    has_window = True
    if isinstance(wall_features, dict) and wall_features:
        has_window = any("window" in str(v).lower() for v in wall_features.values())

    tier0: List[Dict[str, Any]] = []
    tier1: List[Dict[str, Any]] = []
    tier2: List[Dict[str, Any]] = []
    seen: set[str] = set()

    for az in action_zones:
        raw_name = str(az.get("name") or "").strip()
        if not raw_name or "{" in raw_name or "}" in raw_name:
            continue
        norm = normalize_zone_name(raw_name)
        if not norm or norm in seen:
            continue
        if norm.startswith(("anchor_cam_", "anchor_target_")) or norm == "actor_actor_zone":
            continue
        if not has_window and norm in ("at_window_zone", "window_zone"):
            continue
        if norm.endswith("_anchor_zone") and any(k in norm for k in _NON_PLAYABLE_ANCHOR_KEYWORDS):
            continue

        seen.add(norm)
        if norm.startswith("actor_"):
            tier1.append(az)
        elif norm.startswith("snap_") or norm.endswith("_anchor_zone"):
            tier2.append(az)
        else:
            tier0.append(az)

    ranked = tier0 + tier1 + tier2
    if not ranked:
        fallback_seen: set[str] = set()
        for az in action_zones:
            raw_name = str(az.get("name") or "").strip()
            norm = normalize_zone_name(raw_name)
            if raw_name and norm and norm not in fallback_seen:
                fallback_seen.add(norm)
                ranked.append(az)
    return ranked[:limit] if limit and limit > 0 else ranked


def canonicalize_zone_refs(placement: str, declared_zones: List[str]) -> str:
    """Normalizes placement expressions, stripping trailing commentary and snapping {zone} refs.

    The architect may emit catalog-cased IDs (e.g. '{ACTOR_A_office_desk_2p_zone}'), omit a
    '_zone' suffix ('{central_garden}'), or append prose notes ('held(@EVAN) — in sock').
    Rewrites each {zone} reference to its canonical declared zone and strips trailing prose
    outside placement function calls so E004/E011 never trigger in compiled headers.
    """
    cleaned = re.sub(
        r"^\s*((?:placement\s*:\s*)?(?:held|surface|wall|floor|worn_by)\([^)]*\)).*$",
        r"\1",
        placement.strip(),
        flags=re.IGNORECASE,
    )

    m_bare = re.match(r"^(?:placement\s*:\s*)?(surface|floor|wall)\(([^)]*)\)$", cleaned, flags=re.IGNORECASE)
    if m_bare and "{" not in m_bare.group(2):
        parts = [p.strip() for p in m_bare.group(2).split(",") if p.strip()]
        if parts:
            fn_name = m_bare.group(1).lower()
            if fn_name == "wall" and len(parts) >= 2 and parts[0].lower() in ("north", "south", "east", "west"):
                parts[0], parts[1] = parts[1], parts[0]
            parts[0] = "{" + parts[0].strip("{}") + "}"
            cleaned = f"{fn_name}({', '.join(parts)})"

    def _replace(match: re.Match) -> str:
        zone_id = normalize_zone_name(match.group(1))
        if zone_id not in declared_zones:
            if f"{zone_id}_zone" in declared_zones:
                zone_id = f"{zone_id}_zone"
            else:
                close = difflib.get_close_matches(zone_id, declared_zones, n=1, cutoff=0.6)
                if close:
                    zone_id = close[0]
                elif declared_zones:
                    zone_id = declared_zones[0]
        return f"{{{zone_id}}}"

    normalized = re.sub(r"\{([^{}]+)\}", _replace, cleaned)
    # Canonicalize swapped argument order, e.g. `wall(west, {corkboard_zone})` -> `wall({corkboard_zone}, west)`
    # (CameraMountSpec uses `wall(direction, {zone})`, so the LLM sometimes mirrors that order on props).
    normalized = re.sub(
        r"\b(wall|surface)\(\s*([^,{}\s][^,{}]*?)\s*,\s*(\{[^{}]+\})\s*\)",
        r"\1(\3, \2)",
        normalized,
        flags=re.IGNORECASE,
    )
    if declared_zones and not re.match(
        r"^(?:placement\s*:\s*)?(?:held|surface|wall|floor|worn_by)\(",
        normalized.strip(),
        flags=re.IGNORECASE,
    ):
        normalized = f"surface({{{declared_zones[0]}}})"
    return normalized


def format_tics(tics: Any) -> Optional[str]:
    if not tics:
        return None
    if isinstance(tics, list):
        return "; ".join(str(t).strip() for t in tics if t)
    return str(tics).strip()


_LAYOUTS_CACHE: Optional[Dict[str, Any]] = None


def get_location_layouts() -> Dict[str, Any]:
    global _LAYOUTS_CACHE
    if _LAYOUTS_CACHE is not None:
        return _LAYOUTS_CACHE
    possible_paths = [
        os.path.join(os.path.dirname(__file__), "..", "..", "references", "location_layouts.json"),
        os.path.join(os.path.dirname(__file__), "references", "location_layouts.json"),
        os.path.abspath("references/location_layouts.json")
    ]
    for p in possible_paths:
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    _LAYOUTS_CACHE = json.load(f).get("layouts", {})
                    return _LAYOUTS_CACHE
            except Exception:
                pass
    _LAYOUTS_CACHE = {}
    return _LAYOUTS_CACHE


def find_layout_blueprint(set_id_or_trope: str) -> Optional[Dict[str, Any]]:
    layouts = get_location_layouts()
    if not layouts or not set_id_or_trope:
        return None
    target = set_id_or_trope.strip().lower()
    if target in layouts:
        return layouts[target]
    for k, bp in layouts.items():
        aliases = [a.lower() for a in bp.get("aliases", [])]
        if target in aliases:
            return bp
        for a in aliases:
            if a in target or target in a:
                return bp
    return None


_OPPOSITE_CARDINAL = {
    "north": "south",
    "south": "north",
    "east": "west",
    "west": "east",
}
_WALL_FIXTURE_KEYWORDS = {
    "console", "panel", "viewport", "porthole", "window", "telemetry",
    "monitor", "screen", "terminal", "switchboard", "dashboard",
    "instrument", "chalkboard", "whiteboard", "display", "radar",
    "sonar", "workbench",
}
_WALL_FIXTURE_SYNONYMS = {
    "viewport": ("viewport", "porthole"),
    "porthole": ("porthole", "viewport"),
    "instrument": ("instrument", "console", "telemetry", "panel"),
    "panel": ("panel", "console", "telemetry", "instrument"),
    "console": ("console", "telemetry", "panel", "instrument"),
    "telemetry": ("telemetry", "console", "panel", "instrument"),
}


def _infer_wall_fixture_facing(
    zone_name: str,
    walls: Optional[Dict[str, str]],
) -> Optional[str]:
    if not zone_name or not walls or not isinstance(walls, dict):
        return None
    tokens = [
        t for t in re.split(r"[^a-z0-9]+", zone_name.lower())
        if t in _WALL_FIXTURE_KEYWORDS
    ]
    if not tokens:
        return None
    search_terms: set[str] = set()
    for tok in tokens:
        search_terms.add(tok)
        search_terms.update(_WALL_FIXTURE_SYNONYMS.get(tok, ()))
    pattern = re.compile(
        r"\b(?:" + "|".join(re.escape(t) for t in sorted(search_terms)) + r")(?:s|es)?\b"
    )
    matched = [
        side
        for side in ("north", "south", "east", "west")
        if isinstance(walls.get(side), str) and pattern.search(walls[side].lower())
    ]
    return matched[0] if len(matched) == 1 else None


def resolve_zone_facing(
    zone_dict_or_name: Any,
    default_posture: str = "seated",
    set_id: str = "",
    explicit_facing: str = "",
    walls: Optional[Dict[str, str]] = None,
) -> str:
    """Derives intuitive cardinal facing direction (north, south, east, west) for a zone
    grounded in canonical location layout blueprints.
    """
    if isinstance(zone_dict_or_name, dict):
        if "facing_deg" in zone_dict_or_name and zone_dict_or_name["facing_deg"] is not None:
            deg = float(zone_dict_or_name["facing_deg"]) % 360
            if 45 <= deg < 135:
                return "east"
            elif 135 <= deg < 225:
                return "south"
            elif 225 <= deg < 315:
                return "west"
            else:
                return "north"
        if not explicit_facing and "facing" in zone_dict_or_name and zone_dict_or_name["facing"]:
            explicit_facing = str(zone_dict_or_name["facing"]).lower()
        raw_name = zone_dict_or_name.get("name", "")
        tags_l = [str(t).lower() for t in (zone_dict_or_name.get("archetype_tags") or [])]
    else:
        raw_name = str(zone_dict_or_name)
        tags_l = []

    name_l = raw_name.lower()
    blueprint = find_layout_blueprint(set_id) if set_id else None

    # 1. Match against canonical action zones in resolved location layout blueprint
    if blueprint and "canonical_action_zones" in blueprint:
        for caz in blueprint["canonical_action_zones"]:
            caz_id = caz.get("id", "").lower()
            caz_aliases = [a.lower() for a in caz.get("aliases", [])]
            if name_l == caz_id or name_l in caz_aliases or any(a in name_l for a in [caz_id] + caz_aliases):
                canonical_facing = caz.get("facing", "")
                if canonical_facing:
                    return canonical_facing

    # 2. Audit explicit facing for known inversion antipatterns
    if explicit_facing:
        exp_l = explicit_facing.strip().lower()
        is_office = bool(blueprint and blueprint.get("location_type") == "executive_office") or any(
            k in (set_id or "").lower() for k in ["office", "captain", "chambers", "study"]
        )
        if is_office:
            # Host chair facing north (away from entrance door) is an inversion
            if any(k in name_l for k in ["captain_at_desk", "host_at_desk", "exec_at_desk", "at_desk"]) and exp_l == "north":
                return "south"
            # Visitor chairs facing east or west (on the side flanks) is an inversion
            if ("visitor" in name_l or "guest" in name_l) and exp_l in ["east", "west"]:
                return "north"

        if "bed" in name_l and default_posture == "seated" and exp_l == "north":
            return "south"

        if default_posture == "standing" and walls:
            inferred_wall = _infer_wall_fixture_facing(name_l, walls)
            if inferred_wall and exp_l == _OPPOSITE_CARDINAL.get(inferred_wall):
                return inferred_wall

        if exp_l in ["north", "south", "east", "west"]:
            return exp_l

    # 3. Rule-based location layout semantics
    # Paired face-to-face archetype slots (ACTOR_A vs ACTOR_B across desk/table/counter/threshold)
    is_side_by_side = any(
        k in name_l for k in ("couch_2p", "car_front", "bench_park", "subway", "side_by_side")
    ) or any("side_by_side" in t for t in tags_l)
    is_face_to_face = not is_side_by_side and (
        "face_to_face_ots_2p" in tags_l
        or any(
            k in name_l
            for k in (
                "office_desk_2p", "interrogation_2p", "diner_booth_2p", "kitchen_table_2p",
                "restaurant_2p", "across_counter", "bar_counter", "threshold_2p",
                "standing_confrontation_2p", "table_2p", "desk_2p",
            )
        )
    )
    if is_face_to_face:
        if name_l.startswith("actor_a"):
            return "south"
        if name_l.startswith("actor_b"):
            return "north"

    # Office, Console & Desk Authority vs Visitor
    if any(
        k in name_l
        for k in [
            "captain_at_desk", "host_at_desk", "exec_at_desk", "desk_chair",
            "console_desk", "operator_seat", "dj_console", "judge_at_desk",
            "receptionist_at_desk", "appraiser_counter", "clerk_behind_counter",
        ]
    ):
        return "south"
    if any(
        k in name_l
        for k in [
            "visitor_chair", "visitor_seat", "guest_chair", "before_desk",
            "visitor_at_desk", "customer_counter", "customer_at_counter", "guest_mic",
        ]
    ):
        return "north"

    # Interrogation
    if "suspect" in name_l:
        return "north"
    if any(k in name_l for k in ["interrogator", "detective_seat"]):
        return "south"

    # Hospital
    if "patient" in name_l:
        return "east"

    # Dining & Table Positions
    if any(k in name_l for k in ["foot", "_s_", "seat_s", "chair_s"]) or name_l.endswith("_s"):
        return "north"
    elif any(k in name_l for k in ["head", "_n_", "seat_n", "chair_n"]) or name_l.endswith("_n"):
        return "south"
    elif any(k in name_l for k in ["table_seat_w", "dining_seat_w", "booth_w", "seat_w"]) or name_l.endswith("_w"):
        return "east"
    elif any(k in name_l for k in ["table_seat_e", "dining_seat_e", "booth_e", "seat_e"]) or name_l.endswith("_e"):
        return "west"
    elif any(k in name_l for k in ["archway", "door", "entrance", "entry", "foyer"]):
        return "west" if "archway" in name_l else "north"
    elif any(k in name_l for k in ["sideboard", "credenza", "bar"]):
        return "west"

    if "bed" in name_l and default_posture == "seated":
        return "south"

    if default_posture == "standing" and walls:
        inferred_wall = _infer_wall_fixture_facing(name_l, walls)
        if inferred_wall:
            return inferred_wall

    return "north" if default_posture == "seated" else "south"


def resolve_setting_walls(
    setting: Any,
    catalog_sets: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """Returns the wall features (north/south/east/west) for a single `SettingSpec`."""
    if getattr(setting, "missing_set_spec", None) and setting.missing_set_spec.walls:
        w = setting.missing_set_spec.walls
        return {
            "north": w.get("north", "solid architectural wall"),
            "south": w.get("south", "entryway and door frame"),
            "east": w.get("east", "large window viewing outside"),
            "west": w.get("west", "interior feature wall"),
        }
    set_entry = (catalog_sets or {}).get(getattr(setting, "set_id", ""))
    if set_entry and set_entry.get("wall_features"):
        wf = set_entry["wall_features"]
        return {side: wf.get(side, f"{side} interior wall") for side in ["north", "south", "east", "west"]}
    return {
        "north": "solid acoustic wall",
        "south": "glass doorway and entryway",
        "east": "floor-to-ceiling city window",
        "west": "interior partition wall",
    }


def resolve_set_walls(
    outline: StoryOutline,
    catalog_sets: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """Returns the wall features (north/south/east/west) the compiled SETS block will declare.

    Single source of truth shared by the header compiler and the window-wall consistency check.
    """
    return resolve_setting_walls(outline.setting, catalog_sets)


def find_window_wall_issue(
    outline: StoryOutline,
    catalog_sets: Optional[Dict[str, Any]] = None,
) -> Optional[str]:
    """Checks that the wall the story relies on for window light actually has a window.

    Returns a human-readable issue description, or None when consistent (or when the
    story does not declare a `setting.window_wall`). Wall features are free text in the
    catalog, so 'has a window' means the wall description mentions a window.
    """
    window_wall = outline.setting.window_wall
    if not window_wall:
        return None
    walls = resolve_set_walls(outline, catalog_sets)
    if "window" in walls[window_wall].lower():
        return None

    walls_with_window = [side for side, feature in walls.items() if "window" in feature.lower()]
    issue = (
        f"The story depends on window light from the {window_wall} wall (setting.window_wall = '{window_wall}'), "
        f"but set '{outline.setting.set_id}' declares that wall as: \"{walls[window_wall]}\"."
    )
    if walls_with_window:
        issue += f" This set has a window on: {', '.join(walls_with_window)}."
    else:
        issue += " This set has no window on any wall."
    return issue


_MULTI_TOD_SUFFIXES = (
    ("LATE", "AFTERNOON"),
    ("GOLDEN", "HOUR"),
    ("EARLY", "MORNING"),
    ("DEEP", "NIGHT"),
    ("MAGIC", "HOUR"),
)
_SINGLE_TOD_SUFFIXES = {
    "AFTERNOON",
    "MORNING",
    "EVENING",
    "DUSK",
    "DAWN",
    "TWILIGHT",
    "NIGHT",
    "DAY",
    "SUNSET",
    "NOON",
}
_EXTERIOR_STORY_WORDS = (
    "exterior",
    "outdoor",
    "porch",
    "yard",
    "lawn",
    "street",
    "park",
    "roof",
    "terrace",
    "plaza",
    "dock",
    "lot",
    "alley",
    "overlook",
    "courtyard",
    "beach",
    "field",
    "garden",
)
_EXTERIOR_STORY_RE = re.compile(
    r"\b(?:" + "|".join(_EXTERIOR_STORY_WORDS) + r")s?\b",
    flags=re.IGNORECASE,
)
_ROOFTOP_STORY_KEYS = (
    "rooftop",
    "roof terrace",
    "flat roof",
    "parapet",
    "penthouse roof",
    "tar-and-gravel",
    "tar rooftop",
)
_SUBURBAN_GROUND_KEYS = (
    "lawn",
    "driveway",
    "mailbox",
    "clapboard",
    "front_porch",
    "porch",
    "sidewalk",
)


def normalize_scene_slug(raw_slug: str, *, is_exterior: bool = False) -> str:
    """Normalizes snake_case or unprefixed scene slugs cleanly without duplicating EXT./INT."""
    default_prefix = "EXT." if is_exterior else "INT."
    default_tod = "LATE AFTERNOON" if is_exterior else "NIGHT"
    if not raw_slug or not raw_slug.strip():
        return f"{default_prefix} {'EXTERIOR' if is_exterior else 'ROOM'} - {default_tod}"

    slug = raw_slug.strip()
    if re.match(r"^(INT\.|EXT\.|EST\.|INT\.\/EXT\.|I\/E\.)\s+", slug, flags=re.IGNORECASE):
        if " - " not in slug:
            return f"{slug} - {default_tod}"
        return slug

    if ("_" in slug or "-" in slug) and " " not in slug:
        tokens = [t.upper() for t in re.split(r"[_-]+", slug) if t]
        prefix = default_prefix
        if tokens and tokens[0] in ("EXT", "INT", "EST"):
            prefix = f"{tokens.pop(0)}."
        tod: Optional[str] = None
        if len(tokens) >= 3 and tuple(tokens[-2:]) in _MULTI_TOD_SUFFIXES:
            tod = f"{tokens[-2]} {tokens[-1]}"
            tokens = tokens[:-2]
        elif len(tokens) >= 2 and tokens[-1] in _SINGLE_TOD_SUFFIXES:
            tod = tokens.pop()
        if not tod:
            tod = default_tod
        pretty_loc = " ".join(tokens) if tokens else ("EXTERIOR" if is_exterior else "ROOM")
        return f"{prefix} {pretty_loc} - {tod}"

    if " - " in slug:
        return f"{default_prefix} {slug}"
    return f"{default_prefix} {slug} - {default_tod}"


def find_catalog_set_mismatch_issue(
    outline: StoryOutline,
    catalog_sets: Optional[Dict[str, Any]],
    genre_config: Optional[Dict[str, Any]] = None,
) -> Optional[str]:
    """Detects when Stage 1 forced a story onto an architecturally incompatible catalog set."""
    s = outline.setting
    if not s.exists_in_catalog or not catalog_sets or s.set_id not in catalog_sets:
        return None

    story_text = f"{s.slug or ''} {s.desc or ''}".lower()
    cat_entry = catalog_sets[s.set_id] or {}
    wall_vals = " ".join(str(v) for v in (cat_entry.get("wall_features") or {}).values())
    cat_head_text = f"{s.set_id.replace('_', ' ')} {cat_entry.get('summary', '')} {wall_vals}".lower()
    cat_text = f"{cat_head_text} {cat_entry.get('description', '')}".lower()

    if (
        re.search(
            rf"\b(?:uses|reuses|dressed\s+as|repurposed\s+as)\b.*\b{re.escape(s.set_id.lower())}\b",
            story_text,
        )
        or "footprint but is dressed as" in story_text
    ):
        return (
            f"Setting description admits repurposing catalog set '{s.set_id}' with mismatched architecture; "
            f"reusing its catalog walls and zones will contradict the story."
        )

    is_rooftop = any(k in story_text for k in _ROOFTOP_STORY_KEYS)
    if (
        is_rooftop
        and not any(k in cat_head_text for k in ("roof", "terrace", "parapet"))
        and any(k in cat_text for k in _SUBURBAN_GROUND_KEYS)
    ):
        return (
            f"Rooftop story cannot reuse ground-level suburban catalog set '{s.set_id}' "
            f"(clapboard house/lawn/mailbox/driveway conflict with rooftop setting)."
        )

    is_exterior_story = (
        bool(
            ((genre_config or {}).get("capability_profile") or {})
            .get("set_and_lighting_constraints", {})
            .get("exterior_daylight")
        )
        or bool(re.match(r"^\s*EXT\.", s.slug or "", re.IGNORECASE))
        or "open sky" in story_text
        or "no interior walls" in story_text
    )
    if is_exterior_story and not _EXTERIOR_STORY_RE.search(cat_head_text):
        return (
            f"Open-air exterior story cannot reuse enclosed interior catalog set '{s.set_id}'."
        )

    return None


def detach_mismatched_catalog_set(
    outline: StoryOutline,
    catalog_sets: Optional[Dict[str, Any]],
    genre_config: Optional[Dict[str, Any]] = None,
) -> bool:
    """Detaches an incompatible catalog set into a clean custom set (`exists_in_catalog=False`)."""
    if not find_catalog_set_mismatch_issue(outline, catalog_sets, genre_config):
        return False

    s = outline.setting
    old_set_id = s.set_id
    story_text = f"{s.slug or ''} {s.desc or ''}".lower()
    is_rooftop = any(k in story_text for k in _ROOFTOP_STORY_KEYS)
    is_exterior = (
        is_rooftop
        or bool(
            ((genre_config or {}).get("capability_profile") or {})
            .get("set_and_lighting_constraints", {})
            .get("exterior_daylight")
        )
        or bool(re.match(r"^\s*EXT\.", s.slug or "", re.IGNORECASE))
        or "open sky" in story_text
        or "no interior walls" in story_text
    )

    norm_slug = normalize_scene_slug(s.slug or "", is_exterior=is_exterior)
    m_loc = re.match(
        r"^(?:INT\.|EXT\.|EST\.|INT\.\/EXT\.|I\/E\.)\s+(.+?)(?:\s+-\s+.*)?$",
        norm_slug,
        flags=re.IGNORECASE,
    )
    raw_id = m_loc.group(1) if m_loc else (old_set_id or "custom_set")
    new_set_id = re.sub(r"[^a-z0-9_]+", "_", raw_id.lower()).strip("_") or "custom_exterior"
    if new_set_id == old_set_id or new_set_id in (catalog_sets or {}):
        new_set_id = f"{new_set_id}_custom"

    cat_entry = (catalog_sets or {}).get(old_set_id) or {}
    cat_zone_names = {
        normalize_zone_name(z.get("name", ""))
        for z in (cat_entry.get("action_zones") or [])
        if z.get("name")
    }
    kept_zones: List[str] = []
    for z in (s.zones or []):
        nz = normalize_zone_name(z)
        if nz and nz not in cat_zone_names and nz not in kept_zones:
            kept_zones.append(nz)

    if len(kept_zones) < 3:
        if is_rooftop:
            defaults = ["parapet_edge_zone", "center_garden_beds_zone", "access_bulkhead_zone"]
        elif is_exterior:
            defaults = ["west_perimeter_zone", "center_ground_zone", "east_threshold_zone"]
        else:
            defaults = ["entry_threshold_zone", "center_floor_zone", "far_perimeter_zone"]
        for dz in defaults:
            if dz not in kept_zones and len(kept_zones) < 3:
                kept_zones.append(dz)

    s.set_id = new_set_id
    s.exists_in_catalog = False
    s.slug = norm_slug
    s.zones = kept_zones

    if s.missing_set_spec is None:
        if is_rooftop:
            walls = {
                "north": "low tar-and-gravel concrete parapet overlooking neighboring rooftops",
                "south": "open-air rooftop perimeter overlooking the street below",
                "east": "stairwell access bulkhead door opening onto the flat roof",
                "west": "open sky and rooftop gravel-ballasted HVAC edge",
            }
        elif is_exterior:
            walls = {
                "north": "open-air far perimeter and natural horizon",
                "south": "foreground open-air walkway and entry edge",
                "east": "open sky and eastern exterior boundary",
                "west": "open-air western boundary and landscape feature",
            }
        else:
            walls = {
                "north": "solid architectural back wall",
                "south": "entrance doorway",
                "east": "side wall with window",
                "west": "side architectural wall",
            }
        s.missing_set_spec = SetSpec(
            set_id=new_set_id,
            slug=norm_slug,
            description=s.desc,
            dimensions_m=[14.0, 12.0, 8.8] if is_exterior else [7.0, 6.0, 2.8],
            walls=walls,
            zones=[
                ZoneSpec(
                    id=z,
                    posture="standing",
                    furniture=f"{z.replace('_', ' ')} area",
                    facing="south",
                )
                for z in kept_zones
            ],
            hero_props=[],
            lighting={
                "key": "exterior golden hour" if is_exterior else "overhead_soft_tungsten 3200K",
                "fill": "4000K",
                "contrast": "3:1",
                "palette": "warm amber golden hour" if is_exterior else "atmospheric balanced",
            },
            compatible_archetypes=[],
        )

    return True


OFF_CAMERA_PRESENCES = ("voice_only", "flashback_only")
# Project Overlord's archetype compliance gate accepts rooms down to 95% of an archetype's room_size_m.
ARCHETYPE_DIMENSION_TOLERANCE = 0.95


def align_new_set_spec_with_archetypes(
    outline: StoryOutline,
    archetype_manifest: Optional[Dict[str, Any]],
) -> List[str]:
    """Makes a NEW set's `missing_set_spec` buildable by Project Overlord without surprises.

    1. Keeps only `compatible_archetypes` the on-camera cast can actually fill (an archetype needing
       2 actors is useless, and inflates the room, in a 1-person story).
    2. Grows `dimensions_m` to the kept archetypes' `room_size_m` minimums, because Project Overlord
       rejects (and silently upsizes) smaller rooms.

    Mutates `outline` in place and returns human-readable notes describing each change.
    """
    spec = outline.setting.missing_set_spec
    if spec is None or not archetype_manifest:
        return []

    notes: List[str] = []
    on_camera_count = max(1, sum(
        1 for c in outline.characters if (c.presence or "in_frame") not in OFF_CAMERA_PRESENCES
    ))

    known = [a for a in spec.compatible_archetypes if a in archetype_manifest]
    unknown = [a for a in spec.compatible_archetypes if a not in archetype_manifest]
    if unknown:
        notes.append(f"Dropped archetype(s) not in the archetype manifest: {', '.join(unknown)}.")

    fillable = [a for a in known if int(archetype_manifest[a].get("num_actors", 1)) <= on_camera_count]
    too_many_actors = [a for a in known if a not in fillable]
    if not fillable and on_camera_count == 1 and "monologue_solo" in archetype_manifest:
        fillable = ["monologue_solo"]
    if fillable and too_many_actors:
        notes.append(
            f"Dropped archetype(s) needing more on-camera actors than the story has ({on_camera_count}): "
            f"{', '.join(too_many_actors)}."
        )
    elif not fillable:
        fillable = known  # nothing fits better; keep the architect's choice rather than emptying the list
    if fillable != spec.compatible_archetypes:
        spec.compatible_archetypes = fillable

    if fillable and len(spec.dimensions_m) == 3:
        required = [
            max(float(archetype_manifest[a].get("room_size_m", [0.0, 0.0, 0.0])[axis]) for a in fillable)
            for axis in range(3)
        ]
        current = [float(d) for d in spec.dimensions_m]
        grown = [
            req if cur < req * ARCHETYPE_DIMENSION_TOLERANCE else cur
            for cur, req in zip(current, required)
        ]
        if grown != current:
            spec.dimensions_m = grown
            notes.append(
                f"Grew dimensions_m from {current} to {grown} (minimum room size for "
                f"{', '.join(fillable)}); Project Overlord rejects smaller rooms. "
                f"Room size quoted in the set description text was not rewritten."
            )
    return notes


def _sanitize_voice_filename(
    voice_val: Optional[str],
    char_tag: str,
    sex: Optional[str] = None,
    age: Optional[str] = None,
) -> tuple[str, Optional[str]]:
    """Ensures `voice:` in the NSS header is a clean `.wav`/`.mp3` filename rather than prose.

    If `voice_val` is a full prose description (contains spaces or >50 chars), synthesizes a
    canonical filename slug (e.g. `male_50s_baritone_finch.wav`) and returns the prose string
    as a fallback `voice_profile`.
    """
    name_slug = re.sub(r"[^a-z0-9_]", "", char_tag.lstrip("@").lower()) or "character"
    if not voice_val or not voice_val.strip():
        return f"voices/{char_tag.replace('@', '')}.wav", None

    cleaned = voice_val.strip().rstrip(".")
    # Detect prose descriptions masquerading as a voice filename
    if " " in cleaned or len(cleaned) > 50:
        sex_slug = re.sub(r"[^a-z0-9]", "", (sex or "").lower())
        age_slug = re.sub(r"[^a-z0-9]", "", (age or "").lower())
        reg_match = re.search(
            r"\b(baritone|tenor|bass|alto|contralto|soprano|mezzo)\b",
            cleaned,
            flags=re.IGNORECASE,
        )
        reg_slug = reg_match.group(1).lower() if reg_match else ""
        parts = [p for p in (sex_slug, age_slug, reg_slug, name_slug) if p]
        slug = "_".join(parts) if parts else name_slug
        return f"{slug}.wav", voice_val.strip()

    if not re.search(r"\.(wav|mp3)$", cleaned, flags=re.IGNORECASE):
        cleaned += ".wav"
    return cleaned, None


def _resolve_catalog_zone_posture(z_id: str, tags: List[str]) -> str:
    """Derives zone posture ('seated' vs 'standing') from catalog archetype_tags without
    misclassifying standing counter zones whose tags contain 'standing_over_seated'.
    """
    lower_tags = [t.lower() for t in (tags or [])]
    if any(
        t in ("working_at_counter", "working_at_appliance", "standing_over_seated")
        or t.startswith("standing_")
        or t.startswith("working_")
        for t in lower_tags
    ):
        return "standing"
    if any(
        t in ("seated", "listening_seated", "two_shot_seated")
        or t.startswith("seated_")
        or (t.endswith("_seated") and t != "standing_over_seated")
        for t in lower_tags
    ):
        return "seated"
    return "standing"


def compile_nss_header(
    outline: StoryOutline,
    genre_config: Optional[Dict[str, Any]] = None,
    catalog_sets: Optional[Dict[str, Any]] = None,
) -> str:
    """Deterministically compiles the Title Page and boneyard block from a StoryOutline."""
    title = outline.title.strip().upper()
    date_str = datetime.now().strftime("%Y-%m-%d")
    genre_id = outline.genre_id or (genre_config.get("genre_id") if genre_config else "one_room_mystery")

    lines: List[str] = [
        f"Title: {title}",
        "Author: Screenwriter Agent",
        f"Draft date: {date_str}",
        "Format: NoosphereScreenplay v0.2",
        f"Genre: {genre_id}",
        "Global Style: Cinematic",
        "",
        "/*== CAST ==",
    ]

    # 1. CAST
    all_settings: List[Any] = [outline.setting] + list(getattr(outline, "additional_settings", None) or [])
    recurring_cast_tags = {
        normalize_entity_name(rc, prefix="@")
        for rc in ((outline.series_spec.recurring_cast if outline.series_spec else None) or [])
        if rc
    }
    series_persists_tags = {
        normalize_entity_name(sp, prefix="$")
        for sp in ((outline.series_spec.series_persists if outline.series_spec else None) or [])
        if sp
    }
    has_series = bool(outline.series_spec or genre_id in ("cursed_pawn_shop", "twist_tales"))

    for char in outline.characters:
        char_tag = normalize_entity_name(char.name, prefix="@")
        lines.append(char_tag)

        # Check for voice-only presence (e.g. unseen telephone caller in open_line)
        is_voice_only = (getattr(char, "presence", None) == "voice_only") or ("voice_only" in (char.role or "").lower())
        if is_voice_only:
            lines.append("presence: voice_only")
            voice_path, fallback_vp = _sanitize_voice_filename(
                char.voice, char_tag, getattr(char, "sex", None), getattr(char, "age", None)
            )
            lines.append(f"voice: {voice_path}")
            vp_text = (char.voice_profile or fallback_vp or "").strip()
            if vp_text:
                lines.append(f"voice_profile: {vp_text}")
            if char.engine:
                lines.append(f"engine: {char.engine.strip()}")
            if getattr(char, "audio_bed", None) and isinstance(char.audio_bed, dict):
                lines.append("audio_bed:")
                for k, v in char.audio_bed.items():
                    lines.append(f"  {k}: {v}")
            else:
                lines.append("audio_bed:")
                lines.append("  claimed: quiet domestic room")
                lines.append("  actual: muffled traffic hum and distant industrial machinery")
            lines.append("")
            continue

        dna = char.dna.strip() if char.dna and len(char.dna.strip()) >= 10 else f"{char.name}, {char.role} in {char.wardrobe_default or 'standard attire'}"
        lines.append(f"dna: {dna}")
        if getattr(char, "render_fidelity", None):
            lines.append(f"render_fidelity: {char.render_fidelity.strip()}")
        if getattr(char, "presence", None):
            pres = char.presence.strip()
            if pres in ["on_camera", "voice_only", "voiceover", "flashback_only"]:
                lines.append(f"presence: {pres}")
            elif pres in ["in_frame", "physical", "present", "host"]:
                lines.append("presence: on_camera")
        explicit_scope = getattr(char, "scope", None)
        if explicit_scope in ("series", "episode"):
            lines.append(f"scope: {explicit_scope}")
        elif has_series:
            role_low = (char.role or "").lower()
            is_series_char = (
                char_tag in recurring_cast_tags
                or getattr(char, "presence", None) == "host"
                or any(k in role_low for k in ("host", "curator", "narrator", "shopkeeper", "proprietor"))
            )
            lines.append(f"scope: {'series' if is_series_char else 'episode'}")
        if char.sex:
            lines.append(f"sex: {char.sex.lower()}")
        if char.age:
            lines.append(f"age: {char.age}")
        voice_path, fallback_vp = _sanitize_voice_filename(
            char.voice, char_tag, getattr(char, "sex", None), getattr(char, "age", None)
        )
        lines.append(f"voice: {voice_path}")
        if char.wardrobe_default:
            lines.append(f"wardrobe_default: {char.wardrobe_default.strip()}")
        if char.engine:
            lines.append(f"engine: {char.engine.strip()}")
        tics_str = format_tics(char.tics)
        if tics_str:
            lines.append(f"tics: {tics_str}")
        if char.mask_crack:
            lines.append(f"mask_crack: {char.mask_crack.strip()}")
        if char.gait:
            lines.append(f"gait: {char.gait.strip()}")
        if char.business_default:
            lines.append(f"business_default: {char.business_default.strip()}")
        if char.softening_target:
            lines.append(f"softening_target: {char.softening_target.strip()}")
        vp_text = (char.voice_profile or fallback_vp or "").strip()
        if vp_text:
            lines.append(f"voice_profile: {vp_text}")
        lines.append("")

    # 2. PROPS
    lines.append("== PROPS ==")
    declared_zones: List[str] = []
    setting_zones_list: List[List[str]] = []
    for s in all_settings:
        if getattr(s, "missing_set_spec", None) and s.missing_set_spec.zones:
            s_zones = [normalize_zone_name(z.id) for z in s.missing_set_spec.zones]
        else:
            s_entry = (catalog_sets or {}).get(s.set_id)
            if getattr(s, "zones", None):
                raw_declared = [normalize_zone_name(z) for z in s.zones]
                raw_set = set(raw_declared)
                # Drop redundant `at_<zone>` catalog aliases when `<zone>` is already selected
                s_zones = [z for z in raw_declared if not (z.startswith("at_") and z[3:] in raw_set)]
            else:
                s_zones = ["table", "entrance", "window"]

            if s_entry and s_entry.get("action_zones"):
                catalog_zone_ids = [normalize_zone_name(az.get("name", "zone")) for az in s_entry["action_zones"]]
                catalog_zone_set = set(catalog_zone_ids)
                matched_zones: List[str] = []
                for z in s_zones:
                    resolved_z: Optional[str] = None
                    if z in catalog_zone_set:
                        resolved_z = z
                    elif f"{z}_zone" in catalog_zone_set:
                        resolved_z = f"{z}_zone"
                    else:
                        close_z = difflib.get_close_matches(z, catalog_zone_ids, n=1, cutoff=0.85)
                        if close_z:
                            resolved_z = close_z[0]
                    if resolved_z and resolved_z not in matched_zones:
                        matched_zones.append(resolved_z)
                if matched_zones:
                    s_zones = matched_zones
                else:
                    fallback_zones = select_playable_catalog_zones(
                        s_entry["action_zones"], limit=8, wall_features=s_entry.get("wall_features")
                    )
                    s_zones = [
                        normalize_zone_name(az.get("name", "zone"))
                        for az in fallback_zones
                        if normalize_zone_name(az.get("name", "zone"))
                    ]

        setting_zones_list.append(s_zones)
        for z in s_zones:
            if z not in declared_zones:
                declared_zones.append(z)

    first_zone = declared_zones[0] if declared_zones else "table"
    first_char = normalize_entity_name(outline.characters[0].name, prefix="@") if outline.characters else "@SUSPECT"
    set_spec_roles: Dict[str, str] = {}
    for s in all_settings:
        s_spec = getattr(s, "missing_set_spec", None)
        for hp in (s_spec.hero_props if s_spec else []):
            if hp.role:
                set_spec_roles[normalize_entity_name(hp.id, prefix="$")] = hp.role.lower()

    for prop in outline.props:
        prop_tag = normalize_entity_name(prop.name, prefix="$")
        prompt = prop.prompt.strip() if prop.prompt and len(prop.prompt.strip()) >= 5 else f"detailed {prop.name.replace('$', '').lower()}"
        lines.append(f"{prop_tag}: {prompt}")
        
        # Persistence for time loop and series
        if getattr(prop, "persists", None):
            lines.append("  persists: true")
        if getattr(prop, "series_persists", None) or (has_series and prop_tag in series_persists_tags):
            lines.append("  series_persists: true")

        # Placement logic
        role_lower = (prop.narrative_role or "").lower()
        name_lower = prop.name.lower()
        prompt_lower = prompt.lower()
        combo_text = f"{name_lower} {role_lower} {prompt_lower}"

        # 1. Explicit initial placement
        if getattr(prop, "initial_placement", None) and prop.initial_placement.strip():
            placement_val = canonicalize_zone_refs(prop.initial_placement.strip(), declared_zones)
            if not placement_val.startswith("placement:"):
                placement_val = f"placement: {placement_val}"
            lines.append(f"  {placement_val}")
        # 2. Explicit held_by character
        elif getattr(prop, "held_by", None) and prop.held_by.strip():
            held_char = normalize_entity_name(prop.held_by, prefix="@")
            lines.append(f"  placement: held({held_char})")
        else:
            # 3. Intelligent heuristic resolution
            matched_char = None
            for char in outline.characters:
                c_clean = normalize_entity_name(char.name, prefix="@")
                c_raw = char.name.lstrip("@").lower()
                c_role = (char.role or "").lower()
                if c_raw in combo_text or (c_role and c_role in combo_text):
                    matched_char = c_clean
                    break

            # Check if this prop is a personal portable accessory
            is_personal = any(k in combo_text for k in [
                "pocket", "notebook", "pencil", "pen", "badge", "recorder",
                "phone", "wallet", "glasses", "flask", "lighter", "cufflink", "holster"
            ])

            if matched_char and (is_personal or "held" in role_lower):
                lines.append(f"  placement: held({matched_char})")
            elif "held" in role_lower or is_personal:
                default_holder = first_char
                if any(k in combo_text for k in ["notebook", "pencil", "badge", "recorder"]):
                    for char in outline.characters:
                        if "investigat" in (char.role or "").lower() or "detective" in (char.role or "").lower():
                            default_holder = normalize_entity_name(char.name, prefix="@")
                            break
                lines.append(f"  placement: held({default_holder})")
            else:
                lines.append(f"  placement: surface({{{first_zone}}}, center)")

        # Prop role: the new-set spec's explicit hero_props role wins over the free-text narrative role
        role_text = set_spec_roles.get(prop_tag) or role_lower
        is_non_mystery = (getattr(outline, "dramatic_engine", None) or "").lower() in {
            "moral_dilemma",
            "relationship_faultline",
            "pressure_escalation",
            "worldview_collision",
        }
        has_explicit_set_spec_role = prop_tag in set_spec_roles

        if is_non_mystery and not has_explicit_set_spec_role:
            if any(k in role_text for k in ("solving_clue", "clue", "hero", "central", "leverage", "catalyst", "pivot")):
                lines.append("  role: hero")
                lines.append("  hero: true")
            elif "exhibit" in role_text:
                lines.append("  role: exhibit")
            elif "object_of_week" in role_text:
                lines.append("  role: object_of_week")
        elif "solving_clue" in role_text or "clue" in role_text:
            lines.append("  role: solving_clue")
            lines.append("  clue: true")
        elif "hero" in role_text:
            lines.append("  role: hero")
            lines.append("  hero: true")
        elif "exhibit" in role_text:
            lines.append("  role: exhibit")
        elif "object_of_week" in role_text:
            lines.append("  role: object_of_week")

        # Per-cycle states for time loops
        if getattr(prop, "cycle_states", None) and isinstance(prop.cycle_states, dict):
            for c_num, c_val in prop.cycle_states.items():
                lines.append(f"  state({c_num}): {c_val}")

        lines.append("")

    # 3. ZONES
    lines.append("== ZONES ==")
    emitted_zones: set[str] = set()
    for s, s_zones in zip(all_settings, setting_zones_list):
        s_entry = (catalog_sets or {}).get(s.set_id)
        s_walls = resolve_setting_walls(s, catalog_sets)
        if getattr(s, "missing_set_spec", None) and s.missing_set_spec.zones:
            for z in s.missing_set_spec.zones:
                z_id = normalize_zone_name(z.id)
                if z_id in emitted_zones:
                    continue
                emitted_zones.add(z_id)
                z_posture = normalize_zone_posture(z.posture)
                lines.append(f"{{{z_id}}}")
                lines.append(f"posture: {z_posture}")
                lines.append(f"furniture: {z.furniture or f'{z_id} fixture'}")
                facing = resolve_zone_facing(z_id, z_posture, set_id=s.set_id, explicit_facing=z.facing or "", walls=s_walls)
                lines.append(f"facing: {facing}")
                if z.wall:
                    lines.append(f"wall: {z.wall.lower()}")
                if z.role:
                    lines.append(f"role: {z.role.lower()}")
                lines.append("")
        elif s_entry and "action_zones" in s_entry and s_entry["action_zones"]:
            # Declare the zones the outline chose (in its order); fall back to the catalog's top 8
            # playable zones only when none of them exist in the catalog. Declaring unchosen zones causes W006.
            catalog_by_id = {normalize_zone_name(az.get("name", "zone")): az for az in s_entry["action_zones"]}
            selected_zones = [catalog_by_id[z] for z in s_zones if z in catalog_by_id]
            fallback_zones = select_playable_catalog_zones(
                s_entry["action_zones"], limit=8, wall_features=s_entry.get("wall_features")
            )
            for az in selected_zones or fallback_zones:
                raw_name = az.get("name", "zone")
                z_id = normalize_zone_name(raw_name)
                if z_id in emitted_zones:
                    continue
                emitted_zones.add(z_id)
                tags = az.get("archetype_tags", [])
                posture = _resolve_catalog_zone_posture(z_id, tags)
                furniture = f"{z_id.replace('_', ' ')} area"
                lines.append(f"{{{z_id}}}")
                lines.append(f"posture: {posture}")
                lines.append(f"furniture: {furniture}")
                facing = resolve_zone_facing(az, posture, set_id=s.set_id, walls=s_walls)
                lines.append(f"facing: {facing}")
                lines.append("")
        else:
            for z_raw in s_zones:
                z_id = normalize_zone_name(z_raw)
                if z_id in emitted_zones:
                    continue
                emitted_zones.add(z_id)
                posture = "seated" if any(k in z_id for k in ("seat", "table", "chair", "sofa", "stool")) else "standing"
                furniture = f"standard {z_id.replace('_', ' ')} fixture"
                lines.append(f"{{{z_id}}}")
                lines.append(f"posture: {posture}")
                lines.append(f"furniture: {furniture}")
                facing = resolve_zone_facing(z_id, posture, set_id=s.set_id, walls=s_walls)
                lines.append(f"facing: {facing}")
                lines.append("")

    # 4. SETS
    lines.append("== SETS ==")
    is_exterior = bool(
        (genre_config or {})
        .get("capability_profile", {})
        .get("set_and_lighting_constraints", {})
        .get("exterior_daylight")
    )
    first_set_tag = ""
    first_set_id = ""
    for s, s_zones in zip(all_settings, setting_zones_list):
        s_entry = (catalog_sets or {}).get(s.set_id)
        s_new_spec = getattr(s, "missing_set_spec", None)
        slug = normalize_scene_slug(s.slug or "", is_exterior=is_exterior)

        slug_match = re.search(r"^(?:INT\.|EXT\.|EST\.|INT\.\/EXT\.|I\/E\.)\s+(.+?)(?:\s+-\s+|$)", slug)
        set_tag_raw = slug_match.group(1).strip() if slug_match else s.set_id
        s_tag = normalize_entity_name(set_tag_raw, prefix="#")

        s_id = re.sub(r"[^a-z0-9_]+", "_", s.set_id.lower()).strip("_") or "main_room"
        if not first_set_tag:
            first_set_tag = s_tag
            first_set_id = s_id

        desc = s.desc.strip() if s.desc and len(s.desc.strip()) >= 10 else f"A detailed interior standing set: {s.set_id}"

        lines.append(s_tag)
        lines.append(f"slug: {slug}")
        lines.append(f"set_id: {s_id}")
        lines.append(f"desc: {desc}")

        dims = [6.0, 5.0, 2.8]
        if s_new_spec and s_new_spec.dimensions_m:
            dims = s_new_spec.dimensions_m
        elif s_entry and "dimensions_m" in s_entry and len(s_entry["dimensions_m"]) == 3:
            dims = s_entry["dimensions_m"]
        lines.append(f"size_m: [{dims[0]}, {dims[1]}, {dims[2]}]")

        zone_refs = ", ".join(f"{{{z}}}" for z in s_zones)
        lines.append(f"zones: {zone_refs}")

        # Project Overlord build hints for a NEW set, so `cli.ts compile-set-spec` reproduces them
        if s_new_spec:
            if s_new_spec.cinematic_trope:
                lines.append(f"cinematic_trope: {s_new_spec.cinematic_trope}")
            if s_new_spec.lighting_preset:
                lines.append(f"lighting_preset: {s_new_spec.lighting_preset}")
            if s_new_spec.dressing_kits:
                lines.append(f"dressing_kits: {', '.join(s_new_spec.dressing_kits)}")
            if s_new_spec.compatible_archetypes:
                lines.append(f"compatible_archetypes: {', '.join(s_new_spec.compatible_archetypes)}")

        lines.append("walls:")
        for side, feature in resolve_setting_walls(s, catalog_sets).items():
            lines.append(f"  {side}: {feature}")

        lines.append("lighting:")
        if s_new_spec and s_new_spec.lighting:
            l = s_new_spec.lighting
            lines.append(f"  key: {l.get('key', 'overhead_soft_tungsten 3200K')}")
            lines.append(f"  fill: {l.get('fill', '4000K')}")
            raw_contrast = str(l.get('contrast', '5:1'))
            m_ratio = re.search(r'\b\d+:\d+\b', raw_contrast)
            contrast_val = m_ratio.group(0) if m_ratio else '5:1'
            lines.append(f"  contrast: {contrast_val}")
            palette = l.get('palette', 'warm amber, muted grey, slate blue')
            if isinstance(palette, list):
                # A Python list would otherwise be emitted as its repr ("['a', 'b']") and leak into set_spec.json.
                palette = ", ".join(str(p) for p in palette)
            lines.append(f"  palette: {palette}")
            lines.append(f"  film: {l.get('film', 'Fujifilm Superia 400')}")
        elif s_entry and "lighting_style" in s_entry and s_entry["lighting_style"]:
            lines.append(f"  key: {s_entry['lighting_style']}")
            lines.append("  fill: 4000K")
            lines.append("  contrast: 3:1")
            lines.append("  palette: atmospheric moody shadows")
            lines.append("  film: Kodak Vision3 500T")
        else:
            lines.append("  key: overhead_soft_tungsten 3200K")
            lines.append("  fill: 4000K")
            lines.append("  contrast: 3:1")
            lines.append("  palette: cool charcoal, mahogany brown, muted blue")
            lines.append("  film: Fujifilm Superia 400")
        if s_new_spec and s_new_spec.lighting_states:
            # Time-of-day lighting states, in story order: `<state_id>: <kelvin>K, <day|dusk|night>`
            lines.append("lighting_states:")
            for state in s_new_spec.lighting_states:
                lines.append(f"  {normalize_zone_name(state.id)}: {state.window_kelvin}K, {state.exterior}")
        lines.append("")

    set_tag = first_set_tag
    set_id = first_set_id

    # -------------------------------------------------------------------------
    # 5. GENRE-SPECIFIC BONEYARD BLOCKS
    # -------------------------------------------------------------------------

    # == LOOP == (for time_loop_room)
    if outline.loop_spec or genre_id == "time_loop_room":
        lines.append("== LOOP ==")
        if outline.loop_spec:
            ls = outline.loop_spec
            lines.append(f"trigger: {ls.trigger}")
            lines.append("reset_state:")
            for k, v in ls.reset_state.items():
                lines.append(f"  {k}: {v}")
            if ls.persists:
                lines.append(f"persists: {', '.join(ls.persists)}")
            if ls.anchors:
                lines.append(f"anchors: {', '.join(ls.anchors)}")
        else:
            first_c = normalize_entity_name(outline.characters[0].name, prefix="@") if outline.characters else "@TRAVELER"
            exit_zone = "door" if "door" in declared_zones else declared_zones[0]
            start_zone = declared_zones[1] if len(declared_zones) > 1 else declared_zones[0]
            lines.append(f"trigger: opening the {{{exit_zone}}}")
            lines.append("reset_state:")
            lines.append(f"  {first_c}: {{{start_zone}}} standing, waking")
            for p in outline.props[:3]:
                p_tag = normalize_entity_name(p.name, prefix="$")
                if getattr(p, "persists", False):
                    continue
                lines.append(f"  {p_tag}: surface({{{start_zone}}}), default")
            persisting = [normalize_entity_name(p.name, prefix="$") for p in outline.props if getattr(p, "persists", False)]
            if not persisting and outline.props:
                persisting = [normalize_entity_name(outline.props[-1].name, prefix="$")]
            lines.append(f"persists: {', '.join(persisting)}")
            lines.append("anchors: neon blink rhythm, clock hands, room tone")
        lines.append("")

    # == CAMERAS == (for security_cam, emergency_broadcast)
    if outline.cameras or genre_id in ("security_cam", "emergency_broadcast"):
        lines.append("== CAMERAS ==")
        if outline.cameras:
            for cam in outline.cameras:
                c_id = normalize_entity_name(cam.id, prefix="%")
                lines.append(c_id)
                lines.append(f"mount: {cam.mount}")
                lines.append(f"lens: {cam.lens}")
                lines.append(f"mode: {cam.mode}")
                if cam.degradation:
                    lines.append(f"degradation: {cam.degradation}")
                if cam.osd:
                    osd_val = cam.osd if cam.osd.startswith('"') else f'"{cam.osd}"'
                    lines.append(f"osd: {osd_val}")
                lines.append("")
        elif genre_id == "emergency_broadcast":
            lines.append("%STUDIO_A")
            lines.append(f"mount: wall(south, {{{declared_zones[0]}}}), height_m: 1.6")
            lines.append("lens: 35mm portrait, tilt: 0")
            lines.append("mode: broadcast_clean")
            lines.append("degradation: none, 4K, 30fps")
            lines.append("osd: none — graphics composited separately")
            lines.append("")
            lines.append("%FEED_REMOTE")
            lines.append("mount: remote_handheld, height_m: 1.5")
            lines.append("lens: phone_wide portrait, tilt: variable")
            lines.append("mode: color_night_phone")
            lines.append("degradation: 1080p, 24fps, sensor_noise, stabilizer_warp")
            lines.append("osd: none")
            lines.append("")
        else:
            # security_cam default feeds
            for idx, z in enumerate(declared_zones[:4], 1):
                lines.append(f"%CAM_{idx:02d}_{z.upper()}")
                lines.append(f"mount: wall(south, {{{z}}}), height_m: 2.8")
                lines.append("lens: 3.6mm wide, tilt: -20")
                lines.append("mode: color_lowlight" if idx == 1 else "ir_nightvision")
                lines.append("degradation: 720p, 12fps, h264_macroblocking" if idx == 1 else "480p, 8fps, ir_bloom")
                lines.append(f'osd: "CAM {idx:02d} {z.upper()} | %H:%M:%S"')
                lines.append("")

    # == GRAPHICS == (for emergency_broadcast, oral_history)
    if outline.graphics or genre_id in ("emergency_broadcast", "oral_history"):
        lines.append("== GRAPHICS ==")
        if outline.graphics:
            for gfx in outline.graphics:
                g_id = normalize_entity_name(gfx.id, prefix="^")
                lines.append(g_id)
                lines.append(f"kind: {gfx.kind}")
                lines.append(f"position: {gfx.position}")
                lines.append(f"style: {gfx.style}")
                lines.append("")
        else:
            lines.append("^BUG")
            lines.append("kind: bug")
            lines.append("position: top_left")
            lines.append("style: LIVE BROADCAST, red indicator, local clock")
            lines.append("")
            lines.append("^TICKER")
            lines.append("kind: ticker")
            lines.append("position: bottom")
            lines.append("style: dark red banner, white bold text, streaming alerts")
            lines.append("")
            lines.append("^LOWER_THIRD")
            lines.append("kind: lower_third")
            lines.append("position: bottom_third")
            lines.append("style: two-tone charcoal and scarlet name card")
            lines.append("")

    # == SERIES == (for cursed_pawn_shop, twist_tales)
    if outline.series_spec or genre_id in ("cursed_pawn_shop", "twist_tales"):
        lines.append("== SERIES ==")
        if outline.series_spec:
            ss = outline.series_spec
            lines.append(f"series_id: {ss.series_id}")
            lines.append(f"episode: {ss.episode}")
            lines.append(f"standing_set: {ss.standing_set}")
            lines.append(f"recurring_cast: {', '.join(ss.recurring_cast)}")
            lines.append(f"series_persists: {', '.join(ss.series_persists)}")
            lines.append(f"series_anchors: {', '.join(ss.series_anchors)}")
        else:
            first_c = normalize_entity_name(outline.characters[0].name, prefix="@") if outline.characters else "@HOST"
            p_persist = normalize_entity_name(outline.props[0].name, prefix="$") if outline.props else "$RECORD_BOOK"
            lines.append(f"series_id: {genre_id}_anthology")
            lines.append("episode: 1")
            lines.append(f"standing_set: {set_id}")
            lines.append(f"recurring_cast: {first_c}")
            lines.append(f"series_persists: {p_persist}")
            lines.append("series_anchors: room architecture, entry door bell, counter fixture")
        lines.append("")

    # == MOTIFS == (for noir_confession, heist_reconstruction)
    if genre_id in ("noir_confession", "heist_reconstruction"):
        lines.append("== MOTIFS ==")
        if outline.motifs:
            for motif in outline.motifs:
                m_name = normalize_entity_name(motif.name, prefix="&")
                lines.append(m_name)
                lines.append(f"dna: {motif.dna}")
                lines.append("")
        else:
            lines.append("&RECURRING_SHADOW")
            lines.append("dna: sharp diagonal Venetian blind shadow bars cutting across the subject")
            lines.append("")

    # == COVERAGE == (explicit camera-coverage requirements from the user prompt)
    cov = outline.coverage
    if cov and (cov.subject or cov.min_shots or cov.shot_sizes or cov.heights or cov.orientations):
        lines.append("== COVERAGE ==")
        if cov.subject:
            subj_norm = normalize_entity_name(cov.subject, prefix="@")
            declared_char_ids = {normalize_entity_name(c.name, prefix="@") for c in outline.characters}
            if subj_norm in declared_char_ids:
                lines.append(f"subject: {subj_norm}")
        if cov.min_shots:
            lines.append(f"min_shots: {cov.min_shots}")
        if cov.shot_sizes:
            lines.append(f"shot_sizes: {', '.join(cov.shot_sizes)}")
        if cov.heights:
            lines.append(f"heights: {', '.join(cov.heights)}")
        if cov.orientations:
            lines.append(f"orientations: {', '.join(cov.orientations)}")
        lines.append("")

    lines.append("==*/")
    lines.append("")
    lines.append(set_tag)
    lines.append("")

    return "\n".join(lines)


_DIALOGUE_CUE_LINE_RE = re.compile(r"^[A-Z][A-Z0-9_ ]*(?:\s*\([^)]+\))?$")
_CLOSING_TRANSITIONS = {"FADE OUT.", "CUT.", "FADE TO BLACK.", "SMASH CUT TO BLACK."}


def _is_dialogue_cue_line(stripped: str, raw_line: str) -> bool:
    if not stripped or stripped in _CLOSING_TRANSITIONS:
        return False
    if stripped.startswith((">>", "> >", "#", "/*", "==", "@", "$", "{", "^", "&")):
        return False
    if raw_line.startswith("    ") or stripped == "blocking:":
        return False
    if any(stripped.startswith(p) for p in ("INSERT SHOT", "INSERT:", "CLOSE ON", "WS,", "MS,", "MCU,", "CU,", "ECU,", "OTS,", "POV,", "EWS,", "MWS,")):
        return False
    return bool(_DIALOGUE_CUE_LINE_RE.match(stripped))


def _sanitize_spoken_dialogue_line(line: str) -> str:
    """Strips accidental `$PROP` or `{zone}` sigils from spoken dialogue so W005 cannot be introduced."""
    cleaned = re.sub(r"\$([A-Z][A-Z0-9_]*)", lambda m: m.group(1).replace("_", " ").lower(), line)
    cleaned = re.sub(r"\{([a-z0-9_]+)\}", lambda m: m.group(1).replace("_zone", "").replace("_", " "), cleaned)
    return cleaned.strip()


def _extract_dialogue_turns(body_text: str) -> Dict[tuple[int, str, int], tuple[Optional[str], List[str]]]:
    """Indexes dialogue turns by `(beat_index, speaker_key, turn_ordinal_in_beat)` -> `(parenthetical, spoken_lines)`."""
    turns: Dict[tuple[int, str, int], tuple[Optional[str], List[str]]] = {}
    beat_idx = 0
    per_beat_counts: Dict[tuple[int, str], int] = {}
    lines = body_text.splitlines()
    i = 0
    while i < len(lines):
        raw = lines[i]
        stripped = raw.strip()
        if stripped.startswith((">>", "> >")):
            beat_idx += 1
            i += 1
            continue
        if _is_dialogue_cue_line(stripped, raw):
            speaker_key = re.sub(r"\s*\([^)]+\)$", "", stripped).strip().replace(" ", "_")
            paren: Optional[str] = None
            spoken: List[str] = []
            j = i + 1
            while j < len(lines):
                nxt_raw = lines[j]
                nxt = nxt_raw.strip()
                if not nxt:
                    break
                if nxt.startswith((">>", "> >", "#")) or nxt in _CLOSING_TRANSITIONS or _is_dialogue_cue_line(nxt, nxt_raw):
                    break
                if nxt.startswith("(") and nxt.endswith(")") and not spoken and paren is None:
                    paren = nxt
                else:
                    san = _sanitize_spoken_dialogue_line(nxt)
                    if san:
                        spoken.append(san)
                j += 1
            if spoken:
                ord_idx = per_beat_counts.get((beat_idx, speaker_key), 0)
                per_beat_counts[(beat_idx, speaker_key)] = ord_idx + 1
                turns[(beat_idx, speaker_key, ord_idx)] = (paren, spoken)
            i = j
            continue
        i += 1
    return turns


def merge_dialogue_polish(original_nss: str, polished_nss: str) -> tuple[str, int]:
    """Splices rewritten dialogue/parentheticals from `polished_nss` onto `original_nss`.

    Guarantees 100% byte-identical preservation of the `/*== ... ==*/` header, `#SET` headings,
    `>>` beat directives, `blocking:` blocks, and every action line (`@CHAR`, `$PROP`, `{zone}`).
    Returns `(merged_nss, replaced_turn_count)`.
    """
    if not original_nss or not polished_nss or not polished_nss.strip():
        return original_nss, 0

    orig_split = re.split(r"(==\\?\*/)", original_nss, maxsplit=1)
    if len(orig_split) == 3:
        orig_prefix = orig_split[0] + orig_split[1]
        orig_body = orig_split[2]
    else:
        orig_prefix = ""
        orig_body = original_nss

    pol_split = re.split(r"==\\?\*/", polished_nss, maxsplit=1)
    pol_body = pol_split[-1]
    polished_turns = _extract_dialogue_turns(pol_body)
    if not polished_turns:
        return original_nss, 0

    out_lines: List[str] = []
    beat_idx = 0
    per_beat_counts: Dict[tuple[int, str], int] = {}
    replaced = 0
    lines = orig_body.splitlines()
    i = 0
    while i < len(lines):
        raw = lines[i]
        stripped = raw.strip()
        if stripped.startswith((">>", "> >")):
            beat_idx += 1
            out_lines.append(raw)
            i += 1
            continue
        if _is_dialogue_cue_line(stripped, raw):
            speaker_key = re.sub(r"\s*\([^)]+\)$", "", stripped).strip().replace(" ", "_")
            j = i + 1
            orig_turn_lines: List[str] = []
            has_spoken = False
            while j < len(lines):
                nxt_raw = lines[j]
                nxt = nxt_raw.strip()
                if not nxt:
                    break
                if nxt.startswith((">>", "> >", "#")) or nxt in _CLOSING_TRANSITIONS or _is_dialogue_cue_line(nxt, nxt_raw):
                    break
                if not (nxt.startswith("(") and nxt.endswith(")")):
                    has_spoken = True
                orig_turn_lines.append(nxt_raw)
                j += 1
            if has_spoken:
                ord_idx = per_beat_counts.get((beat_idx, speaker_key), 0)
                per_beat_counts[(beat_idx, speaker_key)] = ord_idx + 1
                key = (beat_idx, speaker_key, ord_idx)
                if key in polished_turns:
                    new_paren, new_spoken = polished_turns[key]
                    out_lines.append(raw)
                    if new_paren:
                        out_lines.append(new_paren)
                    out_lines.extend(new_spoken)
                    replaced += 1
                else:
                    out_lines.append(raw)
                    out_lines.extend(orig_turn_lines)
            else:
                out_lines.append(raw)
                out_lines.extend(orig_turn_lines)
            i = j
            continue
        out_lines.append(raw)
        i += 1

    trailing_nl = "\n" if original_nss.endswith("\n") else ""
    merged_body = "\n".join(out_lines)
    return f"{orig_prefix}{merged_body}{trailing_nl}", replaced


def split_prompt_and_test_focus(prompt: str) -> tuple[str, str]:
    """Splits a user prompt into (story_premise, test_focus_constraints).

    Separating TEST FOCUS constraints from the story premise prevents camera/lighting
    test requirements from replacing the dramatic plot structure.
    """
    if not prompt:
        return "", ""
    m = re.search(r"\bTEST\s+FOCUS\s*:\s*", prompt, flags=re.IGNORECASE)
    if not m:
        return prompt.strip(), ""
    premise = prompt[:m.start()].strip()
    test_focus = prompt[m.end():].strip()
    return premise, test_focus


_ROLE_PLACEHOLDER_SUBJECTS = {
    "ENSEMBLE", "PROTAGONIST", "TABLETOP", "SCREEN", "SPECIMEN",
    "SUBJECT", "HOST", "ANCHOR", "DEPONENT", "ASTRONAUT", "NONE", "NULL",
}


def resolve_automatic_capability_constraints(
    genre_config: Optional[Dict[str, Any]],
    premise: str = "",
    explicit_test_focus: str = "",
    axis_override: Optional[str] = None,
) -> tuple[str, ProductionConstraintsSpec, Optional[CoverageSpec]]:
    """Derives structured production & capability constraints from `(genre_config + premise)`.

    Eliminates the need for users to append `TEST FOCUS: ...` to story prompts while
    remaining 100% backward-compatible when an explicit `TEST FOCUS:` string or `--axis`
    override is provided.
    """
    cfg = genre_config or {}
    profile = cfg.get("capability_profile") or {}
    combined_lower = f"{premise} {explicit_test_focus}".lower()

    active_axes: List[str] = list(dict.fromkeys(
        list(profile.get("primary_axes") or []) + list(profile.get("secondary_axes") or [])
    ))
    cast_cfg = dict(profile.get("cast_constraints") or {})
    block_cfg = dict(profile.get("blocking_constraints") or {})
    set_cfg = dict(profile.get("set_and_lighting_constraints") or {})
    cov_cfg = dict(profile.get("coverage_defaults") or {})
    directives: List[str] = list(profile.get("constraint_directives") or [])

    # Check axis_variants in capability_profile (matched by axis_override or premise keywords)
    variants = profile.get("axis_variants") or {}
    req_axes = [a.strip().upper() for a in (axis_override or "").split(",") if a.strip()]
    for var_key, var_spec in variants.items():
        var_key_upper = var_key.upper()
        keywords = [kw.lower() for kw in (var_spec.get("trigger_keywords") or [])]
        matched_override = any(
            req == var_key_upper or req in var_key_upper.split("_")
            for req in req_axes
        )
        matched_keyword = any(kw in combined_lower for kw in keywords)
        if matched_override or matched_keyword:
            for ax in var_spec.get("active_axes") or []:
                if ax not in active_axes:
                    active_axes.append(ax)
            cast_cfg.update(var_spec.get("cast_constraints") or {})
            block_cfg.update(var_spec.get("blocking_constraints") or {})
            set_cfg.update(var_spec.get("set_and_lighting_constraints") or {})
            if var_spec.get("coverage_defaults"):
                cov_cfg.update(var_spec["coverage_defaults"])
            for d in var_spec.get("constraint_directives") or []:
                if d not in directives:
                    directives.append(d)

    for req in req_axes:
        if req not in active_axes:
            active_axes.insert(0, req)

    # Also honor legacy explicit_test_focus substrings if supplied
    tf_lower = (explicit_test_focus or "").lower()
    if "every character speaks in every part" in tf_lower or "both characters speak in every part" in tf_lower:
        cast_cfg["all_on_camera_speak_per_part"] = True
    if "at least half the shots hold three or four" in tf_lower:
        cov_cfg["min_group_shot_ratio"] = max(float(cov_cfg.get("min_group_shot_ratio") or 0.0), 0.5)
    if "reverse angles mirror it correctly" in tf_lower or "direction of travel stays consistent" in tf_lower:
        block_cfg["mirror_direction_of_travel"] = True
        cov_cfg["mirror_direction_of_travel"] = True
        cov_cfg.setdefault("min_shots", 8)
        cov_cfg.setdefault("shot_sizes", ["WS", "MS", "MCU", "OTS", "INSERT"])
        cov_cfg.setdefault("heights", ["eye_level", "low"])
        cov_cfg.setdefault("orientations", ["three_quarter_front", "profile"])
    if "three distinct sets" in tf_lower or "3 distinct sets" in tf_lower:
        set_cfg["min_sets"] = max(int(set_cfg.get("min_sets") or 1), 3)
    if "every part visits at least two sets" in tf_lower or "every part visits at least 2 sets" in tf_lower:
        set_cfg["min_sets_per_part"] = max(int(set_cfg.get("min_sets_per_part") or 1), 2)
    if re.search(r"\bno\s+reflections?\b|\bzero\s+reflections?\b|\bnever\s+reflect", combined_lower):
        set_cfg["no_night_window_reflections"] = True

    if explicit_test_focus.strip():
        directives.append(f"Explicit Prompt Constraint: {explicit_test_focus.strip()}")

    prod_spec = ProductionConstraintsSpec(
        active_axes=active_axes,
        min_on_camera=cast_cfg.get("min_on_camera"),
        max_on_camera=cast_cfg.get("max_on_camera"),
        all_on_camera_speak_per_part=bool(cast_cfg.get("all_on_camera_speak_per_part", False)),
        visual_contrast_dna=bool(cast_cfg.get("visual_contrast_dna", False)),
        hands_only_on_camera=bool(cast_cfg.get("hands_only_on_camera", False)),
        posture_lock=block_cfg.get("posture_lock"),
        min_zones=block_cfg.get("min_zones"),
        require_zone_shift_per_beat=bool(block_cfg.get("require_zone_shift_per_beat", False)),
        min_posture_transitions=block_cfg.get("min_posture_transitions"),
        mirror_direction_of_travel=bool(block_cfg.get("mirror_direction_of_travel", False)),
        min_sets=set_cfg.get("min_sets"),
        min_sets_per_part=set_cfg.get("min_sets_per_part"),
        no_night_window_reflections=bool(set_cfg.get("no_night_window_reflections", False)),
        exterior_daylight=bool(set_cfg.get("exterior_daylight", False)),
        motivated_lighting_only=bool(set_cfg.get("motivated_lighting_only", False)),
        require_lighting_evolution=bool(set_cfg.get("require_lighting_evolution", False)),
        sustained_physical_contact=bool(block_cfg.get("sustained_physical_contact", False)),
        connected_rooms_walk=bool(block_cfg.get("connected_rooms_walk", False)),
        constraint_directives=directives,
    )

    cov_spec: Optional[CoverageSpec] = None
    if cov_cfg:
        raw_subj = cov_cfg.get("subject")
        clean_subj = None
        if raw_subj and str(raw_subj).lstrip("@").upper() not in _ROLE_PLACEHOLDER_SUBJECTS:
            clean_subj = str(raw_subj)
        cov_spec = CoverageSpec(
            subject=clean_subj,
            min_shots=cov_cfg.get("min_shots"),
            shot_sizes=list(cov_cfg.get("shot_sizes") or []),
            heights=list(cov_cfg.get("heights") or []),
            orientations=list(cov_cfg.get("orientations") or []),
            min_two_shots=cov_cfg.get("min_two_shots"),
            min_group_shot_ratio=cov_cfg.get("min_group_shot_ratio"),
            min_inserts_per_part=cov_cfg.get("min_inserts_per_part"),
            hands_only_framing=cov_cfg.get("hands_only_framing"),
            mirror_direction_of_travel=cov_cfg.get("mirror_direction_of_travel"),
        )

    bullet_lines = [f"- {d}" for d in directives]
    if cov_spec:
        cov_summary = (
            f"- Camera Coverage Target: min_shots={cov_spec.min_shots}, "
            f"shot_sizes={cov_spec.shot_sizes}, heights={cov_spec.heights}, "
            f"orientations={cov_spec.orientations}"
        )
        bullet_lines.append(cov_summary)

    constraints_block = "\n".join(bullet_lines) if bullet_lines else (
        "- Adhere to the genre's cast count, location count, and vertical framing guidelines."
    )
    return constraints_block, prod_spec, cov_spec


_CLOSED_HEADSET_RE = re.compile(
    r"\b(?:dual[- ]ear\s+over[- ]ear|dual[- ]ear|over[- ]ear(?:\s+broadcast)?\s+headset|"
    r"earcups?\s+covering\s+both\s+ears|covering\s+both\s+ears|over\s+both\s+ears)\b",
    flags=re.IGNORECASE,
)
_ROOM_HEARING_RE = re.compile(
    r"\b(?:hears?\b.*?\b(?:through\s+her\s+(?:office\s+)?window|outside|window|room|corridor|door)|"
    r"cathedral\s+bells?\s+ring|thunder\s+outside|acoustic\s+bell)\b",
    flags=re.IGNORECASE | re.DOTALL,
)
_OPEN_BLINDS_RE = re.compile(
    r"\b(?:blinds\s+are\s+open|opens?\s+the\s+(?:venetian\s+)?blinds|pulls?\s+open\s+the\s+blinds|"
    r"parts?\s+the\s+blinds\s+wide|bare\s+window\s+glass\s+at\s+night)\b",
    flags=re.IGNORECASE,
)


def find_production_story_conflicts(outline: StoryOutline, prompt: str = "") -> List[str]:
    """Detects when CAST/SETS production specifications break story logic or test constraints.

    Checks:
      1. Closed/dual-ear over-ear headsets that block direct room/window sound when the
         protagonist must hear exterior sounds directly through the room/window.
      2. Open blinds or bare lit-room window glass at night when the prompt or set forbids
         reflections ('no reflections showing another person').
    """
    conflicts: List[str] = []
    combined_story = " ".join(filter(None, [
        prompt,
        outline.logline,
        outline.incident_or_premise,
        outline.anomaly_or_flaw,
        " ".join(p.dramatic_goal for p in outline.parts),
    ]))

    needs_room_hearing = bool(_ROOM_HEARING_RE.search(combined_story))
    if needs_room_hearing:
        for char in outline.characters:
            if (char.presence or "in_frame") in OFF_CAMERA_PRESENCES:
                continue
            for field_name in ("dna", "wardrobe_default"):
                val = getattr(char, field_name, None) or ""
                if _CLOSED_HEADSET_RE.search(val):
                    conflicts.append(
                        f"{char.name}.{field_name} specifies a closed/dual-ear headset ('{_CLOSED_HEADSET_RE.search(val).group(0)}') "
                        f"covering both ears, which makes it implausible that the character hears bells/sounds directly through the window/room. "
                        f"Use a single-ear broadcast headset leaving one ear open to the room."
                    )

    forbids_reflections = bool(
        re.search(r"\bno\s+reflections?\b|\bzero\s+reflections?\b|\bnever\s+reflect", combined_story, re.IGNORECASE)
        or (outline.production_constraints and outline.production_constraints.no_night_window_reflections)
    )
    if forbids_reflections:
        for part in outline.parts:
            part_text = f"{part.dramatic_goal} {part.part_cliffhanger}"
            if _OPEN_BLINDS_RE.search(part_text):
                conflicts.append(
                    f"Part {part.part_number} opens the window blinds or exposes bare window glass at night in a lit room, "
                    f"turning the glass into a mirror and violating the 'no reflections' constraint."
                )

    return conflicts


def resolve_production_story_conflicts(
    outline: StoryOutline,
    prompt: str = "",
    genre_config: Optional[Dict[str, Any]] = None,
    axis_override: Optional[str] = None,
) -> List[str]:
    """Deterministically repairs production-spec conflicts in-place on `outline` and returns notes."""
    notes: List[str] = []
    combined_story = " ".join(filter(None, [
        prompt,
        outline.logline,
        outline.incident_or_premise,
        outline.anomaly_or_flaw,
        " ".join(p.dramatic_goal for p in outline.parts),
    ]))

    if genre_config is not None:
        premise, explicit_tf = split_prompt_and_test_focus(prompt)
        _, prod_spec, auto_cov = resolve_automatic_capability_constraints(
            genre_config,
            premise=f"{premise} {outline.logline} {outline.incident_or_premise or ''}",
            explicit_test_focus=explicit_tf,
            axis_override=axis_override,
        )
        outline.production_constraints = prod_spec
        if outline.coverage is None and auto_cov is not None and (
            outline.genre_id in ("transit_ride", "oral_history")
            or "CV" in prod_spec.active_axes
            or explicit_tf
        ):
            outline.coverage = auto_cov
            notes.append(
                f"Auto-populated outline.coverage (min_shots={auto_cov.min_shots}) from genre capability profile ({', '.join(prod_spec.active_axes)})."
            )

    if outline.coverage and outline.coverage.subject:
        subj_upper = outline.coverage.subject.lstrip("@").upper()
        declared_on_cam = [
            normalize_entity_name(c.name, prefix="@")
            for c in outline.characters
            if (c.presence or "in_frame") not in OFF_CAMERA_PRESENCES
        ]
        if subj_upper in _ROLE_PLACEHOLDER_SUBJECTS:
            outline.coverage.subject = declared_on_cam[0] if len(declared_on_cam) == 1 else None

    if _ROOM_HEARING_RE.search(combined_story):
        for char in outline.characters:
            if (char.presence or "in_frame") in OFF_CAMERA_PRESENCES:
                continue
            changed = False
            for field_name in ("dna", "wardrobe_default"):
                val = getattr(char, field_name, None) or ""
                if _CLOSED_HEADSET_RE.search(val):
                    fixed = re.sub(
                        r"with\s+silver\s+earcups?\s+covering\s+both\s+ears\s+and\s+",
                        "with a single silver earcup leaving her left ear open to the room and ",
                        val,
                        flags=re.IGNORECASE,
                    )
                    fixed = re.sub(
                        r"\b(?:dual[- ]ear\s+over[- ]ear|dual[- ]ear|over[- ]ear)\b",
                        "single-ear",
                        fixed,
                        flags=re.IGNORECASE,
                    )
                    fixed = re.sub(
                        r"\b(?:covering\s+both\s+ears|over\s+both\s+ears)\b",
                        "leaving one ear uncovered to hear the room",
                        fixed,
                        flags=re.IGNORECASE,
                    )
                    setattr(char, field_name, fixed)
                    changed = True
            if changed:
                notes.append(
                    f"Rewrote {char.name} headset spec from dual-ear/over-ear to single-ear so hearing exterior sounds through the window is physically plausible."
                )

    if re.search(r"\b(?:six[- ]seat\s+table|all\s+six\s+place\s+cards|seat\s+6|seat\s+six)\b", combined_story, flags=re.IGNORECASE):
        for prop in outline.props:
            p_text = prop.prompt or ""
            if re.search(r"^Four\b.*\bplace\s+cards\b", p_text, flags=re.IGNORECASE):
                fixed_p = re.sub(r"^Four\b", "Six", p_text, flags=re.IGNORECASE)
                fixed_p = re.sub(
                    r"\bat\s+the\s+four\s+occupied\s+settings\b",
                    "across the six settings (four occupied and two empty side chairs)",
                    fixed_p,
                    flags=re.IGNORECASE,
                )
                prop.prompt = fixed_p
                notes.append(
                    f"Aligned {prop.name} count from four to six place cards to match the six-seat table and Seat 6 numbering."
                )

    if outline.coverage is None and (
        outline.genre_id == "transit_ride"
        or re.search(
            r"\b(?:reverse\s+angles\s+mirror\s+it\s+correctly|direction\s+of\s+travel\s+stays\s+consistent)\b",
            combined_story,
            flags=re.IGNORECASE,
        )
    ):
        outline.coverage = CoverageSpec(
            subject=None,
            min_shots=8,
            shot_sizes=["WS", "MS", "MCU", "OTS", "INSERT"],
            heights=["eye_level", "low"],
            orientations=["three_quarter_front", "profile"],
            mirror_direction_of_travel=True,
        )
        notes.append(
            "Auto-populated outline.coverage (WS, MS, MCU, OTS, INSERT; min_shots=8) for reverse-angle direction-of-travel verification."
        )

    return notes


_SHOT_PREFIX_STRIP_RE = re.compile(
    r"^(?:(?:INSERT(?:\s+SHOT)?|CLOSE\s+ON)\s*(?:—|--|-|:)\s*)?"
    r"(?:(?:EWS|WS|MWS|MS|MCU|CU|ECU|OTS|POV|INSERT(?:\s+SHOT)?)\b"
    r"(?:\s*,\s*(?:eye_level(?:\s+angle)?|eye\s+level(?:\s+angle)?|low(?:\s+angle)?|high(?:\s+angle)?|overhead(?:\s+angle)?|dutch(?:\s+angle)?|"
    r"frontal|three_quarter_front|3/4\s+front|profile|three_quarter_back|3/4\s+back|back|"
    r"(?:two|three|four|group)[- ]shot))*"
    r"(?:\s+(?:two|three|four|group)[- ]shot)?)"
    r"|(?:^(?:INSERT(?:\s+SHOT)?|CLOSE\s+ON)\s*(?:—|--|-|:)\s*)",
    flags=re.IGNORECASE,
)

_PARTICIPLE_TO_FINITE: Dict[str, str] = {
    "adjusting": "adjusts",
    "backing": "backs",
    "clutching": "clutches",
    "crossing": "crosses",
    "dropping": "drops",
    "easing": "eases",
    "fidgeting": "fidgets",
    "flipping": "flips",
    "folding": "folds",
    "freezing": "freezes",
    "glancing": "glances",
    "gripping": "grips",
    "hovering": "hovers",
    "holding": "holds",
    "keying": "keys",
    "leaning": "leans",
    "lifting": "lifts",
    "listening": "listens",
    "locking": "locks",
    "looking": "looks",
    "lowering": "lowers",
    "lunging": "lunges",
    "nodding": "nods",
    "pacing": "paces",
    "pausing": "pauses",
    "pivoting": "pivots",
    "pointing": "points",
    "pouring": "pours",
    "pressing": "presses",
    "pulling": "pulls",
    "pushing": "pushes",
    "raising": "raises",
    "reaching": "reaches",
    "reading": "reads",
    "resting": "rests",
    "rising": "rises",
    "setting": "sets",
    "shaking": "shakes",
    "signing": "signs",
    "sitting": "sits",
    "sliding": "slides",
    "slipping": "slips",
    "standing": "stands",
    "staring": "stares",
    "stepping": "steps",
    "stripping": "strips",
    "swallowing": "swallows",
    "tapping": "taps",
    "tearing": "tears",
    "tilting": "tilts",
    "tracing": "traces",
    "trembling": "trembles",
    "turning": "turns",
    "twisting": "twists",
    "uncapping": "uncaps",
    "walking": "walks",
    "watching": "watches",
    "yanking": "yanks",
}


def _normalize_shot_clause_to_sentence(rest: str) -> str:
    """Converts a camera-callout subject phrase (`@DANA as she...`, `@DANA listening...`,
    `@DANA — the pale scar...`) into a complete finite-verb sentence.
    """
    # 0. Multi-character shot header (`@FINCH and @JULIAN: <clause>`, `@A, @B, @C, and @D: <clause>`,
    #    or `@CLAIRE with @HELEN and @NEIL in background: <clause>`) -> `<clause>`
    m_pair = re.match(
        r"^(@[A-Z][A-Z0-9_]*(?:(?:\s*,\s*(?:and\s+)?|\s+and\s+|\s+with\s+)@[A-Z][A-Z0-9_]*)+(?:\s+in\s+(?:the\s+)?background)?)\s*(?::|—|--|-)\s*(.+)$",
        rest,
        flags=re.IGNORECASE,
    )
    if m_pair:
        clause = m_pair.group(2).strip()
        return clause[0].upper() + clause[1:] if clause else rest

    # 1. `@DANA: @DANA sits...` or `@DANA: @DANA's...` -> `@DANA sits...` / `@DANA's...`
    m_dup = re.match(r"^(@[A-Z][A-Z0-9_]*)\s*(?::|—|--|-)\s*(\1(?:'s)?\b.*)$", rest)
    if m_dup:
        return m_dup.group(2)

    # 2. `@DANA in the darkened {zone}—clause` -> `In the darkened {zone}, clause (with @DANA's)`
    m_loc_dash = re.match(
        r"^(@[A-Z][A-Z0-9_]*)\s+((?:in|at|by|near|behind|across)\s+[^—–-]+?)\s*(?:—|--)\s*(.+)$",
        rest,
    )
    if m_loc_dash:
        char_tok, loc_phrase, clause = m_loc_dash.group(1), m_loc_dash.group(2).strip(), m_loc_dash.group(3).strip()
        if char_tok not in clause:
            clause = re.sub(r"\b(?:her|his)\b", f"{char_tok}'s", clause, count=1, flags=re.IGNORECASE)
        loc_cap = loc_phrase[0].upper() + loc_phrase[1:]
        return f"{loc_cap}, {clause}"

    # 3. `@DANA — <clause>` or `@DANA: <clause>`
    m_dash = re.match(r"^(@[A-Z][A-Z0-9_]*)\s*(?::|—|--)\s*(.+)$", rest)
    if m_dash:
        char_tok, clause = m_dash.group(1), m_dash.group(2).strip()
        if char_tok not in clause:
            if re.match(r"^(?:her|his)\b", clause, flags=re.IGNORECASE):
                clause = re.sub(r"^(?:her|his)\b", f"{char_tok}'s", clause, count=1, flags=re.IGNORECASE)
            elif re.search(r"\b(?:her|his)\b", clause, flags=re.IGNORECASE):
                clause = re.sub(r"\b(?:her|his)\b", f"{char_tok}'s", clause, count=1, flags=re.IGNORECASE)
            else:
                return f"{char_tok} — {clause}"
        return clause[0].upper() + clause[1:]

    # 4. `@DANA as she/he <verb>...` -> `@DANA <verb>...`
    rest = re.sub(
        r"^(@[A-Z][A-Z0-9_]*)\s+as\s+(?:she|he|they)\s+",
        r"\1 ",
        rest,
        flags=re.IGNORECASE,
    )

    # 5. `@DANA as her/his <noun>...` -> `@DANA's <noun>...`
    rest = re.sub(
        r"^(@[A-Z][A-Z0-9_]*)\s+as\s+(?:her|his|their)\s+",
        r"\1's ",
        rest,
        flags=re.IGNORECASE,
    )

    # 6. `@DANA seated / poised / frozen` -> finite verb
    rest = re.sub(r"^(@[A-Z][A-Z0-9_]*)\s+seated\b", r"\1 sits", rest)
    rest = re.sub(r"^(@[A-Z][A-Z0-9_]*)\s+poised\b", r"\1 stands poised", rest)
    rest = re.sub(r"^(@[A-Z][A-Z0-9_]*)\s+frozen\b", r"\1 stands frozen", rest)

    # 7. `@DANA <participle>ing ...` -> finite verb (plus coordinated participles in the same main clause)
    m_part = re.match(r"^(@[A-Z][A-Z0-9_]*)\s+([a-z]+ing)\b(.*)$", rest)
    if m_part:
        char_tok, verb_ing, tail = m_part.group(1), m_part.group(2).lower(), m_part.group(3)
        finite = _PARTICIPLE_TO_FINITE.get(verb_ing)
        if finite:
            # Convert coordinated participles (`rising ... and stepping`, `hovering ..., glancing ..., and keying`)
            # before any subordinate conjunction (`while`, `as`, `just as`, `before`, `until`, `—`)
            split_sub = re.split(r"(\b(?:while|as|just\s+as|before|until)\b|—|--)", tail, maxsplit=1)
            main_tail = split_sub[0]
            rest_tail = "".join(split_sub[1:])

            def _coord_repl(m: re.Match) -> str:
                prefix, v_ing = m.group(1), m.group(2).lower()
                return f"{prefix}{_PARTICIPLE_TO_FINITE.get(v_ing, m.group(2))}"

            main_tail = re.sub(r"(,\s*(?:and\s+)?|\band\s+)([a-z]+ing)\b", _coord_repl, main_tail)
            return f"{char_tok} {finite}{main_tail}{rest_tail}"

    return rest


def render_clean_screenplay(nss_text: str) -> str:
    """Renders a stripped, human-readable screenplay view from an `.nss.md` document.

    Removes the `/*== ... ==*/` boneyard, `>>` beat headers, `blocking:` blocks,
    inline camera-matrix prefixes, Z-axis/Kelvin telemetry, and `@`/`$`/`{}` sigils
    so writers and dramatic critics can evaluate the story and dialogue on their own merits.
    """
    if not nss_text or not nss_text.strip():
        return ""

    # Map #SET_TAG -> slug and @CHAR -> sex from the boneyard before stripping it
    set_slugs: Dict[str, str] = {}
    cast_sex: Dict[str, str] = {}
    cast_names: set[str] = set()
    boneyard_match = re.search(r"/\\?\*==(.*?)==\\?\*/", nss_text, flags=re.DOTALL)
    if boneyard_match:
        boneyard_body = boneyard_match.group(1)
        cur_set: Optional[str] = None
        cur_char: Optional[str] = None
        for bline in boneyard_body.splitlines():
            bstrip = bline.strip()
            m_char = re.match(r"^@([A-Z][A-Z0-9_]*)$", bstrip)
            if m_char:
                cur_char = f"@{m_char.group(1)}"
                cast_names.add(m_char.group(1))
                cur_set = None
                continue
            m_set = re.match(r"^#([A-Z][A-Z0-9_]*)$", bstrip)
            if m_set:
                cur_set = f"#{m_set.group(1)}"
                cur_char = None
                continue
            if cur_char and bstrip.startswith("sex:"):
                cast_sex[cur_char] = bstrip.split("sex:", 1)[1].strip().lower()
            elif cur_set and bstrip.startswith("slug:"):
                set_slugs[cur_set] = bstrip.split("slug:", 1)[1].strip()

    # Strip boneyard
    text_wo_boneyard = re.sub(r"/\\?\*==.*?==\\?\*/", "", nss_text, flags=re.DOTALL)

    out_lines: List[str] = []
    in_blocking = False
    last_slug: Optional[str] = None
    established_char_zones: Dict[str, str] = {}

    for raw_line in text_wo_boneyard.splitlines():
        stripped = raw_line.strip()

        # Skip Format/Genre technical title keys but keep Title/Author
        if re.match(r"^(?:Format|Genre|Global Style|Draft date)\s*:", stripped, flags=re.IGNORECASE):
            continue

        # Skip beat headers (`>>` or `> >`), `blocking:` headers, and `@CHAR: {zone}` blocking entries
        if re.match(r"^>\s*>\s*", stripped) or stripped.startswith(">>") or stripped == "blocking:":
            in_blocking = True
            continue
        m_blk_entry = re.match(r"^(@[A-Z0-9_]+)\s*:\s*\{([a-z0-9_]+)\}", stripped)
        if m_blk_entry:
            blk_char, blk_zone = m_blk_entry.group(1), m_blk_entry.group(2)
            if blk_char in established_char_zones and established_char_zones[blk_char] != blk_zone:
                del established_char_zones[blk_char]
            continue
        if in_blocking:
            if not stripped:
                continue
            if re.match(r"^@[A-Z0-9_]+\s*:", stripped) or raw_line.startswith("    ") or raw_line.startswith("\t"):
                continue
            in_blocking = False

        # Replace #SET_TAG with Fountain scene heading (deduplicating back-to-back headings)
        if re.match(r"^#[A-Z][A-Z0-9_]*$", stripped):
            slug = set_slugs.get(stripped, f"INT. {stripped.lstrip('#').replace('_', ' ')} - NIGHT")
            if slug != last_slug:
                out_lines.append(slug)
                out_lines.append("")
                last_slug = slug
            continue

        if not stripped:
            if out_lines and out_lines[-1] != "":
                out_lines.append("")
            continue

        # Dialogue cues and parentheticals pass through cleanly
        if re.match(r"^[A-Z][A-Z0-9_ ]*(?:\s*\([^)]+\))?$", stripped) and stripped != "FADE OUT.":
            out_lines.append(stripped)
            continue

        line = stripped
        # Unwrap markdown backticks around NSS sigils (`@CAL`, `$PROP`, `{zone}`, `^GRAPHIC`, `&MOTIF`)
        line = re.sub(r"`((?:[@\$\^\&#][A-Za-z0-9_]+|\{[a-zA-Z0-9_]+\}))`", r"\1", line)

        # Strip `>RECALL:` prefix and mid-sentence `INSERT SHOT:` / `CLOSE ON` callouts
        line = re.sub(r"^>\s*RECALL\s*:\s*", "Flashback montage: ", line, flags=re.IGNORECASE)
        line = re.sub(r"(?<=[.!?]\s)INSERT\s+SHOT\s*:\s*", "", line, flags=re.IGNORECASE)
        line = re.sub(r"\bthen\s+CLOSE\s+ON\s+", "then focusing on ", line, flags=re.IGNORECASE)

        # Strip leading camera callouts (`WS, high angle, frontal on @DANA seated...` -> `@DANA sits...`)
        m_shot = _SHOT_PREFIX_STRIP_RE.match(line)
        if m_shot:
            rest = line[m_shot.end():].lstrip(" ,:—-")
            # Strip prose camera-size lead-ins inside INSERT SHOT lines (`Extreme close-up of ...`, `Macro close-up of ...`, `Close-up of ...`)
            rest = re.sub(
                r"^(?:(?:extreme|macro|tight)\s+)?close[- ]up\s+(?:of|on)\s+",
                "",
                rest,
                flags=re.IGNORECASE,
            )
            if not re.match(
                r"^on\s+(?:(?:the\s+)?(?:\$[A-Z][A-Z0-9_]*|`?\{[a-z0-9_]+\}`?)\s*,|(?:the|a|an|his|her|their|its)\s+[^,.;:!?—–@]+,\s+)",
                rest,
                flags=re.IGNORECASE,
            ):
                rest = re.sub(r"^(?:on|of)\s+", "", rest, flags=re.IGNORECASE)
            # Turn `$PROP in @CHAR's hands. It is <pred>` into `<PROP> in <CHAR>'s hands is <pred>`
            m_it_is = re.match(
                r"^(?:the\s+)?(\$[A-Z][A-Z0-9_]*(?:\s+(?:in|on)\s+@[A-Z][A-Z0-9_]*'s\s+(?:[a-z]+\s+)*(?:hands?|lap|grip))?)\.\s+It\s+is\s+(.*)$",
                rest,
                flags=re.IGNORECASE,
            )
            if m_it_is:
                rest = f"{m_it_is.group(1)} is {m_it_is.group(2)}"
            # Turn `$PROP in @CHAR's (right) hand. The <subject>...` into `In @CHAR's (right) hand, <$PROP> ...` or `With $PROP in @CHAR's hand, ...`
            m_in_hand_frag = re.match(
                r"^(?:the\s+)?(\$[A-Z][A-Z0-9_]*)\s+in\s+(@[A-Z][A-Z0-9_]*'s\s+(?:[a-z]+\s+)*(?:hands?|grip|fingers))\.\s+([A-Z])(.*)$",
                rest,
            )
            if m_in_hand_frag:
                rest = f"With {m_in_hand_frag.group(1)} in {m_in_hand_frag.group(2)}, {m_in_hand_frag.group(3).lower()}{m_in_hand_frag.group(4)}"
            # Turn noun-fragment `The $WAVEFORM_MONITOR. Beneath...` or `$MARA_ENVELOPE on @MARA's lap. Black...` or `$VICTIM_MUG on the marble island. A sharp...` into `On ..., ...`
            m_noun_frag = re.match(
                r"^(?:the\s+)?((?:rim\s+of\s+)?\$[A-Z][A-Z0-9_]*(?:\s+(?:and\s+(?:the\s+)?\$[A-Z][A-Z0-9_]*|(?:in|on|at|beside)\s+(?:@[A-Z][A-Z0-9_]*'s\s+(?:[a-z]+\s+)*(?:hands?|lap|grip)|the\s+[a-z0-9_ ]+)))?)\.\s+([A-Z])(.*)$",
                rest,
                flags=re.IGNORECASE,
            )
            if m_noun_frag:
                frag_np = m_noun_frag.group(1)
                if not re.match(r"^(?:the|a|an|\$[A-Z]+_[A-Z]+)\b", frag_np, flags=re.IGNORECASE):
                    frag_np = f"the {frag_np}"
                elif re.match(r"^rim\s+of\b", frag_np, flags=re.IGNORECASE):
                    frag_np = f"the {frag_np}"
                frag_np = re.sub(r"\bon\s+(@[A-Z][A-Z0-9_]*'s\s+lap)\b", r"in \1", frag_np)
                rest = f"On {frag_np}, {m_noun_frag.group(2).lower()}{m_noun_frag.group(3)}"
            # Convert `$PROP lying/sitting/resting ...` in shot callouts into finite `lies/sits/rests`
            _LOC_PART_MAP = {"lying": "lies", "sitting": "sits", "resting": "rests"}
            rest = re.sub(
                r"^((?:the\s+)?\$[A-Z][A-Z0-9_]*)\s+(lying|sitting|resting)\b",
                lambda m: f"{m.group(1)} {_LOC_PART_MAP[m.group(2).lower()]}",
                rest,
                flags=re.IGNORECASE,
            )
            # Convert `@CHAR's (dominant right) hand (still) holding/gripping/...` into finite verb
            m_poss_part = re.match(
                r"^(@[A-Z][A-Z0-9_]*'s\s+[^,.;!?—–]+?)\s+(?:(still|already|slowly|tightly|firmly)\s+)?(holding|gripping|clutching|pressing|resting|hovering|trembling|reaching|turning|twisting)\b(.*)$",
                rest,
                flags=re.IGNORECASE,
            )
            if m_poss_part:
                subj_np, adv, v_ing, tail_part = (
                    m_poss_part.group(1),
                    m_poss_part.group(2),
                    m_poss_part.group(3).lower(),
                    m_poss_part.group(4),
                )
                fin_v = _PARTICIPLE_TO_FINITE.get(v_ing)
                if fin_v:
                    adv_str = f"{adv} " if adv else ""
                    rest = f"{subj_np} {adv_str}{fin_v}{tail_part}"
            # Convert verbless INSERT SHOT prop + zone locative fragments (`$PROP_A and $PROP_B on the {zone}.`, `$PROP on the wall above the {zone}, its ...`, `$PROP at the {zone} counter.`) into finite sentences
            rest = re.sub(
                r"^((?:the\s+)?\$[A-Z][A-Z0-9_]*\s+and\s+(?:the\s+)?\$[A-Z][A-Z0-9_]*)\s+(on|at|beside|across|in)\s+((?:the\s+)?(?:wall\s+(?:above|behind)\s+(?:the\s+)?)?`?\{[a-z0-9_]+\}`?(?:\s+(?:counter|wall|desk|table|bar|blotter|shelf|stool))?)(\.|,\s+its\b)",
                r"\1 rest \2 \3\4",
                rest,
                flags=re.IGNORECASE,
            )
            rest = re.sub(
                r"^((?:the\s+)?\$[A-Z][A-Z0-9_]*)\s+(on)\s+((?:the\s+wall\s+(?:above|behind)\s+(?:the\s+)?`?\{[a-z0-9_]+\}`?|(?:the\s+)?`?\{[a-z0-9_]+\}`?\s+wall))(\.|,\s+its\b)",
                r"\1 hangs \2 \3\4",
                rest,
                flags=re.IGNORECASE,
            )
            rest = re.sub(
                r"^((?:the\s+)?\$[A-Z][A-Z0-9_]*)\s+(on|at|beside|in)\s+((?:the\s+)?`?\{[a-z0-9_]+\}`?(?:\s+(?:counter|desk|table|bar|blotter|shelf|stool))?)(\.|,\s+its\b)",
                lambda m: f"{m.group(1)} {'rest' if '_AND_' in m.group(1) else 'rests'} {m.group(2)} {m.group(3)}{m.group(4)}",
                rest,
                flags=re.IGNORECASE,
            )
            # Convert `$PROP_A and $PROP_B held ...` or `$PROP held against ...` into finite passive `are held` / `is held`
            rest = re.sub(
                r"^((?:the\s+)?\$[A-Z][A-Z0-9_]*\s+and\s+(?:the\s+)?\$[A-Z][A-Z0-9_]*)\s+held\b",
                r"\1 are held",
                rest,
                flags=re.IGNORECASE,
            )
            rest = re.sub(
                r"^((?:the\s+)?\$[A-Z][A-Z0-9_]*)\s+held\s+(against|in|on|over|above|beside|across)\b",
                r"\1 is held \2",
                rest,
                flags=re.IGNORECASE,
            )
            rest = re.sub(
                r"^(\$[A-Z][A-Z0-9_]*(?:\s+screen)?)\s+displaying\b",
                r"\1 displays",
                rest,
                flags=re.IGNORECASE,
            )
            # Convert `The <NP>—beaded with...` into `The <NP> is beaded with...`
            rest = re.sub(
                r"^(The\s+[^—–.;!?]+?)—(beaded|encrusted|caked|coated|covered|lined|ringed|stained|flecked|streaked|filled|etched|engraved)\b",
                r"\1 is \2",
                rest,
                flags=re.IGNORECASE,
            )
            # Convert `The <NP>—where <clause>` into `On the <NP>, <clause>`
            rest = re.sub(
                r"^The\s+([^—–.;!?]+?)—where\s+",
                r"On the \1, ",
                rest,
                flags=re.IGNORECASE,
            )
            rest = _normalize_shot_clause_to_sentence(rest)
            if rest:
                line = rest[0].upper() + rest[1:]

        # Clean technical tokens in action prose
        line = re.sub(r"\b\d{4}K\s+", "", line)
        line = re.sub(r"\s*\(\d{4}K\)", "", line)
        line = re.sub(r"\s+along\s+the\s+Z-axis\b", "", line, flags=re.IGNORECASE)

        # Collapse redundant `blinds at the {window_blinds_zone}` or `door at the {door_zone}`
        line = re.sub(
            r"\b(blinds|slats)\s+at\s+(?:the\s+)?`?\{window_blinds_zone\}`?",
            r"window \1",
            line,
            flags=re.IGNORECASE,
        )
        line = re.sub(
            r"\b(door)\s+at\s+(?:the\s+)?`?\{(?:front_)?door(?:_threshold)?_zone\}`?",
            r"front \1",
            line,
            flags=re.IGNORECASE,
        )

        # Normalize `in {head_seat_zone}` / `in {foot_seat_zone}` -> `at {...}` and `into {head/foot_seat_zone}` -> `into the chair at {...}`
        line = re.sub(
            r"\bin\s+(?:the\s+)?`?\{(head_seat|foot_seat)_zone\}`?",
            r"at {\1_zone}",
            line,
            flags=re.IGNORECASE,
        )
        line = re.sub(
            r"\binto\s+(?:the\s+)?`?\{(head_seat|foot_seat)_zone\}`?",
            r"into the chair at {\1_zone}",
            line,
            flags=re.IGNORECASE,
        )

        # Collapse clunky collective `$PLACE_CARDS` references (`her card from $PLACE_CARDS` -> `her place card`)
        line = re.sub(
            r"\b(her|his|their|my|a\s+face-down)\s+card\s+from\s+(?:the\s+)?\$PLACE_CARDS\b",
            r"\1 place card",
            line,
            flags=re.IGNORECASE,
        )
        line = re.sub(
            r"\b(the\s+(?:tent|foot|head)\s+card)\s+from\s+(?:the\s+)?\$PLACE_CARDS\b",
            r"\1",
            line,
            flags=re.IGNORECASE,
        )
        line = re.sub(
            r"\b(both|all(?:\s+\w+)?)\s+cards\s+from\s+(?:the\s+)?\$PLACE_CARDS\b",
            r"\1 place cards",
            line,
            flags=re.IGNORECASE,
        )
        line = re.sub(
            r"\b(every|each)\s+card\s+(?:of|in|from)\s+(?:the\s+)?\$PLACE_CARDS\b",
            r"\1 place card",
            line,
            flags=re.IGNORECASE,
        )

        # Add commas around unpunctuated `numb with grief` appositive between @CHAR and verb
        line = re.sub(
            r"(@[A-Z][A-Z0-9_]*)\s+(numb\s+with\s+[a-z]+)\s+([a-z]+s)\b",
            r"\1, \2, \3",
            line,
            flags=re.IGNORECASE,
        )

        # Rewrite picking up / taking props "from the {table_seat_*_zone}" (within the same clause) so characters don't pick up papers from a chair
        line = re.sub(
            r"\b(picks\s+up|lifts|takes|snatches|grabs|slides|pulls)\b([^,.;!?—–]*?)\bfrom\s+(?:the\s+)?`?\{table_seat_[nsew]_zone\}`?",
            r"\1\2from the table",
            line,
            flags=re.IGNORECASE,
        )

        # Collapse multi-zone empty bench enumerations (`The benches at {seated_w_s_zone}, ..., and {seated_e_n_zone}`)
        line = re.sub(
            r"\bThe\s+benches\s+at\s+(?:(?:the\s+)?`?\{seated_[a-z0-9_]+\}`?(?:,\s*and\s+|,\s*|\s+and\s+)){2,}(?:the\s+)?`?\{seated_[a-z0-9_]+\}`?",
            "The remaining side benches",
            line,
            flags=re.IGNORECASE,
        )
        line = re.sub(
            r"\bat\s+the\s+far\s+pole\s+at\s+(?:the\s+)?`?\{holding_pole_([nsew])_zone\}`?",
            r"at the far {holding_pole_\1_zone}",
            line,
            flags=re.IGNORECASE,
        )

        # Suppress redundant stationary `at the {zone}` once a character's seat/zone has already been established in prose
        chars_in_line = re.findall(r"@[A-Z][A-Z0-9_]*", line)
        zones_in_line = re.findall(r"\{([a-z0-9_]+)\}", line)
        if len(set(chars_in_line)) == 1 and len(set(zones_in_line)) == 1:
            c_tok = chars_in_line[0]
            z_tok = zones_in_line[0]
            if established_char_zones.get(c_tok) == z_tok:
                # Simplify `@CHAR sits at the {zone}, <participle>ing ...` -> `@CHAR <finite_verb>s ...`
                m_sit_part = re.match(
                    rf"^({re.escape(c_tok)})\s+sits\s+at\s+(?:the\s+)?\{{{re.escape(z_tok)}\}}\s*,\s*([a-z]+ing)\b(.*)$",
                    line,
                )
                if m_sit_part and m_sit_part.group(2).lower() in _PARTICIPLE_TO_FINITE:
                    fin_v = _PARTICIPLE_TO_FINITE[m_sit_part.group(2).lower()]
                    line = f"{c_tok} {fin_v}{m_sit_part.group(3)}"
                else:
                    line = re.sub(
                        rf"^At\s+(?:the\s+)?\{{{re.escape(z_tok)}\}}\s*,\s*",
                        "",
                        line,
                    )
                    line = re.sub(
                        rf"\s+at\s+(?:the\s+)?\{{{re.escape(z_tok)}\}}",
                        "",
                        line,
                    )
                    if line:
                        line = line[0].upper() + line[1:]
            else:
                if re.search(rf"\bat\s+(?:the\s+)?\{{{re.escape(z_tok)}\}}", line, flags=re.IGNORECASE):
                    established_char_zones[c_tok] = z_tok
        else:
            # First suppress any `at {z_tok}` or leading `At {z_tok}, ` for characters whose zone is ALREADY established
            for c_tok in set(chars_in_line):
                est_z = established_char_zones.get(c_tok)
                if est_z and f"{{{est_z}}}" in line:
                    line = re.sub(
                        rf"(?:^|(?<=[.!?]\s))At\s+(?:the\s+)?\{{{re.escape(est_z)}\}}\s*,\s*(?={re.escape(c_tok)}\b)",
                        "",
                        line,
                    )
                    line = re.sub(
                        rf"(\b(?:Remaining\s+seated|seated|standing)\s+)at\s+(?:the\s+)?\{{{re.escape(est_z)}\}}\s+",
                        r"\1",
                        line,
                        flags=re.IGNORECASE,
                    )
                    line = re.sub(
                        rf"({re.escape(c_tok)}\s*(?:(?!slumps\s+into\s+the\s+chair)[^,.;!?—–@])*?)\s+at\s+(?:the\s+)?\{{{re.escape(est_z)}\}}",
                        r"\1",
                        line,
                    )
                    if line:
                        line = line[0].upper() + line[1:]
            # Record newly established character zones (both `@CHAR ... at {zone}` and sentence-initial `At {zone}, @CHAR`)
            for m_cz in list(re.finditer(r"(@[A-Z][A-Z0-9_]*)\s+(?:sits|presides|slumps|stands|waits|freezes|leans|lunges)[a-z\s]*?\bat\s+(?:the\s+)?\{([a-z0-9_]+)\}", line)):
                c_tok, z_tok = m_cz.group(1), m_cz.group(2)
                if established_char_zones.get(c_tok) != z_tok:
                    established_char_zones[c_tok] = z_tok
            for m_zc in list(re.finditer(r"(?:^|(?<=[.!?]\s)|(?<=\baisle\s))at\s+(?:the\s+)?\{([a-z0-9_]+)\}\s*,\s*(@[A-Z][A-Z0-9_]*)\s+(?:sits|presides|slumps|stands|waits|freezes|leans|lunges)\b", line, flags=re.IGNORECASE)):
                z_tok, c_tok = m_zc.group(1), m_zc.group(2)
                if established_char_zones.get(c_tok) != z_tok:
                    established_char_zones[c_tok] = z_tok

        # Collapse redundant `on the west/east bench at {seated_w_mid_zone}` after recording established_char_zones
        line = re.sub(
            r"\bon\s+the\s+(west|east)\s+bench\s+at\s+(?:the\s+)?`?\{seated_[we]_(?:s|mid|n)_zone\}`?",
            r"on the \1 bench",
            line,
            flags=re.IGNORECASE,
        )
        line = re.sub(
            r"\bon\s+the\s+bench\s+at\s+(?:the\s+)?`?\{seated_([we])_(?:s|mid|n)_zone\}`?",
            r"on the {seated_\1_mid_zone}",
            line,
            flags=re.IGNORECASE,
        )
        # Collapse `{single_seated} counter/stool`, `{island_seating_side} stool`, and `{bartender_zone}` into natural prose
        line = re.sub(
            r"\b(?:the\s+)?`?\{single_seated(?:_zone)?\}`?\s+counter\b",
            "the bar counter",
            line,
            flags=re.IGNORECASE,
        )
        line = re.sub(
            r"\b((?:at|on|to|from)\s+(?:the\s+)?)`?\{single_seated(?:_zone)?\}`?\s+(stool|seat)\b",
            r"\1bar \2",
            line,
            flags=re.IGNORECASE,
        )
        line = re.sub(
            r"\b((?:at|on|to|from|onto)\s+(?:the\s+)?)`?\{island_seating_side(?:_zone)?\}`?\s+stool\b",
            r"\1island stool",
            line,
            flags=re.IGNORECASE,
        )
        line = re.sub(
            r"\bon(?:to)?\s+the\s+stool\s+at\s+(?:the\s+)?`?\{island_seating_side(?:_zone)?\}`?",
            "onto the island stool",
            line,
            flags=re.IGNORECASE,
        )
        line = re.sub(
            r"\bto\s+(?:the\s+)?`?\{island_seating_side(?:_zone)?\}`?\s*,?\s+and\s+sits\s+on\s+the\s+stool\b",
            "to the kitchen island and sits on the stool",
            line,
            flags=re.IGNORECASE,
        )
        line = re.sub(
            r"\bsit\s+at\s+(?:the\s+)?`?\{island_seating_side(?:_zone)?\}`?",
            "sit on the island stool",
            line,
            flags=re.IGNORECASE,
        )
        line = re.sub(
            r"\bfrom\s+(?:the\s+)?`?\{bartender_zone\}`?",
            "from behind the bar",
            line,
            flags=re.IGNORECASE,
        )
        line = re.sub(
            r"\b(back\s+)?to\s+(?:the\s+)?`?\{bartender_zone\}`?",
            r"\1behind the bar",
            line,
            flags=re.IGNORECASE,
        )
        line = re.sub(
            r"(?:^|(?<=[.!?]\s))At\s+(?:the\s+)?`?\{bartender_zone\}`?\s*,\s*",
            "Behind the bar, ",
            line,
        )

        _NP_BOUNDARY_WORDS = {
            "of", "from", "beside", "near", "with", "on", "at", "to", "in", "by", "off",
            "under", "over", "into", "onto", "around", "across", "behind", "through",
            "toward", "towards", "above", "below", "between", "without", "within",
            "upon", "against", "after", "before", "during", "since", "until", "past",
            "where", "while", "as", "when", "and", "or", "but",
            "looping", "resting", "taps", "pulls", "clicks", "clicking", "gripping",
            "sets", "picks", "up", "stamping", "holding", "lifts", "touches", "clinks",
            "extends", "strikes", "drains", "refills", "leaves", "leaving", "arrayed",
            "carrying", "clutching", "grasping", "lifting", "raising", "lowering",
            "pushing", "pulling", "sliding", "passing", "handing", "taking", "picking",
            "setting", "placing", "dropping", "pressing", "tapping", "touching", "rubbing",
            "turning", "flipping", "opening", "closing", "folding", "unfolding", "tearing",
            "uncapping", "pouring", "adjusting", "smoothing", "loosening", "tightening",
            "wearing", "using", "hiding", "concealing", "revealing", "showing", "bearing",
        }

        def _extract_np_words(tail_str: str) -> List[str]:
            """Extracts standalone words from `tail_str`, collapsing hyphenated modifiers (`glass-and-steel`)."""
            collapsed = re.sub(r"[a-z]+(?:-[a-z]+)+", "compoundmod", tail_str.lower())
            return re.findall(r"[a-z]+", collapsed)

        _COORD_NP_ADJECTIVES = {
            "glass", "brass", "silver", "gold", "golden", "wooden", "leather", "paper", "iron",
            "steel", "ceramic", "porcelain", "crystal", "plastic", "metal", "copper", "bronze",
            "linen", "silk", "velvet", "wax", "ink", "folded", "crumpled", "wet", "dry", "damp",
            "blank", "sealed", "unsealed", "open", "closed", "empty", "full", "clean", "dirty",
            "stained", "worn", "battered", "faded", "fresh", "hot", "cold", "warm", "dark",
            "pale", "black", "white", "red", "blue", "green", "yellow", "amber", "gray", "grey",
            "tan", "navy", "small", "large", "heavy", "light", "thin", "thick", "tall", "short",
            "second", "third", "other", "matching", "forged", "real", "original", "spare",
            "compoundmod",
        }

        def _is_np_verb_or_boundary(w: str) -> bool:
            if w in _NP_BOUNDARY_WORDS:
                return True
            # Finite 3rd-person verbs (`flips`, `snatches`, `grips`, `speaks`) or plural nouns end an NP;
            # English pre-nominal adjectives never take a single `-s` inflection (excluding `-ss`, `-ous`, `-is`, `-us`).
            return bool(re.match(r"^[a-z]{3,}(?<![soiua])s$", w))

        def _has_preceding_determiner_in_np(prefix_before: str) -> bool:
            """True when `prefix_before` ends with a determiner/possessive + optional adjectives inside the same NP."""
            # Check trailing possessive noun (`Mara's `, `@JULIAN's `, `her brother's `)
            m_poss_trail = list(re.finditer(r"'s\b", prefix_before))
            if m_poss_trail:
                tail = prefix_before[m_poss_trail[-1].end():]
                if not re.search(r"[.,;:!?—–()]", tail):
                    words = _extract_np_words(tail)
                    if not any(_is_np_verb_or_boundary(w) for w in words):
                        return True

            det_matches = list(
                re.finditer(
                    r"\b(?:the|a|an|her|his|their|its|this|that|both|each|every|no|another)\b",
                    prefix_before,
                    flags=re.IGNORECASE,
                )
            )
            if not det_matches:
                return False
            tail = prefix_before[det_matches[-1].end():]
            if re.search(r"[.;:!?—–()]", tail):
                return False
            if "," in tail:
                before_comma = tail.rsplit(",", 1)[0]
                comma_words = _extract_np_words(before_comma)
                if not comma_words or not all(w in _COORD_NP_ADJECTIVES for w in comma_words):
                    return False
            words = _extract_np_words(tail)
            if not any(_is_np_verb_or_boundary(w) for w in words):
                return True
            # Shared determiner across coordinated modifier+noun (`the brass fountain pen and glass $INK_BOTTLE`, `her battered notepad and stubby $PENCIL`)
            non_conj_boundary = [w for w in words if _is_np_verb_or_boundary(w) and w not in ("and", "or")]
            if not non_conj_boundary and any(w in ("and", "or") for w in words):
                after_conj = re.split(r"\b(?:and|or)\b", tail, flags=re.IGNORECASE)[-1]
                after_words = _extract_np_words(after_conj)
                if after_words and not any(_is_np_verb_or_boundary(w) for w in after_words):
                    return True
            return False

        _CARDINAL_SUFFIX = {"n": "north", "s": "south", "e": "east", "w": "west"}

        def _humanize_zone_id(raw_zone: str) -> str:
            z = re.sub(r"^at_", "", re.sub(r"_zone$", "", raw_zone.lower()))
            z = re.sub(r"^(?:actor_[a-z]_|actor_|snap_|zone_)", "", z)
            z = re.sub(r"_(?:\d+_to_\d+p|\d+p|solo|anchor)$", "", z)
            z = z.replace("serverrack", "server_rack")
            _EXACT_ZONE_PHRASES = {
                "monologue": "center floor",
                "maitred": "maître d' stand",
                "bartender": "bar counter",
                "single_seated": "bar stool",
                "island_prep_side": "kitchen island",
                "island_seating_side": "island stool",
                "head_seat": "head of the table",
                "foot_seat": "foot of the table",
                "captain_at_desk": "desk chair",
                "host_at_desk": "desk chair",
                "exec_at_desk": "desk chair",
                "me_at_table": "examination table",
                "captain_standing": "head of the desk",
                "host_standing": "head of the desk",
                "before_desk_standing": "front of the desk",
                "visitor_at_desk": "front of the desk",
                "visitor_at_counter": "front of the counter",
                "standing_over_table": "table edge",
                "standing_in_lobby": "lobby floor",
            }
            if z in _EXACT_ZONE_PHRASES:
                return _EXACT_ZONE_PHRASES[z]
            m_bench = re.match(r"^seated_([we])_(s|mid|n)$", z)
            if m_bench:
                side = _CARDINAL_SUFFIX[m_bench.group(1)]
                pos = m_bench.group(2)
                if pos == "mid":
                    return f"{side} bench"
                return f"{_CARDINAL_SUFFIX[pos]}-{side} bench"
            m_pole = re.match(r"^holding_pole_([nsew])$", z)
            if m_pole:
                return f"{_CARDINAL_SUFFIX[m_pole.group(1)]} grab pole"
            m_seat_dir = re.match(
                r"^(table_seat|visitor_chair|waiting_chair|window_seat|aisle_seat|armchair)_([nsew])$",
                z,
            )
            if m_seat_dir:
                base_raw = m_seat_dir.group(1)
                base = "table chair" if base_raw == "table_seat" else base_raw.replace("_", " ")
                return f"{_CARDINAL_SUFFIX[m_seat_dir.group(2)]} {base}"
            z = re.sub(r"_(\d+)$", "", z)
            return z.replace("_", " ")

        # Replace `{zone}` tokens without duplicating determiners (`in the darkened {console_desk_zone}`)
        def _replace_zone(m: re.Match) -> str:
            has_the = bool(m.group(1))
            leading_adj = m.group(2) or ""
            zone_words = _humanize_zone_id(m.group(3))
            prefix_before = line[:m.start()]
            if leading_adj:
                if has_the or _has_preceding_determiner_in_np(prefix_before):
                    return f"{'the ' if has_the else ''}{leading_adj}{zone_words}"
                if re.search(r",\s*$", prefix_before):
                    return f"{leading_adj}{zone_words}"
                return f"the {leading_adj}{zone_words}"
            if not has_the and _has_preceding_determiner_in_np(prefix_before):
                return zone_words
            return f"the {zone_words}"

        line = re.sub(
            r"(\bthe\s+)?(\b(?:empty|closed|open|shadowed|distant)\s+)?`?\{([A-Za-z0-9_]+)\}`?",
            _replace_zone,
            line,
        )

        # Replace `^GRAPHIC` and `&MOTIF` sigils cleanly
        def _replace_graphic(m: re.Match) -> str:
            raw_gfx = m.group(1).upper()
            at_start = m.start() == 0 or bool(re.search(r"[.!?]\s+$", line[:m.start()]))
            if raw_gfx.startswith("LOWER_THIRD"):
                return "An on-screen lower third" if at_start else "an on-screen lower third"
            if "CLOSING" in raw_gfx or "CARD" in raw_gfx:
                return "A closing title card" if at_start else "a closing title card"
            words = raw_gfx.replace("_", " ").lower()
            return f"The {words}" if at_start else f"the {words}"

        line = re.sub(r"\^([A-Z][A-Z0-9_]*)", _replace_graphic, line)

        def _replace_motif(m: re.Match) -> str:
            words = m.group(1).replace("_", " ").lower()
            prefix_before = line[:m.start()]
            if _has_preceding_determiner_in_np(prefix_before):
                return words
            return f"the {words}"

        line = re.sub(r"&([A-Z][A-Z0-9_]*)", _replace_motif, line)

        # Deduplicate repeated `@CHAR` in the same sentence (`@JULIAN's jaw clenches as @JULIAN raises...`)
        def _subj_pronoun(char_tok: str) -> str:
            sex = cast_sex.get(char_tok, "")
            return "he" if sex == "male" else ("she" if sex == "female" else "they")

        def _poss_pronoun(char_tok: str) -> str:
            sex = cast_sex.get(char_tok, "")
            return "his" if sex == "male" else ("her" if sex == "female" else "their")

        line = re.sub(
            r"(@[A-Z][A-Z0-9_]*)(?:'s\b[^.;!?]*?\bas\s+)\1\b",
            lambda m: m.group(0)[: -len(m.group(1))] + _subj_pronoun(m.group(1)),
            line,
        )
        unique_chars_in_line = set(re.findall(r"@[A-Z][A-Z0-9_]*", line))
        if len(unique_chars_in_line) == 1:
            only_char = next(iter(unique_chars_in_line))
            line = re.sub(
                rf"({re.escape(only_char)}\b[^.;!?]*?\bon\s+){re.escape(only_char)}'s\b",
                lambda m: f"{m.group(1)}{_poss_pronoun(only_char)}",
                line,
            )

        _ROLE_CHAR_NAMES = {
            "INTERVIEWER", "DETECTIVE", "NEGOTIATOR", "DISPATCHER", "CALLER",
            "OPERATOR", "CAPTAIN", "OFFICER", "HOST", "CURATOR", "PROPRIETOR",
            "NARRATOR", "SHOPKEEPER", "CORONER", "GUARD", "BARTENDER", "PATRON",
        }

        def _replace_char(m: re.Match) -> str:
            raw_char = m.group(1)
            if raw_char in _ROLE_CHAR_NAMES:
                prefix_before = line[:m.start()]
                role_word = raw_char.lower()
                if _has_preceding_determiner_in_np(prefix_before):
                    return role_word
                at_start = m.start() == 0 or bool(re.search(r"[.!?]\s+$", prefix_before))
                return f"The {role_word}" if at_start else f"the {role_word}"
            return raw_char.replace("_", " ").title()

        line = re.sub(r"@([A-Z][A-Z0-9_]*)", _replace_char, line)

        # Format numbered, letter-suffixed, postfix-modified, and character-possessive props
        _ORDINALS = {"1": "first", "2": "second", "3": "third", "4": "fourth", "5": "fifth", "6": "sixth"}
        _LETTER_ORDINALS = {"A": "first", "B": "second", "C": "third", "D": "fourth"}
        _LABELED_LETTER_BASES = {
            "EXHIBIT", "SAMPLE", "TRACK", "SIDE", "DOOR", "GATE", "WARD",
            "CELL", "WING", "BLOCK", "LINE", "OPTION", "PLAN", "TYPE", "UNIT",
        }
        _POSTFIX_PROP_MODIFIERS = {
            "ORIGINAL", "SPARE", "PRIMARY", "SECONDARY", "FAKE", "REAL",
            "CLEAN", "DIRTY", "BROKEN", "INTACT", "EMPTY", "FULL", "OLD", "NEW",
            "OPEN", "CLOSED", "SEALED",
        }
        _POSSESSIVE_OBJECTS = {
            "MUG", "CUP", "GLASS", "GOBLET", "WINEGLASS", "PLATE", "COAT", "JACKET",
            "CHAIR", "SEAT", "BAG", "PHONE", "DESK", "NAPKIN", "KNIFE", "WATCH", "PEN", "LEDGER",
            "CARD", "PLACECARD", "LETTER", "NOTE", "FILE", "FOLDER", "RING", "WILL",
            "GLASSES", "SPECTACLES", "KEY", "KEYS", "BADGE", "WALLET", "BRIEFCASE", "NOTEBOOK", "JOURNAL",
        }
        _COMPOUND_MODIFIER_OBJECTS = {
            "DESK", "FILE", "CARD", "KEY", "LETTER", "NOTE", "PEN", "PHONE", "RING", "WATCH",
            "COAT", "BAG", "CHAIR", "SEAT", "PLATE",
        }
        _NON_PERSON_SUFFIXES = {
            "LOG", "PRINT", "STAND", "HOLDER", "RACK", "TRAY", "MAT", "LID",
            "HANDLE", "RIM", "BASE", "CORD", "LINE", "SET", "PACK", "CASE",
            "BOTTLE", "CANDLE", "CELLAR", "TONGS", "PLATES", "FOLDER",
            "BOX", "TABLE", "DESK", "SLOT", "DRAWER", "POCKET", "SLEEVE",
            "ENVELOPE", "PILE", "STACK", "DECK", "FILE", "PEN", "PENCIL",
            "MARKER", "BLOTTER", "PAGE", "SHEET", "BOOK", "CLIP", "CHAIN",
            "RING", "KEY", "LOCK", "LIGHT", "LAMP", "CLOCK", "WATCH",
            "GLASS", "CUP", "MUG", "COINS", "BILLS", "NOTES", "CARDS",
            "MENU", "PHOTO", "FRAME", "TELEPHONE", "HANDSET", "RECEIVER",
            "BELL", "CALENDAR", "PAD", "TAG", "FORM", "RECEIPT", "STAMP",
            "TAPE", "MIC", "SCREEN", "MONITOR", "TERMINAL", "SWITCH", "DIAL",
            "FAN", "CABINET", "OPENER", "CAP", "BAND", "STRAP", "BOARD", "MAP", "CHART",
            "A", "B", "C", "D", *_POSTFIX_PROP_MODIFIERS, *(_POSSESSIVE_OBJECTS - {"WILL"}),
        }

        def _has_preceding_possessive_in_np(prefix_before: str, owner_word: str) -> bool:
            """True when `prefix_before` ends with `Owner's` or `her`/`his`/`their` (+ optional adjectives) inside the same NP."""
            matches = list(
                re.finditer(
                    rf"(?:\b{re.escape(owner_word)}'s|\b(?:her|his|their))\b",
                    prefix_before,
                    flags=re.IGNORECASE,
                )
            )
            if not matches:
                return False
            tail = prefix_before[matches[-1].end():]
            if re.search(r"[.,;:!?—–()]", tail):
                return False
            words = _extract_np_words(tail)
            return all(w in _COORD_NP_ADJECTIVES for w in words)

        def _humanize_prop_obj(raw_obj: str) -> str:
            if raw_obj == "HALF_SHEET":
                return "half-sheet"
            if raw_obj == "PLACECARD":
                return "place card"
            if raw_obj == "WINEGLASS":
                return "wine glass"
            if raw_obj == "COFFEECUP":
                return "coffee cup"
            if raw_obj == "LEFTY_SHEARS":
                return "left-handed shears"
            if raw_obj == "VICTIM_MUG":
                return "victim's mug"
            if raw_obj == "SUSPECT_MUG":
                return "suspect's mug"
            if raw_obj == "FRENCH_PRESS":
                return "French press"
            return raw_obj.replace("_", " ").lower()

        def _is_most_recent_char_in_sentence(sent_prefix: str, char_upper: str) -> bool:
            """True if `char_upper` (or a matching-sex pronoun when unambiguous) is the most recent character in `sent_prefix`."""
            owner_title = char_upper.title()
            last_owner_pos = -1
            for m_own in re.finditer(rf"\b{re.escape(owner_title)}\b", sent_prefix):
                last_owner_pos = max(last_owner_pos, m_own.start())
            sex = cast_sex.get(f"@{char_upper}", "")
            if sex in ("male", "female"):
                same_sex_cast = [c for c in cast_names if cast_sex.get(f"@{c}", "") == sex]
                if len(same_sex_cast) == 1:
                    pron_pat = r"\b(?:he|his)\b" if sex == "male" else r"\b(?:she|her)\b"
                    for m_pr in re.finditer(pron_pat, sent_prefix, flags=re.IGNORECASE):
                        last_owner_pos = max(last_owner_pos, m_pr.start())
            if last_owner_pos < 0:
                return False
            for other_c in cast_names:
                if other_c == char_upper:
                    continue
                for m_oth in re.finditer(rf"\b{re.escape(other_c.title())}\b", sent_prefix):
                    if m_oth.start() > last_owner_pos:
                        return False
            return True

        def _replace_prop(m: re.Match) -> str:
            raw_prop = m.group(1)
            prefix_before = line[:m.start()]
            # Postfix modifier (`$KETTLE_LID_ORIGINAL` -> `the original kettle lid`)
            m_post_mod = re.match(r"^([A-Z0-9_]+)_([A-Z]+)$", raw_prop)
            if m_post_mod and m_post_mod.group(2) in _POSTFIX_PROP_MODIFIERS:
                base_words = f"{m_post_mod.group(2).lower()} {m_post_mod.group(1).replace('_', ' ').lower()}"
                if _has_preceding_determiner_in_np(prefix_before):
                    return base_words
                at_start = m.start() == 0 or bool(re.search(r"[.!?]\s+$", prefix_before))
                return f"The {base_words}" if at_start else f"the {base_words}"
            # Letter-suffixed prop (`$TEA_MUG_A`, `$TEA_MUG_B`, `$EXHIBIT_A`)
            m_letter = re.match(r"^([A-Z0-9_]+)_([A-D])$", raw_prop)
            if m_letter:
                base_raw, letter = m_letter.group(1), m_letter.group(2)
                if base_raw in _LABELED_LETTER_BASES:
                    return f"{base_raw.replace('_', ' ').title()} {letter}"
                base_words = base_raw.replace("_", " ").lower()
                if _has_preceding_determiner_in_np(prefix_before):
                    return base_words
                sibling_letters = set(re.findall(rf"\${re.escape(base_raw)}_([A-D])\b", line))
                at_start = m.start() == 0 or bool(re.search(r"[.!?]\s+$", prefix_before))
                if len(sibling_letters) > 1:
                    ord_word = _LETTER_ORDINALS[letter]
                    return f"{'The' if at_start else 'the'} {ord_word} {base_words}"
                return f"The {base_words}" if at_start else f"the {base_words}"
            # Character-prefixed prop (`$MARA_GOBLET`, `$MARA_ENVELOPE`, `$MARA_HALF_SHEET`, `$ARTHUR_CARD`)
            m_char_prefix = re.match(r"^([A-Z]+)_([A-Z0-9_]+)$", raw_prop)
            if m_char_prefix and m_char_prefix.group(1) in cast_names:
                first_tok, rest_tok = m_char_prefix.group(1), m_char_prefix.group(2)
                owner_word = first_tok.title()
                obj_word = _humanize_prop_obj(rest_tok)
                if _has_preceding_possessive_in_np(prefix_before, owner_word):
                    return obj_word
                if _has_preceding_determiner_in_np(prefix_before):
                    # If preceded by determiner + adjective (`a forged $ARTHUR_CARD`, `the wet $CLAIRE_CARD`),
                    # emit `<Owner> <obj>` (`a forged Arthur card`) instead of `a forged Arthur's card`
                    if not re.search(r"\b(?:the|a|an|his|her|their)\s+$", prefix_before, flags=re.IGNORECASE):
                        return f"{owner_word} {obj_word}"
                    sent_prefix = re.split(r"[.!?]", prefix_before)[-1]
                    if _is_most_recent_char_in_sentence(sent_prefix, first_tok):
                        return f"{_poss_pronoun(f'@{first_tok}')} {obj_word}"
                    return f"{owner_word}'s {obj_word}"
                sent_prefix = re.split(r"[.!?]", prefix_before)[-1]
                if _is_most_recent_char_in_sentence(sent_prefix, first_tok):
                    return f"{_poss_pronoun(f'@{first_tok}')} {obj_word}"
                return f"{owner_word}'s {obj_word}"
            m_poss = re.match(r"^([A-Z]+)_([A-Z]+)$", raw_prop)
            if m_poss:
                first_tok, second_tok = m_poss.group(1), m_poss.group(2)
                # Case 1: <OBJECT>_<PERSON> (`$MUG_CLARA`, `$MUG_JULIAN`), avoiding compound nouns (`$DESK_PHONE`)
                is_person_suffix = second_tok in cast_names or (
                    first_tok not in _COMPOUND_MODIFIER_OBJECTS and second_tok not in _NON_PERSON_SUFFIXES
                )
                if first_tok in _POSSESSIVE_OBJECTS and is_person_suffix:
                    obj_word = _humanize_prop_obj(first_tok)
                    owner_word = second_tok.title()
                    if _has_preceding_possessive_in_np(prefix_before, owner_word):
                        return obj_word
                    return f"{owner_word}'s {obj_word}"
            if raw_prop == "SMARTPHONE_LOG" and re.search(r"\b(?:his|her|their)\s+$", prefix_before, flags=re.IGNORECASE):
                return "smartphone"
            m_num = re.match(r"^([A-Z0-9_]+)_(\d+)$", raw_prop)
            if m_num:
                base_words = m_num.group(1).replace("_", " ").lower()
                num_str = m_num.group(2)
                if _has_preceding_determiner_in_np(prefix_before):
                    return base_words
                ord_word = _ORDINALS.get(num_str, f"#{num_str}")
                return f"the {ord_word} {base_words}"
            base_words = _humanize_prop_obj(raw_prop)
            if _has_preceding_determiner_in_np(prefix_before):
                return base_words
            if (
                base_words.endswith("s")
                and not base_words.endswith("ss")
                and re.search(
                    r"\b(?:untouched|unopened|unsealed|unmarked|unsigned|uncapped|empty|full|clean|dirty|fresh|warm|cold|hot|dry|wet|damp|spilled|broken|shattered|folded|crumpled|tarnished|polished|two|three|four|five|six)\s+$",
                    prefix_before,
                    flags=re.IGNORECASE,
                )
            ):
                return base_words
            at_start = m.start() == 0 or bool(re.search(r"[.!?]\s+$", prefix_before))
            return f"The {base_words}" if at_start else f"the {base_words}"

        line = re.sub(r"\$([A-Z][A-Z0-9_]*)", _replace_prop, line)
        line = re.sub(r"\b(the|a|an|her|his|their)\s+the\b", r"\1", line, flags=re.IGNORECASE)
        line = re.sub(
            r"\b(The|the)\s+(his|her|their|[A-Z][a-z]+'s)\b",
            lambda m: m.group(2)[0].upper() + m.group(2)[1:] if m.group(1)[0].isupper() else m.group(2),
            line,
        )
        # Deduplicate repeated `<Name>'s ... <Name>'s` within the same clause/sentence (`Mara's envelope in Mara's lap` -> `Mara's envelope in her lap`)
        line = re.sub(
            r"\b([A-Z][a-z]+)'s\b([^.!?]*?\b)\1's\b",
            lambda m: f"{m.group(1)}'s{m.group(2)}{_poss_pronoun('@' + m.group(1).upper())}"
            if m.group(1).upper() in cast_names
            else m.group(0),
            line,
        )

        out_lines.append(line)

    return "\n".join(out_lines).strip() + "\n"

