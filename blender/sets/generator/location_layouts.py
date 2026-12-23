"""location_layouts.py — Shared location layout knowledge base & SetSpec normalizer.

Loads canonical movie set blueprints from references/location_layouts.json and enforces
realistic spatial layout, command positions, host vs. visitor seating, and circulation
pathways across the set generator pipeline.
"""

import os
import re
import json
from typing import Dict, Any, Optional, Tuple, List


_LAYOUTS_CACHE: Optional[Dict[str, Any]] = None


def load_location_layouts() -> Dict[str, Any]:
    """Loads and caches the 12 canonical layout blueprints from references/location_layouts.json."""
    global _LAYOUTS_CACHE
    if _LAYOUTS_CACHE is not None:
        return _LAYOUTS_CACHE

    possible_paths = [
        os.path.abspath("references/location_layouts.json"),
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "references", "location_layouts.json")),
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "references", "location_layouts.json")),
    ]
    for p in possible_paths:
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    _LAYOUTS_CACHE = data.get("layouts", {})
                    return _LAYOUTS_CACHE
            except Exception:
                pass

    _LAYOUTS_CACHE = {}
    return _LAYOUTS_CACHE


def resolve_location_layout(set_id_or_trope: str, slug: str = "") -> Optional[Dict[str, Any]]:
    """Resolves the canonical location layout blueprint for a given set_id, trope, or scene heading."""
    layouts = load_location_layouts()
    if not layouts:
        return None

    query = (set_id_or_trope or "").strip().lower()
    slug_q = (slug or "").strip().lower()

    # 1. Exact match on layout key
    if query and query in layouts:
        return layouts[query]

    # 2. Match against aliases
    if query:
        for k, bp in layouts.items():
            aliases = [a.lower() for a in bp.get("aliases", [])]
            if query in aliases:
                return bp
            if any((len(query) >= 3 and a in query) or (len(a) >= 3 and query in a) for a in aliases):
                return bp

    # 3. Match against slug keywords
    if slug_q:
        for k, bp in layouts.items():
            aliases = [a.lower() for a in bp.get("aliases", [])]
            if any(a.replace('_', ' ') in slug_q or a in slug_q for a in aliases if len(a) > 4):
                return bp

    # 4. Fallback heuristics for common genres/settings
    if any(w in query or w in slug_q for w in ["office", "captain", "study", "chambers"]):
        return layouts.get("executive_office")
    if any(w in query or w in slug_q for w in ["interrogation", "interview_room"]):
        return layouts.get("interrogation_room")
    if any(w in query or w in slug_q for w in ["hospital", "clinic", "ward", "icu", "patient"]):
        return layouts.get("hospital_patient_room")
    if any(w in query or w in slug_q for w in ["dining", "restaurant", "supper"]):
        return layouts.get("dining_room")
    if any(w in query or w in slug_q for w in ["comms", "wiretap", "listening_post", "surveillance"]):
        return layouts.get("listening_post_comms")

    return None


VISITOR_ZONE_KEYWORDS = ("visitor", "guest", "analyst_chair", "client")
CARDINAL_FACINGS = ("north", "south", "east", "west")


def _spec_zone_id(zone: Any) -> str:
    if isinstance(zone, dict):
        return str(zone.get("id") or zone.get("name") or "")
    return str(zone)


def spec_declares_visitor_seating(spec_zones: Optional[List[Any]]) -> bool:
    """True when the set spec explicitly declares a visitor/guest zone (by id or role)."""
    for z in spec_zones or []:
        zid = _spec_zone_id(z).lower()
        role = str(z.get("role", "")).lower() if isinstance(z, dict) else ""
        if any(k in zid or k in role for k in VISITOR_ZONE_KEYWORDS):
            return True
    return False


def format_spec_zone_orientation_rules(spec_zones: Optional[List[Any]]) -> List[str]:
    """Turns each spec zone's declared posture/facing into an explicit placement instruction."""
    rules = []
    for z in spec_zones or []:
        if not isinstance(z, dict):
            continue
        facing = str(z.get("facing", "")).lower()
        if facing not in CARDINAL_FACINGS:
            continue
        zid = _spec_zone_id(z)
        posture = str(z.get("posture", "standing")).lower()
        furniture = z.get("furniture", "")
        if posture == "seated":
            rules.append(
                f"  * {{{zid}}}: the seated actor faces {facing.upper()} — place the seat so the actor looks {facing}"
                + (f" across/at the {furniture}" if furniture else "")
                + f"; any screens and controls they use face back toward the actor (opposite of {facing})."
            )
        else:
            rules.append(f"  * {{{zid}}}: the {posture} actor faces {facing.upper()}.")
    return rules


def format_layout_instructions_for_prompt(blueprint: Dict[str, Any], spec_zones: Optional[List[Any]] = None) -> str:
    """Formats canonical layout instructions and rules for inclusion in LLM design prompts.

    When the set spec declares its own zones (`spec_zones`), those zones are authoritative: their
    facings override the blueprint's canonical seating, and visitor seating is only requested when
    the spec declares a visitor zone. Without spec zones the blueprint's rules apply unchanged.
    """
    if not blueprint:
        return ""

    loc_name = blueprint.get("display_name") or blueprint.get("name", "Standard Location")
    cmd_rules = blueprint.get("command_position_rules", "")
    primary_furn = blueprint.get("primary_furniture", {})
    seating_rules = blueprint.get("seating_rules", {})
    host_seating = seating_rules.get("host", {})
    visitor_seating = seating_rules.get("visitor", {})
    c_zones = blueprint.get("canonical_action_zones", [])

    lines = [
        f"\nCANONICAL LOCATION LAYOUT & SPATIAL ERGONOMICS ({loc_name.upper()}):",
    ]

    if spec_zones:
        # The spec was written for a specific story; blueprint conventions only fill its gaps.
        lines.append(
            "- SPEC ZONES ARE AUTHORITATIVE: the set specification declares its own action zones. Their posture "
            "and facing override every canonical rule below; use the canonical rules only for anything the spec leaves open."
        )
        orientation_rules = format_spec_zone_orientation_rules(spec_zones)
        if orientation_rules:
            lines.append("- Spec Zone Orientation (MANDATORY):")
            lines.extend(orientation_rules)
        has_visitors = spec_declares_visitor_seating(spec_zones)
        if not has_visitors:
            lines.append(
                "- NO VISITOR SEATING: the spec declares no visitor/guest zone. Do NOT add visitor, analyst, or "
                "guest chairs, and do not add canonical zones for them."
            )
        if primary_furn:
            quad = primary_furn.get("preferred_quadrant") or primary_furn.get("placement_quadrant", "")
            lines.append(f"- Primary Furniture Placement (if the spec does not fix it): {quad} quadrant.")
        if has_visitors and visitor_seating:
            lines.append(f"- Visitor/Guest Seating: {visitor_seating.get('relative_pos', '')} (facing {visitor_seating.get('facing', '')} toward {visitor_seating.get('facing_target', 'host')}).")
            lines.append("CRITICAL ARCHITECTURAL INTEGRITY: Never place visitor chairs on side flanks of a desk.")
        return "\n".join(lines)

    if cmd_rules:
        lines.append(f"- Command Position / Layout Rule: {cmd_rules}")
    if primary_furn:
        quad = primary_furn.get("preferred_quadrant") or primary_furn.get("placement_quadrant", "")
        facing = primary_furn.get("facing", "")
        lines.append(f"- Primary Furniture Placement: {quad} quadrant, facing {facing}.")

    if host_seating:
        lines.append(f"- Host/Lead Seating: {host_seating.get('relative_pos', '')} (facing {host_seating.get('facing', '')} toward {host_seating.get('facing_target', 'visitors')}).")
    if visitor_seating:
        lines.append(f"- Visitor/Guest Seating: {visitor_seating.get('relative_pos', '')} (facing {visitor_seating.get('facing', '')} toward {visitor_seating.get('facing_target', 'host')}).")

    if c_zones:
        lines.append("- Canonical Zone Facings & Postures:")
        for cz in c_zones:
            lines.append(f"  * {{{cz.get('id')}}}: posture={cz.get('posture')}, facing={cz.get('facing')} ({cz.get('description', '')})")

    lines.append(
        "CRITICAL ARCHITECTURAL INTEGRITY: Never place visitor chairs on side flanks of an executive desk! "
        "The host chair must always face the entrance door (Command Position), and visitor chairs must sit in front of the desk facing the host."
    )

    return "\n".join(lines)


_OPPOSITE_CARDINAL: Dict[str, str] = {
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


def infer_wall_fixture_facing(
    zone_id: str,
    walls: Optional[Dict[str, str]],
) -> Optional[str]:
    """Returns a unique cardinal wall matching fixture keywords in a standing zone ID."""
    if not zone_id or not walls or not isinstance(walls, dict):
        return None
    tokens = [
        t for t in re.split(r"[^a-z0-9]+", zone_id.lower())
        if t in _WALL_FIXTURE_KEYWORDS
    ]
    if not tokens:
        return None
    search_terms = set()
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


def audit_and_normalize_set_spec(set_spec: Dict[str, Any], strict: bool = False) -> Tuple[Dict[str, Any], List[str]]:
    """Audits and normalizes set_spec zones, orientations, and command position rules.

    Args:
        set_spec: Dictionary containing parsed set_spec.json.
        strict: If True, only emits audit warnings without mutating set_spec.

    Returns:
        tuple[dict, list[str]]: (normalized_set_spec, audit_warnings)
    """
    import copy
    spec = set_spec if strict else copy.deepcopy(set_spec)
    warnings = []

    set_id = spec.get("set_id", "")
    layout_bp = spec.get("layout_blueprint", "")
    trope = spec.get("cinematic_trope", "")
    slug = spec.get("slug", "")

    blueprint = resolve_location_layout(layout_bp or set_id or trope, slug)
    walls = spec.get("walls")
    zones = spec.get("zones", [])
    if not zones:
        return spec, warnings
    if not blueprint and not isinstance(walls, dict):
        return spec, warnings

    is_office = bool(blueprint and blueprint.get("location_type") == "executive_office") or any(
        k in f"{layout_bp} {set_id}".lower() for k in ["office", "captain", "study", "chambers"]
    )

    c_zones_map = (
        {cz["id"]: cz for cz in blueprint.get("canonical_action_zones", [])}
        if blueprint
        else {}
    )

    for z in zones:
        if not isinstance(z, dict):
            continue
        zid = z.get("id") or z.get("name", "")
        zid_l = zid.lower()
        curr_facing = (z.get("facing") or "").lower()
        curr_posture = (z.get("posture") or "").lower()

        # Match with canonical action zone
        matched_cz = c_zones_map.get(zid_l)
        if not matched_cz:
            for cid, cz in c_zones_map.items():
                aliases = [a.lower() for a in cz.get("aliases", [])]
                if zid_l == cid or zid_l in aliases or any(a in zid_l for a in [cid] + aliases):
                    matched_cz = cz
                    break

        if matched_cz:
            canonical_facing = matched_cz.get("facing", "").lower()
            canonical_posture = matched_cz.get("posture", "").lower()

            if curr_facing and curr_facing != canonical_facing:
                msg = f"LAYOUT_ZONE_AUDIT: Zone '{{{zid}}}' facing '{curr_facing}' conflicts with canonical '{canonical_facing}'."
                if not strict:
                    z["facing"] = canonical_facing
                    msg += f" [NORMALIZED facing to '{canonical_facing}']"
                warnings.append(msg)
            elif not curr_facing:
                if not strict:
                    z["facing"] = canonical_facing
                    warnings.append(f"LAYOUT_ZONE_AUDIT: Zone '{{{zid}}}' missing facing. [NORMALIZED to canonical '{canonical_facing}']")

            if canonical_posture and curr_posture != canonical_posture:
                msg = f"LAYOUT_ZONE_AUDIT: Zone '{{{zid}}}' posture '{curr_posture}' conflicts with canonical '{canonical_posture}'."
                if not strict:
                    z["posture"] = canonical_posture
                    msg += f" [NORMALIZED posture to '{canonical_posture}']"
                warnings.append(msg)
            continue

        # Inversion antipattern audit for office spaces
        if is_office:
            # Captain / host chair facing North (back to south entrance door)
            if any(k in zid_l for k in ["captain_at_desk", "host_at_desk", "exec_at_desk", "at_desk"]):
                if curr_facing == "north" or not curr_facing:
                    msg = (
                        f"COMMAND_POSITION_AUDIT: Host zone '{{{zid}}}' facing '{curr_facing or 'unspecified'}' "
                        f"violates Command Position (back to room entrance door)."
                    )
                    if not strict:
                        z["facing"] = "south"
                        msg += " [NORMALIZED facing to 'south' toward entrance and visitors]"
                    warnings.append(msg)

            # Visitor chairs facing East/West on side flanks
            elif "visitor" in zid_l or "guest" in zid_l:
                if curr_facing in ["east", "west"] or not curr_facing:
                    msg = (
                        f"VISITOR_SEATING_AUDIT: Visitor zone '{{{zid}}}' facing '{curr_facing or 'unspecified'}' "
                        f"places visitor chairs on the side flanks instead of across the desk facing host."
                    )
                    if not strict:
                        z["facing"] = "north"
                        msg += " [NORMALIZED facing to 'north' toward host]"
                    warnings.append(msg)

            elif "before_desk" in zid_l:
                if curr_facing == "south" or not curr_facing:
                    msg = f"STAND_ZONE_AUDIT: Zone '{{{zid}}}' facing '{curr_facing}' faces away from desk."
                    if not strict:
                        z["facing"] = "north"
                        msg += " [NORMALIZED facing to 'north' toward desk]"
                    warnings.append(msg)

        if curr_posture == "standing" and isinstance(walls, dict):
            target_wall = infer_wall_fixture_facing(zid, walls)
            if target_wall and (not curr_facing or curr_facing == _OPPOSITE_CARDINAL.get(target_wall)):
                msg = (
                    f"WALL_FIXTURE_FACING_AUDIT: Standing zone '{{{zid}}}' facing '{curr_facing or 'unspecified'}' "
                    f"faces away from fixture on the {target_wall} wall."
                )
                if not strict:
                    z["facing"] = target_wall
                    msg += f" [NORMALIZED facing to '{target_wall}']"
                warnings.append(msg)

    return spec, warnings
