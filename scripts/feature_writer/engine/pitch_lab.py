"""Hybrid 'Familiar Frame x Unexpected Lens' Series Pitch Lab & Producibility Triage."""

from __future__ import annotations

import difflib
import json
import logging
import math
import random
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..runtime.router import ModelRouter, ModelTier, PromptPacket, is_ollama_cloud_model
from .fork_search import AUTHORIAL_PRIORS, _cosine_similarity
from .set_catalog import (
    TIER_ORDER,
    VALID_MIN_TIERS,
    get_set_readiness_tier,
    get_set_supersedes,
    summarize_sets_readiness,
    tier_meets_minimum,
)

logger = logging.getLogger("feature_writer.pitch_lab")

DEFAULT_MATRIX_PATH = Path(__file__).with_name("series_engines.json")

_SPRAWL_BLOAT_RE = re.compile(
    r"\b(?:car\s+chase|high-speed\s+chase|helicopter|airstrike|(?:open|war|military)\s+battlefield|"
    r"globe-?trotting|around\s+the\s+world|crowd\s+of\s+hundreds|stadium\s+riot|"
    r"massive\s+explosion|submarine\s+fleet)\b",
    re.IGNORECASE,
)

_PLACEHOLDER_TITLE_RE = re.compile(
    r"^(?:the\s+)?(?:white[\s-]*space\s+hook|working\s+title|series\s+title|"
    r"hook\s+equation|familiar\s+frame|unexpected\s+lens|concept\s+card)$",
    re.IGNORECASE,
)

_PLACEHOLDER_HOOK_RHS_RE = re.compile(
    r"=\s*(?:the\s+)?(?:white[\s-]*space\s+hook|hook|tbd|placeholder|to\s+be\s+determined)[\s.!?:]*$",
    re.IGNORECASE,
)

_MODE_PITCH_GUIDANCE: dict[str, str] = {
    "epistemic_mystery": (
        "Drive tension through concealed motives, contradicting exhibits/testimonies, and sharp epistemic "
        "reversals across 6 episodes (6 x 10-12 min, 5 x 2-min chapters/ep)."
    ),
    "leverage_duel": (
        "Drive tension through live negotiation, asymmetric hostages/secrets, and shifting bargaining power "
        "across 6 episodes (6 x 10-12 min, 5 x 2-min chapters/ep) — NOT passive clue-checking."
    ),
    "pressure_escalation": (
        "Drive tension through compounding real-time disasters, botched cover-ups, and desperate tactical "
        "gambles across 6 episodes (6 x 10-12 min, 5 x 2-min chapters/ep) — NOT forensic document puzzles."
    ),
    "moral_dilemma": (
        "Drive tension through irreconcilable duties, impossible votes, and irreversible ethical sacrifices "
        "across 6 episodes (6 x 10-12 min, 5 x 2-min chapters/ep) — NOT a whodunit."
    ),
    "relationship_faultline": (
        "Drive tension through unspoken family/intimate history, shifting emotional alliances, and concrete "
        "personal sacrifices across 6 episodes (6 x 10-12 min, 5 x 2-min chapters/ep) — NOT a crime procedural."
    ),
}


def load_series_matrix(matrix_path: str | Path | None = None) -> dict[str, Any]:
    """Load the curated streaming story engines, unexpected lenses, and anti-patterns."""
    path = Path(matrix_path) if matrix_path else DEFAULT_MATRIX_PATH
    return json.loads(path.read_text(encoding="utf-8"))


def _slugify(raw: str, fallback: str = "series_concept") -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", (raw or "").strip().lower()).strip("_")
    return cleaned or fallback


def _coerce_str_list(raw: Any, limit: int | None = None) -> list[str]:
    if raw is None:
        items: list[str] = []
    elif isinstance(raw, str):
        items = [s.strip() for s in re.split(r"[,;\n]+", raw) if s.strip()]
    elif isinstance(raw, (list, tuple)):
        items = [str(x).strip() for x in raw if str(x).strip()]
    else:
        items = [str(raw).strip()] if str(raw).strip() else []
    if limit is not None:
        return items[:limit]
    return items


def _coerce_cast_list(
    raw: Any,
    *,
    fallback_names: list[str] | None = None,
    prose: str = "",
) -> list[str]:
    """Coerce on_camera_cast entries (strings or {name, role} dicts), recovering assigned prose names if omitted."""
    items: list[str] = []
    if isinstance(raw, (list, tuple)):
        for entry in raw:
            if isinstance(entry, dict):
                name = str(entry.get("name") or entry.get("character") or "").strip()
                role = str(entry.get("role") or entry.get("description") or "").strip()
                if name and role:
                    items.append(f"{name} - {role}")
                elif name:
                    items.append(name)
            else:
                text = str(entry).strip()
                if text:
                    items.append(text)
    else:
        items = _coerce_str_list(raw)

    if not items and fallback_names and prose:
        for fn in fallback_names:
            clean_fn = str(fn or "").strip()
            if clean_fn and re.search(rf"\b{re.escape(clean_fn)}\b", prose, re.IGNORECASE):
                items.append(clean_fn)
                if len(items) >= 4:
                    break
    return items


def _clean_equation_hook(raw: str, *, engine_label: str = "", lens_label: str = "") -> str:
    """Strip literal template brackets like '[Frame] + [Lens] = [Hook]' and replace literal placeholder LHS."""
    parts = [p.strip().strip("[]").strip() for p in re.split(r"\s*([+=])\s*", raw or "") if p]
    if not parts:
        return ""
    rebuilt = " ".join(parts)
    rebuilt = re.sub(r"\s+\+\s+", " + ", rebuilt)
    rebuilt = re.sub(r"\s+=\s+", " = ", rebuilt).strip()
    if engine_label and lens_label and "=" in rebuilt:
        lhs, rhs = rebuilt.split("=", 1)
        if re.match(r"^familiar\s+frame\s*\+\s*unexpected\s+lens$", lhs.strip(), re.IGNORECASE):
            rebuilt = f"{engine_label.strip()} + {lens_label.strip()} = {rhs.strip()}"
    return rebuilt


def _truncate_desc(raw: str, max_chars: int = 160) -> str:
    clean = re.sub(r"\s+", " ", (raw or "").strip())
    if len(clean) <= max_chars:
        return clean
    return clean[: max_chars - 3].rstrip() + "..."


def _tier_badge(tier: str) -> str:
    if tier == "modern":
        return "modern"
    if tier == "early_overlord":
        return "early_overlord"
    if tier == "bespoke":
        return "NEW"
    return "legacy — needs Overlord build"


def _catalog_set_descriptions(catalog: dict[str, Any] | None, set_ids: list[str]) -> dict[str, str]:
    sets_map = (catalog or {}).get("sets") or {}
    out: dict[str, str] = {}
    for sid in set_ids:
        entry = sets_map.get(sid)
        if isinstance(entry, dict):
            desc = str(entry.get("description") or entry.get("summary") or "").strip()
            if desc:
                tier = get_set_readiness_tier(entry)
                out[sid] = f"[{_tier_badge(tier)}] {_truncate_desc(desc, 140)}"
    return out


def _normalize_standing_sets(
    raw_sets: Any,
    raw_bespoke: Any = None,
    catalog: dict[str, Any] | None = None,
) -> tuple[list[str], dict[str, str] | None]:
    """Strip `new:` prefixes, canonicalize near-exact catalog aliases, and extract bespoke_hero_set metadata."""
    cat_keys = set(((catalog or {}).get("sets") or {}).keys())
    sorted_cat = sorted(cat_keys)
    cleaned_sets: list[str] = []
    explicit_new_ids: set[str] = set()

    def _canonicalize_set_id(sid: str) -> tuple[str, bool]:
        if cat_keys and sid not in cat_keys:
            matches = difflib.get_close_matches(sid, sorted_cat, n=1, cutoff=0.78)
            if matches:
                return matches[0], True
        return sid, False

    for item in _coerce_str_list(raw_sets):
        text = item.strip()
        is_new = False
        if text.lower().startswith("new:"):
            is_new = True
            text = text[4:].strip()
        sid = _slugify(text, fallback="")
        if not sid or (sid not in cat_keys and not re.search(r"[a-z]", sid)):
            continue
        sid, matched_cat = _canonicalize_set_id(sid)
        if matched_cat:
            is_new = False
        if is_new:
            explicit_new_ids.add(sid)
        if sid not in cleaned_sets:
            cleaned_sets.append(sid)

    bespoke_obj: dict[str, str] | None = None
    if isinstance(raw_bespoke, dict) and raw_bespoke.get("set_id"):
        b_raw = str(raw_bespoke.get("set_id") or "").strip()
        if b_raw.lower().startswith("new:"):
            b_raw = b_raw[4:].strip()
        b_id = _slugify(b_raw, fallback="")
        if b_id:
            b_id, _ = _canonicalize_set_id(b_id)
            if b_id not in cleaned_sets:
                cleaned_sets.append(b_id)
            if not cat_keys or b_id not in cat_keys:
                b_desc = str(raw_bespoke.get("description") or "").strip()
                bespoke_obj = {"set_id": b_id, "description": b_desc or f"Bespoke interior hero set: {b_id}"}
    elif isinstance(raw_bespoke, str) and raw_bespoke.strip():
        b_raw = raw_bespoke.strip()
        if b_raw.lower().startswith("new:"):
            b_raw = b_raw[4:].strip()
        b_id = _slugify(b_raw, fallback="")
        if b_id:
            b_id, _ = _canonicalize_set_id(b_id)
            if b_id not in cleaned_sets:
                cleaned_sets.append(b_id)
            if not cat_keys or b_id not in cat_keys:
                bespoke_obj = {"set_id": b_id, "description": f"Bespoke interior hero set: {b_id}"}

    if bespoke_obj is None:
        non_catalog = [
            sid for sid in cleaned_sets if sid in explicit_new_ids or (cat_keys and sid not in cat_keys)
        ]
        if non_catalog:
            first_b = non_catalog[0]
            bespoke_obj = {"set_id": first_b, "description": f"Bespoke interior hero set: {first_b}"}

    return cleaned_sets, bespoke_obj


def _coerce_escalation_ladder(raw: Any) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, str] = {}
    for k in ("ep1_detonation", "ep3_power_flip", "ep6_cost"):
        val = str(raw.get(k) or "").strip()
        if val:
            out[k] = val
    return out


def _normalize_dramatic_mode(raw: Any, fallback: str = "epistemic_mystery") -> str:
    """Clamp dramatic_mode to the canonical enum keys in _MODE_PITCH_GUIDANCE."""
    fb_slug = _slugify(str(fallback or ""), fallback="epistemic_mystery")
    eff_fallback = fb_slug if fb_slug in _MODE_PITCH_GUIDANCE else "epistemic_mystery"
    cand = _slugify(str(raw or ""), fallback="")
    if cand in _MODE_PITCH_GUIDANCE:
        return cand
    return eff_fallback


def _is_valid_punchup_field(field_name: str, new_val: str, old_val: str) -> bool:
    """Reject empty strings, echoed field names, template placeholders, double-operators, or collapsed stubs."""
    cleaned = (new_val or "").strip()
    if not cleaned:
        return False
    if _slugify(cleaned, fallback="") == _slugify(field_name, fallback=""):
        return False
    if field_name == "title" and _PLACEHOLDER_TITLE_RE.match(cleaned):
        return False
    if field_name == "equation_hook" and (
        "= =" in cleaned or "+ +" in cleaned or _PLACEHOLDER_HOOK_RHS_RE.search(cleaned)
    ):
        return False
    prose_fields = {"logline", "why_not_generic", "episode_1_hook", "season_finale_payoff"}
    if field_name in prose_fields and len(cleaned) < 12 and len((old_val or "").strip()) >= 12:
        return False
    return True


def _router_label(router: ModelRouter, tier: str = ModelTier.FRONTIER.value) -> str:
    prov = getattr(router, "configured_provider", None) or getattr(router.provider, "name", "unknown")
    model = getattr(router, "configured_model", None) or router.tier_models.get(tier, "")
    return f"{prov}:{model}" if model else str(prov)


def _is_local_gpu_router(router: ModelRouter, tier: str = ModelTier.FRONTIER.value) -> bool:
    """Return True when the router targets a local-GPU Ollama daemon (not Ollama Cloud)."""
    prov = str(getattr(router, "configured_provider", None) or getattr(router.provider, "name", "")).strip().lower()
    model = str(getattr(router, "configured_model", None) or router.tier_models.get(tier, "")).strip()
    return prov == "ollama" and not is_ollama_cloud_model(model)


def _is_truncated_prose_pitch(prose: str) -> bool:
    """Return True when a Pass 1 prose pitch is empty or cut off mid-thought."""
    text = (prose or "").strip()
    if not text:
        return True
    if len(text.split()) < 35:
        return True
    if len(text) < 220 and text[-1] not in '.!?"”’)':
        return True
    return False


def _find_banned_names(text: str, banned_names: list[str]) -> list[str]:
    """Case-sensitive whole-word match for banned cliché proper names."""
    if not text or not banned_names:
        return []
    hits: list[str] = []
    seen: set[str] = set()
    for raw_name in banned_names:
        name = (raw_name or "").strip()
        if not name or name.lower() in seen:
            continue
        if re.search(rf"\b{re.escape(name)}\b", text):
            hits.append(name)
            seen.add(name.lower())
    return hits


@dataclass
class ConceptSeed:
    seed_id: str
    engine_id: str
    engine_label: str
    lens_id: str
    lens_family: str
    lens_label: str
    authorial_prior: str
    genre: str
    tone_register: str
    arena_id: str = ""
    arena_label: str = ""
    dramatic_mode: str = "epistemic_mystery"
    suggested_catalog_sets: list[str] = field(default_factory=list)
    set_descriptions: dict[str, str] = field(default_factory=dict)
    suggested_voice_only_roles: list[str] = field(default_factory=list)
    suggested_props: list[str] = field(default_factory=list)
    suggested_character_names: list[str] = field(default_factory=list)
    allow_bespoke_set: bool = True
    bespoke_hero_set_ideas: list[str] = field(default_factory=list)
    containment_rule: str = ""
    three_second_frame: str = ""
    twist_rule: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "seed_id": self.seed_id,
            "engine_id": self.engine_id,
            "engine_label": self.engine_label,
            "lens_id": self.lens_id,
            "lens_family": self.lens_family,
            "lens_label": self.lens_label,
            "authorial_prior": self.authorial_prior,
            "genre": self.genre,
            "tone_register": self.tone_register,
            "arena_id": self.arena_id,
            "arena_label": self.arena_label,
            "dramatic_mode": self.dramatic_mode,
            "suggested_catalog_sets": list(self.suggested_catalog_sets),
            "set_descriptions": dict(self.set_descriptions),
            "suggested_voice_only_roles": list(self.suggested_voice_only_roles),
            "suggested_props": list(self.suggested_props),
            "suggested_character_names": list(self.suggested_character_names),
            "allow_bespoke_set": self.allow_bespoke_set,
            "bespoke_hero_set_ideas": list(self.bespoke_hero_set_ideas),
            "containment_rule": self.containment_rule,
            "three_second_frame": self.three_second_frame,
            "twist_rule": self.twist_rule,
        }


@dataclass
class SeriesConceptCard:
    concept_id: str
    title: str
    equation_hook: str
    logline: str
    why_not_generic: str
    engine_id: str
    lens_id: str
    lens_family: str
    authorial_prior: str
    genre: str
    tone_register: str
    dramatic_mode: str = "epistemic_mystery"
    standing_sets: list[str] = field(default_factory=list)
    bespoke_hero_set: dict[str, str] | None = None
    on_camera_cast: list[str] = field(default_factory=list)
    voice_only_cast: list[str] = field(default_factory=list)
    signature_props: list[str] = field(default_factory=list)
    episode_1_hook: str = ""
    escalation_ladder: dict[str, str] = field(default_factory=dict)
    season_finale_payoff: str = ""
    vertical_shorts_angle: str = ""
    prose_pitch: str = ""
    pitch_model: str = ""
    set_readiness_breakdown: dict[str, Any] = field(default_factory=dict)

    def to_charter_brief(self) -> dict[str, Any]:
        """Return compact lens-lock brief persisted inside BudgetCharter.concept_brief."""
        clean_sets, norm_bespoke = _normalize_standing_sets(self.standing_sets, self.bespoke_hero_set)
        return {
            "concept_id": self.concept_id,
            "title": self.title,
            "equation_hook": self.equation_hook,
            "why_not_generic": self.why_not_generic,
            "engine_id": self.engine_id,
            "lens_id": self.lens_id,
            "lens_family": self.lens_family,
            "dramatic_mode": self.dramatic_mode,
            "tone_register": self.tone_register,
            "suggested_sets": list(clean_sets[:4]),
            "bespoke_hero_set": norm_bespoke,
            "on_camera_cast": list(self.on_camera_cast[:4]),
            "suggested_voice_only_roles": list(self.voice_only_cast[:3]),
            "signature_props": list(self.signature_props),
            "episode_1_hook": self.episode_1_hook,
            "escalation_ladder": dict(self.escalation_ladder),
            "season_finale_payoff": self.season_finale_payoff,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "concept_id": self.concept_id,
            "title": self.title,
            "equation_hook": self.equation_hook,
            "logline": self.logline,
            "why_not_generic": self.why_not_generic,
            "engine_id": self.engine_id,
            "lens_id": self.lens_id,
            "lens_family": self.lens_family,
            "authorial_prior": self.authorial_prior,
            "genre": self.genre,
            "tone_register": self.tone_register,
            "dramatic_mode": self.dramatic_mode,
            "standing_sets": list(self.standing_sets),
            "bespoke_hero_set": dict(self.bespoke_hero_set) if self.bespoke_hero_set else None,
            "on_camera_cast": list(self.on_camera_cast),
            "voice_only_cast": list(self.voice_only_cast),
            "signature_props": list(self.signature_props),
            "episode_1_hook": self.episode_1_hook,
            "escalation_ladder": dict(self.escalation_ladder),
            "season_finale_payoff": self.season_finale_payoff,
            "vertical_shorts_angle": self.vertical_shorts_angle,
            "prose_pitch": self.prose_pitch,
            "pitch_model": self.pitch_model,
            **(
                {"set_readiness_breakdown": dict(self.set_readiness_breakdown)}
                if self.set_readiness_breakdown
                else {}
            ),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SeriesConceptCard":
        clean_sets, norm_bespoke = _normalize_standing_sets(
            data.get("standing_sets"),
            data.get("bespoke_hero_set"),
        )
        return cls(
            concept_id=str(data.get("concept_id") or _slugify(str(data.get("title") or "concept"))),
            title=str(data.get("title") or "").strip(),
            equation_hook=str(data.get("equation_hook") or "").strip(),
            logline=str(data.get("logline") or "").strip(),
            why_not_generic=str(data.get("why_not_generic") or "").strip(),
            engine_id=str(data.get("engine_id") or "").strip(),
            lens_id=str(data.get("lens_id") or "").strip(),
            lens_family=str(data.get("lens_family") or "").strip(),
            authorial_prior=str(data.get("authorial_prior") or "").strip(),
            genre=str(data.get("genre") or "thriller").strip(),
            tone_register=str(data.get("tone_register") or "").strip(),
            dramatic_mode=_normalize_dramatic_mode(data.get("dramatic_mode")),
            standing_sets=clean_sets,
            bespoke_hero_set=norm_bespoke,
            on_camera_cast=_coerce_str_list(data.get("on_camera_cast")),
            voice_only_cast=_coerce_str_list(data.get("voice_only_cast")),
            signature_props=_coerce_str_list(data.get("signature_props")),
            episode_1_hook=str(data.get("episode_1_hook") or "").strip(),
            escalation_ladder=_coerce_escalation_ladder(data.get("escalation_ladder")),
            season_finale_payoff=str(data.get("season_finale_payoff") or "").strip(),
            vertical_shorts_angle=str(data.get("vertical_shorts_angle") or "").strip(),
            prose_pitch=str(data.get("prose_pitch") or "").strip(),
            pitch_model=str(data.get("pitch_model") or "").strip(),
            set_readiness_breakdown=dict(data.get("set_readiness_breakdown") or {}),
        )


@dataclass
class PitchTriageResult:
    passed: bool
    deterministic_failures: list[str] = field(default_factory=list)
    llm_checks: dict[str, bool] = field(default_factory=dict)
    notes: str = ""
    critic_rank: int | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "passed": self.passed,
            "deterministic_failures": list(self.deterministic_failures),
            "llm_checks": dict(self.llm_checks),
            "notes": self.notes,
        }
        if self.critic_rank is not None:
            out["critic_rank"] = self.critic_rank
        return out


def sample_concept_seeds(
    matrix: dict[str, Any],
    *,
    count: int = 6,
    engine: str | None = None,
    lens_family: str | None = None,
    genre: str | None = None,
    seed: int = 42,
    catalog: dict[str, Any] | None = None,
    allow_bespoke_set: bool = True,
    min_set_tier: str = "any",
    prefer_modern_sets: bool = True,
) -> list[ConceptSeed]:
    """Deterministically sample diverse (engine, dramatic_mode, lens, arena_cluster) concept seeds."""
    if min_set_tier not in VALID_MIN_TIERS:
        raise ValueError(f"Unknown min_set_tier '{min_set_tier}'; expected one of {VALID_MIN_TIERS}")
    rng = random.Random(seed)
    engines = list(matrix.get("engines") or [])
    lenses = list(matrix.get("lenses") or [])

    if engine:
        engines = [e for e in engines if e.get("engine_id") == engine]
        if not engines:
            raise ValueError(f"Unknown engine '{engine}'")
    if lens_family:
        lenses = [ln for ln in lenses if ln.get("family") == lens_family]
        if not lenses:
            raise ValueError(f"Unknown lens_family '{lens_family}'")

    sets_map = (catalog or {}).get("sets") or {}
    catalog_sets = set(sets_map.keys()) if catalog else set()
    superseded_by: dict[str, set[str]] = {}
    for sid, entry in sets_map.items():
        for old_sid in get_set_supersedes(entry):
            superseded_by.setdefault(old_sid, set()).add(sid)

    pairings: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for eng in engines:
        eid = str(eng["engine_id"])
        for ln in lenses:
            if eid in (ln.get("incompatible_engines") or []):
                continue
            resolved_genre = genre or ln.get("genre_override") or eng.get("default_genre") or "thriller"
            pairings.append((eng, {**ln, "_resolved_genre": resolved_genre}))

    if not pairings:
        raise ValueError("No compatible (engine, lens) pairings matched the requested filters.")

    rng.shuffle(pairings)
    available_modes = {str(e.get("dramatic_mode") or "epistemic_mystery") for e in engines}
    available_families = {str(x.get("family")) for x in lenses}

    selected_pairs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    used_pair_keys: set[tuple[str, str]] = set()
    used_engines: set[str] = set()
    used_modes: set[str] = set()
    used_families: set[str] = set()

    while len(selected_pairs) < count:
        picked: tuple[dict[str, Any], dict[str, Any]] | None = None
        for pass_tier in (0, 1, 2, 3):
            for eng, ln in pairings:
                pk = (str(eng["engine_id"]), str(ln["lens_id"]))
                if pk in used_pair_keys and len(used_pair_keys) < len(pairings):
                    continue
                mode = str(eng.get("dramatic_mode") or "epistemic_mystery")
                if pass_tier == 0 and (
                    eng["engine_id"] in used_engines
                    or (len(available_modes) > 1 and mode in used_modes)
                    or (len(available_families) > 1 and ln["family"] in used_families)
                ):
                    continue
                if pass_tier == 1 and (
                    eng["engine_id"] in used_engines
                    or (len(available_families) > 1 and ln["family"] in used_families)
                ):
                    continue
                if pass_tier == 2 and eng["engine_id"] in used_engines and len(used_engines) < len(engines):
                    continue
                picked = (eng, ln)
                break
            if picked is not None:
                break
        if picked is None:
            picked = pairings[len(selected_pairs) % len(pairings)]

        eng, ln = picked
        mode = str(eng.get("dramatic_mode") or "epistemic_mystery")
        used_pair_keys.add((str(eng["engine_id"]), str(ln["lens_id"])))
        used_engines.add(str(eng["engine_id"]))
        used_modes.add(mode)
        used_families.add(str(ln["family"]))
        if len(used_engines) >= len(engines):
            used_engines.clear()
        if len(used_modes) >= len(available_modes):
            used_modes.clear()
        if len(used_families) >= len(available_families):
            used_families.clear()
        selected_pairs.append((eng, ln))

    name_bank = matrix.get("character_name_bank") or {}
    first_pool = list(name_bank.get("first_names") or ["Nora", "Caleb", "Iris", "Darius"])
    last_pool = list(name_bank.get("last_names") or ["Alvarez", "Bauer", "Callahan", "Delgado"])
    rng.shuffle(first_pool)
    rng.shuffle(last_pool)
    first_cursor = 0
    last_cursor = 0

    cluster_cursors: dict[str, int] = {}
    shuffled_clusters: dict[str, list[dict[str, Any]]] = {}
    for eng in engines:
        eid = str(eng["engine_id"])
        cl_list = list(eng.get("arena_clusters") or [])
        rng.shuffle(cl_list)
        if min_set_tier != "any" and catalog_sets:
            cl_list.sort(
                key=lambda cl: sum(
                    1
                    for sid in (cl.get("catalog_sets") or [])
                    if sid in catalog_sets
                    and tier_meets_minimum(get_set_readiness_tier(sets_map.get(sid)), min_set_tier)
                )
                >= 2,
                reverse=True,
            )
        shuffled_clusters[eid] = cl_list
        cluster_cursors[eid] = 0

    seeds: list[ConceptSeed] = []
    for idx, (eng, ln) in enumerate(selected_pairs, start=1):
        eid = str(eng["engine_id"])
        clusters = shuffled_clusters.get(eid) or []
        if clusters:
            cur = cluster_cursors.get(eid, 0)
            cluster = clusters[cur % len(clusters)]
            cluster_cursors[eid] = cur + 1
            arena_id = str(cluster.get("arena_id") or "")
            arena_label = str(cluster.get("label") or arena_id)
            rec_sets = list(cluster.get("catalog_sets") or [])
            vo_roles = list(cluster.get("voice_only_roles") or eng.get("natural_voice_only_roles") or [])
            props = list(cluster.get("props") or eng.get("hero_prop_archetypes") or [])
            bespoke_ideas = list(cluster.get("bespoke_hero_set_ideas") or [])
            containment_rule = str(cluster.get("containment_rule") or eng.get("containment_rule") or "")
        else:
            arena_id = ""
            arena_label = ""
            rec_sets = list(eng.get("recommended_catalog_sets") or [])
            vo_roles = list(eng.get("natural_voice_only_roles") or [])
            props = list(eng.get("hero_prop_archetypes") or [])
            bespoke_ideas = []
            containment_rule = str(eng.get("containment_rule") or "")

        if catalog_sets:
            valid_rec = [s for s in rec_sets if s in catalog_sets]
            if valid_rec:
                rec_sets = valid_rec
            if min_set_tier != "any":
                tier_rec = [
                    s
                    for s in rec_sets
                    if tier_meets_minimum(get_set_readiness_tier(sets_map.get(s)), min_set_tier)
                ]
                if len(tier_rec) >= 2:
                    rec_sets = tier_rec
                else:
                    logger.warning(
                        "[PitchLab] Cluster '%s' has <2 sets meeting min_set_tier='%s'; falling back to all cluster sets.",
                        arena_id or eid,
                        min_set_tier,
                    )
        if prefer_modern_sets and catalog_sets:
            by_tier: dict[str, list[str]] = {"modern": [], "early_overlord": [], "legacy_procedural": []}
            for sid in rec_sets:
                t = get_set_readiness_tier(sets_map.get(sid))
                by_tier.setdefault(t, []).append(sid)
            ordered_rec: list[str] = []
            for t in ("modern", "early_overlord", "legacy_procedural"):
                bucket = list(by_tier.get(t, []))
                rng.shuffle(bucket)
                ordered_rec.extend(bucket)
            rec_sets = ordered_rec
        else:
            rng.shuffle(rec_sets)

        chosen_sets: list[str] = []
        deferred_sets: list[str] = []
        for sid in rec_sets:
            supersedes_existing = set(get_set_supersedes(sets_map.get(sid))) & set(chosen_sets)
            superseded_by_existing = superseded_by.get(sid, set()) & set(chosen_sets)
            if supersedes_existing or superseded_by_existing:
                deferred_sets.append(sid)
                continue
            chosen_sets.append(sid)
            if len(chosen_sets) >= 3:
                break
        if len(chosen_sets) < 2 and deferred_sets:
            for sid in deferred_sets:
                chosen_sets.append(sid)
                if len(chosen_sets) >= 3:
                    break
        set_descs = _catalog_set_descriptions(catalog, chosen_sets)

        rng.shuffle(vo_roles)
        rng.shuffle(props)
        rng.shuffle(bespoke_ideas)

        chosen_names: list[str] = []
        for _ in range(4):
            fn = first_pool[first_cursor % len(first_pool)]
            ln_name = last_pool[last_cursor % len(last_pool)]
            first_cursor += 1
            last_cursor += 1
            chosen_names.append(f"{fn} {ln_name}")

        prior = AUTHORIAL_PRIORS[(idx - 1 + seed) % len(AUTHORIAL_PRIORS)]
        eff_genre = str(genre or ln.get("_resolved_genre") or eng.get("default_genre") or "thriller")
        dramatic_mode = str(eng.get("dramatic_mode") or "epistemic_mystery")

        seeds.append(
            ConceptSeed(
                seed_id=f"SEED_{idx:02d}",
                engine_id=eid,
                engine_label=str(eng["label"]),
                lens_id=str(ln["lens_id"]),
                lens_family=str(ln["family"]),
                lens_label=str(ln["label"]),
                authorial_prior=prior,
                genre=eff_genre,
                tone_register=str(ln.get("tone_register") or "taut_thriller"),
                arena_id=arena_id,
                arena_label=arena_label,
                dramatic_mode=dramatic_mode,
                suggested_catalog_sets=chosen_sets,
                set_descriptions=set_descs,
                suggested_voice_only_roles=vo_roles[:2],
                suggested_props=props[:3],
                suggested_character_names=chosen_names,
                allow_bespoke_set=allow_bespoke_set,
                bespoke_hero_set_ideas=bespoke_ideas[:2] if allow_bespoke_set else [],
                containment_rule=containment_rule,
                three_second_frame=str(eng.get("three_second_frame") or ""),
                twist_rule=str(ln.get("twist_rule") or ""),
            )
        )
    return seeds


def run_deterministic_triage(
    card: SeriesConceptCard,
    *,
    catalog: dict[str, Any] | None = None,
    max_bespoke_sets: int = 1,
    banned_names: list[str] | None = None,
    fail_on_offscreen_banned_names: bool = False,
    min_set_tier: str = "any",
    max_overlord_builds: int | None = None,
) -> list[str]:
    """Enforce hard bottle-series producibility, 2+1 catalog/bespoke policy, and white-space invariants."""
    if min_set_tier not in VALID_MIN_TIERS:
        raise ValueError(f"Unknown min_set_tier '{min_set_tier}'; expected one of {VALID_MIN_TIERS}")
    failures: list[str] = []
    if not card.title:
        failures.append("MISSING_TITLE")
    elif _PLACEHOLDER_TITLE_RE.match(card.title.strip()):
        failures.append(f"PLACEHOLDER_TITLE ({card.title.strip()})")
    if not card.equation_hook:
        failures.append("MISSING_EQUATION_HOOK")
    elif _PLACEHOLDER_HOOK_RHS_RE.search(card.equation_hook.strip()):
        failures.append("PLACEHOLDER_EQUATION_HOOK")
    if not card.logline:
        failures.append("MISSING_LOGLINE")
    if not card.why_not_generic:
        failures.append("MISSING_WHY_NOT_GENERIC")
    if not card.episode_1_hook:
        failures.append("MISSING_EPISODE_1_HOOK")
    if not card.season_finale_payoff:
        failures.append("MISSING_FINALE_PAYOFF")
    if not card.standing_sets:
        failures.append("MISSING_STANDING_SETS")
    else:
        if len(card.standing_sets) < 2:
            failures.append(f"TOO_FEW_SETS ({len(card.standing_sets)} < 2)")
        if len(card.standing_sets) > 4:
            failures.append(f"TOO_MANY_SETS ({len(card.standing_sets)} > 4)")
        cat_sets = (catalog or {}).get("sets") or {}
        if cat_sets:
            cat_keys = set(cat_sets.keys())
            in_catalog = [s for s in card.standing_sets if s in cat_keys]
            bespoke = [s for s in card.standing_sets if s not in cat_keys]
            if len(in_catalog) < 2:
                failures.append(f"TOO_FEW_CATALOG_SETS ({len(in_catalog)} < 2)")
            if len(bespoke) > max_bespoke_sets:
                failures.append(
                    f"TOO_MANY_BESPOKE_SETS ({len(bespoke)} > {max_bespoke_sets}: {bespoke})"
                )
            if min_set_tier != "any":
                failing_tier = [
                    f"{s}:{get_set_readiness_tier(cat_sets.get(s))}"
                    for s in in_catalog
                    if not tier_meets_minimum(get_set_readiness_tier(cat_sets.get(s)), min_set_tier)
                ]
                if failing_tier:
                    failures.append(
                        f"SET_BELOW_MIN_TIER (min={min_set_tier}, failing={failing_tier})"
                    )
        if max_overlord_builds is not None:
            bespoke_id = (
                card.bespoke_hero_set.get("set_id")
                if isinstance(card.bespoke_hero_set, dict)
                else None
            )
            readiness = summarize_sets_readiness(card.standing_sets, catalog, bespoke_set_id=bespoke_id)
            est_builds = int(readiness.get("estimated_overlord_builds", 0))
            if est_builds > max_overlord_builds:
                failures.append(
                    f"TOO_MANY_OVERLORD_BUILDS ({est_builds} > {max_overlord_builds})"
                )

    if not card.on_camera_cast:
        failures.append("MISSING_ON_CAMERA_CAST")
    elif len(card.on_camera_cast) > 4:
        failures.append(f"TOO_MANY_ON_CAMERA_CAST ({len(card.on_camera_cast)} > 4)")

    if banned_names:
        cast_hits = _find_banned_names(" ".join(card.on_camera_cast), banned_names)
        if cast_hits:
            failures.append(f"BANNED_CLICHE_NAME_CAST ({', '.join(cast_hits)})")
        if fail_on_offscreen_banned_names:
            off_blob = " ".join(
                [
                    card.title,
                    card.logline,
                    card.episode_1_hook,
                    card.season_finale_payoff,
                    *card.voice_only_cast,
                    *card.escalation_ladder.values(),
                ]
            )
            off_hits = _find_banned_names(off_blob, banned_names)
            if off_hits:
                failures.append(f"BANNED_CLICHE_NAME_OFFSCREEN ({', '.join(off_hits)})")

    blob = " ".join(
        [
            card.title,
            card.equation_hook,
            card.logline,
            card.why_not_generic,
            card.episode_1_hook,
            card.season_finale_payoff,
            card.prose_pitch,
        ]
    )
    if _SPRAWL_BLOAT_RE.search(blob):
        failures.append("SPRAWL_OR_ACTION_BLOAT")
    if card.prose_pitch.strip() and _is_truncated_prose_pitch(card.prose_pitch):
        failures.append("TRUNCATED_PROSE_PITCH")
    return failures


def resolve_pitch_seed(seed: int | str | None) -> int:
    """Resolve an explicit int seed or 'random' / None into a concrete integer seed."""
    if seed is None:
        return random.SystemRandom().randint(1, 999_999)
    if isinstance(seed, str):
        cleaned = seed.strip().lower()
        if not cleaned or cleaned == "random":
            return random.SystemRandom().randint(1, 999_999)
        return int(cleaned)
    return int(seed)


class SeriesPitchLab:
    """Prose-first hybrid pitch generator, adversarial triage/diversity filter, and MMR selector."""

    def __init__(
        self,
        plan_router: ModelRouter | list[ModelRouter],
        fast_router: ModelRouter | None = None,
        *,
        critic_router: ModelRouter | None = None,
        punchup_router: ModelRouter | None = None,
        embed_router: ModelRouter | None = None,
        catalog_path: str | Path | None = None,
        matrix_path: str | Path | None = None,
    ) -> None:
        if isinstance(plan_router, (list, tuple)):
            if not plan_router:
                raise ValueError("plan_router list must not be empty.")
            self.plan_routers: list[ModelRouter] = list(plan_router)
        else:
            self.plan_routers = [plan_router]
        self.plan_router = self.plan_routers[0]
        self.fast_router = fast_router or self.plan_router
        self._explicit_critic: bool = critic_router is not None
        self.critic_router = critic_router or self.fast_router
        self.punchup_router = punchup_router
        self.embed_router = embed_router or self.plan_router
        self.matrix = load_series_matrix(matrix_path)
        self.catalog: dict[str, Any] = {}
        if catalog_path and Path(catalog_path).exists():
            self.catalog = json.loads(Path(catalog_path).read_text(encoding="utf-8"))

    def _build_prose_packet(
        self,
        s: ConceptSeed,
        *,
        banned: str,
        banned_names: str,
        max_bespoke_sets: int,
        all_catalog_ids: list[str] | None = None,
    ) -> PromptPacket:
        mode_guidance = _MODE_PITCH_GUIDANCE.get(
            s.dramatic_mode,
            _MODE_PITCH_GUIDANCE["epistemic_mystery"],
        )
        set_lines = [
            f"  - `{sid}`: {s.set_descriptions[sid]}" if sid in s.set_descriptions else f"  - `{sid}`"
            for sid in s.suggested_catalog_sets
        ]
        sets_block = "\n".join(set_lines) if set_lines else f"  - {s.suggested_catalog_sets}"
        if max_bespoke_sets > 0:
            bespoke_note = (
                "SET BUDGET (2+1 Policy): Anchor on AT LEAST 2 of the catalog rooms listed below (respecting their "
                "physical layout descriptions). You may optionally add AT MOST 1 bespoke interior hero room "
                "(formatted `new:<snake_case_id>` + 1-sentence visual brief) ONLY if it sharply elevates the world"
                + (
                    f" (optional ideas: {s.bespoke_hero_set_ideas})."
                    if s.bespoke_hero_set_ideas
                    else "."
                )
            )
            if all_catalog_ids:
                bespoke_note += (
                    " NEVER invent a `new:` room that duplicates an existing catalog set or embeds a character's "
                    "name (e.g., use `police_viewing_room` not `new:precinct_viewing_room`, `apartment_loft` not "
                    "`new:colin_loft`). Existing catalog IDs: "
                    + ", ".join(all_catalog_ids)
                    + "."
                )
        else:
            bespoke_note = (
                "SET BUDGET (Catalog-Only): Stage strictly inside 2-3 of the existing catalog rooms listed below, "
                "respecting their exact physical descriptions."
            )

        return PromptPacket(
            stable_prefix=(
                "SYSTEM: You are a veteran showrunner pitching a contained 6-episode limited series built for "
                "3D standing-set production (<=4 interior sets, <=4 on_camera leads + 1-3 voice_only remote roles).\n"
                "Apply the 'Familiar Frame + Unexpected Lens = White-Space Hook' rule: one half stays grounded "
                "and cost-controlled, while the unexpected lens delivers the buzz, human friction, and retention.\n"
                "NEVER pitch vague abstractions or repetitive clue-checking loops; every episode must force "
                "concrete choices and irreversible power flips.\n"
                f"BANNED ANTI-PATTERNS: {banned}\n"
                f"BANNED CLICHE NAMES (NEVER use these — not even for off-screen victims, relatives, or callers): {banned_names}\n"
                "TITLE RULE: Never put a person's name in the show title unless that exact name is in your assigned on-camera cast."
            ),
            dynamic_suffix=(
                f"Seed {s.seed_id} | Authorial Prior: {s.authorial_prior} | Dramatic Mode: {s.dramatic_mode}\n"
                f"Mode Engine Guidance: {mode_guidance}\n"
                f"Familiar Engine ({s.engine_id}): {s.engine_label} — {s.three_second_frame}\n"
                f"Unexpected Lens ({s.lens_family}/{s.lens_id}): {s.lens_label} — {s.twist_rule}\n"
                f"Arena Cluster ({s.arena_id}): {s.arena_label}\n"
                f"Genre: {s.genre} | Tone Register: {s.tone_register}\n"
                f"Containment Rule: {s.containment_rule}\n"
                f"{bespoke_note}\n"
                f"Catalog Standing Sets (physical reality):\n{sets_block}\n"
                f"Assigned Character Names (USE THESE EXACT NAMES for your <=4 on-camera leads): {s.suggested_character_names}\n"
                f"Natural voice_only Roles: {s.suggested_voice_only_roles}\n"
                f"Optional Prop Inspiration (use 1-2 only if organic, or invent sharper ones): {s.suggested_props}\n\n"
                "Open with an original evocative show title (NEVER a template heading like 'The White-Space Hook' or "
                "'Working Title'), then write a vivid, specific showrunner pitch (220-320 words) using the assigned "
                "character names and an explicit two-part hook equation (replace 'White-Space Hook' after '=' with the "
                "actual concrete series hook; no literal square brackets). Clearly establish:\n"
                "1) Pre-existing character faultlines & leverage among the 4 leads (why each belongs in these rooms),\n"
                "2) Episode 1's opening detonation,\n"
                "3) How Episodes 2-5 irreversibly flip power (never repeating the same clue check) and Episode 6's human cost."
            ),
            purpose="pitch_prose",
            tier=ModelTier.FRONTIER.value,
            response_json=False,
            temperature=0.9,
            max_output_tokens=4096,
            metadata=s.to_dict(),
        )

    def generate_slate(
        self,
        *,
        count: int = 6,
        engine: str | None = None,
        lens_family: str | None = None,
        genre: str | None = None,
        seed: int | str | None = 42,
        similarity_penalty: float = 0.70,
        max_keep: int | None = None,
        oversample: float = 1.0,
        max_bespoke_sets: int = 1,
        enable_punchup: bool = False,
        min_set_tier: str = "any",
        max_overlord_builds: int | None = None,
    ) -> dict[str, Any]:
        resolved_seed = resolve_pitch_seed(seed)
        candidate_count = max(count, int(math.ceil(count * max(1.0, float(oversample)))))
        target_keep = min(candidate_count, max_keep) if max_keep is not None else count

        seeds = sample_concept_seeds(
            self.matrix,
            count=candidate_count,
            engine=engine,
            lens_family=lens_family,
            genre=genre,
            seed=resolved_seed,
            catalog=self.catalog,
            allow_bespoke_set=max_bespoke_sets > 0,
            min_set_tier=min_set_tier,
        )
        banned = "; ".join(self.matrix.get("banned_antipatterns") or [])
        banned_names_list = list((self.matrix.get("character_name_bank") or {}).get("banned_cliche_names") or [])
        banned_names = ", ".join(banned_names_list)
        all_catalog_ids = sorted(((self.catalog or {}).get("sets") or {}).keys())
        catalog_ids_line = ", ".join(all_catalog_ids)

        # Pass 1: Prose-first showrunner pitch (parallel across distinct remote plan_routers, local serialized)
        prose_packets = [
            self._build_prose_packet(
                s,
                banned=banned,
                banned_names=banned_names,
                max_bespoke_sets=max_bespoke_sets,
                all_catalog_ids=all_catalog_ids,
            )
            for s in seeds
        ]
        router_groups: dict[int, tuple[ModelRouter, list[int]]] = {}
        for i in range(len(prose_packets)):
            router = self.plan_routers[i % len(self.plan_routers)]
            rid = id(router)
            if rid not in router_groups:
                router_groups[rid] = (router, [])
            router_groups[rid][1].append(i)

        logger.info(
            "[PitchLab] Generating %d prose pitches across %d model(s) (target_keep=%d, seed=%d)...",
            len(prose_packets),
            len(self.plan_routers),
            target_keep,
            resolved_seed,
        )
        prose_texts: list[str] = [""] * len(prose_packets)
        prose_finish_reasons: list[str] = [""] * len(prose_packets)
        pitch_models: list[str] = [""] * len(prose_packets)
        remote_groups = [(r, idxs) for r, idxs in router_groups.values() if not _is_local_gpu_router(r)]
        local_groups = [(r, idxs) for r, idxs in router_groups.values() if _is_local_gpu_router(r)]

        def _run_pass1_group(router: ModelRouter, idx_list: list[int]) -> tuple[list[int], str, list[Any]]:
            label = _router_label(router, ModelTier.FRONTIER.value)
            sub_packets = [prose_packets[i] for i in idx_list]
            sub_resps = router.call_batch(sub_packets, max_sync_workers=4)
            return idx_list, label, sub_resps

        if len(remote_groups) > 1:
            with ThreadPoolExecutor(max_workers=len(remote_groups)) as pool:
                futs = [pool.submit(_run_pass1_group, r, idxs) for r, idxs in remote_groups]
                for fut in futs:
                    idx_list, label, sub_resps = fut.result()
                    for orig_i, resp in zip(idx_list, sub_resps):
                        prose_texts[orig_i] = resp.text.strip()
                        prose_finish_reasons[orig_i] = str(getattr(resp, "finish_reason", "") or "")
                        pitch_models[orig_i] = f"{resp.provider}:{resp.model}" if resp.model else label
        elif len(remote_groups) == 1:
            idx_list, label, sub_resps = _run_pass1_group(*remote_groups[0])
            for orig_i, resp in zip(idx_list, sub_resps):
                prose_texts[orig_i] = resp.text.strip()
                prose_finish_reasons[orig_i] = str(getattr(resp, "finish_reason", "") or "")
                pitch_models[orig_i] = f"{resp.provider}:{resp.model}" if resp.model else label

        for router, idx_list in local_groups:
            _, label, sub_resps = _run_pass1_group(router, idx_list)
            for orig_i, resp in zip(idx_list, sub_resps):
                prose_texts[orig_i] = resp.text.strip()
                prose_finish_reasons[orig_i] = str(getattr(resp, "finish_reason", "") or "")
                pitch_models[orig_i] = f"{resp.provider}:{resp.model}" if resp.model else label

        dropped_records: list[dict[str, Any]] = []
        convert_items: list[tuple[int, ConceptSeed, str, str]] = []
        for orig_idx, (s, prose, p_finish, p_model) in enumerate(
            zip(seeds, prose_texts, prose_finish_reasons, pitch_models), start=1
        ):
            is_empty = not prose.strip()
            is_truncated = (not is_empty) and (
                p_finish.strip().lower() in {"max_tokens", "length"} or _is_truncated_prose_pitch(prose)
            )
            if is_empty or is_truncated:
                fail_code = "EMPTY_PROSE_PITCH" if is_empty else "TRUNCATED_PROSE_PITCH"
                note_msg = (
                    f"Pass 1 model '{p_model}' returned empty prose pitch."
                    if is_empty
                    else f"Pass 1 model '{p_model}' returned truncated prose pitch (finish={p_finish or 'unknown'}, chars={len(prose)})."
                )
                logger.warning(
                    "[PitchLab] Dropping %s (%s): %s",
                    s.seed_id,
                    p_model or "unknown",
                    note_msg,
                )
                bad_card = SeriesConceptCard(
                    concept_id=_slugify(f"{orig_idx:02d}_{s.engine_id}_{s.lens_id}", fallback=f"concept_{orig_idx:02d}"),
                    title="",
                    equation_hook="",
                    logline="",
                    why_not_generic="",
                    engine_id=s.engine_id,
                    lens_id=s.lens_id,
                    lens_family=s.lens_family,
                    authorial_prior=s.authorial_prior,
                    genre=s.genre,
                    tone_register=s.tone_register,
                    dramatic_mode=s.dramatic_mode,
                    standing_sets=list(s.suggested_catalog_sets[:3]),
                    prose_pitch=prose,
                    pitch_model=p_model,
                    set_readiness_breakdown=summarize_sets_readiness(
                        list(s.suggested_catalog_sets[:3]),
                        self.catalog or None,
                    ),
                )
                dropped_records.append(
                    {
                        "concept": bad_card.to_dict(),
                        "triage": PitchTriageResult(
                            passed=False,
                            deterministic_failures=[fail_code],
                            llm_checks={},
                            notes=note_msg,
                        ).to_dict(),
                    }
                )
                continue
            convert_items.append((orig_idx, s, prose, p_model))

        # Pass 2: Structured SeriesConceptCard conversion (reasoning fields first!)
        bespoke_schema_rule = (
            "- `standing_sets`: list of 2-4 interior set IDs (AT LEAST 2 catalog set IDs from the seed, plus AT MOST 1 "
            "`new:<snake_case_id>` bespoke hero set if the pitch introduces a custom room).\n"
            "- `bespoke_hero_set`: null if only catalog sets are used, else `{set_id: str, description: str}`.\n"
            + (
                f"- NEVER invent a `new:` bespoke set when an existing catalog room fits or using a character's name. "
                f"Existing catalog set IDs: {catalog_ids_line}.\n"
                if catalog_ids_line
                else ""
            )
            if max_bespoke_sets > 0
            else "- `standing_sets`: list of 2-4 existing catalog set IDs (NO bespoke `new:` sets).\n"
            "- `bespoke_hero_set`: null.\n"
        )
        convert_packets = [
            PromptPacket(
                stable_prefix=(
                    "SYSTEM: Convert a showrunner prose pitch into a strictly producible bottle-series Concept Card JSON.\n"
                    "Constraints:\n"
                    f"{bespoke_schema_rule}"
                    "- `title`: original evocative series title (NEVER a template heading like 'The White-Space Hook' or "
                    "'Working Title', and NEVER name a character absent from `on_camera_cast`).\n"
                    "- `on_camera_cast`: list of <=4 concise character labels ('FULL NAME - role'), preserving the assigned names.\n"
                    "- `voice_only_cast`: list of 1-3 off-screen remote roles ('ROLE - phone/intercom/PA').\n"
                    f"- NEVER use banned cliché names ({banned_names}) anywhere in cast or off-screen mentions.\n"
                    "- `equation_hook`: explicit '<Concrete Familiar Frame> + <Concrete Unexpected Lens> = <Concrete Series Hook>' "
                    "line replacing ALL THREE parts with the pitch's actual frame, lens, and hook (NEVER write the literal "
                    "words 'Familiar Frame', 'Unexpected Lens', or 'white-space hook'; no square brackets).\n"
                    "- `escalation_ladder`: `{ep1_detonation, ep3_power_flip, ep6_cost}` concrete shifts (no repeated clues).\n"
                    "Return JSON with reasoning first: {why_not_generic, equation_hook, title, dramatic_mode, logline, "
                    "standing_sets, bespoke_hero_set, on_camera_cast, voice_only_cast, signature_props, episode_1_hook, "
                    "escalation_ladder, season_finale_payoff, vertical_shorts_angle}."
                ),
                dynamic_suffix=(
                    f"Seed Metadata: {json.dumps(s.to_dict())}\n\n"
                    f"Prose Pitch:\n{prose}"
                ),
                purpose="pitch_convert",
                tier=ModelTier.WORKHORSE.value,
                response_json=True,
                temperature=0.2,
                max_output_tokens=2048,
                thinking_budget=1024,
                metadata={**s.to_dict(), "prose_pitch": prose},
            )
            for _orig_idx, s, prose, _p_model in convert_items
        ]
        convert_resps = []
        if convert_packets:
            logger.info("[PitchLab] Converting %d prose pitches into SeriesConceptCards...", len(convert_packets))
            convert_resps = self.fast_router.call_batch(convert_packets, max_sync_workers=4)

        cards: list[SeriesConceptCard] = []
        for (orig_idx, s, prose, p_model), resp in zip(convert_items, convert_resps):
            raw = dict(resp.raw_json or {})
            title = str(raw.get("title") or f"{s.engine_id.replace('_', ' ').title()} {orig_idx}").strip()
            cid = _slugify(f"{orig_idx:02d}_{title}", fallback=f"concept_{orig_idx:02d}")
            raw_eq = str(raw.get("equation_hook") or f"{s.engine_label} + {s.lens_label}").strip()
            norm_sets, norm_bespoke = _normalize_standing_sets(
                raw.get("standing_sets") or list(s.suggested_catalog_sets[:3]),
                raw.get("bespoke_hero_set"),
                self.catalog or None,
            )
            if max_bespoke_sets == 0:
                norm_bespoke = None
            readiness_bd = summarize_sets_readiness(
                norm_sets,
                self.catalog or None,
                bespoke_set_id=norm_bespoke.get("set_id") if isinstance(norm_bespoke, dict) else None,
            )
            cards.append(
                SeriesConceptCard(
                    concept_id=cid,
                    title=title,
                    equation_hook=_clean_equation_hook(
                        raw_eq,
                        engine_label=s.engine_label,
                        lens_label=s.lens_label,
                    ),
                    logline=str(raw.get("logline") or "").strip(),
                    why_not_generic=str(raw.get("why_not_generic") or "").strip(),
                    engine_id=s.engine_id,
                    lens_id=s.lens_id,
                    lens_family=s.lens_family,
                    authorial_prior=s.authorial_prior,
                    genre=str(raw.get("genre") or s.genre).strip(),
                    tone_register=str(raw.get("tone_register") or s.tone_register).strip(),
                    dramatic_mode=_normalize_dramatic_mode(raw.get("dramatic_mode"), fallback=s.dramatic_mode),
                    standing_sets=norm_sets,
                    bespoke_hero_set=norm_bespoke,
                    on_camera_cast=_coerce_cast_list(
                        raw.get("on_camera_cast") or raw.get("cast") or raw.get("characters"),
                        fallback_names=s.suggested_character_names,
                        prose=prose,
                    ),
                    voice_only_cast=_coerce_str_list(raw.get("voice_only_cast")),
                    signature_props=_coerce_str_list(raw.get("signature_props")) or list(s.suggested_props[:3]),
                    episode_1_hook=str(raw.get("episode_1_hook") or "").strip(),
                    escalation_ladder=_coerce_escalation_ladder(raw.get("escalation_ladder")),
                    season_finale_payoff=str(raw.get("season_finale_payoff") or "").strip(),
                    vertical_shorts_angle=str(raw.get("vertical_shorts_angle") or "").strip(),
                    prose_pitch=prose,
                    pitch_model=p_model,
                    set_readiness_breakdown=readiness_bd,
                )
            )

        # Pass 3: Deterministic 2+1 check + Optional nimble pre-gate + Adversarial Critic Triage
        will_punchup = bool(enable_punchup or self.punchup_router is not None)
        det_failures_list = [
            run_deterministic_triage(
                c,
                catalog=self.catalog or None,
                max_bespoke_sets=max_bespoke_sets,
                banned_names=banned_names_list,
                fail_on_offscreen_banned_names=not will_punchup,
                min_set_tier=min_set_tier,
                max_overlord_builds=max_overlord_builds,
            )
            for c in cards
        ]
        llm_checks_list: list[dict[str, bool]] = [{} for _ in cards]
        llm_notes_list: list[str] = ["" for _ in cards]

        det_ok_indices = [i for i, errs in enumerate(det_failures_list) if not errs]
        if det_ok_indices:
            use_pure_decision = (
                not self._explicit_critic
                and self.critic_router is self.fast_router
                and self.fast_router.supports_native_decision(ModelTier.DECISION.value)
            )
            if use_pure_decision:
                for idx in det_ok_indices:
                    c = cards[idx]
                    dec = self.fast_router.decide(
                        state={
                            "title": c.title,
                            "equation_hook": c.equation_hook,
                            "logline": c.logline,
                            "why_not_generic": c.why_not_generic,
                            "standing_sets": c.standing_sets,
                            "on_camera_cast": c.on_camera_cast,
                            "voice_only_cast": c.voice_only_cast,
                        },
                        questions={
                            "legible_in_3s": {
                                "type": "noul",
                                "instructions": "Is the premise's familiar streaming engine immediately legible in 3 seconds?",
                                "criteria": {"true": "Clear 3-second hook", "false": "Confusing or muddled"},
                            },
                            "non_generic_lens": {
                                "type": "noul",
                                "instructions": "Does the unexpected lens genuinely transform the premise rather than being a straight generic procedural?",
                                "criteria": {"true": "Distinct twist/lens", "false": "Generic straight procedural"},
                            },
                            "sustainable_30_chapters": {
                                "type": "noul",
                                "instructions": "Can this conflict sustain 6 episodes (30 two-minute reversal beats)?",
                                "criteria": {"true": "Rich multi-episode reversals", "false": "One-joke or thin"},
                            },
                            "bottle_pipeline_fit": {
                                "type": "noul",
                                "instructions": "Does it stay cleanly staged inside <=4 standing sets (including pre-built catalog porch/semi-exterior sets) and <=4 on-camera characters?",
                                "criteria": {"true": "Contained standing-set bottle", "false": "Requires unbuilt open-world exteriors/crowds/stunts"},
                            },
                        },
                        purpose="pitch_triage",
                        tier=ModelTier.DECISION.value,
                    )
                    checks = {
                        k: float((dec.answers.get(k) or {}).get("noul", 0.0)) >= 0.5
                        for k in ("legible_in_3s", "non_generic_lens", "sustainable_30_chapters", "bottle_pipeline_fit")
                    }
                    llm_checks_list[idx] = checks
                    llm_notes_list[idx] = "Evaluated via native System One decision gate"
            else:
                critic_indices = list(det_ok_indices)
                # Optional $0 local nimble pre-gate when a separate critic_router is configured
                if (
                    self.critic_router is not self.fast_router
                    and self.fast_router.supports_native_decision(ModelTier.DECISION.value)
                ):
                    pre_ok: list[int] = []
                    for idx in critic_indices:
                        c = cards[idx]
                        dec = self.fast_router.decide(
                            state={
                                "title": c.title,
                                "logline": c.logline,
                                "standing_sets": c.standing_sets,
                                "on_camera_cast": c.on_camera_cast,
                            },
                            questions={
                                "bottle_pipeline_fit": {
                                    "type": "noul",
                                    "instructions": "Does this concept fit cleanly inside <=4 standing sets (including pre-built catalog porch/semi-exterior sets) and <=4 on-camera characters?",
                                    "criteria": {"true": "Contained standing-set bottle", "false": "Requires unbuilt open-world exteriors/crowds/stunts"},
                                }
                            },
                            purpose="pitch_triage_pregate",
                            tier=ModelTier.DECISION.value,
                        )
                        fit = float((dec.answers.get("bottle_pipeline_fit") or {}).get("noul", 0.0)) >= 0.5
                        if fit:
                            pre_ok.append(idx)
                        else:
                            llm_checks_list[idx] = {"bottle_pipeline_fit": False}
                            llm_notes_list[idx] = "Rejected by local System One bottle-fit pre-gate."
                    critic_indices = pre_ok

                if critic_indices:
                    triage_packets = []
                    for idx in critic_indices:
                        c = cards[idx]
                        set_descs = _catalog_set_descriptions(self.catalog, c.standing_sets)
                        triage_packets.append(
                            PromptPacket(
                                stable_prefix=(
                                    "SYSTEM: You are a development executive auditing early 1-page bottle-series PITCH CARDS "
                                    "(not finished 30-scene bibles) to decide which premises merit Phase A development.\n"
                                    "FORMAT DEFINITION: Every bottle series is a CLOSED 6-EPISODE LIMITED SERIES "
                                    "(6 episodes x 5 two-minute chapters = 30 chapters total; ~60-72 min total runtime). "
                                    "A definitive Episode 6 ending is REQUIRED—NEVER fail a pitch for ending at Episode 6 "
                                    "or for not being an ongoing 30-episode serial.\n"
                                    "Do NOT assign 1-10 entertainment scores; enforce 6 binary pass/fail invariants.\n"
                                    "Calibrate strictly to the 1-page pitch stage:\n"
                                    "- Do NOT fail a pitch merely because its 3-beat escalation_ladder summarizes milestone shifts "
                                    "rather than detailing all 30 chapters, or because minor staging logistics (door adjacency, "
                                    "off-screen staff, transit timing) will be solved in Phase A.\n"
                                    "- `sustainable_30_chapters` (= 6 episodes x 5 two-minute chapters = 30 chapters total): "
                                    "true if the core conflict, character faultlines, and milestone shifts plausibly fuel "
                                    "6 escalating episodes ending cleanly in Episode 6; false ONLY if it is a one-joke premise, "
                                    "resolves completely in Episode 1, or passively repeats one single clue/timestamp check.\n"
                                    "- `bottle_pipeline_fit`: true if the 6-episode story stays contained inside <=4 standing sets "
                                    "(any set listed in EXISTING CATALOG SET IDS—including semi-exterior/porch catalog sets like "
                                    "`front_porch_driveway`—is a valid pre-built standing set; NEVER fail a pitch for using a "
                                    "catalog standing set as an 'exterior') and <=4 on-camera leads (+ optional voice-only roles) "
                                    "without requiring unbuilt open-world exteriors, crowds, or action stunts (NEVER fail this for "
                                    "ending at Episode 6).\n"
                                    "- `spatial_and_cast_plausibility`: true if the 2-4 rooms form a coherent world and the 4 leads "
                                    "have believable dramatic reasons to cross paths; false ONLY for glaring physical/asset "
                                    "contradictions (e.g., pitching a 3-3 commercial airliner as a luxury private jet, cramming "
                                    "unrelated hospital+TV props together, relying on major unlisted locations not in `standing_sets`, "
                                    "dropping an unexplained stranger into a private home, inventing a `bespoke_hero_set` that "
                                    "merely renames/duplicates an existing catalog set, or naming a character in `title` who is "
                                    "absent from `on_camera_cast` without flagging it).\n"
                                    "- `cliche_twist_free`: false if it relies on a banned cliché twist (hot-mic confession, "
                                    "simulation/test-subject/hidden-recruitment-test reveal, unfilmable 'walls overwrite them').\n"
                                    + (
                                        f"EXISTING CATALOG SET IDS: {catalog_ids_line}\n"
                                        if catalog_ids_line
                                        else ""
                                    )
                                    + f"BANNED ANTI-PATTERNS: {banned}"
                                ),
                                dynamic_suffix=(
                                    f"Catalog Set Physical Descriptions: {json.dumps(set_descs)}\n"
                                    f"Concept Card:\n{json.dumps(c.to_dict(), indent=2)}\n\n"
                                    "Return JSON with critique_summary FIRST: "
                                    "{critique_summary: str, legible_in_3s: bool, non_generic_lens: bool, "
                                    "sustainable_30_chapters: bool, bottle_pipeline_fit: bool, "
                                    "spatial_and_cast_plausibility: bool, cliche_twist_free: bool, notes: str}."
                                ),
                                purpose="pitch_triage",
                                tier=ModelTier.FAST.value,
                                response_json=True,
                                temperature=0.0,
                                max_output_tokens=1536,
                                thinking_budget=1024,
                                metadata={"concept_id": c.concept_id},
                            )
                        )
                    triage_resps = self.critic_router.call_batch(triage_packets, max_sync_workers=4)
                    for idx, resp in zip(critic_indices, triage_resps):
                        raw_t = dict(resp.raw_json or {})
                        checks = {
                            "legible_in_3s": bool(raw_t.get("legible_in_3s", False)),
                            "non_generic_lens": bool(raw_t.get("non_generic_lens", False)),
                            "sustainable_30_chapters": bool(raw_t.get("sustainable_30_chapters", False)),
                            "bottle_pipeline_fit": bool(raw_t.get("bottle_pipeline_fit", False)),
                        }
                        if "spatial_and_cast_plausibility" in raw_t:
                            checks["spatial_and_cast_plausibility"] = bool(raw_t["spatial_and_cast_plausibility"])
                        if "cliche_twist_free" in raw_t:
                            checks["cliche_twist_free"] = bool(raw_t["cliche_twist_free"])
                        llm_checks_list[idx] = checks
                        note_parts = [
                            str(raw_t.get("critique_summary") or "").strip(),
                            str(raw_t.get("notes") or "").strip(),
                        ]
                        llm_notes_list[idx] = " | ".join(p for p in note_parts if p)

        passing_records: list[tuple[SeriesConceptCard, PitchTriageResult]] = []
        for card, det_errs, checks, notes in zip(cards, det_failures_list, llm_checks_list, llm_notes_list):
            if will_punchup and banned_names_list and not det_errs:
                off_blob = " ".join(
                    [
                        card.title,
                        card.logline,
                        card.episode_1_hook,
                        card.season_finale_payoff,
                        *card.voice_only_cast,
                        *card.escalation_ladder.values(),
                    ]
                )
                off_hits = _find_banned_names(off_blob, banned_names_list)
                if off_hits:
                    rename_note = (
                        f"MANDATORY RENAME: Replace banned cliché name(s) {off_hits} in off-screen/prose mentions "
                        "with fresh ordinary names."
                    )
                    notes = f"{notes} | {rename_note}" if notes else rename_note
            llm_ok = bool(checks) and all(checks.values())
            passed = (not det_errs) and llm_ok
            triage = PitchTriageResult(
                passed=passed,
                deterministic_failures=det_errs,
                llm_checks=checks,
                notes=notes,
            )
            if passed:
                passing_records.append((card, triage))
            else:
                dropped_records.append({"concept": card.to_dict(), "triage": triage.to_dict()})

        # Pass 3.5: Intra-slate plot-skeleton diversity critic + quality ranking
        rank_score_by_id: dict[str, float] = {}
        if len(passing_records) >= 2:
            slate_summaries = [
                {
                    "concept_id": c.concept_id,
                    "title": c.title,
                    "dramatic_mode": c.dramatic_mode,
                    "equation_hook": c.equation_hook,
                    "logline": c.logline,
                    "episode_1_hook": c.episode_1_hook,
                    "escalation_ladder": c.escalation_ladder,
                    "season_finale_payoff": c.season_finale_payoff,
                    "triage_notes": (t.notes or "")[:240],
                }
                for c, t in passing_records
            ]
            div_resp = self.critic_router.call(
                PromptPacket(
                    stable_prefix=(
                        "SYSTEM: You are auditing a slate of passing series pitches for hidden plot-skeleton clones AND ranking quality.\n"
                        "Compare ALL candidates side-by-side. Flag concepts that share the SAME core dramatic skeleton, "
                        "forensic gimmick, or ending crutch (for example: two concepts both ending in a hot-mic confession, "
                        "two concepts both hinging on doctored archival tape timestamps, or two identical document-forgery cover-ups).\n"
                        "Only group genuine structural clones; keep distinct dramatic engines separate.\n"
                        "Also rank ALL non-cloned concepts from strongest to weakest in `ranked_ids` based on 3-second hook clarity, "
                        "dramatic escalation teeth, causal tightness, and bottle producibility."
                    ),
                    dynamic_suffix=(
                        f"Candidates:\n{json.dumps(slate_summaries, indent=2)}\n\n"
                        "Return JSON: {clone_groups: [{keep_id: str, drop_ids: [str], shared_skeleton: str}], "
                        "ranked_ids: [str], notes: str}."
                    ),
                    purpose="pitch_diversity",
                    tier=ModelTier.FAST.value,
                    response_json=True,
                    temperature=0.0,
                    max_output_tokens=4096,
                    thinking_budget=1024,
                    metadata={"candidate_count": len(passing_records)},
                )
            )
            div_raw = dict(div_resp.raw_json or {})
            valid_ids = {c.concept_id for c, _ in passing_records}
            drop_reasons: dict[str, str] = {}
            for grp in div_raw.get("clone_groups") or []:
                if not isinstance(grp, dict):
                    continue
                keep_id = str(grp.get("keep_id") or "").strip()
                skeleton = str(grp.get("shared_skeleton") or "shared plot skeleton").strip()
                raw_drops = [str(d).strip() for d in (grp.get("drop_ids") or []) if str(d).strip() in valid_ids]
                if not raw_drops:
                    continue
                if keep_id not in valid_ids:
                    keep_id = raw_drops[0]
                    raw_drops = raw_drops[1:]
                for did in raw_drops:
                    if did != keep_id and len(valid_ids) - len(drop_reasons) > 1:
                        drop_reasons[did] = f"Pruned intra-slate plot-skeleton clone of '{keep_id}' ({skeleton})."

            if drop_reasons:
                kept_after_div: list[tuple[SeriesConceptCard, PitchTriageResult]] = []
                for card_d, triage_d in passing_records:
                    if card_d.concept_id in drop_reasons:
                        dropped_records.append(
                            {
                                "concept": card_d.to_dict(),
                                "triage": {
                                    **triage_d.to_dict(),
                                    "passed": False,
                                    "notes": drop_reasons[card_d.concept_id],
                                },
                            }
                        )
                    else:
                        kept_after_div.append((card_d, triage_d))
                passing_records = kept_after_div

            surviving_ids = [c.concept_id for c, _ in passing_records]
            surviving_set = set(surviving_ids)
            dedup_ranked: list[str] = []
            for raw_rid in div_raw.get("ranked_ids") or []:
                rid = str(raw_rid or "").strip()
                if rid in surviving_set and rid not in dedup_ranked:
                    dedup_ranked.append(rid)
            if dedup_ranked:
                full_ranked = dedup_ranked + [cid for cid in surviving_ids if cid not in dedup_ranked]
                n_surv = len(full_ranked)
                triage_by_id = {c.concept_id: t for c, t in passing_records}
                for pos, cid in enumerate(full_ranked):
                    triage_by_id[cid].critic_rank = pos + 1
                    rank_score_by_id[cid] = (n_surv - 1 - pos) / max(1, n_surv - 1) if n_surv > 1 else 1.0

        # Pass 4: Embedding + structural diversity ordering / near-clone pruning
        ordered_cards: list[tuple[SeriesConceptCard, PitchTriageResult]] = []
        if passing_records:
            texts = [
                f"{c.dramatic_mode} {c.equation_hook} {c.logline} {c.why_not_generic} {c.season_finale_payoff}"
                for c, _ in passing_records
            ]
            embeddings = self.embed_router.embed(texts)
            remaining = list(range(len(passing_records)))
            selected_idx: list[int] = []
            while remaining and len(selected_idx) < target_keep:
                best_i = remaining[0]
                best_util = -1e9
                best_max_sim = 0.0
                selected_lenses = [passing_records[s][0].lens_id for s in selected_idx]
                selected_engines = [passing_records[s][0].engine_id for s in selected_idx]
                selected_set_groups = [frozenset(passing_records[s][0].standing_sets) for s in selected_idx]
                selected_modes: dict[str, int] = {}
                for s in selected_idx:
                    m = passing_records[s][0].dramatic_mode
                    selected_modes[m] = selected_modes.get(m, 0) + 1
                unselected_modes_available = any(
                    passing_records[r][0].dramatic_mode not in selected_modes for r in remaining
                )
                for idx in remaining:
                    c_cand = passing_records[idx][0]
                    max_sim = 0.0
                    if selected_idx and embeddings:
                        max_sim = max(_cosine_similarity(embeddings[idx], embeddings[s]) for s in selected_idx)
                    rank_score = rank_score_by_id.get(c_cand.concept_id, 0.0)
                    lens_pen = 0.22 * selected_lenses.count(c_cand.lens_id)
                    engine_pen = 0.14 * selected_engines.count(c_cand.engine_id)
                    cand_sets = frozenset(c_cand.standing_sets)
                    set_pen = 0.12 * sum(1 for ss in selected_set_groups if ss and ss == cand_sets)
                    mode_count = selected_modes.get(c_cand.dramatic_mode, 0)
                    mode_pen = (
                        0.18
                        if mode_count >= 2
                        else (0.10 if mode_count == 1 and unselected_modes_available else 0.0)
                    )
                    util = (
                        (1.0 + 0.25 * rank_score)
                        - similarity_penalty * max_sim
                        - (lens_pen + engine_pen + mode_pen + set_pen)
                    )
                    if util > best_util:
                        best_util = util
                        best_i = idx
                        best_max_sim = max_sim
                if selected_idx and best_max_sim > 0.90 and len(remaining) > (target_keep - len(selected_idx)):
                    card_d, triage_d = passing_records[best_i]
                    dropped_records.append(
                        {
                            "concept": card_d.to_dict(),
                            "triage": {
                                **triage_d.to_dict(),
                                "passed": False,
                                "notes": f"Pruned near-duplicate concept embedding (sim={best_max_sim:.2f}).",
                            },
                        }
                    )
                else:
                    selected_idx.append(best_i)
                    ordered_cards.append(passing_records[best_i])
                remaining.remove(best_i)

            # Any remaining candidates beyond target_keep when oversampling are recorded as surplus
            for rem_idx in remaining:
                card_d, triage_d = passing_records[rem_idx]
                dropped_records.append(
                    {
                        "concept": card_d.to_dict(),
                        "triage": {
                            **triage_d.to_dict(),
                            "passed": True,
                            "notes": f"Reserve candidate trimmed by max_keep={target_keep}.",
                        },
                    }
                )

        # Pass 5: Optional Showrunner Punch-Up on final kept cards (incorporating Pass 3 critic notes)
        if ordered_cards and (enable_punchup or self.punchup_router is not None):
            pu_router = self.punchup_router or self.plan_router
            pu_packets = [
                PromptPacket(
                    stable_prefix=(
                        "SYSTEM: Showrunner Punch-Up Pass. Sharpen this bottle-series concept card by replacing any "
                        "vague placeholders ('white-space hook', 'a buried crime', 'corrupted data', 'doctored will') "
                        "with specific, filmable dramatic specifics and sharper character leverage.\n"
                        "If Development Critic Notes are provided, resolve every concrete roster, timeline, causality, "
                        "or mandatory-rename issue raised.\n"
                        "DO NOT alter `standing_sets`, `bespoke_hero_set`, `on_camera_cast` names, or `voice_only_cast`.\n"
                        "CRITICAL: Output ONLY a single raw JSON object starting with '{' and ending with '}'. "
                        "Do not include any preamble, planning commentary, or markdown fences."
                    ),
                    dynamic_suffix=(
                        f"Concept Card:\n{json.dumps(card.to_dict(), indent=2)}\n\n"
                        + (
                            f"Development Critic Notes (address every concrete issue raised here):\n{triage.notes.strip()}\n\n"
                            if (triage.notes or "").strip()
                            else ""
                        )
                        + "Return ONLY raw JSON: {title, equation_hook, logline, why_not_generic, episode_1_hook, "
                        "escalation_ladder: {ep1_detonation, ep3_power_flip, ep6_cost}, season_finale_payoff}."
                    ),
                    purpose="pitch_punchup",
                    tier=ModelTier.FRONTIER.value,
                    response_json=True,
                    temperature=0.4,
                    max_output_tokens=4096,
                    metadata={**card.to_dict(), "triage_notes": triage.notes},
                )
                for card, triage in ordered_cards
            ]
            logger.info("[PitchLab] Running showrunner punch-up on %d surviving concept(s)...", len(pu_packets))
            pu_resps: list[Any] = [None] * len(pu_packets)
            if pu_router.batch_mode and pu_router.provider.supports_batch_api(
                pu_router.tier_models.get(ModelTier.FRONTIER.value, "")
            ):
                try:
                    pu_resps = list(pu_router.call_batch(pu_packets))
                except ValueError as exc:
                    logger.warning(
                        "[PitchLab] Batch punch-up encountered JSON parse error (%s); retrying per-card with fallback.",
                        exc,
                    )
                    for i_pkt, pkt in enumerate(pu_packets):
                        try:
                            pu_resps[i_pkt] = pu_router.call(pkt)
                        except ValueError as card_exc:
                            logger.warning(
                                "[PitchLab] Punch-up skipped for '%s' (%s); keeping original passing card.",
                                ordered_cards[i_pkt][0].concept_id,
                                card_exc,
                            )
            else:
                for i_pkt, pkt in enumerate(pu_packets):
                    try:
                        pu_resps[i_pkt] = pu_router.call(pkt)
                    except ValueError as card_exc:
                        logger.warning(
                            "[PitchLab] Punch-up skipped for '%s' (%s); keeping original passing card.",
                            ordered_cards[i_pkt][0].concept_id,
                            card_exc,
                        )

            for (card, _triage), pu_resp in zip(ordered_cards, pu_resps):
                if pu_resp is None:
                    continue
                pu_raw = dict(pu_resp.raw_json or {})
                for fld in ("title", "logline", "why_not_generic", "episode_1_hook", "season_finale_payoff"):
                    cand = str(pu_raw.get(fld) or "").strip()
                    if _is_valid_punchup_field(fld, cand, getattr(card, fld)):
                        setattr(card, fld, cand)
                eq_cand = _clean_equation_hook(str(pu_raw.get("equation_hook") or ""))
                if _is_valid_punchup_field("equation_hook", eq_cand, card.equation_hook):
                    card.equation_hook = eq_cand
                pu_ladder = _coerce_escalation_ladder(pu_raw.get("escalation_ladder"))
                if pu_ladder:
                    merged_ladder = dict(card.escalation_ladder)
                    for lk, lv in pu_ladder.items():
                        if _is_valid_punchup_field(lk, lv, merged_ladder.get(lk, "")):
                            merged_ladder[lk] = lv
                    card.escalation_ladder = merged_ladder

        ordered_concepts = [
            {**card_k.to_dict(), "triage": triage_k.to_dict()}
            for card_k, triage_k in ordered_cards
        ]

        models_used = sorted({c["pitch_model"] for c in ordered_concepts if c.get("pitch_model")})
        return {
            "seed": resolved_seed,
            "requested_count": count,
            "candidate_count": candidate_count,
            "oversample": float(oversample),
            "max_bespoke_sets": max_bespoke_sets,
            "min_set_tier": min_set_tier,
            "max_overlord_builds": max_overlord_builds,
            "models_used": models_used,
            "passed_count": len(ordered_concepts),
            "dropped_count": len(dropped_records),
            "concepts": ordered_concepts,
            "dropped": dropped_records,
        }

    @staticmethod
    def write_slate_artifacts(slate: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
        """Write slate.json, human-readable slate.md, and individual concept JSONs (pruning unselected stale files)."""
        root = Path(out_dir).resolve()
        concepts_dir = root / "concepts"
        concepts_dir.mkdir(parents=True, exist_ok=True)

        # Protect any concept IDs already chosen in selection_log.jsonl
        protected_ids: set[str] = set()
        sel_log = root / "selection_log.jsonl"
        if sel_log.exists():
            for line in sel_log.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    entry = json.loads(line)
                    if entry.get("concept_id"):
                        protected_ids.add(str(entry["concept_id"]))
                except json.JSONDecodeError:
                    continue

        new_cids = {str(c["concept_id"]) for c in (slate.get("concepts") or []) if c.get("concept_id")}
        for old_file in concepts_dir.glob("*.json"):
            if old_file.stem not in protected_ids and old_file.stem not in new_cids:
                old_file.unlink()

        slate_json_path = root / "slate.json"
        slate_json_path.write_text(json.dumps(slate, indent=2) + "\n", encoding="utf-8")

        models_str = ", ".join(slate.get("models_used") or []) or "default"
        md_lines: list[str] = [
            "# Series Pitch Slate (Familiar Frame x Unexpected Lens)",
            "",
            (
                f"- Seed: `{slate.get('seed')}` | Passed: **{slate.get('passed_count', 0)}** / "
                f"{slate.get('requested_count', 0)} (candidates={slate.get('candidate_count', slate.get('requested_count', 0))}, "
                f"dropped={slate.get('dropped_count', 0)}) | Models: `{models_str}`"
            ),
            "",
            "| # | Concept ID | Title | Mode | Equation Hook | Sets (2+1) | Cast (On-Cam / VO) | Pitch Model |",
            "| - | --- | --- | --- | --- | --- | --- | --- |",
        ]

        concept_files: list[str] = []
        for idx, c in enumerate(slate.get("concepts") or [], start=1):
            cid = str(c["concept_id"])
            c_path = concepts_dir / f"{cid}.json"
            c_path.write_text(json.dumps(c, indent=2) + "\n", encoding="utf-8")
            concept_files.append(str(c_path))

            bespoke = c.get("bespoke_hero_set") if isinstance(c.get("bespoke_hero_set"), dict) else None
            bespoke_id = str(bespoke.get("set_id") or "") if bespoke else ""
            bd = c.get("set_readiness_breakdown") if isinstance(c.get("set_readiness_breakdown"), dict) else {}
            set_tiers = bd.get("set_tiers") if isinstance(bd.get("set_tiers"), dict) else {}

            def _fmt_set_badge(sid: str) -> str:
                if bespoke_id and sid == bespoke_id:
                    return f"{sid} [NEW]"
                t = set_tiers.get(sid, "")
                if t == "modern":
                    return f"{sid} [modern]"
                if t == "early_overlord":
                    return f"{sid} [early]"
                if t == "legacy_procedural":
                    return f"{sid} [legacy->Overlord]"
                return sid

            formatted_sets = [_fmt_set_badge(s) for s in (c.get("standing_sets") or [])]
            sets_str = ", ".join(formatted_sets)
            cast_str = f"{len(c.get('on_camera_cast') or [])} / {len(c.get('voice_only_cast') or [])}"
            md_lines.append(
                f"| {idx} | `{cid}` | **{c.get('title', '')}** | `{c.get('dramatic_mode', '')}` | "
                f"{c.get('equation_hook', '')} | `{sets_str}` | {cast_str} | `{c.get('pitch_model', '')}` |"
            )

        md_lines.append("")
        for idx, c in enumerate(slate.get("concepts") or [], start=1):
            cid = str(c["concept_id"])
            c_rel = concepts_dir / f"{cid}.json"
            bespoke = c.get("bespoke_hero_set") if isinstance(c.get("bespoke_hero_set"), dict) else None
            bespoke_line = (
                f"- **Bespoke Hero Set (`1 max -> Overlord`):** `{bespoke.get('set_id')}` — {bespoke.get('description', '')}"
                if bespoke and bespoke.get("set_id")
                else "- **Bespoke Hero Set:** None (100% existing catalog sets)"
            )
            ladder = c.get("escalation_ladder") if isinstance(c.get("escalation_ladder"), dict) else {}
            ladder_line = (
                f"- **Escalation Ladder:** Ep1: {ladder.get('ep1_detonation', '')} | "
                f"Ep3 Flip: {ladder.get('ep3_power_flip', '')} | Ep6 Cost: {ladder.get('ep6_cost', '')}"
                if ladder
                else ""
            )
            lines_block = [
                f"## {idx}. {c.get('title', '')} (`{cid}`)",
                f"- **Equation Hook:** {c.get('equation_hook', '')}",
                (
                    f"- **Engine / Lens / Mode:** `{c.get('engine_id')}` x `{c.get('lens_family')}/{c.get('lens_id')}` "
                    f"(mode: `{c.get('dramatic_mode', 'epistemic_mystery')}`, genre: `{c.get('genre')}`, "
                    f"tone: `{c.get('tone_register')}`, pitch_model: `{c.get('pitch_model', '')}`)"
                ),
                f"- **Why Not Generic:** {c.get('why_not_generic', '')}",
                f"- **Logline:** {c.get('logline', '')}",
                f"- **Standing Sets:** `{c.get('standing_sets', [])}`",
                bespoke_line,
                *(
                    [
                        (
                            f"- **Set Readiness & Build Estimate:** modern={len(c['set_readiness_breakdown'].get('modern') or [])}, "
                            f"early_overlord={len(c['set_readiness_breakdown'].get('early_overlord') or [])}, "
                            f"legacy={len(c['set_readiness_breakdown'].get('legacy_procedural') or [])}, "
                            f"bespoke={len(c['set_readiness_breakdown'].get('bespoke') or [])} "
                            f"(estimated_overlord_builds={c['set_readiness_breakdown'].get('estimated_overlord_builds', 0)}"
                            + (
                                f", refinalize_candidates={c['set_readiness_breakdown'].get('refinalize_candidates')}"
                                if c["set_readiness_breakdown"].get("refinalize_candidates")
                                else ""
                            )
                            + ")"
                        )
                    ]
                    if isinstance(c.get("set_readiness_breakdown"), dict) and c.get("set_readiness_breakdown")
                    else []
                ),
                f"- **On-Camera Cast (<=4):** {c.get('on_camera_cast', [])}",
                f"- **Voice-Only Remote Cast:** {c.get('voice_only_cast', [])}",
                f"- **Signature Props:** {c.get('signature_props', [])}",
                f"- **Episode 1 Hook:** {c.get('episode_1_hook', '')}",
            ]
            if ladder_line:
                lines_block.append(ladder_line)
            lines_block.extend(
                [
                    f"- **Season Finale Payoff:** {c.get('season_finale_payoff', '')}",
                    f"- **9:16 Shorts Angle:** {c.get('vertical_shorts_angle', '')}",
                    "",
                    "```bash",
                    f"python3 -m scripts.feature_writer.cli select-concept {root} --concept-id {cid}",
                    f"python3 -m scripts.feature_writer.cli run projects/{cid} --concept-file {c_rel} --max-cost-usd 25.00",
                    "```",
                    "",
                ]
            )
            md_lines.extend(lines_block)

        slate_md_path = root / "slate.md"
        slate_md_path.write_text("\n".join(md_lines), encoding="utf-8")
        return {
            "slate_json": str(slate_json_path),
            "slate_md": str(slate_md_path),
            "concepts_dir": str(concepts_dir),
            "concept_files": concept_files,
        }

    @staticmethod
    def record_selection(out_dir: str | Path, concept_id: str, *, notes: str = "") -> dict[str, Any]:
        """Log human concept selection to selection_log.jsonl and return concept details."""
        root = Path(out_dir).resolve()
        c_path = root / "concepts" / f"{concept_id}.json"
        if not c_path.exists():
            raise FileNotFoundError(f"Concept file not found: {c_path}")
        card = json.loads(c_path.read_text(encoding="utf-8"))
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "concept_id": concept_id,
            "title": card.get("title", ""),
            "engine_id": card.get("engine_id", ""),
            "lens_id": card.get("lens_id", ""),
            "lens_family": card.get("lens_family", ""),
            "dramatic_mode": card.get("dramatic_mode", ""),
            "genre": card.get("genre", ""),
            "notes": notes,
            "concept_file": str(c_path),
        }
        log_path = root / "selection_log.jsonl"
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
        return {
            **entry,
            "selection_log": str(log_path),
            "run_command": (
                f"python3 -m scripts.feature_writer.cli run projects/{concept_id} "
                f"--concept-file {c_path} --max-cost-usd 25.00"
            ),
        }
