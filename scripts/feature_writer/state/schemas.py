"""Layer 1 strict typed world-state schemas (JSON-serializable, overwrite-not-paraphrase)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

VALID_CHAR_STATUSES = {"alive", "dead", "missing", "incapacitated"}
VALID_CHAR_PRESENCES = {"on_camera", "voice_only", "voiceover", "flashback_only"}
VALID_MORAL_TIERS = {"paragon", "flawed", "egoist", "antagonist"}
VALID_FORMAT_TYPES = {"feature", "limited_series"}
VALID_OBLIGATION_KINDS = {"chekhov", "secret", "injury", "promise", "subplot", "setup"}
VALID_OBLIGATION_STATUSES = {"open", "paid_off", "subverted"}
VALID_CAUSAL_RELATIONS = {"causes", "enables", "obstructs", "reveals"}
VALID_KG_FAMILIES = {
    "Event-Role",
    "Social",
    "Inter-Event",
    "Spatiotemporal",
    "Object-related",
    "Semantic",
}
VALID_BUDGET_TIERS = {"bottle_series", "micro", "low_indie", "pro_indie", "studio"}


def canonicalize_id(raw: str) -> str:
    return "_".join(str(raw).strip().upper().split())


_SLUG_PREFIX_RE = re.compile(r"^(?:INT\.?/EXT\.?|I/E\.?|INT\.?|EXT\.?|EST\.?)\s+", re.IGNORECASE)
_SLUG_TOD_RE = re.compile(
    r"\s+-\s+(?:DAY|NIGHT|MORNING|EVENING|AFTERNOON|PRE-?DAWN|DAWN|DUSK|"
    r"LATER|CONTINUOUS|SAME TIME|MOMENTS LATER|FLASHBACK|PRESENT).*$",
    re.IGNORECASE,
)
_LOC_STOPWORDS = {"the", "a", "an", "of", "in", "at", "and", "to", "s"}
_NUMERIC_CHAR_SHORTHAND_RE = re.compile(r"^(?:chr|char|c)[_-]?0*(\d+)$", re.IGNORECASE)
_PROP_GENERIC_TOKENS = {
    "prop", "the", "a", "an", "of", "in", "on", "to", "for", "with",
    "small", "large", "old", "new", "worn", "dark", "light", "heavy", "thin",
    "brass", "silver", "gold", "leather", "wooden", "metal", "paper", "glass",
    "framed", "folded", "open", "closed", "manual", "suite", "hotel",
}
_META_NONPHYSICAL_PROMPT_RE = re.compile(
    r"\b(?:referenced|mentioned)\s+(?:but\s+)?not\s+(?:physically\s+)?present\b",
    re.IGNORECASE,
)


def _prop_stem(raw: str) -> str:
    cleaned = re.sub(r"^(?:prop)[_-]+", "", str(raw or "").strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", cleaned.lower()).strip("_")
    return cleaned


def _prop_distinctive_tokens(raw: str) -> set[str]:
    cleaned = re.sub(r"^(?:prop)[_-]+", "", str(raw or "").strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"'s\b", "", cleaned, flags=re.IGNORECASE)
    tokens: set[str] = set()
    for raw_tok in re.split(r"[^a-zA-Z0-9]+", cleaned.lower()):
        if not raw_tok or len(raw_tok) < 2 or raw_tok in _PROP_GENERIC_TOKENS:
            continue
        if len(raw_tok) > 3 and raw_tok.endswith("s") and not raw_tok.endswith("ss"):
            raw_tok = raw_tok[:-1]
        tokens.add(raw_tok)
    return tokens


def _strip_slug_decorations(text: str) -> str:
    cleaned = str(text or "").strip()
    cleaned = _SLUG_PREFIX_RE.sub("", cleaned)
    cleaned = _SLUG_TOD_RE.sub("", cleaned)
    return cleaned.strip()


def _norm_tokens(text: str) -> set[str]:
    cleaned = _strip_slug_decorations(text)
    cleaned = re.sub(r"^(?:LOC|CHAR|PROP)_", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"'s\b", "", cleaned, flags=re.IGNORECASE)
    tokens: set[str] = set()
    for raw_tok in re.split(r"[^a-zA-Z0-9]+", cleaned.lower()):
        if not raw_tok or raw_tok in _LOC_STOPWORDS:
            continue
        if len(raw_tok) > 3 and raw_tok.endswith("s") and not raw_tok.endswith("ss"):
            raw_tok = raw_tok[:-1]
        tokens.add(raw_tok)
    return tokens


def _norm_alnum_key(text: str) -> str:
    return " ".join(sorted(_norm_tokens(text)))


_CHAR_STATUS_SYNONYMS: dict[str, str] = {
    "active": "alive",
    "living": "alive",
    "healthy": "alive",
    "present": "alive",
    "well": "alive",
    "unharmed": "alive",
    "free": "alive",
    "fine": "alive",
    "normal": "alive",
    "operational": "alive",
    "deceased": "dead",
    "killed": "dead",
    "murdered": "dead",
    "expired": "dead",
    "dead_offscreen": "dead",
    "injured": "incapacitated",
    "wounded": "incapacitated",
    "unconscious": "incapacitated",
    "captured": "incapacitated",
    "detained": "incapacitated",
    "imprisoned": "incapacitated",
    "hospitalized": "incapacitated",
    "coma": "incapacitated",
    "paralyzed": "incapacitated",
    "disabled": "incapacitated",
    "compromised": "incapacitated",
    "unknown": "missing",
    "disappeared": "missing",
    "vanished": "missing",
    "absent": "missing",
    "fled": "missing",
    "unaccounted": "missing",
}


def normalize_character_status(raw: str | None) -> str:
    """Map free-form LLM character status labels onto VALID_CHAR_STATUSES."""
    val = str(raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not val:
        return "alive"
    if val in VALID_CHAR_STATUSES:
        return val
    if val in _CHAR_STATUS_SYNONYMS:
        return _CHAR_STATUS_SYNONYMS[val]
    if any(tok in val for tok in ("dead", "deceas", "kill")):
        return "dead"
    if any(tok in val for tok in ("miss", "vanish", "disappear")):
        return "missing"
    if any(tok in val for tok in ("injur", "wound", "incap", "unconsc", "captur", "imprison", "hospital")):
        return "incapacitated"
    return "alive"


def normalize_character_presence(raw: str | None) -> str:
    """Map free-form LLM character presence labels onto VALID_CHAR_PRESENCES."""
    val = str(raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not val:
        return "on_camera"
    if val in VALID_CHAR_PRESENCES:
        return val
    if any(tok in val for tok in ("voiceover", "voice_over", "narrat", "vo")):
        return "voiceover"
    if any(tok in val for tok in ("voice_only", "remote", "off_screen", "offscreen", "phone", "caller", "handler", "intercom", "dispatch", "radio")):
        return "voice_only"
    if "flashback" in val:
        return "flashback_only"
    return "on_camera"


_OBLIGATION_KIND_SYNONYMS: dict[str, str] = {
    "chekhov_gun": "chekhov",
    "chekhov's_gun": "chekhov",
    "prop": "chekhov",
    "object": "chekhov",
    "artifact": "chekhov",
    "evidence": "chekhov",
    "clue": "chekhov",
    "mystery": "secret",
    "reveal": "secret",
    "coverup": "secret",
    "cover_up": "secret",
    "lie": "secret",
    "deception": "secret",
    "hidden_truth": "secret",
    "wound": "injury",
    "trauma": "injury",
    "medical": "injury",
    "vow": "promise",
    "oath": "promise",
    "threat": "promise",
    "deadline": "promise",
    "deal": "promise",
    "pact": "promise",
    "arc": "subplot",
    "b_story": "subplot",
    "thread": "subplot",
    "relationship": "subplot",
}


def normalize_obligation_kind(raw: str | None) -> str:
    """Map free-form LLM obligation kinds onto VALID_OBLIGATION_KINDS."""
    val = str(raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    if val in VALID_OBLIGATION_KINDS:
        return val
    if val in _OBLIGATION_KIND_SYNONYMS:
        return _OBLIGATION_KIND_SYNONYMS[val]
    return "setup"


def normalize_obligation_status(raw: str | None) -> str:
    """Map free-form LLM obligation statuses onto VALID_OBLIGATION_STATUSES."""
    val = str(raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    if val in VALID_OBLIGATION_STATUSES:
        return val
    if val in {"resolved", "closed", "fulfilled", "paid", "completed"}:
        return "paid_off"
    if val in {"twisted", "inverted", "broken"}:
        return "subverted"
    return "open"


_KG_FAMILY_CANONICAL = {f.lower(): f for f in VALID_KG_FAMILIES}


def normalize_kg_family(raw: str | None) -> str:
    """Map free-form LLM KG relation families onto VALID_KG_FAMILIES."""
    txt = str(raw or "").strip()
    low = txt.lower()
    if low in _KG_FAMILY_CANONICAL:
        return _KG_FAMILY_CANONICAL[low]
    norm = low.replace("-", "_").replace(" ", "_")
    if any(tok in norm for tok in ("event", "action", "role")):
        return "Event-Role"
    if any(tok in norm for tok in ("social", "relation", "alliance", "conflict", "family")):
        return "Social"
    if any(tok in norm for tok in ("causal", "consequence", "inter_event")):
        return "Inter-Event"
    if any(tok in norm for tok in ("spatio", "spatial", "temporal", "location", "time")):
        return "Spatiotemporal"
    if any(tok in norm for tok in ("object", "prop", "possess", "item")):
        return "Object-related"
    return "Semantic"


@dataclass
class CharacterRecord:
    char_id: str
    name: str
    aliases: list[str] = field(default_factory=list)
    status: str = "alive"
    current_location_id: str = ""
    injuries: list[str] = field(default_factory=list)
    possessions: list[str] = field(default_factory=list)
    known_fact_ids: list[str] = field(default_factory=list)
    relationships: dict[str, str] = field(default_factory=dict)
    # Optional NSS / Shots 3D bridge fields
    presence: str = "on_camera"
    nss_dna: str = ""
    age: str = ""
    sex: str = ""
    voice: str = ""
    voice_profile: str = ""
    wardrobe_default: str = ""

    def validate(self) -> None:
        if not self.char_id.strip():
            raise ValueError("CharacterRecord.char_id must be non-empty")
        if self.status not in VALID_CHAR_STATUSES:
            raise ValueError(f"Invalid character status {self.status!r}; expected {sorted(VALID_CHAR_STATUSES)}")
        if self.presence not in VALID_CHAR_PRESENCES:
            raise ValueError(
                f"Invalid character presence {self.presence!r}; expected {sorted(VALID_CHAR_PRESENCES)}"
            )

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        return {
            "char_id": self.char_id,
            "name": self.name,
            "aliases": list(self.aliases),
            "status": self.status,
            "current_location_id": self.current_location_id,
            "injuries": list(self.injuries),
            "possessions": list(self.possessions),
            "known_fact_ids": list(self.known_fact_ids),
            "relationships": dict(self.relationships),
            "presence": self.presence,
            "nss_dna": self.nss_dna,
            "age": self.age,
            "sex": self.sex,
            "voice": self.voice,
            "voice_profile": self.voice_profile,
            "wardrobe_default": self.wardrobe_default,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CharacterRecord":
        rec = cls(
            char_id=str(data["char_id"]),
            name=str(data.get("name") or data["char_id"]),
            aliases=[str(a) for a in (data.get("aliases") or [])],
            status=str(data.get("status") or "alive"),
            current_location_id=str(data.get("current_location_id") or ""),
            injuries=[str(x) for x in (data.get("injuries") or [])],
            possessions=[str(x) for x in (data.get("possessions") or [])],
            known_fact_ids=[str(x) for x in (data.get("known_fact_ids") or [])],
            relationships={str(k): str(v) for k, v in (data.get("relationships") or {}).items()},
            presence=normalize_character_presence(data.get("presence")),
            nss_dna=str(data.get("nss_dna") or ""),
            age=str(data.get("age") or ""),
            sex=str(data.get("sex") or ""),
            voice=str(data.get("voice") or ""),
            voice_profile=str(data.get("voice_profile") or ""),
            wardrobe_default=str(data.get("wardrobe_default") or ""),
        )
        rec.validate()
        return rec


@dataclass
class LocationRecord:
    loc_id: str
    canonical_name: str
    aliases: list[str] = field(default_factory=list)
    int_ext: str = "INT."
    description: str = ""
    budget_weight: float = 1.0
    # Optional NSS / Project Overlord bridge fields
    nss_set_id: str = ""
    nss_size_m: list[float] | None = None
    nss_walls: dict[str, str] = field(default_factory=dict)
    nss_zones: list[str] = field(default_factory=list)
    nss_lighting_preset: str = ""
    nss_cinematic_trope: str = ""
    nss_dressing_kits: list[str] = field(default_factory=list)
    nss_compatible_archetypes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "loc_id": self.loc_id,
            "canonical_name": self.canonical_name,
            "aliases": list(self.aliases),
            "int_ext": self.int_ext,
            "description": self.description,
            "budget_weight": float(self.budget_weight),
            "nss_set_id": self.nss_set_id,
            "nss_size_m": list(self.nss_size_m) if self.nss_size_m else None,
            "nss_walls": dict(self.nss_walls),
            "nss_zones": list(self.nss_zones),
            "nss_lighting_preset": self.nss_lighting_preset,
            "nss_cinematic_trope": self.nss_cinematic_trope,
            "nss_dressing_kits": list(self.nss_dressing_kits),
            "nss_compatible_archetypes": list(self.nss_compatible_archetypes),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LocationRecord":
        size_raw = data.get("nss_size_m")
        return cls(
            loc_id=str(data["loc_id"]),
            canonical_name=str(data.get("canonical_name") or data["loc_id"]),
            aliases=[str(a) for a in (data.get("aliases") or [])],
            int_ext=str(data.get("int_ext") or "INT."),
            description=str(data.get("description") or ""),
            budget_weight=float(data.get("budget_weight") or 1.0),
            nss_set_id=str(data.get("nss_set_id") or ""),
            nss_size_m=[float(x) for x in size_raw] if size_raw else None,
            nss_walls={str(k): str(v) for k, v in (data.get("nss_walls") or {}).items()},
            nss_zones=[str(z) for z in (data.get("nss_zones") or [])],
            nss_lighting_preset=str(data.get("nss_lighting_preset") or ""),
            nss_cinematic_trope=str(data.get("nss_cinematic_trope") or ""),
            nss_dressing_kits=[str(k) for k in (data.get("nss_dressing_kits") or [])],
            nss_compatible_archetypes=[str(a) for a in (data.get("nss_compatible_archetypes") or [])],
        )


@dataclass
class PropRecord:
    prop_id: str
    name: str
    aliases: list[str] = field(default_factory=list)
    owner_char_id: str = ""
    location_id: str = ""
    state: str = "intact"
    is_chekhov: bool = False
    # Optional NSS bridge fields
    nss_prompt: str = ""
    nss_role: str = ""
    nss_hero: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "prop_id": self.prop_id,
            "name": self.name,
            "aliases": list(self.aliases),
            "owner_char_id": self.owner_char_id,
            "location_id": self.location_id,
            "state": self.state,
            "is_chekhov": self.is_chekhov,
            "nss_prompt": self.nss_prompt,
            "nss_role": self.nss_role,
            "nss_hero": self.nss_hero,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PropRecord":
        return cls(
            prop_id=str(data["prop_id"]),
            name=str(data.get("name") or data["prop_id"]),
            aliases=[str(a) for a in (data.get("aliases") or [])],
            owner_char_id=str(data.get("owner_char_id") or ""),
            location_id=str(data.get("location_id") or ""),
            state=str(data.get("state") or "intact"),
            is_chekhov=bool(data.get("is_chekhov", False)),
            nss_prompt=str(data.get("nss_prompt") or ""),
            nss_role=str(data.get("nss_role") or ""),
            nss_hero=bool(data.get("nss_hero", False)),
        )


@dataclass
class FactRecord:
    fact_id: str
    summary: str
    truth_value: bool = True
    established_scene: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "fact_id": self.fact_id,
            "summary": self.summary,
            "truth_value": self.truth_value,
            "established_scene": self.established_scene,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FactRecord":
        return cls(
            fact_id=str(data["fact_id"]),
            summary=str(data.get("summary") or ""),
            truth_value=bool(data.get("truth_value", True)),
            established_scene=str(data.get("established_scene") or ""),
        )


@dataclass
class EntityLedger:
    """Typed entity store whose fields are overwritten deterministically on transitions."""

    characters: dict[str, CharacterRecord] = field(default_factory=dict)
    locations: dict[str, LocationRecord] = field(default_factory=dict)
    props: dict[str, PropRecord] = field(default_factory=dict)
    facts: dict[str, FactRecord] = field(default_factory=dict)
    audit_log: list[dict[str, Any]] = field(default_factory=list)

    def resolve_alias(self, name: str) -> str:
        """Resolve an entity name or alias to its canonical ID if known."""
        raw = str(name or "").strip()
        if not raw:
            return name
        needle = raw.lower()
        stripped_char = re.sub(r"^char_", "", needle).strip()
        # 1. Exact ID / name / explicit aliases
        for cid, rec in self.characters.items():
            if needle == cid.lower() or needle == rec.name.lower() or any(needle == a.lower() for a in rec.aliases):
                return cid
        # 2. Prefix-stripped ID match (e.g. "MARA" -> "CHAR_MARA") & unique first-name match
        first_name_hits: list[str] = []
        for cid, rec in self.characters.items():
            cid_bare = re.sub(r"^char_", "", cid.lower()).strip()
            if stripped_char and (stripped_char == cid_bare or needle == cid_bare):
                return cid
            name_tokens = [t for t in re.split(r"[^a-z0-9]+", rec.name.lower()) if t]
            if name_tokens and stripped_char == name_tokens[0]:
                first_name_hits.append(cid)
        if len(first_name_hits) == 1:
            return first_name_hits[0]
        # 3. Numeric character-ID shorthand match (e.g. "C1", "CHR1", "CHAR-01" -> "CHR-01")
        num_match = _NUMERIC_CHAR_SHORTHAND_RE.match(needle)
        if num_match:
            target_num = int(num_match.group(1))
            num_hits: list[str] = []
            for cid in self.characters:
                cm = _NUMERIC_CHAR_SHORTHAND_RE.match(cid.strip())
                if cm and int(cm.group(1)) == target_num:
                    num_hits.append(cid)
            if len(num_hits) == 1:
                return num_hits[0]

        for lid, rec in self.locations.items():
            if needle == lid.lower() or needle == rec.canonical_name.lower() or any(needle == a.lower() for a in rec.aliases):
                return lid
        resolved_loc = self.resolve_location(raw)
        if resolved_loc is not None:
            return resolved_loc

        for pid, rec in self.props.items():
            if needle == pid.lower() or needle == rec.name.lower() or any(needle == a.lower() for a in rec.aliases):
                return pid
        return name

    def resolve_location(
        self,
        name_or_id: str,
        *,
        canonical_ids: set[str] | None = None,
        min_overlap: float = 0.5,
    ) -> str | None:
        """Resolve a location ID, slugline, or variant name to its canonical location ID."""
        raw = str(name_or_id or "").strip()
        if not raw or not self.locations:
            return None
        needle = raw.lower()
        bare = _strip_slug_decorations(raw).lower()
        anchor_pool = (
            [lid for lid in self.locations if lid in canonical_ids]
            if canonical_ids is not None
            else list(self.locations.keys())
        )
        if not anchor_pool:
            return None

        # 1. Exact ID / canonical_name / aliases (after stripping INT./EXT. & time-of-day)
        for lid in anchor_pool:
            rec = self.locations[lid]
            candidates = [lid.lower(), rec.canonical_name.lower(), *(a.lower() for a in rec.aliases)]
            candidates.extend(_strip_slug_decorations(c).lower() for c in list(candidates))
            if needle in candidates or (bare and bare in candidates):
                return lid

        # 2. Exact normalized token-set key match
        q_tokens = _norm_tokens(raw)
        if not q_tokens:
            return None
        q_key = " ".join(sorted(q_tokens))
        for lid in anchor_pool:
            rec = self.locations[lid]
            for cand_txt in (rec.canonical_name, lid, *rec.aliases):
                if q_key == _norm_alnum_key(cand_txt):
                    return lid

        # 3. Token-overlap scoring across canonical candidates
        best_lid: str | None = None
        best_score: tuple[float, int, float] = (0.0, 0, 0.0)
        tie = False
        anchor_token_map: dict[str, set[str]] = {}
        token_doc_freq: dict[str, int] = {}
        for lid in anchor_pool:
            rec = self.locations[lid]
            c_tokens: set[str] = set()
            for cand_txt in (rec.canonical_name, *rec.aliases):
                c_tokens |= _norm_tokens(cand_txt)
            if not c_tokens:
                c_tokens = _norm_tokens(lid)
            anchor_token_map[lid] = c_tokens
            for tok in c_tokens:
                token_doc_freq[tok] = token_doc_freq.get(tok, 0) + 1

        generic_room_words = {"room", "office", "hall", "floor", "desk", "door", "building", "house", "street", "facility", "center", "authority"}
        for lid in anchor_pool:
            c_tokens = anchor_token_map[lid]
            shared = q_tokens & c_tokens
            if not shared:
                continue
            min_len = min(len(q_tokens), len(c_tokens))
            containment = len(shared) / min_len
            jaccard = len(shared) / len(q_tokens | c_tokens)
            # Single-token overlap qualifies ONLY when that shared token uniquely distinguishes
            # a single canonical anchor (and isn't just matching on "room"/"office" in a 1-location test),
            # OR when query tokens <= 2 and anchor count >= 2 with unique anchor hit.
            has_unique_anchor_tok = len(anchor_pool) >= 2 and any(
                token_doc_freq.get(t, 0) == 1 and (t not in generic_room_words or len(q_tokens) <= 2)
                for t in shared
            )
            qualified = (
                (len(shared) >= 2 and containment >= min_overlap)
                or (min_len == 1 and len(shared) == 1 and jaccard >= min_overlap)
                or (has_unique_anchor_tok and containment >= min_overlap)
                or jaccard >= max(min_overlap, 0.6)
            )
            if not qualified:
                continue
            score = (round(containment, 6), len(shared), round(jaccard, 6))
            if score > best_score:
                best_score = score
                best_lid = lid
                tie = False
            elif score == best_score:
                tie = True

        if tie or best_lid is None:
            return None
        return best_lid

    def resolve_prop(self, raw_id: str, name: str = "") -> str | None:
        """Resolve a prop ID or variant name to an existing canonical prop_id if known."""
        raw = str(raw_id or "").strip()
        raw_name = str(name or "").strip()
        if not self.props or (not raw and not raw_name):
            return None

        # 1. Exact key match (case-insensitive)
        needle_id = raw.lower()
        needle_name = raw_name.lower()
        for pid, rec in self.props.items():
            if needle_id and (
                needle_id == pid.lower()
                or needle_id == rec.name.lower()
                or any(needle_id == a.lower() for a in rec.aliases)
            ):
                return pid
            if needle_name and (
                needle_name == pid.lower()
                or needle_name == rec.name.lower()
                or any(needle_name == a.lower() for a in rec.aliases)
            ):
                return pid

        # 2. Normalized PROP_-stripped stem match
        stem_id = _prop_stem(raw)
        stem_name = _prop_stem(raw_name)
        for pid, rec in self.props.items():
            ex_stems = {_prop_stem(pid), _prop_stem(rec.name), *(_prop_stem(a) for a in rec.aliases)}
            ex_stems.discard("")
            if (stem_id and stem_id in ex_stems) or (stem_name and stem_name in ex_stems):
                return pid

        # 3. Distinctive token overlap (Jaccard >= 0.67, subset >= 2, name-only overlap, or suffix-stem)
        cand_toks = _prop_distinctive_tokens(f"{raw} {raw_name}")
        cand_name_toks = (
            _prop_distinctive_tokens(raw_name)
            if raw_name and not raw_name.upper().startswith("PROP_")
            else set()
        )
        if not cand_toks and not cand_name_toks:
            return None
        cand_stems = {_prop_stem(raw), _prop_stem(raw_name)} - {""}
        best_pid: str | None = None
        best_rank: tuple[int, float] = (0, 0.0)
        for pid, rec in self.props.items():
            ex_toks = _prop_distinctive_tokens(f"{pid} {rec.name} {' '.join(rec.aliases)}")
            if len(cand_toks) >= 2 and len(ex_toks) >= 2:
                shared = cand_toks & ex_toks
                if len(shared) >= 2:
                    jaccard = len(shared) / len(cand_toks | ex_toks)
                    is_subset = cand_toks <= ex_toks or ex_toks <= cand_toks
                    if jaccard >= 0.67 or is_subset:
                        rank = (len(shared), round(jaccard, 6))
                        if rank > best_rank:
                            best_rank = rank
                            best_pid = pid
                        continue
            if len(cand_name_toks) >= 2:
                ex_name_toks = _prop_distinctive_tokens(rec.name)
                if len(ex_name_toks) >= 2:
                    name_shared = cand_name_toks & ex_name_toks
                    if len(name_shared) >= 2:
                        name_jaccard = len(name_shared) / len(cand_name_toks | ex_name_toks)
                        name_subset = cand_name_toks <= ex_name_toks or ex_name_toks <= cand_name_toks
                        if name_jaccard >= 0.67 or name_subset:
                            rank = (len(name_shared), round(name_jaccard, 6))
                            if rank > best_rank:
                                best_rank = rank
                                best_pid = pid
                            continue
            if cand_toks and cand_toks == ex_toks and cand_stems:
                ex_stems = {_prop_stem(pid), _prop_stem(rec.name), *(_prop_stem(a) for a in rec.aliases)} - {""}
                if any(
                    cs.endswith("_" + es) or es.endswith("_" + cs)
                    for cs in cand_stems
                    for es in ex_stems
                ):
                    rank = (len(cand_toks), 1.0)
                    if rank > best_rank:
                        best_rank = rank
                        best_pid = pid
        return best_pid

    def apply_diff(self, scene_id: str, diff: dict[str, Any]) -> dict[str, Any]:
        """Overwrite canonical entity fields from a typed StateDiff without prose accumulation."""
        changes: list[str] = []

        _alias_tok_owners: dict[str, set[str]] = {}
        _generic_alias_toks = {"man", "woman", "voice", "person", "guard", "clerk", "officer", "agent"}
        for _cid, _rec in self.characters.items():
            for _al in _rec.aliases:
                _tok = str(_al or "").strip().lower()
                if len(_tok) >= 3 and _tok.isalpha() and _tok not in _generic_alias_toks:
                    _alias_tok_owners.setdefault(_tok, set()).add(_cid)
        _unique_alias_tok_to_cid = {
            t: next(iter(owners))
            for t, owners in _alias_tok_owners.items()
            if len(owners) == 1
        }

        for cid_raw, patch in (diff.get("characters") or {}).items():
            cid_clean = re.sub(r"\s*(?:\([^)]*\)\s*)+$", "", str(cid_raw or "").strip()).strip()
            if not cid_clean:
                continue
            if cid_clean in self.locations or re.match(r"^LOC[_-]?\d+$", cid_clean, re.IGNORECASE):
                continue
            cid = self.resolve_alias(cid_clean)
            if cid in self.locations:
                continue
            if cid not in self.characters:
                probe_txt = f"{cid_clean} {patch.get('name') or ''}".replace("_", " ").replace("-", " ")
                alias_hits = {
                    _unique_alias_tok_to_cid[t]
                    for t in _norm_tokens(probe_txt)
                    if t in _unique_alias_tok_to_cid
                }
                if len(alias_hits) == 1:
                    cid = next(iter(alias_hits))
            if cid in self.characters:
                existing = self.characters[cid]
                has_real_name = bool(existing.name.strip() and existing.name.strip().upper() != cid.upper())
                patch_name = str(patch.get("name") or "").strip()
                if has_real_name and patch_name:
                    rec_toks = _norm_tokens(" ".join([existing.name, cid, *existing.aliases]))
                    patch_toks = _norm_tokens(patch_name)
                    if patch_toks and rec_toks and not (patch_toks & rec_toks):
                        alt_cid = self.resolve_alias(patch_name)
                        if alt_cid in self.characters and alt_cid != cid:
                            cid = alt_cid
                        else:
                            continue
            if cid not in self.characters:
                default_presence = "on_camera"
                if patch.get("presence") is None:
                    role_txt = f"{cid_clean} {patch.get('name') or ''}".replace("_", " ")
                    if re.search(
                        r"\b(?:PA\s+ANNOUNCER|ANNOUNCER|DISPATCH(?:ER)?|OPERATOR|INTERCOM|RADIO|CALLER|VOICEMAIL|HOLD\s+MUSIC|VOICE)\b",
                        role_txt,
                        re.IGNORECASE,
                    ):
                        default_presence = "voice_only"
                self.characters[cid] = CharacterRecord(
                    char_id=cid,
                    name=patch.get("name") or cid_clean,
                    presence=default_presence,
                )
            rec = self.characters[cid]
            has_canonical_name = bool(rec.name.strip() and rec.name.strip().upper() != cid.upper())
            for scalar in ("name", "status", "presence", "current_location_id", "nss_dna", "age", "sex", "voice", "voice_profile", "wardrobe_default"):
                if scalar in patch and patch[scalar] is not None:
                    if scalar == "name" and has_canonical_name:
                        continue
                    val = str(patch[scalar])
                    if scalar == "presence":
                        val = normalize_character_presence(val)
                    elif scalar == "current_location_id" and self.locations and val.strip():
                        val = self.resolve_location(val) or self.resolve_alias(val)
                    setattr(rec, scalar, val)
                    changes.append(f"char:{cid}.{scalar}={val}")
            if "injuries" in patch:
                rec.injuries = [str(x) for x in patch["injuries"]]
            for inj in patch.get("injuries_add") or []:
                if inj not in rec.injuries:
                    rec.injuries.append(str(inj))
            for inj in patch.get("injuries_remove") or []:
                rec.injuries = [x for x in rec.injuries if x != inj]
            if "possessions" in patch:
                rec.possessions = [str(x) for x in patch["possessions"]]
            for pos in patch.get("possessions_add") or []:
                if pos not in rec.possessions:
                    rec.possessions.append(str(pos))
            for pos in patch.get("possessions_remove") or []:
                rec.possessions = [x for x in rec.possessions if x != pos]
            for fid in patch.get("known_fact_ids_add") or []:
                if fid not in rec.known_fact_ids:
                    rec.known_fact_ids.append(str(fid))
            for k, v in (patch.get("relationships") or {}).items():
                rec.relationships[str(k)] = str(v)
            rec.validate()

        for lid_raw, patch in (diff.get("locations") or {}).items():
            cand_name = str(patch.get("canonical_name") or "").strip()
            lid = (
                self.resolve_location(lid_raw)
                or (self.resolve_location(cand_name) if cand_name else None)
                or self.resolve_alias(lid_raw)
            )
            if lid not in self.locations:
                self.locations[lid] = LocationRecord(loc_id=lid, canonical_name=cand_name or lid_raw)
            loc = self.locations[lid]
            for scalar in ("canonical_name", "int_ext", "description", "nss_set_id", "nss_lighting_preset", "nss_cinematic_trope"):
                if scalar in patch and patch[scalar] is not None:
                    val = str(patch[scalar]).strip()
                    if not val:
                        continue
                    if scalar == "canonical_name" and loc.canonical_name and (val == lid_raw or val.startswith("LOC_")):
                        continue
                    if scalar == "description" and loc.description and not val:
                        continue
                    setattr(loc, scalar, val)
                    changes.append(f"loc:{lid}.{scalar}")
            for alias_cand in (lid_raw, cand_name):
                if alias_cand and alias_cand != lid and alias_cand != loc.canonical_name and alias_cand not in loc.aliases:
                    loc.aliases.append(alias_cand)
            if patch.get("nss_zones") and isinstance(patch["nss_zones"], list):
                cleaned_z = [str(z).strip() for z in patch["nss_zones"] if str(z).strip()]
                if cleaned_z:
                    loc.nss_zones = cleaned_z
            if patch.get("nss_size_m") and isinstance(patch["nss_size_m"], list) and len(patch["nss_size_m"]) == 3:
                loc.nss_size_m = [float(x) for x in patch["nss_size_m"]]
            if patch.get("nss_walls") and isinstance(patch["nss_walls"], dict):
                loc.nss_walls = {str(k): str(v) for k, v in patch["nss_walls"].items()}
            if patch.get("nss_compatible_archetypes") and isinstance(patch["nss_compatible_archetypes"], list):
                loc.nss_compatible_archetypes = [str(a) for a in patch["nss_compatible_archetypes"] if str(a).strip()]
            if "budget_weight" in patch:
                loc.budget_weight = float(patch["budget_weight"])

        loc_id_lowers = {k.lower() for k in self.locations}
        char_id_lowers = {k.lower() for k in self.characters}
        for pid_raw, patch in (diff.get("props") or {}).items():
            if not isinstance(patch, dict):
                continue
            pid_clean = str(pid_raw or "").strip()
            if not pid_clean:
                continue
            patch_name = str(patch.get("name") or "").strip()
            if pid_clean.lower() in loc_id_lowers or pid_clean.lower() in char_id_lowers:
                name_stem = _prop_stem(patch_name)
                if not name_stem or name_stem in loc_id_lowers or name_stem in char_id_lowers:
                    continue
                pid_clean = f"prop_{name_stem}"
            resolved_pid = self.resolve_prop(pid_clean, patch_name)
            pid = resolved_pid or pid_clean
            is_new_prop = pid not in self.props
            if is_new_prop:
                self.props[pid] = PropRecord(prop_id=pid, name=patch_name or pid_clean)
            prop = self.props[pid]
            if not is_new_prop:
                for alias_cand in (pid_clean, patch_name):
                    if alias_cand and alias_cand != pid and alias_cand != prop.name and alias_cand not in prop.aliases:
                        prop.aliases.append(alias_cand)
            for scalar in ("name", "owner_char_id", "location_id", "state", "nss_prompt", "nss_role"):
                if scalar in patch and patch[scalar] is not None:
                    raw_val = str(patch[scalar])
                    if scalar == "location_id" and raw_val.strip():
                        val = self.resolve_location(raw_val) or self.resolve_alias(raw_val)
                    elif scalar == "owner_char_id" and raw_val.strip():
                        val = self.resolve_alias(raw_val)
                    elif scalar == "nss_prompt":
                        existing_meta = bool(_META_NONPHYSICAL_PROMPT_RE.search(prop.nss_prompt))
                        incoming_meta = bool(_META_NONPHYSICAL_PROMPT_RE.search(raw_val))
                        if prop.nss_prompt.strip() and (
                            (not existing_meta and incoming_meta)
                            or (existing_meta == incoming_meta and len(raw_val.strip()) < len(prop.nss_prompt.strip()))
                        ):
                            continue
                        val = raw_val
                    elif scalar == "name" and not is_new_prop and prop.name.strip() and not prop.name.upper().startswith("PROP_"):
                        continue
                    else:
                        val = raw_val
                    setattr(prop, scalar, val)
                    changes.append(f"prop:{pid}.{scalar}={val}")
            if "is_chekhov" in patch:
                prop.is_chekhov = prop.is_chekhov or bool(patch["is_chekhov"])
            if "nss_hero" in patch:
                prop.nss_hero = prop.nss_hero or bool(patch["nss_hero"])

        for fid, patch in (diff.get("facts") or {}).items():
            if fid not in self.facts:
                self.facts[fid] = FactRecord(
                    fact_id=fid,
                    summary=str(patch.get("summary") or ""),
                    truth_value=bool(patch.get("truth_value", True)),
                    established_scene=str(patch.get("established_scene") or scene_id),
                )
            else:
                fact = self.facts[fid]
                if "summary" in patch:
                    fact.summary = str(patch["summary"])
                if "truth_value" in patch:
                    fact.truth_value = bool(patch["truth_value"])
            changes.append(f"fact:{fid}")

        entry = {"scene_id": scene_id, "changes": changes}
        self.audit_log.append(entry)
        return entry

    def to_dict(self) -> dict[str, Any]:
        return {
            "characters": {k: v.to_dict() for k, v in self.characters.items()},
            "locations": {k: v.to_dict() for k, v in self.locations.items()},
            "props": {k: v.to_dict() for k, v in self.props.items()},
            "facts": {k: v.to_dict() for k, v in self.facts.items()},
            "audit_log": list(self.audit_log),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EntityLedger":
        return cls(
            characters={k: CharacterRecord.from_dict(v) for k, v in (data.get("characters") or {}).items()},
            locations={k: LocationRecord.from_dict(v) for k, v in (data.get("locations") or {}).items()},
            props={k: PropRecord.from_dict(v) for k, v in (data.get("props") or {}).items()},
            facts={k: FactRecord.from_dict(v) for k, v in (data.get("facts") or {}).items()},
            audit_log=list(data.get("audit_log") or []),
        )


@dataclass
class OpenObligation:
    obligation_id: str
    kind: str
    description: str
    planted_scene: str
    expected_payoff_seq: int = 8
    resolved_scene: str | None = None
    status: str = "open"
    involved_entities: list[str] = field(default_factory=list)
    trigger_condition: str = ""

    def validate(self) -> None:
        if self.kind not in VALID_OBLIGATION_KINDS:
            raise ValueError(f"Invalid obligation kind {self.kind!r}")
        if self.status not in VALID_OBLIGATION_STATUSES:
            raise ValueError(f"Invalid obligation status {self.status!r}")

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        out = {
            "obligation_id": self.obligation_id,
            "kind": self.kind,
            "description": self.description,
            "planted_scene": self.planted_scene,
            "expected_payoff_seq": self.expected_payoff_seq,
            "resolved_scene": self.resolved_scene,
            "status": self.status,
            "involved_entities": list(self.involved_entities),
        }
        if self.trigger_condition:
            out["trigger_condition"] = self.trigger_condition
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "OpenObligation":
        ob = cls(
            obligation_id=str(data["obligation_id"]),
            kind=str(data["kind"]),
            description=str(data.get("description") or ""),
            planted_scene=str(data.get("planted_scene") or ""),
            expected_payoff_seq=int(data.get("expected_payoff_seq") or 8),
            resolved_scene=data.get("resolved_scene"),
            status=str(data.get("status") or "open"),
            involved_entities=[str(x) for x in (data.get("involved_entities") or [])],
            trigger_condition=str(data.get("trigger_condition") or ""),
        )
        ob.validate()
        return ob


@dataclass
class OpenObligationsLedger:
    obligations: dict[str, OpenObligation] = field(default_factory=dict)

    def plant(self, obligation: OpenObligation) -> None:
        obligation.validate()
        self.obligations[obligation.obligation_id] = obligation

    def resolve(self, obligation_id: str, scene_id: str, status: str = "paid_off") -> None:
        if obligation_id not in self.obligations:
            raise KeyError(f"Unknown obligation_id: {obligation_id}")
        if status not in {"paid_off", "subverted"}:
            raise ValueError(f"Invalid resolution status {status!r}")
        ob = self.obligations[obligation_id]
        ob.status = status
        ob.resolved_scene = scene_id

    def open_items(self) -> list[OpenObligation]:
        return [ob for ob in self.obligations.values() if ob.status == "open"]

    def to_dict(self) -> dict[str, Any]:
        return {"obligations": {k: v.to_dict() for k, v in self.obligations.items()}}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "OpenObligationsLedger":
        return cls(
            obligations={
                k: OpenObligation.from_dict(v) for k, v in (data.get("obligations") or {}).items()
            }
        )


@dataclass
class PlotEventNode:
    event_id: str
    scene_id: str
    sequence_num: int
    summary: str
    entering_value: str = ""
    exiting_value: str = ""
    protagonist_active_choice: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "scene_id": self.scene_id,
            "sequence_num": self.sequence_num,
            "summary": self.summary,
            "entering_value": self.entering_value,
            "exiting_value": self.exiting_value,
            "protagonist_active_choice": self.protagonist_active_choice,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PlotEventNode":
        return cls(
            event_id=str(data["event_id"]),
            scene_id=str(data.get("scene_id") or ""),
            sequence_num=int(data.get("sequence_num") or 1),
            summary=str(data.get("summary") or ""),
            entering_value=str(data.get("entering_value") or ""),
            exiting_value=str(data.get("exiting_value") or ""),
            protagonist_active_choice=bool(data.get("protagonist_active_choice", True)),
        )


@dataclass
class CausalEdge:
    source_event_id: str
    target_event_id: str
    relation: str = "causes"
    confidence: float = 1.0

    def validate(self) -> None:
        if self.relation not in VALID_CAUSAL_RELATIONS:
            raise ValueError(f"Invalid causal relation {self.relation!r}")

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        return {
            "source_event_id": self.source_event_id,
            "target_event_id": self.target_event_id,
            "relation": self.relation,
            "confidence": float(self.confidence),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CausalEdge":
        edge = cls(
            source_event_id=str(data["source_event_id"]),
            target_event_id=str(data["target_event_id"]),
            relation=str(data.get("relation") or "causes"),
            confidence=float(data.get("confidence") if data.get("confidence") is not None else 1.0),
        )
        edge.validate()
        return edge


@dataclass
class KGEdge:
    source_id: str
    target_id: str
    family: str
    relation: str
    scene_id: str = ""
    attributes: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        if self.family not in VALID_KG_FAMILIES:
            raise ValueError(f"Invalid KG relation family {self.family!r}; expected {sorted(VALID_KG_FAMILIES)}")

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        return {
            "source_id": self.source_id,
            "target_id": self.target_id,
            "family": self.family,
            "relation": self.relation,
            "scene_id": self.scene_id,
            "attributes": dict(self.attributes),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "KGEdge":
        edge = cls(
            source_id=str(data["source_id"]),
            target_id=str(data["target_id"]),
            family=str(data["family"]),
            relation=str(data["relation"]),
            scene_id=str(data.get("scene_id") or ""),
            attributes=dict(data.get("attributes") or {}),
        )
        edge.validate()
        return edge


_TRANSGRESSIVE_DOSSIER_RE = re.compile(
    r"\b(?:blackmail|extort(?:ion)?|weaponiz(?:e|es|ing)|forged?|crush\s+an?\s+|"
    r"frame\s+(?:him|her|them|[A-Z][a-z]+)|predatory|ruthless|corrupt|bribe)\b",
    re.IGNORECASE,
)


def normalize_moral_tier(raw: str | None) -> str:
    """Normalize LLM moral tier tags onto VALID_MORAL_TIERS."""
    val = str(raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    if val in VALID_MORAL_TIERS:
        return val
    if any(tok in val for tok in ("villain", "antag", "predator", "adversar", "ruthless")):
        return "antagonist"
    if any(tok in val for tok in ("egoist", "transgress", "opportunist", "corrupt", "manipulat")):
        return "egoist"
    if any(tok in val for tok in ("paragon", "heroic", "altruist")):
        return "paragon"
    return "flawed"


def format_voice_fingerprint(fp: dict[str, Any] | None) -> str:
    """Render a compact human/LLM-readable summary of syntactic voice fingerprint constraints."""
    if not isinstance(fp, dict) or not fp:
        return ""
    parts: list[str] = []
    if fp.get("target_words_per_sentence"):
        parts.append(f"sentence_len={fp['target_words_per_sentence']}")
    if fp.get("contraction_policy"):
        parts.append(f"contractions={fp['contraction_policy']}")
    if fp.get("question_habit"):
        parts.append(f"questions={fp['question_habit']}")
    if fp.get("punctuation_rhythm"):
        parts.append(f"rhythm={fp['punctuation_rhythm']}")
    dom = [str(x).strip() for x in (fp.get("domain_lexicon") or []) if str(x).strip()]
    if dom:
        parts.append(f"occasional_register_max_1_per_scene={dom[:5]}")
    forb = [str(x).strip() for x in (fp.get("forbidden_vocabulary") or []) if str(x).strip()]
    if forb:
        parts.append(f"forbidden={forb[:6]}")
    return "; ".join(parts)


@dataclass
class PersonaDossier:
    char_id: str
    syntactic_rhythm: str = ""
    lexical_exemplars: list[str] = field(default_factory=list)
    hidden_wound: str = ""
    conscious_objective: str = ""
    moral_ambivalence: str = ""
    hard_prohibitions: list[str] = field(default_factory=list)
    voice_fingerprint: dict[str, Any] = field(default_factory=dict)
    moral_tier: str = ""
    arc_voice_shift: str = ""

    @property
    def is_transgressive_role(self) -> bool:
        """Return True when the character is an egoist/antagonist needing uncensored role-play routing."""
        if self.moral_tier:
            return normalize_moral_tier(self.moral_tier) in {"egoist", "antagonist"}
        blob = f"{self.conscious_objective} {self.moral_ambivalence}"
        return bool(_TRANSGRESSIVE_DOSSIER_RE.search(blob))

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "char_id": self.char_id,
            "syntactic_rhythm": self.syntactic_rhythm,
            "lexical_exemplars": list(self.lexical_exemplars),
            "hidden_wound": self.hidden_wound,
            "conscious_objective": self.conscious_objective,
            "moral_ambivalence": self.moral_ambivalence,
            "hard_prohibitions": list(self.hard_prohibitions),
        }
        if self.voice_fingerprint:
            out["voice_fingerprint"] = dict(self.voice_fingerprint)
        if self.moral_tier:
            out["moral_tier"] = normalize_moral_tier(self.moral_tier)
        if self.arc_voice_shift:
            out["arc_voice_shift"] = self.arc_voice_shift
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PersonaDossier":
        raw_fp = data.get("voice_fingerprint")
        fp = dict(raw_fp) if isinstance(raw_fp, dict) else {}
        raw_mt = str(data.get("moral_tier") or "").strip()
        return cls(
            char_id=str(data["char_id"]),
            syntactic_rhythm=str(data.get("syntactic_rhythm") or ""),
            lexical_exemplars=[str(x) for x in (data.get("lexical_exemplars") or [])],
            hidden_wound=str(data.get("hidden_wound") or ""),
            conscious_objective=str(data.get("conscious_objective") or ""),
            moral_ambivalence=str(data.get("moral_ambivalence") or ""),
            hard_prohibitions=[str(x) for x in (data.get("hard_prohibitions") or [])],
            voice_fingerprint=fp,
            moral_tier=normalize_moral_tier(raw_mt) if raw_mt else "",
            arc_voice_shift=str(data.get("arc_voice_shift") or ""),
        )


@dataclass
class BudgetCharter:
    tier: str = "low_indie"
    genre: str = "thriller"
    target_pages_min: int = 95
    target_pages_max: int = 115
    max_unique_locations: int = 18
    max_shoot_days: int = 24
    budget_usd: int = 3_000_000
    max_flashbacks: int = 15
    format_type: str = "feature"
    episode_count: int | None = None
    chapters_per_episode: int | None = None
    episode_pages_min: int | None = None
    episode_pages_max: int | None = None
    max_on_camera_characters: int | None = None
    max_voice_only_characters: int | None = None
    prefer_catalog_sets: bool = False
    concept_brief: dict[str, Any] = field(default_factory=dict)

    @property
    def is_limited_series(self) -> bool:
        return self.format_type == "limited_series"

    @property
    def expected_sequence_count(self) -> int:
        if self.is_limited_series:
            return int(self.episode_count or 6)
        return 8

    def act2_sequence_range(self) -> tuple[int, int]:
        if self.is_limited_series:
            n = self.expected_sequence_count
            return (2, max(2, n - 1))
        return (3, 6)

    def validate(self) -> None:
        if self.tier not in VALID_BUDGET_TIERS:
            raise ValueError(f"Invalid budget tier {self.tier!r}; expected {sorted(VALID_BUDGET_TIERS)}")
        if self.format_type not in VALID_FORMAT_TYPES:
            raise ValueError(
                f"Invalid format_type {self.format_type!r}; expected {sorted(VALID_FORMAT_TYPES)}"
            )
        if self.target_pages_min <= 0 or self.target_pages_max < self.target_pages_min:
            raise ValueError("Invalid target page envelope")
        if self.episode_count is not None and self.episode_count <= 0:
            raise ValueError("episode_count must be positive")
        if self.chapters_per_episode is not None and self.chapters_per_episode <= 0:
            raise ValueError("chapters_per_episode must be positive")
        if (
            self.episode_pages_min is not None
            and self.episode_pages_max is not None
            and (self.episode_pages_min <= 0 or self.episode_pages_max < self.episode_pages_min)
        ):
            raise ValueError("Invalid episode page envelope")

    @classmethod
    def for_preset(
        cls,
        genre: str,
        tier: str,
        *,
        format_type: str = "feature",
        episode_count: int | None = None,
        chapters_per_episode: int | None = None,
        max_unique_locations: int | None = None,
        max_on_camera_characters: int | None = None,
        max_voice_only_characters: int | None = None,
        prefer_catalog_sets: bool | None = None,
        concept_brief: dict[str, Any] | None = None,
    ) -> "BudgetCharter":
        g = genre.strip().lower()
        t = tier.strip().lower()
        fmt = format_type.strip().lower()
        if t not in VALID_BUDGET_TIERS:
            raise ValueError(f"Invalid budget tier {tier!r}; expected {sorted(VALID_BUDGET_TIERS)}")
        if fmt not in VALID_FORMAT_TYPES:
            raise ValueError(f"Invalid format_type {format_type!r}; expected {sorted(VALID_FORMAT_TYPES)}")

        tier_defaults = {
            "bottle_series": (4, 14, 50_000),
            "micro": (8, 16, 250_000),
            "low_indie": (18, 25, 2_500_000),
            "pro_indie": (30, 36, 12_000_000),
            "studio": (60, 65, 65_000_000),
        }
        default_locs, max_days, budget_usd = tier_defaults[t]
        max_locs = max_unique_locations if max_unique_locations is not None else default_locs

        if fmt == "limited_series":
            ep_count = int(episode_count if episode_count is not None else 6)
            ch_per_ep = int(chapters_per_episode if chapters_per_episode is not None else 5)
            ep_min, ep_max = 10, 12
            p_min, p_max = ep_count * ep_min, ep_count * ep_max
            max_on_cam = max_on_camera_characters if max_on_camera_characters is not None else 4
            max_vo = max_voice_only_characters if max_voice_only_characters is not None else 3
            pref_cat = True if prefer_catalog_sets is None else bool(prefer_catalog_sets)
            max_fb = 3 if t == "bottle_series" else 6
            ch = cls(
                tier=t,
                genre=g,
                target_pages_min=p_min,
                target_pages_max=p_max,
                max_unique_locations=max_locs,
                max_shoot_days=max_days,
                budget_usd=budget_usd,
                max_flashbacks=max_fb,
                format_type=fmt,
                episode_count=ep_count,
                chapters_per_episode=ch_per_ep,
                episode_pages_min=ep_min,
                episode_pages_max=ep_max,
                max_on_camera_characters=max_on_cam,
                max_voice_only_characters=max_vo,
                prefer_catalog_sets=pref_cat,
                concept_brief=dict(concept_brief or {}),
            )
            ch.validate()
            return ch

        if g in {"horror", "comedy", "romcom", "dark_comedy"}:
            p_min, p_max = 90, 102
        elif g in {"drama", "thriller", "crime", "historical_drama", "courtroom_drama"}:
            p_min, p_max = 105, 120
        else:
            p_min, p_max = 90, 120

        ch = cls(
            tier=t,
            genre=g,
            target_pages_min=p_min,
            target_pages_max=p_max,
            max_unique_locations=max_locs,
            max_shoot_days=max_days,
            budget_usd=budget_usd,
            max_flashbacks=15,
            format_type=fmt,
            max_on_camera_characters=max_on_camera_characters,
            max_voice_only_characters=max_voice_only_characters,
            prefer_catalog_sets=bool(prefer_catalog_sets) if prefer_catalog_sets is not None else False,
            concept_brief=dict(concept_brief or {}),
        )
        ch.validate()
        return ch

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        out: dict[str, Any] = {
            "tier": self.tier,
            "genre": self.genre,
            "target_pages_min": self.target_pages_min,
            "target_pages_max": self.target_pages_max,
            "max_unique_locations": self.max_unique_locations,
            "max_shoot_days": self.max_shoot_days,
            "budget_usd": self.budget_usd,
            "max_flashbacks": self.max_flashbacks,
            "format_type": self.format_type,
        }
        if self.episode_count is not None:
            out["episode_count"] = self.episode_count
        if self.chapters_per_episode is not None:
            out["chapters_per_episode"] = self.chapters_per_episode
        if self.episode_pages_min is not None:
            out["episode_pages_min"] = self.episode_pages_min
        if self.episode_pages_max is not None:
            out["episode_pages_max"] = self.episode_pages_max
        if self.max_on_camera_characters is not None:
            out["max_on_camera_characters"] = self.max_on_camera_characters
        if self.max_voice_only_characters is not None:
            out["max_voice_only_characters"] = self.max_voice_only_characters
        if self.prefer_catalog_sets:
            out["prefer_catalog_sets"] = True
        if self.concept_brief:
            out["concept_brief"] = dict(self.concept_brief)
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BudgetCharter":
        ch = cls(
            tier=str(data.get("tier") or "low_indie"),
            genre=str(data.get("genre") or "thriller"),
            target_pages_min=int(data.get("target_pages_min") or 90),
            target_pages_max=int(data.get("target_pages_max") or 120),
            max_unique_locations=int(data.get("max_unique_locations") or 18),
            max_shoot_days=int(data.get("max_shoot_days") or 24),
            budget_usd=int(data.get("budget_usd") or 2_500_000),
            max_flashbacks=int(data.get("max_flashbacks") or 15),
            format_type=str(data.get("format_type") or "feature"),
            episode_count=int(data["episode_count"]) if data.get("episode_count") is not None else None,
            chapters_per_episode=(
                int(data["chapters_per_episode"]) if data.get("chapters_per_episode") is not None else None
            ),
            episode_pages_min=int(data["episode_pages_min"]) if data.get("episode_pages_min") is not None else None,
            episode_pages_max=int(data["episode_pages_max"]) if data.get("episode_pages_max") is not None else None,
            max_on_camera_characters=(
                int(data["max_on_camera_characters"]) if data.get("max_on_camera_characters") is not None else None
            ),
            max_voice_only_characters=(
                int(data["max_voice_only_characters"]) if data.get("max_voice_only_characters") is not None else None
            ),
            prefer_catalog_sets=bool(data.get("prefer_catalog_sets", False)),
            concept_brief=dict(data.get("concept_brief") or {}),
        )
        ch.validate()
        return ch


@dataclass
class WorldState:
    charter: BudgetCharter = field(default_factory=BudgetCharter)
    entities: EntityLedger = field(default_factory=EntityLedger)
    obligations: OpenObligationsLedger = field(default_factory=OpenObligationsLedger)
    personas: dict[str, PersonaDossier] = field(default_factory=dict)

    @classmethod
    def load(cls, project_dir: str | Path) -> "WorldState":
        root = Path(project_dir)
        charter_path = root / "plan" / "01_charter.json"
        entities_path = root / "state" / "entities.json"
        obligations_path = root / "state" / "obligations.json"
        personas_dir = root / "state" / "personas"

        charter = (
            BudgetCharter.from_dict(json.loads(charter_path.read_text(encoding="utf-8")))
            if charter_path.exists()
            else BudgetCharter()
        )
        entities = (
            EntityLedger.from_dict(json.loads(entities_path.read_text(encoding="utf-8")))
            if entities_path.exists()
            else EntityLedger()
        )
        obligations = (
            OpenObligationsLedger.from_dict(json.loads(obligations_path.read_text(encoding="utf-8")))
            if obligations_path.exists()
            else OpenObligationsLedger()
        )
        personas: dict[str, PersonaDossier] = {}
        if personas_dir.exists():
            for p_file in sorted(personas_dir.glob("*.json")):
                dossier = PersonaDossier.from_dict(json.loads(p_file.read_text(encoding="utf-8")))
                personas[dossier.char_id] = dossier

        return cls(charter=charter, entities=entities, obligations=obligations, personas=personas)

    def save(self, project_dir: str | Path) -> None:
        root = Path(project_dir)
        (root / "plan").mkdir(parents=True, exist_ok=True)
        (root / "state" / "personas").mkdir(parents=True, exist_ok=True)
        (root / "plan" / "01_charter.json").write_text(
            json.dumps(self.charter.to_dict(), indent=2) + "\n", encoding="utf-8"
        )
        (root / "state" / "entities.json").write_text(
            json.dumps(self.entities.to_dict(), indent=2) + "\n", encoding="utf-8"
        )
        (root / "state" / "obligations.json").write_text(
            json.dumps(self.obligations.to_dict(), indent=2) + "\n", encoding="utf-8"
        )
        for cid, dossier in self.personas.items():
            (root / "state" / "personas" / f"{cid}.json").write_text(
                json.dumps(dossier.to_dict(), indent=2) + "\n", encoding="utf-8"
            )
