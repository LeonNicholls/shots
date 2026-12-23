"""Deterministic Line-Producer Breakdown, Shooting Schedule & Budget-Charter Gate."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..fountain.ast_types import ActionBlock, DialogueBlock, FountainDocument, SceneNode
from ..fountain.paginator import PaginationReport, paginate_document
from ..engine.set_catalog import TIER_ORDER, get_set_capabilities, get_set_readiness_tier
from ..state.schemas import BudgetCharter, WorldState

TIER_PAGES_PER_DAY: dict[str, float] = {
    "bottle_series": 8.0,
    "studio": 2.5,
    "pro_indie": 4.0,
    "low_indie": 5.0,
    "micro": 7.0,
}

_OFF_SCREEN_EXT_RE = re.compile(
    r"\b(?:O\.?S\.?|V\.?O\.?|O\.?C\.?|PHONE|ON\s+PHONE|ON\s+SPEAKER|FILTERED|INTERCOM|RADIO|COMMS)\b",
    re.IGNORECASE,
)

_ELEMENT_PATTERNS: dict[str, re.Pattern[str]] = {
    "water": re.compile(r"\b(river|ocean|lake|underwater|pool|swimming|storm|rain|flood|boat|ship)\b", re.IGNORECASE),
    "stunt": re.compile(
        r"\b(fight|punch|punches|tackle|tackles|crash|crashes|explosion|explode|explodes|leaps|gunfire|shootout|chase|strangle|strangles)\b"
        r"|\blung(?:e|es|ed|ing)\s+at\s+(?:him|her|them)\b"
        r"|\bslam(?:s|med|ming)?\s+(?:him|her|them)\s+(?:into|against|to|onto)\b"
        r"|\bslam(?:s|med|ming)?\s+(?:into|against)\s+(?:the\s+)?(?:wall|floor|glass|table|door|ground)\b"
        r"|\bfalls?\s+(?:down\s+the\s+stairs|from\s+the|off\s+the|over\s+the|backward|hard\s+to\s+the\s+(?:floor|ground)|to\s+the\s+(?:floor|ground|pavement))\b",
        re.IGNORECASE,
    ),
    "vfx_sfx": re.compile(r"\b(vfx|cgi|spaceship|alien|dragon|monster|hologram|portal|laser|supernatural)\b", re.IGNORECASE),
    "vehicle": re.compile(r"\b(car|truck|van|motorcycle|helicopter|airplane|train|ambulance|bus|cab|taxi|sedan)\b", re.IGNORECASE),
    "animal": re.compile(r"\b(dog|horse|catfish|bear|wolf|bird|crow|snake|cattle)\b", re.IGNORECASE),
    "minor": re.compile(r"\b(child|kid|boy|girl|toddler|baby|age\s+[1-9]|age\s+1[0-7])\b", re.IGNORECASE),
    "crowd_extras": re.compile(r"\b(crowd|audience|tourists|day-campers|spectators|mob|parade|congregation|platoon)\b", re.IGNORECASE),
}

_INT_WATER_IDIOM_RE = re.compile(
    r"\b(?:rain|storm)\s+(?:taps?|beats?|streaks?|lashes?|drums?|patters?|against|on|outside|at|past)\b[^.\n]{0,40}\b(?:window|glass|pane|roof|blinds|outside)\b"
    r"|\b(?:rain|storm)[-\s]streaked\s+(?:window|glass)\b"
    r"|\bpool\s+of\s+(?:light|shadow|lamp|amber|warm|fluorescent|pale|blood|ink)\b"
    r"|\briver\s+of\s+(?:ink|paper|numbers|data)\b"
    r"|\b(?:coffee|tea|mug|cup|kettle|ink)\b[^.\n]{0,45}\bflood(?:s|ed|ing)?\b"
    r"|\bflood(?:s|ed|ing)?\b[^.\n]{0,35}\b(?:blotter|counter|desk|tabletop|paper|page|sink|tray)\b"
    r"|\bflooded\s+(?:counter|desk|blotter|tray|sink)\b"
    r"|\bflood\s+of\s+(?:light|sunlight|fluorescent|relief|panic|adrenaline)\b",
    re.IGNORECASE,
)
_INT_WATER_PHYSICAL_RE = re.compile(
    r"\b(floods?|flooded|flooding|submerged|underwater|swimming\s+pool|wades?|wading|"
    r"water\s+(?:pours?|rushes?|gushes?|leaks?|pools?)\s+(?:across|onto|into|over)\s+(?:the\s+)?(?:floor|room|desk|carpet))\b",
    re.IGNORECASE,
)
_VEHICLE_IDIOM_RE = re.compile(
    r"\btrain\s+of\s+thought\b|\btrains\s+(?:his|her|their|the|on|at)\b|\btraining\b",
    re.IGNORECASE,
)
_INT_VEHICLE_AMBIENT_RE = re.compile(
    r"[^.\n]*(?:\bheadlights\b|\boutside\b|\bpast\s+the\s+window\b|\bdown\s+on\s+the\s+street\b|\bdistant\b|\bmodel\s+car\b|\btoy\s+car\b)[^.\n]*",
    re.IGNORECASE,
)
_PROPER_NAME_STUNT_RE = re.compile(
    r"\b[Ss]lam(?:s|med|ming)?\s+[A-Z][a-z]+\s+(?:into|against|to|onto)\b"
    r"|\b[Ll]ung(?:e|es|ed|ing)\s+at\s+[A-Z][a-z]+\b"
)
_ANIMAL_IDIOM_RE = re.compile(
    r"\bdog[-\s](?:ear(?:ed)?|tired|tag|days?)\b|\b(?:watchdog|underdog|doghouse|catwalk|horseplay|workhorse|crowbar)\b|\bbird['’]?s[-\s]eye\b",
    re.IGNORECASE,
)
_PHOTO_SENTENCE_RE = re.compile(
    r"[^.\n]*\b(?:photo(?:graph)?|picture|portrait|snapshot|polaroid|framed)\b[^.\n]*",
    re.IGNORECASE,
)
_PHOTO_CONTEXT_RE = re.compile(
    r"\b(?:photo(?:graph)?|picture|portrait|snapshot|polaroid)\b",
    re.IGNORECASE,
)
_PHOTO_CHILD_FACE_RE = re.compile(
    r"\b(?:girl|boy|child)['’]s\s+(?:face|eyes|smile|photo)\b",
    re.IGNORECASE,
)
_VEHICLE_SLUG_RE = re.compile(
    r"\b(car|truck|van|motorcycle|helicopter|airplane|train|ambulance|bus|cab|taxi|sedan)\b",
    re.IGNORECASE,
)

_PAREN_RE = re.compile(r"\([^)]*\)")
_WS_RE = re.compile(r"\s+")


def normalize_location_key(raw_location: str) -> str:
    cleaned = _PAREN_RE.sub("", raw_location or "")
    cleaned = cleaned.replace("_", " ").strip(" -–—.,;:")
    return _WS_RE.sub(" ", cleaned).upper() or "UNSPECIFIED"


def normalize_time_of_day(raw_tod: str) -> str:
    tod = (raw_tod or "").upper()
    if "NIGHT" in tod or "MIDNIGHT" in tod:
        return "NIGHT"
    if "DAWN" in tod:
        return "DAWN"
    if "DUSK" in tod or "SUNSET" in tod or "EVENING" in tod:
        return "DUSK"
    if "DAY" in tod or "MORNING" in tod or "AFTERNOON" in tod:
        return "DAY"
    return "UNSPECIFIED"


_LOC_STOPWORDS = {
    "a", "an", "the", "in", "on", "at", "of", "to", "and", "or",
    "room", "house", "building", "street", "area", "outside", "inside",
    "front", "back", "small", "big", "tiny", "old", "new", "main",
}


def _match_catalog_set(loc_key: str, catalog_sets: dict[str, Any]) -> str | None:
    loc_norm = _WS_RE.sub(" ", re.sub(r"['’]s\b", "", (loc_key or "").lower())).strip()
    loc_tokens = set(re.findall(r"[a-z0-9]+", loc_norm)) - _LOC_STOPWORDS
    if not loc_tokens:
        return None
    sub_part = ""
    sub_tokens: set[str] = set()
    if " - " in loc_norm:
        sub_part = loc_norm.rsplit(" - ", 1)[1].strip()
        sub_tokens = set(re.findall(r"[a-z0-9]+", sub_part)) - _LOC_STOPWORDS
    best_id: str | None = None
    best_score = 0
    best_tier_rank = -1
    for set_id, entry in catalog_sets.items():
        set_tokens = set(set_id.lower().split("_")) - _LOC_STOPWORDS
        keywords = [str(k).lower().strip() for k in (entry.get("keywords") or []) if str(k).strip()]
        if sub_tokens:
            sub_hit = bool(sub_tokens & set_tokens) or any(
                kw not in _LOC_STOPWORDS
                and ((" " in kw and kw in sub_part) or (kw not in set_tokens and kw in sub_tokens))
                for kw in keywords
            )
            if not sub_hit:
                continue
        score = 0
        if set_id.replace("_", " ") in loc_norm:
            score += 8
        overlap = loc_tokens & set_tokens
        score += len(overlap) * 3
        if set_tokens and overlap == set_tokens:
            score += 6
        for kw in keywords:
            if kw in _LOC_STOPWORDS:
                continue
            if " " in kw and kw in loc_norm:
                score += 4
            elif kw not in set_tokens and kw in loc_tokens:
                score += 2
        tier_rank = TIER_ORDER.get(get_set_readiness_tier(entry), 0)
        if score >= 4 and (score, tier_rank) > (best_score, best_tier_rank):
            best_score = score
            best_tier_rank = tier_rank
            best_id = set_id
    return best_id


@dataclass
class SceneBreakdown:
    scene_id: str
    int_ext: str
    location_key: str
    time_of_day: str
    page_weight: float
    derating_multiplier: float
    effective_pages: float
    speaking_cast: list[str]
    tags: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "scene_id": self.scene_id,
            "int_ext": self.int_ext,
            "location_key": self.location_key,
            "time_of_day": self.time_of_day,
            "page_weight": round(self.page_weight, 3),
            "derating_multiplier": round(self.derating_multiplier, 2),
            "effective_pages": round(self.effective_pages, 3),
            "speaking_cast": list(self.speaking_cast),
            "tags": list(self.tags),
        }


@dataclass
class LineProducerReport:
    producible: bool
    budget_tier: str
    tier_pages_per_day: float
    unique_locations: int
    total_pages_weighted: float
    effective_pages_total: float
    base_shoot_days: float
    company_move_days: float
    contingency_days: int
    budget_buffer_pct: float
    total_shoot_days: float
    night_scene_count: int
    ext_scene_count: int
    turnaround_warnings: list[dict[str, Any]] = field(default_factory=list)
    dood_summary: dict[str, dict[str, int]] = field(default_factory=dict)
    standing_set_coverage: dict[str, Any] = field(default_factory=dict)
    issues: list[dict[str, Any]] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)
    scene_breakdowns: list[SceneBreakdown] = field(default_factory=list)
    on_camera_cast_count: int = 0
    voice_only_cast_count: int = 0
    on_camera_cast: list[str] = field(default_factory=list)
    voice_only_cast: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        out = {
            "producible": self.producible,
            "budget_tier": self.budget_tier,
            "tier_pages_per_day": self.tier_pages_per_day,
            "unique_locations": self.unique_locations,
            "total_pages_weighted": round(self.total_pages_weighted, 2),
            "effective_pages_total": round(self.effective_pages_total, 2),
            "base_shoot_days": round(self.base_shoot_days, 2),
            "company_move_days": round(self.company_move_days, 2),
            "contingency_days": self.contingency_days,
            "budget_buffer_pct": self.budget_buffer_pct,
            "total_shoot_days": round(self.total_shoot_days, 1),
            "night_scene_count": self.night_scene_count,
            "ext_scene_count": self.ext_scene_count,
            "turnaround_warnings": list(self.turnaround_warnings),
            "dood_summary": dict(self.dood_summary),
            "standing_set_coverage": dict(self.standing_set_coverage),
            "issues": list(self.issues),
            "recommendations": list(self.recommendations),
            "scene_breakdowns": [b.to_dict() for b in self.scene_breakdowns],
        }
        if self.on_camera_cast or self.voice_only_cast:
            out["on_camera_cast_count"] = self.on_camera_cast_count
            out["voice_only_cast_count"] = self.voice_only_cast_count
            out["on_camera_cast"] = list(self.on_camera_cast)
            out["voice_only_cast"] = list(self.voice_only_cast)
        return out


def _scene_action_text(scene: SceneNode) -> str:
    parts: list[str] = []
    for el in scene.elements:
        if isinstance(el, ActionBlock):
            parts.append(el.text)
    return " ".join(parts)


def _detect_scene_element_tags(scene: SceneNode, is_ext: bool) -> list[str]:
    """Detect production element tags from action text (and exterior/vehicle sluglines) without false positives."""
    action_text = _scene_action_text(scene)
    slug_loc = scene.slugline.location if scene.slugline else ""
    slug_raw = scene.slugline.raw if scene.slugline else ""
    tags: list[str] = []

    # Water: exterior checks slugline + action; interior strips window/light idioms & requires physical water on set.
    if is_ext:
        if _ELEMENT_PATTERNS["water"].search(f"{slug_raw} {action_text}"):
            tags.append("water")
    else:
        cleaned_water_action = _INT_WATER_IDIOM_RE.sub(" ", action_text)
        if _INT_WATER_PHYSICAL_RE.search(cleaned_water_action):
            tags.append("water")

    # Stunt, vfx_sfx, animal, minor, crowd_extras: action text only (excludes slugline proper nouns & dialogue).
    if _ELEMENT_PATTERNS["stunt"].search(action_text) or _PROPER_NAME_STUNT_RE.search(action_text):
        tags.append("stunt")
    if _ELEMENT_PATTERNS["vfx_sfx"].search(action_text):
        tags.append("vfx_sfx")

    # Vehicle: vehicle-interior slugline or active exterior/interior vehicle work (excluding idioms/window headlights).
    slug_vehicle_clean = _VEHICLE_IDIOM_RE.sub(" ", slug_loc)
    action_vehicle_clean = _VEHICLE_IDIOM_RE.sub(" ", action_text)
    if _VEHICLE_SLUG_RE.search(slug_vehicle_clean):
        tags.append("vehicle")
    elif is_ext:
        if _ELEMENT_PATTERNS["vehicle"].search(action_vehicle_clean):
            tags.append("vehicle")
    else:
        non_ambient = _INT_VEHICLE_AMBIENT_RE.sub(" ", action_vehicle_clean)
        if _ELEMENT_PATTERNS["vehicle"].search(non_ambient):
            tags.append("vehicle")

    animal_clean = _ANIMAL_IDIOM_RE.sub(" ", action_text)
    if _ELEMENT_PATTERNS["animal"].search(animal_clean):
        tags.append("animal")

    minor_clean = _PHOTO_SENTENCE_RE.sub(" ", action_text)
    if _PHOTO_CONTEXT_RE.search(action_text):
        minor_clean = _PHOTO_CHILD_FACE_RE.sub(" ", minor_clean)
    if _ELEMENT_PATTERNS["minor"].search(minor_clean):
        tags.append("minor")

    if _ELEMENT_PATTERNS["crowd_extras"].search(action_text):
        tags.append("crowd_extras")

    return tags


def analyze_producibility(
    doc: FountainDocument,
    pagination: PaginationReport | None = None,
    charter: BudgetCharter | None = None,
    standing_sets_catalog_path: str | Path | None = None,
    world_state: WorldState | None = None,
) -> LineProducerReport:
    """Parse sluglines, cast, and production tags into a deterministic schedule & budget gate."""
    pag = pagination or paginate_document(doc)
    ch = charter or (world_state.charter if world_state else BudgetCharter())
    pages_per_day = TIER_PAGES_PER_DAY.get(ch.tier, 5.0)

    stats_by_scene = {s.scene_id: s for s in pag.scene_stats}
    breakdowns: list[SceneBreakdown] = []
    locations_seen: set[str] = set()
    night_count = 0
    ext_count = 0
    cast_scenes: dict[str, list[int]] = {}
    turnaround_warnings: list[dict[str, Any]] = []
    speaker_has_on_camera: dict[str, bool] = {}
    speaker_seen: set[str] = set()

    prev_tod: str | None = None
    prev_loc: str | None = None
    prev_cast: set[str] = set()

    for idx, scene in enumerate(doc.scenes):
        if scene.slugline is None and not scene.elements:
            continue
        st = stats_by_scene.get(scene.scene_id)
        page_weight = st.page_weight if st else 0.125

        int_ext = scene.slugline.int_ext if scene.slugline and scene.slugline.int_ext else "UNSPECIFIED"
        loc_key = normalize_location_key(scene.slugline.location if scene.slugline else "PRELUDE")
        if world_state is not None and scene.slugline is not None and world_state.entities.locations:
            resolved_lid = world_state.entities.resolve_location(loc_key)
            if resolved_lid and resolved_lid in world_state.entities.locations:
                loc_key = normalize_location_key(world_state.entities.locations[resolved_lid].canonical_name)
        tod = normalize_time_of_day(scene.slugline.time_of_day if scene.slugline else "")
        if scene.slugline is not None:
            locations_seen.add(loc_key)

        is_ext = "EXT" in int_ext
        is_night = tod == "NIGHT"
        if is_ext:
            ext_count += 1
        if is_night:
            night_count += 1

        tags: list[str] = []
        mult = 1.0
        if is_night and is_ext:
            tags.append("night_ext")
            mult *= 1.5
        elif is_night:
            tags.append("night_int")
            if ch.tier != "bottle_series":
                mult *= 1.25
        if is_ext and "night_ext" not in tags:
            tags.append("ext")

        tag_mults = {
            "water": 1.6,
            "stunt": 2.0,
            "vfx_sfx": 2.2,
            "minor": 1.35,
            "animal": 1.35,
            "vehicle": 1.25,
            "crowd_extras": 1.3,
        }
        for tag_name in _detect_scene_element_tags(scene, is_ext):
            tags.append(tag_name)
            mult *= tag_mults[tag_name]

        mult = min(4.0, max(1.0, mult))
        eff_pages = page_weight * mult
        cast = scene.speaking_characters()
        for ch_name in cast:
            cast_scenes.setdefault(ch_name, []).append(idx)
        for el in scene.elements:
            if isinstance(el, DialogueBlock):
                canon_sp = el.character
                if world_state is not None:
                    resolved_sp = world_state.entities.resolve_alias(el.character)
                    if resolved_sp in world_state.entities.characters:
                        canon_sp = world_state.entities.characters[resolved_sp].name.upper()
                speaker_seen.add(canon_sp)
                is_off = bool(el.extension and _OFF_SCREEN_EXT_RE.search(el.extension.strip()))
                if world_state is not None:
                    resolved_sp = world_state.entities.resolve_alias(el.character)
                    rec = world_state.entities.characters.get(resolved_sp)
                    if rec is not None and rec.presence in {"voice_only", "voiceover"}:
                        is_off = True
                if not is_off:
                    speaker_has_on_camera[canon_sp] = True
                else:
                    speaker_has_on_camera.setdefault(canon_sp, False)

        if prev_tod == "NIGHT" and tod in {"DAWN", "DAY"} and (loc_key == prev_loc or bool(set(cast) & prev_cast)):
            turnaround_warnings.append(
                {
                    "code": "LP_TURNAROUND_RISK",
                    "scene_id": scene.scene_id,
                    "location": loc_key,
                    "message": f"NIGHT -> {tod} turnaround overlap entering {scene.scene_id} ({loc_key}).",
                }
            )
        prev_tod = tod
        prev_loc = loc_key
        prev_cast = set(cast)

        breakdowns.append(
            SceneBreakdown(
                scene_id=scene.scene_id,
                int_ext=int_ext,
                location_key=loc_key,
                time_of_day=tod,
                page_weight=page_weight,
                derating_multiplier=mult,
                effective_pages=eff_pages,
                speaking_cast=cast,
                tags=tags,
            )
        )

    unique_locations = len(locations_seen)
    total_pages_weighted = sum(b.page_weight for b in breakdowns)
    effective_pages_total = sum(b.effective_pages for b in breakdowns)
    base_shoot_days = effective_pages_total / pages_per_day
    company_move_days = max(0, unique_locations - 1) * 0.5
    contingency_days = max(1, math.ceil(base_shoot_days / 7.0)) if breakdowns else 0
    total_shoot_days = round(base_shoot_days + company_move_days + contingency_days, 1)

    issues: list[dict[str, Any]] = []
    recommendations: list[str] = []

    if unique_locations > ch.max_unique_locations:
        issues.append(
            {
                "code": "LP_LOCATION_CAP_EXCEEDED",
                "severity": "error",
                "message": (
                    f"{unique_locations} unique locations exceeds {ch.tier} charter cap "
                    f"({ch.max_unique_locations})."
                ),
            }
        )
        recommendations.append("Cut locations before cutting scenes: consolidate redundant venues.")

    if total_shoot_days > ch.max_shoot_days:
        issues.append(
            {
                "code": "LP_SCHEDULE_EXCEEDED",
                "severity": "error",
                "message": (
                    f"Estimated {total_shoot_days:.1f} shoot days exceeds {ch.tier} charter cap "
                    f"({ch.max_shoot_days} days)."
                ),
            }
        )
        if night_count > 5:
            recommendations.append("Convert low-impact night exteriors to interiors or day shoots.")
        if "Cut locations before cutting scenes: consolidate redundant venues." not in recommendations:
            recommendations.append("Reduce company moves and high-derating stunt/VFX/water scenes.")

    on_camera_cast_list = sorted(sp for sp in speaker_seen if speaker_has_on_camera.get(sp, False))
    voice_only_cast_list = sorted(sp for sp in speaker_seen if not speaker_has_on_camera.get(sp, False))

    if ch.max_on_camera_characters is not None and len(on_camera_cast_list) > ch.max_on_camera_characters:
        issues.append(
            {
                "code": "LP_ON_CAMERA_CAST_CAP_EXCEEDED",
                "severity": "error",
                "message": (
                    f"{len(on_camera_cast_list)} on-camera speaking characters exceeds charter cap "
                    f"({ch.max_on_camera_characters})."
                ),
            }
        )
        recommendations.append(
            "Consolidate on-camera speaking roles or move remote callers/handlers to voice_only."
        )

    if ch.is_limited_series:
        if ext_count > 0 and ch.tier == "bottle_series":
            issues.append(
                {
                    "code": "LP_BOTTLE_EXT_DRIFT",
                    "severity": "warn",
                    "message": (
                        f"{ext_count} exterior scene(s) detected in a bottle_series project; "
                        "prefer interior standing sets."
                    ),
                }
            )
        risk_scenes = [
            b.scene_id for b in breakdowns if any(t in {"stunt", "water", "vfx_sfx", "crowd_extras"} for t in b.tags)
        ]
        if risk_scenes:
            issues.append(
                {
                    "code": "LP_BOTTLE_HIGH_RISK_TAG",
                    "severity": "warn",
                    "scenes": risk_scenes,
                    "message": (
                        f"Scene(s) {risk_scenes} contain stunt/water/vfx/crowd cues; "
                        "prefer seated dialogue and tabletop prop tension for AI pipeline stability."
                    ),
                }
            )

    dood_summary: dict[str, dict[str, int]] = {}
    for ch_name, indices in sorted(cast_scenes.items()):
        if len(indices) >= 2:
            span = indices[-1] - indices[0] + 1
            hold_gap = span - len(indices)
            dood_summary[ch_name] = {
                "first_scene": indices[0],
                "last_scene": indices[-1],
                "active_scenes": len(indices),
                "hold_gap_scenes": hold_gap,
            }
            if len(indices) >= 3 and hold_gap >= 25 and (hold_gap / max(1, span)) >= 0.5:
                issues.append(
                    {
                        "code": "LP_DOOD_HOLD_GAP",
                        "severity": "warn",
                        "character": ch_name,
                        "message": f"DOOD hold gap: {ch_name} spans {span} scenes with {hold_gap} idle scenes.",
                    }
                )

    standing_set_coverage: dict[str, Any] = {}
    if standing_sets_catalog_path is not None:
        cat_path = Path(standing_sets_catalog_path)
        if cat_path.exists():
            cat_data = json.loads(cat_path.read_text(encoding="utf-8"))
            cat_sets = cat_data.get("sets") or {}
            matched: dict[str, str] = {}
            matched_set_tiers: dict[str, dict[str, str]] = {}
            legacy_upgrade: set[str] = set()
            early_refinalize: set[str] = set()
            unmatched: list[str] = []
            for loc in sorted(locations_seen):
                hit: str | None = None
                if world_state is not None:
                    resolved_lid = world_state.entities.resolve_location(loc)
                    loc_rec = world_state.entities.locations.get(resolved_lid) if resolved_lid else None
                    if loc_rec and loc_rec.nss_set_id and loc_rec.nss_set_id in cat_sets:
                        hit = loc_rec.nss_set_id
                if not hit:
                    hit = _match_catalog_set(loc, cat_sets)
                if hit:
                    matched[loc] = hit
                    entry = cat_sets.get(hit)
                    tier = get_set_readiness_tier(entry)
                    caps = get_set_capabilities(entry)
                    matched_set_tiers[loc] = {"set_id": hit, "readiness_tier": tier}
                    if tier == "legacy_procedural":
                        legacy_upgrade.add(hit)
                    elif tier == "early_overlord" and not caps.get("has_camera_backdrops", False):
                        early_refinalize.add(hit)
                else:
                    unmatched.append(loc)
            standing_set_coverage = {
                "catalog_total_sets": len(cat_sets),
                "matched_locations": matched,
                "matched_set_tiers": matched_set_tiers,
                "legacy_sets_needing_upgrade": sorted(legacy_upgrade),
                "early_overlord_sets_needing_refinalize": sorted(early_refinalize),
                "unmatched_locations_needing_overlord": unmatched,
            }

    producible = not any(i["severity"] == "error" for i in issues)
    return LineProducerReport(
        producible=producible,
        budget_tier=ch.tier,
        tier_pages_per_day=pages_per_day,
        unique_locations=unique_locations,
        total_pages_weighted=total_pages_weighted,
        effective_pages_total=effective_pages_total,
        base_shoot_days=base_shoot_days,
        company_move_days=company_move_days,
        contingency_days=contingency_days,
        budget_buffer_pct=12.0,
        total_shoot_days=total_shoot_days,
        night_scene_count=night_count,
        ext_scene_count=ext_count,
        turnaround_warnings=turnaround_warnings,
        dood_summary=dood_summary,
        standing_set_coverage=standing_set_coverage,
        issues=issues,
        recommendations=recommendations,
        scene_breakdowns=breakdowns,
        on_camera_cast_count=len(on_camera_cast_list),
        voice_only_cast_count=len(voice_only_cast_list),
        on_camera_cast=on_camera_cast_list,
        voice_only_cast=voice_only_cast_list,
    )
