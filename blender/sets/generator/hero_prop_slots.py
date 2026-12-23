"""hero_prop_slots.py — deterministic check that surface hero props sit where the set spec says.

The set spec places surface props with a position word relative to the actor using that surface, e.g.
`{"type": "surface", "zone": "console_zone", "surface": "center_rear"}`, and the zone declares which way
that actor faces (`"facing": "north"`). This module turns those into expectations and compares them with
the props' built positions (world XY centres extracted from the .blend). It has no Blender dependency so
it can be unit tested.

Positions are judged relative to the centroid of the zone's checked props: "left"/"right" are from the
actor's point of view, "rear" is the far edge of the surface (ahead of the actor), "front" the near edge.
"""

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

FACING_VECTORS: Dict[str, Tuple[float, float]] = {
    "north": (0.0, 1.0),
    "south": (0.0, -1.0),
    "east": (1.0, 0.0),
    "west": (-1.0, 0.0),
}
LATERAL_WORDS = {"left": "left", "right": "right", "center": "center", "centre": "center", "middle": "center"}
DEPTH_WORDS = {"front": "front", "near": "front", "rear": "rear", "back": "rear", "far": "rear"}

SIDE_TOLERANCE_M = 0.08    # left/right/front/rear must be at least this far off the cluster centre
CENTER_TOLERANCE_M = 0.20  # "center" props must be within this lateral distance of the cluster centre
MIN_PROPS_PER_ZONE = 3     # a centroid of fewer props is not a meaningful reference


@dataclass(frozen=True)
class SlotExpectation:
    prop_id: str        # spec id, e.g. "$MIXING_CONSOLE"
    blender_name: str   # object name in the .blend, e.g. "MIXING_CONSOLE"
    zone: str
    position: str       # raw spec position, e.g. "center_rear"
    lateral: Optional[str]  # "left" | "right" | "center" | None
    depth: Optional[str]    # "front" | "rear" | None
    facing: str         # cardinal direction the zone's actor faces


def parse_position(position: str) -> Tuple[Optional[str], Optional[str]]:
    """Maps a spec position such as 'front_right' or 'center rear' to (lateral, depth) vocabulary words."""
    lateral = depth = None
    for word in position.lower().replace("-", "_").replace(" ", "_").split("_"):
        lateral = LATERAL_WORDS.get(word, lateral)
        depth = DEPTH_WORDS.get(word, depth)
    return lateral, depth


def build_slot_expectations(set_spec: dict) -> List[SlotExpectation]:
    """Collects checkable surface placements (known zone facing + recognised position words)."""
    zone_facing = {}
    for z in set_spec.get("zones") or []:
        if isinstance(z, dict):
            facing = str(z.get("facing", "")).lower()
            if facing in FACING_VECTORS:
                zone_facing[str(z.get("id") or z.get("name") or "")] = facing

    expectations = []
    for hp in set_spec.get("hero_props") or []:
        placement = hp.get("placement") if isinstance(hp, dict) else None
        if not isinstance(placement, dict) or placement.get("type") != "surface":
            continue
        zone = str(placement.get("zone", ""))
        position = str(placement.get("surface", ""))
        if zone not in zone_facing or not position:
            continue
        lateral, depth = parse_position(position)
        if lateral is None and depth is None:
            continue  # e.g. a furniture name ("console_table") rather than a position
        prop_id = str(hp.get("id", ""))
        expectations.append(SlotExpectation(
            prop_id=prop_id if prop_id.startswith("$") else f"${prop_id}",
            blender_name=prop_id.lstrip("$"),
            zone=zone,
            position=position,
            lateral=lateral,
            depth=depth,
            facing=zone_facing[zone],
        ))
    return expectations


def evaluate_slot_expectations(
    expectations: List[SlotExpectation],
    positions: Dict[str, Tuple[float, float]],
) -> List[str]:
    """Returns one HERO_PROP_SLOT_WARNING per prop built on the wrong side of its zone's prop cluster."""
    warnings = []
    by_zone: Dict[str, List[SlotExpectation]] = {}
    for exp in expectations:
        if exp.blender_name in positions:
            by_zone.setdefault(exp.zone, []).append(exp)

    for zone, zone_exps in by_zone.items():
        if len(zone_exps) < MIN_PROPS_PER_ZONE:
            continue
        cx = sum(positions[e.blender_name][0] for e in zone_exps) / len(zone_exps)
        cy = sum(positions[e.blender_name][1] for e in zone_exps) / len(zone_exps)
        fx, fy = FACING_VECTORS[zone_exps[0].facing]
        rx, ry = fy, -fx  # actor's right-hand direction

        for exp in zone_exps:
            px, py = positions[exp.blender_name]
            lateral = (px - cx) * rx + (py - cy) * ry
            depth = (px - cx) * fx + (py - cy) * fy
            problems = []
            if exp.lateral == "left" and lateral > -SIDE_TOLERANCE_M:
                problems.append(f"expected on the actor's left (lateral < -{SIDE_TOLERANCE_M}m)")
            elif exp.lateral == "right" and lateral < SIDE_TOLERANCE_M:
                problems.append(f"expected on the actor's right (lateral > {SIDE_TOLERANCE_M}m)")
            elif exp.lateral == "center" and abs(lateral) > CENTER_TOLERANCE_M:
                problems.append(f"expected centred (|lateral| <= {CENTER_TOLERANCE_M}m)")
            if exp.depth == "rear" and depth < SIDE_TOLERANCE_M:
                problems.append(f"expected at the far/rear edge (depth > {SIDE_TOLERANCE_M}m)")
            elif exp.depth == "front" and depth > -SIDE_TOLERANCE_M:
                problems.append(f"expected at the near/front edge (depth < -{SIDE_TOLERANCE_M}m)")
            if problems:
                warnings.append(
                    f"HERO_PROP_SLOT_WARNING: {exp.prop_id} spec placement '{exp.position}' on {{{zone}}} "
                    f"(actor faces {exp.facing}) but it is built at lateral {lateral:+.2f}m / depth {depth:+.2f}m "
                    f"from the zone's prop cluster centre: {'; '.join(problems)}. Move it, or move the actor's seat "
                    f"so the actor faces {exp.facing}."
                )
    return warnings

