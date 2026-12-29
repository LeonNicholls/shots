"""Shared standing-set readiness, environment, and upgrade-policy helpers."""

from __future__ import annotations

import re
from typing import Any

TIER_ORDER: dict[str, int] = {
    "legacy_procedural": 0,
    "early_overlord": 1,
    "modern": 2,
}

VALID_MIN_TIERS: tuple[str, ...] = ("any", "early_overlord", "modern")
VALID_UPGRADE_TIERS: tuple[str, ...] = ("none", "early_overlord", "modern")

_EXTERIOR_SET_IDS = {"front_porch_driveway", "bankrupt_gym_rooftop", "hillside_park_overlook"}
_ABSTRACT_SET_IDS = {"twilight_limbo_void"}
_NON_ALNUM_ZONE_RE = re.compile(r"[^A-Za-z0-9]+")


def catalog_usable_zones(entry: dict[str, Any] | None) -> list[str]:
    """Return deduplicated, lower_snake_case usable ActionZone names for a catalog set entry."""
    if not isinstance(entry, dict):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for z in entry.get("action_zones") or []:
        if not isinstance(z, dict) or not z.get("name"):
            continue
        raw_name = str(z["name"]).strip()
        low = raw_name.lower()
        if low.startswith(("anchor_cam_", "anchor_target_")) or low.endswith("_anchor_zone"):
            continue
        zid = _NON_ALNUM_ZONE_RE.sub("_", raw_name).strip("_").lower()
        if zid and zid[0].isdigit():
            zid = f"main_zone_{zid}"
        if zid and zid not in seen:
            seen.add(zid)
            out.append(zid)
    return out


def get_set_capabilities(entry: dict[str, Any] | None) -> dict[str, bool]:
    """Return normalized boolean capability flags for a standing set catalog entry."""
    if not isinstance(entry, dict):
        return {
            "has_blend": False,
            "has_cameras": False,
            "has_camera_backdrops": False,
            "has_zone_coords": False,
            "has_chair_binding": False,
            "has_dynamic_props": False,
            "has_lighting_states": False,
            "has_layout_blueprint": False,
        }
    raw_caps = entry.get("capabilities")
    if isinstance(raw_caps, dict) and "has_blend" in raw_caps:
        return {k: bool(v) for k, v in raw_caps.items()}

    has_blend = bool(entry.get("blend_path"))
    cameras = entry.get("cameras") or []
    has_cameras = isinstance(cameras, list) and len(cameras) > 0
    backdrops = entry.get("camera_backdrops")
    has_camera_backdrops = isinstance(backdrops, dict) and len(backdrops) > 0
    az = entry.get("action_zones") or []
    has_zone_coords = (
        isinstance(az, list)
        and len(az) > 0
        and all(isinstance(z, dict) and "location" in z and "facing_deg" in z for z in az)
    )
    has_chair_binding = isinstance(az, list) and any(
        isinstance(z, dict) and ("chair_object" in z or "seat_pan_z" in z) for z in az
    )
    dyn_props = entry.get("dynamic_props")
    has_dynamic_props = isinstance(dyn_props, list) and len(dyn_props) > 0
    has_lighting_states = bool(entry.get("lighting_states"))
    has_layout_blueprint = bool(entry.get("layout_blueprint"))
    return {
        "has_blend": has_blend,
        "has_cameras": has_cameras,
        "has_camera_backdrops": has_camera_backdrops,
        "has_zone_coords": has_zone_coords,
        "has_chair_binding": has_chair_binding,
        "has_dynamic_props": has_dynamic_props,
        "has_lighting_states": has_lighting_states,
        "has_layout_blueprint": has_layout_blueprint,
    }


def get_set_readiness_tier(entry: dict[str, Any] | None) -> str:
    """Return 'modern', 'early_overlord', or 'legacy_procedural' for a catalog entry."""
    if not isinstance(entry, dict):
        return "legacy_procedural"
    raw = str(entry.get("readiness_tier") or "").strip()
    if raw in TIER_ORDER:
        return raw

    caps = get_set_capabilities(entry)
    if not caps["has_blend"]:
        return "legacy_procedural"
    if (
        caps["has_cameras"]
        and caps["has_camera_backdrops"]
        and caps["has_zone_coords"]
        and not bool(entry.get("refinalized_from_legacy", False))
        and (
            caps["has_dynamic_props"]
            or caps["has_lighting_states"]
            or caps["has_chair_binding"]
            or bool(entry.get("explicit_dimensions"))
        )
    ):
        return "modern"
    return "early_overlord"


def get_set_environment_type(set_id: str, entry: dict[str, Any] | None) -> str:
    """Return 'interior', 'exterior', or 'abstract' for a standing set."""
    if isinstance(entry, dict):
        raw = str(entry.get("environment_type") or "").strip().lower()
        if raw in {"interior", "exterior", "abstract"}:
            return raw
    if set_id in _EXTERIOR_SET_IDS:
        return "exterior"
    if set_id in _ABSTRACT_SET_IDS:
        return "abstract"
    return "interior"


def get_set_supersedes(entry: dict[str, Any] | None) -> list[str]:
    """Return any legacy set IDs superseded by this catalog entry."""
    if not isinstance(entry, dict):
        return []
    raw = entry.get("supersedes")
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    return []


def tier_meets_minimum(tier: str, min_tier: str) -> bool:
    """Return True if a set's readiness_tier satisfies min_tier ('any'|'early_overlord'|'modern')."""
    if min_tier == "any":
        return True
    return TIER_ORDER.get(tier, 0) >= TIER_ORDER.get(min_tier, 0)


def tier_needs_upgrade(tier: str, upgrade_below_tier: str) -> bool:
    """Return True when a set below upgrade_below_tier should trigger an Overlord upgrade spec."""
    if upgrade_below_tier == "none":
        return False
    threshold = TIER_ORDER.get(upgrade_below_tier, 1)
    return TIER_ORDER.get(tier, 0) < threshold


def summarize_sets_readiness(
    set_ids: list[str],
    catalog: dict[str, Any] | None,
    *,
    bespoke_set_id: str | None = None,
) -> dict[str, Any]:
    """Classify a concept's standing_sets into modern, early_overlord, legacy_procedural, and bespoke."""
    cat_sets = (catalog or {}).get("sets") or {}
    modern: list[str] = []
    early_overlord: list[str] = []
    legacy_procedural: list[str] = []
    bespoke: list[str] = []
    refinalize_candidates: list[str] = []
    set_tiers: dict[str, str] = {}

    for sid in set_ids:
        is_bespoke = (bespoke_set_id is not None and sid == bespoke_set_id) or (
            bool(cat_sets) and sid not in cat_sets
        )
        if is_bespoke:
            bespoke.append(sid)
            set_tiers[sid] = "bespoke"
            continue
        entry = cat_sets.get(sid)
        if not cat_sets and entry is None:
            # Without a catalog loaded, treat non-bespoke sets as unverified catalog entries
            early_overlord.append(sid)
            set_tiers[sid] = "early_overlord"
            continue
        tier = get_set_readiness_tier(entry)
        caps = get_set_capabilities(entry)
        set_tiers[sid] = tier
        if tier == "modern":
            modern.append(sid)
        elif tier == "early_overlord":
            early_overlord.append(sid)
            if not caps.get("has_camera_backdrops", False):
                refinalize_candidates.append(sid)
        else:
            legacy_procedural.append(sid)

    return {
        "modern": modern,
        "early_overlord": early_overlord,
        "legacy_procedural": legacy_procedural,
        "bespoke": bespoke,
        "refinalize_candidates": refinalize_candidates,
        "estimated_overlord_builds": len(bespoke) + len(legacy_procedural),
        "set_tiers": set_tiers,
    }
