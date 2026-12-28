"""Canonical Higgs v3 inline audio control tags: sanitization, heuristics & LLM annotation."""

from __future__ import annotations

import json
import logging
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from ..runtime.router import ModelTier, PromptPacket

logger = logging.getLogger("feature_writer.audio_controls")

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_AUDIO_CONTROL_TAGS_PATH = REPO_ROOT / "references" / "audio_control_tags.json"

_INLINE_TAG_RE = re.compile(r"<\|([^|>]*)\|>")
_WORD_TOKEN_RE = re.compile(r"[A-Za-z0-9']+")
_TAG_PARSE_RE = re.compile(r"^([a-z_]+)\s*:\s*([a-z0-9_]+)$", re.IGNORECASE)


@lru_cache(maxsize=4)
def _load_catalog_cached(resolved_path: str) -> dict[str, Any]:
    data = json.loads(Path(resolved_path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Invalid audio control tag catalog at {resolved_path}")
    return data


def load_audio_control_tags(catalog_path: str | Path | None = None) -> dict[str, Any]:
    """Load the shared canonical spoken-audio control tag catalog (cached)."""
    target = Path(catalog_path) if catalog_path is not None else DEFAULT_AUDIO_CONTROL_TAGS_PATH
    return _load_catalog_cached(str(target.resolve()))


def _norm_tok(raw: Any) -> str:
    return re.sub(r"[\s-]+", "_", str(raw or "").strip().lower())


def _resolve_category_value(
    raw: Any,
    allowlist: dict[str, Any],
    synonyms: dict[str, str],
) -> str | None:
    tok = _norm_tok(raw)
    if not tok:
        return None
    if tok in allowlist:
        return tok
    mapped = synonyms.get(tok)
    if mapped and mapped in allowlist:
        return mapped
    return None


def strip_audio_control_tags(text: str) -> str:
    """Strip all Higgs v3 `<|...|>` inline control tags from text."""
    if not text:
        return ""
    cleaned = _INLINE_TAG_RE.sub(" ", text)
    return re.sub(r"\s+", " ", cleaned).strip()


def _dialogue_words(text: str) -> list[str]:
    return [w.lower() for w in _WORD_TOKEN_RE.findall(text)]


def normalize_audio_controls(
    raw: dict[str, Any] | None,
    *,
    catalog_path: str | Path | None = None,
) -> dict[str, Any]:
    """Normalize structured `{emotion, style, prosody, sfx}` against the canonical allowlist."""
    if not isinstance(raw, dict):
        return {}
    cat = load_audio_control_tags(catalog_path)
    emotions_allow = cat.get("emotions") or {}
    styles_allow = cat.get("styles") or {}
    prosody_allow = cat.get("prosody") or {}
    sfx_allow = cat.get("sfx") or {}
    syns = cat.get("synonyms") or {}

    out: dict[str, Any] = {}

    em = _resolve_category_value(raw.get("emotion"), emotions_allow, syns.get("emotions") or {})
    if em:
        out["emotion"] = em

    st = _resolve_category_value(raw.get("style"), styles_allow, syns.get("styles") or {})
    if st:
        out["style"] = st

    raw_prosody = raw.get("prosody")
    if isinstance(raw_prosody, str):
        raw_prosody = [raw_prosody]
    if isinstance(raw_prosody, list):
        prosody_list: list[str] = []
        for item in raw_prosody:
            p = _resolve_category_value(item, prosody_allow, syns.get("prosody") or {})
            if p and p not in prosody_list:
                prosody_list.append(p)
        if prosody_list:
            out["prosody"] = prosody_list

    raw_sfx = raw.get("sfx")
    if isinstance(raw_sfx, str):
        raw_sfx = [{"type": raw_sfx}]
    elif isinstance(raw_sfx, dict):
        raw_sfx = [raw_sfx]
    if isinstance(raw_sfx, list):
        sfx_list: list[dict[str, str]] = []
        for item in raw_sfx:
            if isinstance(item, str):
                s_name = _resolve_category_value(item, sfx_allow, syns.get("sfx") or {})
                if s_name:
                    spec = sfx_allow[s_name]
                    sfx_list.append(
                        {"type": s_name, "cue_text": str(spec["default_cue_text"]), "position": "start"}
                    )
            elif isinstance(item, dict):
                s_name = _resolve_category_value(
                    item.get("type") or item.get("name"),
                    sfx_allow,
                    syns.get("sfx") or {},
                )
                if not s_name:
                    continue
                spec = sfx_allow[s_name]
                allowed_cues = [str(c) for c in (spec.get("allowed_cue_texts") or [])]
                cue_in = str(item.get("cue_text") or "").strip()
                cue_final = (
                    cue_in
                    if cue_in and cue_in.lower() in {c.lower() for c in allowed_cues}
                    else str(spec["default_cue_text"])
                )
                pos = str(item.get("position") or "start").strip().lower()
                if pos not in {"start", "end"}:
                    pos = "start"
                sfx_list.append({"type": s_name, "cue_text": cue_final, "position": pos})
        if sfx_list:
            out["sfx"] = sfx_list

    return out


def apply_structured_controls_to_text(
    original_text: str,
    controls: dict[str, Any] | None,
    *,
    catalog_path: str | Path | None = None,
) -> str:
    """Deterministically apply validated inline Higgs v3 tags onto untouched dialogue text."""
    clean_text = strip_audio_control_tags(original_text)
    if not clean_text:
        return ""
    norm = normalize_audio_controls(controls, catalog_path=catalog_path)
    if not norm:
        return clean_text

    cat = load_audio_control_tags(catalog_path)
    emotions_allow = cat.get("emotions") or {}
    prosody_allow = cat.get("prosody") or {}
    min_words = int((cat.get("syntax") or {}).get("shift_strong_emotion_after_first_word_min_words") or 3)

    start_prefix_tags: list[str] = []
    pause_prefix_tags: list[str] = []

    if norm.get("style"):
        start_prefix_tags.append(f"<|style:{norm['style']}|>")
    for p in norm.get("prosody") or []:
        tag = f"<|prosody:{p}|>"
        if (prosody_allow.get(p) or {}).get("is_pause"):
            pause_prefix_tags.append(tag)
        elif tag not in start_prefix_tags:
            start_prefix_tags.append(tag)

    start_sfx: list[str] = []
    end_sfx: list[str] = []
    for s in norm.get("sfx") or []:
        chunk = f"<|sfx:{s['type']}|>{s['cue_text']}"
        if s.get("position") == "end":
            end_sfx.append(chunk)
        else:
            start_sfx.append(chunk)

    words = clean_text.split()
    body = clean_text
    emotion = norm.get("emotion")
    if emotion:
        em_tag = f"<|emotion:{emotion}|>"
        strong_risk = bool((emotions_allow.get(emotion) or {}).get("strong_drift_risk"))
        if strong_risk and len(words) >= min_words:
            # Higgs v3 guardrail: establish cloned speaker with word 1 before strong emotion tags.
            body = f"{words[0]} {em_tag}{' '.join(words[1:])}"
        else:
            body = f"{em_tag}{body}"

    if start_prefix_tags:
        body = f"{''.join(start_prefix_tags)}{body}"
    if pause_prefix_tags:
        pause_str = " ".join(pause_prefix_tags)
        break_m = re.search(r"(?<=[.!?;\u2014])\s+", body)
        if break_m:
            body = f"{body[:break_m.start()]} {pause_str} {body[break_m.end():]}"
        else:
            body = f"{pause_str} {body}"
    if start_sfx:
        body = f"{' '.join(start_sfx)} {body}"
    if end_sfx:
        body = f"{body} {' '.join(end_sfx)}"

    return re.sub(r"\s+", " ", body).strip()


def format_gemini_tts_turn(
    original_text: str,
    controls: dict[str, Any] | None = None,
    *,
    speaker: str = "",
    segment_type: str = "dialogue",
    catalog_path: str | Path | None = None,
) -> tuple[str, str]:
    """Convert structured audio_controls into clean Gemini TTS `(text, speech_metadata.style)`."""
    clean_text = strip_audio_control_tags(original_text)
    if not clean_text:
        return "", ""
    if (
        str(speaker or "").strip().upper() == "NARRATOR"
        or str(segment_type or "dialogue").strip().lower() in {"heading", "action", "parenthetical"}
    ):
        return clean_text, ""

    norm = normalize_audio_controls(controls, catalog_path=catalog_path)
    if not norm:
        return clean_text, ""

    cat = load_audio_control_tags(catalog_path)
    emotions_allow = cat.get("emotions") or {}
    styles_allow = cat.get("styles") or {}
    prosody_allow = cat.get("prosody") or {}
    sfx_allow = cat.get("sfx") or {}

    style_parts: list[str] = []

    def _add_style(val: Any) -> None:
        s = str(val or "").strip()
        if s and s not in style_parts and len(style_parts) < 2:
            style_parts.append(s)

    if norm.get("style"):
        _add_style((styles_allow.get(norm["style"]) or {}).get("gemini_style"))
    if norm.get("emotion"):
        _add_style((emotions_allow.get(norm["emotion"]) or {}).get("gemini_style"))

    word_count = len(_dialogue_words(clean_text))
    pause_tags: list[str] = []
    for p in norm.get("prosody") or []:
        spec = prosody_allow.get(p) or {}
        if spec.get("is_pause"):
            if p == "pause" and word_count <= 6:
                continue
            g_tag = str(spec.get("gemini_tag") or "").strip()
            if g_tag and g_tag not in pause_tags:
                pause_tags.append(g_tag)
        else:
            _add_style(spec.get("gemini_style"))

    start_sfx: list[str] = []
    end_sfx: list[str] = []
    for s in norm.get("sfx") or []:
        spec = sfx_allow.get(s.get("type")) or {}
        g_tag = spec.get("gemini_tag")
        if not g_tag:
            continue
        tag_str = str(g_tag).strip()
        if not tag_str:
            continue
        if s.get("position") == "end":
            end_sfx.append(tag_str)
        else:
            start_sfx.append(tag_str)

    body = clean_text
    if pause_tags:
        pause_str = " ".join(pause_tags)
        break_m = re.search(r"(?<=[.!?;\u2014])\s+", body)
        if break_m:
            body = f"{body[:break_m.start()]} {pause_str} {body[break_m.end():]}"
        else:
            body = f"{pause_str} {body}"
    if start_sfx:
        body = f"{' '.join(start_sfx)} {body}"
    if end_sfx:
        body = f"{body} {' '.join(end_sfx)}"

    return re.sub(r"\s+", " ", body).strip(), ", ".join(style_parts)


def _words_match_ignoring_tags_and_sfx_cues(
    original_text: str,
    tagged_text: str,
    sfx_allow: dict[str, Any],
) -> bool:
    """Verify stripping `<|...|>` tags and paired SFX cue words leaves original words intact."""
    orig_words = _dialogue_words(strip_audio_control_tags(original_text))
    # Build stream removing paired SFX cue token immediately after `<|sfx:name|>`
    tokens: list[str] = []
    pos = 0
    for m in _INLINE_TAG_RE.finditer(tagged_text):
        seg = tagged_text[pos : m.start()]
        tokens.append(seg)
        pos = m.end()
        inner = m.group(1).strip()
        pm = _TAG_PARSE_RE.match(inner)
        if pm and pm.group(1).lower() == "sfx":
            s_name = pm.group(2).lower()
            allowed = {c.lower() for c in ((sfx_allow.get(s_name) or {}).get("allowed_cue_texts") or [])}
            if allowed:
                rest = tagged_text[pos:]
                cue_m = re.match(r"^\s*([A-Za-z]+)([.,!?;:]*)", rest)
                if cue_m and cue_m.group(1).lower() in allowed:
                    pos += cue_m.end()
    tokens.append(tagged_text[pos:])
    cand_words = _dialogue_words(" ".join(tokens))
    return orig_words == cand_words


def _normalize_inline_candidate(
    candidate: str,
    cat: dict[str, Any],
) -> str:
    """Validate/rewrite `<|...|>` tags, enforce no-space rule, pair SFX cues, and shift strong emotions."""
    emotions_allow = cat.get("emotions") or {}
    styles_allow = cat.get("styles") or {}
    prosody_allow = cat.get("prosody") or {}
    sfx_allow = cat.get("sfx") or {}
    syns = cat.get("synonyms") or {}
    min_words = int((cat.get("syntax") or {}).get("shift_strong_emotion_after_first_word_min_words") or 3)

    allow_map: dict[str, tuple[dict[str, Any], dict[str, str]]] = {
        "emotion": (emotions_allow, syns.get("emotions") or {}),
        "style": (styles_allow, syns.get("styles") or {}),
        "prosody": (prosody_allow, syns.get("prosody") or {}),
        "sfx": (sfx_allow, syns.get("sfx") or {}),
    }

    parts: list[str] = []
    pos = 0
    for m in _INLINE_TAG_RE.finditer(candidate):
        before = candidate[pos : m.start()]
        if before:
            parts.append(before)
        pos = m.end()
        inner = m.group(1).strip()
        pm = _TAG_PARSE_RE.match(inner)
        if not pm:
            continue
        raw_cat, raw_val = pm.group(1).lower(), pm.group(2).lower()
        if raw_cat not in allow_map:
            continue
        allow, syn_map = allow_map[raw_cat]
        norm_val = _resolve_category_value(raw_val, allow, syn_map)
        if not norm_val:
            continue
        tag_str = f"<|{raw_cat}:{norm_val}|>"

        if raw_cat == "sfx":
            spec = sfx_allow[norm_val]
            allowed_lower = {str(c).lower() for c in (spec.get("allowed_cue_texts") or [])}
            rest = candidate[pos:]
            cue_m = re.match(r"^\s*([A-Za-z]+)", rest)
            if cue_m and cue_m.group(1).lower() in allowed_lower:
                # Attach existing allowed vocalization directly after the tag (no space)
                lead_ws_len = len(rest) - len(rest.lstrip())
                pos += lead_ws_len
                parts.append(tag_str)
            else:
                # Insert default vocalization immediately after tag
                default_cue = str(spec["default_cue_text"])
                spacer = " " if (rest and not rest[0].isspace()) else ""
                parts.append(f"{tag_str}{default_cue}{spacer}")
        else:
            parts.append(tag_str)

    if pos < len(candidate):
        parts.append(candidate[pos:])

    out = "".join(parts)
    out = re.sub(r"\s+", " ", out).strip()

    # Enforce no whitespace between non-pause tag and following word/tag
    def _tighten_after_tag(m: re.Match[str]) -> str:
        t_cat, t_val = m.group(1).lower(), m.group(2).lower()
        if t_cat == "prosody" and (prosody_allow.get(t_val) or {}).get("is_pause"):
            return m.group(0)
        return f"<|{t_cat}:{t_val}|>"

    out = re.sub(r"<\|([a-z_]+):([a-z0-9_]+)\|>\s+(?=\S)", _tighten_after_tag, out)

    # Strong-emotion speaker-drift guard: if a strong-drift `<|emotion:X|>` sits before word 1
    # on a line with >= min_words spoken words, shift it directly before word 2.
    stripped_words = _dialogue_words(strip_audio_control_tags(out))
    if len(stripped_words) >= min_words:
        # Match optional non-emotion leading tags + strong emotion tag + word1 + ws + rest
        lead_em_m = re.match(
            r"^((?:<\|(?:style|prosody):[a-z0-9_]+\|>\s*)*)<\|emotion:([a-z0-9_]+)\|>(.+)$",
            out,
        )
        if lead_em_m:
            leading_other = lead_em_m.group(1)
            em_name = lead_em_m.group(2).lower()
            remainder = lead_em_m.group(3).lstrip()
            if (emotions_allow.get(em_name) or {}).get("strong_drift_risk"):
                split_m = re.match(r"^(\S+)\s+(.+)$", remainder)
                if split_m:
                    first_word, rest_text = split_m.group(1), split_m.group(2)
                    # Strip trailing space on non-pause prefix tags before first_word
                    lead_tight = re.sub(r"<\|([a-z_]+):([a-z0-9_]+)\|>\s+$", _tighten_after_tag, leading_other)
                    out = f"{lead_tight}{first_word} <|emotion:{em_name}|>{rest_text}"

    return re.sub(r"\s+", " ", out).strip()


def sanitize_higgs_tagged_text(
    original_text: str,
    candidate_tagged_text: str | None = None,
    structured_controls: dict[str, Any] | None = None,
    *,
    catalog_path: str | Path | None = None,
) -> str:
    """Validate and sanitize a Higgs v3 inline-tagged string while preserving dialogue words 100%."""
    cat = load_audio_control_tags(catalog_path)
    norm_controls = normalize_audio_controls(structured_controls, catalog_path=catalog_path)
    clean_orig = strip_audio_control_tags(original_text)
    if not clean_orig:
        return ""

    if candidate_tagged_text and candidate_tagged_text.strip():
        normalized = _normalize_inline_candidate(candidate_tagged_text.strip(), cat)
        if _words_match_ignoring_tags_and_sfx_cues(clean_orig, normalized, cat.get("sfx") or {}) and (
            "<|" in normalized or not norm_controls
        ):
            return normalized
        logger.debug(
            "[audio_controls] Discarding drifted or untagged candidate (%r vs %r); falling back to structured tags.",
            normalized,
            clean_orig,
        )

    return apply_structured_controls_to_text(clean_orig, norm_controls, catalog_path=catalog_path)


def heuristic_delivery_controls(
    cue: dict[str, Any],
    char_meta: dict[str, Any] | None = None,
    *,
    catalog_path: str | Path | None = None,
) -> tuple[dict[str, Any], str]:
    """Deterministically map parentheticals, punctuation, and voice traits into Higgs v3 tags ($0)."""
    base_text = str(cue.get("normalized_text") or cue.get("text") or "").strip()
    seg_type = str(cue.get("segment_type") or "dialogue").lower()
    speaker = str(cue.get("speaker") or "").strip().upper()
    paren = str(cue.get("parenthetical") or "").strip().lower()
    prof = str((char_meta or {}).get("voice_profile") or "").strip().lower()

    # Keep narrator cues restrained so action lines never overshadow actor performance.
    if speaker == "NARRATOR" or seg_type in {"heading", "action", "parenthetical"}:
        return {}, strip_audio_control_tags(base_text)

    controls: dict[str, Any] = {}
    prosody: list[str] = []
    sfx: list[dict[str, str]] = []

    if paren:
        if any(k in paren for k in ("whisper", "quiet", "hushed", "under breath", "softly", "murmur")):
            controls["style"] = "whispering"
        elif any(k in paren for k in ("shout", "yell", "scream", "barks", "roars")):
            controls["style"] = "shouting"
        elif "sing" in paren:
            controls["style"] = "singing"

        for tok, em in (
            ("angry", "anger"), ("furious", "anger"), ("snaps", "anger"),
            ("sad", "sadness"), ("grief", "sadness"), ("broken", "sadness"),
            ("afraid", "fear"), ("scared", "fear"), ("nervous", "fear"), ("tense", "fear"),
            ("amused", "amusement"), ("dry", "amusement"), ("wry", "amusement"), ("smil", "amusement"),
            ("bitter", "bitterness"), ("cynical", "bitterness"), ("cold", "contemplation"),
            ("relieved", "relief"), ("relief", "relief"),
            ("confused", "confusion"), ("puzzled", "confusion"),
            ("surprised", "surprise"), ("shocked", "surprise"), ("startled", "surprise"),
            ("firm", "determination"), ("determined", "determination"), ("flat", "contemplation"),
            ("disgust", "disgust"), ("ashamed", "shame"), ("warm", "affection"),
        ):
            if tok in paren and "emotion" not in controls:
                controls["emotion"] = em

        if any(k in paren for k in ("long pause", "long beat", "long silence")):
            prosody.append("long_pause")
        elif any(k in paren for k in ("beat", "pause", "hesitat")):
            prosody.append("pause")

        if any(k in paren for k in ("slow", "measured", "deliberate", "unhurried")):
            prosody.append("speed_slow")
        elif any(k in paren for k in ("fast", "quick", "rapid", "urgent", "rush")):
            prosody.append("speed_fast")

        if any(k in paren for k in ("deadpan", "flat", "monotone", "clipped")):
            prosody.append("expressive_low")

        for tok, s_name, s_cue in (
            ("laugh", "laughter", "Haha"),
            ("chuckl", "laughter", "Heh"),
            ("scoff", "laughter", "Heh"),
            ("sigh", "sigh", "Ahh"),
            ("exhal", "sigh", "Ahh"),
            ("cough", "cough", "Ahem"),
            ("clear", "cough", "Ahem"),
            ("sob", "crying", "Sob"),
            ("cry", "crying", "Sob"),
            ("sniff", "sniff", "Sff"),
            ("hum", "humming", "Hmm"),
        ):
            if tok in paren:
                sfx.append({"type": s_name, "cue_text": s_cue, "position": "start"})
                break

    # Subtle voice-profile cadence hints when parenthetical did not already set speed/expressiveness
    if prof:
        if "speed_slow" not in prosody and "speed_fast" not in prosody:
            if any(k in prof for k in ("unhurried", "measured", "rationing", "slow", "deliberate")):
                prosody.append("speed_slow")
            elif any(k in prof for k in ("rapid", "brisk", "caffeinated", "urgency", "fast")):
                prosody.append("speed_fast")
        if "pitch_low" not in prosody and "pitch_high" not in prosody:
            if any(k in prof for k in ("baritone", "gravel", "low", "deep", "raspy", "rasp")):
                prosody.append("pitch_low")
        if "expressive_low" not in prosody and "expressive_high" not in prosody:
            if any(k in prof for k in ("deadpan", "matter-of-fact", "clinical", "scalpel", "monotone")):
                prosody.append("expressive_low")

    # Punctuation cues
    if "emotion" not in controls and base_text.endswith("!"):
        if controls.get("style") == "shouting":
            controls["emotion"] = "anger"
        elif "expressive_low" not in prosody:
            prosody.append("expressive_high")
    if ("..." in base_text or "…" in base_text) and "pause" not in prosody and "long_pause" not in prosody:
        prosody.append("pause")

    if prosody:
        controls["prosody"] = prosody
    if sfx:
        controls["sfx"] = sfx

    norm_controls = normalize_audio_controls(controls, catalog_path=catalog_path)
    tagged = apply_structured_controls_to_text(base_text, norm_controls, catalog_path=catalog_path)
    return norm_controls, tagged


def _build_scene_tagging_prompt(
    scene_cues: list[dict[str, Any]],
    speaker_meta: dict[str, dict[str, Any]],
    cat: dict[str, Any],
) -> tuple[str, str]:
    emotions_list = sorted((cat.get("emotions") or {}).keys())
    strong_emotions = sorted(k for k, v in (cat.get("emotions") or {}).items() if v.get("strong_drift_risk"))
    styles_list = sorted((cat.get("styles") or {}).keys())
    prosody_list = sorted((cat.get("prosody") or {}).keys())
    sfx_map = {k: v.get("default_cue_text") for k, v in sorted((cat.get("sfx") or {}).items())}

    stable_prefix = (
        "You are a voice director annotating screenplay dialogue for Higgs Audio v3 TTS inline control tags.\n"
        "Return ONLY valid JSON: {\"lines\": [{\"line_id\": \"L0001\", \"audio_controls\": {\"emotion\": ..., \"style\": ..., \"prosody\": [...], \"sfx\": [{\"type\": ..., \"cue_text\": ..., \"position\": \"start\"|\"end\"}]}, \"tagged_text\": \"...\"}]}\n"
        f"ALLOWED emotions: {emotions_list}\n"
        f"STRONG DRIFT-RISK emotions (must appear AFTER word 1 on lines with >=3 words, NO space after tag): {strong_emotions}\n"
        f"ALLOWED styles: {styles_list}\n"
        f"ALLOWED prosody: {prosody_list}\n"
        f"ALLOWED sfx (must be paired with written sound text right after tag): {json.dumps(sfx_map)}\n"
        "STRICT RULES:\n"
        "1. Preserve every single spoken dialogue word verbatim — NEVER add, drop, or rephrase spoken words (except paired SFX cue tokens immediately following <|sfx:...|>)!\n"
        "2. Attach every non-pause tag directly to the next word with NO space (e.g. <|style:whispering|>Keep your voice down. or This <|emotion:sadness|>is over.).\n"
        "3. Use restraint — give each dialogue line believable, specific acting direction driven by subtext, action context, parenthetical, and voice_profile (not melodrama on every line).\n"
        "4. Annotate ONLY the listed dialogue line_ids (skip NARRATOR / action lines)."
    )

    profile_lines = [
        f"- {sp}: {str(info.get('voice_profile') or '').strip() or 'unspecified'}"
        for sp, info in sorted(speaker_meta.items())
    ]
    scene_lines: list[str] = []
    dialogue_ids: list[str] = []
    for c in scene_cues:
        seg = str(c.get("segment_type") or "dialogue")
        sp = str(c.get("speaker") or "")
        txt = str(c.get("normalized_text") or c.get("text") or "")
        paren = f" ({c['parenthetical']})" if c.get("parenthetical") else ""
        if seg == "dialogue" and sp.upper() != "NARRATOR":
            dialogue_ids.append(str(c["line_id"]))
            scene_lines.append(f"[{c['line_id']}] {sp}{paren}: {txt}")
        else:
            scene_lines.append(f"({seg}) {txt}")

    dynamic_suffix = (
        "SPEAKER VOICE PROFILES:\n"
        + ("\n".join(profile_lines) if profile_lines else "- none")
        + "\n\nSCENE TRANSCRIPT:\n"
        + "\n".join(scene_lines)
        + f"\n\nReturn JSON entries for these exact dialogue line_ids: {dialogue_ids}"
    )
    return stable_prefix, dynamic_suffix


def annotate_cue_sheet_delivery(
    cue_sheet: list[dict[str, Any]],
    *,
    router: Any | None = None,
    world_state: Any | None = None,
    dossiers: Any | None = None,
    mode: str = "llm",
    text_normalizer: Any | None = None,
    char_meta_lookup: dict[str, dict[str, Any]] | None = None,
    catalog_path: str | Path | None = None,
) -> tuple[list[dict[str, Any]], float]:
    """Annotate cue_sheet entries with `audio_controls` and validated Higgs v3 `tagged_text`."""
    cat = load_audio_control_tags(catalog_path)
    eff_mode = (mode or "none").strip().lower()
    if eff_mode == "llm" and router is None:
        logger.warning("[audio_controls] mode='llm' requested without a router; falling back to 'heuristic'.")
        eff_mode = "heuristic"

    # Build shallow copy with normalized_text populated
    out_cues: list[dict[str, Any]] = []
    for raw_c in cue_sheet:
        c = dict(raw_c)
        orig_txt = str(c.get("text") or "")
        norm_txt = text_normalizer(orig_txt) if callable(text_normalizer) else orig_txt
        c["normalized_text"] = strip_audio_control_tags(norm_txt)
        out_cues.append(c)

    def _attach_gemini_fields(cues: list[dict[str, Any]]) -> None:
        for c in cues:
            g_text, g_style = format_gemini_tts_turn(
                c.get("normalized_text") or str(c.get("text") or ""),
                c.get("audio_controls"),
                speaker=str(c.get("speaker") or ""),
                segment_type=str(c.get("segment_type") or "dialogue"),
                catalog_path=catalog_path,
            )
            c["gemini_text"] = g_text
            c["gemini_style"] = g_style

    if eff_mode == "none":
        for c in out_cues:
            existing_ctrl = normalize_audio_controls(c.get("audio_controls"), catalog_path=catalog_path)
            c["audio_controls"] = existing_ctrl
            if c.get("tagged_text"):
                c["tagged_text"] = sanitize_higgs_tagged_text(
                    c["normalized_text"],
                    str(c["tagged_text"]),
                    existing_ctrl,
                    catalog_path=catalog_path,
                )
            else:
                c["tagged_text"] = c["normalized_text"]
        _attach_gemini_fields(out_cues)
        return out_cues, 0.0

    # Resolve speaker metadata helper
    entities = getattr(world_state, "entities", None) if world_state is not None else None
    meta_map = char_meta_lookup or {}

    def _meta_for(speaker: str) -> dict[str, Any]:
        sp_u = speaker.strip().upper()
        resolved = ""
        if entities is not None and hasattr(entities, "resolve_alias"):
            resolved = str(entities.resolve_alias(speaker) or "").strip().upper()
        return meta_map.get(sp_u) or meta_map.get(resolved) or {}

    # Seed every cue with heuristic fallback first (keeps narrator cues restrained)
    for c in out_cues:
        sp = str(c.get("speaker") or "")
        ctrl, tagged = heuristic_delivery_controls(c, _meta_for(sp), catalog_path=catalog_path)
        c["audio_controls"] = ctrl
        c["tagged_text"] = tagged

    if eff_mode != "llm":
        _attach_gemini_fields(out_cues)
        return out_cues, 0.0

    # Group cues by scene_id and run 1 structured JSON call per scene containing dialogue
    total_cost = 0.0
    scenes_order: list[str] = []
    by_scene: dict[str, list[dict[str, Any]]] = {}
    for c in out_cues:
        sid = str(c.get("scene_id") or "S001")
        if sid not in by_scene:
            scenes_order.append(sid)
            by_scene[sid] = []
        by_scene[sid].append(c)

    for sid in scenes_order:
        sc_cues = by_scene[sid]
        dialogue_cues = [
            c for c in sc_cues
            if str(c.get("segment_type") or "dialogue").lower() == "dialogue"
            and str(c.get("speaker") or "").strip().upper() != "NARRATOR"
        ]
        if not dialogue_cues:
            continue

        speaker_meta = {
            str(c.get("speaker") or "").strip().upper(): _meta_for(str(c.get("speaker") or ""))
            for c in dialogue_cues
        }
        stable_prefix, dynamic_suffix = _build_scene_tagging_prompt(sc_cues, speaker_meta, cat)
        try:
            resp = router.call(
                PromptPacket(
                    stable_prefix=stable_prefix,
                    dynamic_suffix=dynamic_suffix,
                    purpose="table_read_audio_tags",
                    tier=ModelTier.FAST.value,
                    response_json=True,
                    temperature=0.3,
                    max_output_tokens=4096,
                    thinking_budget=0,
                )
            )
            total_cost += float(getattr(resp, "estimated_cost_usd", 0.0) or 0.0)
            parsed = getattr(resp, "raw_json", None)
            if not isinstance(parsed, dict) and getattr(resp, "text", ""):
                txt = str(resp.text).strip()
                if txt.startswith("{"):
                    parsed = json.loads(txt)
            lines_list = parsed.get("lines") if isinstance(parsed, dict) else None
            if not isinstance(lines_list, list):
                logger.warning("[audio_controls] Scene %s returned non-list JSON; keeping heuristics.", sid)
                continue
            by_id = {str(c.get("line_id")): c for c in dialogue_cues}
            for item in lines_list:
                if not isinstance(item, dict):
                    continue
                lid = str(item.get("line_id") or "").strip()
                target = by_id.get(lid)
                if target is None:
                    continue
                norm_ctrl = normalize_audio_controls(item.get("audio_controls"), catalog_path=catalog_path)
                cand_tagged = item.get("tagged_text")
                # Only apply if LLM supplied controls or valid tagged text; otherwise keep heuristic
                if not norm_ctrl and not (isinstance(cand_tagged, str) and "<|" in cand_tagged):
                    continue
                sanitized = sanitize_higgs_tagged_text(
                    target["normalized_text"],
                    str(cand_tagged) if isinstance(cand_tagged, str) else None,
                    norm_ctrl,
                    catalog_path=catalog_path,
                )
                target["audio_controls"] = norm_ctrl
                target["tagged_text"] = sanitized
        except Exception as exc:
            logger.warning("[audio_controls] LLM tagging failed for scene %s (%s); keeping heuristics.", sid, exc)

    _attach_gemini_fields(out_cues)
    return out_cues, round(total_cost, 6)
