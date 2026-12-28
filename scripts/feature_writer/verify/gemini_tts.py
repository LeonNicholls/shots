"""Gemini 3.8 TTS Extended Voice Library casting and Interactions API synthesis."""

from __future__ import annotations

import base64
import io
import json
import logging
import re
import urllib.parse
import urllib.request
import wave
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from ..runtime.router import _urlopen_json_with_retry

logger = logging.getLogger("feature_writer.gemini_tts")

DEFAULT_GEMINI_TTS_MODEL = "gemini-3.8-flash-tts"
DEFAULT_GEMINI_VOICES_CATALOG = "references/gemini_tts_voices.json"
GEMINI_API_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
_INLINE_HIGGS_TAG_RE = re.compile(r"<\|[^|>]*\|>")
_WORD_RE = re.compile(r"[a-z]{4,}")
_STOP_WORDS = frozenset(
    {
        "with", "from", "that", "this", "into", "over", "under", "like", "very", "more",
        "less", "some", "have", "been", "were", "they", "their", "them", "when", "what",
        "also", "just", "only", "male", "female", "woman", "voice", "speaks", "speech",
        "tone", "sound", "sounds", "years", "year", "wearing", "jacket", "coat", "shirt",
        "hair", "eyes", "tall", "short", "thin", "dark", "light",
    }
)

# Official Gemini 3.8 TTS pricing per 1M tokens: (input_text_usd, output_audio_usd).
# Promo rates apply through Dec 31, 2026; standard rates apply starting Jan 1, 2027.
GEMINI_TTS_PRICING_PER_1M: dict[str, dict[str, tuple[float, float]]] = {
    "gemini-3.8-flash-tts": {
        "pre_2027": (0.50, 9.00),
        "from_2027": (1.00, 18.00),
    },
    "gemini-3.8-flash-lite-tts": {
        "pre_2027": (0.50, 6.00),
        "from_2027": (1.00, 12.00),
    },
}

# 30 curated studio prebuilt voices used ONLY when allow_fallback=True (e.g. offline --mock / tests).
GEMINI_PREBUILT_FALLBACK_VOICES: tuple[dict[str, Any], ...] = (
    {"id": "Charon", "display_name": "Charon", "gender": "male", "pitch": "low", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Informative, Authoritative, Narrator", "context": "Audiobook, Documentary", "description": "Deep, steady, authoritative narrator voice.", "type": "prebuilt"},
    {"id": "Puck", "display_name": "Puck", "gender": "male", "pitch": "medium", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Upbeat, Sharp, Energetic", "context": "Conversational, Character", "description": "Lively, agile mid-register male voice.", "type": "prebuilt"},
    {"id": "Fenrir", "display_name": "Fenrir", "gender": "male", "pitch": "low", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Excitable, Intense, Gritty", "context": "Drama, Character", "description": "Bold, resonant low male voice with edge.", "type": "prebuilt"},
    {"id": "Orus", "display_name": "Orus", "gender": "male", "pitch": "low", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Firm, Steady, Guarded", "context": "Drama, Narration", "description": "Grounded, firm, deliberate male delivery.", "type": "prebuilt"},
    {"id": "Enceladus", "display_name": "Enceladus", "gender": "male", "pitch": "low", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Breathy, Intimate, Calm", "context": "Audiobook, Drama", "description": "Quiet, close-mic breathy male voice.", "type": "prebuilt"},
    {"id": "Iapetus", "display_name": "Iapetus", "gender": "male", "pitch": "medium", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Clear, Measured, Direct", "context": "News, Conversational", "description": "Crisp, clear, articulate male voice.", "type": "prebuilt"},
    {"id": "Umbriel", "display_name": "Umbriel", "gender": "male", "pitch": "low", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Easygoing, Dry, Wry", "context": "Conversational, Drama", "description": "Relaxed, slightly dry low male tone.", "type": "prebuilt"},
    {"id": "Algieba", "display_name": "Algieba", "gender": "male", "pitch": "medium", "language_code": "en-GB", "region_code": "GB", "accent": "British", "persona": "Smooth, Polished, Formal", "context": "Audiobook, Drama", "description": "Smooth, refined British male delivery.", "type": "prebuilt"},
    {"id": "Algenib", "display_name": "Algenib", "gender": "male", "pitch": "low", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Gravelly, Weathered, Tough", "context": "Character, Drama", "description": "Rough-edged gravelly baritone.", "type": "prebuilt"},
    {"id": "Rasalgethi", "display_name": "Rasalgethi", "gender": "male", "pitch": "medium", "language_code": "en-GB", "region_code": "GB", "accent": "British", "persona": "Informative, Crisp, Analytical", "context": "Documentary, News", "description": "Precise, articulate analytical voice.", "type": "prebuilt"},
    {"id": "Alnilam", "display_name": "Alnilam", "gender": "male", "pitch": "low", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Firm, Commanding, Blunt", "context": "Drama, Narration", "description": "Direct, commanding lower male voice.", "type": "prebuilt"},
    {"id": "Schedar", "display_name": "Schedar", "gender": "male", "pitch": "medium", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Even, Calm, Clinical", "context": "Documentary, Narration", "description": "Balanced, understated even male tone.", "type": "prebuilt"},
    {"id": "Achird", "display_name": "Achird", "gender": "male", "pitch": "medium", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Friendly, Warm, Approachable", "context": "Conversational, Character", "description": "Natural, warm conversational male voice.", "type": "prebuilt"},
    {"id": "Zubenelgenubi", "display_name": "Zubenelgenubi", "gender": "male", "pitch": "low", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Casual, Deadpan, Flat", "context": "Conversational, Drama", "description": "Unfussy, deadpan casual male register.", "type": "prebuilt"},
    {"id": "Sadachbia", "display_name": "Sadachbia", "gender": "male", "pitch": "medium", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Lively, Alert, Brisk", "context": "Conversational, Character", "description": "Quick, alert mid-register male voice.", "type": "prebuilt"},
    {"id": "Sadaltager", "display_name": "Sadaltager", "gender": "male", "pitch": "low", "language_code": "en-GB", "region_code": "GB", "accent": "British", "persona": "Knowledgeable, Narrator, Poised", "context": "Audiobook, Documentary", "description": "Composed, seasoned British narrator.", "type": "prebuilt"},
    {"id": "Kore", "display_name": "Kore", "gender": "female", "pitch": "medium", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Firm, Poised, Articulate", "context": "Drama, Narration", "description": "Clear, firm, poised female lead voice.", "type": "prebuilt"},
    {"id": "Zephyr", "display_name": "Zephyr", "gender": "female", "pitch": "high", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Bright, Agile, Modern", "context": "Conversational, Character", "description": "Bright, crisp higher-register female voice.", "type": "prebuilt"},
    {"id": "Leda", "display_name": "Leda", "gender": "female", "pitch": "high", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Youthful, Curious, Quick", "context": "Character, Conversational", "description": "Youthful, nimble female voice.", "type": "prebuilt"},
    {"id": "Aoede", "display_name": "Aoede", "gender": "female", "pitch": "medium", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Breezy, Warm, Natural", "context": "Conversational, Audiobook", "description": "Relaxed, natural warm female tone.", "type": "prebuilt"},
    {"id": "Callirrhoe", "display_name": "Callirrhoe", "gender": "female", "pitch": "medium", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Easygoing, Grounded, Dry", "context": "Drama, Conversational", "description": "Unforced, grounded female voice.", "type": "prebuilt"},
    {"id": "Autonoe", "display_name": "Autonoe", "gender": "female", "pitch": "high", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Bright, Alert, Energetic", "context": "Conversational, Character", "description": "Energetic, expressive bright female voice.", "type": "prebuilt"},
    {"id": "Despina", "display_name": "Despina", "gender": "female", "pitch": "medium", "language_code": "en-GB", "region_code": "GB", "accent": "British", "persona": "Smooth, Refined, Cool", "context": "Audiobook, Drama", "description": "Silky, composed British female voice.", "type": "prebuilt"},
    {"id": "Erinome", "display_name": "Erinome", "gender": "female", "pitch": "medium", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Clear, Clinical, Precise", "context": "News, Documentary", "description": "Clean, crisp, analytical female tone.", "type": "prebuilt"},
    {"id": "Laomedeia", "display_name": "Laomedeia", "gender": "female", "pitch": "high", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Upbeat, Animated, Expressive", "context": "Conversational, Character", "description": "Lively, animated female voice.", "type": "prebuilt"},
    {"id": "Achernar", "display_name": "Achernar", "gender": "female", "pitch": "high", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Soft, Intimate, Guarded", "context": "Audiobook, Drama", "description": "Soft, delicate female delivery.", "type": "prebuilt"},
    {"id": "Gacrux", "display_name": "Gacrux", "gender": "female", "pitch": "low", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Mature, Measured, Authoritative", "context": "Drama, Narration", "description": "Mature, resonant low female voice.", "type": "prebuilt"},
    {"id": "Pulcherrima", "display_name": "Pulcherrima", "gender": "female", "pitch": "medium", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Forward, Assertive, Confident", "context": "Drama, Character", "description": "Direct, confident, forward female tone.", "type": "prebuilt"},
    {"id": "Vindemiatrix", "display_name": "Vindemiatrix", "gender": "female", "pitch": "low", "language_code": "en-GB", "region_code": "GB", "accent": "British", "persona": "Gentle, Older, Refined", "context": "Audiobook, Drama", "description": "Gentle, dignified mature British female voice.", "type": "prebuilt"},
    {"id": "Sulafat", "display_name": "Sulafat", "gender": "female", "pitch": "medium", "language_code": "en-US", "region_code": "US", "accent": "American", "persona": "Warm, Velvety, Empathetic", "context": "Audiobook, Conversational", "description": "Warm, rich, velvety female delivery.", "type": "prebuilt"},
)

_CORE_STUDIO_IDS: frozenset[str] = frozenset(v["id"].lower() for v in GEMINI_PREBUILT_FALLBACK_VOICES)

_ACCENT_HINTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("british", ("british", "uk", "english", "posh", "london", "old-world", "old world", "refined")),
    ("australian", ("australian", "aussie", "sydney", "melbourne")),
    ("irish", ("irish", "dublin", "celtic")),
    ("scottish", ("scottish", "edinburgh", "glasgow")),
    ("canadian", ("canadian", "toronto", "montreal")),
    ("indian", ("indian", "south asian", "mumbai", "delhi")),
    ("french", ("french", "paris")),
    ("german", ("german", "berlin")),
    ("spanish", ("spanish", "castilian", "latin", "mexican")),
    ("italian", ("italian", "roman")),
    ("russian", ("russian", "slavic", "eastern european")),
    ("american", ("american", "united states", "midwest", "mid-atlantic", "new york", "southern", "california", "texas", "boston", "chicago")),
)

_DRAMATIC_CONTEXT_TOKENS = (
    "audiobook", "story", "narration", "narrative", "drama", "character", "conversational",
    "dialogue", "film", "fiction", "podcast", "radio", "theater", "theatre",
)


def _resolve_gemini_tts_rates(model: str, *, today: date | None = None) -> tuple[float, float]:
    d = today or date.today()
    key = (model or DEFAULT_GEMINI_TTS_MODEL).strip().lower()
    bucket = GEMINI_TTS_PRICING_PER_1M.get(key) or GEMINI_TTS_PRICING_PER_1M[DEFAULT_GEMINI_TTS_MODEL]
    return bucket["pre_2027"] if d < date(2027, 1, 1) else bucket["from_2027"]


def _sanitize_prebuilt_voice(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    v_type = str(raw.get("type") or "").strip().lower()
    if v_type != "prebuilt":
        return None
    vid = str(raw.get("id") or "").strip()
    if not vid:
        return None
    return {
        "id": vid,
        "display_name": str(raw.get("display_name") or vid).strip(),
        "language_code": str(raw.get("language_code") or "").strip(),
        "region_code": str(raw.get("region_code") or "").strip(),
        "accent": str(raw.get("accent") or "").strip(),
        "gender": str(raw.get("gender") or "").strip().lower(),
        "pitch": str(raw.get("pitch") or "").strip().lower(),
        "persona": str(raw.get("persona") or "").strip(),
        "context": str(raw.get("context") or "").strip(),
        "description": str(raw.get("description") or "").strip(),
        "type": "prebuilt",
    }


def fetch_gemini_voice_library(
    *,
    api_key: str,
    catalog_path: str | Path = DEFAULT_GEMINI_VOICES_CATALOG,
    base_url: str = GEMINI_API_BASE_URL,
    page_size: int = 1000,
    max_pages: int = 20,
    timeout: int = 60,
) -> list[dict[str, Any]]:
    """Fetch and cache prebuilt Extended Voice Library voices via free GET /v1beta/voices."""
    key = str(api_key or "").strip()
    if not key:
        raise ValueError("GEMINI_API_KEY is required to fetch the Gemini Extended Voice Library.")

    eff_page_size = max(1, min(1000, int(page_size)))
    voices: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    page_token = ""

    for page_idx in range(max_pages):
        params: dict[str, Any] = {"type": "prebuilt", "page_size": eff_page_size}
        if page_token:
            params["page_token"] = page_token
        url = f"{base_url.rstrip('/')}/voices?{urllib.parse.urlencode(params)}"

        def _req_factory(target_url: str = url) -> urllib.request.Request:
            return urllib.request.Request(
                target_url,
                headers={"x-goog-api-key": key},
                method="GET",
            )

        data = _urlopen_json_with_retry(_req_factory, timeout=timeout)
        raw_voices = data.get("voices") if isinstance(data, dict) else None
        if isinstance(raw_voices, list):
            for rv in raw_voices:
                cleaned = _sanitize_prebuilt_voice(rv)
                if cleaned is None or cleaned["id"] in seen_ids:
                    continue
                seen_ids.add(cleaned["id"])
                voices.append(cleaned)

        next_token = str(data.get("next_page_token") or "").strip() if isinstance(data, dict) else ""
        logger.info(
            "[gemini_tts] Fetched voice library page %d (%d prebuilt voice(s) total, next=%s)",
            page_idx + 1,
            len(voices),
            bool(next_token),
        )
        if not next_token:
            break
        page_token = next_token

    voices.sort(key=lambda v: v["id"].lower())
    target = Path(catalog_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "source": "gemini_v1beta_voices_prebuilt",
        "count": len(voices),
        "voices": voices,
    }
    target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return voices


def load_gemini_voice_catalog(
    catalog_path: str | Path = DEFAULT_GEMINI_VOICES_CATALOG,
    *,
    allow_fallback: bool = False,
) -> list[dict[str, Any]]:
    """Load cached prebuilt Extended Voice Library voices from disk."""
    cat_path = Path(catalog_path)
    if cat_path.exists():
        raw = json.loads(cat_path.read_text(encoding="utf-8"))
        raw_list = raw.get("voices") if isinstance(raw, dict) else raw
        if isinstance(raw_list, list):
            voices = [v for v in (_sanitize_prebuilt_voice(item) for item in raw_list) if v is not None]
            if voices:
                return voices
    if allow_fallback:
        return [dict(v) for v in GEMINI_PREBUILT_FALLBACK_VOICES]
    raise FileNotFoundError(
        f"Missing or empty Gemini voice catalog at {cat_path}. "
        "Pass --refresh-gemini-voices with GEMINI_API_KEY set to fetch the free Extended Voice Library."
    )


def _parse_age_int_local(age_val: Any, dna_text: str = "") -> int | None:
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


def _detect_accent_hint_local(combined_hint: str) -> str:
    for canonical, tokens in _ACCENT_HINTS:
        if any(re.search(rf"\b{re.escape(tok)}\b", combined_hint) for tok in tokens):
            return canonical
    return ""


def _build_local_char_meta(world_state: Any | None, dossiers: Any | None = None) -> dict[str, dict[str, Any]]:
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


def _extract_profile_keywords(text: str) -> set[str]:
    return {w for w in _WORD_RE.findall(text.lower()) if w not in _STOP_WORDS}


def _voice_is_english(voice: dict[str, Any]) -> bool:
    lang = str(voice.get("language_code") or "").strip().lower()
    if lang:
        return lang.startswith("en")
    acc = str(voice.get("accent") or "").strip().lower()
    return any(tok in acc for tok in ("american", "british", "english", "australian", "canadian", "irish", "scottish"))


def _voice_matches_accent(voice: dict[str, Any], accent_hint: str) -> bool:
    if not accent_hint:
        return False
    acc = str(voice.get("accent") or "").strip().lower()
    reg = str(voice.get("region_code") or "").strip().upper()
    lang = str(voice.get("language_code") or "").strip().lower()
    if accent_hint == "american":
        return "american" in acc or "united states" in acc or reg == "US" or lang == "en-us"
    if accent_hint == "british":
        return "british" in acc or "english" in acc or "uk" in acc or reg == "GB" or lang == "en-gb"
    return accent_hint in acc or accent_hint in str(voice.get("description") or "").lower()


def assign_gemini_voices(
    cue_sheet: list[dict[str, Any]],
    world_state: Any | None = None,
    *,
    voices_catalog_path: str | Path = DEFAULT_GEMINI_VOICES_CATALOG,
    narrator_voice: str | None = None,
    dossiers: Any | None = None,
    allow_fallback: bool = False,
    char_meta_lookup: dict[str, dict[str, Any]] | None = None,
) -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
    """Deterministically cast unique prebuilt Gemini Extended Voice Library IDs per speaker."""
    catalog = load_gemini_voice_catalog(voices_catalog_path, allow_fallback=allow_fallback)
    by_id_lower = {v["id"].lower(): v for v in catalog}
    by_name_lower = {v["display_name"].lower(): v for v in catalog if v.get("display_name")}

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
    used_ids: set[str] = set()

    def _record(speaker: str, entry: dict[str, Any], source: str) -> None:
        vid = entry["id"]
        casting[speaker] = vid
        details[speaker] = {
            "voice_id": vid,
            "display_name": entry.get("display_name", vid),
            "language_code": entry.get("language_code", ""),
            "region_code": entry.get("region_code", ""),
            "accent": entry.get("accent", ""),
            "gender": entry.get("gender", ""),
            "pitch": entry.get("pitch", ""),
            "persona": entry.get("persona", ""),
            "context": entry.get("context", ""),
            "description": entry.get("description", ""),
            "type": "prebuilt",
            "is_extended_library": vid.lower() not in _CORE_STUDIO_IDS,
            "source": source,
        }
        used_ids.add(vid)

    # 1. Cast NARRATOR first (honoring --narrator-voice override).
    if "NARRATOR" in line_counts:
        nav_ov = (narrator_voice or "").strip()
        if nav_ov:
            matched = by_id_lower.get(nav_ov.lower()) or by_name_lower.get(nav_ov.lower())
            if matched is not None:
                _record("NARRATOR", matched, "override_catalog")
            else:
                casting["NARRATOR"] = nav_ov
                details["NARRATOR"] = {
                    "voice_id": nav_ov,
                    "display_name": nav_ov,
                    "type": "prebuilt",
                    "is_extended_library": nav_ov.lower() not in _CORE_STUDIO_IDS,
                    "source": "override_external",
                }
                used_ids.add(nav_ov)
        else:
            best_nav = catalog[0]
            best_nav_key = (-9999, "")
            for cand in catalog:
                score = 0
                if _voice_is_english(cand):
                    score += 8
                if _voice_matches_accent(cand, "american"):
                    score += 4
                if cand.get("gender") == "male":
                    score += 6
                if cand.get("pitch") == "low":
                    score += 3
                elif cand.get("pitch") == "medium":
                    score += 1
                ctx_low = str(cand.get("context") or "").lower()
                if any(tok in ctx_low for tok in ("content & media", "narration", "audiobook", "story", "documentary")):
                    score += 6
                per_low = str(cand.get("persona") or "").lower()
                if "storyteller" in per_low or "narrator" in per_low:
                    score += 4
                per_desc = f"{per_low} {cand.get('description', '').lower()}"
                hits = sum(
                    1
                    for tok in ("narrator", "storyteller", "authoritative", "calm", "measured", "warm", "deep", "steady", "refined", "dramatic")
                    if tok in per_desc
                )
                score += min(4, hits)
                if cand["id"].lower() not in _CORE_STUDIO_IDS:
                    score += 2
                # Deterministic alphabetical tie-break (inverted via -ord tuple or compare id last)
                cand_key = (score, cand["id"].lower())
                if score > best_nav_key[0] or (score == best_nav_key[0] and (best_nav_key[1] == "" or cand["id"].lower() < best_nav_key[1])):
                    best_nav_key = cand_key
                    best_nav = cand
            _record("NARRATOR", best_nav, "catalog_scored")

    # 2. Gather saved Gemini IDs + metadata from world_state & dossiers.
    meta_lookup = char_meta_lookup if char_meta_lookup is not None else _build_local_char_meta(world_state, dossiers=dossiers)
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
    raw_dossiers = (
        list(dossiers.get("characters") or [])
        if isinstance(dossiers, dict)
        else (list(dossiers) if isinstance(dossiers, list) else [])
    )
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

        saved = saved_voice_by_sp.get(sp) or saved_voice_by_sp.get(resolved) or ""
        if saved and "/" not in saved and "\\" not in saved and not saved.lower().endswith((".mp3", ".wav")):
            matched_saved = by_id_lower.get(saved.lower())
            if matched_saved is not None:
                _record(sp, matched_saved, "world_state_reuse")
                continue

        info = meta_lookup.get(sp) or meta_lookup.get(resolved) or {}
        sex_hint = str(info.get("sex") or "").strip().lower()
        prof_hint = str(info.get("voice_profile") or "").strip().lower()
        dna_hint = str(info.get("nss_dna") or "").strip().lower()
        combined_hint = f"{prof_hint} {dna_hint}".strip()
        age_int = _parse_age_int_local(info.get("age", ""), dna_hint)
        accent_hint = _detect_accent_hint_local(combined_hint)
        keywords = _extract_profile_keywords(combined_hint)

        is_female = (
            sex_hint in {"female", "f", "woman"}
            or any(tok in combined_hint for tok in ("female", "woman", "alto", "soprano", "contralto", "gown", "mrs.", "ms."))
        )
        target_gender = "female" if is_female else "male"

        target_pitch = ""
        if any(tok in prof_hint for tok in ("baritone", "bass", "deep", "gravel", "low", "raspy", "rasp", "contralto")):
            target_pitch = "low"
        elif any(tok in prof_hint for tok in ("soprano", "bright", "high", "light", "youthful", "sharp", "tenor")):
            target_pitch = "high"
        elif age_int is not None:
            if age_int >= 55:
                target_pitch = "low"
            elif age_int <= 28:
                target_pitch = "high"
            else:
                target_pitch = "medium"

        best_entry = catalog[0]
        best_score = -9999
        best_id_lower = ""

        for cand in catalog:
            vid = cand["id"]
            score = 0
            if vid not in used_ids:
                score += 20
            if _voice_is_english(cand):
                score += 8
            cand_gender = str(cand.get("gender") or "").strip().lower()
            if cand_gender == target_gender:
                score += 10
            elif cand_gender in {"male", "female"}:
                score -= 8
            if accent_hint and _voice_matches_accent(cand, accent_hint):
                score += 8
            elif not accent_hint and _voice_matches_accent(cand, "american"):
                score += 8
            if age_int is not None:
                desc_age_m = re.search(r"\b(\d{2})-year-old\b", str(cand.get("description") or "").lower())
                if desc_age_m:
                    age_diff = abs(int(desc_age_m.group(1)) - age_int)
                    if age_diff <= 8:
                        score += 4
                    elif age_diff <= 15:
                        score += 2
            if target_pitch and cand.get("pitch") == target_pitch:
                score += 3
            ctx_low = str(cand.get("context") or "").lower()
            if any(tok in ctx_low for tok in _DRAMATIC_CONTEXT_TOKENS) or "content & media" in ctx_low:
                score += 2
            if keywords:
                haystack = _extract_profile_keywords(
                    f"{cand.get('persona', '')} {cand.get('context', '')} {cand.get('description', '')}"
                )
                overlap = len(keywords & haystack)
                score += min(6, overlap * 2)
            if vid.lower() not in _CORE_STUDIO_IDS:
                score += 2

            cid_low = vid.lower()
            if score > best_score or (score == best_score and (best_id_lower == "" or cid_low < best_id_lower)):
                best_score = score
                best_id_lower = cid_low
                best_entry = cand

        _record(sp, best_entry, "catalog_scored")

    return casting, details


def build_gemini_tts_request(
    text: str,
    *,
    voice_id: str,
    style: str = "",
    model: str = DEFAULT_GEMINI_TTS_MODEL,
) -> dict[str, Any]:
    """Build a single-speaker Gemini v1beta Interactions API TTS request payload."""
    clean_text = re.sub(r"\s+", " ", _INLINE_HIGGS_TAG_RE.sub(" ", str(text or ""))).strip()
    clean_style = str(style or "").strip()
    content_block: dict[str, Any] = {"type": "text", "text": clean_text}
    if clean_style:
        content_block["annotations"] = [{"type": "speech_metadata", "style": clean_style}]

    return {
        "model": (model or DEFAULT_GEMINI_TTS_MODEL).strip(),
        "store": False,
        "input": [{"type": "user_input", "content": [content_block]}],
        "response_format": {"type": "audio"},
        "generation_config": {"speech_config": [{"voice": str(voice_id).strip()}]},
    }


def _wav_duration_seconds(audio_bytes: bytes) -> float:
    try:
        with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            return (frames / rate) if rate > 0 else 0.0
    except Exception:
        return 0.0


def _modality_tokens(entries: Any, target_modality: str) -> int:
    if not isinstance(entries, list):
        return 0
    total = 0
    target = target_modality.lower()
    for item in entries:
        if not isinstance(item, dict):
            continue
        mod = str(item.get("modality") or "").strip().lower()
        if mod == target or target in mod:
            val = item.get("tokens")
            if val is None:
                val = item.get("token_count")
            if isinstance(val, (int, float)):
                total += int(val)
    return total


def extract_gemini_audio_and_cost(
    response_json: dict[str, Any],
    *,
    model: str = DEFAULT_GEMINI_TTS_MODEL,
    input_text: str = "",
    style: str = "",
    today: date | None = None,
) -> tuple[bytes, float, dict[str, Any]]:
    """Decode WAV audio bytes from an Interactions API response and compute USD cost."""
    b64_data = ""
    steps = response_json.get("steps")
    if isinstance(steps, list):
        for step in reversed(steps):
            if not isinstance(step, dict) or step.get("type") != "model_output":
                continue
            for block in reversed(step.get("content") or []):
                if isinstance(block, dict) and block.get("type") == "audio" and block.get("data"):
                    b64_data = str(block["data"])
                    break
            if b64_data:
                break

    if not b64_data and isinstance(response_json.get("outputs"), list):
        for block in reversed(response_json["outputs"]):
            if isinstance(block, dict) and block.get("type") == "audio" and block.get("data"):
                b64_data = str(block["data"])
                break

    if not b64_data and isinstance(response_json.get("output_audio"), dict):
        b64_data = str(response_json["output_audio"].get("data") or "")

    if not b64_data:
        raise RuntimeError(f"Gemini TTS response did not contain audio data (keys={sorted(response_json.keys())}).")

    audio_bytes = base64.b64decode(b64_data)
    duration_sec = _wav_duration_seconds(audio_bytes)

    usage = response_json.get("usage") if isinstance(response_json.get("usage"), dict) else {}
    in_text_tokens = _modality_tokens(usage.get("input_tokens_by_modality"), "text")
    if in_text_tokens <= 0:
        in_text_tokens = int(usage.get("total_input_tokens") or 0)
    if in_text_tokens <= 0:
        in_text_tokens = max(1, (len(input_text) + len(style)) // 4)

    out_audio_tokens = _modality_tokens(usage.get("output_tokens_by_modality"), "audio")
    if out_audio_tokens <= 0:
        out_audio_tokens = int(usage.get("total_output_tokens") or 0)
    if out_audio_tokens <= 0 and duration_sec > 0.0:
        out_audio_tokens = int(round(duration_sec * 25.0))

    in_rate, out_rate = _resolve_gemini_tts_rates(model, today=today)
    cost_usd = (in_text_tokens / 1_000_000.0) * in_rate + (out_audio_tokens / 1_000_000.0) * out_rate
    summary = {
        "input_text_tokens": in_text_tokens,
        "output_audio_tokens": out_audio_tokens,
        "duration_sec": round(duration_sec, 3),
        "cost_usd": round(cost_usd, 6),
    }
    return audio_bytes, round(cost_usd, 6), summary


def synthesize_line_gemini_tts(
    *,
    api_key: str,
    text: str,
    voice_id: str,
    style: str = "",
    model: str = DEFAULT_GEMINI_TTS_MODEL,
    base_url: str = GEMINI_API_BASE_URL,
    timeout: int = 120,
) -> tuple[bytes, float, dict[str, Any]]:
    """Synthesize a single cue via Gemini v1beta Interactions API and return (wav_bytes, cost_usd, usage)."""
    key = str(api_key or "").strip()
    if not key:
        raise ValueError("GEMINI_API_KEY is required for --engine gemini TTS synthesis.")
    payload = build_gemini_tts_request(text, voice_id=voice_id, style=style, model=model)
    body_bytes = json.dumps(payload).encode("utf-8")
    url = f"{base_url.rstrip('/')}/interactions"

    def _req_factory() -> urllib.request.Request:
        return urllib.request.Request(
            url,
            data=body_bytes,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": key,
            },
            method="POST",
        )

    resp_json = _urlopen_json_with_retry(_req_factory, timeout=timeout)
    return extract_gemini_audio_and_cost(
        resp_json,
        model=model,
        input_text=payload["input"][0]["content"][0]["text"],
        style=style,
    )
