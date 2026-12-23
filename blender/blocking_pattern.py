"""
blocking_pattern.py
===================

Defines the BlockingPattern data model and the LLM-based matcher that
assigns actor slots to standing set action zones.

A BlockingPattern is a lightweight specification extracted from an
archetype module that describes *how actors relate to each other*
(face-to-face, side-by-side, triangular) without prescribing any
environment geometry.  The matcher takes a pattern + a standing set's
action zone catalog entry and returns a zone assignment dict:

    {"ACTOR_A": "booth_seat_N_zone", "ACTOR_B": "booth_seat_S_zone"}

This decouples blocking logic from environment authoring, eliminating
the prop clashes that occur when an archetype's built-in furniture
collides with a standing set's own geometry.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from typing import Optional


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class ZoneRequirement:
    """What an actor slot needs from a standing set action zone."""
    slot_id: str              # e.g. "ACTOR_A"
    posture: str              # "seated", "standing", "supine"
    zone_tags: list[str]      # e.g. ["seated", "table", "facing_partner"]
    face_target: str = ""     # e.g. "ACTOR_B" — slot this actor faces


@dataclass
class BlockingPattern:
    """Lightweight blocking spec extracted from an archetype builder."""
    pattern_id: str                           # e.g. "face_to_face_seated_2p"
    num_actors: int
    arrangement: str                          # "face_to_face", "side_by_side", "triangular"
    zone_requirements: list[ZoneRequirement] = field(default_factory=list)
    hero_prop_surfaces: list[str] = field(default_factory=list)  # e.g. ["table_surface"]

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> BlockingPattern:
        reqs = [ZoneRequirement(**r) for r in d.get("zone_requirements", [])]
        return cls(
            pattern_id=d["pattern_id"],
            num_actors=d["num_actors"],
            arrangement=d["arrangement"],
            zone_requirements=reqs,
            hero_prop_surfaces=d.get("hero_prop_surfaces", []),
        )


# ---------------------------------------------------------------------------
# LLM-based matcher
# ---------------------------------------------------------------------------

def build_match_prompt(pattern: BlockingPattern,
                       set_catalog_entry: dict) -> tuple[str, str]:
    """Build system instruction and user prompt for the LLM matcher.

    Returns (system_instruction, user_prompt).
    """
    set_id = set_catalog_entry.get("set_id", "unknown")
    set_summary = set_catalog_entry.get("summary", "")
    set_desc = set_catalog_entry.get("description", "")
    zones = set_catalog_entry.get("action_zones", [])

    zones_text = "\n".join(
        f"  - {z['name']}: tags={z.get('archetype_tags', [])}"
        for z in zones
    )

    requirements_text = "\n".join(
        f"  - {r.slot_id}: posture={r.posture}, "
        f"tags={r.zone_tags}, faces={r.face_target}"
        for r in pattern.zone_requirements
    )

    system_instruction = """\
You are a cinematic blocking expert. Your job is to assign actor slots
from a Blocking Pattern to Action Zones in a Standing Set.

Rules:
1. Each actor slot must be assigned to exactly ONE action zone.
2. No two actor slots may share the same zone.
3. Prefer zones whose archetype_tags overlap with the slot's zone_tags.
4. For "face_to_face" arrangements, the assigned zones should have
   actors facing each other (opposing facing directions).
5. For "side_by_side" arrangements, the assigned zones should have
   actors facing a similar direction and be physically adjacent.
6. If no valid assignment exists, set "success" to false.

Return a JSON object with these fields:
{
  "success": true/false,
  "assignments": {"ACTOR_A": "zone_name", "ACTOR_B": "zone_name", ...},
  "confidence": 0.0-1.0,
  "rationale": "Brief explanation"
}
"""

    user_prompt = f"""\
Standing Set: {set_id}
Summary: {set_summary}

Action Zones:
{zones_text}

Blocking Pattern: {pattern.pattern_id}
Arrangement: {pattern.arrangement}
Num Actors: {pattern.num_actors}

Actor Requirements:
{requirements_text}

Assign each actor slot to the best matching action zone.
"""

    return system_instruction, user_prompt


def parse_match_result(raw_text: str) -> Optional[dict]:
    """Parse the LLM's JSON response into an assignment dict.

    Returns {"ACTOR_A": "zone_name", ...} or None on failure.
    """
    # Strip markdown fences if present
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        lines = [l for l in lines if not l.strip().startswith("```")]
        text = "\n".join(lines)

    try:
        result = json.loads(text)
    except json.JSONDecodeError:
        return None

    if not result.get("success", False):
        return None

    assignments = result.get("assignments", {})
    if not assignments:
        return None

    return {
        "assignments": assignments,
        "confidence": result.get("confidence", 0.0),
        "rationale": result.get("rationale", ""),
    }
