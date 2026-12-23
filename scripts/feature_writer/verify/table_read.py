"""Table Read: Deterministic Spoken Performability Linter & Local ComfyUI TTS Synthesis."""

from __future__ import annotations

import copy
import json
import logging
import math
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..fountain.ast_types import ActionBlock, DialogueBlock, FountainDocument, Slugline

logger = logging.getLogger("feature_writer.table_read")

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_WORD_RE = re.compile(r"[A-Za-z0-9']+")
_CONTRACTION_RE = re.compile(r"\b[a-z]+['’][a-z]+\b", re.IGNORECASE)
_CLAUSE_PUNCT_RE = re.compile(r"[,;—]|--")
_PAPER_SUBORDINATOR_RE = re.compile(
    r"\b(?:wherein|notwithstanding|pursuant|furthermore|consequently|inasmuch|"
    r"nevertheless|respectively|heretofore|aforementioned|whereby|whereas|moreover)\b",
    re.IGNORECASE,
)
_APPOSITIVE_DASH_RE = re.compile(r"(?:\s+—|\s+--)\s*[^—\n]{4,}\s*(?:—|--)")
_STANDALONE_ALLCAPS_RE = re.compile(r"(?<![A-Za-z0-9\-/'’])([A-Z]{2,}(?:['’][A-Z]+)?)(?![A-Za-z0-9\-/'’])")

_TTS_ACRONYM_ALLOWLIST: frozenset[str] = frozenset(
    {
        "FBI", "CIA", "NSA", "NYPD", "LAPD", "SWAT", "DNA",
        "CEO", "CFO", "COO", "CTO", "VIP", "ID", "PIN", "ATM",
        "USB", "PDF", "GPS", "URL", "VPN", "PR", "HR", "ER",
        "ICU", "OR", "TV", "DJ", "AM", "PM", "US", "USA", "UK",
        "UN", "EU", "DA", "IRS", "SEC", "DOJ", "SSN", "VIN",
        "ETA", "ASAP", "OK", "AI", "LLM", "TTS", "MP3",
        "II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "XII",
    }
)

DEFAULT_PAUSE_HEADING_MS = 1000
DEFAULT_PAUSE_ACTION_MS = 500
DEFAULT_PAUSE_DIALOGUE_MS = 450
DEFAULT_PAUSE_PARENTHETICAL_MS = 300
DEFAULT_NARRATOR_VOICE = "bm_george"

_SLUG_INT_EXT_MAP: dict[str, str] = {
    "INT.": "Interior",
    "INT": "Interior",
    "EXT.": "Exterior",
    "EXT": "Exterior",
    "INT./EXT.": "Interior and exterior",
    "INT/EXT": "Interior and exterior",
    "I/E.": "Interior and exterior",
    "I/E": "Interior and exterior",
    "EST.": "Establishing",
    "EST": "Establishing",
}

KOKORO_VOICE_CATALOG: tuple[dict[str, Any], ...] = (
    {
        "id": "af_sky",
        "sex": "female",
        "accent": "american",
        "age_range": (20, 38),
        "traits": ("bright", "crisp", "agile", "modern", "young"),
    },
    {
        "id": "af_bella",
        "sex": "female",
        "accent": "american",
        "age_range": (28, 50),
        "traits": ("warm", "velvety", "alto", "poised", "confident"),
    },
    {
        "id": "af_sarah",
        "sex": "female",
        "accent": "american",
        "age_range": (40, 68),
        "traits": ("steady", "measured", "dry", "grounded", "calm"),
    },
    {
        "id": "bf_emma",
        "sex": "female",
        "accent": "british",
        "age_range": (30, 55),
        "traits": ("polished", "cool", "formal", "editorial", "articulate", "posh"),
    },
    {
        "id": "bf_isabella",
        "sex": "female",
        "accent": "british",
        "age_range": (50, 85),
        "traits": ("old-world", "refined", "warm", "older", "elderly", "stately", "formal", "matriarch"),
    },
    {
        "id": "am_puck",
        "sex": "male",
        "accent": "american",
        "age_range": (22, 42),
        "traits": ("sharp", "energetic", "nervous", "fast", "tense", "edgy", "young"),
    },
    {
        "id": "am_adam",
        "sex": "male",
        "accent": "american",
        "age_range": (35, 58),
        "traits": ("blunt", "assertive", "deep", "baritone", "transactional", "commanding", "gruff"),
    },
    {
        "id": "am_michael",
        "sex": "male",
        "accent": "american",
        "age_range": (42, 70),
        "traits": ("measured", "calm", "clinical", "dry", "mechanical", "disguised", "authoritative"),
    },
    {
        "id": "bm_george",
        "sex": "male",
        "accent": "british",
        "age_range": (45, 75),
        "traits": ("narrator", "authoritative", "refined", "formal", "crisp", "older"),
    },
    {
        "id": "bm_lewis",
        "sex": "male",
        "accent": "british",
        "age_range": (30, 55),
        "traits": ("icy", "precise", "lawyerly", "formal", "articulate", "dry", "smooth"),
    },
)

KOKORO_FEMALE_VOICES: tuple[str, ...] = tuple(v["id"] for v in KOKORO_VOICE_CATALOG if v["sex"] == "female")
KOKORO_MALE_VOICES: tuple[str, ...] = tuple(v["id"] for v in KOKORO_VOICE_CATALOG if v["sex"] == "male")


@dataclass
class TableReadIssue:
    code: str
    severity: str
    scene_id: str
    message: str
    speaker: str = ""
    quoted_text: str = ""

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "code": self.code,
            "severity": self.severity,
            "scene_id": self.scene_id,
            "message": self.message,
        }
        if self.speaker:
            out["speaker"] = self.speaker
        if self.quoted_text:
            out["quoted_text"] = self.quoted_text
        return out


@dataclass
class TableReadReport:
    passed: bool
    performability_score: float
    total_spoken_lines: int
    total_spoken_words: int
    estimated_spoken_seconds: float
    issues: list[TableReadIssue] = field(default_factory=list)
    cue_sheet: list[dict[str, Any]] = field(default_factory=list)
    speaker_rhythm_profiles: dict[str, dict[str, float]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "performability_score": round(self.performability_score, 3),
            "total_spoken_lines": self.total_spoken_lines,
            "total_spoken_words": self.total_spoken_words,
            "estimated_spoken_seconds": round(self.estimated_spoken_seconds, 1),
            "issues": [i.to_dict() for i in self.issues],
            "cue_sheet": list(self.cue_sheet),
            "speaker_rhythm_profiles": dict(self.speaker_rhythm_profiles),
        }


@dataclass
class AudioTableReadResult:
    episode_num: int
    cue_sheet_path: str
    audio_path: str
    voice_casting: dict[str, str]
    line_count: int
    estimated_duration_seconds: float
    storyboard_command: str
    mock: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "episode_num": self.episode_num,
            "cue_sheet_path": self.cue_sheet_path,
            "audio_path": self.audio_path,
            "voice_casting": dict(self.voice_casting),
            "line_count": self.line_count,
            "estimated_duration_seconds": round(self.estimated_duration_seconds, 1),
            "storyboard_command": self.storyboard_command,
            "mock": self.mock,
        }


def _split_sentences(text: str) -> list[str]:
    parts = [s.strip() for s in _SENTENCE_SPLIT_RE.split(text.strip()) if s.strip()]
    return parts or ([text.strip()] if text.strip() else [])


def normalize_text_for_tts(text: str) -> str:
    """Normalize ALL-CAPS screenplay emphasis words and dashes for natural TTS pronunciation."""
    if not text or not text.strip():
        return ""

    def _replace_caps(m: re.Match[str]) -> str:
        tok = m.group(1)
        base, sep, suffix = tok.partition("'")
        if not sep and "’" in tok:
            base, sep, suffix = tok.partition("’")
        if base in _TTS_ACRONYM_ALLOWLIST:
            return f"{base}{sep}{suffix.lower()}" if sep else base
        return tok.capitalize()

    out = _STANDALONE_ALLCAPS_RE.sub(_replace_caps, text)
    out = re.sub(r"\s*(?:—|--)\s*", ", ", out)
    out = re.sub(r",\s*,+", ",", out)
    out = re.sub(r"\s+", " ", out).strip()
    return out


def _format_slugline_for_speech(slugline: Slugline | None) -> str:
    """Convert a Fountain Slugline into natural spoken narration for table reads."""
    if slugline is None:
        return ""
    int_ext_raw = str(slugline.int_ext or "").strip().upper()
    int_ext_spoken = _SLUG_INT_EXT_MAP.get(int_ext_raw, int_ext_raw.rstrip(".").title() if int_ext_raw else "")
    loc_raw = str(slugline.location or "").strip()
    loc_spoken = normalize_text_for_tts(loc_raw.title() if loc_raw.isupper() else loc_raw)
    tod_raw = str(slugline.time_of_day or "").strip()
    tod_spoken = tod_raw.lower() if tod_raw else ""
    parts = [p for p in (int_ext_spoken, loc_spoken, tod_spoken) if p]
    if not parts:
        return normalize_text_for_tts(str(slugline.raw or "").strip())
    joined = ", ".join(parts)
    return joined if joined.endswith((".", "!", "?")) else f"{joined}."


def run_table_read_lint(
    doc: FountainDocument,
    *,
    beat_cards: list[Any] | None = None,
    charter: Any | None = None,
    episode_num: int | None = None,
) -> TableReadReport:
    """Lint spoken performability, breath length, nested paper prose, aloud rhythm clones, and crowding."""
    card_by_sid = {str(getattr(c, "scene_id", "") or "").strip(): c for c in (beat_cards or [])}
    is_ls = bool(getattr(charter, "is_limited_series", False)) if charter is not None else False

    issues: list[TableReadIssue] = []
    cue_sheet: list[dict[str, Any]] = []
    speaker_sents: dict[str, list[str]] = {}
    speaker_blocks: dict[str, list[str]] = {}
    total_spoken_lines = 0
    total_spoken_words = 0
    total_spoken_sec = 0.0
    line_counter = 0

    for idx, sc in enumerate(doc.scenes, start=1):
        sid = sc.scene_id or f"S{idx:03d}"
        card = card_by_sid.get(sid)
        is_crisis = bool(getattr(card, "is_high_stakes", False)) if card is not None else False
        ep_num = (
            (int(getattr(card, "episode_num", None) or getattr(card, "sequence_num", 0) or 0) or episode_num)
            if card is not None
            else episode_num
        )
        breath_limit = 22 if is_crisis else 28

        scene_spoken_sec = 0.0
        scene_action_lines = 0

        for el in sc.elements:
            if isinstance(el, ActionBlock):
                scene_action_lines += max(1, len([ln for ln in el.text.splitlines() if ln.strip()]))
                continue
            if not isinstance(el, DialogueBlock) or not el.spoken_text.strip():
                continue

            spoken = re.sub(r"\s+", " ", el.spoken_text).strip()
            words = _WORD_RE.findall(spoken)
            if not words:
                continue

            line_counter += 1
            total_spoken_lines += 1
            total_spoken_words += len(words)
            est_sec = round((len(words) / 2.5) + 0.35, 2)
            scene_spoken_sec += est_sec
            total_spoken_sec += est_sec

            speaker_key = (el.character or "SPEAKER").strip().upper()
            speaker_blocks.setdefault(speaker_key, []).append(spoken)
            sents = _split_sentences(spoken)
            speaker_sents.setdefault(speaker_key, []).extend(sents)

            line_flags: list[str] = []
            for sent in sents:
                s_words = _WORD_RE.findall(sent)
                clause_breaks = len(_CLAUSE_PUNCT_RE.findall(sent))
                if len(s_words) > breath_limit or clause_breaks > 3:
                    line_flags.append("TABLEREAD_BREATH_OVERLOAD")
                    issues.append(
                        TableReadIssue(
                            code="TABLEREAD_BREATH_OVERLOAD",
                            severity="warn",
                            scene_id=sid,
                            speaker=speaker_key,
                            quoted_text=sent[:140],
                            message=(
                                f"{speaker_key} line in {sid} has {len(s_words)} words / {clause_breaks} clause breaks "
                                f"in one breath (limit {breath_limit}w, <=3 clauses)."
                            ),
                        )
                    )

                sub_hits = _PAPER_SUBORDINATOR_RE.findall(sent)
                has_appositive = bool(_APPOSITIVE_DASH_RE.search(sent))
                if len(sub_hits) >= 2 or (len(sub_hits) >= 1 and has_appositive):
                    line_flags.append("TABLEREAD_NESTED_PROSE")
                    issues.append(
                        TableReadIssue(
                            code="TABLEREAD_NESTED_PROSE",
                            severity="warn",
                            scene_id=sid,
                            speaker=speaker_key,
                            quoted_text=sent[:140],
                            message=(
                                f"{speaker_key} line in {sid} reads like nested paper prose "
                                f"(markers={sub_hits}); break into spoken beats."
                            ),
                        )
                    )

            cue_sheet.append(
                {
                    "line_id": f"L{line_counter:04d}",
                    "scene_id": sid,
                    "episode_num": ep_num,
                    "speaker": speaker_key,
                    "extension": el.extension or "",
                    "text": spoken,
                    "word_count": len(words),
                    "est_duration_sec": est_sec,
                    "flags": sorted(set(line_flags)),
                }
            )

        scene_action_sec = scene_action_lines * 1.2
        scene_total_sec = scene_spoken_sec + scene_action_sec
        if (
            (is_ls or card is not None)
            and scene_spoken_sec >= 95.0
            and scene_total_sec > 0
            and (scene_spoken_sec / scene_total_sec) > 0.85
        ):
            issues.append(
                TableReadIssue(
                    code="TABLEREAD_SPOKEN_CROWDING",
                    severity="warn",
                    scene_id=sid,
                    message=(
                        f"{sid} spoken dialogue (~{scene_spoken_sec:.0f}s) crowds out visual action "
                        f"({scene_spoken_sec / scene_total_sec:.0%} of chapter runtime)."
                    ),
                )
            )

    # Aloud cadence vector per speaker (>= 4 spoken blocks)
    profiles: dict[str, dict[str, float]] = {}
    for spk, blocks in sorted(speaker_blocks.items()):
        if len(blocks) < 4:
            continue
        sents = speaker_sents.get(spk) or blocks
        sent_lens = [max(1, len(_WORD_RE.findall(s))) for s in sents]
        mean_len = sum(sent_lens) / len(sent_lens)
        var = sum((x - mean_len) ** 2 for x in sent_lens) / len(sent_lens)
        std_len = math.sqrt(var)
        all_text = " ".join(blocks)
        all_words = max(1, len(_WORD_RE.findall(all_text)))
        contraction_rate = len(_CONTRACTION_RE.findall(all_text)) / all_words
        q_rate = sum(s.count("?") for s in sents) / len(sents)
        ex_rate = sum(s.count("!") for s in sents) / len(sents)
        ell_rate = sum(s.count("...") for s in sents) / len(sents)
        profiles[spk] = {
            "mean_sent_words": round(mean_len, 2),
            "std_sent_words": round(std_len, 2),
            "contraction_rate": round(contraction_rate, 3),
            "question_rate": round(q_rate, 3),
            "exclamation_rate": round(ex_rate, 3),
            "ellipsis_rate": round(ell_rate, 3),
        }

    spk_names = sorted(profiles.keys())
    for i in range(len(spk_names)):
        for j in range(i + 1, len(spk_names)):
            a, b = spk_names[i], spk_names[j]
            pa, pb = profiles[a], profiles[b]
            dist = (
                abs(pa["mean_sent_words"] - pb["mean_sent_words"]) / 15.0
                + abs(pa["std_sent_words"] - pb["std_sent_words"]) / 10.0
                + abs(pa["contraction_rate"] - pb["contraction_rate"]) * 4.0
                + abs(pa["question_rate"] - pb["question_rate"])
                + abs(pa["exclamation_rate"] - pb["exclamation_rate"])
                + abs(pa["ellipsis_rate"] - pb["ellipsis_rate"])
            )
            if dist < 0.22:
                issues.append(
                    TableReadIssue(
                        code="TABLEREAD_RHYTHM_CLONE",
                        severity="warn",
                        scene_id="SEASON",
                        speaker=f"{a},{b}",
                        message=(
                            f"Aloud cadence of {a} and {b} is nearly identical (rhythm_dist={dist:.2f} < 0.22); "
                            "differentiate sentence length, contractions, or question habits."
                        ),
                    )
                )

    penalty = min(0.85, len(issues) * 0.05)
    score = max(0.0, 1.0 - penalty)
    passed = not any(i.severity == "error" for i in issues)
    return TableReadReport(
        passed=passed,
        performability_score=score,
        total_spoken_lines=total_spoken_lines,
        total_spoken_words=total_spoken_words,
        estimated_spoken_seconds=total_spoken_sec,
        issues=issues,
        cue_sheet=cue_sheet,
        speaker_rhythm_profiles=profiles,
    )


def build_table_read_script(
    doc: FountainDocument,
    *,
    beat_cards: list[Any] | None = None,
    episode_num: int | None = None,
    include_narration: bool = True,
    include_parentheticals: bool = True,
    pause_ms_override: int | None = None,
) -> list[dict[str, Any]]:
    """Build an ordered cue sheet (headings, action, parentheticals, dialogue) for audio table reads."""
    card_by_sid = {str(getattr(c, "scene_id", "") or "").strip(): c for c in (beat_cards or [])}
    default_pauses = {
        "heading": DEFAULT_PAUSE_HEADING_MS,
        "action": DEFAULT_PAUSE_ACTION_MS,
        "dialogue": DEFAULT_PAUSE_DIALOGUE_MS,
        "parenthetical": DEFAULT_PAUSE_PARENTHETICAL_MS,
    }

    def _pause_for(seg_type: str) -> int:
        if pause_ms_override is not None:
            return max(0, int(pause_ms_override))
        return default_pauses.get(seg_type, DEFAULT_PAUSE_DIALOGUE_MS)

    cues: list[dict[str, Any]] = []
    line_counter = 0

    def _append_cue(
        *,
        sid: str,
        ep_num: int | None,
        seg_type: str,
        speaker: str,
        extension: str,
        text: str,
    ) -> None:
        nonlocal line_counter
        cleaned = re.sub(r"\s+", " ", text).strip()
        words = _WORD_RE.findall(cleaned)
        if not words:
            return
        line_counter += 1
        pad = 0.35 if seg_type == "dialogue" else 0.25
        cues.append(
            {
                "line_id": f"L{line_counter:04d}",
                "scene_id": sid,
                "episode_num": ep_num,
                "segment_type": seg_type,
                "speaker": speaker,
                "extension": extension,
                "text": cleaned,
                "word_count": len(words),
                "est_duration_sec": round((len(words) / 2.5) + pad, 2),
                "pause_after_ms": _pause_for(seg_type),
            }
        )

    for idx, sc in enumerate(doc.scenes, start=1):
        sid = sc.scene_id or f"S{idx:03d}"
        card = card_by_sid.get(sid)
        ep_num = (
            (int(getattr(card, "episode_num", None) or getattr(card, "sequence_num", 0) or 0) or episode_num)
            if card is not None
            else episode_num
        )
        if include_narration and sc.slugline is not None:
            slug_text = _format_slugline_for_speech(sc.slugline)
            if slug_text:
                _append_cue(
                    sid=sid,
                    ep_num=ep_num,
                    seg_type="heading",
                    speaker="NARRATOR",
                    extension="",
                    text=slug_text,
                )

        for el in sc.elements:
            if isinstance(el, ActionBlock):
                if include_narration and el.text.strip():
                    _append_cue(
                        sid=sid,
                        ep_num=ep_num,
                        seg_type="action",
                        speaker="NARRATOR",
                        extension="",
                        text=el.text,
                    )
                continue

            if not isinstance(el, DialogueBlock):
                continue

            speaker_key = (el.character or "SPEAKER").strip().upper()
            ext = el.extension or ""
            spoken_buf: list[str] = []

            def _flush_spoken() -> None:
                if spoken_buf:
                    _append_cue(
                        sid=sid,
                        ep_num=ep_num,
                        seg_type="dialogue",
                        speaker=speaker_key,
                        extension=ext,
                        text=" ".join(spoken_buf),
                    )
                    spoken_buf.clear()

            for ln in el.lines:
                raw_line = ln.text.strip()
                if not raw_line:
                    continue
                if ln.is_parenthetical:
                    if include_narration and include_parentheticals:
                        _flush_spoken()
                        paren_clean = raw_line.strip("()").strip()
                        if paren_clean:
                            _append_cue(
                                sid=sid,
                                ep_num=ep_num,
                                seg_type="parenthetical",
                                speaker="NARRATOR",
                                extension="",
                                text=paren_clean,
                            )
                else:
                    spoken_buf.append(raw_line)
            _flush_spoken()

    return cues


def _parse_age_int(age_val: Any, dna_text: str = "") -> int | None:
    if isinstance(age_val, (int, float)) and not isinstance(age_val, bool):
        val = int(age_val)
        return val if 5 <= val <= 115 else None
    age_str = str(age_val or "").strip()
    m_exact = re.search(r"\b(\d{1,3})\b", age_str)
    if m_exact:
        val = int(m_exact.group(1))
        if 5 <= val <= 115:
            return val
    combined = f"{age_str} {dna_text}".lower()
    m_dec = re.search(r"\b(?:(early|mid|late)\s+)?(20|30|40|50|60|70|80)s\b", combined)
    if m_dec:
        mod, dec = m_dec.group(1), int(m_dec.group(2))
        offset = 2 if mod == "early" else (8 if mod == "late" else 5)
        return dec + offset
    if any(tok in combined for tok in ("elderly", "septuagenarian", "retired")):
        return 72
    if any(tok in combined for tok in ("young", "twenties")):
        return 25
    return None


def _build_character_metadata_lookup(
    world_state: Any | None,
    dossiers: Any | None = None,
) -> dict[str, dict[str, Any]]:
    meta: dict[str, dict[str, Any]] = {}

    def _merge(key: str, *, sex: str = "", age: Any = "", voice_profile: str = "", nss_dna: str = "") -> None:
        k = key.strip().upper()
        if not k:
            return
        cur = meta.setdefault(k, {"sex": "", "age": "", "voice_profile": "", "nss_dna": ""})
        if sex and not cur["sex"]:
            cur["sex"] = sex
        if age not in ("", None) and cur["age"] in ("", None):
            cur["age"] = age
        if voice_profile and not cur["voice_profile"]:
            cur["voice_profile"] = voice_profile
        if nss_dna and not cur["nss_dna"]:
            cur["nss_dna"] = nss_dna

    chars = getattr(getattr(world_state, "entities", None), "characters", {}) if world_state is not None else {}
    for cid, rec in chars.items():
        sex = str(getattr(rec, "sex", "") or "").strip()
        age = getattr(rec, "age", "")
        prof = str(getattr(rec, "voice_profile", "") or getattr(rec, "voice", "") or "").strip()
        dna = str(getattr(rec, "nss_dna", "") or "").strip()
        for alias in (cid, getattr(rec, "name", ""), *(getattr(rec, "aliases", []) or [])):
            if alias:
                _merge(str(alias), sex=sex, age=age, voice_profile=prof, nss_dna=dna)

    raw_list: list[Any] = []
    if isinstance(dossiers, dict):
        raw_list = list(dossiers.get("characters") or [])
    elif isinstance(dossiers, list):
        raw_list = list(dossiers)
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        sex = str(item.get("sex") or "").strip()
        age = item.get("age", "")
        prof = str(item.get("voice_profile") or item.get("voice") or "").strip()
        dna = str(item.get("nss_dna") or "").strip()
        for alias in (item.get("char_id"), item.get("name"), *(item.get("aliases") or [])):
            if alias:
                _merge(str(alias), sex=sex, age=age, voice_profile=prof, nss_dna=dna)
    return meta


def assign_kokoro_voices(
    cue_sheet: list[dict[str, Any]],
    world_state: Any | None = None,
    *,
    narrator_voice: str | None = None,
    dossiers: Any | None = None,
) -> dict[str, str]:
    """Cast Kokoro voices using metadata scoring (sex, age, accent, traits) + narrator reservation."""
    line_counts: dict[str, int] = {}
    first_seen: dict[str, int] = {}
    for idx, row in enumerate(cue_sheet):
        sp = str(row.get("speaker") or "").strip().upper()
        if not sp:
            continue
        line_counts[sp] = line_counts.get(sp, 0) + 1
        first_seen.setdefault(sp, idx)

    casting: dict[str, str] = {}
    used_voices: set[str] = set()
    if "NARRATOR" in line_counts:
        nav_voice = (narrator_voice or DEFAULT_NARRATOR_VOICE).strip() or DEFAULT_NARRATOR_VOICE
        casting["NARRATOR"] = nav_voice
        used_voices.add(nav_voice)

    meta_lookup = _build_character_metadata_lookup(world_state, dossiers=dossiers)
    entities = getattr(world_state, "entities", None) if world_state is not None else None

    cast_speakers = [sp for sp in line_counts if sp != "NARRATOR"]
    cast_speakers.sort(key=lambda sp: (-line_counts[sp], first_seen[sp]))

    for sp in cast_speakers:
        resolved = ""
        if entities is not None and hasattr(entities, "resolve_alias"):
            resolved = str(entities.resolve_alias(sp) or "").strip().upper()
        info = meta_lookup.get(sp) or meta_lookup.get(resolved) or {}

        sex_hint = str(info.get("sex") or "").strip().lower()
        prof_hint = str(info.get("voice_profile") or "").strip().lower()
        dna_hint = str(info.get("nss_dna") or "").strip().lower()
        combined_hint = f"{prof_hint} {dna_hint}".strip()
        age_int = _parse_age_int(info.get("age", ""), dna_hint)

        is_female = (
            sex_hint in {"female", "f", "woman"}
            or any(tok in combined_hint for tok in ("female", "woman", "alto", "soprano", "contralto", "gown", "mrs.", "ms."))
        )
        target_sex = "female" if is_female else "male"
        pool = [v for v in KOKORO_VOICE_CATALOG if v["sex"] == target_sex]

        accent_hint = ""
        if any(tok in combined_hint for tok in ("british", "uk", "english", "old-world", "old world", "european", "scandinavian", "posh", "continental")):
            accent_hint = "british"
        elif any(tok in combined_hint for tok in ("american", "midwest", "new york", "southern")):
            accent_hint = "american"

        best_voice = pool[0]["id"]
        best_score = (-999, 0)
        for rank_idx, cand in enumerate(pool):
            vid = str(cand["id"])
            score = 0
            if vid not in used_voices:
                score += 4
            if accent_hint and cand["accent"] == accent_hint:
                score += 3
            if age_int is not None:
                lo, hi = cand["age_range"]
                if lo <= age_int <= hi:
                    score += 2
                elif (lo - 10) <= age_int <= (hi + 10):
                    score += 1
            trait_hits = sum(1 for t in cand["traits"] if t in combined_hint)
            score += min(3, trait_hits)

            cand_key = (score, -rank_idx)
            if cand_key > best_score:
                best_score = cand_key
                best_voice = vid

        casting[sp] = best_voice
        used_voices.add(best_voice)

    return casting


def _split_tts_chunks(text: str, max_chars: int = 360) -> list[str]:
    clean = re.sub(r"\s+", " ", text).strip()
    if len(clean) <= max_chars:
        return [clean] if clean else []
    chunks: list[str] = []
    cur = ""
    for sent in _split_sentences(clean):
        if len(cur) + len(sent) + 1 <= max_chars:
            cur = f"{cur} {sent}".strip()
        else:
            if cur:
                chunks.append(cur)
            cur = sent[:max_chars]
    if cur:
        chunks.append(cur)
    return chunks


def _comfy_request_json(url: str, *, payload: dict[str, Any] | None = None, timeout: float = 30.0) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if payload is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _comfy_download_audio(base_url: str, filename: str, subfolder: str = "", file_type: str = "output") -> bytes:
    params = urllib.parse.urlencode({"filename": filename, "subfolder": subfolder, "type": file_type})
    url = f"{base_url.rstrip('/')}/view?{params}"
    with urllib.request.urlopen(url, timeout=30.0) as resp:
        return resp.read()


def _synthesize_line_comfy(
    base_url: str,
    workflow_template: dict[str, Any],
    text: str,
    speaker_name: str,
    *,
    poll_timeout_s: float = 120.0,
) -> bytes:
    wf = copy.deepcopy(workflow_template)
    wf["1"]["inputs"]["speaker_name"] = speaker_name
    wf["4"]["inputs"]["text"] = text
    client_id = uuid.uuid4().hex
    res = _comfy_request_json(f"{base_url.rstrip('/')}/prompt", payload={"prompt": wf, "client_id": client_id})
    prompt_id = str(res.get("prompt_id") or "").strip()
    if not prompt_id:
        raise RuntimeError(f"ComfyUI /prompt did not return prompt_id: {res}")

    deadline = time.monotonic() + poll_timeout_s
    while time.monotonic() < deadline:
        hist = _comfy_request_json(f"{base_url.rstrip('/')}/history/{urllib.parse.quote(prompt_id)}")
        entry = hist.get(prompt_id) if isinstance(hist, dict) else None
        if isinstance(entry, dict):
            outputs = entry.get("outputs") or {}
            for node_id in reversed(list(outputs.keys())):
                audios = (outputs.get(node_id) or {}).get("audio") or []
                if audios and isinstance(audios[0], dict) and audios[0].get("filename"):
                    info = audios[0]
                    return _comfy_download_audio(
                        base_url,
                        str(info["filename"]),
                        subfolder=str(info.get("subfolder") or ""),
                        file_type=str(info.get("type") or "output"),
                    )
        time.sleep(0.35)
    raise TimeoutError(f"Timed out waiting {poll_timeout_s:.0f}s for ComfyUI TTS prompt_id={prompt_id}")


def synthesize_table_read_audio(
    cue_sheet: list[dict[str, Any]],
    out_dir: Path,
    *,
    episode_num: int = 1,
    world_state: Any | None = None,
    comfy_url: str | None = None,
    workflow_path: str | Path = "comfy/text_to_speech.json",
    pause_ms: int | None = None,
    mock: bool = False,
    storyboard_nss_path: str = "",
    narrator_voice: str | None = None,
    dossiers: Any | None = None,
) -> AudioTableReadResult:
    """Write Table-Read cue sheet JSON and optionally synthesize local Kokoro + ffmpeg MP3 audio."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    casting = assign_kokoro_voices(
        cue_sheet,
        world_state=world_state,
        narrator_voice=narrator_voice,
        dossiers=dossiers,
    )

    def _pause_ms_for_row(row: dict[str, Any]) -> int:
        if pause_ms is not None:
            return max(0, int(pause_ms))
        raw = row.get("pause_after_ms")
        if raw is not None:
            return max(0, int(raw))
        return DEFAULT_PAUSE_DIALOGUE_MS

    cue_path = out_dir / f"ep{episode_num:02d}_table_read.json"
    audio_path = out_dir / f"ep{episode_num:02d}_table_read.mp3"
    est_dur = sum(float(r.get("est_duration_sec") or 0.0) for r in cue_sheet) + sum(
        _pause_ms_for_row(r) / 1000.0 for r in cue_sheet[:-1]
    )
    sb_target = storyboard_nss_path or f"exports/episodes/ep{episode_num:02d}.nss.md"
    storyboard_cmd = f"npm run director -- --script {sb_target} --mode storyboard --unattended"

    cue_payload = {
        "episode_num": episode_num,
        "voice_casting": casting,
        "estimated_duration_seconds": round(est_dur, 1),
        "storyboard_command": storyboard_cmd,
        "cue_sheet": cue_sheet,
    }
    cue_path.write_text(json.dumps(cue_payload, indent=2) + "\n", encoding="utf-8")

    if mock:
        # Offline deterministic mock MP3 stub for unit tests (no ComfyUI/ffmpeg required)
        audio_path.write_bytes(b"ID3\x03\x00\x00\x00\x00\x00\x00MOCK_TABLE_READ_MP3")
        return AudioTableReadResult(
            episode_num=episode_num,
            cue_sheet_path=str(cue_path),
            audio_path=str(audio_path),
            voice_casting=casting,
            line_count=len(cue_sheet),
            estimated_duration_seconds=est_dur,
            storyboard_command=storyboard_cmd,
            mock=True,
        )

    if not cue_sheet:
        raise ValueError(f"Episode {episode_num} has 0 spoken/narrated segments to synthesize.")

    wf_file = Path(workflow_path)
    if not wf_file.exists():
        raise FileNotFoundError(f"Missing ComfyUI TTS workflow template: {wf_file}")
    workflow_template = json.loads(wf_file.read_text(encoding="utf-8"))

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg is required on PATH to concatenate table-read audio clips.")

    base_url = (
        comfy_url
        or os.environ.get("COMFY_URL")
        or os.environ.get("COMFYUI_HOST")
        or "http://localhost:8188"
    ).strip()
    try:
        _comfy_request_json(f"{base_url.rstrip('/')}/system_stats", timeout=5.0)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(
            f"ComfyUI server is unreachable at {base_url} ({exc}). Start ComfyUI or pass --comfy-url."
        ) from exc

    logger.info(
        "[table-read] Synthesizing %d segment(s) for Episode %d (voices=%s)...",
        len(cue_sheet),
        episode_num,
        casting,
    )

    lines_dir = out_dir / f"ep{episode_num:02d}_lines"
    lines_dir.mkdir(parents=True, exist_ok=True)
    chunk_entries: list[tuple[Path, int]] = []
    chunk_idx = 0
    total_cues = len(cue_sheet)
    for row_idx, row in enumerate(cue_sheet, start=1):
        sp = str(row.get("speaker") or "").strip().upper()
        default_fallback = casting.get("NARRATOR", KOKORO_MALE_VOICES[0])
        speaker_voice = casting.get(sp, default_fallback)
        norm_text = normalize_text_for_tts(str(row.get("text") or ""))
        chunks = _split_tts_chunks(norm_text)
        row_pause_ms = _pause_ms_for_row(row)
        for c_i, chunk in enumerate(chunks):
            chunk_idx += 1
            mp3_bytes = _synthesize_line_comfy(base_url, workflow_template, chunk, speaker_voice)
            clip_path = lines_dir / f"{row['line_id']}_{chunk_idx:03d}.mp3"
            clip_path.write_bytes(mp3_bytes)
            trailing_ms = row_pause_ms if c_i == len(chunks) - 1 else 0
            chunk_entries.append((clip_path, trailing_ms))
        if row_idx % 10 == 0 or row_idx == total_cues:
            logger.info("[table-read] Synthesized %d/%d cue(s) (%d audio chunks)", row_idx, total_cues, chunk_idx)

    if len(chunk_entries) == 1:
        audio_path.write_bytes(chunk_entries[0][0].read_bytes())
    else:
        silence_cache: dict[int, Path] = {}

        def _get_silence_file(ms: int) -> Path:
            if ms in silence_cache:
                return silence_cache[ms]
            s_path = lines_dir / f"_pause_{ms}ms.mp3"
            subprocess.run(
                [
                    ffmpeg_bin,
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    "anullsrc=r=24000:cl=mono",
                    "-t",
                    f"{ms / 1000.0:.3f}",
                    "-c:a",
                    "libmp3lame",
                    "-b:a",
                    "128k",
                    str(s_path),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            silence_cache[ms] = s_path
            return s_path

        concat_entries: list[str] = []
        for i, (cp, trailing_ms) in enumerate(chunk_entries):
            safe_cp = str(cp.resolve()).replace("'", "'\\''")
            concat_entries.append(f"file '{safe_cp}'")
            if trailing_ms > 0 and i < len(chunk_entries) - 1:
                safe_sil = str(_get_silence_file(trailing_ms).resolve()).replace("'", "'\\''")
                concat_entries.append(f"file '{safe_sil}'")

        list_file = lines_dir / "_concat.txt"
        list_file.write_text("\n".join(concat_entries) + "\n", encoding="utf-8")
        subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_file),
                "-c:a",
                "libmp3lame",
                "-b:a",
                "128k",
                str(audio_path),
            ],
            check=True,
            capture_output=True,
            text=True,
        )

    return AudioTableReadResult(
        episode_num=episode_num,
        cue_sheet_path=str(cue_path),
        audio_path=str(audio_path),
        voice_casting=casting,
        line_count=len(cue_sheet),
        estimated_duration_seconds=est_dur,
        storyboard_command=storyboard_cmd,
        mock=False,
    )
