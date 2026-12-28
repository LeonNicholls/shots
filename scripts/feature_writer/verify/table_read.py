"""Table Read: Deterministic Spoken Performability Linter & Local ComfyUI TTS Synthesis."""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import math
import mimetypes
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..fountain.ast_types import ActionBlock, DialogueBlock, FountainDocument, Slugline
from ..runtime.router import load_dotenv_file
from .audio_controls import annotate_cue_sheet_delivery
from .gemini_tts import (
    DEFAULT_GEMINI_TTS_MODEL,
    DEFAULT_GEMINI_VOICES_CATALOG,
    assign_gemini_voices,
    fetch_gemini_voice_library,
    synthesize_line_gemini_tts,
)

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
DEFAULT_HIGGS3_WORKFLOW = "comfy/text_to_cloned_speech_higgs3.json"
DEFAULT_KOKORO_WORKFLOW = "comfy/text_to_speech.json"
DEFAULT_VOICES_CATALOG = "voices/voices.json"
DEFAULT_HIGGS3_SEED = 1077890811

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
    engine: str = "higgs3"
    voice_casting_details: dict[str, dict[str, Any]] = field(default_factory=dict)
    tag_mode: str = "none"
    tag_cost_usd: float = 0.0
    cached_clips: int = 0
    tts_model: str = ""
    tts_cost_usd: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "episode_num": self.episode_num,
            "engine": self.engine,
            "tts_model": self.tts_model,
            "tts_cost_usd": round(float(self.tts_cost_usd), 6),
            "cue_sheet_path": self.cue_sheet_path,
            "audio_path": self.audio_path,
            "voice_casting": dict(self.voice_casting),
            "voice_casting_details": dict(self.voice_casting_details),
            "tag_mode": self.tag_mode,
            "tag_cost_usd": round(float(self.tag_cost_usd), 6),
            "cached_clips": int(self.cached_clips),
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
        parenthetical: str = "",
    ) -> None:
        nonlocal line_counter
        cleaned = re.sub(r"\s+", " ", text).strip()
        words = _WORD_RE.findall(cleaned)
        if not words:
            return
        line_counter += 1
        pad = 0.35 if seg_type == "dialogue" else 0.25
        entry: dict[str, Any] = {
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
        if parenthetical:
            entry["parenthetical"] = parenthetical
        cues.append(entry)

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
            pending_paren = ""

            def _flush_spoken() -> None:
                nonlocal pending_paren
                if spoken_buf:
                    _append_cue(
                        sid=sid,
                        ep_num=ep_num,
                        seg_type="dialogue",
                        speaker=speaker_key,
                        extension=ext,
                        text=" ".join(spoken_buf),
                        parenthetical=pending_paren,
                    )
                    spoken_buf.clear()
                    pending_paren = ""

            for ln in el.lines:
                raw_line = ln.text.strip()
                if not raw_line:
                    continue
                if ln.is_parenthetical:
                    paren_clean = raw_line.strip("()").strip()
                    if include_narration and include_parentheticals:
                        _flush_spoken()
                        if paren_clean:
                            _append_cue(
                                sid=sid,
                                ep_num=ep_num,
                                seg_type="parenthetical",
                                speaker="NARRATOR",
                                extension="",
                                text=paren_clean,
                            )
                            pending_paren = paren_clean
                    elif paren_clean:
                        pending_paren = f"{pending_paren}; {paren_clean}".strip("; ") if pending_paren else paren_clean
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


def _age_int_to_voice_bucket(age_int: int | None) -> str:
    if age_int is None:
        return ""
    if age_int < 13:
        return "child"
    if age_int < 20:
        return "teens"
    if age_int < 30:
        return "twenties"
    if age_int < 40:
        return "thirties"
    if age_int < 50:
        return "forties"
    if age_int < 60:
        return "fifties"
    if age_int < 70:
        return "sixties"
    return "seventies"


_AGE_BUCKET_ORDER: dict[str, int] = {
    "child": 0,
    "teens": 1,
    "twenties": 2,
    "thirties": 3,
    "forties": 4,
    "fifties": 5,
    "sixties": 6,
    "seventies": 7,
}

_ACCENT_HINTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("british", ("british", "uk", "english", "posh", "london", "old-world", "old world", "refined")),
    ("australian", ("australian", "aussie", "sydney", "melbourne")),
    ("canadian", ("canadian", "toronto", "montreal")),
    ("indian", ("indian", "south asian", "mumbai", "delhi")),
    ("chinese", ("chinese", "mandarin", "cantonese")),
    ("japanese", ("japanese", "tokyo")),
    ("korean", ("korean", "seoul")),
    ("portuguese", ("portuguese", "brazilian", "lisbon")),
    ("russian", ("russian", "slavic", "eastern european")),
    ("american", ("american", "united states", "midwest", "mid-atlantic", "new york", "southern", "california", "texas")),
)


def load_voices_catalog(
    voices_catalog_path: str | Path = DEFAULT_VOICES_CATALOG,
) -> list[dict[str, Any]]:
    """Load voices/voices.json entries, preferring files that exist beside the catalog."""
    cat_path = Path(voices_catalog_path)
    if not cat_path.exists():
        raise FileNotFoundError(f"Missing voices catalog: {cat_path}")
    raw = json.loads(cat_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(f"Expected a JSON array in voices catalog: {cat_path}")
    entries = [e for e in raw if isinstance(e, dict) and str(e.get("path") or "").strip()]
    base_dir = cat_path.parent
    existing = [e for e in entries if (base_dir / str(e["path"])).exists()]
    return existing if existing else entries


def _detect_accent_hint(combined_hint: str) -> str:
    for canonical, tokens in _ACCENT_HINTS:
        if any(tok in combined_hint for tok in tokens):
            return canonical
    return ""


def _entry_accent_matches(entry: dict[str, Any], accent_hint: str) -> bool:
    if not accent_hint:
        return False
    acc = str(entry.get("accents") or "").strip().lower()
    if accent_hint == "american":
        return "united states" in acc or "american" in acc
    return accent_hint in acc


def _format_voice_rel_path(catalog_path: Path, filename: str) -> str:
    rel_dir = catalog_path.parent
    joined = rel_dir / filename
    try:
        return joined.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return joined.as_posix()


def assign_cloned_voices(
    cue_sheet: list[dict[str, Any]],
    world_state: Any | None = None,
    *,
    voices_catalog_path: str | Path = DEFAULT_VOICES_CATALOG,
    narrator_voice: str | None = None,
    dossiers: Any | None = None,
    voice_pool: str = "auto",
) -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
    """Cast unique reference clips from voices/voices.json with ground-truth transcripts."""
    cat_path = Path(voices_catalog_path)
    entries = load_voices_catalog(cat_path)
    by_basename = {Path(str(e["path"])).name: e for e in entries}

    pool_mode = (voice_pool or "auto").strip().lower()
    if pool_mode == "omnivoice":
        filtered_pool = [e for e in entries if Path(str(e["path"])).name.startswith("omnivoice_")]
        base_pool = filtered_pool if filtered_pool else entries
    elif pool_mode == "common_voice":
        filtered_pool = [e for e in entries if Path(str(e["path"])).name.startswith("common_voice_")]
        base_pool = filtered_pool if filtered_pool else entries
    else:
        base_pool = entries

    line_counts: dict[str, int] = {}
    first_seen: dict[str, int] = {}
    for idx, row in enumerate(cue_sheet):
        sp = str(row.get("speaker") or "").strip().upper()
        if not sp:
            continue
        line_counts[sp] = line_counts.get(sp, 0) + 1
        first_seen.setdefault(sp, idx)

    casting: dict[str, str] = {}
    details: dict[str, dict[str, Any]] = {}
    used_basenames: set[str] = set()

    def _record_entry(speaker: str, entry: dict[str, Any], source: str) -> None:
        fname = Path(str(entry["path"])).name
        vpath = _format_voice_rel_path(cat_path, fname)
        casting[speaker] = vpath
        details[speaker] = {
            "voice_path": vpath,
            "filename": fname,
            "reference_text": str(entry.get("sentence") or "").strip(),
            "gender": str(entry.get("gender") or ""),
            "age": str(entry.get("age") or ""),
            "accents": str(entry.get("accents") or ""),
            "source": source,
        }
        used_basenames.add(fname)

    # 1. Cast NARRATOR first (honoring --narrator-voice or preferring studio-clean omnivoice male middle-aged)
    if "NARRATOR" in line_counts:
        nav_override = (narrator_voice or "").strip()
        if nav_override:
            ov_name = Path(nav_override).name
            if ov_name in by_basename:
                _record_entry("NARRATOR", by_basename[ov_name], "override_catalog")
            else:
                casting["NARRATOR"] = nav_override
                details["NARRATOR"] = {
                    "voice_path": nav_override,
                    "filename": ov_name,
                    "reference_text": "",
                    "gender": "",
                    "age": "",
                    "accents": "",
                    "source": "override_external",
                }
                used_basenames.add(ov_name)
        else:
            best_nav = base_pool[0]
            best_nav_score = (-999, "")
            for cand in base_pool:
                fname = Path(str(cand["path"])).name
                score = 0
                if cand.get("gender") == "male_masculine":
                    score += 6
                if cand.get("age") in {"forties", "fifties", "sixties"}:
                    score += 4
                elif cand.get("age") == "thirties":
                    score += 2
                if pool_mode == "auto" and fname.startswith("omnivoice_"):
                    score += 4
                if _entry_accent_matches(cand, "british"):
                    score += 2
                elif _entry_accent_matches(cand, "american"):
                    score += 1
                key = (score, fname)
                if key > best_nav_score:
                    best_nav_score = key
                    best_nav = cand
            _record_entry("NARRATOR", best_nav, "catalog_scored")

    # 2. Gather existing voice assignments + metadata from world_state & dossiers
    meta_lookup = _build_character_metadata_lookup(world_state, dossiers=dossiers)
    entities = getattr(world_state, "entities", None) if world_state is not None else None
    chars = getattr(entities, "characters", {}) if entities is not None else {}

    saved_voice_by_sp: dict[str, str] = {}
    for cid, rec in chars.items():
        v_raw = str(getattr(rec, "voice", "") or "").strip()
        if not v_raw:
            continue
        for alias in (cid, getattr(rec, "name", ""), *(getattr(rec, "aliases", []) or [])):
            if alias:
                saved_voice_by_sp.setdefault(str(alias).strip().upper(), v_raw)
    raw_dossiers = list(dossiers.get("characters") or []) if isinstance(dossiers, dict) else (list(dossiers) if isinstance(dossiers, list) else [])
    for item in raw_dossiers:
        if not isinstance(item, dict):
            continue
        v_raw = str(item.get("voice") or "").strip()
        if not v_raw:
            continue
        for alias in (item.get("char_id"), item.get("name"), *(item.get("aliases") or [])):
            if alias:
                saved_voice_by_sp.setdefault(str(alias).strip().upper(), v_raw)

    cast_speakers = [sp for sp in line_counts if sp != "NARRATOR"]
    cast_speakers.sort(key=lambda sp: (-line_counts[sp], first_seen[sp]))

    for sp in cast_speakers:
        resolved = ""
        if entities is not None and hasattr(entities, "resolve_alias"):
            resolved = str(entities.resolve_alias(sp) or "").strip().upper()
        # Reuse valid existing voices/*.mp3|.wav assignment first for cross-episode continuity
        saved = saved_voice_by_sp.get(sp) or saved_voice_by_sp.get(resolved) or ""
        if saved and ("/" in saved or "\\" in saved or saved.lower().endswith((".mp3", ".wav"))):
            s_name = Path(saved).name
            if s_name in by_basename:
                _record_entry(sp, by_basename[s_name], "world_state_reuse")
                continue
            if Path(saved).exists():
                casting[sp] = saved
                details[sp] = {
                    "voice_path": saved,
                    "filename": s_name,
                    "reference_text": "",
                    "gender": "",
                    "age": "",
                    "accents": "",
                    "source": "world_state_external",
                }
                used_basenames.add(s_name)
                continue

        info = meta_lookup.get(sp) or meta_lookup.get(resolved) or {}
        sex_hint = str(info.get("sex") or "").strip().lower()
        prof_hint = str(info.get("voice_profile") or "").strip().lower()
        dna_hint = str(info.get("nss_dna") or "").strip().lower()
        combined_hint = f"{prof_hint} {dna_hint}".strip()
        age_int = _parse_age_int(info.get("age", ""), dna_hint)
        target_bucket = _age_int_to_voice_bucket(age_int)
        accent_hint = _detect_accent_hint(combined_hint)

        is_female = (
            sex_hint in {"female", "f", "woman"}
            or any(tok in combined_hint for tok in ("female", "woman", "alto", "soprano", "contralto", "gown", "mrs.", "ms."))
        )
        target_gender = "female_feminine" if is_female else "male_masculine"
        gender_pool = [e for e in base_pool if e.get("gender") == target_gender]
        cand_pool = gender_pool if gender_pool else base_pool

        best_entry = cand_pool[0]
        best_score = (-999, "")
        for cand in cand_pool:
            fname = Path(str(cand["path"])).name
            score = 0
            if fname not in used_basenames:
                score += 10
            if cand.get("gender") == target_gender:
                score += 6
            cand_bucket = str(cand.get("age") or "").strip().lower()
            if target_bucket and cand_bucket == target_bucket:
                score += 4
            elif target_bucket and cand_bucket in _AGE_BUCKET_ORDER:
                if abs(_AGE_BUCKET_ORDER[cand_bucket] - _AGE_BUCKET_ORDER[target_bucket]) == 1:
                    score += 2
            if accent_hint and _entry_accent_matches(cand, accent_hint):
                score += 4
            elif not accent_hint and _entry_accent_matches(cand, "american"):
                score += 1
            if pool_mode == "auto":
                is_omni = fname.startswith("omnivoice_")
                if accent_hint and accent_hint != "american":
                    if is_omni:
                        score += 3
                else:
                    if not is_omni:
                        score += 2
            key = (score, fname)
            if key > best_score:
                best_score = key
                best_entry = cand

        _record_entry(sp, best_entry, "catalog_scored")

    return casting, details


def _comfy_upload_audio(
    base_url: str,
    local_path: Path,
    remote_name: str,
    *,
    timeout: float = 60.0,
) -> str:
    """Upload a local reference audio file to ComfyUI's input directory via multipart /upload/image."""
    boundary = f"----ShotsBoundary{uuid.uuid4().hex}"
    mime = mimetypes.guess_type(local_path.name)[0] or "audio/mpeg"
    file_bytes = local_path.read_bytes()
    parts = [
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="overwrite"\r\n\r\n'
            f"true\r\n"
        ).encode("utf-8"),
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="image"; filename="{remote_name}"\r\n'
            f"Content-Type: {mime}\r\n\r\n"
        ).encode("utf-8"),
        file_bytes,
        f"\r\n--{boundary}--\r\n".encode("utf-8"),
    ]
    body = b"".join(parts)
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/upload/image",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        if isinstance(data, dict) and data.get("name"):
            return str(data["name"])
    return remote_name


def _build_higgs3_workflow(
    workflow_template: dict[str, Any],
    *,
    text: str,
    remote_audio_name: str,
    reference_text: str = "",
    seed: int | None = None,
) -> dict[str, Any]:
    """Populate Higgs v3 Voice Clone workflow; prune Whisper node 5 when reference_text is known."""
    wf = copy.deepcopy(workflow_template)
    if "8" in wf and isinstance(wf["8"].get("inputs"), dict):
        wf["8"]["inputs"]["audio"] = remote_audio_name
    if "35" in wf and isinstance(wf["35"].get("inputs"), dict):
        wf["35"]["inputs"]["text"] = text
        if seed is not None:
            wf["35"]["inputs"]["seed"] = int(seed)
        ref_clean = (reference_text or "").strip()
        if ref_clean:
            wf["35"]["inputs"]["reference_text"] = ref_clean
            wf.pop("5", None)
        elif "5" in wf:
            wf["35"]["inputs"]["reference_text"] = ["5", 0]
    return wf


def _synthesize_line_higgs3(
    base_url: str,
    workflow_template: dict[str, Any],
    *,
    text: str,
    remote_audio_name: str,
    reference_text: str = "",
    seed: int | None = None,
    poll_timeout_s: float = 300.0,
) -> bytes:
    wf = _build_higgs3_workflow(
        workflow_template,
        text=text,
        remote_audio_name=remote_audio_name,
        reference_text=reference_text,
        seed=seed,
    )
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
        time.sleep(0.5)
    raise TimeoutError(f"Timed out waiting {poll_timeout_s:.0f}s for ComfyUI Higgs v3 prompt_id={prompt_id}")


def _clip_cache_key(
    engine: str,
    workflow_id: str,
    voice_id: str,
    reference_text: str,
    text: str,
    seed: int | None,
) -> str:
    payload = json.dumps(
        {
            "engine": engine,
            "workflow": workflow_id,
            "voice": voice_id,
            "ref_text": reference_text,
            "text": text,
            "seed": seed,
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


def _probe_audio_stream(audio_path: Path) -> tuple[int, int]:
    """Return (sample_rate, channels) via ffprobe, defaulting to (24000, 1)."""
    ffprobe_bin = shutil.which("ffprobe")
    if not ffprobe_bin or not audio_path.exists():
        return 24000, 1
    try:
        res = subprocess.run(
            [
                ffprobe_bin,
                "-v",
                "error",
                "-select_streams",
                "a:0",
                "-show_entries",
                "stream=sample_rate,channels",
                "-of",
                "json",
                str(audio_path),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        streams = (json.loads(res.stdout) or {}).get("streams") or []
        if streams and isinstance(streams[0], dict):
            sr = int(streams[0].get("sample_rate") or 24000)
            ch = int(streams[0].get("channels") or 1)
            return max(8000, sr), max(1, min(2, ch))
    except Exception:
        pass
    return 24000, 1


def _deterministic_line_seed(base_seed: int, line_id: str, chunk_idx: int) -> int:
    digest = hashlib.sha256(f"{base_seed}:{line_id}:{chunk_idx}".encode("utf-8")).digest()
    return (int.from_bytes(digest[:4], "big") % 2_000_000_000) + 1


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
    engine: str = "higgs3",
    workflow_path: str | Path | None = None,
    voices_catalog_path: str | Path = DEFAULT_VOICES_CATALOG,
    voice_pool: str = "auto",
    tag_mode: str = "none",
    tag_router: Any | None = None,
    seed: int = DEFAULT_HIGGS3_SEED,
    use_cache: bool = True,
    pause_ms: int | None = None,
    mock: bool = False,
    storyboard_nss_path: str = "",
    narrator_voice: str | None = None,
    dossiers: Any | None = None,
    precast_voices: dict[str, str] | None = None,
    precast_details: dict[str, dict[str, Any]] | None = None,
    gemini_tts_model: str = DEFAULT_GEMINI_TTS_MODEL,
    gemini_voices_catalog: str | Path = DEFAULT_GEMINI_VOICES_CATALOG,
    refresh_gemini_voices: bool = False,
    tts_concurrency: int = 4,
    max_tts_cost_usd: float | None = None,
    gemini_api_key: str | None = None,
) -> AudioTableReadResult:
    """Annotate delivery tags, write cue sheet JSON, and synthesize Higgs v3, Gemini TTS, or Kokoro MP3 audio."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    eff_engine = (engine or "higgs3").strip().lower()
    if eff_engine not in {"higgs3", "gemini", "kokoro"}:
        raise ValueError(f"Unsupported table-read TTS engine: {engine!r}")

    eff_tts_model = (gemini_tts_model or DEFAULT_GEMINI_TTS_MODEL).strip() if eff_engine == "gemini" else ""
    eff_workflow = (
        Path(workflow_path)
        if workflow_path is not None and str(workflow_path).strip()
        else Path(DEFAULT_HIGGS3_WORKFLOW if eff_engine == "higgs3" else DEFAULT_KOKORO_WORKFLOW)
    )
    meta_lookup = _build_character_metadata_lookup(world_state, dossiers=dossiers)
    eff_gemini_key = ""

    if eff_engine == "gemini":
        if not mock or refresh_gemini_voices:
            load_dotenv_file()
            eff_gemini_key = (gemini_api_key or os.environ.get("GEMINI_API_KEY") or "").strip()
        if refresh_gemini_voices and not mock:
            fetch_gemini_voice_library(api_key=eff_gemini_key, catalog_path=gemini_voices_catalog)
        if precast_voices is not None:
            casting = dict(precast_voices)
            casting_details = dict(precast_details or {})
        else:
            casting, casting_details = assign_gemini_voices(
                cue_sheet,
                world_state=world_state,
                voices_catalog_path=gemini_voices_catalog,
                narrator_voice=narrator_voice,
                dossiers=dossiers,
                allow_fallback=mock,
                char_meta_lookup=meta_lookup,
            )
    elif eff_engine == "higgs3":
        if precast_voices is not None:
            casting = dict(precast_voices)
            casting_details = dict(precast_details or {})
        else:
            casting, casting_details = assign_cloned_voices(
                cue_sheet,
                world_state=world_state,
                voices_catalog_path=voices_catalog_path,
                narrator_voice=narrator_voice,
                dossiers=dossiers,
                voice_pool=voice_pool,
            )
    else:
        casting = assign_kokoro_voices(
            cue_sheet,
            world_state=world_state,
            narrator_voice=narrator_voice,
            dossiers=dossiers,
        )
        casting_details = {}

    # Run inline control-tag annotation BEFORE contacting ComfyUI (avoids VRAM clash with Ollama).
    annotated_cues, tag_cost_usd = annotate_cue_sheet_delivery(
        cue_sheet,
        router=tag_router,
        world_state=world_state,
        dossiers=dossiers,
        mode=tag_mode,
        text_normalizer=normalize_text_for_tts,
        char_meta_lookup=meta_lookup,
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
    est_dur = sum(float(r.get("est_duration_sec") or 0.0) for r in annotated_cues) + sum(
        _pause_ms_for_row(r) / 1000.0 for r in annotated_cues[:-1]
    )
    sb_target = storyboard_nss_path or f"exports/episodes/ep{episode_num:02d}.nss.md"
    storyboard_cmd = f"npm run director -- --script {sb_target} --mode storyboard --unattended"

    cue_payload = {
        "episode_num": episode_num,
        "engine": eff_engine,
        "tts_model": eff_tts_model,
        "tts_cost_usd": 0.0,
        "tag_mode": tag_mode,
        "tag_cost_usd": round(tag_cost_usd, 6),
        "voice_casting": casting,
        "voice_casting_details": casting_details,
        "estimated_duration_seconds": round(est_dur, 1),
        "storyboard_command": storyboard_cmd,
        "cue_sheet": annotated_cues,
    }
    cue_path.write_text(json.dumps(cue_payload, indent=2) + "\n", encoding="utf-8")

    if mock:
        audio_path.write_bytes(b"ID3\x03\x00\x00\x00\x00\x00\x00MOCK_TABLE_READ_MP3")
        return AudioTableReadResult(
            episode_num=episode_num,
            cue_sheet_path=str(cue_path),
            audio_path=str(audio_path),
            voice_casting=casting,
            line_count=len(annotated_cues),
            estimated_duration_seconds=est_dur,
            storyboard_command=storyboard_cmd,
            mock=True,
            engine=eff_engine,
            voice_casting_details=casting_details,
            tag_mode=tag_mode,
            tag_cost_usd=tag_cost_usd,
            cached_clips=0,
            tts_model=eff_tts_model,
            tts_cost_usd=0.0,
        )

    if not annotated_cues:
        raise ValueError(f"Episode {episode_num} has 0 spoken/narrated segments to synthesize.")

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg is required on PATH to concatenate table-read audio clips.")

    workflow_template: dict[str, Any] = {}
    workflow_id = ""
    base_url = ""
    if eff_engine in {"higgs3", "kokoro"}:
        if not eff_workflow.exists():
            raise FileNotFoundError(f"Missing ComfyUI TTS workflow template: {eff_workflow}")
        workflow_template = json.loads(eff_workflow.read_text(encoding="utf-8"))
        workflow_id = hashlib.sha256(eff_workflow.read_bytes()).hexdigest()[:10]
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
    else:
        if not eff_gemini_key:
            raise ValueError("GEMINI_API_KEY is required for --engine gemini TTS synthesis.")

    logger.info(
        "[table-read] Synthesizing %d segment(s) for Episode %d (engine=%s%s, tags=%s, voices=%s)...",
        len(annotated_cues),
        episode_num,
        eff_engine,
        f", model={eff_tts_model}" if eff_tts_model else "",
        tag_mode,
        casting,
    )

    lines_dir = out_dir / f"ep{episode_num:02d}_lines"
    lines_dir.mkdir(parents=True, exist_ok=True)
    uploaded_refs: dict[str, str] = {}
    cached_clips = 0
    tts_cost_usd = 0.0
    chunk_entries: list[tuple[Path, int]] = []
    chunk_idx = 0
    total_cues = len(annotated_cues)

    if eff_engine == "gemini":
        pending_jobs: list[tuple[int, str, Path, str, str, str]] = []
        default_fallback = casting.get("NARRATOR") or next(iter(casting.values()), "")
        for row_idx, row in enumerate(annotated_cues, start=1):
            sp = str(row.get("speaker") or "").strip().upper()
            row_pause_ms = _pause_ms_for_row(row)
            line_id = str(row.get("line_id") or f"L{row_idx:04d}")
            voice_id = casting.get(sp, default_fallback)
            g_text = str(
                row.get("gemini_text")
                or row.get("normalized_text")
                or normalize_text_for_tts(str(row.get("text") or ""))
            ).strip()
            g_style = str(row.get("gemini_style") or "").strip()
            if not g_text:
                continue
            chunk_idx += 1
            cache_key = _clip_cache_key(eff_engine, eff_tts_model, voice_id, g_style, g_text, None)
            clip_path = lines_dir / f"{line_id}_{chunk_idx:03d}_{cache_key}.wav"
            chunk_entries.append((clip_path, row_pause_ms))
            if use_cache and clip_path.exists() and clip_path.stat().st_size > 0:
                cached_clips += 1
            else:
                pending_jobs.append((row_idx, line_id, clip_path, voice_id, g_text, g_style))

        if pending_jobs:
            budget_lock = threading.Lock()
            eff_workers = max(1, min(8, int(tts_concurrency or 4)))
            done_count = cached_clips
            total_needed = len(chunk_entries)

            def _run_gemini_job(job: tuple[int, str, Path, str, str, str]) -> float:
                _, lid, cp, vid, gt, gs = job
                with budget_lock:
                    if max_tts_cost_usd is not None and (tag_cost_usd + tts_cost_usd) >= max_tts_cost_usd:
                        raise RuntimeError(
                            f"Gemini TTS budget cap reached (${tag_cost_usd + tts_cost_usd:.4f} >= ${max_tts_cost_usd:.4f}) "
                            f"before synthesizing {lid}."
                        )
                wav_bytes, clip_cost, _ = synthesize_line_gemini_tts(
                    api_key=eff_gemini_key,
                    text=gt,
                    voice_id=vid,
                    style=gs,
                    model=eff_tts_model,
                )
                cp.write_bytes(wav_bytes)
                return clip_cost

            with ThreadPoolExecutor(max_workers=eff_workers) as executor:
                futures = [executor.submit(_run_gemini_job, job) for job in pending_jobs]
                for fut in as_completed(futures):
                    clip_cost = fut.result()
                    with budget_lock:
                        tts_cost_usd += clip_cost
                        done_count += 1
                        if done_count % 10 == 0 or done_count == total_needed:
                            logger.info(
                                "[table-read] Gemini TTS %d/%d cue(s) ready (%d cached, tts_cost=$%.4f)",
                                done_count,
                                total_needed,
                                cached_clips,
                                tts_cost_usd,
                            )
    else:
        for row_idx, row in enumerate(annotated_cues, start=1):
            sp = str(row.get("speaker") or "").strip().upper()
            row_pause_ms = _pause_ms_for_row(row)
            line_id = str(row.get("line_id") or f"L{row_idx:04d}")

            if eff_engine == "higgs3":
                default_fallback = casting.get("NARRATOR") or next(iter(casting.values()), "")
                voice_path_str = casting.get(sp, default_fallback)
                voice_info = casting_details.get(sp) or {}
                ref_text = str(voice_info.get("reference_text") or "").strip()
                tagged_text = str(row.get("tagged_text") or row.get("normalized_text") or normalize_text_for_tts(str(row.get("text") or ""))).strip()
                if not tagged_text:
                    continue

                chunk_idx += 1
                line_seed = _deterministic_line_seed(seed, line_id, chunk_idx) if seed else None
                cache_key = _clip_cache_key(eff_engine, workflow_id, voice_path_str, ref_text, tagged_text, line_seed)
                clip_path = lines_dir / f"{line_id}_{chunk_idx:03d}_{cache_key}.mp3"

                if use_cache and clip_path.exists() and clip_path.stat().st_size > 0:
                    cached_clips += 1
                else:
                    if voice_path_str not in uploaded_refs:
                        local_voice = Path(voice_path_str)
                        if not local_voice.exists():
                            raise FileNotFoundError(f"Missing reference voice audio file for {sp}: {local_voice}")
                        remote_name = f"tr_ref_{local_voice.name}"
                        uploaded_refs[voice_path_str] = _comfy_upload_audio(base_url, local_voice, remote_name)
                        logger.info("[table-read] Uploaded voice ref %s -> %s", local_voice, uploaded_refs[voice_path_str])
                    mp3_bytes = _synthesize_line_higgs3(
                        base_url,
                        workflow_template,
                        text=tagged_text,
                        remote_audio_name=uploaded_refs[voice_path_str],
                        reference_text=ref_text,
                        seed=line_seed,
                    )
                    clip_path.write_bytes(mp3_bytes)
                chunk_entries.append((clip_path, row_pause_ms))
            else:
                default_fallback = casting.get("NARRATOR", KOKORO_MALE_VOICES[0])
                speaker_voice = casting.get(sp, default_fallback)
                norm_text = str(row.get("normalized_text") or normalize_text_for_tts(str(row.get("text") or "")))
                chunks = _split_tts_chunks(norm_text)
                for c_i, chunk in enumerate(chunks):
                    chunk_idx += 1
                    cache_key = _clip_cache_key(eff_engine, workflow_id, speaker_voice, "", chunk, None)
                    clip_path = lines_dir / f"{line_id}_{chunk_idx:03d}_{cache_key}.mp3"
                    if use_cache and clip_path.exists() and clip_path.stat().st_size > 0:
                        cached_clips += 1
                    else:
                        mp3_bytes = _synthesize_line_comfy(base_url, workflow_template, chunk, speaker_voice)
                        clip_path.write_bytes(mp3_bytes)
                    trailing_ms = row_pause_ms if c_i == len(chunks) - 1 else 0
                    chunk_entries.append((clip_path, trailing_ms))

            if row_idx % 10 == 0 or row_idx == total_cues:
                logger.info(
                    "[table-read] Synthesized %d/%d cue(s) (%d audio chunks, %d cached)",
                    row_idx,
                    total_cues,
                    chunk_idx,
                    cached_clips,
                )

    if eff_engine == "gemini" and tts_cost_usd > 0.0:
        cue_payload["tts_cost_usd"] = round(tts_cost_usd, 6)
        cue_path.write_text(json.dumps(cue_payload, indent=2) + "\n", encoding="utf-8")

    is_wav_concat = eff_engine == "gemini"
    if len(chunk_entries) == 1:
        single_clip = chunk_entries[0][0]
        if single_clip.suffix.lower() == ".wav":
            sample_rate, channels = _probe_audio_stream(single_clip)
            subprocess.run(
                [
                    ffmpeg_bin,
                    "-y",
                    "-i",
                    str(single_clip),
                    "-c:a",
                    "libmp3lame",
                    "-ar",
                    str(sample_rate),
                    "-ac",
                    str(channels),
                    "-b:a",
                    "128k",
                    str(audio_path),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
        else:
            audio_path.write_bytes(single_clip.read_bytes())
    else:
        sample_rate, channels = _probe_audio_stream(chunk_entries[0][0])
        ch_layout = "stereo" if channels >= 2 else "mono"
        silence_cache: dict[int, Path] = {}

        def _get_silence_file(ms: int) -> Path:
            if ms in silence_cache:
                return silence_cache[ms]
            s_ext = ".wav" if is_wav_concat else ".mp3"
            s_path = lines_dir / f"_pause_{ms}ms_{sample_rate}hz_{channels}ch{s_ext}"
            if not (s_path.exists() and s_path.stat().st_size > 0):
                codec_args = (
                    ["-c:a", "pcm_s16le", "-ar", str(sample_rate), "-ac", str(channels)]
                    if is_wav_concat
                    else ["-c:a", "libmp3lame", "-ar", str(sample_rate), "-ac", str(channels), "-b:a", "128k"]
                )
                subprocess.run(
                    [
                        ffmpeg_bin,
                        "-y",
                        "-f",
                        "lavfi",
                        "-i",
                        f"anullsrc=r={sample_rate}:cl={ch_layout}",
                        "-t",
                        f"{ms / 1000.0:.3f}",
                        *codec_args,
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
                "-ar",
                str(sample_rate),
                "-ac",
                str(channels),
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
        line_count=len(annotated_cues),
        estimated_duration_seconds=est_dur,
        storyboard_command=storyboard_cmd,
        mock=False,
        engine=eff_engine,
        voice_casting_details=casting_details,
        tag_mode=tag_mode,
        tag_cost_usd=tag_cost_usd,
        cached_clips=cached_clips,
        tts_model=eff_tts_model,
        tts_cost_usd=round(tts_cost_usd, 6),
    )
