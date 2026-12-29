"""Deterministic NSS v0.2 & Project Overlord Set Spec Exporter Bridge."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..engine.set_catalog import (
    TIER_ORDER,
    VALID_UPGRADE_TIERS,
    catalog_usable_zones,
    get_set_readiness_tier,
    tier_needs_upgrade,
)
from ..fountain.ast_types import ActionBlock, DialogueBlock, FountainDocument, SceneNode
from ..fountain.parser import map_scenes_to_episodes
from ..state.schemas import (
    _META_NONPHYSICAL_PROMPT_RE,
    LocationRecord,
    PropRecord,
    WorldState,
    _prop_distinctive_tokens,
    _prop_stem,
    _strip_slug_decorations,
)

if TYPE_CHECKING:
    from ..runtime.router import ModelRouter

_NON_ALNUM_RE = re.compile(r"[^A-Za-z0-9]+")
_NSS_BARE_CUE_LINE_RE = re.compile(r"^[A-Z][A-Z0-9_ ]*(?:\s*\([^)]*\))?$")
VALID_NSS_POSTURES = {"standing", "seated", "leaning", "lying", "crouching"}
VALID_CARDINAL_DIRS = {"north", "south", "east", "west"}
_DEFAULT_WALLS = {
    "north": "solid interior wall",
    "south": "entrance doorway",
    "east": "practical side wall",
    "west": "practical side wall",
}


def _to_upper_id(name: str, fallback: str = "ENTITY") -> str:
    cleaned = _NON_ALNUM_RE.sub("_", (name or "").strip()).strip("_").upper()
    if not cleaned:
        return fallback
    if cleaned[0].isdigit():
        cleaned = f"{fallback}_{cleaned}"
    return cleaned


def _to_snake_id(name: str, fallback: str = "custom_set") -> str:
    cleaned = _NON_ALNUM_RE.sub("_", (name or "").strip()).strip("_").lower()
    if not cleaned:
        return fallback
    if cleaned[0].isdigit():
        cleaned = f"set_{cleaned}"
    return cleaned


def _clean_zone_id(raw: str, fallback: str = "main_zone") -> str:
    cleaned = _to_snake_id(raw, fallback=fallback)
    return cleaned or fallback


def _normalize_posture(raw: Any) -> str:
    val = str(raw or "").strip().lower()
    if val in VALID_NSS_POSTURES:
        return val
    if val in {"sitting", "chair"}:
        return "seated"
    if val in {"kneeling", "crouched"}:
        return "crouching"
    return "standing"


_MATERIAL_MODIFIER_WORDS = frozenset(
    {
        "linen", "damask", "silk", "velvet", "cotton", "wool", "leather",
        "silver", "brass", "gold", "steel", "iron", "copper", "glass",
        "crystal", "wood", "walnut", "mahogany", "oak", "marble", "paper",
        "ivory", "cream", "white", "black", "dark", "red", "blue", "green",
        "small", "large", "heavy", "folded", "clean", "fresh", "broken",
    }
)
_PROP_FOLLOWING_NOUNS_PAT = (
    r"(?:trolley|table|cart|cloth|liner|napkin|tray|bucket|glass|flute|glasses|"
    r"chair|desk|door|panel|wall|ledger|folio|key|pen|folder|coat|gown|suit|"
    r"shirt|sleeve|apron|sofa|settee|couch|sideboard|credenza|mantel|lamp|"
    r"clock|frame|box|case|book|sheet|slip|card|badge|pin|watch|ring|cuff|"
    r"bracelet|clutch)"
)
_NON_PHYSICAL_ACTOR_SUFFIX_RE = re.compile(
    r"^(?:(?:'s|’s)?\s+voice\b|\s*\((?:V\.?O\.?|O\.?S\.?)\))",
    re.IGNORECASE,
)


_catalog_usable_zones = catalog_usable_zones


def _resolve_authoritative_set_and_zones(
    loc_rec: LocationRecord | None,
    raw_loc: str,
    catalog: dict[str, Any] | None,
) -> tuple[str, dict[str, Any] | None, list[str]]:
    """Resolve authoritative standing set_id, catalog entry, and base zones for a location."""
    from ..verify.line_producer import _LOC_STOPWORDS, _match_catalog_set, normalize_location_key

    sets_map = (catalog or {}).get("sets") or {}
    declared_set_id = loc_rec.nss_set_id.strip() if (loc_rec and loc_rec.nss_set_id) else ""
    canon_name = loc_rec.canonical_name.strip() if (loc_rec and loc_rec.canonical_name) else raw_loc
    desc = loc_rec.description.strip() if (loc_rec and loc_rec.description) else ""
    rec_zones = list(loc_rec.nss_zones) if (loc_rec and loc_rec.nss_zones) else []

    set_id = declared_set_id
    reassigned = False

    # 1. Zone-consistency guard: if loc_id is a catalog set whose zones strongly match nss_zones
    #    while declared nss_set_id has zero zone overlap, restore loc_id.
    if loc_rec and loc_rec.loc_id in sets_map and rec_zones and declared_set_id != loc_rec.loc_id:
        rec_zone_set = {_clean_zone_id(z, fallback="") for z in rec_zones if str(z).strip()}
        loc_zones_set = set(_catalog_usable_zones(sets_map[loc_rec.loc_id]))
        decl_zones_set = set(_catalog_usable_zones(sets_map.get(declared_set_id)))
        if len(rec_zone_set & loc_zones_set) >= 2 and len(rec_zone_set & decl_zones_set) == 0:
            set_id = loc_rec.loc_id
            reassigned = True

    # 2. Legacy-to-modern upgrade guard: upgrade unset or legacy_procedural sets when a higher-tier
    #    catalog set matches with at least one shared distinctive token.
    cur_tier_rank = (
        TIER_ORDER.get(get_set_readiness_tier(sets_map[set_id]), 0)
        if set_id and set_id in sets_map
        else -1
    )
    if sets_map and (not set_id or cur_tier_rank == 0):
        target_tokens = (
            set(re.findall(r"[a-z0-9]+", f"{canon_name} {raw_loc} {declared_set_id.replace('_', ' ')}".lower()))
            - _LOC_STOPWORDS
        )
        queries = [canon_name, raw_loc]
        if desc:
            queries.append(f"{canon_name} {desc}")
        for q in queries:
            if not q.strip():
                continue
            cand_id = _match_catalog_set(normalize_location_key(q), sets_map)
            if not cand_id or cand_id not in sets_map:
                continue
            cand_rank = TIER_ORDER.get(get_set_readiness_tier(sets_map[cand_id]), 0)
            cand_tokens = set(cand_id.lower().split("_")) - _LOC_STOPWORDS
            if cand_rank > cur_tier_rank and (cand_tokens & target_tokens):
                if cur_tier_rank == 0:
                    reassigned = True
                set_id = cand_id
                cur_tier_rank = cand_rank
                break

    cat_entry = sets_map.get(set_id) if (set_id and set_id in sets_map) else None
    if not cat_entry and sets_map:
        cat_entry = match_standing_set(canon_name, catalog or {})
        if not cat_entry and canon_name != raw_loc:
            cat_entry = match_standing_set(raw_loc, catalog or {})
    if not set_id:
        set_id = (
            (cat_entry["set_id"] if cat_entry and cat_entry.get("set_id") else "")
            or _to_snake_id(canon_name, fallback="custom_room")
        )
    if not cat_entry and set_id in sets_map:
        cat_entry = sets_map[set_id]

    cat_zones = _catalog_usable_zones(cat_entry)
    if reassigned and cat_zones:
        base_zones = list(cat_zones)
    elif _is_locked_catalog_set(loc_rec, cat_entry) and rec_zones:
        cat_zone_set = set(cat_zones)
        clean_rec = [_clean_zone_id(z, fallback="") for z in rec_zones if str(z).strip()]
        if any(z not in cat_zone_set for z in clean_rec):
            valid_rec = list(dict.fromkeys(z for z in clean_rec if z in cat_zone_set))
            base_zones = list(dict.fromkeys([*valid_rec, *cat_zones]))
        else:
            base_zones = list(dict.fromkeys(clean_rec))
    elif rec_zones:
        base_zones = list(rec_zones)
    elif cat_zones:
        base_zones = list(cat_zones[:4])
    else:
        base_zones = []

    return set_id, cat_entry, base_zones


def _is_locked_catalog_set(
    loc_rec: LocationRecord | None,
    cat_entry: dict[str, Any] | None,
) -> bool:
    """Return True when a location is explicitly bound to a modern catalog standing set with usable ActionZones."""
    return (
        loc_rec is not None
        and bool(loc_rec.nss_set_id.strip())
        and cat_entry is not None
        and get_set_readiness_tier(cat_entry) == "modern"
        and bool(_catalog_usable_zones(cat_entry))
    )


_ZONE_REMAP_BUCKETS: tuple[tuple[set[str], set[str]], ...] = (
    ({"intake", "counter", "desk", "reception", "officer", "clerk"}, {"counter", "desk", "officer", "public"}),
    ({"bench", "waiting", "chair", "seat", "booth", "sofa", "stool"}, {"waiting", "chair", "seat", "sofa", "booth", "stool"}),
    ({"threshold", "door", "alcove", "entry", "entrance", "corridor", "hall", "foyer", "exit"}, {"door", "entry", "staff", "threshold", "curtain", "foyer"}),
    ({"bar", "tap", "well", "behind", "register", "tavern"}, {"bar", "behind", "stool"}),
    ({"window", "overlook", "glass"}, {"window", "overlook"}),
    ({"screen", "presenter", "board", "bulletin"}, {"screen", "presenter", "bulletin", "board"}),
)


def _remap_zone_to_catalog(
    raw_zone: str,
    cat_zone_specs: list[dict[str, Any]],
    *,
    furniture_hint: str = "",
    preferred_posture: str | None = None,
) -> str:
    """Deterministically remap an invented/non-catalog zone ID to the closest real catalog zone."""
    if not cat_zone_specs:
        return _clean_zone_id(raw_zone)
    clean_raw = _clean_zone_id(raw_zone, fallback="")
    by_id = {str(z["id"]): z for z in cat_zone_specs}
    if clean_raw in by_id:
        return clean_raw

    src_toks = set(re.findall(r"[a-z0-9]+", f"{clean_raw.replace('_', ' ')} {furniture_hint}".lower())) - {"zone", "at", "the", "and", "with"}
    best_id = ""
    best_score = -1
    norm_pref = _normalize_posture(preferred_posture) if preferred_posture else None
    pref_bucket = (
        "seated"
        if norm_pref == "seated"
        else ("standing" if norm_pref in {"standing", "leaning", "crouching"} else None)
    )

    for z in cat_zone_specs:
        zid = str(z["id"])
        z_toks = set(re.findall(r"[a-z0-9]+", f"{zid.replace('_', ' ')} {z.get('furniture', '')}".lower())) - {"zone", "at", "the", "and", "with"}
        score = len(src_toks & z_toks) * 4
        for s_keys, t_keys in _ZONE_REMAP_BUCKETS:
            if (src_toks & s_keys) and (z_toks & t_keys):
                score += 5
        z_posture = _normalize_posture(z.get("posture"))
        if pref_bucket and (
            (pref_bucket == "seated" and z_posture == "seated")
            or (pref_bucket == "standing" and z_posture != "seated")
        ):
            score += 1
        if score > best_score:
            best_score = score
            best_id = zid

    if best_id and best_score > 0:
        return best_id
    if pref_bucket:
        for z in cat_zone_specs:
            zp = _normalize_posture(z.get("posture"))
            if (pref_bucket == "seated" and zp == "seated") or (pref_bucket == "standing" and zp != "seated"):
                return str(z["id"])
    return str(cat_zone_specs[0]["id"])


def _build_locked_zone_remap(
    cat_zone_specs: list[dict[str, Any]],
    enrich_zones: list[Any],
    enrich_beats: list[Any],
    enrich_props: list[Any],
) -> dict[str, str]:
    """Build a remap table from any non-catalog zone IDs in enrichment payloads to catalog zones."""
    cat_zone_set = {str(z["id"]) for z in cat_zone_specs}
    furn_hints: dict[str, str] = {}
    posture_hints: dict[str, str] = {}
    raw_candidates: list[str] = []
    for ez in enrich_zones:
        if isinstance(ez, dict):
            zid = _extract_zone_id(ez)
            if zid and zid not in cat_zone_set:
                raw_candidates.append(zid)
                if ez.get("furniture"):
                    furn_hints[zid] = str(ez["furniture"])
                if ez.get("posture"):
                    posture_hints[zid] = str(ez["posture"])
    for b in enrich_beats:
        if not isinstance(b, dict):
            continue
        for blk in b.get("blocking") or []:
            if isinstance(blk, dict) and blk.get("zone"):
                zid = _clean_zone_id(str(blk["zone"]), fallback="")
                if zid and zid not in cat_zone_set:
                    raw_candidates.append(zid)
                    if blk.get("posture") and zid not in posture_hints:
                        posture_hints[zid] = str(blk["posture"])
    for ep in enrich_props:
        if isinstance(ep, dict) and ep.get("placement"):
            m_pl = re.search(r"\{([a-zA-Z0-9_]+)\}", str(ep["placement"]))
            if m_pl:
                zid = _clean_zone_id(m_pl.group(1), fallback="")
                if zid and zid not in cat_zone_set:
                    raw_candidates.append(zid)
    remap: dict[str, str] = {}
    for zid in dict.fromkeys(raw_candidates):
        remap[zid] = _remap_zone_to_catalog(
            zid,
            cat_zone_specs,
            furniture_hint=furn_hints.get(zid, ""),
            preferred_posture=posture_hints.get(zid),
        )
    return remap


def _rewrite_surface_placement_zone(raw_placement: str, zone_remap: dict[str, str]) -> str:
    if not zone_remap or not raw_placement:
        return raw_placement
    m_pl = re.search(r"surface\(\s*\{?([a-zA-Z0-9_]+)\}?\s*\)", raw_placement)
    if not m_pl:
        return raw_placement
    raw_z = _clean_zone_id(m_pl.group(1), fallback="")
    mapped = zone_remap.get(raw_z)
    if not mapped:
        return raw_placement
    return f"surface({{{mapped}}})"


def _compute_actor_first_appearance_el(
    scene: SceneNode,
    on_cam_cues: list[str],
    char_map: dict[str, str],
    world_state: WorldState | None = None,
) -> dict[str, int]:
    """Return the earliest scene element index where each on-camera cue physically appears."""
    tokens_by_cue: dict[str, list[str]] = {}
    for cue in on_cam_cues:
        toks: list[str] = []
        seen_t: set[str] = set()

        def _add_tok(raw: str) -> None:
            clean = str(raw or "").strip()
            if len(clean) >= 3 and clean.lower() not in seen_t:
                seen_t.add(clean.lower())
                toks.append(clean)

        for raw_sp, mapped_cue in char_map.items():
            if mapped_cue == cue:
                _add_tok(raw_sp)
                for part in re.split(r"[^A-Za-z]+", raw_sp):
                    if len(part) >= 3:
                        _add_tok(part)
        if world_state and world_state.entities.characters:
            resolved = world_state.entities.resolve_alias(cue.replace("_", " "))
            rec = world_state.entities.characters.get(resolved)
            if rec is None:
                for cand_sp, mapped_cue in char_map.items():
                    if mapped_cue == cue:
                        res2 = world_state.entities.resolve_alias(cand_sp)
                        rec = world_state.entities.characters.get(res2)
                        if rec is not None:
                            break
            if rec is not None:
                _add_tok(rec.name)
                for alias in rec.aliases:
                    _add_tok(alias)
                first_tok = next((t for t in re.split(r"[^A-Za-z]+", rec.name or "") if len(t) >= 3), "")
                if first_tok:
                    _add_tok(first_tok)
        for part in cue.split("_"):
            if len(part) >= 3:
                _add_tok(part)
        tokens_by_cue[cue] = toks

    first_el: dict[str, int] = {}
    for el_idx, el in enumerate(scene.elements):
        if isinstance(el, DialogueBlock):
            d_cue = char_map.get(el.character, _to_upper_id(el.character))
            if d_cue in tokens_by_cue and d_cue not in first_el:
                first_el[d_cue] = el_idx
        elif isinstance(el, ActionBlock):
            text = el.text
            for cue in on_cam_cues:
                if cue in first_el:
                    continue
                for tok in tokens_by_cue.get(cue, []):
                    for m in re.finditer(rf"\b{re.escape(tok)}\b", text, re.IGNORECASE):
                        tail = text[m.end() : m.end() + 24]
                        if _NON_PHYSICAL_ACTOR_SUFFIX_RE.match(tail):
                            continue
                        first_el[cue] = el_idx
                        break
                    if cue in first_el:
                        break
    return {cue: first_el.get(cue, 0) for cue in on_cam_cues}


def _decollide_beat_blocking(
    beat_state: dict[str, tuple[str, str]],
    zone_specs: list[dict[str, Any]],
    priority_order: list[str],
    *,
    seed_offset: int = 0,
) -> dict[str, tuple[str, str]]:
    """Assign distinct zones to co-present actors in a beat when enough zones exist."""
    if not beat_state or len(zone_specs) < 2:
        return dict(beat_state)
    z_by_id = {str(z["id"]): z for z in zone_specs}
    ordered_cues = list(dict.fromkeys([c for c in priority_order if c in beat_state] + list(beat_state.keys())))
    out: dict[str, tuple[str, str]] = {}
    used_zones: set[str] = set()
    n_zones = len(zone_specs)

    for cue in ordered_cues:
        cur_z, cur_p = beat_state[cue]
        cur_p_norm = _normalize_posture(cur_p)
        if cur_z not in used_zones and cur_z in z_by_id:
            out[cue] = (cur_z, cur_p_norm)
            used_zones.add(cur_z)
            continue

        unused_indices = [
            (seed_offset + offset) % n_zones
            for offset in range(n_zones)
            if str(zone_specs[(seed_offset + offset) % n_zones]["id"]) not in used_zones
        ]
        if not unused_indices:
            out[cue] = (cur_z, cur_p_norm)
            continue

        want_seated = cur_p_norm == "seated"
        chosen_spec = None
        for idx in unused_indices:
            cand = zone_specs[idx]
            cand_seated = _normalize_posture(cand.get("posture")) == "seated"
            if cand_seated == want_seated:
                chosen_spec = cand
                break
        if chosen_spec is None:
            chosen_spec = zone_specs[unused_indices[0]]

        new_z = str(chosen_spec["id"])
        new_z_posture = _normalize_posture(chosen_spec.get("posture"))
        if want_seated and new_z_posture != "seated":
            new_p = new_z_posture
        elif not want_seated and new_z_posture == "seated":
            new_p = "seated"
        else:
            new_p = cur_p_norm
        out[cue] = (new_z, new_p)
        used_zones.add(new_z)

    return out


def _sanitize_prose_for_nss(
    text: str,
    char_ids: dict[str, str],
    prop_names: dict[str, str] | None = None,
    *,
    escape_cue_lines: bool = False,
) -> str:
    """Escape stray NSS sigils in raw Fountain prose and tag declared characters/props safely."""
    safe = (
        text.replace("@", "at ")
        .replace("$", "USD ")
        .replace("#", "No. ")
        .replace("{", "(")
        .replace("}", ")")
        .replace("%", " pct")
        .replace("^", "")
        .replace("&", "and")
    )
    for raw_name, cid in sorted(char_ids.items(), key=lambda kv: -len(kv[0])):
        pattern = re.compile(rf"(?<![@$A-Za-z0-9_])\b{re.escape(raw_name)}\b", re.IGNORECASE)
        safe = pattern.sub(f"@{cid}", safe, count=1)
    if prop_names:
        for raw_name, pid in sorted(prop_names.items(), key=lambda kv: -len(kv[0])):
            clean_name = raw_name.strip()
            if len(clean_name) < 3:
                continue
            lookahead = (
                rf"(?!\s+{_PROP_FOLLOWING_NOUNS_PAT}\b)"
                if clean_name.lower() in _MATERIAL_MODIFIER_WORDS
                else ""
            )
            pattern = re.compile(
                rf"(?<![@$A-Za-z0-9_])\b{re.escape(clean_name)}\b{lookahead}",
                re.IGNORECASE,
            )
            safe = pattern.sub(f"${pid}", safe, count=1)
    if escape_cue_lines:
        escaped_lines: list[str] = []
        for ln in safe.split("\n"):
            stripped = ln.strip()
            if (
                len(stripped) > 1
                and not stripped.startswith(("@", "$", "#"))
                and _NSS_BARE_CUE_LINE_RE.match(stripped)
            ):
                escaped_lines.append(f"{ln.rstrip()}.")
            else:
                escaped_lines.append(ln)
        safe = "\n".join(escaped_lines)
    return safe


def match_standing_set(location_name: str, catalog: dict[str, Any]) -> dict[str, Any] | None:
    """Deterministically match a feature location name against blender/standing_sets_catalog.json."""
    from ..verify.line_producer import _match_catalog_set, normalize_location_key

    sets = catalog.get("sets") or {}
    loc_key = normalize_location_key(location_name)
    hit_id = _match_catalog_set(loc_key, sets)
    if hit_id and hit_id in sets:
        return sets[hit_id]
    return None


def _normalized_slug(scene_slug: Any, fallback_loc: str) -> str:
    if scene_slug is None:
        return f"INT. {fallback_loc} - DAY"
    int_ext = scene_slug.int_ext or "INT."
    if int_ext not in {"INT.", "EXT.", "EST.", "INT./EXT.", "I/E."}:
        int_ext = "INT."
    loc = (scene_slug.location or fallback_loc).strip() or fallback_loc
    tod = (scene_slug.time_of_day or "DAY").strip() or "DAY"
    return f"{int_ext} {loc} - {tod}"


def _derive_canonical_anchors(
    locations: dict[str, LocationRecord],
    planned_loc_ids: set[str] | None = None,
) -> set[str]:
    if not locations:
        return set()
    if planned_loc_ids:
        hits = {lid for lid in locations if lid in planned_loc_ids}
        if hits:
            return hits
    # Anchors are authored world-rules locations (have description or real canonical_name)
    authored = {
        lid
        for lid, loc in locations.items()
        if loc.description.strip() or (loc.canonical_name.strip() and loc.canonical_name.strip() != lid)
    }
    return authored or set(locations.keys())


def consolidate_world_locations(
    world_state: WorldState,
    *,
    planned_loc_ids: set[str] | None = None,
    mutate: bool = False,
) -> tuple[dict[str, LocationRecord], dict[str, str]]:
    """Collapse phantom Phase-B sub-location records into canonical standing sets.

    Returns ``(canonical_locations, id_remap)`` where ``id_remap`` maps any folded
    duplicate location ID to its surviving canonical ``loc_id``.
    """
    locs = world_state.entities.locations
    if not locs:
        return {}, {}

    anchors = _derive_canonical_anchors(locs, planned_loc_ids=planned_loc_ids)
    # Build copies unless mutating in-place
    canonical: dict[str, LocationRecord] = {}
    for lid in locs:
        if lid in anchors:
            canonical[lid] = locs[lid] if mutate else LocationRecord.from_dict(locs[lid].to_dict())

    id_remap: dict[str, str] = {lid: lid for lid in canonical}

    for lid, rec in locs.items():
        if lid in canonical:
            continue
        # Try resolving phantom location against canonical anchors
        target_lid = world_state.entities.resolve_location(
            rec.canonical_name or lid,
            canonical_ids=anchors,
        ) or world_state.entities.resolve_location(lid, canonical_ids=anchors)

        if target_lid and target_lid in canonical:
            target = canonical[target_lid]
            id_remap[lid] = target_lid
            for cand in (lid, rec.canonical_name, *rec.aliases):
                c = str(cand or "").strip()
                if c and c != target.loc_id and c != target.canonical_name and c not in target.aliases:
                    target.aliases.append(c)
            if not target.nss_zones and rec.nss_zones:
                target.nss_zones = list(rec.nss_zones)
            if not target.nss_size_m and rec.nss_size_m:
                target.nss_size_m = list(rec.nss_size_m)
            if not target.nss_walls and rec.nss_walls:
                target.nss_walls = dict(rec.nss_walls)
            if not target.nss_set_id and rec.nss_set_id:
                target.nss_set_id = rec.nss_set_id
        elif rec.description.strip() or (rec.canonical_name.strip() and rec.canonical_name.strip() != lid):
            # Genuinely distinct authored location
            canonical[lid] = rec if mutate else LocationRecord.from_dict(rec.to_dict())
            id_remap[lid] = lid
        else:
            # Phantom stub invented by StateUpdater with no description; pick closest or drop if no match
            id_remap[lid] = lid

    if mutate:
        world_state.entities.locations = canonical
        for ch in world_state.entities.characters.values():
            if ch.current_location_id in id_remap:
                ch.current_location_id = id_remap[ch.current_location_id]
        for prop in world_state.entities.props.values():
            if prop.location_id in id_remap:
                prop.location_id = id_remap[prop.location_id]

    return canonical, id_remap


def consolidate_world_props(
    world_state: WorldState,
    *,
    id_remap: dict[str, str] | None = None,
    mutate: bool = False,
) -> tuple[dict[str, PropRecord], dict[str, str]]:
    """Deduplicate variant PropRecords and re-key location/character-colliding prop IDs.

    Returns ``(canonical_props, prop_id_remap)``.
    """
    raw_props = world_state.entities.props
    if not raw_props:
        return {}, {}

    loc_remap = id_remap or {}
    loc_lowers = {k.lower() for k in world_state.entities.locations}
    char_lowers = {k.lower() for k in world_state.entities.characters}

    def _clean_prop_record(pid: str, rec: PropRecord) -> tuple[str, PropRecord]:
        copy_rec = PropRecord.from_dict(rec.to_dict())
        if copy_rec.location_id and copy_rec.location_id in loc_remap:
            copy_rec.location_id = loc_remap[copy_rec.location_id]
        eff_pid = pid
        if eff_pid.lower() in loc_lowers or eff_pid.lower() in char_lowers:
            stem = _prop_stem(copy_rec.name)
            if stem and stem not in loc_lowers and stem not in char_lowers:
                eff_pid = f"prop_{stem}"
                copy_rec.prop_id = eff_pid
        return eff_pid, copy_rec

    cleaned_items = [_clean_prop_record(pid, rec) for pid, rec in raw_props.items()]

    def _richness_key(item: tuple[str, PropRecord]) -> tuple[int, int, int, int, int, str]:
        pid, rec = item
        has_real_name = int(bool(rec.name.strip() and not rec.name.strip().upper().startswith("PROP_")))
        is_physical_prompt = int(not bool(_META_NONPHYSICAL_PROMPT_RE.search(rec.nss_prompt)))
        return (
            int(rec.is_chekhov or rec.nss_hero),
            has_real_name,
            is_physical_prompt,
            len(rec.nss_prompt.strip()),
            int(bool(rec.location_id.strip())),
            pid,
        )

    # Process richest canonical props first so cleaner IDs/prompts win
    ordered = sorted(cleaned_items, key=_richness_key, reverse=True)
    canonical: dict[str, PropRecord] = {}
    prop_remap: dict[str, str] = {}

    for orig_pid, orig_rec in raw_props.items():
        # Track mapping after canonical dict is built via second pass below
        _ = orig_pid, orig_rec

    def _find_match(cand_pid: str, cand_rec: PropRecord) -> str | None:
        c_stem_id = _prop_stem(cand_pid)
        c_stem_name = _prop_stem(cand_rec.name)
        c_stems = {c_stem_id, c_stem_name} - {""}
        c_toks = _prop_distinctive_tokens(f"{cand_pid} {cand_rec.name}")
        c_name_toks = (
            _prop_distinctive_tokens(cand_rec.name)
            if cand_rec.name and not cand_rec.name.strip().upper().startswith("PROP_")
            else set()
        )
        for ex_pid, ex_rec in canonical.items():
            ex_stems = {_prop_stem(ex_pid), _prop_stem(ex_rec.name), *(_prop_stem(a) for a in ex_rec.aliases)}
            ex_stems.discard("")
            if (c_stem_id and c_stem_id in ex_stems) or (c_stem_name and c_stem_name in ex_stems):
                return ex_pid
            ex_toks = _prop_distinctive_tokens(f"{ex_pid} {ex_rec.name} {' '.join(ex_rec.aliases)}")
            if len(c_toks) >= 2 and len(ex_toks) >= 2:
                shared = c_toks & ex_toks
                if len(shared) >= 2:
                    jaccard = len(shared) / len(c_toks | ex_toks)
                    if jaccard >= 0.67 or c_toks <= ex_toks or ex_toks <= c_toks:
                        return ex_pid
            if len(c_name_toks) >= 2:
                ex_name_toks = _prop_distinctive_tokens(ex_rec.name)
                if len(ex_name_toks) >= 2:
                    name_shared = c_name_toks & ex_name_toks
                    if len(name_shared) >= 2:
                        name_jaccard = len(name_shared) / len(c_name_toks | ex_name_toks)
                        if name_jaccard >= 0.67 or c_name_toks <= ex_name_toks or ex_name_toks <= c_name_toks:
                            return ex_pid
            if c_toks and c_toks == ex_toks and c_stems and ex_stems:
                if any(cs.endswith("_" + es) or es.endswith("_" + cs) for cs in c_stems for es in ex_stems):
                    return ex_pid
        return None

    for eff_pid, rec in ordered:
        hit_pid = _find_match(eff_pid, rec)
        if hit_pid is None:
            canonical[eff_pid] = rec
            prop_remap[eff_pid] = eff_pid
        else:
            target = canonical[hit_pid]
            prop_remap[eff_pid] = hit_pid
            for cand in (eff_pid, rec.prop_id, rec.name, *rec.aliases):
                c = str(cand or "").strip()
                if c and c != target.prop_id and c != target.name and c not in target.aliases:
                    target.aliases.append(c)
            t_meta = bool(_META_NONPHYSICAL_PROMPT_RE.search(target.nss_prompt))
            r_meta = bool(_META_NONPHYSICAL_PROMPT_RE.search(rec.nss_prompt))
            if rec.nss_prompt.strip() and (
                (t_meta and not r_meta)
                or (t_meta == r_meta and len(rec.nss_prompt.strip()) > len(target.nss_prompt.strip()))
            ):
                target.nss_prompt = rec.nss_prompt
            if not target.location_id and rec.location_id:
                target.location_id = rec.location_id
            if not target.owner_char_id and rec.owner_char_id:
                target.owner_char_id = rec.owner_char_id
            target.is_chekhov = target.is_chekhov or rec.is_chekhov
            target.nss_hero = target.nss_hero or rec.nss_hero

    # Ensure original raw keys map to final canonical ID
    final_remap: dict[str, str] = {}
    for orig_pid, orig_rec in raw_props.items():
        eff_pid, _ = _clean_prop_record(orig_pid, orig_rec)
        final_remap[orig_pid] = prop_remap.get(eff_pid, eff_pid)

    if mutate:
        world_state.entities.props = canonical

    return canonical, final_remap


def _extract_zone_id(item: Any) -> str:
    if isinstance(item, dict):
        raw = item.get("id") or item.get("zone_id") or item.get("name") or ""
        return _clean_zone_id(str(raw), fallback="") if str(raw).strip() else ""
    if isinstance(item, str) and item.strip():
        return _clean_zone_id(item, fallback="")
    return ""


def _infer_zone_posture_and_furniture(zone_id: str) -> tuple[str, str]:
    """Infer deterministic posture and concrete physical furniture from a zone ID."""
    zl = zone_id.lower()
    if "bar" in zl or "stool" in zl:
        return "seated_at_bar", "bar stool at counter"
    if "booth" in zl:
        return "seated", "upholstered booth bench and dining table"
    if any(k in zl for k in ("supper", "dining", "table")):
        return "seated", "dining table with chairs"
    if any(k in zl for k in ("desk", "forensics", "workstation", "captain")):
        return "seated", "executive desk with swivel chair"
    if any(k in zl for k in ("hearth", "seating", "sofa", "couch", "lounge", "chair")):
        return "seated", "upholstered armchair seating area"
    if "bed" in zl:
        return "seated", "bedside chair beside bed"
    if any(k in zl for k in ("switchboard", "console")):
        return "standing", "vintage switchboard console along wall"
    if any(k in zl for k in ("credenza", "sideboard", "phone")):
        return "standing", "built-in credenza sideboard with telephone"
    if any(k in zl for k in ("archive", "ledger", "shelf", "bookcase")):
        return "standing", "floor-to-ceiling ledger bookshelves"
    if "cart" in zl:
        return "standing", "rolling silver tea and service cart"
    if any(k in zl for k in ("waiter", "podium", "lectern", "service_stand")):
        return "standing", "service stand and podium"
    if any(k in zl for k in ("foyer", "door", "entry", "curtain", "threshold", "alcove")):
        return "standing", "recessed entry foyer and doorway"
    if "cabin_center" in zl or zl == "center" or "center_zone" in zl:
        return "standing", "open center cabin floor space"
    if any(k in zl for k in ("control_panel", "elevator", "cabin")):
        return "standing", "brass elevator control panel and rail"
    if any(k in zl for k in ("mirror", "rail", "window")):
        return "standing", "clear standing floor space beside wall fixture"
    return "standing", f"clear standing floor space at {zone_id.replace('_', ' ')}"


def _format_zone_dicts(
    zones: list[str],
    overrides: list[dict[str, Any]] | None = None,
    *,
    cat_entry: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    cat_posture_by_id: dict[str, str] = {}
    if isinstance(cat_entry, dict):
        for az in cat_entry.get("action_zones") or []:
            if not isinstance(az, dict) or not az.get("name"):
                continue
            az_id = _clean_zone_id(str(az["name"]), fallback="")
            if not az_id:
                continue
            tags = [str(t).lower() for t in (az.get("archetype_tags") or [])]
            if any("sit" in t or "seat" in t for t in tags):
                cat_posture_by_id[az_id] = "seated"
            elif any("stand" in t for t in tags):
                cat_posture_by_id[az_id] = "standing"

    by_id: dict[str, dict[str, Any]] = {}
    for z in zones:
        zid = _clean_zone_id(z)
        inf_posture, inf_furn = _infer_zone_posture_and_furniture(zid)
        by_id[zid] = {
            "id": zid,
            "posture": cat_posture_by_id.get(zid, inf_posture),
            "furniture": inf_furn,
        }
    for item in overrides or []:
        if not isinstance(item, dict):
            continue
        zid = _extract_zone_id(item)
        if not zid:
            continue
        inf_posture, inf_furn = _infer_zone_posture_and_furniture(zid)
        default_posture = cat_posture_by_id.get(zid, inf_posture)
        raw_posture = item.get("posture")
        raw_furn = str(item.get("furniture") or "").strip()
        entry: dict[str, Any] = {
            "id": zid,
            "posture": _normalize_posture(raw_posture) if raw_posture else default_posture,
            "furniture": raw_furn or inf_furn,
        }
        if item.get("facing"):
            facing = str(item["facing"]).strip().lower()
            if facing in VALID_CARDINAL_DIRS:
                entry["facing"] = facing
        if item.get("wall"):
            wall = str(item["wall"]).strip().lower()
            if wall in VALID_CARDINAL_DIRS:
                entry["wall"] = wall
        by_id[zid] = entry
    if not by_id:
        by_id["main_zone"] = {
            "id": "main_zone",
            "posture": "standing",
            "furniture": "clear standing floor space at main zone",
        }
    return list(by_id.values())


def _scene_text_blob(scene: SceneNode) -> str:
    parts: list[str] = []
    for el in scene.elements:
        if isinstance(el, ActionBlock):
            parts.append(el.text)
        elif isinstance(el, DialogueBlock):
            parts.extend(dl.text for dl in el.lines)
    return "\n".join(parts)


def _scene_action_blob(scene: SceneNode) -> str:
    return "\n".join(el.text for el in scene.elements if isinstance(el, ActionBlock))


def _infer_silent_scene_actors(scene: SceneNode, world_state: WorldState | None) -> list[str]:
    """Infer on-camera character names referenced in ActionBlocks when a scene lacks on-camera dialogue."""
    if not world_state or not world_state.entities.characters:
        return []
    action_blob = _scene_action_blob(scene)
    if not action_blob.strip():
        return []
    hits: list[tuple[int, str]] = []
    for cid, rec in world_state.entities.characters.items():
        if rec.presence in {"voice_only", "voiceover"}:
            continue
        display_name = rec.name.strip() or cid
        terms: list[str] = []
        seen_t: set[str] = set()
        for raw in [rec.name, *rec.aliases, cid.replace("_", " ")]:
            clean = str(raw or "").strip()
            if len(clean) >= 3 and clean.lower() not in seen_t:
                seen_t.add(clean.lower())
                terms.append(clean)
        first_tok = next((t for t in re.split(r"[^A-Za-z]+", rec.name or "") if len(t) >= 3), "")
        if first_tok and first_tok.lower() not in seen_t:
            seen_t.add(first_tok.lower())
            terms.append(first_tok)
        earliest_pos: int | None = None
        for term in terms:
            for m in re.finditer(rf"\b{re.escape(term)}\b", action_blob, re.IGNORECASE):
                tail = action_blob[m.end() : m.end() + 24]
                if _NON_PHYSICAL_ACTOR_SUFFIX_RE.match(tail):
                    continue
                if earliest_pos is None or m.start() < earliest_pos:
                    earliest_pos = m.start()
                break
        if earliest_pos is not None:
            hits.append((earliest_pos, display_name))
    hits.sort(key=lambda item: item[0])
    out: list[str] = []
    seen_out: set[str] = set()
    for _, disp in hits:
        k = disp.upper()
        if k not in seen_out:
            seen_out.add(k)
            out.append(disp)
    return out


_STATIONARY_SURFACE_RE = re.compile(
    r"\b(?:on\s+(?:(?:a|an|the)\s+)?(?:[a-z]+\s+){0,2}(?:desk|table|sideboard|credenza|counter|switchboard|panel|shelf|mantel|blotter|tray|cloth|velvet|linen)"
    r"|from\s+(?:(?:a|an|the)\s+)?(?:[a-z]+\s+){0,2}(?:desk|table|drawer|switchboard|blotter)"
    r"|under\s+(?:(?:a|an|the)\s+)?(?:[a-z]+\s+){0,2}(?:desk|lamp|blotter|clasp|clip)"
    r"|in\s+(?:(?:a|an|the)\s+)?(?:[a-z]+\s+){0,2}(?:corridor|hallway|drawer|cabinet|compartment)"
    r"|open\s+on|lying\s+(?:on|under)|resting\s+(?:on|beside|against)|sitting\s+(?:on|in)|sliding\s+across|propped|mounted|recessed|pulled\s+down"
    r"|switchboard|console|lever|serving\s+tray|trolley|cart|banker'?s\s+lamp|computer\s+screen|monitor|framed\s+photograph)\b",
    re.IGNORECASE,
)
_STATIONARY_PROP_NAME_RE = re.compile(
    r"\b(?:blotting\s+paper|carbon\s+(?:paper|leaf)|paper\s+tape|registration\s+card|ledger|folio|escrow\s+deed|wire\s+receipt)\b",
    re.IGNORECASE,
)
_META_NONPHYSICAL_CLAUSE_RE = re.compile(
    r"(?:,\s*|\s*;\s*|\s+)(?:referenced|mentioned)\s+(?:but\s+)?not\s+(?:physically\s+)?present[^.;]*\.?",
    re.IGNORECASE,
)
_GENERIC_INTERIOR_NOUNS = {
    "room", "night", "suite", "hotel", "main", "private", "interior",
    "floor", "wall", "door", "table", "chair", "window", "wood", "brass",
    "warm", "dark", "light", "glass", "vintage", "small", "large",
    "back", "front", "service", "anniversary", "manager", "office",
    "salon", "cherrywood",
}


def _collect_location_prop_prompts(
    world_state: WorldState | None,
    prop_remap: dict[str, str],
    id_remap: dict[str, str],
) -> dict[tuple[str, str], str]:
    """Collect the richest physical ``nss_prompt`` per ``(canonical_prop_id, canonical_loc_id)``."""
    out: dict[tuple[str, str], str] = {}
    if not world_state or not world_state.entities.props:
        return out
    for pid, rec in world_state.entities.props.items():
        canon_pid = prop_remap.get(pid, pid)
        if canon_pid == pid and rec.name:
            stem_pid = f"prop_{_prop_stem(rec.name)}"
            if stem_pid in prop_remap:
                canon_pid = prop_remap[stem_pid]
        mapped_loc = id_remap.get(rec.location_id, rec.location_id)
        prompt = rec.nss_prompt.strip()
        if not mapped_loc or not prompt or _META_NONPHYSICAL_PROMPT_RE.search(prompt):
            continue
        key = (canon_pid, mapped_loc)
        if len(prompt) > len(out.get(key, "")):
            out[key] = prompt
    return out


def _foreign_location_nouns(
    world_state: WorldState | None,
    current_loc_id: str | None,
    id_remap: dict[str, str],
) -> set[str]:
    """Return distinctive location nouns from other sets so foreign-room tails can be stripped."""
    if not world_state or not world_state.entities.locations:
        return set()
    cur_canon = id_remap.get(current_loc_id, current_loc_id) if current_loc_id else ""
    cur_toks: set[str] = set()
    other_toks: set[str] = set()
    for lid, loc in world_state.entities.locations.items():
        mapped = id_remap.get(lid, lid)
        if cur_canon and mapped == cur_canon:
            cur_toks.update(re.findall(r"[a-z]{4,}", f"{loc.canonical_name} {loc.description} {loc.nss_set_id}".lower()))
        else:
            other_toks.update(re.findall(r"[a-z]{4,}", f"{loc.canonical_name} {loc.nss_set_id}".lower()))
    return other_toks - cur_toks - _GENERIC_INTERIOR_NOUNS


def _sanitize_prop_prompt(prompt: str, *, other_loc_nouns: set[str] | None = None) -> str:
    """Strip meta non-presence clauses and foreign-room spatial tails from prop descriptions."""
    raw = str(prompt or "").strip()
    if not raw:
        return ""
    ended_dot = raw.endswith(".")
    cleaned = _META_NONPHYSICAL_CLAUSE_RE.sub("", raw)
    if other_loc_nouns:
        nouns_pat = "|".join(re.escape(n) for n in sorted(other_loc_nouns))
        loc_re = re.compile(
            rf"(?:,\s*|\s+)(?:(?:held|resting|sitting|lying|placed|left)\s+[^,.;]*?)?"
            rf"\b(?:in|inside|against|beside)\s+(?:a|an|the)\s+[^,.;]*?\b(?:{nouns_pat})\b[^.;]*\.?",
            re.IGNORECASE,
        )
        candidate = re.sub(r"\s{2,}", " ", loc_re.sub("", cleaned)).strip(" ,;")
        if len(candidate) >= 15:
            cleaned = candidate
    cleaned = re.sub(r"\s+([,.;])", r"\1", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" ,;")
    if ended_dot and cleaned and cleaned[-1] not in ".!?":
        cleaned += "."
    return cleaned


def _should_place_held(prompt: str, name: str = "") -> bool:
    """Return True only when an owned prop is portable/handheld rather than a stationary surface item."""
    if name and _STATIONARY_PROP_NAME_RE.search(name):
        return False
    blob = f"{name} {prompt}".strip()
    if not blob:
        return True
    return not bool(_STATIONARY_SURFACE_RE.search(blob))


def _enforce_single_held_prop_per_actor(
    prop_decls: dict[str, dict[str, Any]],
    zone_specs: list[dict[str, Any]],
    default_zone: str,
) -> None:
    """Cap `held(@CHAR)` placements at <= 1 portable prop per character; demote extras to `surface({zone})`."""
    held_owner_seen: set[str] = set()
    for p_info in prop_decls.values():
        pl = str(p_info.get("placement") or "").strip()
        m_held = re.match(r"^held\(\s*@([A-Z0-9_]+)\s*\)$", pl)
        if not m_held:
            continue
        actor_cue = m_held.group(1)
        if actor_cue not in held_owner_seen and _should_place_held(
            str(p_info.get("prompt") or ""), str(p_info.get("name") or "")
        ):
            held_owner_seen.add(actor_cue)
        else:
            target_z = _select_best_zone_for_prop(p_info, zone_specs, default_zone)
            p_info["placement"] = f"surface({{{target_z}}})"


_KINETIC_MOVE_RE = re.compile(
    r"\b(?:rises?|stands?|crosses?|steps?|walks?|enters?|withdraws?|wheels?|turns?\s+to|moves?\s+to|"
    r"backs?\s+away|kneels?|crouches?|bends?|sits?|seated|leans?)\b",
    re.IGNORECASE,
)


def _match_zone_from_prose(
    prose: str,
    zone_specs: list[dict[str, Any]],
    fallback_zone: str,
) -> tuple[str, str | None]:
    """Infer `(zone_id, posture_override)` from action prose keywords against available set zones."""
    low = prose.lower()
    posture_override: str | None = None
    if re.search(r"\b(?:kneels?|crouches?|bends?\s+after)\b", low):
        posture_override = "crouching"
    elif re.search(r"\b(?:rises?|stands?|crosses?|steps?|walks?|enters?|wheels?|withdraws?)\b", low):
        posture_override = "standing"
    elif re.search(r"\b(?:sits?|seated)\b", low):
        posture_override = "seated"
    elif re.search(r"\bleans?\b", low):
        posture_override = "leaning"

    keyword_buckets: tuple[tuple[set[str], set[str]], ...] = (
        ({"door", "corridor", "hall", "threshold", "enters", "swings", "withdraws", "foyer"}, {"foyer", "door", "entry", "curtain", "threshold"}),
        ({"phone", "speakerphone", "handset", "credenza", "sideboard", "decanter", "tray"}, {"phone", "credenza", "sideboard", "waiter", "cart"}),
        ({"switchboard", "lever", "jack", "cord", "console", "panel", "gate"}, {"switchboard", "console", "control_panel"}),
        ({"desk", "ledger", "blotter", "archive", "drawer", "rack"}, {"desk", "forensics", "ledger", "archive"}),
        ({"table", "linen", "flute", "laptop", "booth", "bread"}, {"table", "supper", "dining", "booth"}),
        ({"window", "hearth", "mantel", "wing", "carpet", "armchair"}, {"hearth", "seating", "window", "mirror", "rail"}),
    )
    prose_toks = set(re.findall(r"[a-z]+", low))
    best_z = ""
    best_score = 0
    for zs in zone_specs:
        zid = str(zs.get("id") or "")
        z_toks = set(re.findall(r"[a-z0-9]+", f"{zid} {zs.get('furniture', '')}".lower()))
        score = len(prose_toks & z_toks)
        for p_keys, z_keys in keyword_buckets:
            if (prose_toks & p_keys) and (z_toks & z_keys):
                score += 3
        if score > best_score:
            best_score = score
            best_z = zid
    return (best_z or fallback_zone), posture_override


def _synthesize_kinetic_beats_for_scene(
    scene: SceneNode,
    on_cam_cues: list[str],
    char_map: dict[str, str],
    zone_specs: list[dict[str, Any]],
    *,
    beat_prefix: str = "",
    seed_offset: int = 0,
    world_state: WorldState | None = None,
) -> list[dict[str, Any]]:
    """Deterministically split a scene into 1-3 kinetic NSS beats from action movement & speaker pairings."""
    n_el = len(scene.elements)
    if not zone_specs:
        zone_specs = [{"id": "main_zone", "posture": "standing", "furniture": "main floor"}]
    z_by_id = {str(z["id"]): z for z in zone_specs}
    z_ids = [str(z["id"]) for z in zone_specs]
    first_el_by_cue = _compute_actor_first_appearance_el(scene, on_cam_cues, char_map, world_state)

    # Pick beat anchor indices: opening (0), mid-escalation (~38%), and reversal/button (~72%) when long enough
    anchors: list[int] = [0]
    if n_el >= 6:
        mid_target = max(2, int(n_el * 0.38))
        # Snap to nearest ActionBlock with a movement cue within +-2 elements if available
        best_mid = mid_target
        for cand in range(max(1, mid_target - 2), min(n_el - 2, mid_target + 3)):
            el = scene.elements[cand]
            if isinstance(el, ActionBlock) and _KINETIC_MOVE_RE.search(el.text):
                best_mid = cand
                break
        anchors.append(best_mid)
    if n_el >= 11:
        end_target = max(anchors[-1] + 2, int(n_el * 0.72))
        if end_target < n_el - 1:
            best_end = end_target
            for cand in range(max(anchors[-1] + 2, end_target - 2), min(n_el - 1, end_target + 3)):
                el = scene.elements[cand]
                if isinstance(el, ActionBlock) and _KINETIC_MOVE_RE.search(el.text):
                    best_end = cand
                    break
            anchors.append(best_end)

    # Reverse map cue -> short search tokens
    cue_tokens: dict[str, list[str]] = {}
    for raw_sp, cue in char_map.items():
        if cue not in on_cam_cues:
            continue
        toks = [t for t in re.split(r"[^A-Za-z]+", raw_sp) if len(t) >= 3]
        if toks:
            cue_tokens[cue] = toks
    for cue in on_cam_cues:
        cue_tokens.setdefault(cue, [t for t in cue.split("_") if len(t) >= 3] or [cue])

    # Pair opening positions tightly around conversational stations for multi-actor scenes,
    # while allowing solo-actor scenes to rotate across all available set zones across episodes.
    cur_state: dict[str, tuple[str, str]] = {}
    zone_pool_len = len(zone_specs) if len(on_cam_cues) <= 1 else min(len(zone_specs), max(2, len(on_cam_cues)))
    for idx, cue in enumerate(on_cam_cues):
        z_spec = zone_specs[(seed_offset + idx) % max(1, zone_pool_len)]
        cur_state[cue] = (str(z_spec["id"]), str(z_spec.get("posture") or "standing"))

    beats_out: list[dict[str, Any]] = []
    for b_num, start_idx in enumerate(anchors, start=1):
        end_idx = anchors[b_num] if b_num < len(anchors) else n_el
        seg_els = scene.elements[start_idx:end_idx]

        # Update actor zone/posture when action sentences mention them moving or changing posture
        # (for 1-beat solo-actor stubs, preserve the rotated episode seed zone)
        preserve_solo_seed = len(anchors) == 1 and len(on_cam_cues) == 1
        seg_speakers: list[str] = []
        for el in seg_els:
            if isinstance(el, DialogueBlock):
                c_hit = char_map.get(el.character, _to_upper_id(el.character))
                if c_hit in on_cam_cues and c_hit not in seg_speakers:
                    seg_speakers.append(c_hit)
            elif isinstance(el, ActionBlock) and not preserve_solo_seed:
                for sent in re.split(r"(?<=[.!?])\s+", el.text):
                    for cue in on_cam_cues:
                        if any(re.search(rf"\b{re.escape(tok)}\b", sent, re.IGNORECASE) for tok in cue_tokens.get(cue, [])):
                            prev_z, prev_p = cur_state[cue]
                            matched_z, p_ovr = _match_zone_from_prose(sent, zone_specs, prev_z)
                            new_z = matched_z if matched_z in z_by_id else prev_z
                            default_z_posture = str(z_by_id.get(new_z, {}).get("posture") or prev_p)
                            new_p = p_ovr or (default_z_posture if new_z != prev_z else prev_p)
                            cur_state[cue] = (new_z, _normalize_posture(new_p))

        active_cues = [c for c in on_cam_cues if first_el_by_cue.get(c, 0) < max(end_idx, start_idx + 1)]
        if not active_cues and on_cam_cues:
            active_cues = [on_cam_cues[0]]

        # Ensure at least one motivated kinetic shift on beat >= 2 when multiple zones exist
        if b_num >= 2 and len(z_ids) >= 2 and beats_out:
            prev_map = beats_out[-1]["_state_snapshot"]
            if all(cur_state[c] == prev_map.get(c) for c in active_cues):
                mover = seg_speakers[0] if (seg_speakers and seg_speakers[0] in active_cues) else active_cues[(b_num - 1) % len(active_cues)]
                cur_z, cur_p = cur_state[mover]
                partner = seg_speakers[1] if (len(seg_speakers) >= 2 and seg_speakers[1] in active_cues) else (active_cues[0] if mover != active_cues[0] else active_cues[-1])
                partner_z = cur_state.get(partner, (cur_z, cur_p))[0]
                # Flank adjacent to partner's zone or advance to next station zone
                alt_zones = [zid for zid in z_ids if zid != cur_z]
                next_z = next((zid for zid in alt_zones if zid != partner_z), alt_zones[0])
                next_p = "standing" if (b_num == 2 or cur_p == "seated") else str(z_by_id[next_z].get("posture") or "standing")
                cur_state[mover] = (next_z, _normalize_posture(next_p))

        active_state = _decollide_beat_blocking(
            {c: cur_state[c] for c in active_cues},
            zone_specs,
            priority_order=list(dict.fromkeys([c for c in seg_speakers if c in active_cues] + active_cues)),
            seed_offset=seed_offset,
        )
        for c, st in active_state.items():
            cur_state[c] = st

        axis_cues = [c for c in seg_speakers if c in active_cues][:2]
        for cue in active_cues:
            if len(axis_cues) >= 2:
                break
            if cue not in axis_cues:
                axis_cues.append(cue)

        bid_core = f"beat_{b_num}"
        full_bid = f"{beat_prefix}_{bid_core}" if beat_prefix else bid_core
        blk_lines = [f"    @{cue}: {{{cur_state[cue][0]}}} {cur_state[cue][1]}" for cue in active_cues]
        beats_out.append(
            {
                "beat_id": _clean_zone_id(full_bid, fallback=bid_core),
                "start_element_index": start_idx,
                "blocking": blk_lines,
                "cues": axis_cues,
                "_state_snapshot": dict(active_state),
            }
        )

    for item in beats_out:
        item.pop("_state_snapshot", None)
    return beats_out


def _select_best_zone_for_prop(
    prop_info: dict[str, Any],
    zone_specs: list[dict[str, Any]],
    default_zone: str,
) -> str:
    """Route a surface prop to the zone whose semantics best match its name/prompt."""
    if not zone_specs:
        return default_zone
    blob = f"{prop_info.get('name', '')} {prop_info.get('prompt', '')}".lower()
    p_toks = set(re.findall(r"[a-z0-9]+", blob))
    semantic_pairs = (
        ({"phone", "speakerphone", "telephone"}, {"phone", "credenza", "sideboard"}),
        ({"switchboard", "lever", "lockdown", "pulse", "tape"}, {"switchboard", "console"}),
        ({"ledger", "blotter", "carbon", "loupe", "desk", "photo", "photograph", "stamp", "card", "archive"}, {"desk", "forensics", "ledger", "archive"}),
        ({"tea", "teacup", "cup", "tray", "wine", "champagne", "flute", "bottle"}, {"tea", "cart", "table", "supper", "booth", "waiter"}),
        ({"hearth", "fireplace", "mantel"}, {"hearth", "seating"}),
        ({"door", "foyer", "briefcase", "key"}, {"foyer", "door", "entry"}),
    )
    best_zone = default_zone
    best_score = 0
    for zs in zone_specs:
        zid = str(zs.get("id") or "")
        z_blob = f"{zid} {zs.get('furniture', '')}".lower()
        z_toks = set(re.findall(r"[a-z0-9]+", z_blob))
        score = len(p_toks & z_toks) * 2
        for prop_keys, zone_keys in semantic_pairs:
            if (p_toks & prop_keys) and (z_toks & zone_keys):
                score += 3
        if score > best_score:
            best_score = score
            best_zone = zid
    return best_zone


def _match_props_for_scene(
    scene: SceneNode,
    world_state: WorldState | None,
    resolved_char_ids: set[str],
    loc_id: str | None,
    id_remap: dict[str, str],
    *,
    consolidated_props: dict[str, PropRecord] | None = None,
    loc_prop_prompts: dict[tuple[str, str], str] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    """Return (prop_decls, raw_name_to_pid) for a scene from WorldState + action prose matching."""
    prop_decls: dict[str, dict[str, Any]] = {}
    raw_name_to_pid: dict[str, str] = {}
    if not world_state:
        return prop_decls, raw_name_to_pid
    props_source = consolidated_props if consolidated_props is not None else world_state.entities.props
    if not props_source:
        return prop_decls, raw_name_to_pid

    action_blob = _scene_action_blob(scene)
    other_loc_nouns = _foreign_location_nouns(world_state, loc_id, id_remap)
    text_entries: list[tuple[str, dict[str, Any], str, bool]] = []
    fallback_entries: list[tuple[str, dict[str, Any], str, bool]] = []
    for pid, prop in props_source.items():
        mapped_loc = id_remap.get(prop.location_id, prop.location_id)
        mapped_owner = world_state.entities.resolve_alias(prop.owner_char_id) if prop.owner_char_id else ""
        owner_match = bool(mapped_owner and mapped_owner in resolved_char_ids)
        loc_match = bool(loc_id and mapped_loc and mapped_loc == loc_id)
        different_loc = bool(loc_id and mapped_loc and mapped_loc != loc_id)

        clean_name = prop.name.strip()
        if clean_name.upper().startswith("PROP_"):
            clean_name = clean_name[5:].replace("_", " ").lower()
        cand_terms: list[str] = []
        if len(clean_name) >= 3:
            cand_terms.append(clean_name)
        for al in prop.aliases:
            al_clean = str(al or "").strip()
            if al_clean.upper().startswith("PROP_"):
                al_clean = al_clean[5:].replace("_", " ").lower()
            if len(al_clean) >= 3 and "_" not in al_clean and al_clean.lower() not in {t.lower() for t in cand_terms}:
                cand_terms.append(al_clean)

        text_match = False
        matched_term = ""
        for term in cand_terms:
            if re.search(rf"\b{re.escape(term)}\b", action_blob, re.IGNORECASE):
                text_match = True
                matched_term = term
                break
        if different_loc and not text_match:
            continue
        if not (owner_match or loc_match or text_match):
            continue

        safe_pid = _to_upper_id(re.sub(r"^PROP_", "", pid, flags=re.IGNORECASE), fallback="PROP")
        raw_prompt = (loc_prop_prompts or {}).get((pid, loc_id or "")) or prop.nss_prompt or clean_name or prop.name
        prompt = _sanitize_prop_prompt(raw_prompt, other_loc_nouns=other_loc_nouns) or raw_prompt
        if len(prompt) < 5:
            prompt = f"feature prop {prompt}"
        info = {
            "prompt": prompt,
            "name": clean_name or prop.name,
            "placement": "",
            "owner_cid": mapped_owner if mapped_owner in resolved_char_ids else "",
            "series_persists": bool(prop.is_chekhov or prop.nss_hero),
        }
        raw_key = matched_term or (clean_name if (clean_name and not clean_name.upper().startswith("PROP_")) else "")
        if text_match:
            text_entries.append((safe_pid, info, raw_key, owner_match or loc_match))
        else:
            fallback_entries.append((safe_pid, info, raw_key, True))

    for safe_pid, info, raw_key, anchored in text_entries + fallback_entries:
        if len(prop_decls) >= 10 and not anchored:
            continue
        prop_decls.setdefault(safe_pid, info)
        if raw_key:
            raw_name_to_pid.setdefault(raw_key, safe_pid)
    return prop_decls, raw_name_to_pid


def _derive_default_char_aliases(cid: str, name: str) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    bare = re.sub(r"^CHAR_", "", cid, flags=re.IGNORECASE).strip()
    first = next((t for t in re.split(r"[^A-Za-z]+", name or "") if t), "")
    for cand in (bare, first.upper() if first else "", name):
        clean = str(cand or "").strip()
        if clean and clean.lower() not in seen:
            seen.add(clean.lower())
            out.append(clean)
    return out


def _register_hero_prop_focus(
    scene: SceneNode,
    hero_prop_focus: str,
    prop_decls: dict[str, dict[str, Any]],
    prop_name_map: dict[str, str],
) -> None:
    """Register BeatCard.hero_prop_focus into scene prop maps when mentioned in scene action."""
    raw_focus = str(hero_prop_focus or "").strip()
    if not raw_focus:
        return
    clean_phrase = raw_focus.replace("_", " ").strip().lower()
    if len(clean_phrase) < 3:
        return
    action_blob = _scene_action_blob(scene)
    if not re.search(rf"\b{re.escape(clean_phrase)}\b", action_blob, re.IGNORECASE):
        return
    safe_pid = _to_upper_id(re.sub(r"^PROP_", "", raw_focus, flags=re.IGNORECASE), fallback="PROP")
    focus_toks = _prop_distinctive_tokens(clean_phrase)
    if safe_pid in prop_decls:
        prop_name_map.setdefault(clean_phrase, safe_pid)
        return
    for ex_pid, ex_info in prop_decls.items():
        ex_toks = _prop_distinctive_tokens(f"{ex_pid} {ex_info.get('name', '')} {ex_info.get('prompt', '')}")
        ex_id_toks = _prop_distinctive_tokens(f"{ex_pid} {ex_info.get('name', '')}")
        if (focus_toks and ex_id_toks and (focus_toks <= ex_toks or ex_id_toks <= focus_toks)) or (
            len(focus_toks & ex_id_toks) >= 1 and len(ex_id_toks) == 1
        ):
            prop_name_map.setdefault(clean_phrase, ex_pid)
            return
    prop_decls.setdefault(
        safe_pid,
        {
            "prompt": f"tabletop {clean_phrase}",
            "name": clean_phrase,
            "placement": "",
            "owner_cid": "",
        },
    )
    prop_name_map.setdefault(clean_phrase, safe_pid)


def export_scene_to_nss(
    doc: FountainDocument,
    scene_index: int,
    world_state: WorldState | None = None,
    catalog_path: str | Path | None = None,
    *,
    scene_enrichment: dict[str, Any] | None = None,
    planned_loc_ids: set[str] | None = None,
    hero_prop_focus: str = "",
) -> str:
    """Export a single feature scene into schema-valid NSS v0.2 (.nss.md) text."""
    matching = [s for s in doc.scenes if s.scene_index == scene_index]
    if not matching:
        raise ValueError(f"Scene index {scene_index} not found in document")
    scene = matching[0]

    catalog: dict[str, Any] = {}
    if catalog_path is not None and Path(catalog_path).exists():
        catalog = json.loads(Path(catalog_path).read_text(encoding="utf-8"))

    title = doc.title_page.get_first("Title", "UNTITLED FEATURE")
    author = doc.title_page.get_first("Author", "Feature Writer")
    draft_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    raw_loc = scene.slugline.location if scene.slugline and scene.slugline.location else f"SCENE_{scene_index}"
    set_const = _to_upper_id(raw_loc, fallback="SET")

    id_remap: dict[str, str] = {}
    consolidated_props: dict[str, PropRecord] = {}
    loc_rec: LocationRecord | None = None
    if world_state and world_state.entities.locations:
        canonical_locs, id_remap = consolidate_world_locations(world_state, planned_loc_ids=planned_loc_ids)
        anchors = set(canonical_locs.keys())
        resolved_lid = (
            world_state.entities.resolve_location(raw_loc, canonical_ids=anchors)
            or world_state.entities.resolve_location(raw_loc)
        )
        if resolved_lid:
            resolved_lid = id_remap.get(resolved_lid, resolved_lid)
            loc_rec = canonical_locs.get(resolved_lid) or world_state.entities.locations.get(resolved_lid)
    loc_prop_prompts: dict[tuple[str, str], str] = {}
    if world_state:
        consolidated_props, prop_remap = consolidate_world_props(world_state, id_remap=id_remap)
        loc_prop_prompts = _collect_location_prop_prompts(world_state, prop_remap, id_remap)

    set_id, cat_entry, base_zones = _resolve_authoritative_set_and_zones(loc_rec, raw_loc, catalog)
    set_desc = (
        (loc_rec.description if loc_rec and len(loc_rec.description) >= 10 else "")
        or (cat_entry.get("summary") if cat_entry and len(str(cat_entry.get("summary", ""))) >= 10 else "")
        or f"Feature screenplay environment representing {raw_loc}."
    )

    enrich_zones = list((scene_enrichment or {}).get("zones") or [])
    enrich_props = list((scene_enrichment or {}).get("props") or [])
    enrich_beats = list((scene_enrichment or {}).get("beats") or [])
    locked_cat_zones = _catalog_usable_zones(cat_entry) if _is_locked_catalog_set(loc_rec, cat_entry) else []
    zone_remap: dict[str, str] = {}

    if locked_cat_zones:
        locked_cat_set = set(locked_cat_zones)
        clean_base = [_clean_zone_id(z, fallback="") for z in base_zones if str(z).strip()]
        valid_base = list(dict.fromkeys(z for z in clean_base if z in locked_cat_set))
        base_zones = list(dict.fromkeys([*valid_base, *locked_cat_zones]))
        cat_zone_specs = _format_zone_dicts(base_zones, cat_entry=cat_entry)
        zone_remap = _build_locked_zone_remap(cat_zone_specs, enrich_zones, enrich_beats, enrich_props)
        valid_enrich_zones = [ez for ez in enrich_zones if isinstance(ez, dict) and _extract_zone_id(ez) in locked_cat_set]
        all_zone_specs = _format_zone_dicts(base_zones, valid_enrich_zones, cat_entry=cat_entry)
        scene_introduced_zones = [
            zid
            for z in (
                [_extract_zone_id(ez) for ez in valid_enrich_zones]
                + [
                    zone_remap.get(_clean_zone_id(str(blk["zone"]), fallback=""), _clean_zone_id(str(blk["zone"]), fallback=""))
                    for b in enrich_beats
                    if isinstance(b, dict)
                    for blk in (b.get("blocking") or [])
                    if isinstance(blk, dict) and blk.get("zone")
                ]
            )
            if (zid := z) and zid in locked_cat_set
        ]
        scene_introduced_zones = list(dict.fromkeys(scene_introduced_zones))
    else:
        # Collect zones introduced by scene enrichment (zone definitions, blocking, prop placements)
        scene_introduced_zones = []
        for ez in enrich_zones:
            zid = _extract_zone_id(ez)
            if zid and zid not in scene_introduced_zones:
                scene_introduced_zones.append(zid)
        for b in enrich_beats:
            if not isinstance(b, dict):
                continue
            for blk in b.get("blocking") or []:
                if isinstance(blk, dict) and blk.get("zone"):
                    zid = _clean_zone_id(str(blk["zone"]), fallback="")
                    if zid and zid not in scene_introduced_zones:
                        scene_introduced_zones.append(zid)
        for ep in enrich_props:
            if isinstance(ep, dict) and ep.get("placement"):
                m_pl = re.search(r"\{([a-zA-Z0-9_]+)\}", str(ep["placement"]))
                if m_pl:
                    zid = _clean_zone_id(m_pl.group(1), fallback="")
                    if zid and zid not in scene_introduced_zones:
                        scene_introduced_zones.append(zid)

        for zid in scene_introduced_zones:
            if zid not in base_zones:
                base_zones.append(zid)
        if not base_zones:
            base_zones = ["main_zone"]
        all_zone_specs = _format_zone_dicts(base_zones, enrich_zones, cat_entry=cat_entry)
    valid_zone_ids = {z["id"] for z in all_zone_specs}
    primary_zone = (
        scene_introduced_zones[0]
        if scene_introduced_zones and scene_introduced_zones[0] in valid_zone_ids
        else all_zone_specs[0]["id"]
    )

    # Gather speaking + silent action-referenced on-camera characters (canonical alias deduplication)
    speakers = list(scene.speaking_characters())
    offscreen_ext_re = re.compile(
        r"\b(?:V\.?O\.?|O\.?S\.?|O\.?C\.?|VOICE[- ]?OVER|OFF[- ]?SCREEN)\b",
        re.IGNORECASE,
    )
    scene_action_text = "\n".join(
        el.text for el in scene.elements if isinstance(el, ActionBlock)
    )
    scene_offscreen_speakers: set[str] = set()
    for sp in speakers:
        dlg_blocks = [
            el for el in scene.elements if isinstance(el, DialogueBlock) and el.character == sp
        ]
        if not dlg_blocks or not all(
            bool(el.extension and offscreen_ext_re.search(el.extension))
            for el in dlg_blocks
        ):
            continue
        sp_tokens = [sp.strip(), sp.strip().replace(" ", "_")]
        first_token = sp.strip().split()[0] if sp.strip().split() else ""
        if len(first_token) >= 3 and first_token.upper() not in {"THE", "MAN", "WOMAN", "VOICE"}:
            sp_tokens.append(first_token)
        if not any(
            re.search(r"\b" + re.escape(tok) + r"\b", scene_action_text, re.IGNORECASE)
            for tok in sp_tokens
            if tok
        ):
            scene_offscreen_speakers.add(sp)
    seen_sp_upper = {s.strip().upper() for s in speakers}
    seen_sp_resolved = (
        {world_state.entities.resolve_alias(s) for s in speakers}
        if world_state
        else set()
    )
    offscreen_sp_upper = {s.strip().upper() for s in scene_offscreen_speakers}
    offscreen_sp_resolved = (
        {world_state.entities.resolve_alias(s) for s in scene_offscreen_speakers}
        if world_state
        else set()
    )
    for inferred in _infer_silent_scene_actors(scene, world_state):
        inf_up = inferred.strip().upper()
        inf_res = world_state.entities.resolve_alias(inferred) if world_state else inf_up
        if (
            inf_up in seen_sp_upper
            or inf_up in offscreen_sp_upper
            or (world_state and (inf_res in seen_sp_resolved or inf_res in offscreen_sp_resolved))
        ):
            continue
        speakers.append(inferred)
        seen_sp_upper.add(inf_up)
        if world_state:
            seen_sp_resolved.add(inf_res)
    char_map: dict[str, str] = {}
    char_decls: dict[str, dict[str, str]] = {}
    resolved_char_to_cue: dict[str, str] = {}
    voice_only_cues: set[str] = set()
    for sp in speakers:
        cid = _to_upper_id(sp, fallback="CHAR")
        char_map[sp] = cid
        rec = None
        if world_state:
            resolved = world_state.entities.resolve_alias(sp)
            rec = world_state.entities.characters.get(resolved)
            if rec:
                resolved_char_to_cue[resolved] = cid
        pres = rec.presence if rec is not None else ("voice_only" if sp in scene_offscreen_speakers else "on_camera")
        if pres in {"voice_only", "voiceover"}:
            voice_only_cues.add(cid)
        fields: dict[str, str] = {}
        if pres != "on_camera":
            fields["presence"] = pres
        if rec and len(rec.nss_dna) >= 10:
            fields["dna"] = rec.nss_dna
        elif pres not in {"voice_only", "voiceover"}:
            fields["dna"] = f"{sp.title()}, grounded feature character in neutral wardrobe and expression"
        if rec:
            if rec.age:
                fields["age"] = rec.age
            if rec.sex:
                fields["sex"] = rec.sex
            if rec.wardrobe_default and pres not in {"voice_only", "voiceover"}:
                fields["wardrobe_default"] = rec.wardrobe_default
            if rec.voice_profile:
                fields["voice_profile"] = rec.voice_profile
        char_decls[cid] = fields

    if not char_decls:
        char_decls["ENSEMBLE_LEAD"] = {"dna": "Feature lead character standing in the scene space"}

    on_camera_cues = [c for c in char_decls if c not in voice_only_cues] or list(char_decls.keys())
    on_camera_set = set(on_camera_cues)

    # Props: when scene_enrichment supplies props, prefer them cleanly to avoid WorldState duplicates
    if enrich_props:
        prop_decls: dict[str, dict[str, Any]] = {}
        prop_name_map: dict[str, str] = {}
        for ep in enrich_props:
            if not isinstance(ep, dict):
                continue
            raw_pid = str(ep.get("prop_id") or ep.get("id") or "").strip()
            if not raw_pid:
                continue
            safe_pid = _to_upper_id(re.sub(r"^PROP_", "", raw_pid, flags=re.IGNORECASE), fallback="PROP")
            prompt = str(ep.get("prompt") or safe_pid.replace("_", " ").lower()).strip()
            if len(prompt) < 5:
                prompt = f"feature prop {prompt}"
            raw_placement = _rewrite_surface_placement_zone(str(ep.get("placement") or ""), zone_remap)
            placement = _validate_prop_placement(
                raw_placement,
                valid_zone_ids=valid_zone_ids,
                valid_chars=on_camera_set,
                default_zone=primary_zone,
            )
            prop_decls[safe_pid] = {
                "prompt": prompt,
                "placement": placement,
                "owner_cid": "",
            }
            # Register text match patterns for action-line tagging
            cand_phrases: list[str] = []
            if ep.get("text_match"):
                cand_phrases.append(str(ep["text_match"]).strip())
            pid_phrase = safe_pid.replace("_", " ").lower()
            cand_phrases.append(pid_phrase)
            words = pid_phrase.split()
            if len(words) >= 2 and len(words[-1]) >= 3:
                cand_phrases.append(words[-1])
            for phrase in cand_phrases:
                p_clean = phrase.strip()
                if len(p_clean) < 3:
                    continue
                if (
                    len(safe_pid.split("_")) >= 2
                    and len(p_clean.split()) == 1
                    and p_clean.lower() in _MATERIAL_MODIFIER_WORDS
                ):
                    continue
                if p_clean not in prop_name_map:
                    prop_name_map[p_clean] = safe_pid
    else:
        prop_decls, prop_name_map = _match_props_for_scene(
            scene,
            world_state,
            set(resolved_char_to_cue.keys()) | set(char_decls.keys()),
            loc_rec.loc_id if loc_rec else None,
            id_remap,
            consolidated_props=consolidated_props,
            loc_prop_prompts=loc_prop_prompts,
        )
        if hero_prop_focus:
            _register_hero_prop_focus(scene, hero_prop_focus, prop_decls, prop_name_map)

    # Assign default placement if none specified (surface vs held heuristic + semantic zone matching)
    for p_info in prop_decls.values():
        if not p_info["placement"]:
            owner_cue = resolved_char_to_cue.get(p_info["owner_cid"], "")
            if owner_cue and owner_cue in on_camera_set and _should_place_held(p_info["prompt"], p_info.get("name", "")):
                p_info["placement"] = f"held(@{owner_cue})"
            else:
                target_z = _select_best_zone_for_prop(p_info, all_zone_specs, primary_zone)
                p_info["placement"] = f"surface({{{target_z}}})"
    _enforce_single_held_prop_per_actor(prop_decls, all_zone_specs, primary_zone)

    # Render scene body FIRST so we know exact referenced props & zones (avoids W001 / W006)
    beats_by_el: dict[int, list[dict[str, Any]]] = {}
    used_beats: list[dict[str, Any]] = []
    first_el_by_cue_single = _compute_actor_first_appearance_el(scene, on_camera_cues, char_map, world_state)
    carry_state_single: dict[str, tuple[str, str]] = {}
    indexed_single_beats = sorted(
        [
            (
                min(max(0, int(b.get("start_element_index") or 0)), max(0, len(scene.elements) - 1)),
                b_idx,
                b,
            )
            for b_idx, b in enumerate(enrich_beats, start=1)
            if isinstance(b, dict)
        ],
        key=lambda item: (item[0], item[1]),
    )
    for pos_b, (start_el, b_idx, b) in enumerate(indexed_single_beats):
        end_el = next(
            (s_next for s_next, _, _ in indexed_single_beats[pos_b + 1 :] if s_next > start_el),
            len(scene.elements),
        )
        bid = _clean_zone_id(str(b.get("beat_id") or f"beat_{b_idx}"), fallback=f"beat_{b_idx}")
        seen_in_beat: list[str] = []
        for blk in b.get("blocking") or []:
            if not isinstance(blk, dict):
                continue
            raw_c = str(blk.get("character") or "").lstrip("@").strip()
            cue = _resolve_cue_for_actor(raw_c, char_decls, world_state, resolved_char_to_cue)
            if not cue or cue in voice_only_cues:
                continue
            raw_z = _clean_zone_id(str(blk.get("zone") or primary_zone), fallback=primary_zone)
            z_id = zone_remap.get(raw_z, raw_z)
            if z_id not in valid_zone_ids:
                z_id = primary_zone
            posture = _normalize_posture(blk.get("posture"))
            carry_state_single[cue] = (z_id, posture)
            if cue not in seen_in_beat:
                seen_in_beat.append(cue)
        used_now = {z for z, _ in carry_state_single.values()}
        for idx_c, cue in enumerate(on_camera_cues):
            if cue in carry_state_single:
                continue
            if first_el_by_cue_single.get(cue, 0) < max(end_el, start_el + 1):
                pref_idx = idx_c % len(all_zone_specs)
                cand_spec = all_zone_specs[pref_idx]
                if cand_spec["id"] in used_now:
                    free = next((zs for zs in all_zone_specs if zs["id"] not in used_now), cand_spec)
                    cand_spec = free
                carry_state_single[cue] = (cand_spec["id"], cand_spec["posture"])
                used_now.add(cand_spec["id"])
        carry_state_single = _decollide_beat_blocking(
            carry_state_single,
            all_zone_specs,
            priority_order=seen_in_beat + [c for c in on_camera_cues if c in carry_state_single and c not in seen_in_beat],
        )
        blocking_lines = [
            f"    @{cue}: {{{carry_state_single[cue][0]}}} {carry_state_single[cue][1]}"
            for cue in on_camera_cues
            if cue in carry_state_single
        ]
        active_axis_cues = [c for c in seen_in_beat if c in carry_state_single]
        for c in on_camera_cues:
            if len(active_axis_cues) >= 2:
                break
            if c in carry_state_single and c not in active_axis_cues:
                active_axis_cues.append(c)
        beats_by_el.setdefault(start_el, []).append(
            {"beat_id": bid, "blocking": blocking_lines, "cues": active_axis_cues}
        )
        used_beats.append(b)

    if not used_beats:
        synth_beats = _synthesize_kinetic_beats_for_scene(
            scene,
            on_camera_cues,
            char_map,
            all_zone_specs,
            world_state=world_state,
        )
        for sb in synth_beats:
            beats_by_el.setdefault(int(sb["start_element_index"]), []).append(sb)

    body_lines: list[str] = []
    prop_anchor_emitted = False
    action_char_map = {sp: cid for sp, cid in char_map.items() if cid not in voice_only_cues}
    for el_idx, el in enumerate(scene.elements):
        for beat in beats_by_el.get(el_idx, []):
            b_cues = beat.get("cues") or []
            axis_suffix = (
                f" | axis: {b_cues[0]}<->{b_cues[1]} | a_side: south"
                if len(b_cues) >= 2
                else ""
            )
            body_lines.append(f">> {beat['beat_id']}{axis_suffix}")
            if beat["blocking"]:
                body_lines.append("  blocking:")
                body_lines.extend(beat["blocking"])
            if not prop_anchor_emitted and prop_decls:
                prop_anchor_emitted = True
                first_prop, first_info = next(iter(prop_decls.items()))
                m_pz = re.search(r"surface\(\{([a-z][a-z0-9_]*)\}\)", first_info.get("placement", ""))
                if m_pz:
                    body_lines.append(f"A ${first_prop} rests at {{{m_pz.group(1)}}}.")
                else:
                    body_lines.append(f"A ${first_prop} rests within reach.")
            body_lines.append("")
        if isinstance(el, ActionBlock):
            body_lines.append(_sanitize_prose_for_nss(el.text, action_char_map, prop_name_map, escape_cue_lines=True))
            body_lines.append("")
        elif isinstance(el, DialogueBlock):
            cid = char_map.get(el.character, _to_upper_id(el.character))
            ext = el.extension
            if not ext and cid in voice_only_cues:
                pres = char_decls.get(cid, {}).get("presence", "voice_only")
                ext = "V.O." if pres == "voiceover" else "O.S."
            cue = f"{cid} ({ext})" if ext else cid
            body_lines.append(cue)
            for dl in el.lines:
                body_lines.append(_sanitize_prose_for_nss(dl.text, {}))
            body_lines.append("")

    body_text = "\n".join(body_lines)
    referenced_props = set(re.findall(r"\$([A-Z][A-Z0-9_]*)", body_text))
    prop_decls = {pid: info for pid, info in prop_decls.items() if pid in referenced_props}
    if scene_enrichment is not None:
        body_zones = set(re.findall(r"\{([a-z][a-z0-9_]*)\}", body_text))
        if body_zones:
            fallback_z = next((z["id"] for z in all_zone_specs if z["id"] in body_zones), sorted(body_zones)[0])
            for p_info in prop_decls.values():
                m_pz = re.search(r"surface\(\{([a-z][a-z0-9_]*)\}\)", p_info.get("placement", ""))
                if m_pz and m_pz.group(1) not in body_zones:
                    p_info["placement"] = f"surface({{{fallback_z}}})"
        referenced_zones = set(body_zones)
        for p_info in prop_decls.values():
            referenced_zones.update(re.findall(r"\{([a-z][a-z0-9_]*)\}", p_info.get("placement", "")))
        zone_specs = [z for z in all_zone_specs if z["id"] in referenced_zones] or [all_zone_specs[0]]
    else:
        zone_specs = all_zone_specs

    lines: list[str] = [
        f"Title: {title}",
        f"Author: {author}",
        f"Draft date: {draft_date}",
        "Format: NoosphereScreenplay v0.2",
        "",
        "/*== CAST ==",
    ]

    for cid, fields in char_decls.items():
        lines.append(f"@{cid}")
        for k, v in fields.items():
            lines.append(f"  {k}: {v}")
        lines.append("")

    if prop_decls:
        lines.append("== PROPS ==")
        for pid, p_info in prop_decls.items():
            lines.append(f"${pid}: {p_info['prompt']}")
            if p_info.get("placement"):
                lines.append(f"  placement: {p_info['placement']}")
        lines.append("")

    lines.append("== ZONES ==")
    for z in zone_specs:
        lines.append(f"{{{z['id']}}}")
        lines.append(f"  posture: {z['posture']}")
        lines.append(f"  furniture: {z['furniture']}")
        if z.get("facing"):
            lines.append(f"  facing: {z['facing']}")
        if z.get("wall"):
            lines.append(f"  wall: {z['wall']}")
        lines.append("")

    lines.append("== SETS ==")
    lines.append(f"#{set_const}")
    lines.append(f"  slug: {_normalized_slug(scene.slugline, raw_loc)}")
    lines.append(f"  set_id: {set_id}")
    lines.append(f"  desc: {set_desc}")
    lines.append("  zones: " + ", ".join(f"{{{z['id']}}}" for z in zone_specs))
    if loc_rec and loc_rec.nss_size_m and len(loc_rec.nss_size_m) == 3:
        lines.append(f"  size_m: [{loc_rec.nss_size_m[0]}, {loc_rec.nss_size_m[1]}, {loc_rec.nss_size_m[2]}]")
    if loc_rec and loc_rec.nss_walls:
        has_all_four = all(k in loc_rec.nss_walls for k in ("north", "south", "east", "west"))
        if has_all_four:
            lines.append("  walls:")
            for side in ("north", "south", "east", "west"):
                lines.append(f"    {side}: {loc_rec.nss_walls[side]}")
    if loc_rec and loc_rec.nss_lighting_preset:
        lines.append(f"  lighting_preset: {loc_rec.nss_lighting_preset}")
    if loc_rec and loc_rec.nss_cinematic_trope:
        lines.append(f"  cinematic_trope: {loc_rec.nss_cinematic_trope}")
    lines.append("==*/")
    lines.append("")
    lines.append(f"#{set_const}")
    lines.append("")
    lines.extend(body_lines)

    return "\n".join(lines).rstrip() + "\n"


def compute_series_recurrence(
    doc: FountainDocument,
    grouped_episodes: dict[int, list[int]],
    world_state: WorldState | None = None,
    *,
    planned_loc_ids: set[str] | None = None,
) -> tuple[set[str], set[str]]:
    """Return `(series_prop_ids, recurring_cast_ids)` referenced across >= 2 episodes."""
    if not grouped_episodes:
        return set(), set()

    id_remap: dict[str, str] = {}
    canonical_locs: dict[str, LocationRecord] = {}
    consolidated_props: dict[str, PropRecord] = {}
    if world_state and world_state.entities.locations:
        canonical_locs, id_remap = consolidate_world_locations(world_state, planned_loc_ids=planned_loc_ids)
    if world_state:
        consolidated_props, _ = consolidate_world_props(world_state, id_remap=id_remap)
    anchors = set(canonical_locs.keys())
    scene_by_idx = {s.scene_index: s for s in doc.scenes}

    char_ep_counts: dict[str, int] = {}
    prop_ep_counts: dict[str, int] = {}
    for ep_indices in grouped_episodes.values():
        ep_chars: set[str] = set()
        ep_props: set[str] = set()
        for si in ep_indices:
            sc = scene_by_idx.get(si)
            if sc is None:
                continue
            speakers = list(sc.speaking_characters())
            existing_sp = {s.upper() for s in speakers}
            for inferred in _infer_silent_scene_actors(sc, world_state):
                if inferred.upper() not in existing_sp:
                    speakers.append(inferred)
                    existing_sp.add(inferred.upper())
            resolved_cids: set[str] = set()
            for sp in speakers:
                cid = _to_upper_id(sp, fallback="CHAR")
                ep_chars.add(cid)
                resolved_cids.add(cid)
                if world_state:
                    resolved = world_state.entities.resolve_alias(sp)
                    if resolved:
                        resolved_cids.add(resolved)
            loc_id: str | None = None
            raw_loc = sc.slugline.location if sc.slugline and sc.slugline.location else ""
            if world_state and world_state.entities.locations and raw_loc:
                hit = (
                    world_state.entities.resolve_location(raw_loc, canonical_ids=anchors)
                    or world_state.entities.resolve_location(raw_loc)
                )
                if hit:
                    loc_id = id_remap.get(hit, hit)
            matched_props, _ = _match_props_for_scene(
                sc,
                world_state,
                resolved_cids,
                loc_id,
                id_remap,
                consolidated_props=consolidated_props,
            )
            ep_props.update(matched_props.keys())
        for cid in ep_chars:
            char_ep_counts[cid] = char_ep_counts.get(cid, 0) + 1
        for pid in ep_props:
            prop_ep_counts[pid] = prop_ep_counts.get(pid, 0) + 1

    recurring_cast = {cid for cid, cnt in char_ep_counts.items() if cnt >= 2}
    series_props = {pid for pid, cnt in prop_ep_counts.items() if cnt >= 2}
    for pid, rec in consolidated_props.items():
        if rec.is_chekhov or rec.nss_hero:
            safe_pid = _to_upper_id(re.sub(r"^PROP_", "", pid, flags=re.IGNORECASE), fallback="PROP")
            series_props.add(safe_pid)
    return series_props, recurring_cast


def export_episode_to_nss(
    doc: FountainDocument,
    scene_indices: list[int],
    world_state: WorldState | None = None,
    catalog_path: str | Path | None = None,
    *,
    episode_num: int = 1,
    episode_title: str = "",
    planned_loc_ids: set[str] | None = None,
    scene_enrichments: dict[int, dict[str, Any]] | None = None,
    beat_cards: list[Any] | None = None,
    series_id: str | None = None,
    series_prop_ids: set[str] | None = None,
    recurring_cast_ids: set[str] | None = None,
) -> str:
    """Compile a multi-scene episode into a single deduplicated NSS v0.2 (.nss.md) document."""
    scene_by_idx = {s.scene_index: s for s in doc.scenes}
    selected_scenes = [scene_by_idx[i] for i in scene_indices if i in scene_by_idx]
    if not selected_scenes:
        raise ValueError(f"No matching scene indices found for episode {episode_num}: {scene_indices}")

    catalog: dict[str, Any] = {}
    if catalog_path is not None and Path(catalog_path).exists():
        catalog = json.loads(Path(catalog_path).read_text(encoding="utf-8"))

    base_title = doc.title_page.get_first("Title", "UNTITLED SERIES")
    ep_title_str = f"{base_title} - Episode {episode_num:02d}"
    if episode_title.strip():
        ep_title_str = f"{ep_title_str}: {episode_title.strip()}"
    author = doc.title_page.get_first("Author", "Feature Writer")
    draft_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    is_limited_series = bool(
        series_id
        or getattr(getattr(world_state, "charter", None), "format_type", "") == "limited_series"
        or len(doc.scenes) > len(selected_scenes)
    )
    effective_series_id = (
        _to_snake_id(series_id, fallback="series")
        if series_id
        else (_to_snake_id(base_title, fallback="series") if is_limited_series else "")
    )
    persist_prop_set = {str(p).strip().lstrip("$").upper() for p in (series_prop_ids or set()) if str(p).strip()}
    recurring_cast_set = {str(c).strip().lstrip("@").upper() for c in (recurring_cast_ids or set()) if str(c).strip()}

    id_remap: dict[str, str] = {}
    canonical_locs: dict[str, LocationRecord] = {}
    if world_state and world_state.entities.locations:
        canonical_locs, id_remap = consolidate_world_locations(world_state, planned_loc_ids=planned_loc_ids)
    consolidated_props: dict[str, PropRecord] = {}
    loc_prop_prompts: dict[tuple[str, str], str] = {}
    if world_state:
        consolidated_props, prop_remap = consolidate_world_props(world_state, id_remap=id_remap)
        loc_prop_prompts = _collect_location_prop_prompts(world_state, prop_remap, id_remap)
    anchors = set(canonical_locs.keys())

    merged_chars: dict[str, dict[str, str]] = {}
    episode_on_cam_cues: set[str] = set()
    episode_offscreen_only_cues: set[str] = set()
    merged_props: dict[str, dict[str, Any]] = {}
    merged_zones: dict[str, dict[str, Any]] = {}
    merged_sets: dict[str, dict[str, Any]] = {}
    body_sections: list[str] = []

    card_by_sid = {str(getattr(c, "scene_id", "") or ""): c for c in (beat_cards or [])}
    card_list = list(beat_cards or [])
    set_visit_counts: dict[str, int] = {}
    prop_to_set: dict[str, str] = {}
    for ch_pos, scene in enumerate(selected_scenes, start=1):
        enrich = (scene_enrichments or {}).get(scene.scene_index)
        raw_loc = scene.slugline.location if scene.slugline and scene.slugline.location else f"SCENE_{scene.scene_index}"
        set_const = _to_upper_id(raw_loc, fallback="SET")

        loc_rec: LocationRecord | None = None
        if world_state and world_state.entities.locations:
            resolved_lid = (
                world_state.entities.resolve_location(raw_loc, canonical_ids=anchors)
                or world_state.entities.resolve_location(raw_loc)
            )
            if resolved_lid:
                resolved_lid = id_remap.get(resolved_lid, resolved_lid)
                loc_rec = canonical_locs.get(resolved_lid) or world_state.entities.locations.get(resolved_lid)

        set_id, cat_entry, base_zones = _resolve_authoritative_set_and_zones(loc_rec, raw_loc, catalog)
        set_desc = (
            (loc_rec.description if loc_rec and len(loc_rec.description) >= 10 else "")
            or (cat_entry.get("summary") if cat_entry and len(str(cat_entry.get("summary", ""))) >= 10 else "")
            or f"Limited series set representing {raw_loc}."
        )

        enrich_zones = list((enrich or {}).get("zones") or [])
        enrich_props = list((enrich or {}).get("props") or [])
        enrich_beats = list((enrich or {}).get("beats") or [])
        locked_cat_zones = _catalog_usable_zones(cat_entry) if _is_locked_catalog_set(loc_rec, cat_entry) else []
        zone_remap: dict[str, str] = {}
        if locked_cat_zones:
            locked_cat_set = set(locked_cat_zones)
            clean_base = [_clean_zone_id(z, fallback="") for z in base_zones if str(z).strip()]
            valid_base = list(dict.fromkeys(z for z in clean_base if z in locked_cat_set))
            base_zones = list(dict.fromkeys([*valid_base, *locked_cat_zones]))
            cat_zone_specs = _format_zone_dicts(base_zones, cat_entry=cat_entry)
            zone_remap = _build_locked_zone_remap(cat_zone_specs, enrich_zones, enrich_beats, enrich_props)
            valid_enrich_zones = [ez for ez in enrich_zones if isinstance(ez, dict) and _extract_zone_id(ez) in locked_cat_set]
            scene_zone_specs = _format_zone_dicts(base_zones, valid_enrich_zones, cat_entry=cat_entry)
        else:
            for ez in enrich_zones:
                zid = _extract_zone_id(ez)
                if zid and zid not in base_zones:
                    base_zones.append(zid)
            if not base_zones:
                base_zones = ["main_zone"]
            scene_zone_specs = _format_zone_dicts(base_zones, enrich_zones, cat_entry=cat_entry)
        valid_zone_ids = {z["id"] for z in scene_zone_specs}
        primary_zone = scene_zone_specs[0]["id"]
        for zs in scene_zone_specs:
            merged_zones.setdefault(zs["id"], zs)

        speakers = list(scene.speaking_characters())
        offscreen_ext_re = re.compile(
            r"\b(?:V\.?O\.?|O\.?S\.?|O\.?C\.?|VOICE[- ]?OVER|OFF[- ]?SCREEN)\b",
            re.IGNORECASE,
        )
        scene_action_text = "\n".join(
            el.text for el in scene.elements if isinstance(el, ActionBlock)
        )
        scene_offscreen_speakers: set[str] = set()
        for sp in speakers:
            dlg_blocks = [
                el
                for el in scene.elements
                if isinstance(el, DialogueBlock) and el.character == sp
            ]
            if not dlg_blocks or not all(
                bool(el.extension and offscreen_ext_re.search(el.extension))
                for el in dlg_blocks
            ):
                continue
            sp_tokens = [sp.strip(), sp.strip().replace(" ", "_")]
            first_token = sp.strip().split()[0] if sp.strip().split() else ""
            if len(first_token) >= 3 and first_token.upper() not in {"THE", "MAN", "WOMAN", "VOICE"}:
                sp_tokens.append(first_token)
            mentioned_in_action = any(
                re.search(r"\b" + re.escape(tok) + r"\b", scene_action_text, re.IGNORECASE)
                for tok in sp_tokens
                if tok
            )
            if not mentioned_in_action:
                scene_offscreen_speakers.add(sp)

        seen_ep_upper = {s.strip().upper() for s in speakers}
        seen_ep_resolved = (
            {world_state.entities.resolve_alias(s) for s in speakers}
            if world_state
            else set()
        )
        offscreen_ep_resolved = (
            {world_state.entities.resolve_alias(s) for s in scene_offscreen_speakers}
            if world_state
            else set()
        )
        offscreen_ep_upper = {s.strip().upper() for s in scene_offscreen_speakers}
        for inferred in _infer_silent_scene_actors(scene, world_state):
            inf_up = inferred.strip().upper()
            inf_res = world_state.entities.resolve_alias(inferred) if world_state else inf_up
            if (
                inf_up in seen_ep_upper
                or inf_up in offscreen_ep_upper
                or (world_state and (inf_res in seen_ep_resolved or inf_res in offscreen_ep_resolved))
            ):
                continue
            speakers.append(inferred)
            seen_ep_upper.add(inf_up)
            if world_state:
                seen_ep_resolved.add(inf_res)
        char_map: dict[str, str] = {}
        resolved_char_to_cue: dict[str, str] = {}
        voice_only_cues: set[str] = set()
        scene_offscreen_cues: set[str] = set()
        scene_char_cues: list[str] = []
        for sp in speakers:
            cid = _to_upper_id(sp, fallback="CHAR")
            char_map[sp] = cid
            scene_char_cues.append(cid)
            if sp in scene_offscreen_speakers:
                scene_offscreen_cues.add(cid)
            rec = None
            if world_state:
                resolved = world_state.entities.resolve_alias(sp)
                rec = world_state.entities.characters.get(resolved)
                if rec:
                    resolved_char_to_cue[resolved] = cid
            pres = rec.presence if rec is not None else "on_camera"
            if pres in {"voice_only", "voiceover"}:
                voice_only_cues.add(cid)
            if cid not in merged_chars:
                fields: dict[str, str] = {}
                if pres != "on_camera":
                    fields["presence"] = pres
                if rec and len(rec.nss_dna) >= 10:
                    fields["dna"] = rec.nss_dna
                elif pres not in {"voice_only", "voiceover"}:
                    fields["dna"] = f"{sp.title()}, grounded thriller character in neutral wardrobe and expression"
                if rec:
                    if rec.age:
                        fields["age"] = rec.age
                    if rec.sex:
                        fields["sex"] = rec.sex
                    if rec.wardrobe_default and pres not in {"voice_only", "voiceover"}:
                        fields["wardrobe_default"] = rec.wardrobe_default
                    if rec.voice_profile:
                        fields["voice_profile"] = rec.voice_profile
                merged_chars[cid] = fields

        if not scene_char_cues:
            merged_chars.setdefault("ENSEMBLE_LEAD", {"dna": "Lead character standing in the scene space"})
            scene_char_cues = ["ENSEMBLE_LEAD"]

        episode_on_cam_cues.update(
            c for c in scene_char_cues if c not in voice_only_cues and c not in scene_offscreen_cues
        )
        episode_offscreen_only_cues.update(scene_offscreen_cues)

        on_cam_cues = [
            c for c in scene_char_cues if c not in voice_only_cues and c not in scene_offscreen_cues
        ] or scene_char_cues
        on_cam_set = set(on_cam_cues)

        if enrich_props:
            scene_prop_decls: dict[str, dict[str, Any]] = {}
            prop_name_map: dict[str, str] = {}
            for ep_item in enrich_props:
                if not isinstance(ep_item, dict):
                    continue
                raw_pid = str(ep_item.get("prop_id") or ep_item.get("id") or "").strip()
                if not raw_pid:
                    continue
                safe_pid = _to_upper_id(re.sub(r"^PROP_", "", raw_pid, flags=re.IGNORECASE), fallback="PROP")
                prompt = str(ep_item.get("prompt") or safe_pid.replace("_", " ").lower()).strip()
                if len(prompt) < 5:
                    prompt = f"feature prop {prompt}"
                raw_placement = _rewrite_surface_placement_zone(str(ep_item.get("placement") or ""), zone_remap)
                placement = _validate_prop_placement(
                    raw_placement,
                    valid_zone_ids=valid_zone_ids,
                    valid_chars=on_cam_set,
                    default_zone=primary_zone,
                )
                scene_prop_decls[safe_pid] = {"prompt": prompt, "placement": placement, "owner_cid": ""}
                if ep_item.get("text_match"):
                    tm = str(ep_item["text_match"]).strip()
                    if len(tm) >= 3 and not (
                        len(safe_pid.split("_")) >= 2
                        and len(tm.split()) == 1
                        and tm.lower() in _MATERIAL_MODIFIER_WORDS
                    ):
                        prop_name_map[tm] = safe_pid
                prop_name_map[safe_pid.replace("_", " ").lower()] = safe_pid
        else:
            scene_prop_decls, prop_name_map = _match_props_for_scene(
                scene,
                world_state,
                set(resolved_char_to_cue.keys()) | set(scene_char_cues),
                loc_rec.loc_id if loc_rec else None,
                id_remap,
                consolidated_props=consolidated_props,
                loc_prop_prompts=loc_prop_prompts,
            )
            matched_card = card_by_sid.get(scene.scene_id) or (
                card_list[scene.scene_index - 1] if 0 <= scene.scene_index - 1 < len(card_list) else None
            )
            if matched_card is not None and getattr(matched_card, "hero_prop_focus", ""):
                _register_hero_prop_focus(scene, str(matched_card.hero_prop_focus), scene_prop_decls, prop_name_map)

        _enforce_single_held_prop_per_actor(scene_prop_decls, scene_zone_specs, primary_zone)
        for safe_pid, p_info in scene_prop_decls.items():
            if not p_info["placement"]:
                owner_cue = resolved_char_to_cue.get(p_info["owner_cid"], "")
                if owner_cue and owner_cue in on_cam_set and _should_place_held(p_info["prompt"], p_info.get("name", "")):
                    p_info["placement"] = f"held(@{owner_cue})"
                else:
                    target_z = _select_best_zone_for_prop(p_info, scene_zone_specs, primary_zone)
                    p_info["placement"] = f"surface({{{target_z}}})"
            merged_props.setdefault(safe_pid, p_info)
            if safe_pid in persist_prop_set:
                merged_props[safe_pid]["series_persists"] = True
            prop_to_set.setdefault(safe_pid, set_const)
        _enforce_single_held_prop_per_actor(merged_props, list(merged_zones.values()), primary_zone)

        if set_const not in merged_sets:
            merged_sets[set_const] = {
                "slug": _normalized_slug(scene.slugline, raw_loc),
                "set_id": set_id,
                "desc": set_desc,
                "zone_ids": [z["id"] for z in scene_zone_specs],
                "loc_rec": loc_rec,
            }
        else:
            existing_z = merged_sets[set_const]["zone_ids"]
            for z in scene_zone_specs:
                if z["id"] not in existing_z:
                    existing_z.append(z["id"])

        scene_lines: list[str] = [f"#{set_const}", ""]
        beats_by_el: dict[int, list[dict[str, Any]]] = {}
        used_beats: list[dict[str, Any]] = []
        visit_idx = set_visit_counts.get(set_const, 0)
        set_visit_counts[set_const] = visit_idx + 1
        first_el_by_cue_ep = _compute_actor_first_appearance_el(scene, on_cam_cues, char_map, world_state)
        carry_state_ep: dict[str, tuple[str, str]] = {}
        indexed_ep_beats = sorted(
            [
                (
                    min(max(0, int(b.get("start_element_index") or 0)), max(0, len(scene.elements) - 1)),
                    b_idx,
                    b,
                )
                for b_idx, b in enumerate(enrich_beats, start=1)
                if isinstance(b, dict)
            ],
            key=lambda item: (item[0], item[1]),
        )
        for pos_b, (start_el, b_idx, b) in enumerate(indexed_ep_beats):
            end_el = next(
                (s_next for s_next, _, _ in indexed_ep_beats[pos_b + 1 :] if s_next > start_el),
                len(scene.elements),
            )
            raw_bid = str(b.get("beat_id") or f"beat_{b_idx}")
            if raw_bid.lower().startswith(f"ep{episode_num:02d}_ch{ch_pos:02d}_"):
                bid = _clean_zone_id(raw_bid, fallback=f"ep{episode_num:02d}_ch{ch_pos:02d}_beat_{b_idx}")
            else:
                bid = _clean_zone_id(
                    f"ep{episode_num:02d}_ch{ch_pos:02d}_{raw_bid}",
                    fallback=f"ep{episode_num:02d}_ch{ch_pos:02d}_beat_{b_idx}",
                )
            blk_cues: list[str] = []
            raw_axis = str(b.get("axis") or "").strip()
            if "<->" in raw_axis:
                ax_parts = [p.strip().lstrip("@") for p in raw_axis.split("<->", 1)]
                for ax_p in ax_parts:
                    ax_cue = _resolve_cue_for_actor(ax_p, merged_chars, world_state, resolved_char_to_cue)
                    if ax_cue and ax_cue in on_cam_set and ax_cue not in blk_cues:
                        blk_cues.append(ax_cue)
            explicit_cues: list[str] = []
            for blk in b.get("blocking") or []:
                if not isinstance(blk, dict):
                    continue
                raw_c = str(blk.get("character") or "").lstrip("@").strip()
                cue = _resolve_cue_for_actor(raw_c, merged_chars, world_state, resolved_char_to_cue)
                if not cue or cue in voice_only_cues or cue in scene_offscreen_cues:
                    continue
                raw_z = _clean_zone_id(str(blk.get("zone") or primary_zone), fallback=primary_zone)
                z_id = zone_remap.get(raw_z, raw_z)
                if z_id not in valid_zone_ids:
                    z_id = primary_zone
                carry_state_ep[cue] = (z_id, _normalize_posture(blk.get("posture")))
                if cue not in explicit_cues:
                    explicit_cues.append(cue)
                if cue not in blk_cues:
                    blk_cues.append(cue)
            used_now = {z for z, _ in carry_state_ep.values()}
            for idx_c, cue in enumerate(on_cam_cues):
                if cue in carry_state_ep:
                    continue
                if first_el_by_cue_ep.get(cue, 0) < max(end_el, start_el + 1):
                    pref_idx = (visit_idx + idx_c) % len(scene_zone_specs)
                    cand_spec = scene_zone_specs[pref_idx]
                    if cand_spec["id"] in used_now:
                        free = next((zs for zs in scene_zone_specs if zs["id"] not in used_now), cand_spec)
                        cand_spec = free
                    carry_state_ep[cue] = (cand_spec["id"], cand_spec["posture"])
                    used_now.add(cand_spec["id"])
            carry_state_ep = _decollide_beat_blocking(
                carry_state_ep,
                scene_zone_specs,
                priority_order=explicit_cues + [c for c in on_cam_cues if c in carry_state_ep and c not in explicit_cues],
                seed_offset=visit_idx,
            )
            blk_lines = [
                f"    @{cue}: {{{carry_state_ep[cue][0]}}} {carry_state_ep[cue][1]}"
                for cue in on_cam_cues
                if cue in carry_state_ep
            ]
            active_axis_cues = [c for c in blk_cues if c in carry_state_ep]
            for c in on_cam_cues:
                if len(active_axis_cues) >= 2:
                    break
                if c in carry_state_ep and c not in active_axis_cues:
                    active_axis_cues.append(c)
            beats_by_el.setdefault(start_el, []).append(
                {"beat_id": bid, "blocking": blk_lines, "cues": active_axis_cues}
            )
            used_beats.append(b)

        # Fallback or upgrade: if enrich_beats was omitted or collapsed to 1 beat on a multi-element chapter, synthesize kinetic beats
        if not used_beats or (len(used_beats) == 1 and len(scene.elements) >= 6 and scene_enrichments is None):
            beats_by_el.clear()
            synth_ep_beats = _synthesize_kinetic_beats_for_scene(
                scene,
                on_cam_cues,
                char_map,
                scene_zone_specs,
                beat_prefix=f"ep{episode_num:02d}_ch{ch_pos:02d}",
                seed_offset=(max(1, episode_num) - 1) + visit_idx,
                world_state=world_state,
            )
            for sb in synth_ep_beats:
                beats_by_el.setdefault(int(sb["start_element_index"]), []).append(sb)

        prop_anchor_emitted_ep = False
        action_char_map = {sp: cid for sp, cid in char_map.items() if cid not in voice_only_cues and cid not in scene_offscreen_cues}
        for el_idx, el in enumerate(scene.elements):
            for beat in beats_by_el.get(el_idx, []):
                beat_cues = beat.get("cues") or []
                axis_suffix = (
                    f" | axis: {beat_cues[0]}<->{beat_cues[1]} | a_side: south"
                    if len(beat_cues) >= 2
                    else ""
                )
                scene_lines.append(f">> {beat['beat_id']}{axis_suffix}")
                if beat["blocking"]:
                    scene_lines.append("  blocking:")
                    scene_lines.extend(beat["blocking"])
                if not prop_anchor_emitted_ep and scene_prop_decls:
                    prop_anchor_emitted_ep = True
                    first_prop, first_info = next(iter(scene_prop_decls.items()))
                    m_pz = re.search(r"surface\(\{([a-z][a-z0-9_]*)\}\)", first_info.get("placement", ""))
                    if m_pz:
                        scene_lines.append(f"A ${first_prop} rests at {{{m_pz.group(1)}}}.")
                    else:
                        scene_lines.append(f"A ${first_prop} rests within reach.")
                scene_lines.append("")
            if isinstance(el, ActionBlock):
                scene_lines.append(_sanitize_prose_for_nss(el.text, action_char_map, prop_name_map, escape_cue_lines=True))
                scene_lines.append("")
            elif isinstance(el, DialogueBlock):
                cid = char_map.get(el.character, _to_upper_id(el.character))
                ext = el.extension
                if not ext and cid in voice_only_cues:
                    pres = merged_chars.get(cid, {}).get("presence", "voice_only")
                    ext = "V.O." if pres == "voiceover" else "O.S."
                cue = f"{cid} ({ext})" if ext else cid
                scene_lines.append(cue)
                for dl in el.lines:
                    scene_lines.append(_sanitize_prose_for_nss(dl.text, {}))
                scene_lines.append("")

        body_sections.append("\n".join(scene_lines).rstrip())

    body_text = "\n\n".join(body_sections)
    referenced_props = set(re.findall(r"\$([A-Z][A-Z0-9_]*)", body_text))
    merged_props = {pid: info for pid, info in merged_props.items() if pid in referenced_props}

    body_zones = set(re.findall(r"\{([a-z][a-z0-9_]*)\}", body_text))
    for pid, p_info in merged_props.items():
        m_pz = re.search(r"surface\(\{([a-z][a-z0-9_]*)\}\)", p_info.get("placement", ""))
        if m_pz and m_pz.group(1) not in body_zones:
            set_c = prop_to_set.get(pid, "")
            cand_zones = [
                z_id for z_id in (merged_sets.get(set_c, {}).get("zone_ids") or [])
                if z_id in body_zones
            ]
            if not cand_zones:
                cand_zones = sorted(body_zones)
            if cand_zones:
                p_info["placement"] = f"surface({{{cand_zones[0]}}})"

    referenced_zones = set(body_zones)
    for p_info in merged_props.values():
        referenced_zones.update(re.findall(r"\{([a-z][a-z0-9_]*)\}", p_info.get("placement", "")))
    zone_specs = [z for zid, z in merged_zones.items() if zid in referenced_zones] or [next(iter(merged_zones.values()))]
    active_zone_ids = {z["id"] for z in zone_specs}

    for cid, fields in merged_chars.items():
        if (
            cid in episode_offscreen_only_cues
            and cid not in episode_on_cam_cues
            and fields.get("presence") not in {"voice_only", "voiceover"}
        ):
            fields["presence"] = "voice_only"
            if fields.get("dna", "").endswith(
                "grounded thriller character in neutral wardrobe and expression"
            ):
                fields.pop("dna", None)
            fields.pop("wardrobe_default", None)

    lines: list[str] = [
        f"Title: {ep_title_str}",
        f"Author: {author}",
        f"Draft date: {draft_date}",
        "Format: NoosphereScreenplay v0.2",
        "",
        "/*== CAST ==",
    ]
    for cid, fields in merged_chars.items():
        lines.append(f"@{cid}")
        for k, v in fields.items():
            lines.append(f"  {k}: {v}")
        if effective_series_id and "scope" not in fields:
            scope_val = "series" if (not recurring_cast_set or cid in recurring_cast_set) else "episode"
            lines.append(f"  scope: {scope_val}")
        lines.append("")

    if merged_props:
        lines.append("== PROPS ==")
        for pid, p_info in merged_props.items():
            lines.append(f"${pid}: {p_info['prompt']}")
            if p_info.get("placement"):
                lines.append(f"  placement: {p_info['placement']}")
            if p_info.get("series_persists") or pid in persist_prop_set:
                lines.append("  series_persists: true")
        lines.append("")

    lines.append("== ZONES ==")
    for z in zone_specs:
        lines.append(f"{{{z['id']}}}")
        lines.append(f"  posture: {z['posture']}")
        lines.append(f"  furniture: {z['furniture']}")
        if z.get("facing"):
            lines.append(f"  facing: {z['facing']}")
        if z.get("wall"):
            lines.append(f"  wall: {z['wall']}")
        lines.append("")

    lines.append("== SETS ==")
    for set_const, s_info in merged_sets.items():
        set_zones = [zid for zid in s_info["zone_ids"] if zid in active_zone_ids] or [zone_specs[0]["id"]]
        lines.append(f"#{set_const}")
        lines.append(f"  slug: {s_info['slug']}")
        lines.append(f"  set_id: {s_info['set_id']}")
        lines.append(f"  desc: {s_info['desc']}")
        lines.append("  zones: " + ", ".join(f"{{{zid}}}" for zid in set_zones))
        loc_rec = s_info.get("loc_rec")
        if loc_rec and loc_rec.nss_size_m and len(loc_rec.nss_size_m) == 3:
            lines.append(f"  size_m: [{loc_rec.nss_size_m[0]}, {loc_rec.nss_size_m[1]}, {loc_rec.nss_size_m[2]}]")
        if loc_rec and loc_rec.nss_walls:
            if all(k in loc_rec.nss_walls for k in ("north", "south", "east", "west")):
                lines.append("  walls:")
                for side in ("north", "south", "east", "west"):
                    lines.append(f"    {side}: {loc_rec.nss_walls[side]}")
        if loc_rec and loc_rec.nss_lighting_preset:
            lines.append(f"  lighting_preset: {loc_rec.nss_lighting_preset}")
        if loc_rec and loc_rec.nss_cinematic_trope:
            lines.append(f"  cinematic_trope: {loc_rec.nss_cinematic_trope}")
        lines.append("")

    if effective_series_id:
        ep_recurring_cast = [
            cid for cid in merged_chars
            if not recurring_cast_set or cid in recurring_cast_set
        ]
        ep_persisting_props = [
            pid for pid, p_info in merged_props.items()
            if p_info.get("series_persists") or pid in persist_prop_set
        ]
        lines.append("== SERIES ==")
        lines.append(f"  series_id: {effective_series_id}")
        lines.append(f"  episode: {episode_num}")
        if ep_recurring_cast:
            lines.append("  recurring_cast: [" + ", ".join(f"@{c}" for c in ep_recurring_cast) + "]")
        if ep_persisting_props:
            lines.append("  series_persists: [" + ", ".join(f"${p}" for p in ep_persisting_props) + "]")
        lines.append("")

    lines.append("==*/")
    lines.append("")
    lines.append(body_text)
    return "\n".join(lines).rstrip() + "\n"


def build_season_manifest(
    doc: FountainDocument,
    world_state: WorldState,
    *,
    beat_cards: list[Any] | None = None,
    sequences: list[dict[str, Any]] | None = None,
    pagination: Any | None = None,
    catalog_path: str | Path | None = None,
) -> dict[str, Any]:
    """Build a structured Season -> Episode -> Chapter distribution & aspect-reuse manifest."""
    from ..fountain.paginator import paginate_document
    from ..verify.physics_linter import resolve_follows_ppm

    pag = pagination or paginate_document(doc)
    ppm = resolve_follows_ppm(world_state.charter.genre)
    stats_by_scene = {s.scene_id: s for s in pag.scene_stats}
    stats_list = list(pag.scene_stats)

    catalog: dict[str, Any] = {}
    if catalog_path is not None and Path(catalog_path).exists():
        catalog = json.loads(Path(catalog_path).read_text(encoding="utf-8"))

    seq_by_ep = {int(s.get("episode_num") or s.get("sequence_num") or 0): s for s in (sequences or []) if isinstance(s, dict)}
    card_by_sid = {getattr(c, "scene_id", ""): c for c in (beat_cards or [])}

    on_camera_chars: list[str] = []
    voice_only_chars: list[str] = []
    for cid, rec in sorted(world_state.entities.characters.items()):
        if rec.presence in {"voice_only", "voiceover"}:
            voice_only_chars.append(cid)
        else:
            on_camera_chars.append(cid)

    standing_sets_summary: list[dict[str, Any]] = []
    for lid, loc in sorted(world_state.entities.locations.items()):
        cat_hit = match_standing_set(loc.canonical_name, catalog) if catalog else None
        standing_sets_summary.append(
            {
                "loc_id": lid,
                "canonical_name": loc.canonical_name,
                "set_id": loc.nss_set_id or (cat_hit["set_id"] if cat_hit else _to_snake_id(loc.canonical_name)),
                "in_catalog": bool(cat_hit or (loc.nss_set_id and loc.nss_set_id in (catalog.get("sets") or {}))),
            }
        )

    total_dialogue_blocks = 0
    off_screen_dialogue_blocks = 0

    ch_per_ep = max(1, int(world_state.charter.chapters_per_episode or 5))
    ep_buckets: dict[int, list[tuple[int, SceneNode, Any | None]]] = {}
    for pos, (ep_num, _ch_key, scene, card) in enumerate(
        map_scenes_to_episodes(doc, beat_cards=beat_cards, chapters_per_episode=ch_per_ep)
    ):
        ep_buckets.setdefault(ep_num, []).append((pos, scene, card))

    episodes_out: list[dict[str, Any]] = []
    total_chapters = 0
    center_crop_safe_count = 0

    for ep_num in sorted(ep_buckets.keys()):
        items = ep_buckets[ep_num]
        ep_pages = 0.0
        ep_set_ids: list[str] = []
        ep_scene_ids: list[str] = []
        chapters_out: list[dict[str, Any]] = []

        for ch_idx, (pos, scene, card) in enumerate(items, start=1):
            total_chapters += 1
            st = stats_by_scene.get(scene.scene_id) or (stats_list[pos] if pos < len(stats_list) else None)
            pg_weight = float(st.page_weight) if st is not None else 0.25
            ep_pages += pg_weight

            if card is None:
                card = card_by_sid.get(scene.scene_id)
                if card is None and beat_cards and pos < len(beat_cards):
                    card = beat_cards[pos]

            raw_loc = scene.slugline.location if scene.slugline else "LOCATION"
            resolved_lid = world_state.entities.resolve_location(raw_loc)
            loc_rec = world_state.entities.locations.get(resolved_lid) if resolved_lid else None
            cat_hit = match_standing_set(loc_rec.canonical_name if loc_rec else raw_loc, catalog) if catalog else None
            set_id = (
                (loc_rec.nss_set_id if loc_rec and loc_rec.nss_set_id else "")
                or (cat_hit["set_id"] if cat_hit else "")
                or _to_snake_id(raw_loc)
            )
            if set_id not in ep_set_ids:
                ep_set_ids.append(set_id)

            ch_on_cam: list[str] = []
            ch_vo: list[str] = []
            for el in scene.elements:
                if isinstance(el, DialogueBlock):
                    total_dialogue_blocks += 1
                    resolved_cid = world_state.entities.resolve_alias(el.character)
                    rec = world_state.entities.characters.get(resolved_cid)
                    is_vo = bool(rec and rec.presence in {"voice_only", "voiceover"}) or bool(
                        el.extension and re.search(r"(?:O\.?S\.?|V\.?O\.?|PHONE|INTERCOM|RADIO)", el.extension, re.I)
                    )
                    label = resolved_cid if rec else el.character
                    if is_vo:
                        off_screen_dialogue_blocks += 1
                        if label not in ch_vo:
                            ch_vo.append(label)
                    else:
                        if label not in ch_on_cam:
                            ch_on_cam.append(label)

            hero_prop = getattr(card, "hero_prop_focus", "") if card is not None else ""
            reversal = getattr(card, "epistemic_reversal", "") if card is not None else ""
            crop_safe = len(ch_on_cam) <= 1 or (len(ch_on_cam) <= 2 and bool(hero_prop))
            strategy = "center_crop_safe" if crop_safe else "micro_drama_rerender_candidate"
            if crop_safe:
                center_crop_safe_count += 1

            ep_scene_ids.append(scene.scene_id)
            chapters_out.append(
                {
                    "chapter_num": int(getattr(card, "chapter_num", None) or ch_idx),
                    "scene_id": scene.scene_id,
                    "scene_index": scene.scene_index,
                    "slugline": scene.slugline.raw if scene.slugline else "",
                    "set_id": set_id,
                    "pages": round(pg_weight, 2),
                    "estimated_runtime_min": round(pg_weight / ppm, 2),
                    "epistemic_reversal": reversal,
                    "hero_prop_focus": hero_prop,
                    "on_camera_chars": ch_on_cam,
                    "voice_only_chars": ch_vo,
                    "aspect_9_16_strategy": strategy,
                }
            )

        ep_runtime = ep_pages / ppm if ppm > 0 else ep_pages
        seq_meta = seq_by_ep.get(ep_num) or {}
        episodes_out.append(
            {
                "episode_num": ep_num,
                "title": str(seq_meta.get("title") or f"Episode {ep_num}"),
                "cliffhanger_hook": str(seq_meta.get("cliffhanger_hook") or ""),
                "scene_ids": ep_scene_ids,
                "pages": round(ep_pages, 2),
                "empirical_runtime_min": round(ep_runtime, 2),
                "clears_youtube_midroll_8min": ep_runtime >= 8.0,
                "standing_set_ids": ep_set_ids,
                "chapters": chapters_out,
            }
        )

    off_screen_pct = (
        round(100.0 * off_screen_dialogue_blocks / max(1, total_dialogue_blocks), 1)
        if total_dialogue_blocks
        else 0.0
    )
    return {
        "format_type": world_state.charter.format_type,
        "title": doc.title_page.get_first("Title", "UNTITLED SERIES"),
        "genre": world_state.charter.genre,
        "tier": world_state.charter.tier,
        "total_pages": pag.total_pages,
        "empirical_runtime_min": round(pag.total_pages / ppm, 1) if pag.total_pages else 0.0,
        "episode_count": len(episodes_out),
        "chapter_count": total_chapters,
        "asset_summary": {
            "standing_sets": standing_sets_summary,
            "on_camera_characters": on_camera_chars,
            "voice_only_characters": voice_only_chars,
            "off_screen_dialogue_share_pct": off_screen_pct,
            "center_crop_safe_chapters": center_crop_safe_count,
            "rerender_candidate_chapters": max(0, total_chapters - center_crop_safe_count),
        },
        "episodes": episodes_out,
    }


def _resolve_cue_for_actor(
    raw_actor: str,
    char_decls: dict[str, dict[str, str]],
    world_state: WorldState | None,
    resolved_char_to_cue: dict[str, str],
) -> str | None:
    if not raw_actor:
        return None
    up = _to_upper_id(raw_actor)
    if up in char_decls:
        return up
    if world_state:
        resolved = world_state.entities.resolve_alias(raw_actor)
        if resolved in resolved_char_to_cue:
            return resolved_char_to_cue[resolved]
    bare = re.sub(r"^CHAR_", "", up)
    if bare in char_decls:
        return bare
    return None


def _validate_prop_placement(
    raw_placement: str,
    *,
    valid_zone_ids: set[str],
    valid_chars: set[str],
    default_zone: str,
) -> str:
    txt = raw_placement.strip()
    if not txt:
        return f"surface({{{default_zone}}})"
    m_held = re.match(r"^held\(\s*@?([A-Za-z0-9_]+)\s*\)$", txt, re.IGNORECASE)
    if m_held:
        c = _to_upper_id(m_held.group(1))
        if c in valid_chars:
            return f"held(@{c})"
        return f"surface({{{default_zone}}})"
    m_surf = re.match(r"^(surface|floor|wall)\(\s*\{?([a-zA-Z0-9_]+)\}?(?:\s*,\s*([^)]+))?\)$", txt, re.IGNORECASE)
    if m_surf:
        kind = m_surf.group(1).lower()
        zid = _clean_zone_id(m_surf.group(2), fallback=default_zone)
        if zid not in valid_zone_ids:
            zid = default_zone
        extra = m_surf.group(3).strip() if m_surf.group(3) else ""
        if extra and kind in {"surface", "wall"}:
            return f"{kind}({{{zid}}}, {_to_snake_id(extra)})"
        return f"{kind}({{{zid}}})"
    return f"surface({{{default_zone}}})"


def _load_baseline_overlord_spec(set_id: str, catalog_path: str | Path | None = None) -> dict[str, Any]:
    """Load baseline blender/sets/generator/specs/<set_id>_spec.json if available."""
    candidates: list[Path] = []
    if catalog_path is not None:
        candidates.append(Path(catalog_path).resolve().parent / "sets" / "generator" / "specs" / f"{set_id}_spec.json")
    candidates.append(Path(__file__).resolve().parents[3] / "blender" / "sets" / "generator" / "specs" / f"{set_id}_spec.json")
    for p in candidates:
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except (OSError, json.JSONDecodeError):
                pass
    return {}


def export_overlord_set_specs(
    world_state: WorldState,
    doc: FountainDocument | None = None,
    catalog_path: str | Path | None = None,
    *,
    planned_loc_ids: set[str] | None = None,
    upgrade_below_tier: str = "early_overlord",
) -> list[dict[str, Any]]:
    """Emit Project Overlord set_spec.json payloads for missing or below-tier 3D sets."""
    from ..verify.line_producer import normalize_location_key

    if upgrade_below_tier not in VALID_UPGRADE_TIERS:
        raise ValueError(f"Unknown upgrade_below_tier '{upgrade_below_tier}'; expected one of {VALID_UPGRADE_TIERS}")

    catalog: dict[str, Any] = {}
    if catalog_path is not None and Path(catalog_path).exists():
        catalog = json.loads(Path(catalog_path).read_text(encoding="utf-8"))
    cat_sets = catalog.get("sets") or {}

    canonical_locs, id_remap = consolidate_world_locations(
        world_state, planned_loc_ids=planned_loc_ids, mutate=False
    )
    consolidated_props, prop_remap = consolidate_world_props(world_state, id_remap=id_remap, mutate=False)
    loc_prop_prompts = _collect_location_prop_prompts(world_state, prop_remap, id_remap)
    anchor_ids = set(canonical_locs.keys())

    used_canonical_lids: set[str] | None = None
    if doc is not None and planned_loc_ids and doc.scenes:
        loc_key_to_canonical = {
            normalize_location_key(loc.canonical_name): lid
            for lid, loc in canonical_locs.items()
            if loc.canonical_name
        }
        resolved_used: set[str] = set()
        for sc in doc.scenes:
            if not sc.slugline or not sc.slugline.location:
                continue
            raw_loc = sc.slugline.location.strip()
            hit = world_state.entities.resolve_location(raw_loc, canonical_ids=anchor_ids)
            if not hit:
                any_hit = world_state.entities.resolve_location(raw_loc)
                if any_hit:
                    hit = id_remap.get(any_hit, any_hit)
            if not hit:
                hit = loc_key_to_canonical.get(normalize_location_key(raw_loc))
            if hit in anchor_ids:
                resolved_used.add(hit)
        used_canonical_lids = resolved_used

    specs: list[dict[str, Any]] = []
    seen_set_ids: set[str] = set()

    for lid, loc in canonical_locs.items():
        if (
            used_canonical_lids is not None
            and planned_loc_ids
            and lid not in planned_loc_ids
            and lid not in used_canonical_lids
        ):
            continue
        matched_entry: dict[str, Any] | None = None
        if loc.nss_set_id and loc.nss_set_id in cat_sets:
            matched_entry = cat_sets[loc.nss_set_id]
        else:
            matched_entry = match_standing_set(loc.canonical_name, catalog)

        upgrade_tier: str | None = None
        if matched_entry is not None:
            cur_tier = get_set_readiness_tier(matched_entry)
            if not tier_needs_upgrade(cur_tier, upgrade_below_tier):
                continue
            upgrade_tier = cur_tier

        matched_sid = str(matched_entry.get("set_id") or "") if matched_entry else ""
        set_id = matched_sid or loc.nss_set_id or _to_snake_id(loc.canonical_name)
        if set_id in seen_set_ids:
            continue
        seen_set_ids.add(set_id)

        baseline = _load_baseline_overlord_spec(set_id, catalog_path) if matched_entry is not None else {}
        matching_lids = {lid} | {old_id for old_id, mapped in id_remap.items() if mapped == lid}
        zones_list = [_clean_zone_id(z) for z in (loc.nss_zones or ["main_zone"])]
        if not zones_list:
            zones_list = ["main_zone"]
        formatted_zones = _format_zone_dicts(zones_list)
        default_zone_id = formatted_zones[0]["id"]
        hero_props = []
        other_loc_nouns = _foreign_location_nouns(world_state, lid, id_remap)
        for pid, p in consolidated_props.items():
            mapped_prop_loc = id_remap.get(p.location_id, p.location_id)
            if mapped_prop_loc in matching_lids or (p.nss_hero and not mapped_prop_loc):
                raw_prompt = loc_prop_prompts.get((pid, lid)) or p.nss_prompt or p.name
                prompt = _sanitize_prop_prompt(raw_prompt, other_loc_nouns=other_loc_nouns) or raw_prompt
                prop_zone = _select_best_zone_for_prop({"name": p.name, "prompt": prompt}, formatted_zones, default_zone_id)
                owner_cid = world_state.entities.resolve_alias(p.owner_char_id) if p.owner_char_id else ""
                owner_rec = world_state.entities.characters.get(owner_cid) if owner_cid else None
                if (
                    owner_cid
                    and owner_rec is not None
                    and owner_rec.presence not in {"voice_only", "voiceover"}
                    and _should_place_held(prompt, p.name)
                ):
                    placement: dict[str, str] = {"type": "held", "character": _to_upper_id(owner_cid)}
                else:
                    placement = {"type": "surface", "zone": prop_zone}
                hero_props.append(
                    {
                        "id": pid,
                        "prop_id": pid,
                        "name": p.name,
                        "prompt": prompt,
                        "role": p.nss_role or ("solving_clue" if p.is_chekhov else "hero"),
                        "placement": placement,
                    }
                )
        base_walls = (
            baseline.get("walls")
            or (matched_entry.get("wall_features") if isinstance(matched_entry, dict) else None)
            or dict(_DEFAULT_WALLS)
        )
        base_dims = (
            loc.nss_size_m
            or baseline.get("dimensions_m")
            or (matched_entry.get("dimensions_m") if isinstance(matched_entry, dict) else None)
            or [8.0, 6.0, 3.0]
        )
        base_archs = (
            loc.nss_compatible_archetypes
            or baseline.get("compatible_archetypes")
            or (matched_entry.get("compatible_archetypes") if isinstance(matched_entry, dict) else None)
            or ["interior_standing_2p"]
        )
        spec_payload: dict[str, Any] = {
            "set_id": set_id,
            "loc_id": lid,
            "slug": f"{loc.int_ext or 'INT.'} {loc.canonical_name} - DAY",
            "description": (
                loc.description
                or baseline.get("description")
                or (matched_entry.get("description") if isinstance(matched_entry, dict) else "")
                or f"Feature set for {loc.canonical_name}"
            ),
            "dimensions_m": base_dims,
            "walls": loc.nss_walls or base_walls,
            "zones": formatted_zones,
            "action_zones": zones_list,
            "lighting_preset": loc.nss_lighting_preset or baseline.get("lighting_preset") or "cinematic_natural_day",
            "cinematic_trope": loc.nss_cinematic_trope or baseline.get("cinematic_trope") or "grounded_feature_realism",
            "dressing_kits": loc.nss_dressing_kits or baseline.get("dressing_kits") or [],
            "compatible_archetypes": base_archs,
            "hero_props": hero_props,
        }
        if upgrade_tier is not None:
            spec_payload["upgrade_existing_set"] = True
            spec_payload["previous_tier"] = upgrade_tier
        specs.append(spec_payload)

    if doc is not None and not canonical_locs:
        # Collect catalog-matched canonical location keys only for raw scripts without a WorldState
        seen_doc_loc_keys: set[str] = {normalize_location_key(loc.canonical_name) for loc in canonical_locs.values()}
        for scene in doc.scenes:
            if not scene.slugline or not scene.slugline.location:
                continue
            raw_loc = scene.slugline.location.strip()
            loc_key = normalize_location_key(raw_loc)
            if loc_key in seen_doc_loc_keys:
                continue
            if anchor_ids and (
                world_state.entities.resolve_location(raw_loc, canonical_ids=anchor_ids) is not None
                or world_state.entities.resolve_location(raw_loc) is not None
            ):
                continue
            seen_doc_loc_keys.add(loc_key)
            matched_doc = match_standing_set(loc_key, catalog)
            doc_upgrade_tier: str | None = None
            if matched_doc is not None:
                cur_tier = get_set_readiness_tier(matched_doc)
                if not tier_needs_upgrade(cur_tier, upgrade_below_tier):
                    continue
                doc_upgrade_tier = cur_tier
            set_id = (str(matched_doc.get("set_id") or "") if matched_doc else "") or _to_snake_id(loc_key)
            if set_id in seen_set_ids:
                continue
            seen_set_ids.add(set_id)
            baseline = _load_baseline_overlord_spec(set_id, catalog_path) if matched_doc is not None else {}
            doc_spec: dict[str, Any] = {
                "set_id": set_id,
                "loc_id": _to_upper_id(loc_key, fallback="LOC"),
                "slug": _normalized_slug(scene.slugline, loc_key),
                "description": (
                    baseline.get("description")
                    or (matched_doc.get("description") if isinstance(matched_doc, dict) else "")
                    or f"Auto-extracted Overlord set specification for {loc_key}."
                ),
                "dimensions_m": (
                    baseline.get("dimensions_m")
                    or (matched_doc.get("dimensions_m") if isinstance(matched_doc, dict) else None)
                    or [8.0, 6.0, 3.0]
                ),
                "walls": (
                    baseline.get("walls")
                    or (matched_doc.get("wall_features") if isinstance(matched_doc, dict) else None)
                    or dict(_DEFAULT_WALLS)
                ),
                "zones": _format_zone_dicts(["main_zone"]),
                "action_zones": ["main_zone"],
                "lighting_preset": baseline.get("lighting_preset") or "cinematic_natural_day",
                "cinematic_trope": baseline.get("cinematic_trope") or "grounded_feature_realism",
                "dressing_kits": baseline.get("dressing_kits") or [],
                "compatible_archetypes": (
                    baseline.get("compatible_archetypes")
                    or (matched_doc.get("compatible_archetypes") if isinstance(matched_doc, dict) else None)
                    or ["interior_standing_2p"]
                ),
                "hero_props": [],
            }
            if doc_upgrade_tier is not None:
                doc_spec["upgrade_existing_set"] = True
                doc_spec["previous_tier"] = doc_upgrade_tier
            specs.append(doc_spec)

    return specs


def enrich_world_state_for_nss(
    world_state: WorldState,
    doc: FountainDocument,
    router: "ModelRouter",
    *,
    plan_dir: Path | None = None,
    project_dir: Path | None = None,
    planned_loc_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Consolidate locations and backfill missing NSS visual/spatial metadata via LLM.

    Never overwrites existing non-empty user/architect fields.
    """
    from ..runtime.router import ModelTier, PromptPacket

    if planned_loc_ids is None and plan_dir and (plan_dir / "02_world_rules.json").exists():
        wr = json.loads((plan_dir / "02_world_rules.json").read_text(encoding="utf-8"))
        planned_loc_ids = {str(l["loc_id"]) for l in wr.get("locations") or [] if isinstance(l, dict) and l.get("loc_id")}

    consolidate_world_locations(world_state, planned_loc_ids=planned_loc_ids, mutate=True)
    consolidate_world_props(world_state, mutate=True)

    # Always populate default character aliases deterministically
    for cid, ch in world_state.entities.characters.items():
        derived = _derive_default_char_aliases(cid, ch.name)
        seen_a = {a.lower() for a in ch.aliases}
        for a in derived:
            if a.lower() not in seen_a:
                ch.aliases.append(a)
                seen_a.add(a.lower())

    missing_chars = {
        cid: ch
        for cid, ch in world_state.entities.characters.items()
        if (
            not ch.voice_profile.strip()
            or (ch.presence not in {"voice_only", "voiceover"} and (not ch.nss_dna.strip() or not ch.wardrobe_default.strip()))
        )
    }
    missing_locs = {
        lid: loc
        for lid, loc in world_state.entities.locations.items()
        if not loc.nss_zones or not loc.nss_size_m or not loc.nss_walls
    }

    updated_chars = 0
    updated_locs = 0
    if missing_chars or missing_locs:
        # Gather concise scene/dossier snippets
        char_summaries = {}
        for cid, ch in missing_chars.items():
            persona = world_state.personas.get(cid)
            char_summaries[cid] = {
                "name": ch.name,
                "status": ch.status,
                "existing_age": ch.age,
                "voice_rhythm": persona.syntactic_rhythm if persona else "",
            }
        # Map canonical locations to up to 2 sample sluglines/actions
        loc_samples: dict[str, str] = {}
        anchor_ids = set(world_state.entities.locations.keys())
        for scene in doc.scenes:
            if not scene.slugline:
                continue
            lid = world_state.entities.resolve_location(scene.slugline.location, canonical_ids=anchor_ids)
            if lid and lid in missing_locs and lid not in loc_samples:
                loc_samples[lid] = _scene_text_blob(scene)[:300]

        loc_summaries = {
            lid: {
                "canonical_name": loc.canonical_name,
                "int_ext": loc.int_ext,
                "description": loc.description,
                "sample_scene_excerpt": loc_samples.get(lid, ""),
            }
            for lid, loc in missing_locs.items()
        }

        resp = router.call(
            PromptPacket(
                stable_prefix=(
                    "SYSTEM: Enrich missing visual casting & 3D standing-set metadata for NSS v0.2 and Project Overlord.\n"
                    "- For each character, produce: age, sex, nss_dna (age, build, hair, signature wardrobe, calm neutral expression, no transient emotions), wardrobe_default, voice_profile.\n"
                    "- For each location, produce: nss_size_m ([width_m, depth_m, height_m]), nss_walls ({north, south, east, west}), nss_zones (2-5 lower_snake_case zones), nss_lighting_preset (prefer one of: luxury_warm_night, moody_desk_lamp, elevator_brass_dim, intimate_dining_booth, domestic_warm, noir_diner, hospital_clinical, courtroom_institutional, warehouse_industrial, fbi_listening_post, emergency_dispatch, interrogation_box, neutral_daylight), nss_cinematic_trope.\n"
                    "Return JSON: {\"characters\": {<id>: {...}}, \"locations\": {<id>: {...}}}."
                ),
                dynamic_suffix=(
                    f"Characters needing visual casting metadata:\n{json.dumps(char_summaries, indent=2)}\n\n"
                    f"Locations needing 3D set specifications:\n{json.dumps(loc_summaries, indent=2)}"
                ),
                purpose="enrich_world_nss",
                tier=ModelTier.WORKHORSE.value,
                response_json=True,
                temperature=0.2,
                max_output_tokens=6144,
                metadata={
                    "char_ids": list(missing_chars.keys()),
                    "loc_ids": list(missing_locs.keys()),
                },
            )
        )
        payload = dict(resp.raw_json or {})
        for cid, cpatch in (payload.get("characters") or {}).items():
            resolved_cid = world_state.entities.resolve_alias(cid)
            ch = world_state.entities.characters.get(resolved_cid)
            if not ch or not isinstance(cpatch, dict):
                continue
            for field_name in ("age", "sex", "nss_dna", "wardrobe_default", "voice_profile"):
                if not getattr(ch, field_name) and cpatch.get(field_name):
                    setattr(ch, field_name, str(cpatch[field_name]).strip())
            updated_chars += 1

        for lid, lpatch in (payload.get("locations") or {}).items():
            resolved_lid = world_state.entities.resolve_location(lid) or lid
            loc = world_state.entities.locations.get(resolved_lid)
            if not loc or not isinstance(lpatch, dict):
                continue
            if not loc.nss_size_m and isinstance(lpatch.get("nss_size_m"), list) and len(lpatch["nss_size_m"]) == 3:
                try:
                    vals = [float(x) for x in lpatch["nss_size_m"]]
                    if all(v > 0 for v in vals):
                        loc.nss_size_m = vals
                except (TypeError, ValueError):
                    pass
            if not loc.nss_walls and isinstance(lpatch.get("nss_walls"), dict):
                loc.nss_walls = {str(k).lower(): str(v).strip() for k, v in lpatch["nss_walls"].items() if str(v).strip()}
            if not loc.nss_zones and isinstance(lpatch.get("nss_zones"), list):
                z_clean = [_clean_zone_id(str(z)) for z in lpatch["nss_zones"] if str(z).strip()]
                if z_clean:
                    loc.nss_zones = z_clean
            if not loc.nss_lighting_preset and lpatch.get("nss_lighting_preset"):
                loc.nss_lighting_preset = str(lpatch["nss_lighting_preset"]).strip()
            if not loc.nss_cinematic_trope and lpatch.get("nss_cinematic_trope"):
                loc.nss_cinematic_trope = str(lpatch["nss_cinematic_trope"]).strip()
            updated_locs += 1

    if project_dir is not None:
        world_state.save(project_dir)

    return {
        "consolidated_locations": len(world_state.entities.locations),
        "enriched_characters": updated_chars,
        "enriched_locations": updated_locs,
    }


def enrich_scene_for_nss(
    scene: SceneNode,
    world_state: WorldState,
    router: "ModelRouter",
    *,
    catalog_path: str | Path | None = None,
) -> dict[str, Any]:
    """Extract per-scene NSS v0.2 zones, props with single-hand hygiene, and 3-5 beat kinetic blocking via LLM."""
    from ..runtime.router import ModelTier, PromptPacket

    speakers = list(scene.speaking_characters())
    seen_sp_upper = {s.strip().upper() for s in speakers}
    seen_sp_resolved = {world_state.entities.resolve_alias(s) for s in speakers}
    for inferred in _infer_silent_scene_actors(scene, world_state):
        inf_up = inferred.strip().upper()
        inf_res = world_state.entities.resolve_alias(inferred)
        if inf_up in seen_sp_upper or inf_res in seen_sp_resolved:
            continue
        speakers.append(inferred)
        seen_sp_upper.add(inf_up)
        seen_sp_resolved.add(inf_res)
    char_cues: list[str] = []
    voice_only_cues: list[str] = []
    for sp in speakers:
        cue = _to_upper_id(sp, fallback="CHAR")
        resolved = world_state.entities.resolve_alias(sp)
        rec = world_state.entities.characters.get(resolved)
        if rec is not None and rec.presence in {"voice_only", "voiceover"}:
            if cue not in voice_only_cues:
                voice_only_cues.append(cue)
        elif cue not in char_cues:
            char_cues.append(cue)
    if not char_cues:
        char_cues = ["ENSEMBLE_LEAD"]
    raw_loc = scene.slugline.location if scene.slugline else "SET"
    resolved_lid = world_state.entities.resolve_location(raw_loc)
    loc_rec = world_state.entities.locations.get(resolved_lid) if resolved_lid else None
    catalog: dict[str, Any] = {}
    if catalog_path is not None and Path(catalog_path).exists():
        catalog = json.loads(Path(catalog_path).read_text(encoding="utf-8"))
    is_locked_catalog = False
    if catalog:
        _, cat_entry, resolved_zones = _resolve_authoritative_set_and_zones(loc_rec, raw_loc, catalog)
        cat_zones = _catalog_usable_zones(cat_entry)
        cat_tier = get_set_readiness_tier(cat_entry) if cat_entry else "legacy_procedural"
        rec_zone_set = {_clean_zone_id(z, fallback="") for z in (loc_rec.nss_zones if loc_rec else []) if str(z).strip()}
        is_locked_catalog = _is_locked_catalog_set(loc_rec, cat_entry)
        if is_locked_catalog:
            cat_zone_set = set(cat_zones)
            valid_rec = [
                z for z in (_clean_zone_id(rz, fallback="") for rz in (loc_rec.nss_zones if loc_rec else []))
                if z in cat_zone_set
            ]
            existing_zones = list(dict.fromkeys([*valid_rec, *cat_zones]))
        elif (
            loc_rec
            and loc_rec.nss_set_id
            and cat_tier in {"modern", "early_overlord"}
            and cat_zones
            and not rec_zone_set.issubset(set(cat_zones))
        ):
            existing_zones = list(cat_zones)
        else:
            existing_zones = resolved_zones or ["main_zone"]
    else:
        existing_zones = list(loc_rec.nss_zones) if loc_rec and loc_rec.nss_zones else ["main_zone"]

    indexed_elements: list[str] = []
    for idx, el in enumerate(scene.elements):
        if isinstance(el, ActionBlock):
            indexed_elements.append(f"[{idx}] ACTION: {el.text}")
        elif isinstance(el, DialogueBlock):
            text_joined = " ".join(dl.text for dl in el.lines)
            indexed_elements.append(f"[{idx}] {el.character}: {text_joined}")

    min_beats = 3 if len(scene.elements) >= 6 else 1
    zone_rule = (
        "- `zones`: list of JSON objects `{\"id\": \"lower_snake_case\", \"posture\": \"standing|seated|leaning|lying|crouching\", \"furniture\": \"concrete physical furniture description\", \"facing\": \"north|south|east|west\", \"wall\": \"north|south|east|west\"}` — STRICT CATALOG ZONE RULE: you MUST ONLY use exact zone IDs from `Existing Set Zones`; do NOT invent new zone IDs.\n"
        if is_locked_catalog
        else "- `zones`: list of JSON objects `{\"id\": \"lower_snake_case\", \"posture\": \"standing|seated|leaning|lying|crouching\", \"furniture\": \"concrete physical furniture description\", \"facing\": \"north|south|east|west\", \"wall\": \"north|south|east|west\"}` (prefer reusing `Existing Set Zones`; omit `wall`/`facing` for center-room zones).\n"
    )
    resp = router.call(
        PromptPacket(
            stable_prefix=(
                "SYSTEM: Convert a Fountain screenplay scene into dynamic multi-beat NSS v0.2 kinetic staging metadata.\n"
                f"{zone_rule}"
                "- `props`: ONLY concrete physical props explicitly handled or visible in ACTION lines, with `{\"prop_id\": \"UPPER_SNAKE_CASE\", \"text_match\": \"exact short phrase in action text\", \"prompt\": \"visual prop description\", \"placement\": \"surface({zone})|held(@CHAR)\", \"role\": \"hero|solving_clue|atmosphere\"}`. SINGLE-HAND PROP HYGIENE: default desk/tabletop tools, documents, magnifying glasses, blotters, and trays to `surface({zone})`; assign `held(@CHAR)` to AT MOST ONE portable personal item per character.\n"
                f"- `beats`: REQUIRED {min_beats}-5 dramatic beats ordered strictly by ascending `start_element_index` (beat_1 MUST start at `start_element_index: 0`), each with `{{\"beat_id\": \"beat_1\", \"start_element_index\": 0, \"axis\": \"CHAR_A<->CHAR_B\", \"blocking\": [{{\"character\": \"CHAR_ID\", \"zone\": \"zone_id\", \"posture\": \"standing|seated|leaning|crouching\"}}]}}`.\n"
                "- KINETIC EXPOSITION & PROXIMITY RULES (LAW & ORDER / SPIELBERG STAGING):\n"
                "  1. NEVER freeze characters in one static beat across the whole scene: include 1-2 motivated zone or posture changes driven by entrances/exits, active workplace/service tasks ('Busy Witness' physical labor), flanking an interlocutor, or rising/crossing on the scene's leverage reversal.\n"
                "  2. CONVERSATIONAL PROXIMITY FOR OTS/DEPTH: Pair actively conversing or confronting characters into adjacent/conversational stations (e.g., one seated at table/desk while the partner stands flanking a nearby sideboard/hearth, rather than scattering all actors to isolated perimeter walls for the entire scene).\n"
                "  3. Include EVERY on-camera character present in the room in each beat's `blocking` list; NEVER include voice-only off-screen characters in `blocking` or `held(@CHAR)` placements.\n"
                "  4. NEVER assign two on-camera characters to the same zone in the same beat when distinct zones exist; omit characters from `blocking` on beats before they enter the room."
                "\nReturn JSON: {\"zones\": [...], \"props\": [...], \"beats\": [...]}."
            ),
            dynamic_suffix=(
                f"Slugline: {_normalized_slug(scene.slugline, raw_loc)}\n"
                f"On-Camera Cast Cues: {char_cues}\n"
                f"Voice-Only Remote Cues (exclude from physical blocking): {voice_only_cues}\n"
                f"Existing Set Zones: {existing_zones}\n"
                f"Indexed Scene Elements (0..{max(0, len(scene.elements) - 1)}):\n" + "\n".join(indexed_elements)
            ),
            purpose="enrich_scene_nss",
            tier=ModelTier.WORKHORSE.value,
            response_json=True,
            temperature=0.2,
            max_output_tokens=8192,
            thinking_budget=1024,
            metadata={
                "char_ids": char_cues,
                "zones": existing_zones,
                "scene_index": scene.scene_index,
            },
        )
    )
    payload = dict(resp.raw_json or {})
    raw_beats = [b for b in (payload.get("beats") or []) if isinstance(b, dict)]
    raw_beats.sort(key=lambda b: max(0, int(b.get("start_element_index") or 0)))
    # Deduplicate beats sharing identical start_element_index (keep latest specification at that element)
    dedup_by_idx: dict[int, dict[str, Any]] = {}
    for b in raw_beats:
        s_idx = min(max(0, int(b.get("start_element_index") or 0)), max(0, len(scene.elements) - 1))
        b_copy = dict(b)
        b_copy["start_element_index"] = s_idx
        dedup_by_idx[s_idx] = b_copy
    if 0 not in dedup_by_idx and dedup_by_idx:
        first_k = min(dedup_by_idx.keys())
        moved = dedup_by_idx.pop(first_k)
        moved["start_element_index"] = 0
        dedup_by_idx[0] = moved
    norm_beats = [dedup_by_idx[k] for k in sorted(dedup_by_idx.keys())]
    # If the LLM returned < 2 beats on a long scene (>= 6 elements), fall back to deterministic kinetic multi-beat synthesis
    if len(norm_beats) < 2 and len(scene.elements) >= 6:
        z_specs_fallback = _format_zone_dicts(existing_zones, payload.get("zones") if isinstance(payload.get("zones"), list) else None)
        synth = _synthesize_kinetic_beats_for_scene(
            scene,
            char_cues,
            {c: c for c in char_cues},
            z_specs_fallback,
        )
        payload["beats"] = [
            {
                "beat_id": sb["beat_id"],
                "start_element_index": sb["start_element_index"],
                "axis": f"{sb['cues'][0]}<->{sb['cues'][1]}" if len(sb.get("cues") or []) >= 2 else "",
                "blocking": [
                    {
                        "character": m.group(1),
                        "zone": m.group(2),
                        "posture": m.group(3),
                    }
                    for ln in sb["blocking"]
                    for m in [re.match(r"^\s*@([A-Z0-9_]+):\s*\{([a-z0-9_]+)\}\s+([a-z_]+)\s*$", ln)]
                    if m
                ],
            }
            for sb in synth
        ]
    else:
        for idx_b, nb in enumerate(norm_beats, start=1):
            nb["beat_id"] = f"beat_{idx_b}"
        payload["beats"] = norm_beats
    return payload
