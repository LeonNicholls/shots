"""Typed dataclasses for Phase A macro planning and Phase B character-actor improv."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
import re
from typing import Any


_PRESENCE_ANNOTATION_RE = re.compile(
    r"\s*\(\s*(?:on[_\s-]?camera|voice[_\s-]?only|voice[_\s-]?over|off[_\s-]?screen|remote|o\.?s\.?|v\.?o\.?)\s*\)\s*$",
    re.IGNORECASE,
)


def _clean_char_id(raw: Any) -> str:
    return _PRESENCE_ANNOTATION_RE.sub("", str(raw or "").strip()).strip()


def _coerce_str_list(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        s = raw.strip()
        return [s] if s else []
    if isinstance(raw, (list, tuple, set)):
        return [str(x) for x in raw if str(x).strip()]
    return [str(raw)]


def _coerce_int(raw: Any, default: int) -> int:
    if raw is None or isinstance(raw, bool):
        return default
    if isinstance(raw, (int, float)):
        return int(raw)
    s = str(raw).strip()
    if not s:
        return default
    if "/" in s:
        s = s.split("/", 1)[0].strip()
    m = re.match(r"^-?\d+", s)
    if m:
        return int(m.group(0))
    return default


def _coerce_float(raw: Any, default: float) -> float:
    if raw is None or isinstance(raw, bool):
        return default
    if isinstance(raw, (int, float)):
        return float(raw)
    if isinstance(raw, dict):
        for key in ("overall", "score", "total", "value", "rating", "quality", "quality_score"):
            if key in raw:
                val = _coerce_float(raw[key], float("nan"))
                if val == val:  # not NaN
                    return val
        nums: list[float] = []
        for v in raw.values():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                nums.append(float(v))
            elif isinstance(v, dict):
                sub = _coerce_float(v, float("nan"))
                if sub == sub:
                    nums.append(sub)
        return sum(nums) / len(nums) if nums else default
    if isinstance(raw, (list, tuple)):
        for item in raw:
            val = _coerce_float(item, float("nan"))
            if val == val:
                return val
        return default
    s = str(raw).strip()
    if not s:
        return default
    if "/" in s:
        s = s.split("/", 1)[0].strip()
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    if m:
        return float(m.group(0))
    return default


def _coerce_private_objectives(raw: Any, participating_chars: list[str]) -> dict[str, str]:
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return {str(k): str(v) for k, v in raw.items() if str(k).strip()}
    out: dict[str, str] = {}
    if isinstance(raw, list):
        unkeyed: list[str] = []
        for idx, item in enumerate(raw):
            if isinstance(item, dict):
                cid = str(item.get("char_id") or item.get("character") or item.get("name") or "").strip()
                obj = str(item.get("objective") or item.get("goal") or item.get("private_objective") or "").strip()
                if cid and obj:
                    out[cid] = obj
                elif len(item) == 1:
                    k, v = next(iter(item.items()))
                    if str(k).strip():
                        out[str(k).strip()] = str(v)
            elif isinstance(item, str) and item.strip():
                txt = item.strip()
                if ":" in txt:
                    k, v = txt.split(":", 1)
                    if k.strip() and len(k.strip()) <= 40:
                        out[k.strip()] = v.strip()
                        continue
                unkeyed.append(txt)
        for idx, txt in enumerate(unkeyed):
            key = participating_chars[idx] if idx < len(participating_chars) else f"CHAR_{idx + 1}"
            out[key] = txt
        return out
    if isinstance(raw, str):
        txt = raw.strip()
        if not txt:
            return {}
        parts = [p.strip() for p in re.split(r"[;\n]+", txt) if p.strip()]
        parsed_any = False
        for p in parts:
            if ":" in p:
                k, v = p.split(":", 1)
                k_clean = k.strip()
                if k_clean and len(k_clean.split()) <= 3:
                    out[k_clean] = v.strip()
                    parsed_any = True
        if parsed_any:
            return out
        fallback_key = participating_chars[0] if participating_chars else "PROTAGONIST"
        return {fallback_key: txt}
    fallback_key = participating_chars[0] if participating_chars else "PROTAGONIST"
    return {fallback_key: str(raw)}


def _coerce_bool(raw: Any, default: bool = True) -> bool:
    if raw is None:
        return default
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        s = raw.strip().lower()
        if not s:
            return default
        if s in ("false", "no", "0", "off"):
            return False
        if s in ("true", "yes", "1", "on"):
            return True
    return bool(raw)


def _coerce_text(val: Any, *, exclude_keys: frozenset[str] = frozenset()) -> str:
    """Extract clean plain text from string, list, or structured dict LLM outputs."""
    if val is None or isinstance(val, bool):
        return ""
    if isinstance(val, str):
        return val.strip()
    if isinstance(val, dict):
        for pref in ("description", "text", "summary", "reversal", "value", "detail"):
            if pref in exclude_keys:
                continue
            cand = val.get(pref)
            if isinstance(cand, str) and cand.strip():
                return cand.strip()
        items = [(str(k), v) for k, v in val.items() if str(k) not in exclude_keys]
        has_prose = any(isinstance(v, str) and v.strip() for _, v in items)
        parts: list[str] = []
        for k, v in items:
            if has_prose and k.lower() == "valence" and isinstance(v, (int, float)) and not isinstance(v, bool):
                continue
            txt = _coerce_text(v, exclude_keys=exclude_keys)
            if not txt:
                continue
            parts.append(f"{k}: {txt}")
        return "; ".join(parts)
    if isinstance(val, (list, tuple, set)):
        parts = [_coerce_text(item, exclude_keys=exclude_keys) for item in val]
        return "; ".join(p for p in parts if p)
    return str(val).strip()


_BEAT_CARD_TOP_KEYS: frozenset[str] = frozenset(
    {
        "scene_id",
        "sequence_num",
        "slugline",
        "entering_value",
        "exiting_value",
        "is_high_stakes",
        "protagonist_active_choice",
        "participating_chars",
        "private_objectives",
        "expected_state_mutations",
        "obligations_to_plant",
        "obligations_to_payoff",
        "target_eighths",
        "summary",
        "third_thing",
        "episode_num",
        "chapter_num",
        "epistemic_reversal",
        "actor_losing_leverage",
        "closed_escape_route",
        "new_constraint_gained",
        "hero_prop_focus",
        "plot_strand",
        "c_plot_beat",
        "suppressed_pressures",
        "shared_common_ground",
        "causal_mechanism",
    }
)


class ArchitectureValidationError(ValueError):
    """Raised when a Phase A planning artifact violates structural invariants."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(f"[{code}] {message}")


@dataclass
class BeatCard:
    scene_id: str
    sequence_num: int
    slugline: str
    entering_value: str
    exiting_value: str
    is_high_stakes: bool = False
    protagonist_active_choice: bool = True
    participating_chars: list[str] = field(default_factory=list)
    private_objectives: dict[str, str] = field(default_factory=dict)
    expected_state_mutations: list[str] = field(default_factory=list)
    obligations_to_plant: list[str] = field(default_factory=list)
    obligations_to_payoff: list[str] = field(default_factory=list)
    target_eighths: int = 12
    summary: str = ""
    third_thing: str = ""
    episode_num: int | None = None
    chapter_num: int | None = None
    epistemic_reversal: str = ""
    actor_losing_leverage: str = ""
    closed_escape_route: str = ""
    new_constraint_gained: str = ""
    hero_prop_focus: str = ""
    plot_strand: str = ""
    c_plot_beat: str = ""
    suppressed_pressures: dict[str, str] = field(default_factory=dict)
    shared_common_ground: list[str] = field(default_factory=list)
    causal_mechanism: str = ""

    def to_dict(self) -> dict[str, Any]:
        out = {
            "scene_id": self.scene_id,
            "sequence_num": self.sequence_num,
            "slugline": self.slugline,
            "entering_value": self.entering_value,
            "exiting_value": self.exiting_value,
            "is_high_stakes": self.is_high_stakes,
            "protagonist_active_choice": self.protagonist_active_choice,
            "participating_chars": list(self.participating_chars),
            "private_objectives": dict(self.private_objectives),
            "expected_state_mutations": list(self.expected_state_mutations),
            "obligations_to_plant": list(self.obligations_to_plant),
            "obligations_to_payoff": list(self.obligations_to_payoff),
            "target_eighths": self.target_eighths,
            "summary": self.summary,
            "third_thing": self.third_thing,
        }
        if self.episode_num is not None:
            out["episode_num"] = self.episode_num
        if self.chapter_num is not None:
            out["chapter_num"] = self.chapter_num
        if self.epistemic_reversal:
            out["epistemic_reversal"] = self.epistemic_reversal
        if self.actor_losing_leverage:
            out["actor_losing_leverage"] = self.actor_losing_leverage
        if self.closed_escape_route:
            out["closed_escape_route"] = self.closed_escape_route
        if self.new_constraint_gained:
            out["new_constraint_gained"] = self.new_constraint_gained
        if self.hero_prop_focus:
            out["hero_prop_focus"] = self.hero_prop_focus
        if self.plot_strand:
            out["plot_strand"] = self.plot_strand
        if self.c_plot_beat:
            out["c_plot_beat"] = self.c_plot_beat
        if self.suppressed_pressures:
            out["suppressed_pressures"] = dict(self.suppressed_pressures)
        if self.shared_common_ground:
            out["shared_common_ground"] = list(self.shared_common_ground)
        if self.causal_mechanism:
            out["causal_mechanism"] = self.causal_mechanism
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BeatCard":
        flat: dict[str, Any] = dict(data)
        for k, v in data.items():
            if k in {"private_objectives", "suppressed_pressures"} or not isinstance(v, dict):
                continue
            for nk, nv in v.items():
                if (
                    nk in _BEAT_CARD_TOP_KEYS
                    and nk != k
                    and (nk not in flat or flat[nk] in (None, "", [], {}))
                ):
                    flat[nk] = nv

        raw_chars = _coerce_str_list(flat.get("participating_chars"))
        chars: list[str] = []
        seen_chars: set[str] = set()
        for rc in raw_chars:
            cc = _clean_char_id(rc)
            if cc and cc not in seen_chars:
                seen_chars.add(cc)
                chars.append(cc)
        raw_objs = _coerce_private_objectives(flat.get("private_objectives"), chars)
        clean_objs: dict[str, str] = {}
        for k, v in raw_objs.items():
            ck = _clean_char_id(k)
            if ck and ck not in clean_objs:
                clean_objs[ck] = v
        raw_supp = _coerce_private_objectives(flat.get("suppressed_pressures"), chars)
        clean_supp: dict[str, str] = {}
        for k, v in raw_supp.items():
            ck = _clean_char_id(k)
            if ck and str(v).strip() and ck not in clean_supp:
                clean_supp[ck] = str(v).strip()
        raw_ep = flat.get("episode_num")
        ep_num = _coerce_int(raw_ep, 0) if raw_ep is not None else 0
        raw_ch = flat.get("chapter_num")
        ch_num = _coerce_int(raw_ch, 0) if raw_ch is not None else 0
        return cls(
            scene_id=str(flat["scene_id"]),
            sequence_num=_coerce_int(flat.get("sequence_num"), 1),
            slugline=str(flat.get("slugline") or "INT. LOCATION - DAY"),
            entering_value=_coerce_text(flat.get("entering_value"), exclude_keys=_BEAT_CARD_TOP_KEYS),
            exiting_value=_coerce_text(flat.get("exiting_value"), exclude_keys=_BEAT_CARD_TOP_KEYS),
            is_high_stakes=_coerce_bool(flat.get("is_high_stakes"), default=False),
            protagonist_active_choice=_coerce_bool(flat.get("protagonist_active_choice"), default=True),
            participating_chars=chars,
            private_objectives=clean_objs,
            expected_state_mutations=_coerce_str_list(flat.get("expected_state_mutations")),
            obligations_to_plant=_coerce_str_list(flat.get("obligations_to_plant")),
            obligations_to_payoff=_coerce_str_list(flat.get("obligations_to_payoff")),
            target_eighths=_coerce_int(flat.get("target_eighths"), 12),
            summary=_coerce_text(flat.get("summary"), exclude_keys=_BEAT_CARD_TOP_KEYS),
            third_thing=_coerce_text(flat.get("third_thing"), exclude_keys=_BEAT_CARD_TOP_KEYS),
            episode_num=ep_num if ep_num > 0 else None,
            chapter_num=ch_num if ch_num > 0 else None,
            epistemic_reversal=_coerce_text(flat.get("epistemic_reversal"), exclude_keys=_BEAT_CARD_TOP_KEYS),
            actor_losing_leverage=_coerce_text(flat.get("actor_losing_leverage"), exclude_keys=_BEAT_CARD_TOP_KEYS),
            closed_escape_route=_coerce_text(flat.get("closed_escape_route"), exclude_keys=_BEAT_CARD_TOP_KEYS),
            new_constraint_gained=_coerce_text(flat.get("new_constraint_gained"), exclude_keys=_BEAT_CARD_TOP_KEYS),
            hero_prop_focus=_coerce_text(flat.get("hero_prop_focus"), exclude_keys=_BEAT_CARD_TOP_KEYS),
            plot_strand=_coerce_text(flat.get("plot_strand"), exclude_keys=_BEAT_CARD_TOP_KEYS),
            c_plot_beat=_coerce_text(flat.get("c_plot_beat"), exclude_keys=_BEAT_CARD_TOP_KEYS),
            suppressed_pressures=clean_supp,
            shared_common_ground=_coerce_str_list(flat.get("shared_common_ground")),
            causal_mechanism=_coerce_text(flat.get("causal_mechanism"), exclude_keys=_BEAT_CARD_TOP_KEYS),
        )


def canonicalize_beat_card_characters(card: BeatCard, entities: Any) -> BeatCard:
    """Resolve shorthand or alias character keys on a BeatCard to canonical EntityLedger IDs."""
    chars_map = getattr(entities, "characters", None)
    if not chars_map:
        return card

    new_chars: list[str] = []
    seen_chars: set[str] = set()
    for ch in card.participating_chars:
        resolved = entities.resolve_alias(ch)
        canon = resolved if resolved in chars_map else ch
        if canon and canon not in seen_chars:
            seen_chars.add(canon)
            new_chars.append(canon)

    new_objs: dict[str, str] = {}
    for k, v in card.private_objectives.items():
        resolved = entities.resolve_alias(k)
        canon_k = resolved if resolved in chars_map else k
        if not canon_k:
            continue
        if canon_k not in new_objs:
            new_objs[canon_k] = v
        elif (k == canon_k and str(v).strip()) or (not str(new_objs[canon_k]).strip() and str(v).strip()):
            new_objs[canon_k] = v

    new_supp: dict[str, str] = {}
    for k, v in card.suppressed_pressures.items():
        resolved = entities.resolve_alias(k)
        canon_k = resolved if resolved in chars_map else k
        if canon_k and canon_k not in new_supp and str(v).strip():
            new_supp[canon_k] = v

    return replace(
        card,
        participating_chars=new_chars,
        private_objectives=new_objs,
        suppressed_pressures=new_supp,
    )


@dataclass
class SequencePlan:
    sequence_num: int
    title: str
    act_num: int
    dramatic_question: str
    target_pages: int = 13
    scenes: list[str] = field(default_factory=list)
    active_choice_count: int = 1
    total_scene_count: int = 1
    episode_num: int | None = None
    cliffhanger_hook: str = ""
    a_plot_goal: str = ""
    b_plot_arc: str = ""
    c_plot_runner: str = ""

    def to_dict(self) -> dict[str, Any]:
        out = {
            "sequence_num": self.sequence_num,
            "title": self.title,
            "act_num": self.act_num,
            "dramatic_question": self.dramatic_question,
            "target_pages": self.target_pages,
            "scenes": list(self.scenes),
            "active_choice_count": self.active_choice_count,
            "total_scene_count": self.total_scene_count,
        }
        if self.episode_num is not None:
            out["episode_num"] = self.episode_num
        if self.cliffhanger_hook:
            out["cliffhanger_hook"] = self.cliffhanger_hook
        if self.a_plot_goal:
            out["a_plot_goal"] = self.a_plot_goal
        if self.b_plot_arc:
            out["b_plot_arc"] = self.b_plot_arc
        if self.c_plot_runner:
            out["c_plot_runner"] = self.c_plot_runner
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SequencePlan":
        raw_ep = data.get("episode_num")
        ep_num = _coerce_int(raw_ep, 0) if raw_ep is not None else 0
        return cls(
            sequence_num=_coerce_int(data.get("sequence_num"), 1),
            title=str(data.get("title") or f"Sequence {data.get('sequence_num', 1)}"),
            act_num=_coerce_int(data.get("act_num"), 1),
            dramatic_question=str(data.get("dramatic_question") or ""),
            target_pages=_coerce_int(data.get("target_pages"), 13),
            scenes=[str(s) for s in (data.get("scenes") or [])],
            active_choice_count=_coerce_int(data.get("active_choice_count"), 0),
            total_scene_count=_coerce_int(data.get("total_scene_count"), 1),
            episode_num=ep_num if ep_num > 0 else None,
            cliffhanger_hook=str(data.get("cliffhanger_hook") or ""),
            a_plot_goal=_coerce_text(data.get("a_plot_goal")),
            b_plot_arc=_coerce_text(data.get("b_plot_arc")),
            c_plot_runner=_coerce_text(data.get("c_plot_runner")),
        )


@dataclass
class ImprovBeat:
    beat_num: int
    speaker: str
    action: str
    utterance: str
    internal_tactic: str = ""
    value_charge: str = ""
    subtext_thought: str = ""

    def to_dict(self) -> dict[str, Any]:
        out = {
            "beat_num": self.beat_num,
            "speaker": self.speaker,
            "action": self.action,
            "utterance": self.utterance,
            "internal_tactic": self.internal_tactic,
            "value_charge": self.value_charge,
        }
        if self.subtext_thought:
            out["subtext_thought"] = self.subtext_thought
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ImprovBeat":
        return cls(
            beat_num=_coerce_int(data.get("beat_num"), 1),
            speaker=str(data["speaker"]),
            action=str(data.get("action") or ""),
            utterance=str(data.get("utterance") or ""),
            internal_tactic=str(data.get("internal_tactic") or ""),
            value_charge=str(data.get("value_charge") or ""),
            subtext_thought=str(data.get("subtext_thought") or ""),
        )


@dataclass
class ImprovTranscript:
    scene_id: str
    beats: list[ImprovBeat] = field(default_factory=list)
    stall_interventions: list[dict[str, Any]] = field(default_factory=list)
    value_shift_achieved: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "scene_id": self.scene_id,
            "beats": [b.to_dict() for b in self.beats],
            "stall_interventions": list(self.stall_interventions),
            "value_shift_achieved": self.value_shift_achieved,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ImprovTranscript":
        return cls(
            scene_id=str(data["scene_id"]),
            beats=[ImprovBeat.from_dict(b) for b in (data.get("beats") or [])],
            stall_interventions=list(data.get("stall_interventions") or []),
            value_shift_achieved=bool(data.get("value_shift_achieved", False)),
        )


@dataclass
class ForkCandidate:
    candidate_id: str
    authorial_prior: str
    title: str
    logline: str
    twist_mechanism: str
    quality_score: float = 0.75
    predictable_rejected: bool = False
    rejection_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "authorial_prior": self.authorial_prior,
            "title": self.title,
            "logline": self.logline,
            "twist_mechanism": self.twist_mechanism,
            "quality_score": self.quality_score,
            "predictable_rejected": self.predictable_rejected,
            "rejection_reason": self.rejection_reason,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ForkCandidate":
        return cls(
            candidate_id=str(data["candidate_id"]),
            authorial_prior=str(data.get("authorial_prior") or ""),
            title=str(data.get("title") or ""),
            logline=str(data.get("logline") or ""),
            twist_mechanism=str(data.get("twist_mechanism") or ""),
            quality_score=_coerce_float(data.get("quality_score"), 0.7),
            predictable_rejected=bool(data.get("predictable_rejected", False)),
            rejection_reason=str(data.get("rejection_reason") or ""),
        )
