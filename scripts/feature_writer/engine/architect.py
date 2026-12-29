"""Phase A Showrunner Architect: MUSE 6-artifact progressive-disclosure planner."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

from ..fountain.parser import _parse_slugline
from ..runtime.router import ModelRouter, ModelTier, PromptPacket, _hash_ngram_embedding
from ..state.kg_ops import CausalPlotDAG
from ..state.schemas import (
    CausalEdge,
    CharacterRecord,
    FactRecord,
    LocationRecord,
    OpenObligation,
    PersonaDossier,
    PlotEventNode,
    WorldState,
    canonicalize_id,
    normalize_character_presence,
    normalize_character_status,
    normalize_moral_tier,
    normalize_obligation_kind,
    normalize_obligation_status,
)
from .fork_search import ForkSearchEngine
from .schemas import ArchitectureValidationError, BeatCard, _coerce_int, canonicalize_beat_card_characters
from .set_catalog import TIER_ORDER, catalog_usable_zones, get_set_readiness_tier

logger = logging.getLogger("feature_writer.architect")

_PRIORITY_THRILLER_CATALOG_SETS = (
    "fbi_listening_post",
    "police_interrogation_room",
    "police_viewing_room",
    "executive_office",
    "apartment_loft",
    "broadcast_news_studio",
    "radio_broadcast_booth",
    "vhs_media_lab",
    "records_room",
    "briefing_room",
    "courtroom_main",
    "judges_chambers",
    "police_captain_office",
    "office_open_floor",
)


def _is_limited_series(charter: dict[str, Any]) -> bool:
    return str(charter.get("format_type") or "feature").strip().lower() == "limited_series"


_HUMAN_LEVERAGE_ENGINES = frozenset(
    {
        "domestic_suburban_thriller",
        "relationship_faultline_chamber",
        "workplace_crucible",
        "eat_the_rich_enclave",
        "family_secret_conspiracy",
        "botched_heist_safehouse",
        "hostage_ransom_negotiation",
        "moral_triage_crucible",
    }
)
_HUMAN_LEVERAGE_MODES = frozenset(
    {
        "relationship_faultline",
        "leverage_duel",
        "pressure_escalation",
        "moral_dilemma",
    }
)
_WHODUNIT_PROCEDURAL_ENGINES = frozenset(
    {
        "amateur_sleuth_whodunit",
        "bottle_town_secret",
        "scandal_rashomon",
    }
)


def _is_forensic_procedural_story(charter: dict[str, Any]) -> bool:
    """Return True when the premise/mode calls for forensic-procedural timelines/audits."""
    genre = str(charter.get("genre") or "").strip().lower()
    cb = charter.get("concept_brief") if isinstance(charter.get("concept_brief"), dict) else {}
    engine_id = str(cb.get("engine_id") or "").strip().lower()
    mode = str(cb.get("dramatic_mode") or "").strip().lower()
    if engine_id in _HUMAN_LEVERAGE_ENGINES:
        return False
    if mode in _HUMAN_LEVERAGE_MODES:
        return False
    if genre in {"drama", "dark_comedy", "comedy", "romance"} and engine_id not in _WHODUNIT_PROCEDURAL_ENGINES:
        return False
    return True


def format_spine_proof_ledger(spine: dict[str, Any] | None) -> str:
    """Format the canonical forensic timeline, decisive proof chain, human stakes, and rule ledger."""
    if not isinstance(spine, dict) or not spine:
        return ""
    raw_tl = spine.get("forensic_timeline") or []
    tl_lines: list[str] = []
    if isinstance(raw_tl, list):
        for item in raw_tl:
            if isinstance(item, dict):
                tm = str(item.get("time_mark") or item.get("clock") or item.get("time") or "").strip()
                ev = str(item.get("event") or item.get("summary") or "").strip()
                art = str(item.get("artifact_or_witness") or item.get("artifact") or item.get("source") or "").strip()
                delta = item.get("verified_delta_min")
                if not (tm or ev):
                    continue
                line = f"  - [{tm}] {ev}" if tm else f"  - {ev}"
                if art:
                    line += f" (via {art})"
                if delta is not None and str(delta).strip() != "":
                    d_str = str(delta).strip()
                    prefix_plus = "" if d_str.startswith(("+", "-")) else "+"
                    unit = "" if "min" in d_str.lower() else " min"
                    line += f" [{prefix_plus}{d_str}{unit}]"
                tl_lines.append(line)
            elif isinstance(item, str) and item.strip():
                tl_lines.append(f"  - {item.strip()}")

    raw_rules = spine.get("rule_ledger") or []
    rule_lines: list[str] = []
    if isinstance(raw_rules, list):
        for idx, item in enumerate(raw_rules, start=1):
            if isinstance(item, dict):
                rid = str(item.get("rule_id") or item.get("id") or f"R{idx}").strip()
                rname = str(item.get("name") or item.get("rule") or item.get("title") or "").strip()
                trig = str(
                    item.get("trigger_and_effect") or item.get("mechanic") or item.get("description") or item.get("summary") or ""
                ).strip()
                cost = str(item.get("loophole_or_cost") or item.get("cost") or item.get("loophole") or "").strip()
                planted = str(item.get("planted_in") or item.get("planted_scene") or "").strip()
                if not (rname or trig):
                    continue
                head = f"  - [{rid}] {rname}: {trig}" if rname and trig else f"  - [{rid}] {rname or trig}"
                if cost:
                    head += f" | Cost/Loophole: {cost}"
                if planted:
                    head += f" (planted: {planted})"
                rule_lines.append(head)
            elif isinstance(item, str) and item.strip():
                rule_lines.append(f"  - {item.strip()}")

    raw_exhibits = spine.get("canonical_exhibits") or []
    exhibit_lines: list[str] = []
    if isinstance(raw_exhibits, list):
        for idx, item in enumerate(raw_exhibits, start=1):
            if isinstance(item, dict):
                ex_id = str(item.get("exhibit_id") or item.get("id") or f"EX{idx}").strip()
                label = str(item.get("label") or item.get("ref_code") or "").strip()
                ref = str(item.get("ref_code") or "").strip()
                desc = str(item.get("description") or item.get("summary") or "").strip()
                owner = str(item.get("owner_or_subject") or "").strip()
                intro = str(item.get("introduced_in") or "").strip()
                head_lbl = f"{label} ({ref})" if (label and ref and ref not in label) else (label or ref)
                if not (head_lbl or desc):
                    continue
                line = f"  - [{ex_id}] {head_lbl}: {desc}" if (head_lbl and desc) else f"  - [{ex_id}] {head_lbl or desc}"
                if owner:
                    line += f" | Subject: {owner}"
                if intro:
                    line += f" (introduced: {intro})"
                exhibit_lines.append(line)
            elif isinstance(item, str) and item.strip():
                exhibit_lines.append(f"  - {item.strip()}")

    raw_nouns = spine.get("canonical_proper_nouns") or []
    noun_lines: list[str] = []
    if isinstance(raw_nouns, list):
        for item in raw_nouns:
            if isinstance(item, dict):
                nm = str(item.get("name") or item.get("noun") or item.get("label") or "").strip()
                role = str(item.get("role_or_type") or item.get("role") or "").strip()
                notes = str(item.get("notes") or "").strip()
                if not nm:
                    continue
                line = f"  - {nm}" + (f" [{role}]" if role else "") + (f": {notes}" if notes else "")
                noun_lines.append(line)
            elif isinstance(item, str) and item.strip():
                noun_lines.append(f"  - {item.strip()}")

    proof = str(spine.get("decisive_proof_chain") or "").strip()
    stakes = str(spine.get("human_stakes") or "").strip()
    if not (tl_lines or proof or stakes or rule_lines or exhibit_lines or noun_lines):
        return ""
    out: list[str] = []
    if tl_lines:
        out.append(
            "IMMUTABLE FORENSIC TIMELINE & PROOF CHAIN (REUSE ONLY THESE EXACT CLOCK MARKS & VERIFIED DELTAS; NEVER INVENT CONFLICTING TIMES):"
        )
        out.extend(tl_lines)
    if proof:
        out.append(f"  DECISIVE PROOF: {proof}")
    if stakes:
        out.append(f"  COLLATERAL HUMAN STAKES: {stakes}")
    if rule_lines:
        out.append(
            "CANONICAL STORY & INSTITUTIONAL RULES (NEVER CONTRADICT OR INVENT UNPLANTED BYPASSES ACROSS EPISODES):"
        )
        out.extend(rule_lines)
    if exhibit_lines or noun_lines:
        out.append(
            "SCRIPT COORDINATOR'S CANONICAL EXHIBIT & PROPER-NOUN SHEET (REUSE ONLY THESE EXACT NUMBERS, LABELS & SPELLINGS; NEVER RENUMBER BOXES OR RENAME OFF-SCREEN ENTITIES):"
        )
        out.extend(exhibit_lines)
        out.extend(noun_lines)
    return "\n".join(out)


_INT_EXT_MAP: dict[str, str] = {
    "interior": "INT.",
    "int": "INT.",
    "int.": "INT.",
    "exterior": "EXT.",
    "ext": "EXT.",
    "ext.": "EXT.",
    "interior/exterior": "INT./EXT.",
    "int/ext": "INT./EXT.",
    "int./ext.": "INT./EXT.",
    "int./ext": "INT./EXT.",
    "int/ext.": "INT./EXT.",
    "i/e": "INT./EXT.",
    "exterior/interior": "EXT./INT.",
    "ext/int": "EXT./INT.",
    "ext./int.": "EXT./INT.",
    "ext./int": "EXT./INT.",
    "ext/int.": "EXT./INT.",
    "e/i": "EXT./INT.",
}

_SLUG_LOC_ID_RE = re.compile(r"^\s*([A-Za-z0-9_-]+)\s*:\s*(.+)$")
_SLUG_IE_RE = re.compile(
    r"^(interior\s*/\s*exterior|exterior\s*/\s*interior|int\.?\s*/\s*ext\.?|ext\.?\s*/\s*int\.?|interior|exterior|int\.?|ext\.?)\s+(.+)$",
    re.IGNORECASE,
)
_SLUG_TOD_RE = re.compile(
    r"^(.+?)\s*[-—–]\s*((?:PRE-DAWN|MOMENTS\s+LATER|DAY|NIGHT|DAWN|DUSK|MORNING|AFTERNOON|EVENING|MIDNIGHT|SUNRISE|SUNSET|CONTINUOUS|LATER|SAME)\b.*)$",
    re.IGNORECASE,
)


def _normalize_int_ext(raw: Any) -> str:
    s = str(raw or "").strip()
    if not s:
        return "INT."
    key = re.sub(r"\s+", "", s.lower())
    if key in _INT_EXT_MAP:
        return _INT_EXT_MAP[key]
    upper = s.upper()
    if upper in ("INT.", "EXT.", "INT./EXT.", "EXT./INT."):
        return upper
    return upper if upper.endswith(".") else f"{upper}."


def _canonicalize_beat_slugline(
    raw_slug: str,
    locations: dict[str, Any],
    resolve_location: Any,
) -> str:
    work = str(raw_slug or "").strip()
    if not work:
        return raw_slug

    parsed_slug = _parse_slugline(work, notes=[]) if locations else None
    if parsed_slug and parsed_slug.location and resolve_location:
        resolved_lid = resolve_location(parsed_slug.location)
        loc_rec = locations.get(resolved_lid) if resolved_lid else None
        if loc_rec and loc_rec.canonical_name.strip():
            head = f"{_normalize_int_ext(parsed_slug.int_ext or loc_rec.int_ext)} {loc_rec.canonical_name.strip()}"
            if parsed_slug.time_of_day:
                head = f"{head} - {parsed_slug.time_of_day}"
            return head

    loc_rec = None
    m_lid = _SLUG_LOC_ID_RE.match(work)
    if m_lid and locations:
        cand_id = m_lid.group(1).strip().lower()
        for k, v in locations.items():
            if k.lower() == cand_id:
                loc_rec = v
                work = m_lid.group(2).strip()
                break

    detected_ie = ""
    m_ie = _SLUG_IE_RE.match(work)
    if m_ie:
        detected_ie = _normalize_int_ext(m_ie.group(1))
        work = m_ie.group(2).strip()

    loc_text = work
    tod = ""
    m_tod = _SLUG_TOD_RE.match(work)
    if m_tod:
        loc_text = m_tod.group(1).strip()
        tod = m_tod.group(2).strip().upper()

    if loc_rec is None and locations and resolve_location and loc_text:
        resolved_lid = resolve_location(loc_text)
        loc_rec = locations.get(resolved_lid) if resolved_lid else None

    if loc_rec and loc_rec.canonical_name.strip():
        head = f"{_normalize_int_ext(detected_ie or loc_rec.int_ext)} {loc_rec.canonical_name.strip()}"
        return f"{head} - {tod}" if tod else head

    if detected_ie:
        head = f"{detected_ie} {loc_text}"
        return f"{head} - {tod}" if tod else head

    return raw_slug


def _beat_card_ep_key(raw_card: dict[str, Any], idx: int = 1) -> int:
    bc = BeatCard.from_dict({**raw_card, "scene_id": str(raw_card.get("scene_id") or f"TMP_{idx:02d}")})
    return int(bc.episode_num or bc.sequence_num)


def _validate_ls_chunk_cards(
    chunk_cards: list[dict[str, Any]],
    expected_seq_nums: list[int],
    ch_per_ep: int,
    *,
    require_leverage_fields: bool = False,
    require_c_plot: bool = False,
) -> list[str]:
    errors: list[str] = []
    parsed_cards: list[BeatCard] = []
    by_ep: dict[int, list[BeatCard]] = {}
    for idx, raw in enumerate(chunk_cards, start=1):
        seq_fallback = int(raw.get("sequence_num") or (expected_seq_nums[0] if len(expected_seq_nums) == 1 else 1))
        card = BeatCard.from_dict(
            {
                **raw,
                "scene_id": str(raw.get("scene_id") or f"E{seq_fallback:02d}_C{idx:02d}"),
            }
        )
        parsed_cards.append(card)
        ep_key = int(card.episode_num or card.sequence_num)
        by_ep.setdefault(ep_key, []).append(card)

    for sn in expected_seq_nums:
        ep_cards = by_ep.get(sn) or []
        if len(ep_cards) != ch_per_ep:
            errors.append(f"Episode {sn} produced {len(ep_cards)} chapters; expected {ch_per_ep}.")
        elif require_c_plot:
            c_count = sum(1 for c in ep_cards if c.c_plot_beat.strip())
            if c_count < 1:
                errors.append(f"Episode {sn} has A-plot monoculture (0 behavioral c_plot_beat chapters; need >= 2).")
    for card in parsed_cards:
        if not card.epistemic_reversal.strip():
            errors.append(f"Chapter {card.scene_id} is missing non-empty epistemic_reversal.")
        if require_leverage_fields:
            for field_name in ("actor_losing_leverage", "closed_escape_route", "new_constraint_gained"):
                if not getattr(card, field_name, "").strip():
                    errors.append(f"Chapter {card.scene_id} is missing non-empty {field_name}.")
    return errors


def _cosine_sim(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return dot / (na * nb)


def _strip_entities_for_mechanism(text: str, extra_entity_tokens: set[str] | None = None) -> str:
    """Strip capitalized proper nouns and project entity names to compare abstract causal mechanisms (DraMaze)."""
    if not text:
        return ""
    cleaned = re.sub(r"\b(?:E\d{1,2}_C\d{1,2}|S\d{2,4})\b", "SCENE", text)
    cleaned = re.sub(r"\b[A-Z0-9]{2,}(?:[-_][A-Z0-9]+)+\b", "EXHIBIT", cleaned)
    if extra_entity_tokens:
        pat = "|".join(re.escape(tok) for tok in sorted(extra_entity_tokens, key=len, reverse=True) if len(tok) >= 3)
        if pat:
            cleaned = re.sub(rf"\b(?:{pat})\b", "ENTITY", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b[A-Z][a-z]{2,}\b", "PERSON", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip().lower()


def audit_symbolic_obligation_triggers(
    cards: list[BeatCard],
    obligations: dict[str, OpenObligation] | None = None,
) -> list[dict[str, Any]]:
    """Deterministically audit (Foreshadow, Trigger, Payoff) ordering and duplicate payoffs across BeatCards (CFPG)."""
    findings: list[dict[str, Any]] = []
    index_by_sid = {c.scene_id: idx for idx, c in enumerate(cards)}
    planted_at: dict[str, tuple[int, str]] = {}
    for ob_id, ob in (obligations or {}).items():
        p_sid = (ob.planted_scene or "").strip()
        if p_sid in index_by_sid:
            planted_at[ob_id] = (index_by_sid[p_sid], p_sid)
    for idx, card in enumerate(cards):
        for ob_id in card.obligations_to_plant:
            clean_id = ob_id.strip()
            if clean_id and clean_id not in planted_at:
                planted_at[clean_id] = (idx, card.scene_id)

    paid_off_at: dict[str, str] = {}
    for idx, card in enumerate(cards):
        for ob_id in card.obligations_to_payoff:
            clean_id = ob_id.strip()
            if not clean_id:
                continue
            if clean_id in planted_at and idx < planted_at[clean_id][0]:
                findings.append(
                    {
                        "code": "CFPG_PREMATURE_PAYOFF",
                        "scene_id": card.scene_id,
                        "obligation_id": clean_id,
                        "reason": f"Obligation '{clean_id}' pays off in {card.scene_id} before planted_scene {planted_at[clean_id][1]}.",
                    }
                )
            elif clean_id not in planted_at and obligations and clean_id not in obligations:
                findings.append(
                    {
                        "code": "CFPG_UNPLANTED_PAYOFF",
                        "scene_id": card.scene_id,
                        "obligation_id": clean_id,
                        "reason": f"Obligation '{clean_id}' pays off in {card.scene_id} without an earlier plant/trigger.",
                    }
                )
            if clean_id in paid_off_at and paid_off_at[clean_id] != card.scene_id:
                findings.append(
                    {
                        "code": "CFPG_DUPLICATE_PAYOFF",
                        "scene_id": card.scene_id,
                        "earlier_scene_id": paid_off_at[clean_id],
                        "obligation_id": clean_id,
                        "reason": f"Obligation '{clean_id}' already paid off in {paid_off_at[clean_id]} and fires a second time in {card.scene_id}.",
                    }
                )
            else:
                paid_off_at[clean_id] = card.scene_id
    return findings


def detect_duplicate_reversals(
    cards: list[BeatCard],
    router: ModelRouter,
    *,
    similarity_threshold: float = 0.90,
    max_embedding_duplicates: int = 5,
    entity_tokens: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Flag chapters whose epistemic reversal, closed escape route, or abstract causal mechanism duplicates an earlier chapter."""
    items: list[tuple[BeatCard, str, str]] = []
    for card in cards:
        composite = " | ".join(
            part
            for part in (
                card.epistemic_reversal.strip(),
                card.closed_escape_route.strip(),
                card.new_constraint_gained.strip(),
            )
            if part
        )
        mech_norm = _strip_entities_for_mechanism(
            card.causal_mechanism.strip() or f"{card.closed_escape_route} -> {card.epistemic_reversal}",
            extra_entity_tokens=entity_tokens,
        )
        if composite:
            items.append((card, composite, mech_norm))
    if len(items) < 2:
        return []

    texts = [txt for _, txt, _ in items]
    try:
        vecs = router.embed(texts)
        if len(vecs) != len(texts):
            vecs = [_hash_ngram_embedding(t) for t in texts]
    except Exception:
        vecs = [_hash_ngram_embedding(t) for t in texts]

    dim = len(vecs[0]) if vecs and vecs[0] else 32
    is_hash_fallback = dim <= 32
    eff_threshold = max(similarity_threshold, 0.92) if is_hash_fallback else similarity_threshold

    best_by_dup: dict[str, dict[str, Any]] = {}
    for j in range(1, len(items)):
        card_j, _, mech_j = items[j]
        actor_j = re.sub(r"\s+", " ", card_j.actor_losing_leverage.strip().lower())
        route_j = re.sub(r"\s+", " ", card_j.closed_escape_route.strip().lower())
        mech_j_explicit = _strip_entities_for_mechanism(card_j.causal_mechanism.strip(), extra_entity_tokens=entity_tokens)
        for i in range(j):
            card_i, _, mech_i = items[i]
            actor_i = re.sub(r"\s+", " ", card_i.actor_losing_leverage.strip().lower())
            route_i = re.sub(r"\s+", " ", card_i.closed_escape_route.strip().lower())
            mech_i_explicit = _strip_entities_for_mechanism(card_i.causal_mechanism.strip(), extra_entity_tokens=entity_tokens)
            exact_route_dup = bool(actor_i and route_i and actor_i == actor_j and route_i == route_j)
            exact_mech_dup = bool(
                mech_j_explicit
                and mech_i_explicit
                and len(mech_j_explicit) >= 12
                and mech_j_explicit == mech_i_explicit
            )
            sim = _cosine_sim(vecs[i], vecs[j])
            if exact_route_dup or exact_mech_dup or sim >= eff_threshold:
                prev = best_by_dup.get(card_j.scene_id)
                eff_sim = max(sim, 1.0 if (exact_route_dup or exact_mech_dup) else sim)
                if prev is None or eff_sim > prev["similarity"]:
                    if exact_route_dup:
                        reason = f"Identical leverage loss/closed escape route with {card_i.scene_id}"
                    elif exact_mech_dup:
                        reason = f"Recycled abstract causal mechanism ('{card_j.causal_mechanism}') from {card_i.scene_id}"
                    else:
                        reason = f"Semantic reversal overlap with {card_i.scene_id} (cosine={sim:.3f} >= {eff_threshold:.2f})"
                    best_by_dup[card_j.scene_id] = {
                        "earlier_scene_id": card_i.scene_id,
                        "duplicate_scene_id": card_j.scene_id,
                        "similarity": round(eff_sim, 3),
                        "exact_route": exact_route_dup or exact_mech_dup,
                        "reason": reason,
                    }
    exact_hits = [d for d in best_by_dup.values() if d.get("exact_route")]
    embed_hits = sorted(
        (d for d in best_by_dup.values() if not d.get("exact_route")),
        key=lambda d: -float(d["similarity"]),
    )[: max(0, int(max_embedding_duplicates))]
    out: list[dict[str, Any]] = []
    for d in [*exact_hits, *embed_hits]:
        clean = dict(d)
        clean.pop("exact_route", None)
        out.append(clean)
    return out


def _load_banned_cliche_names() -> list[str]:
    """Load banned cliché names from series_engines.json if present."""
    path = Path(__file__).with_name("series_engines.json")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        bank = data.get("character_name_bank") or {}
        raw = bank.get("banned_cliche_names") or []
        return [str(n).strip() for n in raw if str(n).strip()]
    except Exception:
        return []


def _summarize_catalog_sets(
    catalog: dict[str, Any],
    limit: int = 22,
    priority_set_ids: list[str] | None = None,
) -> str:
    sets = catalog.get("sets") or {}
    if not isinstance(sets, dict) or not sets:
        return ""
    ordered: list[str] = []
    seen: set[str] = set()
    for sid in (priority_set_ids or []):
        clean_sid = str(sid or "").strip()
        if clean_sid in sets and clean_sid not in seen:
            ordered.append(clean_sid)
            seen.add(clean_sid)
    for sid in _PRIORITY_THRILLER_CATALOG_SETS:
        if sid in sets and sid not in seen:
            ordered.append(sid)
            seen.add(sid)
    remaining = [sid for sid in sets.keys() if sid not in seen]
    remaining.sort(
        key=lambda sid: (-TIER_ORDER.get(get_set_readiness_tier(sets.get(sid)), 0), sid)
    )
    for sid in remaining:
        ordered.append(sid)
        if len(ordered) >= limit:
            break
    lines: list[str] = []
    for sid in ordered[:limit]:
        entry = sets.get(sid) or {}
        tier = get_set_readiness_tier(entry)
        summary = str(entry.get("summary") or "").strip().splitlines()[0][:110]
        zones = catalog_usable_zones(entry)[:8]
        zone_txt = f" | zones={zones}" if zones else ""
        lines.append(f"  - [{tier}] {sid}: {summary}{zone_txt}")
    return "\n".join(lines)


def _as_json_dict(raw_json: Any, *, list_key: str | None = None) -> dict[str, Any]:
    """Coerce parsed JSON objects or top-level lists into a canonical dict."""
    if isinstance(raw_json, dict):
        return dict(raw_json)
    if isinstance(raw_json, list):
        if list_key:
            return {list_key: [x for x in raw_json if isinstance(x, dict)]}
        if len(raw_json) == 1 and isinstance(raw_json[0], dict):
            return dict(raw_json[0])
    return {}


class ShowrunnerArchitect:
    """Produces the six versioned Phase A artifacts before any dialogue drafting begins."""

    def __init__(
        self,
        router: ModelRouter,
        project_dir: str | Path,
        catalog_path: str | Path | None = None,
        playbooks_dir: str | Path | None = None,
    ) -> None:
        self.router = router
        self.project_dir = Path(project_dir)
        self.plan_dir = self.project_dir / "plan"
        self.plan_dir.mkdir(parents=True, exist_ok=True)
        self.playbooks_dir = Path(playbooks_dir) if playbooks_dir else None
        self.catalog: dict[str, Any] = {}
        if catalog_path and Path(catalog_path).exists():
            self.catalog = json.loads(Path(catalog_path).read_text(encoding="utf-8"))

    def _write_plan(self, filename: str, data: Any) -> Path:
        target = self.plan_dir / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        return target

    def _read_plan(self, filename: str) -> Any:
        return json.loads((self.plan_dir / filename).read_text(encoding="utf-8"))

    def build_stable_prefix(
        self,
        charter: dict[str, Any],
        world_rules: dict[str, Any] | None = None,
        *,
        narrative_stage: str = "macro_architecture",
    ) -> str:
        """Construct an immutable prompt prefix (no timestamps or step IDs)."""
        genre = str(charter.get("genre") or "thriller")
        tier = str(charter.get("tier") or "low_indie")
        if _is_limited_series(charter):
            ep_count = int(charter.get("episode_count") or 6)
            ch_per_ep = int(charter.get("chapters_per_episode") or 5)
            ep_min = int(charter.get("episode_pages_min") or 10)
            ep_max = int(charter.get("episode_pages_max") or 12)
            max_locs = int(charter.get("max_unique_locations") or 4)
            max_on_cam = int(charter.get("max_on_camera_characters") or 4)
            max_vo = int(charter.get("max_voice_only_characters") or 3)
            parts = [
                (
                    f"SYSTEM: You are the Showrunner Architect for a contained {ep_count}-episode limited series "
                    f"({ep_min}-{ep_max} pages/ep, {ch_per_ep} x 2-minute epistemic-reversal chapters/ep, "
                    f"total {charter.get('target_pages_min', 60)}-{charter.get('target_pages_max', 72)} pages)."
                ),
                f"GENRE: {genre} | TIER: {tier} | FORMAT: limited_series",
                (
                    f"HARD ASSET CAPS: <= {max_locs} interior standing sets | "
                    f"<= {max_on_cam} on_camera cast (+ up to {max_vo} voice_only remote speakers)"
                ),
                f"CONTROLLING IDEA: {charter.get('controlling_idea', '')}",
                f"DRAMATIC TENSION: {charter.get('central_dramatic_tension', '')}",
            ]
        else:
            parts = [
                "SYSTEM: You are the Showrunner Architect for a production-grade feature screenplay.",
                f"GENRE: {genre} | TIER: {tier}",
                f"PAGE ENVELOPE: {charter.get('target_pages_min', 90)}-{charter.get('target_pages_max', 120)} pages",
                f"CONTROLLING IDEA: {charter.get('controlling_idea', '')}",
                f"DRAMATIC TENSION: {charter.get('central_dramatic_tension', '')}",
            ]
        if world_rules:
            facts = "; ".join(world_rules.get("immutable_facts") or [])
            parts.append(f"IMMUTABLE WORLD FACTS: {facts}")
        concept_brief = charter.get("concept_brief") if isinstance(charter.get("concept_brief"), dict) else {}
        if concept_brief:
            mode_line = (
                f"  DRAMATIC MODE: {concept_brief.get('dramatic_mode')}\n"
                if concept_brief.get("dramatic_mode")
                else ""
            )
            parts.append(
                "CONCEPT LENS LOCK (DO NOT DRIFT INTO GENERIC PROCEDURAL):\n"
                f"  EQUATION HOOK: {concept_brief.get('equation_hook', '')}\n"
                f"  ENGINE / LENS: {concept_brief.get('engine_id', '')} x {concept_brief.get('lens_family', '')}/{concept_brief.get('lens_id', '')}\n"
                f"{mode_line}"
                f"  TONE REGISTER: {concept_brief.get('tone_register', '')}\n"
                f"  WHY NOT GENERIC: {concept_brief.get('why_not_generic', '')}"
            )
        if self.playbooks_dir and self.playbooks_dir.exists():
            from ..learning.playbooks import ACEPlaybookCurator
            pb_txt = ACEPlaybookCurator(self.playbooks_dir).render_for_prefix(genre, tier, narrative_stage)
            if pb_txt:
                parts.append(pb_txt)
        return "\n".join(parts)

    def generate_charter(self, premise: str) -> dict[str, Any]:
        base = self._read_plan("01_charter.json") if (self.plan_dir / "01_charter.json").exists() else {}
        is_ls = _is_limited_series(base)
        fmt_desc = (
            "contained closed-arc limited series season charter"
            if is_ls
            else "feature Genre-Budget Charter"
        )
        resp = self.router.call(
            PromptPacket(
                stable_prefix=(
                    f"SYSTEM: Expand premise into a {fmt_desc}. "
                    "Forbid didactic moralizing; anchor concrete dramatic tension."
                ),
                dynamic_suffix=(
                    f"Premise: {premise}\nExisting Charter: {json.dumps(base)}\n"
                    "Return JSON: {controlling_idea, central_dramatic_tension, market_comps}."
                ),
                purpose="architect_01_charter",
                tier=ModelTier.FRONTIER.value,
                response_json=True,
                metadata={"premise": premise, "format_type": base.get("format_type", "feature")},
            )
        )
        data = dict(base)
        data.update(_as_json_dict(resp.raw_json))
        data["premise"] = premise
        self._write_plan("01_charter.json", data)
        return data

    def generate_world_rules(self, charter: dict[str, Any]) -> dict[str, Any]:
        prefix = self.build_stable_prefix(charter)
        max_locs = int(charter.get("max_unique_locations") or 18)
        is_ls = _is_limited_series(charter)
        prefer_cat = bool(charter.get("prefer_catalog_sets", False))
        concept_brief = charter.get("concept_brief") if isinstance(charter.get("concept_brief"), dict) else {}
        suggested_sets = concept_brief.get("suggested_sets") or []
        catalog_block = ""
        if prefer_cat and self.catalog:
            cat_summary = _summarize_catalog_sets(
                self.catalog,
                priority_set_ids=[str(s) for s in suggested_sets if str(s).strip()],
            )
            if cat_summary:
                catalog_block = (
                    "Existing Blender/Overlord Standing Sets Catalog (PREFER reusing matching set_id values "
                    "where they fit the premise; you may still create bespoke interior sets as needed within the cap):\n"
                    f"{cat_summary}\n"
                )
        dramatic_mode = str(concept_brief.get("dramatic_mode") or "").strip()
        if is_ls:
            if dramatic_mode and dramatic_mode != "epistemic_mystery":
                bottle_note = (
                    "Favor enclosed, high-tension interior rooms suited to seated/console dialogue, "
                    "shifting leverage, and escalating interpersonal choices.\n"
                )
            else:
                bottle_note = (
                    "Favor enclosed, high-tension interior rooms suited to seated/console dialogue and tabletop forensics.\n"
                )
        else:
            bottle_note = ""
        suggested_sets_note = (
            f"Concept Anchor Standing Sets (prefer starting from these catalog set IDs unless premise requires adjustment): {suggested_sets}\n"
            if suggested_sets
            else ""
        )
        bespoke_hero = concept_brief.get("bespoke_hero_set") if isinstance(concept_brief.get("bespoke_hero_set"), dict) else None
        bespoke_note = (
            f"Bespoke Hero Set (1 custom room allowed beyond catalog sets; author full nss_size_m/nss_walls/nss_zones for Overlord export): "
            f"{bespoke_hero.get('set_id')} — {bespoke_hero.get('description', '')}\n"
            if bespoke_hero and bespoke_hero.get("set_id")
            else ""
        )
        cap_hint = (
            f"Cap unique locations at <= {max_locs} (aim for 3-4 distinct interior standing sets). These are the ONLY canonical standing sets; do NOT exceed or split them later.\n"
            if (is_ls and max_locs >= 4)
            else f"Cap unique locations at <= {max_locs}. These are the ONLY canonical standing sets; do NOT exceed or split them later.\n"
        )
        resp = self.router.call(
            PromptPacket(
                stable_prefix=prefix,
                dynamic_suffix=(
                    f"Premise: {charter.get('premise', '')}\n"
                    f"{cap_hint}"
                    f"{bottle_note}"
                    f"{suggested_sets_note}"
                    f"{bespoke_note}"
                    f"{catalog_block}"
                    "Include 3D spatial grounding per location for Blender/NSS staging:\n"
                    "- `nss_size_m`: [width_m, depth_m, height_m] realistic room dimensions in meters.\n"
                    "- `nss_walls`: {north, south, east, west} brief architectural surface descriptions.\n"
                    "- `nss_zones`: 2-5 lower_snake_case action zones (for any catalog set listed above, reuse its exact `zones=[...]` IDs rather than inventing new names).\n"
                    "- `nss_lighting_preset`: prefer canonical Overlord preset (`luxury_warm_night`, `moody_desk_lamp`, `elevator_brass_dim`, `intimate_dining_booth`, `domestic_warm`, `noir_diner`, `hospital_clinical`, `courtroom_institutional`, `warehouse_industrial`, `fbi_listening_post`, `emergency_dispatch`, `interrogation_box`, `neutral_daylight`).\n"
                    "\nReturn JSON: {immutable_facts: [str], locations: [{loc_id, canonical_name, int_ext, description, "
                    "aliases, nss_set_id, nss_size_m, nss_walls, nss_zones, nss_lighting_preset, nss_cinematic_trope}]}."
                ),
                purpose="architect_02_world",
                tier=ModelTier.FRONTIER.value,
                response_json=True,
                max_output_tokens=12288,
                metadata={
                    "format_type": charter.get("format_type", "feature"),
                    "max_unique_locations": max_locs,
                },
            )
        )
        world = _as_json_dict(resp.raw_json, list_key="locations")
        locs = world.get("locations") or []
        if len(locs) > max_locs:
            raise ArchitectureValidationError(
                "ARCH_LOCATION_CAP_EXCEEDED",
                f"Planned {len(locs)} locations exceeds charter max_unique_locations={max_locs}.",
            )

        from ..fountain.nss_exporter import match_standing_set

        sets_map = (self.catalog or {}).get("sets") or {}
        ws = WorldState.load(self.project_dir)
        for loc in locs:
            cname = str(loc.get("canonical_name") or loc["loc_id"])
            explicit_sid = str(loc.get("nss_set_id") or "").strip()
            cat = (
                sets_map.get(explicit_sid)
                if explicit_sid and explicit_sid in sets_map
                else (match_standing_set(cname, self.catalog) if self.catalog else None)
            )
            raw_size = loc.get("nss_size_m")
            size_m: list[float] | None = None
            if isinstance(raw_size, list) and len(raw_size) == 3:
                try:
                    vals = [float(x) for x in raw_size]
                    if all(v > 0 for v in vals):
                        size_m = vals
                except (TypeError, ValueError):
                    size_m = None
            raw_walls = loc.get("nss_walls") if isinstance(loc.get("nss_walls"), dict) else {}
            walls = {str(k).lower(): str(v) for k, v in raw_walls.items() if str(v).strip()}
            raw_zones = loc.get("nss_zones") if isinstance(loc.get("nss_zones"), list) else []
            zones = [
                re.sub(r"[^a-z0-9]+", "_", str(z).strip().lower()).strip("_")
                for z in raw_zones
                if str(z).strip()
            ]
            zones = [z for z in zones if z]
            if cat and get_set_readiness_tier(cat) == "modern":
                cat_zones = catalog_usable_zones(cat)
                if cat_zones:
                    cat_zone_set = set(cat_zones)
                    valid = list(dict.fromkeys(z for z in zones if z in cat_zone_set))
                    if len(valid) != len(zones) or len(valid) < min(2, len(cat_zones)):
                        zones = list(dict.fromkeys([*valid, *cat_zones]))
                        loc["nss_zones"] = zones
            aliases = [str(a).strip() for a in (loc.get("aliases") or []) if str(a).strip()]
            ws.entities.locations[str(loc["loc_id"])] = LocationRecord(
                loc_id=str(loc["loc_id"]),
                canonical_name=cname,
                aliases=aliases,
                int_ext=_normalize_int_ext(loc.get("int_ext")),
                description=str(loc.get("description") or ""),
                nss_set_id=str(cat["set_id"]) if cat else explicit_sid,
                nss_size_m=size_m,
                nss_walls=walls,
                nss_zones=zones,
                nss_lighting_preset=str(loc.get("nss_lighting_preset") or ""),
                nss_cinematic_trope=str(loc.get("nss_cinematic_trope") or ""),
            )
        ws.save(self.project_dir)
        self._write_plan("02_world_rules.json", world)
        return world

    def generate_character_dossiers(self, charter: dict[str, Any], world_rules: dict[str, Any]) -> dict[str, Any]:
        prefix = self.build_stable_prefix(charter, world_rules)
        is_ls = _is_limited_series(charter)
        max_on_cam = charter.get("max_on_camera_characters")
        max_vo = charter.get("max_voice_only_characters")
        presence_rules = ""
        if is_ls or max_on_cam is not None:
            on_cam_cap = int(max_on_cam or 4)
            vo_cap = int(max_vo or 3)
            presence_rules = (
                f"- `presence`: MUST be `on_camera` or `voice_only` (use `voice_only` for remote handlers, intercepted callers, or dispatchers heard strictly over phone/intercom/wiretap).\n"
                "- Give `voice_only` speakers a short, consistent 1-2 word name or callsign (e.g. 'DENISE PARK' or 'DISPATCH') so cues never drift across scenes.\n"
                f"- HARD CAST CAP: at most {on_cam_cap} characters may have `presence: \"on_camera\"` (+ up to {vo_cap} `voice_only` remote speakers).\n"
            )
        concept_brief = charter.get("concept_brief") if isinstance(charter.get("concept_brief"), dict) else {}
        casting_seed_note = ""
        if concept_brief:
            oc_seed = concept_brief.get("on_camera_cast") or []
            vo_seed = concept_brief.get("suggested_voice_only_roles") or []
            if oc_seed or vo_seed:
                casting_seed_note = (
                    f"Concept Cast Guidance: on_camera={oc_seed}; voice_only_roles={vo_seed}\n"
                )
        banned_names = _load_banned_cliche_names()
        banned_rule = (
            f"- BANNED CLICHE NAMES (NEVER use as a first name OR surname for ANY character, including voice_only speakers, victims, or off-screen mentions): {', '.join(banned_names)}.\n"
            if banned_names
            else ""
        )
        resp = self.router.call(
            PromptPacket(
                stable_prefix=prefix,
                dynamic_suffix=(
                    f"Premise: {charter.get('premise', '')}\n"
                    f"{casting_seed_note}"
                    "Define asymmetric character knowledge states, moral ambivalence, hard behavioral prohibitions, and visual casting metadata.\n"
                    "Constraints:\n"
                    f"{banned_rule}"
                    "- `status` MUST be one of: alive | dead | missing | incapacitated.\n"
                    f"{presence_rules}"
                    "- `hard_prohibitions` MUST be a non-empty list of concrete strings for every character.\n"
                    "- `syntactic_rhythm`: require SHARPLY CONTRASTING spoken speech fingerprints across the entire cast driven by WORLDVIEW, status defense, and behavioral subtext (vary sentence length, formality, hedging vs. bluntness, domain idiom, and interruption habits — especially between characters of similar age or gender so blind speaker verification easily distinguishes every voice); NEVER rely on repetitive single-word catchphrases or verbal tics (e.g. pet interjections like 'piffle', 'bollocks', 'rubbish', 'checksum', 'non-compliant' repeated across scenes), robotic interrogation rules, or miniature lectures.\n"
                    "- `voice_fingerprint`: REQUIRED structured object `{target_words_per_sentence, contraction_policy ('high'|'low'|'mixed'), question_habit ('frequent'|'rare'|'rhetorical'), punctuation_rhythm, domain_lexicon: [3-4 occasional register words ONLY — NEVER a mandatory per-scene buzzword checklist], forbidden_vocabulary: [str]}`. Assign ORTHOGONAL profiles across the cast (e.g., at least one formal `contraction_policy: \"low\"` character with longer compound clauses, one clipped `short (4-7 words)` `contraction_policy: \"high\"` character, one `question_habit: \"frequent\"` character, and mutually disjoint `forbidden_vocabulary` banning shared procedural/forensic clichés and repetitive catchphrase tics).\n"
                    "- `moral_tier`: REQUIRED one of `'paragon' | 'flawed' | 'egoist' | 'antagonist'` (tag ruthless, blackmailing, corrupt, or self-serving characters as `'egoist'` or `'antagonist'` so actor role-play routes without safety sanitization).\n"
                    "- `arc_voice_shift`: 1 concise sentence describing how this character's defensive register cracks into raw, plain human speech under Act II-III pressure.\n"
                    "- `lexical_exemplars`: 2-3 brief, mutually distinct cadence/register samples ONLY (reflecting that character's unique syntax and worldview, NEVER catchphrases or verbal tics to repeat verbatim).\n"
                    "- `nss_dna`: concise physical appearance for visual turnaround (age range, build, hair, wardrobe, distinguishing trait, neutral calm expression; no transient emotions; may be empty for `voice_only` speakers).\n"
                    "- `aliases`: short screenplay dialogue cue names (e.g. first name).\n"
                    "Return JSON: {facts: [{fact_id, summary, established_scene}], characters: [{char_id, name, aliases, status, presence, "
                    "current_location_id, known_fact_ids, age, sex, nss_dna, wardrobe_default, voice_profile, "
                    "syntactic_rhythm, voice_fingerprint, moral_tier, arc_voice_shift, lexical_exemplars, hidden_wound, conscious_objective, moral_ambivalence, hard_prohibitions}]}."
                ),
                purpose="architect_03_dossiers",
                tier=ModelTier.FRONTIER.value,
                response_json=True,
                max_output_tokens=24576,
                metadata={
                    "format_type": charter.get("format_type", "feature"),
                    "max_on_camera_characters": max_on_cam,
                    "max_voice_only_characters": max_vo,
                },
            )
        )
        data = _as_json_dict(resp.raw_json, list_key="characters")
        chars = data.get("characters") or []
        if not chars:
            raise ArchitectureValidationError("ARCH_NO_CHARACTERS", "Dossier generation returned zero characters.")

        if banned_names:
            banned_lower = {b.lower() for b in banned_names}
            for c in chars:
                cname_check = str(c.get("name") or c.get("char_id") or "")
                tokens = {t.lower() for t in re.findall(r"[A-Za-z]+", cname_check)}
                hits = sorted(tokens & banned_lower)
                if hits:
                    logger.warning(
                        "[Phase A 3/6] Character '%s' contains banned cliché name token(s) %s.",
                        cname_check,
                        hits,
                    )

        if max_on_cam is not None:
            on_cam_count = sum(
                1 for c in chars if normalize_character_presence(c.get("presence")) == "on_camera"
            )
            if on_cam_count > int(max_on_cam):
                raise ArchitectureValidationError(
                    "ARCH_CAST_CAP_EXCEEDED",
                    f"Planned {on_cam_count} on_camera characters exceeds charter max_on_camera_characters={max_on_cam}.",
                )

        ws = WorldState.load(self.project_dir)
        for idx, f_item in enumerate(data.get("facts") or [], start=1):
            fid = str(f_item.get("fact_id") or f_item.get("id") or f"FACT_{idx}")
            ws.entities.facts[fid] = FactRecord(
                fact_id=fid,
                summary=str(f_item.get("summary") or ""),
                truth_value=bool(f_item.get("truth_value", True)),
                established_scene=str(f_item.get("established_scene") or ("E01_C01" if is_ls else "S001")),
            )

        for idx, c in enumerate(chars, start=1):
            cid = str(c.get("char_id") or c.get("id") or canonicalize_id(c.get("name") or f"CHAR_{idx}"))
            cname = str(c.get("name") or cid)
            prohibs = [str(p) for p in (c.get("hard_prohibitions") or []) if str(p).strip()]
            if not prohibs:
                raise ArchitectureValidationError(
                    "ARCH_MISSING_PROHIBITIONS",
                    f"Character {cid} is missing hard_prohibitions.",
                )
            aliases: list[str] = []
            seen_a: set[str] = set()
            cand_aliases = list(c.get("aliases") or [])
            bare_id = re.sub(r"^CHAR_", "", cid, flags=re.IGNORECASE).strip()
            if bare_id:
                cand_aliases.append(bare_id)
            first_tok = next((t for t in re.split(r"[^A-Za-z]+", cname) if t), "")
            if first_tok:
                cand_aliases.append(first_tok.upper())
            cand_aliases.append(cname)
            for a in cand_aliases:
                clean_a = str(a).strip()
                if clean_a and clean_a.lower() not in seen_a:
                    seen_a.add(clean_a.lower())
                    aliases.append(clean_a)
            raw_loc_id = str(c.get("current_location_id") or "")
            resolved_loc = ws.entities.resolve_location(raw_loc_id) if raw_loc_id and ws.entities.locations else None
            ws.entities.characters[cid] = CharacterRecord(
                char_id=cid,
                name=cname,
                aliases=aliases,
                status=normalize_character_status(c.get("status")),
                presence=normalize_character_presence(c.get("presence")),
                current_location_id=resolved_loc or raw_loc_id,
                known_fact_ids=[str(fid) for fid in (c.get("known_fact_ids") or [])],
                nss_dna=str(c.get("nss_dna") or ""),
                age=str(c.get("age") or ""),
                sex=str(c.get("sex") or ""),
                wardrobe_default=str(c.get("wardrobe_default") or ""),
                voice_profile=str(c.get("voice_profile") or ""),
            )
            raw_fp = c.get("voice_fingerprint")
            fp_dict = dict(raw_fp) if isinstance(raw_fp, dict) else {}
            raw_mt = str(c.get("moral_tier") or "").strip()
            ws.personas[cid] = PersonaDossier(
                char_id=cid,
                syntactic_rhythm=str(c.get("syntactic_rhythm") or ""),
                lexical_exemplars=[str(x) for x in (c.get("lexical_exemplars") or [])],
                hidden_wound=str(c.get("hidden_wound") or ""),
                conscious_objective=str(c.get("conscious_objective") or ""),
                moral_ambivalence=str(c.get("moral_ambivalence") or ""),
                hard_prohibitions=prohibs,
                voice_fingerprint=fp_dict,
                moral_tier=normalize_moral_tier(raw_mt) if raw_mt else "",
                arc_voice_shift=str(c.get("arc_voice_shift") or ""),
            )
        seen_fp_sigs: dict[tuple[str, str, str], str] = {}
        for cid, rec in ws.entities.characters.items():
            if rec.presence != "on_camera":
                continue
            fp = ws.personas[cid].voice_fingerprint
            sig = (
                str(fp.get("target_words_per_sentence") or "").strip().lower(),
                str(fp.get("contraction_policy") or "").strip().lower(),
                str(fp.get("question_habit") or "").strip().lower(),
            )
            if any(sig) and sig in seen_fp_sigs:
                logger.warning(
                    "[Phase A 3/6] On-camera characters %s and %s share identical voice_fingerprint signature %s.",
                    seen_fp_sigs[sig],
                    cid,
                    sig,
                )
            elif any(sig):
                seen_fp_sigs[sig] = cid
        ws.save(self.project_dir)
        self._write_plan("03_character_dossiers.json", data)
        return data

    def generate_plot_spine(
        self,
        charter: dict[str, Any],
        world_rules: dict[str, Any],
        dossiers: dict[str, Any],
        *,
        use_fork_search: bool = True,
    ) -> dict[str, Any]:
        prefix = self.build_stable_prefix(charter, world_rules)
        fork_summary = ""
        if use_fork_search:
            forks = ForkSearchEngine(self.router)
            midpoint_fork = forks.explore_fork(
                "midpoint_twist",
                stable_prefix=prefix,
                fork_context=f"Premise: {charter.get('premise', '')}",
            )
            self._write_plan("forks/midpoint_twist.json", midpoint_fork)
            if midpoint_fork["selected"]:
                top = midpoint_fork["selected"][0]
                fork_summary = f"Selected Midpoint Fork: {top['title']} — {top['logline']}"

        concept_brief = charter.get("concept_brief") if isinstance(charter.get("concept_brief"), dict) else {}
        anchor_hooks = ""
        ladder = concept_brief.get("escalation_ladder") if isinstance(concept_brief.get("escalation_ladder"), dict) else {}
        if concept_brief.get("episode_1_hook") or concept_brief.get("season_finale_payoff") or ladder:
            ladder_bits = ""
            if ladder.get("ep3_power_flip") or ladder.get("ep6_cost"):
                ladder_bits = (
                    f" | Ep3 Flip='{ladder.get('ep3_power_flip', '')}'"
                    f" | Ep6 Cost='{ladder.get('ep6_cost', '')}'"
                )
            anchor_hooks = (
                f"Concept Anchor Beats: Ep1 Hook='{concept_brief.get('episode_1_hook', '')}'"
                f"{ladder_bits} | "
                f"Finale Payoff='{concept_brief.get('season_finale_payoff', '')}'\n"
            )
        banned_names = _load_banned_cliche_names()
        banned_spine_note = (
            f"BANNED CLICHE NAMES (never assign to off-screen victims, relatives, or new minor names): {', '.join(banned_names)}.\n"
            if banned_names
            else ""
        )
        cast_lines: list[str] = []
        for c in dossiers.get("characters") or []:
            if not isinstance(c, dict):
                continue
            cid = str(c.get("char_id") or c.get("name") or "").strip()
            cname = str(c.get("name") or cid).strip()
            pres = str(c.get("presence") or "on_camera").strip()
            role_txt = str(c.get("conscious_objective") or c.get("voice_profile") or "").strip()
            if len(role_txt) > 140:
                role_txt = role_txt[:137].rstrip() + "..."
            role_clause = f" | {role_txt}" if role_txt else ""
            cast_lines.append(f"- {cid}: {cname} [{pres}]{role_clause}")
        cast_block = (
            "CANONICAL CAST (IMMUTABLE NAMES & ROLES):\n" + "\n".join(cast_lines) + "\n"
            if cast_lines
            else "CANONICAL CAST (IMMUTABLE NAMES & ROLES): (none)\n"
        )
        fact_lines: list[str] = []
        for f_item in (dossiers.get("facts") or [])[:12]:
            if not isinstance(f_item, dict):
                continue
            fid = str(f_item.get("fact_id") or f_item.get("id") or "").strip()
            summ = str(f_item.get("summary") or "").strip()
            if not summ:
                continue
            if len(summ) > 180:
                summ = summ[:177].rstrip() + "..."
            fact_lines.append(f"- [{fid or 'FACT'}] {summ}")
        facts_block = (
            "ESTABLISHED DOSSIER FACTS (IMMUTABLE OFF-SCREEN NAMES & PREMISE FACTS):\n"
            + "\n".join(fact_lines)
            + "\n"
            if fact_lines
            else ""
        )
        is_forensic = _is_forensic_procedural_story(charter)
        if is_forensic:
            mechanism_rules = (
                "- Whenever the story relies on clocks, alibis, logs, audits, or physical timelines, lock ONE single auditable `forensic_timeline` (`[{time_mark, event, artifact_or_witness, verified_delta_min}]`) with verified arithmetic deltas, plus `decisive_proof_chain` (exact logical/arithmetic proof of guilt AND what rules out alternate suspects/carriers), and `human_stakes` (who beyond core suspects benefits from the cover-up or pays when exposed, dramatizable inside the standing sets in Episodes 1-4).\n"
                "- Lock 2-3 simple, audience-legible core rules in `rule_ledger` (MAX 3 rules: `[{rule_id, name, trigger_and_effect, loophole_or_cost, planted_in}]`) — keep the institutional/procedural setup clean with NO nested statutory subsections, redundant override riders, or Rube Goldberg paperwork; drive conflict through human choices, personal secrets, and moral traps rather than legal fine print, and plant any Act III exception explicitly before Act III (`planted_in`).\n"
            )
        else:
            mechanism_rules = (
                "- HUMAN-LEVERAGE & PERSONAL CLIMAX MODE (NOT A COMPLIANCE PROCEDURAL): Keep `forensic_timeline` lightweight (only 3-6 major chronological turning-point clock marks if a single-night countdown applies, or `[]`) — NEVER turn a personal/domestic/character drama into a forensic audit, multi-part cipher puzzle, or timestamp-recital procedural.\n"
                "- `decisive_proof_chain` MUST define the decisive human secret, betrayal, or undeniable personal/physical reveal resolved FACE-TO-FACE by the on-camera leads — explicitly FORBID off-screen compliance officers, distant bureaucrats, or third-party voice-only referees arbitrating the climax via rule recitations.\n"
                "- Lock at most 2-3 simple, human-legible constraints in `rule_ledger` (MAX 3 rules: `[{rule_id, name, trigger_and_effect, loophole_or_cost, planted_in}]`) — e.g. one countdown deadline, room lock, or personal bargain, with ZERO banking-compliance ciphers, multi-fragment serial derivations, statutory sub-clauses, or bureaucratic checklists; and lock the exact canonical name, role, and gender of any off-screen affected person in `human_stakes` so it never drifts across episodes.\n"
            )
        resp = self.router.call(
            PromptPacket(
                stable_prefix=prefix,
                dynamic_suffix=(
                    f"{cast_block}"
                    f"{facts_block}"
                    "IMMUTABLE CAST & FACT LOCK: Use the exact character names, roles, and off-screen victim/target names "
                    "from CANONICAL CAST and ESTABLISHED DOSSIER FACTS above — NEVER swap roles between characters "
                    "(e.g. Judge vs. Clerk) or rename established off-screen characters.\n"
                    f"{fork_summary}\n"
                    f"{anchor_hooks}"
                    f"{banned_spine_note}"
                    "Mandate >= 2 subplots: explicitly include an interpersonal B-Plot (shifting alliance/power faultline between leads) "
                    "AND a recurring behavioral C-Plot human runner (a small, petty, status-obsessed or tactile motif that gives scenes "
                    "comedic/human air and collides with the A-Plot in the climax), explicit non-empty Catalyst, Midpoint shift, All Is Lost, Climax, "
                    f"and integer planned_flashbacks <= {charter.get('max_flashbacks', 15)}.\n"
                    "- SCRIPT COORDINATOR'S CANONICAL EXHIBIT & PROPER-NOUN SHEET: Lock 2-4 high-impact tactile physical artifacts "
                    "(MAX 3-4 for contained bottle series — avoid drowning human emotion in 10+ alphanumeric serial numbers!) in `canonical_exhibits` "
                    "(`[{exhibit_id, label, ref_code, description, owner_or_subject, introduced_in}]`, e.g. `Box 19`, `Envelope 74`), "
                    "and 3-6 off-screen people/dates/case names in `canonical_proper_nouns` (`[{name, role_or_type, notes}]`) "
                    "so labels and spellings never drift across episodes.\n"
                    f"{mechanism_rules}"
                    "Return JSON: {catalyst, midpoint, all_is_lost, climax, planned_flashbacks, subplots, withholding_plan, forensic_timeline, decisive_proof_chain, human_stakes, rule_ledger, canonical_exhibits, canonical_proper_nouns}."
                ),
                purpose="architect_04_spine",
                tier=ModelTier.FRONTIER.value,
                response_json=True,
                max_output_tokens=16384,
            )
        )
        spine = _as_json_dict(resp.raw_json)
        subplots = spine.get("subplots") or []
        if len(subplots) < 2:
            raise ArchitectureValidationError(
                "ARCH_SUBPLOT_DEFICIT",
                f"Plot spine requires >= 2 integrated subplots; got {len(subplots)}.",
            )
        max_fb = int(charter.get("max_flashbacks") or 15)
        raw_fb = spine.get("planned_flashbacks") or 0
        fb_count = len(raw_fb) if isinstance(raw_fb, list) else _coerce_int(raw_fb, 0)
        if fb_count > max_fb:
            raise ArchitectureValidationError(
                "ARCH_FLASHBACK_CAP",
                f"Planned flashbacks {fb_count} exceeds cap {max_fb}.",
            )
        for req_key in ("catalyst", "midpoint", "all_is_lost", "climax"):
            if not str(spine.get(req_key) or "").strip():
                raise ArchitectureValidationError("ARCH_MISSING_TURNING_POINT", f"Missing {req_key} in plot spine.")

        spine = self._verify_and_repair_spine_clock(charter, spine)
        self._write_plan("04_plot_spine_and_subplots.json", spine)
        return spine

    def _verify_and_repair_spine_clock(
        self,
        charter: dict[str, Any],
        spine: dict[str, Any],
        *,
        extra_directive: str = "",
    ) -> dict[str, Any]:
        """Verify forensic_timeline math deterministically and repair chronology inversions once."""
        from ..verify.forensic_clock import verify_forensic_timeline

        clock_rep = verify_forensic_timeline(spine)
        inversions = [i for i in clock_rep.issues if i.code == "CLOCK_CHRONOLOGY_INVERSION"]
        if (not inversions and not extra_directive) and clock_rep.corrected_timeline is not None:
            logger.warning(
                "[Phase A 4/6] Auto-corrected %d forensic_timeline delta mismatch(es).",
                len(clock_rep.issues),
            )
            spine["forensic_timeline"] = clock_rep.corrected_timeline
            return spine
        if inversions or extra_directive:
            issue_lines = "\n".join(f"- {i.message}" for i in clock_rep.issues)
            repair_note = extra_directive or f"Fix these forensic_timeline errors:\n{issue_lines}"
            trigger_reasons: list[str] = []
            if clock_rep.issues:
                trigger_reasons.append(f"{len(clock_rep.issues)} clock issue(s)")
            if extra_directive:
                trigger_reasons.append("red-team proof/rule directive")
            logger.warning(
                "[Phase A 4/6] Spine proof/clock repair triggered (%s).",
                ", ".join(trigger_reasons) or "directive",
            )
            prefix = self.build_stable_prefix(charter)
            resp = self.router.call(
                PromptPacket(
                    stable_prefix=prefix,
                    dynamic_suffix=(
                        f"CURRENT SPINE:\n{json.dumps(spine, indent=2)}\n\n"
                        f"REPAIR DIRECTIVE:\n{repair_note}\n\n"
                        "Preserve the premise, subplots, and turning points; fix `forensic_timeline`, "
                        "`decisive_proof_chain`, `human_stakes`, `rule_ledger` (MAX 3 simple core rules, no nested sub-clauses), "
                        "`canonical_exhibits`, and `canonical_proper_nouns` "
                        "so all timestamps are chronologically ordered with exact `verified_delta_min` integers, exhibit IDs/numbers never conflict, the decisive proof proves culpability, and institutional/procedural rules never contradict.\n"
                        "Return full updated JSON: {catalyst, midpoint, all_is_lost, climax, planned_flashbacks, "
                        "subplots, withholding_plan, forensic_timeline, decisive_proof_chain, human_stakes, rule_ledger, canonical_exhibits, canonical_proper_nouns}."
                    ),
                    purpose="architect_04_spine_repair",
                    tier=ModelTier.FRONTIER.value,
                    response_json=True,
                    max_output_tokens=16384,
                    metadata={"repair_issues": [i.to_dict() for i in clock_rep.issues]},
                )
            )
            repaired = _as_json_dict(resp.raw_json)
            if repaired:
                merged = dict(spine)
                merged.update(repaired)
                post_rep = verify_forensic_timeline(merged)
                if post_rep.corrected_timeline is not None:
                    merged["forensic_timeline"] = post_rep.corrected_timeline
                return merged
        return spine

    def generate_eight_sequences(self, charter: dict[str, Any], spine: dict[str, Any]) -> dict[str, Any]:
        prefix = self.build_stable_prefix(charter)
        is_ls = _is_limited_series(charter)
        expected_seqs = int(charter.get("episode_count") or 6) if is_ls else 8
        ch_per_ep = int(charter.get("chapters_per_episode") or 5)
        ep_min = int(charter.get("episode_pages_min") or 10)
        ep_max = int(charter.get("episode_pages_max") or 12)
        if is_ls:
            seq_prompt = (
                f"Spine: {json.dumps(spine)}\n"
                f"Return EXACTLY {expected_seqs} Episode Plan objects (sequence_num 1..{expected_seqs}, episode_num 1..{expected_seqs}):\n"
                f"- Act mapping: Episode 1 -> act_num=1; Episodes 2..{max(2, expected_seqs - 1)} -> act_num=2; Episode {expected_seqs} -> act_num=3.\n"
                f"- Act II (act_num=2) active_choice_count / total_scene_count MUST be >= 0.60.\n"
                f"- Each episode targets {ep_min}-{ep_max} pages across total_scene_count={ch_per_ep} chapters and ends on a concrete `cliffhanger_hook`.\n"
                "- 5-BEAT EPISODIC ESCALATION (ONE MAJOR TURN PER EPISODE): Structure each episode as a cohesive 5-beat arc leading to 1 irreversible `cliffhanger_hook` (pressure/fallout -> complication -> confrontation/temptation -> forced personal choice -> episode turn). NEVER repeat the same distinction across episodes or stack statutory sub-clauses; drive conflict through behavior and personal stakes (never end multiple episodes on pending lab results).\n"
                "- ACT II-B ANTI-PADDING (EPISODES 4-5): Episodes 4 and 5 MUST NOT spend chapters re-confirming Episode 3's reveal or trying multiple failed procedural/technical workarounds in a row. Each of Episodes 4 and 5 MUST hinge on an irreversible interpersonal betrayal, alliance fracture, or active personal sacrifice where a character changes the rules of play (not merely finding another document or closing a variation of the same escape route).\n"
                "- SEED HUMAN STAKES EARLY: Dramatize the community/collateral cost from `human_stakes` inside the standing sets during Episodes 1-4 so the finale rupture lands emotionally.\n"
                "- EXPLICIT A/B/C-PLOT ALLOCATION: Every episode MUST define `a_plot_goal` (external crisis/clock), `b_plot_arc` (shifting alliance or power struggle between leads), and `c_plot_runner` (small, petty, behavioral/tactile human runner that adds comedic/human air and collides with the A-Plot).\n"
                "Return JSON: {sequences: [{sequence_num, episode_num, title, act_num, dramatic_question, target_pages, "
                "cliffhanger_hook, a_plot_goal, b_plot_arc, c_plot_runner, active_choice_count, total_scene_count}]}."
            )
        else:
            seq_prompt = (
                f"Spine: {json.dumps(spine)}\n"
                "Return EXACTLY 8 sequence objects (sequence_num 1..8 across act_num 1, 2, 3) with "
                "Act II (act_num=2) active_choice_count / total_scene_count >= 0.60.\n"
                "- ACT II-B ANTI-PADDING (SEQUENCES 5-6): Sequences 5-6 MUST escalate via active character betrayals, alliance shifts, or irreversible sacrifices — never pad Act II-B with consecutive failed procedural workarounds or re-confirming an already-established midpoint reveal.\n"
                "Return JSON: {sequences: [{sequence_num, title, act_num, dramatic_question, target_pages, "
                "active_choice_count, total_scene_count}]}."
            )
        resp = self.router.call(
            PromptPacket(
                stable_prefix=prefix,
                dynamic_suffix=seq_prompt,
                purpose="architect_05_sequences",
                tier=ModelTier.FRONTIER.value,
                response_json=True,
                max_output_tokens=8192,
                metadata={
                    "format_type": charter.get("format_type", "feature"),
                    "expected_sequences": expected_seqs,
                    "chapters_per_episode": ch_per_ep if is_ls else None,
                    "episode_pages_min": ep_min if is_ls else None,
                    "episode_pages_max": ep_max if is_ls else None,
                },
            )
        )
        data = _as_json_dict(resp.raw_json, list_key="sequences")
        seqs = data.get("sequences") or []
        if len(seqs) != expected_seqs:
            raise ArchitectureValidationError(
                "ARCH_SEQUENCE_COUNT",
                f"Expected {expected_seqs} sequences, got {len(seqs)}.",
            )
        act2 = [s for s in seqs if int(s.get("act_num") or 0) == 2]
        if act2:
            active = sum(int(s.get("active_choice_count") or 0) for s in act2)
            total = max(1, sum(int(s.get("total_scene_count") or 1) for s in act2))
            if (active / total) < 0.60:
                raise ArchitectureValidationError(
                    "ARCH_ACT2_AGENCY",
                    f"Act II active-choice ratio {active/total:.0%} is below 60%.",
                )
        self._write_plan("05_eight_sequence_architecture.json", data)
        return data

    def _generate_beat_chunk(
        self,
        *,
        prefix: str,
        chunk_seqs: list[dict[str, Any]],
        char_ids: list[str],
        prior_cards: list[BeatCard],
        prior_obligations: list[dict[str, Any]],
        canonical_locations: list[str] | None = None,
        charter: dict[str, Any] | None = None,
        char_labels: list[str] | None = None,
        repair_note: str = "",
        proof_ledger: str = "",
        pilot_discoveries: dict[str, Any] | None = None,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        seq_nums = [int(s.get("sequence_num") or 0) for s in chunk_seqs]
        last_sid = prior_cards[-1].scene_id if prior_cards else "NONE"
        planted_ids = [str(ob.get("obligation_id") or "") for ob in prior_obligations if ob.get("obligation_id")]
        is_ls = _is_limited_series(charter or {})
        ch_per_ep = int((charter or {}).get("chapters_per_episode") or 5)
        expected_seqs = int((charter or {}).get("episode_count") or 6) if is_ls else 8
        loc_block = (
            "Canonical Locations (EVERY slugline MUST reuse one of these exact location names + time-of-day):\n"
            + "\n".join(f"  - {loc_line}" for loc_line in canonical_locations)
            + "\n"
            if canonical_locations
            else ""
        )
        chars_display = char_labels if char_labels else char_ids
        ls_rules = ""
        ls_fields = ""
        if is_ls:
            ls_rules = (
                f"- LIMITED SERIES CHAPTER STRUCTURE (5-BEAT EPISODE ARC): Emit EXACTLY {ch_per_ep} chapters per episode (`scene_id` format `E01_C01`..`E{expected_seqs:02d}_C{ch_per_ep:02d}`), with `episode_num` matching `sequence_num` and `chapter_num` 1..{ch_per_ep}.\n"
                "  Shape the episode as one cohesive 5-beat escalation (Ch1: immediate interpersonal fallout/pressure; Ch2: character friction/moral complication; Ch3: confrontation, temptation, or secret bargain; Ch4: forced choice removing a safe option; Ch5: the episode's single major irreversible turn) — DO NOT invent a brand-new paperwork widget or statutory loophole every 2 minutes.\n"
                "- PACING CLOCK: Set `target_eighths` between 15 and 19 (~2.0 pages / 2 minutes per chapter, totaling 10-12 pages per episode).\n"
                "- `epistemic_reversal`: REQUIRED non-empty description of what shifts at the end of this chapter (on Ch1-Ch4, prefer an interpersonal leverage flip, secret exposed, or alliance shift; on Ch5, the episode's major irreversible turn — NEVER restate a prior chapter's distinction).\n"
                "- `actor_losing_leverage`, `closed_escape_route`, `new_constraint_gained`: REQUIRED non-empty plain strings specifying (1) which character loses cover/alibi/leverage, (2) which interpersonal or tactical escape route closes (NEVER repeat an earlier chapter's closed route), and (3) what concrete constraint/deadline forces the next beat.\n"
                "- `hero_prop_focus`: concrete physical prop or active station focal point for $PROP insert & kinetic staging coverage (e.g. 'tea_trolley', 'switchboard_cord', 'tape_reel').\n"
                "- `suppressed_pressures`: JSON object `{char_id: 1-sentence private fear/secret this character MUST hide aloud in this scene}`.\n"
                "- `shared_common_ground`: JSON array of 0-2 brief strings naming shared history/secrets between two specific scene partners so neither states them on-the-nose.\n"
                "- `causal_mechanism`: concise entity-stripped mechanism tag (`<cause> -> <tactic> -> <outcome>`, e.g. `'bribe_rejected -> covert_prop_swap -> ally_defects'`) — NEVER recycle the same mechanism across chapters.\n"
                "- SEASON PROP-TIC CAP: Recurring personal/wardrobe tics (e.g. a snagged hem, pocket watch, chipped mug) may appear in AT MOST 3 earned chapters across the entire season (Plant -> Midpoint Crack -> Finale Payoff) — NEVER repeat the same personal tic in every chapter.\n"
                "- A/B/C-PLOT QUOTA PER EPISODE: Populate `plot_strand` (`A`, `A+B`, `A+C`, `B+C`, or `A+B+C`) and `c_plot_beat` on chapters. Across the 5 chapters of this episode, at least 2 chapters MUST advance the interpersonal `B`-strand alliance/power shift, and at least 2 chapters (with a collision/payoff in Ch4 or Ch5) MUST carry a non-empty behavioral `c_plot_beat` (human texture/petty friction, NOT paperwork).\n"
                "- AUDIT-SAFE CLOCKS & CANONICAL EXHIBITS: Reuse ONLY exact clock marks, verified minute deltas, and `canonical_exhibits` / `canonical_proper_nouns` from the Script Coordinator Sheet; in the final episode, put the decisive proof inference visibly on the table.\n"
                "- Keep `voice_only` speakers remote over phone/intercom/wiretap; never place them physically in the room.\n"
            )
            ls_fields = (
                ", episode_num, chapter_num, epistemic_reversal, actor_losing_leverage, "
                "closed_escape_route, new_constraint_gained, hero_prop_focus, plot_strand, c_plot_beat, "
                "suppressed_pressures, shared_common_ground, causal_mechanism"
            )
        act2b_seqs = {max(2, expected_seqs - 2), max(2, expected_seqs - 1)} if is_ls else {5, 6}
        act2b_rule_block = ""
        if any(sn in act2b_seqs for sn in seq_nums):
            act2b_rule_block = (
                "ACT II-B ANTI-PADDING RULE (STRICT):\n"
                "- At most ONE chapter in this episode/sequence may end on a failed technical or procedural workaround; "
                "NEVER schedule two consecutive failed-workaround or re-verification chapters.\n"
                "- At least THREE chapters in this episode (or the majority of scenes in this sequence) MUST turn on an active interpersonal move — "
                "a betrayal, coerced bargain, alliance flip, secret trade, or irreversible personal sacrifice that alters who holds leverage or changes the rules of play "
                "(not merely proving what the prior episode already established).\n"
            )
        prior_rev_lines = [
            f"  - {c.scene_id}: closed='{c.closed_escape_route or c.epistemic_reversal}'"
            for c in prior_cards[-20:]
            if (c.closed_escape_route or c.epistemic_reversal)
        ]
        prior_rev_block = (
            "ALREADY-USED CHAPTER REVERSALS / CLOSED ESCAPE ROUTES (DO NOT REPEAT OR PARAPHRASE):\n"
            + "\n".join(prior_rev_lines)
            + "\n"
            if prior_rev_lines
            else ""
        )
        pilot_block = ""
        if isinstance(pilot_discoveries, dict) and pilot_discoveries:
            pilot_lines: list[str] = [
                "PILOT DISCOVERIES FROM EPISODE 1 (LEAN INTO THESE SPARKED DYNAMICS, VOICE CONTRASTS, VISUAL MOTIFS & C-PLOT RUNNERS IN EPISODES 2-6):"
            ]
            for dyn in (pilot_discoveries.get("sparked_dynamics") or [])[:5]:
                if str(dyn).strip():
                    pilot_lines.append(f"  - Sparked Dynamic: {str(dyn).strip()}")
            for runner in (pilot_discoveries.get("emerging_c_plot_runners") or [])[:4]:
                if str(runner).strip():
                    pilot_lines.append(f"  - C-Plot Runner: {str(runner).strip()}")
            for motif in (pilot_discoveries.get("visual_motifs") or [])[:4]:
                if str(motif).strip():
                    pilot_lines.append(f"  - Visual Motif: {str(motif).strip()}")
            for adj in (pilot_discoveries.get("ep2_6_adjustments") or [])[:6]:
                if isinstance(adj, dict) and str(adj.get("adjustment") or "").strip():
                    ep_t = adj.get("episode_num")
                    pilot_lines.append(f"  - Ep {ep_t or '?'} Adjustment: {str(adj['adjustment']).strip()}")
            if len(pilot_lines) > 1:
                pilot_block = "\n".join(pilot_lines) + "\n"
        logger.info(
            "[Phase A 6/6] Generating beat cards for sequences %s (prior scenes=%d)...",
            seq_nums,
            len(prior_cards),
        )
        pkt = PromptPacket(
            stable_prefix=prefix,
            dynamic_suffix=(
                f"Generate beat cards ONLY for these sequences (sequence_nums={seq_nums}):\n"
                f"{json.dumps(chunk_seqs)}\n"
                f"Characters: {chars_display} (IMPORTANT: use ONLY bare char_id values like 'C1' in `participating_chars` and `private_objectives` keys — NEVER append '(on_camera)' or '(voice_only)' annotations)\n"
                f"{loc_block}"
                f"{(proof_ledger + chr(10)) if proof_ledger else ''}"
                f"{pilot_block}"
                f"{prior_rev_block}"
                f"Continuity Context: prior_scene_count={len(prior_cards)}, last_scene_id={last_sid}, "
                f"already_planted_obligations={planted_ids}\n"
                "Schema constraints:\n"
                "- `private_objectives` MUST be a JSON object mapping `{char_id: objective_str}`, never a flat string.\n"
                "- `participating_chars`, `expected_state_mutations`, `obligations_to_plant`, and `obligations_to_payoff` MUST be JSON arrays of strings.\n"
                "- `target_eighths` MUST be an integer (number of 1/8-page units, e.g. 12 or 16).\n"
                "- `protagonist_active_choice` MUST be a JSON boolean (`true` or `false`), never a nested object.\n"
                "- `entering_value`, `exiting_value`, and `epistemic_reversal` MUST be plain strings, never nested objects.\n"
                "- `slugline` MUST be a standard Fountain heading (`INT. <CANONICAL LOCATION> - DAY` or `NIGHT`), never prefixed with `LOC-01:` or `interior`.\n"
                "- `third_thing`: an active, kinetic physical task or workplace/domestic labor ('Busy Witness' convention — polishing silver, plugging switchboard cords, unpacking crates, clearing a table) that forces characters to move, flank, or pause mid-action while emotional conflict simmers underneath.\n"
                f"{ls_rules}"
                f"{act2b_rule_block}"
                f"{(repair_note + chr(10)) if repair_note else ''}"
                "Return JSON: {\n"
                "  beat_cards: [{scene_id, sequence_num, slugline, entering_value, exiting_value, is_high_stakes, "
                "protagonist_active_choice, participating_chars, private_objectives: {<char_id>: <str>}, "
                f"expected_state_mutations, obligations_to_plant, obligations_to_payoff, target_eighths, summary, third_thing{ls_fields}}}],\n"
                "  obligations: [{obligation_id, kind (one of: chekhov|secret|injury|promise|subplot|setup), "
                f"description, planted_scene, expected_payoff_seq (1..{expected_seqs}), involved_entities}}]\n"
                "}"
            ),
            purpose="architect_06_beats",
            tier=ModelTier.FRONTIER.value,
            response_json=True,
            max_output_tokens=24576,
            metadata={
                "sequence_nums": seq_nums,
                "format_type": (charter or {}).get("format_type", "feature"),
                "chapters_per_episode": ch_per_ep if is_ls else None,
            },
        )
        try:
            resp = self.router.call(pkt)
        except ValueError as exc:
            if len(chunk_seqs) > 1:
                mid = len(chunk_seqs) // 2
                logger.warning(
                    "[Phase A 6/6] Beat chunk %s failed (%s); splitting into %s and %s",
                    seq_nums,
                    exc,
                    seq_nums[:mid],
                    seq_nums[mid:],
                )
                left_cards, left_obs = self._generate_beat_chunk(
                    prefix=prefix,
                    chunk_seqs=chunk_seqs[:mid],
                    char_ids=char_ids,
                    prior_cards=prior_cards,
                    prior_obligations=prior_obligations,
                    canonical_locations=canonical_locations,
                    charter=charter,
                    char_labels=char_labels,
                    proof_ledger=proof_ledger,
                    pilot_discoveries=pilot_discoveries,
                )
                left_beat_objs = [BeatCard.from_dict(b) for b in left_cards if b.get("scene_id")]
                right_cards, right_obs = self._generate_beat_chunk(
                    prefix=prefix,
                    chunk_seqs=chunk_seqs[mid:],
                    char_ids=char_ids,
                    prior_cards=prior_cards + left_beat_objs,
                    prior_obligations=prior_obligations + left_obs,
                    canonical_locations=canonical_locations,
                    charter=charter,
                    char_labels=char_labels,
                    proof_ledger=proof_ledger,
                    pilot_discoveries=pilot_discoveries,
                )
                return left_cards + right_cards, left_obs + right_obs
            raise
        raw = _as_json_dict(resp.raw_json, list_key="beat_cards")
        cards_out = [dict(c) for c in (raw.get("beat_cards") or []) if isinstance(c, dict)]
        obs_out = [dict(o) for o in (raw.get("obligations") or []) if isinstance(o, dict)]
        return cards_out, obs_out

    def generate_beat_cards(
        self,
        charter: dict[str, Any],
        world_rules: dict[str, Any],
        dossiers: dict[str, Any],
        sequences: dict[str, Any],
        *,
        sequences_per_chunk: int = 2,
        target_sequence_nums: list[int] | None = None,
        locked_prior_cards: list[BeatCard] | None = None,
        pilot_discoveries: dict[str, Any] | None = None,
    ) -> list[BeatCard]:
        prefix = self.build_stable_prefix(charter, world_rules)
        is_ls = _is_limited_series(charter)
        proof_ledger = ""
        spine_path = self.plan_dir / "04_plot_spine_and_subplots.json"
        if spine_path.exists():
            try:
                proof_ledger = format_spine_proof_ledger(
                    json.loads(spine_path.read_text(encoding="utf-8"))
                )
            except Exception:
                proof_ledger = ""
        char_ids = [
            str(c.get("char_id") or c.get("id") or canonicalize_id(c.get("name") or f"CHAR_{i}"))
            for i, c in enumerate(dossiers.get("characters") or [], start=1)
        ]
        char_labels = [
            f"{str(c.get('char_id') or c.get('id') or canonicalize_id(c.get('name') or f'CHAR_{i}'))} ({normalize_character_presence(c.get('presence'))})"
            for i, c in enumerate(dossiers.get("characters") or [], start=1)
        ]
        canonical_locations = [
            f"{_normalize_int_ext(loc.get('int_ext'))} {loc.get('canonical_name', loc.get('loc_id', ''))} (id: {loc.get('loc_id', '')})"
            for loc in (world_rules.get("locations") or [])
            if isinstance(loc, dict) and (loc.get("canonical_name") or loc.get("loc_id"))
        ]
        seq_list = list(sequences.get("sequences") or [])
        if not seq_list:
            seq_list = [{"sequence_num": 1, "title": "Main Sequence", "act_num": 1}]
        if target_sequence_nums is not None:
            wanted_seq_set = {int(n) for n in target_sequence_nums}
            seq_list = [
                s for s in seq_list
                if int(s.get("sequence_num") or s.get("episode_num") or 0) in wanted_seq_set
            ]

        locked_cards = list(locked_prior_cards or [])
        locked_sids = {c.scene_id for c in locked_cards}
        ch_per_ep = int(charter.get("chapters_per_episode") or 5)
        step = 1 if is_ls and sequences_per_chunk == 2 else max(1, int(sequences_per_chunk))
        partial_path = self.project_dir / "plan" / ".06_beat_cards_partial.json"
        completed_seq_nums: set[int] = set()
        raw_cards: list[dict[str, Any]] = []
        raw_obligations: list[dict[str, Any]] = []
        running_cards: list[BeatCard] = list(locked_cards)
        if partial_path.exists():
            try:
                p_data = json.loads(partial_path.read_text(encoding="utf-8"))
                completed_seq_nums = {int(n) for n in (p_data.get("completed_seq_nums") or []) if int(n) > 0}
                raw_cards = [dict(c) for c in (p_data.get("beat_cards") or []) if isinstance(c, dict)]
                raw_obligations = [dict(o) for o in (p_data.get("obligations") or []) if isinstance(o, dict)]
                if is_ls and completed_seq_nums:
                    by_ep_raw: dict[int, list[dict[str, Any]]] = {}
                    for idx, card_raw in enumerate(raw_cards, start=1):
                        by_ep_raw.setdefault(_beat_card_ep_key(card_raw, idx), []).append(card_raw)
                    invalid_seqs: set[int] = set()
                    for sn in sorted(completed_seq_nums):
                        errs = _validate_ls_chunk_cards(by_ep_raw.get(sn) or [], [sn], ch_per_ep)
                        if errs:
                            invalid_seqs.add(sn)
                            logger.warning(
                                "[Phase A 6/6] Evicting invalid checkpointed sequence %s: %s",
                                sn,
                                "; ".join(errs),
                            )
                    if invalid_seqs:
                        completed_seq_nums -= invalid_seqs
                        raw_cards = [
                            c
                            for idx, c in enumerate(raw_cards, start=1)
                            if _beat_card_ep_key(c, idx) in completed_seq_nums
                        ]
                running_cards = locked_cards + [
                    BeatCard.from_dict({**b, "scene_id": str(b.get("scene_id") or f"S{idx:03d}")})
                    for idx, b in enumerate(raw_cards, start=1)
                ]
                if completed_seq_nums:
                    logger.info(
                        "[Phase A 6/6] Loaded beat-card checkpoint covering sequences %s (%d beat(s))",
                        sorted(completed_seq_nums),
                        len(raw_cards),
                    )
            except Exception:
                completed_seq_nums = set()
                raw_cards = []
                raw_obligations = []
                running_cards = list(locked_cards)

        for start in range(0, len(seq_list), step):
            chunk_seqs = seq_list[start : start + step]
            chunk_seq_nums = [int(s.get("sequence_num") or 0) for s in chunk_seqs if int(s.get("sequence_num") or 0) > 0]
            if chunk_seq_nums and all(n in completed_seq_nums for n in chunk_seq_nums):
                logger.info(
                    "[Phase A 6/6] Skipping beat cards for sequences %s (already checkpointed)",
                    chunk_seq_nums,
                )
                continue
            chunk_cards, chunk_obs = self._generate_beat_chunk(
                prefix=prefix,
                chunk_seqs=chunk_seqs,
                char_ids=char_ids,
                prior_cards=running_cards,
                prior_obligations=raw_obligations,
                canonical_locations=canonical_locations,
                charter=charter,
                char_labels=char_labels,
                proof_ledger=proof_ledger,
                pilot_discoveries=pilot_discoveries,
            )
            chunk_errs = (
                _validate_ls_chunk_cards(chunk_cards, chunk_seq_nums, ch_per_ep, require_leverage_fields=False)
                if is_ls
                else []
            )
            if chunk_errs:
                repair_msg = (
                    "PREVIOUS ATTEMPT FAILED VALIDATION:\n- "
                    + "\n- ".join(chunk_errs)
                    + f"\nRegenerate sequences {chunk_seq_nums} with EXACTLY {ch_per_ep} chapters per episode, "
                    "non-empty plain strings for `epistemic_reversal`, `actor_losing_leverage`, "
                    "`closed_escape_route`, and `new_constraint_gained` on EVERY chapter, "
                    "a boolean `protagonist_active_choice`, and flat top-level fields."
                )
                logger.warning(
                    "[Phase A 6/6] Beat chunk %s failed validation (%s); retrying once with repair note.",
                    chunk_seq_nums,
                    "; ".join(chunk_errs),
                )
                retry_cards, retry_obs = self._generate_beat_chunk(
                    prefix=prefix,
                    chunk_seqs=chunk_seqs,
                    char_ids=char_ids,
                    prior_cards=running_cards,
                    prior_obligations=raw_obligations,
                    canonical_locations=canonical_locations,
                    charter=charter,
                    char_labels=char_labels,
                    repair_note=repair_msg,
                    proof_ledger=proof_ledger,
                    pilot_discoveries=pilot_discoveries,
                )
                if retry_cards:
                    chunk_cards = retry_cards
                    chunk_obs = retry_obs
                    chunk_errs = _validate_ls_chunk_cards(
                        chunk_cards, chunk_seq_nums, ch_per_ep, require_leverage_fields=False
                    )

            raw_cards.extend(chunk_cards)
            raw_obligations.extend(chunk_obs)
            if not chunk_errs:
                completed_seq_nums.update(chunk_seq_nums)
                partial_path.parent.mkdir(parents=True, exist_ok=True)
                partial_path.write_text(
                    json.dumps(
                        {
                            "completed_seq_nums": sorted(completed_seq_nums),
                            "beat_cards": raw_cards,
                            "obligations": raw_obligations,
                        },
                        indent=2,
                    ) + "\n",
                    encoding="utf-8",
                )
            running_cards = locked_cards + [
                BeatCard.from_dict({**b, "scene_id": str(b.get("scene_id") or f"S{idx:03d}")})
                for idx, b in enumerate(raw_cards, start=1)
            ]

        ws_pre = WorldState.load(self.project_dir)
        new_cards: list[BeatCard] = []
        seen_sids: set[str] = set(locked_sids)
        ep_chapter_counters: dict[int, int] = {}
        for c in locked_cards:
            if c.episode_num is not None:
                ep_chapter_counters[c.episode_num] = ep_chapter_counters.get(c.episode_num, 0) + 1
        for idx, b in enumerate(raw_cards, start=1):
            seq_n = int(b.get("sequence_num") or 1)
            ep_n = int(b.get("episode_num") or seq_n) if is_ls else None
            ch_n = None
            if is_ls and ep_n is not None:
                ep_chapter_counters[ep_n] = ep_chapter_counters.get(ep_n, 0) + 1
                ch_n = int(b.get("chapter_num") or ep_chapter_counters[ep_n])
            raw_sid = str(b.get("scene_id") or "").strip()
            default_sid = f"E{ep_n:02d}_C{ch_n:02d}" if (is_ls and ep_n and ch_n) else f"S{idx:03d}"
            sid = raw_sid if raw_sid and raw_sid not in seen_sids else default_sid
            while sid in seen_sids:
                idx += 1
                sid = f"S{idx:03d}"
            seen_sids.add(sid)
            payload = {**b, "scene_id": sid}
            raw_slug = str(payload.get("slugline") or "").strip()
            if raw_slug and ws_pre.entities.locations:
                payload["slugline"] = _canonicalize_beat_slugline(
                    raw_slug,
                    ws_pre.entities.locations,
                    ws_pre.entities.resolve_location,
                )
            if is_ls:
                payload["episode_num"] = ep_n
                payload["chapter_num"] = ch_n
            new_cards.append(canonicalize_beat_card_characters(BeatCard.from_dict(payload), ws_pre.entities))

        cards = locked_cards + new_cards

        if not cards:
            raise ArchitectureValidationError("ARCH_NO_BEATS", "Beat card generation produced 0 cards.")

        if is_ls:
            ch_per_ep = int(charter.get("chapters_per_episode") or 5)
            target_ep_nums = [
                int(s.get("episode_num") or s.get("sequence_num") or 0)
                for s in seq_list
                if int(s.get("episode_num") or s.get("sequence_num") or 0) > 0
            ]
            if not target_ep_nums:
                ep_count = int(charter.get("episode_count") or 6)
                target_ep_nums = list(range(1, ep_count + 1))
            by_ep: dict[int, list[BeatCard]] = {}
            for c in cards:
                ep_key = int(c.episode_num or c.sequence_num)
                by_ep.setdefault(ep_key, []).append(c)
            for ep_num in target_ep_nums:
                ep_cards = by_ep.get(ep_num) or []
                if len(ep_cards) != ch_per_ep:
                    raise ArchitectureValidationError(
                        "ARCH_CHAPTER_COUNT",
                        f"Episode {ep_num} generated {len(ep_cards)} chapters; expected {ch_per_ep}.",
                    )
            for c in cards:
                if not c.epistemic_reversal.strip():
                    raise ArchitectureValidationError(
                        "ARCH_MISSING_REVERSAL",
                        f"Limited-series chapter {c.scene_id} is missing epistemic_reversal.",
                    )

        # Build CausalPlotDAG and enforce acyclicity
        self._rebuild_plot_dag(cards)

        # Plant open obligations with normalized enums and deduplicated IDs
        expected_seqs = int(charter.get("episode_count") or 6) if is_ls else 8
        ws = WorldState.load(self.project_dir)
        seen_obs: set[str] = set()
        for idx, ob_raw in enumerate(raw_obligations, start=1):
            ob_id = str(ob_raw.get("obligation_id") or f"OB_{idx:03d}").strip()
            if ob_id in seen_obs:
                continue
            seen_obs.add(ob_id)
            raw_payoff = ob_raw.get("expected_payoff_seq")
            payoff_seq = min(expected_seqs, int(raw_payoff)) if raw_payoff is not None else expected_seqs
            normalized_ob = {
                **ob_raw,
                "obligation_id": ob_id,
                "expected_payoff_seq": max(1, payoff_seq),
                "kind": normalize_obligation_kind(ob_raw.get("kind")),
                "status": normalize_obligation_status(ob_raw.get("status")),
            }
            ws.obligations.plant(OpenObligation.from_dict(normalized_ob))
        ws.save(self.project_dir)

        beat_payload: dict[str, Any] = {"beat_cards": [c.to_dict() for c in cards]}
        if target_sequence_nums is not None and is_ls and len(cards) < expected_seqs * int(charter.get("chapters_per_episode") or 5):
            beat_payload["pilot_only"] = True
        self._write_plan("06_beat_cards.json", beat_payload)
        partial_path.unlink(missing_ok=True)
        return cards

    def extract_pilot_discoveries(
        self,
        ep1_scenes: list[tuple[str, str]],
        charter: dict[str, Any],
        dossiers: dict[str, Any],
        spine: dict[str, Any],
        sequences: dict[str, Any],
    ) -> dict[str, Any]:
        """Extract sparked dynamics, voice contrast, C-plot runners, and new canon from Episode 1 draft."""
        ep1_text = "\n\n".join(
            f"### {sid}\n{txt.strip()}" for sid, txt in ep1_scenes if str(txt).strip()
        )
        prefix = self.build_stable_prefix(charter)
        resp = self.router.call(
            PromptPacket(
                stable_prefix=prefix,
                dynamic_suffix=(
                    "PILOT-FIRST SEASON BREAK (POST-EPISODE-1 DISCOVERY EXTRACTION):\n"
                    "Episode 1 has now been drafted and polished on the page. Before locking Episodes 2-6, "
                    "extract what ACTUALLY sparked on the page so Episodes 2-6 lean into real chemistry instead of generic plans:\n"
                    f"CURRENT SPINE:\n{json.dumps(spine, indent=2)}\n\n"
                    f"CURRENT EPISODE PLAN:\n{json.dumps(sequences.get('sequences') or [], indent=2)}\n\n"
                    f"EPISODE 1 SCRIPT:\n{ep1_text}\n\n"
                    "Return strict JSON: {\n"
                    '  "sparked_dynamics": ["specific interpersonal tensions/comedic sparks observed in Ep 1 with short quotes"],\n'
                    '  "proven_voice_signatures": {"<char_id>": "concise note on what cadence/attitude popped on the page"},\n'
                    '  "emerging_c_plot_runners": ["small petty/human behavioral runners or tactile motifs worth paying off in Ep 2-6"],\n'
                    '  "visual_motifs": ["repeating camera/prop/lighting motifs from Ep 1"],\n'
                    '  "ep2_6_adjustments": [{"episode_num": 2, "adjustment": "concrete structural or dynamic adjustment"}],\n'
                    '  "new_canonical_exhibits": [{"exhibit_id": "EX_NEW", "label": "e.g. Box 21", "ref_code": "21", "description": "...", "owner_or_subject": "...", "introduced_in": "E01_C01"}],\n'
                    '  "new_proper_nouns": [{"name": "Exact Name", "role_or_type": "role", "notes": "introduced in Ep 1"}]\n'
                    "}."
                ),
                purpose="architect_pilot_discovery",
                tier=ModelTier.FRONTIER.value,
                response_json=True,
                temperature=0.3,
                max_output_tokens=6144,
                metadata={"episode_num": 1, "scene_count": len(ep1_scenes)},
            )
        )
        discoveries = _as_json_dict(resp.raw_json)
        self._write_plan("06c_pilot_discoveries.json", discoveries)

        # Merge any newly invented Episode 1 exhibits / proper nouns into locked 04_plot_spine_and_subplots.json
        updated_spine = dict(spine)
        changed_spine = False
        new_ex = [x for x in (discoveries.get("new_canonical_exhibits") or []) if isinstance(x, dict)]
        if new_ex:
            cur_ex = list(updated_spine.get("canonical_exhibits") or [])
            seen_ex = {
                str(e.get("exhibit_id") or e.get("ref_code") or e.get("label") or "").strip().lower()
                for e in cur_ex
                if isinstance(e, dict)
            }
            for item in new_ex:
                key = str(item.get("exhibit_id") or item.get("ref_code") or item.get("label") or "").strip().lower()
                if key and key not in seen_ex:
                    seen_ex.add(key)
                    cur_ex.append(item)
                    changed_spine = True
            updated_spine["canonical_exhibits"] = cur_ex

        new_nouns = [x for x in (discoveries.get("new_proper_nouns") or []) if isinstance(x, dict)]
        if new_nouns:
            cur_nouns = list(updated_spine.get("canonical_proper_nouns") or [])
            seen_nouns = {
                str(n.get("name") or "").strip().lower()
                for n in cur_nouns
                if isinstance(n, dict)
            }
            for item in new_nouns:
                nm = str(item.get("name") or "").strip().lower()
                if nm and nm not in seen_nouns:
                    seen_nouns.add(nm)
                    cur_nouns.append(item)
                    changed_spine = True
            updated_spine["canonical_proper_nouns"] = cur_nouns

        if changed_spine:
            self._write_plan("04_plot_spine_and_subplots.json", updated_spine)

        return discoveries

    def refine_sequences_from_pilot(
        self,
        charter: dict[str, Any],
        spine: dict[str, Any],
        sequences: dict[str, Any],
        pilot_discoveries: dict[str, Any],
    ) -> dict[str, Any]:
        """Re-break Episodes 2..N sequence plans using Episode 1 discoveries while keeping Episode 1 locked."""
        is_ls = _is_limited_series(charter)
        existing_seqs = list(sequences.get("sequences") or [])
        if not existing_seqs:
            return sequences
        ep1_seq = dict(existing_seqs[0])
        expected_seqs = int(charter.get("episode_count") or len(existing_seqs) or 6) if is_ls else len(existing_seqs)
        ch_per_ep = int(charter.get("chapters_per_episode") or 5)
        ep_min = int(charter.get("episode_pages_min") or 10)
        ep_max = int(charter.get("episode_pages_max") or 12)
        prefix = self.build_stable_prefix(charter)
        resp = self.router.call(
            PromptPacket(
                stable_prefix=prefix,
                dynamic_suffix=(
                    f"PILOT-FIRST SEASON RE-BREAK: Episode 1 is LOCKED. Refine ONLY Episodes 2..{expected_seqs} "
                    "to exploit the sparked dynamics, emerging C-plot runners, and visual motifs discovered in Episode 1, "
                    "while obeying the Spine and A/B/C-Plot discipline.\n"
                    f"SPINE:\n{json.dumps(spine, indent=2)}\n\n"
                    f"PILOT DISCOVERIES:\n{json.dumps(pilot_discoveries, indent=2)}\n\n"
                    f"LOCKED EPISODE 1:\n{json.dumps(ep1_seq, indent=2)}\n\n"
                    f"CURRENT EPISODES 2..{expected_seqs}:\n{json.dumps(existing_seqs[1:], indent=2)}\n\n"
                    f"- Keep Episodes 2..{expected_seqs} at {ep_min}-{ep_max} pages, {ch_per_ep} chapters, Act II active_choice_count / total_scene_count >= 0.60.\n"
                    "- Include `a_plot_goal`, `b_plot_arc`, `c_plot_runner`, and `cliffhanger_hook` on every episode.\n"
                    f"Return JSON: {{sequences: [<updated Episode 2..{expected_seqs} objects>]}}."
                ),
                purpose="architect_season_rebreak",
                tier=ModelTier.FRONTIER.value,
                response_json=True,
                max_output_tokens=8192,
                metadata={
                    "format_type": charter.get("format_type", "feature"),
                    "expected_sequences": expected_seqs,
                    "chapters_per_episode": ch_per_ep if is_ls else None,
                    "episode_pages_min": ep_min if is_ls else None,
                    "episode_pages_max": ep_max if is_ls else None,
                },
            )
        )
        raw = _as_json_dict(resp.raw_json, list_key="sequences")
        returned_seqs = [dict(s) for s in (raw.get("sequences") or []) if isinstance(s, dict)]
        tail_seqs = [
            s for s in returned_seqs
            if int(s.get("episode_num") or s.get("sequence_num") or 0) != 1
        ]
        if len(tail_seqs) != max(0, expected_seqs - 1):
            logger.warning(
                "[Phase A] Pilot season re-break returned %d tail sequences (expected %d); keeping existing sequences 2..%d.",
                len(tail_seqs),
                max(0, expected_seqs - 1),
                expected_seqs,
            )
            return sequences
        merged_seqs = [ep1_seq, *tail_seqs]
        out_data = {"sequences": merged_seqs, "pilot_refined": True}
        self._write_plan("05_eight_sequence_architecture.json", out_data)
        return out_data

    def _rebuild_plot_dag(self, cards: list[BeatCard]) -> CausalPlotDAG:
        dag = CausalPlotDAG()
        prev_event_id: str | None = None
        for card in cards:
            ev_id = f"EV_{card.scene_id}"
            dag.add_node(
                PlotEventNode(
                    event_id=ev_id,
                    scene_id=card.scene_id,
                    sequence_num=card.sequence_num,
                    summary=card.summary or f"{card.entering_value} -> {card.exiting_value}",
                    entering_value=card.entering_value,
                    exiting_value=card.exiting_value,
                    protagonist_active_choice=card.protagonist_active_choice,
                )
            )
            if prev_event_id:
                dag.add_edge(CausalEdge(source_event_id=prev_event_id, target_event_id=ev_id, relation="causes"))
            prev_event_id = ev_id
        dag.enforce_acyclic()
        dag_path = self.project_dir / "state" / "plot_dag.json"
        dag_path.parent.mkdir(parents=True, exist_ok=True)
        dag_path.write_text(json.dumps(dag.to_dict(), indent=2) + "\n", encoding="utf-8")
        return dag

    def run_redteam_blueprint_gate(
        self,
        charter: dict[str, Any],
        world_rules: dict[str, Any],
        dossiers: dict[str, Any],
        spine: dict[str, Any],
        sequences: dict[str, Any],
        cards: list[BeatCard],
        *,
        critic_router: ModelRouter | None = None,
        max_patch_cards: int = 16,
        similarity_threshold: float = 0.90,
        locked_scene_ids: set[str] | None = None,
    ) -> tuple[dict[str, Any], list[BeatCard], dict[str, Any]]:
        """Phase A pre-draft Red-Team Proof & Escalation Gate with surgical beat patching."""
        from ..verify.exhibit_ledger import audit_text_exhibit_claims
        from ..verify.forensic_clock import audit_text_clock_claims, verify_forensic_timeline

        is_ls = _is_limited_series(charter)
        locked_set = {str(s).strip() for s in (locked_scene_ids or set()) if str(s).strip()}
        updated_spine = dict(spine)
        updated_cards = list(cards)

        # 1. Deterministic clock-math & canonical-exhibit checks on spine & beat cards
        spine_clock_rep = verify_forensic_timeline(updated_spine)
        card_clock_issues = []
        card_exhibit_issues = []
        for c in updated_cards:
            blob = "\n".join(
                part
                for part in (
                    c.summary,
                    c.epistemic_reversal,
                    c.closed_escape_route,
                    c.new_constraint_gained,
                    c.hero_prop_focus,
                    c.c_plot_beat,
                    *c.private_objectives.values(),
                )
                if part
            )
            card_clock_issues.extend(audit_text_clock_claims(blob, updated_spine, scene_id=c.scene_id))
            card_exhibit_issues.extend(audit_text_exhibit_claims(blob, updated_spine, scene_id=c.scene_id))

        # 2. Embedding + exact-route + abstract causal-mechanism duplicate reversal check & symbolic CFPG trigger check
        ws_live = WorldState.load(self.project_dir)
        entity_toks: set[str] = set()
        for c_rec in ws_live.entities.characters.values():
            entity_toks.update(t for t in re.split(r"[^A-Za-z0-9]+", c_rec.name) if len(t) >= 3)
        for l_rec in ws_live.entities.locations.values():
            entity_toks.update(t for t in re.split(r"[^A-Za-z0-9]+", l_rec.canonical_name) if len(t) >= 4)
        dup_reversals = detect_duplicate_reversals(
            updated_cards, self.router, similarity_threshold=similarity_threshold, entity_tokens=entity_toks
        )
        cfpg_issues = audit_symbolic_obligation_triggers(updated_cards, ws_live.obligations.obligations)

        # 2b. Deterministic A-plot monoculture check when C-plot/strand fields are used or full 5-chapter episodes exist
        c_plot_monoculture_eps: list[tuple[int, str]] = []
        if is_ls:
            by_ep_cards: dict[int, list[BeatCard]] = {}
            for c in updated_cards:
                by_ep_cards.setdefault(int(c.episode_num or c.sequence_num or 1), []).append(c)
            check_c_plot = (
                any(c.c_plot_beat.strip() or c.plot_strand.strip() for c in updated_cards)
                or any(len(ep_c) >= 5 for ep_c in by_ep_cards.values())
            )
            if check_c_plot:
                for ep_n, ep_cards in sorted(by_ep_cards.items()):
                    if ep_cards and all(c.scene_id not in locked_set for c in ep_cards):
                        c_hits = sum(1 for c in ep_cards if c.c_plot_beat.strip())
                        if c_hits == 0:
                            c_plot_monoculture_eps.append((ep_n, ep_cards[-1].scene_id))

        # 3. Cross-family (or plan) blueprint critic
        active_critic = critic_router or self.router
        digest_cards = [
            {
                "scene_id": c.scene_id,
                "episode_num": c.episode_num or c.sequence_num,
                "chapter_num": c.chapter_num,
                "plot_strand": c.plot_strand,
                "c_plot_beat": c.c_plot_beat,
                "summary": c.summary,
                "epistemic_reversal": c.epistemic_reversal,
                "actor_losing_leverage": c.actor_losing_leverage,
                "closed_escape_route": c.closed_escape_route,
                "new_constraint_gained": c.new_constraint_gained,
            }
            for c in updated_cards
        ]
        spine_digest = {
            "catalyst": updated_spine.get("catalyst", ""),
            "midpoint": updated_spine.get("midpoint", ""),
            "all_is_lost": updated_spine.get("all_is_lost", ""),
            "climax": updated_spine.get("climax", ""),
            "forensic_timeline": updated_spine.get("forensic_timeline", []),
            "decisive_proof_chain": updated_spine.get("decisive_proof_chain", ""),
            "human_stakes": updated_spine.get("human_stakes", ""),
            "rule_ledger": updated_spine.get("rule_ledger", []),
            "canonical_exhibits": updated_spine.get("canonical_exhibits", []),
            "canonical_proper_nouns": updated_spine.get("canonical_proper_nouns", []),
        }
        mid_window = "Episodes 2-4" if is_ls else "Act II (Sequences 3-6)"
        expected_seqs = int(charter.get("episode_count") or 6) if is_ls else 8
        act2b_seq_set = {max(2, expected_seqs - 2), max(2, expected_seqs - 1)} if is_ls else {5, 6}
        act2b_window = f"Episodes {min(act2b_seq_set)}-{max(act2b_seq_set)}" if is_ls else "Act II-B (Sequences 5-6)"
        is_forensic = _is_forensic_procedural_story(charter)
        extra_non_forensic_rule = (
            ""
            if is_forensic
            else "\n6. `procedural_creep`: flag as `severity: \"error\"` if an off-screen compliance officer, distant lawyer/banker, or voice-only referee arbitrates the climax instead of the on-camera leads confronting each other face-to-face, OR if multi-fragment serial ciphers / bureaucratic compliance recitations crowd out personal betrayal and emotional stakes."
        )
        critic_resp = active_critic.call(
            PromptPacket(
                stable_prefix=(
                    "RED-TEAM BLUEPRINT CRITIC: Audit the pre-draft story architecture strictly BEFORE any scene is written. "
                    "Flag ONLY concrete structural defects across these categories:\n"
                    f"1. `wheel_spinning`: chapters repeating an already-established distinction instead of destroying an escape route or shifting leverage — AND specifically in {act2b_window}, flag as `severity: \"error\"` any consecutive failed procedural/technical workarounds (more than 1 per episode) or chapters that merely re-confirm a prior episode's reveal instead of staging an active betrayal, alliance flip, or personal sacrifice.\n"
                    "2. `proof_gap`: finale proves only alibi tampering/cover-up instead of direct culpability for the core crime/act and ruling out alternate suspects.\n"
                    f"3. `missing_collateral_stakes`: `human_stakes` is only named in the finale instead of actively pressuring protagonist choices in {mid_window}.\n"
                    "4. `clock_math`: timestamp or duration arithmetic contradictions across the spine and beat cards.\n"
                    "5. `rule_contradiction`: inconsistent procedural, voting, immunity, or transmission rules across beat cards; rule bloat (> 3 rules in `rule_ledger` or beat cards inventing unplanted statutory subsections/riders); or a finale mechanic/bypass used without being explicitly planted in an earlier chapter, OR undeclared exhibit/box numbers contradicting `canonical_exhibits`.\n"
                    "6. `a_plot_monoculture`: an episode that is 100% A-plot paperwork with zero B-plot relationship faultline or behavioral C-plot human runner."
                    f"{extra_non_forensic_rule}"
                ),
                dynamic_suffix=(
                    f"FORMAT: {charter.get('format_type', 'feature')} | GENRE: {charter.get('genre', 'thriller')}\n"
                    f"PLOT SPINE:\n{json.dumps(spine_digest, indent=2)}\n\n"
                    f"SEQUENCES:\n{json.dumps(sequences.get('sequences') or [], indent=2)}\n\n"
                    f"BEAT CARDS ({len(digest_cards)}):\n{json.dumps(digest_cards, indent=2)}\n\n"
                    "Return JSON: {passed: bool, findings: [{category, severity ('error'|'warn'), scene_ids: [str], diagnosis: str, fix_directive: str}], "
                    "spine_patch_needed: bool, spine_fix_directive: str}."
                ),
                purpose="architect_redteam_critic",
                tier=ModelTier.FRONTIER.value,
                response_json=True,
                temperature=0.2,
                max_output_tokens=4096,
                metadata={"format_type": charter.get("format_type", "feature"), "card_count": len(updated_cards)},
            )
        )
        critic_json = _as_json_dict(critic_resp.raw_json)
        raw_findings = [f for f in (critic_json.get("findings") or []) if isinstance(f, dict)]
        spine_patch_needed = bool(critic_json.get("spine_patch_needed", False)) or any(
            i.code == "CLOCK_CHRONOLOGY_INVERSION" for i in spine_clock_rep.issues
        )
        spine_fix_directive = str(critic_json.get("spine_fix_directive") or "").strip()

        # 4. Collect flagged scene_ids (prioritize proof_gap/clock_math/collateral_stakes & finale over dup_reversals)
        directives_by_sid: dict[str, list[str]] = {}
        priority_by_sid: dict[str, int] = {}
        index_by_sid = {c.scene_id: idx for idx, c in enumerate(updated_cards)}
        card_lookup = {c.scene_id: c for c in updated_cards}
        max_seq = max((int(c.episode_num or c.sequence_num or 1) for c in updated_cards), default=1)

        def _bump_prio(sid: str, base_prio: int) -> None:
            c_obj = card_lookup.get(sid)
            finale_bonus = 10 if (c_obj is not None and int(c_obj.episode_num or c_obj.sequence_num or 1) >= max_seq) else 0
            priority_by_sid[sid] = max(priority_by_sid.get(sid, 0), base_prio + finale_bonus)

        for iss in card_clock_issues:
            if iss.scene_id and iss.scene_id not in locked_set:
                directives_by_sid.setdefault(iss.scene_id, []).append(f"[clock_math] {iss.message}")
                _bump_prio(iss.scene_id, 100)
        for ex_iss in card_exhibit_issues:
            if ex_iss.severity == "error" and ex_iss.scene_id and ex_iss.scene_id not in locked_set:
                directives_by_sid.setdefault(ex_iss.scene_id, []).append(f"[exhibit_drift] {ex_iss.message}")
                _bump_prio(ex_iss.scene_id, 100)
        for ep_n, target_sid in c_plot_monoculture_eps:
            if target_sid not in locked_set:
                directives_by_sid.setdefault(target_sid, []).append(
                    f"[a_plot_monoculture] Episode {ep_n} has 0 behavioral C-plot beats; inject a concrete human/petty C-plot runner beat."
                )
                _bump_prio(target_sid, 75)
        for dup in dup_reversals:
            sid = str(dup.get("duplicate_scene_id") or "")
            if sid and sid not in locked_set:
                directives_by_sid.setdefault(sid, []).append(
                    f"[duplicate_reversal] {dup['reason']}; invent a distinct irreversible escape-route closure and causal mechanism."
                )
                _bump_prio(sid, 50)
        for cfpg in cfpg_issues:
            sid = str(cfpg.get("scene_id") or "")
            if sid and sid not in locked_set:
                directives_by_sid.setdefault(sid, []).append(
                    f"[{cfpg['code']}] {cfpg['reason']} Fix obligation plant/payoff ordering so every payoff fires exactly once after its trigger."
                )
                _bump_prio(sid, 90)
        def _is_act2b_sid(raw_sid: str) -> bool:
            c_obj = card_lookup.get(raw_sid.strip())
            return c_obj is not None and int(c_obj.episode_num or c_obj.sequence_num or 0) in act2b_seq_set

        promoted_act2b_wheel = False
        for finding in raw_findings:
            sev = str(finding.get("severity") or "error").lower()
            cat = str(finding.get("category") or "structural").strip().lower()
            fix = str(finding.get("fix_directive") or finding.get("diagnosis") or "").strip()
            f_sids = [str(s).strip() for s in (finding.get("scene_ids") or []) if str(s).strip()]
            if sev != "error":
                if cat == "wheel_spinning" and any(_is_act2b_sid(s) for s in f_sids):
                    promoted_act2b_wheel = True
                    target_sids_for_finding = [s for s in f_sids if _is_act2b_sid(s)]
                    base_prio = 85
                else:
                    continue
            else:
                target_sids_for_finding = f_sids
                if cat in {"proof_gap", "clock_math", "missing_collateral_stakes", "rule_contradiction"}:
                    base_prio = 100
                elif cat == "wheel_spinning" and any(_is_act2b_sid(s) for s in f_sids):
                    base_prio = 90
                else:
                    base_prio = 80
            for sid in target_sids_for_finding:
                if sid and fix and sid not in locked_set:
                    directives_by_sid.setdefault(sid, []).append(f"[{cat}] {fix}")
                    _bump_prio(sid, base_prio)

        prioritized_sids = sorted(
            (sid for sid in directives_by_sid if sid in index_by_sid and sid not in locked_set),
            key=lambda sid: (-priority_by_sid.get(sid, 0), -len(directives_by_sid[sid]), index_by_sid[sid]),
        )[:max_patch_cards]
        ordered_flagged = sorted(prioritized_sids, key=lambda sid: index_by_sid[sid])
        spine_patched = False

        # 5. Patch spine first if needed
        if spine_patch_needed:
            extra_sp = spine_fix_directive or "; ".join(
                str(f.get("fix_directive") or f.get("diagnosis") or "")
                for f in raw_findings
                if str(f.get("category") or "") in {"proof_gap", "clock_math", "rule_contradiction"}
            )
            updated_spine = self._verify_and_repair_spine_clock(charter, updated_spine, extra_directive=extra_sp)
            self._write_plan("04_plot_spine_and_subplots.json", updated_spine)
            spine_patched = True
        elif spine_clock_rep.corrected_timeline is not None:
            updated_spine["forensic_timeline"] = spine_clock_rep.corrected_timeline
            self._write_plan("04_plot_spine_and_subplots.json", updated_spine)
            spine_patched = True

        # 6. Surgical beat-card patch pass (chunked <= 8 cards per call so setups & payoffs both fit cleanly)
        patched_scene_ids: list[str] = []
        if ordered_flagged:
            ws = WorldState.load(self.project_dir)
            prefix = self.build_stable_prefix(charter, world_rules)
            proof_ledger = format_spine_proof_ledger(updated_spine)
            canonical_locations = [
                f"{_normalize_int_ext(loc.get('int_ext'))} {loc.get('canonical_name', loc.get('loc_id', ''))}"
                for loc in (world_rules.get("locations") or [])
                if isinstance(loc, dict) and (loc.get("canonical_name") or loc.get("loc_id"))
            ]
            char_ids = [
                str(c.get("char_id") or c.get("id") or canonicalize_id(c.get("name") or f"CHAR_{i}"))
                for i, c in enumerate(dossiers.get("characters") or [], start=1)
            ]
            card_by_sid = {c.scene_id: c for c in updated_cards}
            replacements: dict[str, BeatCard] = {}
            chunk_size = 8
            for start in range(0, len(ordered_flagged), chunk_size):
                chunk_sids = [sid for sid in ordered_flagged[start : start + chunk_size] if sid in card_by_sid]
                if not chunk_sids:
                    continue
                chunk_set = set(chunk_sids)
                target_payload = [
                    {
                        **card_by_sid[sid].to_dict(),
                        "patch_directives": directives_by_sid[sid],
                    }
                    for sid in chunk_sids
                ]
                prior_context = [
                    {
                        "scene_id": c.scene_id,
                        "epistemic_reversal": c.epistemic_reversal,
                        "closed_escape_route": c.closed_escape_route,
                    }
                    for c in updated_cards
                    if c.scene_id not in chunk_set
                ]
                patch_resp = self.router.call(
                    PromptPacket(
                        stable_prefix=prefix,
                        dynamic_suffix=(
                            f"SURGICAL BEAT-CARD PATCH: Rewrite ONLY these {len(target_payload)} flagged beat cards "
                            "to resolve every `patch_directives` note without altering unflagged chapters.\n"
                            f"Characters: {char_ids}\n"
                            f"Canonical Locations: {canonical_locations}\n"
                            f"{(proof_ledger + chr(10)) if proof_ledger else ''}"
                            f"OTHER CHAPTER REVERSALS (DO NOT DUPLICATE; ALIGN WITH THESE):\n{json.dumps(prior_context, indent=2)}\n\n"
                            f"FLAGGED BEAT CARDS TO PATCH:\n{json.dumps(target_payload, indent=2)}\n\n"
                            "Return JSON: {beat_cards: [<complete BeatCard objects with exact matching scene_id, sequence_num, episode_num, chapter_num>]}."
                        ),
                        purpose="architect_patch_beats",
                        tier=ModelTier.FRONTIER.value,
                        response_json=True,
                        max_output_tokens=16384,
                        metadata={
                            "target_scene_ids": chunk_sids,
                            "target_cards": [card_by_sid[sid].to_dict() for sid in chunk_sids],
                        },
                    )
                )
                patch_json = _as_json_dict(patch_resp.raw_json, list_key="beat_cards")
                chunk_reps: dict[str, BeatCard] = {}
                for raw_c in patch_json.get("beat_cards") or []:
                    if not isinstance(raw_c, dict):
                        continue
                    sid = str(raw_c.get("scene_id") or "").strip()
                    if sid not in card_by_sid:
                        continue
                    orig_c = card_by_sid[sid]
                    merged_raw = {
                        **orig_c.to_dict(),
                        **raw_c,
                        "scene_id": orig_c.scene_id,
                        "sequence_num": orig_c.sequence_num,
                    }
                    if orig_c.episode_num is not None:
                        merged_raw["episode_num"] = orig_c.episode_num
                    if orig_c.chapter_num is not None:
                        merged_raw["chapter_num"] = orig_c.chapter_num
                    if merged_raw.get("slugline") and ws.entities.locations:
                        merged_raw["slugline"] = _canonicalize_beat_slugline(
                            str(merged_raw["slugline"]), ws.entities.locations, ws.entities.resolve_location
                        )
                    canon_card = canonicalize_beat_card_characters(BeatCard.from_dict(merged_raw), ws.entities)
                    chunk_reps[sid] = canon_card
                    replacements[sid] = canon_card
                    card_by_sid[sid] = canon_card
                if chunk_reps:
                    updated_cards = [chunk_reps.get(c.scene_id, c) for c in updated_cards]

            if replacements:
                patched_scene_ids = [c.scene_id for c in updated_cards if c.scene_id in replacements]
                self._write_plan("06_beat_cards.json", {"beat_cards": [c.to_dict() for c in updated_cards]})
                self._rebuild_plot_dag(updated_cards)

        exhibit_errors = [i for i in card_exhibit_issues if i.severity == "error"]
        report = {
            "passed": bool(
                spine_clock_rep.passed
                and not card_clock_issues
                and not exhibit_errors
                and not dup_reversals
                and not c_plot_monoculture_eps
                and not promoted_act2b_wheel
                and not any(str(f.get("severity") or "error").lower() == "error" for f in raw_findings)
            ),
            "clock_issues": [i.to_dict() for i in [*spine_clock_rep.issues, *card_clock_issues]],
            "exhibit_issues": [i.to_dict() for i in card_exhibit_issues],
            "duplicate_reversals": dup_reversals,
            "a_plot_monoculture_episodes": [ep for ep, _ in c_plot_monoculture_eps],
            "critic_findings": raw_findings,
            "spine_patched": spine_patched,
            "patched_scene_ids": patched_scene_ids,
        }
        self._write_plan("06b_redteam_report.json", report)
        logger.info(
            "[Phase A 6b] Red-Team Gate: passed=%s clock_issues=%d dup_reversals=%d critic_findings=%d patched=%s",
            report["passed"],
            len(report["clock_issues"]),
            len(dup_reversals),
            len(raw_findings),
            patched_scene_ids,
        )
        return updated_spine, updated_cards, report
