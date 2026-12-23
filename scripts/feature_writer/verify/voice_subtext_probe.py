"""Blind Speaker-Verification Probe, Pragmatic Subtext & StoryScope Structural-Tell Checks."""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field
from typing import Any

from ..engine.writer_agent import detect_somatic_cliches, find_repeated_dialogue_phrases
from ..fountain.ast_types import ActionBlock, DialogueBlock, FountainDocument
from ..runtime.router import ModelRouter, ModelTier, PromptPacket
from .table_read import run_table_read_lint

_THEME_LECTURE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bthe\s+truth\s+is\s+that\b", re.IGNORECASE),
    re.compile(r"\bwhat\s+really\s+matters\s+is\b", re.IGNORECASE),
    re.compile(r"\bthe\s+lesson\s+here\s+is\b", re.IGNORECASE),
    re.compile(r"\bthis\s+is\s+really\s+about\b", re.IGNORECASE),
    re.compile(r"\bi['’]?ve\s+finally\s+learned\s+that\b", re.IGNORECASE),
    re.compile(r"\bhumanity\s+always\b", re.IGNORECASE),
)

_CONTRACTION_RE = re.compile(r"\b[a-z]+['’][a-z]+\b", re.IGNORECASE)
_SPECIFIC_REF_RE = re.compile(r"\b\d+(?:\.\d+)?\b|\b[A-Z][a-z]{2,}\b")
_WORD_RE = re.compile(r"[a-z0-9']+")

_REMOTE_EXT_RE = re.compile(
    r"\b(?:V\.?O\.?|O\.?S\.?|PHONE|ON\s+PHONE|FILTERED|INTERCOM|RADIO|COMMS)\b",
    re.IGNORECASE,
)
_REMOTE_CONTEXT_RE = re.compile(
    r"\b(?:phone|cell\s*phone|smartphone|telephone|call(?:s|ing|ed)?|intercom|radio|speakerphone|"
    r"earpiece|headset|voice\s*memo|recorder|voicemail|mic|microphone)\b",
    re.IGNORECASE,
)
_ON_THE_NOSE_OPENER_RE = re.compile(
    r"(?:^|[.!?]\s+)(?:restated\s+plainly|state\s+for\s+the\s+record|to\s+be\s+clear|"
    r"here['’]?s\s+the\s+thing|let\s+me\s+be\s+clear|you\s+are\s+telling\s+me|"
    r"i\s+am\s+(?:testing\s+whether|preserving\s+your|building\s+your|confirming\s+that))\b",
    re.IGNORECASE,
)
_STAGE_DIR_DIALOGUE_RE = re.compile(
    r"^\s*(?:he|she|they)\s+(?:fingers?|glances?|stares?|steps?|turns?|pauses?|hesitates?|"
    r"reaches?|pulls?|sets?|picks?|looks?|watches?|nods?|shakes?|frowns?|sighs?|exhales?|"
    r"leans?|taps?|checks?|slides?|walks?|stands?|sits?)\b",
    re.IGNORECASE,
)
_FIRST_SECOND_PERSON_RE = re.compile(
    r"\b(?:i|i'm|i've|i'd|i'll|my|me|we|we're|our|you|you're|you've|your)\b",
    re.IGNORECASE,
)
_DIRECT_QA_ANSWER_RE = re.compile(
    r"^\s*(?:yes|no|because|it\s+is|i\s+am|we\s+are|they\s+are|that\s+is|it's|i'm|that's)\b",
    re.IGNORECASE,
)
_STOPWORDS = frozenset(
    {
        "about", "after", "again", "against", "between", "could", "doing", "every", "first",
        "going", "have", "here", "just", "know", "like", "more", "never", "other", "really",
        "right", "should", "still", "thank", "that", "their", "there", "these", "thing",
        "think", "those", "through", "under", "until", "what", "when", "where", "which",
        "while", "with", "would", "your",
    }
)

_EMBED_DIM = 48
_STYLO_DIM = 8


def _redact_names(text: str, names: list[str]) -> str:
    cleaned = text
    for name in sorted(names, key=lambda s: -len(s)):
        if name.strip():
            cleaned = re.sub(rf"\b{re.escape(name.strip())}\b", "[PERSON]", cleaned, flags=re.IGNORECASE)
    return cleaned


def _featurize_utterance(text: str) -> list[float]:
    words = _WORD_RE.findall(text.lower())
    n_words = max(1, len(words))
    n_chars = max(1, len(text))
    sentences = max(1, len([s for s in re.split(r"[.!?]+", text) if s.strip()]))

    stylo = [
        min(2.0, n_words / sentences / 12.0),
        min(2.0, sum(len(w) for w in words) / n_words / 6.0),
        text.count("?") / sentences,
        text.count("!") / sentences,
        len(_CONTRACTION_RE.findall(text)) / n_words * 3.0,
        text.count("...") / sentences,
        sum(1 for w in re.findall(r"\b[A-Z]{2,}\b", text)) / n_words * 2.0,
        sum(1 for ch in text if ch in ",;:-") / n_chars * 5.0,
    ]

    bow = [0.0] * _EMBED_DIM
    for w in words:
        idx = int(hashlib.md5(w.encode("utf-8")).hexdigest(), 16) % _EMBED_DIM
        bow[idx] += 1.0
        for i in range(max(0, len(w) - 2)):
            tri = w[i : i + 3]
            t_idx = int(hashlib.md5(tri.encode("utf-8")).hexdigest(), 16) % _EMBED_DIM
            bow[t_idx] += 0.5
    bow_norm = math.sqrt(sum(v * v for v in bow)) or 1.0
    bow = [v / bow_norm for v in bow]

    vec = stylo + bow
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


@dataclass
class SpeakerVerificationResult:
    passed: bool
    voice_differentiability: float
    speakers_evaluated: list[str]
    confusion_matrix: dict[str, dict[str, int]] = field(default_factory=dict)
    confused_pairs: list[dict[str, Any]] = field(default_factory=list)
    issues: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "voice_differentiability": round(self.voice_differentiability, 4),
            "speakers_evaluated": list(self.speakers_evaluated),
            "confusion_matrix": dict(self.confusion_matrix),
            "confused_pairs": list(self.confused_pairs),
            "issues": list(self.issues),
        }


@dataclass
class VoiceSubtextReport:
    passed: bool
    speaker_verification: SpeakerVerificationResult
    total_words: int
    somatic_cliche_count: int
    somatic_density_per_1k: float
    theme_lecture_hits: list[str] = field(default_factory=list)
    real_world_specificity_count: int = 0
    implicature_gap_score: float | None = None
    exreflect_audit: dict[str, Any] | None = None
    dialogue_craft_issues: list[dict[str, Any]] = field(default_factory=list)
    issues: list[dict[str, Any]] = field(default_factory=list)
    table_read: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        out = {
            "passed": self.passed,
            "speaker_verification": self.speaker_verification.to_dict(),
            "total_words": self.total_words,
            "somatic_cliche_count": self.somatic_cliche_count,
            "somatic_density_per_1k": round(self.somatic_density_per_1k, 3),
            "theme_lecture_hits": list(self.theme_lecture_hits),
            "real_world_specificity_count": self.real_world_specificity_count,
            "implicature_gap_score": (
                round(self.implicature_gap_score, 3) if self.implicature_gap_score is not None else None
            ),
            "dialogue_craft_issues": list(self.dialogue_craft_issues),
            "issues": list(self.issues),
        }
        if self.exreflect_audit is not None:
            out["exreflect_audit"] = dict(self.exreflect_audit)
        if self.table_read is not None:
            out["table_read"] = dict(self.table_read)
        return out


def _is_offscreen_or_remote_dialogue(block: DialogueBlock, scene_context_text: str) -> bool:
    if _REMOTE_EXT_RE.search(block.character_raw or "") or _REMOTE_EXT_RE.search(block.extension or ""):
        return True
    paren_text = " ".join(ln.text for ln in block.lines if ln.is_parenthetical)
    if paren_text and _REMOTE_CONTEXT_RE.search(paren_text):
        return True
    if scene_context_text and _REMOTE_CONTEXT_RE.search(scene_context_text):
        return True
    return False


def lint_scene_dialogue_craft(
    scene_doc: FountainDocument,
    *,
    scene_id: str = "",
    participating_chars: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Deterministic per-scene dialogue craft checks (solo self-talk, bloat, openers, stage dirs, Q&A)."""
    issues: list[dict[str, Any]] = []
    for idx, sc in enumerate(scene_doc.scenes, start=1):
        sid = scene_id or sc.scene_id or f"S{idx:03d}"
        action_text = "\n".join(el.text for el in sc.elements if isinstance(el, ActionBlock))
        d_blocks = [el for el in sc.elements if isinstance(el, DialogueBlock) and el.spoken_text.strip()]
        if not d_blocks:
            continue

        # 1. Solo talking-to-self check
        speakers = {b.character for b in d_blocks if b.character}
        non_remote_blocks = [
            b for b in d_blocks if not _is_offscreen_or_remote_dialogue(b, action_text)
        ]
        if participating_chars is not None and len(participating_chars) == 1 and len(speakers) == 1:
            non_remote_words = sum(len(_WORD_RE.findall(b.spoken_text)) for b in non_remote_blocks)
            if non_remote_blocks and (len(non_remote_blocks) >= 2 or non_remote_words >= 8):
                issues.append(
                    {
                        "code": "DIAG_SOLO_SELF_TALK",
                        "scene_id": sid,
                        "severity": "error",
                        "recommended_scope": 1,
                        "quoted_text": non_remote_blocks[0].spoken_text[:120],
                        "message": (
                            f"Solo character in {sid} speaks {len(non_remote_blocks)} block(s) "
                            f"({non_remote_words} words) aloud without phone/intercom/V.O. justification."
                        ),
                    }
                )
        elif participating_chars is None:
            if len(speakers) == 1 and len(non_remote_blocks) >= 3:
                issues.append(
                    {
                        "code": "DIAG_SOLO_SELF_TALK",
                        "scene_id": sid,
                        "severity": "warn",
                        "recommended_scope": 1,
                        "quoted_text": non_remote_blocks[0].spoken_text[:120],
                        "message": (
                            f"Single speaker in {sid} has {len(non_remote_blocks)} non-remote speech block(s); "
                            "consider Silent Pass visual storytelling."
                        ),
                    }
                )

        # 2, 3, 4. Per-block checks: speech bloat, on-the-nose openers, leaked stage directions
        for b in d_blocks:
            spoken = b.spoken_text.strip()
            words = _WORD_RE.findall(spoken)
            if len(words) > 75:
                issues.append(
                    {
                        "code": "DIAG_SPEECH_BLOAT",
                        "scene_id": sid,
                        "severity": "error",
                        "recommended_scope": 1,
                        "quoted_text": spoken[:120],
                        "message": f"{b.character} speech in {sid} is {len(words)} words (>75); trim tops & tails.",
                    }
                )
            elif len(words) > 55:
                issues.append(
                    {
                        "code": "DIAG_SPEECH_BLOAT",
                        "scene_id": sid,
                        "severity": "warn",
                        "recommended_scope": 1,
                        "quoted_text": spoken[:120],
                        "message": f"{b.character} speech in {sid} is {len(words)} words (>55); tighten to <=3 lines.",
                    }
                )

            m_open = _ON_THE_NOSE_OPENER_RE.search(spoken)
            if m_open:
                issues.append(
                    {
                        "code": "DIAG_ON_THE_NOSE_OPENER",
                        "scene_id": sid,
                        "severity": "warn",
                        "recommended_scope": 1,
                        "quoted_text": m_open.group(0),
                        "message": f"Robotic self-narration/recap opener '{m_open.group(0)}' in {sid}.",
                    }
                )

            if (
                _STAGE_DIR_DIALOGUE_RE.match(spoken)
                and not _FIRST_SECOND_PERSON_RE.search(spoken)
                and "?" not in spoken
            ):
                issues.append(
                    {
                        "code": "DIAG_STAGE_DIR_IN_DIALOGUE",
                        "scene_id": sid,
                        "severity": "error",
                        "recommended_scope": 1,
                        "quoted_text": spoken[:120],
                        "message": f"3rd-person stage direction leaked into dialogue block in {sid}.",
                    }
                )

        # 5. Q&A ping-pong detector
        qa_pairs = 0
        for b_prev, b_next in zip(d_blocks, d_blocks[1:]):
            if b_prev.character == b_next.character:
                continue
            prev_txt = b_prev.spoken_text.strip()
            next_txt = b_next.spoken_text.strip()
            if not prev_txt.endswith("?"):
                continue
            if _DIRECT_QA_ANSWER_RE.match(next_txt):
                qa_pairs += 1
                continue
            prev_words = {w for w in _WORD_RE.findall(prev_txt.lower()) if len(w) >= 5 and w not in _STOPWORDS}
            next_words = {w for w in _WORD_RE.findall(next_txt.lower()) if len(w) >= 5 and w not in _STOPWORDS}
            if len(prev_words & next_words) >= 2:
                qa_pairs += 1
        if qa_pairs >= 4:
            issues.append(
                {
                    "code": "DIAG_QA_PINGPONG",
                    "scene_id": sid,
                    "severity": "warn",
                    "recommended_scope": 1,
                    "quoted_text": d_blocks[0].spoken_text[:120],
                    "message": f"{qa_pairs} direct Q&A exchanges in {sid}; break rhythm with deflection/action.",
                }
            )
    return issues


def detect_domain_lexicon_flanderization(
    doc: FountainDocument,
    world_state: Any | None,
    *,
    max_hits_per_scene: int = 2,
    max_scene_share: float = 0.60,
    min_active_scenes: int = 5,
) -> list[dict[str, Any]]:
    """Flag characters who mechanically hammer their 4-6 domain_lexicon buzzwords across scenes."""
    if world_state is None or not getattr(world_state, "personas", None) or not doc.scenes:
        return []
    lex_by_cue: dict[str, list[str]] = {}
    for cid, dossier in world_state.personas.items():
        fp = dossier.voice_fingerprint if isinstance(dossier.voice_fingerprint, dict) else {}
        terms = [str(w).strip().lower() for w in (fp.get("domain_lexicon") or []) if len(str(w).strip()) >= 4]
        if not terms:
            continue
        rec = world_state.entities.characters.get(cid)
        cue_keys: set[str] = {cid.strip().upper(), cid.replace("_", " ").strip().upper()}
        if rec:
            if rec.name.strip():
                cue_keys.add(rec.name.strip().upper())
                cue_keys.add(rec.name.strip().split()[0].upper())
            for al in rec.aliases or []:
                if str(al).strip():
                    cue_keys.add(str(al).strip().upper())
        for ck in cue_keys:
            if ck:
                lex_by_cue[ck] = terms

    if not lex_by_cue:
        return []

    issues: list[dict[str, Any]] = []
    active_scenes_by_cue: dict[str, int] = {}
    term_scene_counts: dict[tuple[str, str], int] = {}

    for idx, sc in enumerate(doc.scenes, start=1):
        sid = sc.scene_id or f"S{idx:03d}"
        spoken_by_cue: dict[str, str] = {}
        for el in sc.elements:
            if isinstance(el, DialogueBlock) and el.character and el.spoken_text.strip():
                c_key = el.character.strip().upper()
                spoken_by_cue[c_key] = f"{spoken_by_cue.get(c_key, '')} {el.spoken_text}"
        for cue, blob in spoken_by_cue.items():
            terms = lex_by_cue.get(cue)
            if not terms:
                continue
            active_scenes_by_cue[cue] = active_scenes_by_cue.get(cue, 0) + 1
            hit_terms: list[str] = []
            total_hits = 0
            for term in terms:
                matches = re.findall(rf"\b{re.escape(term)}\b", blob, flags=re.IGNORECASE)
                if matches:
                    total_hits += len(matches)
                    hit_terms.append(term)
                    term_scene_counts[(cue, term)] = term_scene_counts.get((cue, term), 0) + 1
            if total_hits > max_hits_per_scene:
                issues.append(
                    {
                        "code": "DIAG_LEXICON_FLANDERIZATION",
                        "scene_id": sid,
                        "severity": "warn",
                        "recommended_scope": 1,
                        "speaker": cue,
                        "quoted_text": ", ".join(hit_terms[:4]),
                        "message": (
                            f"{cue} uses {total_hits} domain-lexicon buzzwords ({', '.join(hit_terms[:4])}) in {sid}; "
                            "cap at <=1 register term per scene and speak plainly."
                        ),
                    }
                )

    for cue, total_sc in active_scenes_by_cue.items():
        if total_sc < min_active_scenes:
            continue
        overused = [
            f"'{term}' ({cnt}/{total_sc} scenes)"
            for (c_k, term), cnt in sorted(term_scene_counts.items())
            if c_k == cue and (cnt / total_sc) > max_scene_share
        ]
        if overused:
            issues.append(
                {
                    "code": "DIAG_LEXICON_FLANDERIZATION",
                    "scene_id": "SEASON",
                    "severity": "warn",
                    "recommended_scope": 1,
                    "speaker": cue,
                    "quoted_text": ", ".join(overused[:4]),
                    "message": (
                        f"{cue} leans on repetitive domain-jargon crutches across the season ({', '.join(overused[:4])}); "
                        "strip buzzwords down to plainer human speech, especially in Acts II-III."
                    ),
                }
            )
    return issues


def run_exreflect_subtext_audit(
    doc: FountainDocument,
    router: ModelRouter,
    *,
    max_scenes: int = 6,
) -> dict[str, Any]:
    """DuoDrama (CHI 2026) ExReflect Subtext Audit: cold-read clean Fountain pages without Stage-3 [THOUGHT] tags."""
    if not doc.scenes:
        return {"passed": True, "implicature_gap_score": 1.0, "on_the_nose_hits": [], "unreadable_turns": []}

    # Sample representative scenes (opening, midpoint, finale) without any hidden thought tags
    scenes = list(doc.scenes)
    if len(scenes) <= max_scenes:
        chosen = scenes
    else:
        step = max(1, (len(scenes) - 1) / max(1, max_scenes - 1))
        idxs = sorted({min(len(scenes) - 1, round(i * step)) for i in range(max_scenes)})
        chosen = [scenes[i] for i in idxs]

    excerpts: list[str] = []
    for idx, sc in enumerate(chosen, start=1):
        sid = sc.scene_id or f"S{sc.scene_index:03d}"
        lines: list[str] = [f"=== SCENE {sid} ==="]
        for el in sc.elements:
            if isinstance(el, ActionBlock):
                lines.append(el.text.strip())
            elif isinstance(el, DialogueBlock) and el.spoken_text.strip():
                lines.append(f"{el.character}: {el.spoken_text.strip()}")
        excerpts.append("\n".join(lines)[:2200])

    resp = router.call(
        PromptPacket(
            stable_prefix=(
                "EXREFLECT SUBTEXT AUDITOR (DuoDrama CHI 2026): You are a cold script reader with ZERO access to "
                "outline notes or actor thought tags. Read ONLY the clean screenplay pages below, infer what each "
                "speaker privately wants or hides, and flag:\n"
                "1. `on_the_nose_hits`: lines where a character states their emotional thesis, fear, or plot recap literally instead of pursuing a tactic.\n"
                "2. `unreadable_turns`: moments where an explanatory gesture or abrupt turn fails to communicate why leverage shifted.\n"
                "Return JSON: {passed: bool, implicature_gap_score: float (0.0-1.0), subtext_clarity_score: float (0.0-1.0), "
                "on_the_nose_hits: [{scene_id, speaker, quoted_text, rewrite_directive}], "
                "unreadable_turns: [{scene_id, diagnosis, rewrite_directive}], subtext_notes: str}."
            ),
            dynamic_suffix="\n\n".join(excerpts),
            purpose="exreflect_subtext_probe",
            tier=ModelTier.FRONTIER.value,
            response_json=True,
            temperature=0.1,
            max_output_tokens=8192,
            thinking_budget=2048,
        )
    )
    raw = dict(resp.raw_json or {})
    otn = [x for x in (raw.get("on_the_nose_hits") or []) if isinstance(x, dict)]
    unr = [x for x in (raw.get("unreadable_turns") or []) if isinstance(x, dict)]
    gap = float(raw.get("implicature_gap_score") if raw.get("implicature_gap_score") is not None else 0.75)
    clarity = float(raw.get("subtext_clarity_score") if raw.get("subtext_clarity_score") is not None else 0.75)
    passed = bool(raw.get("passed", True)) and gap >= 0.45 and clarity >= 0.45
    return {
        "passed": passed,
        "implicature_gap_score": round(gap, 3),
        "subtext_clarity_score": round(clarity, 3),
        "on_the_nose_hits": otn[:8],
        "unreadable_turns": unr[:6],
        "subtext_notes": str(raw.get("subtext_notes") or ""),
    }


def detect_catchphrase_loops(
    doc: FountainDocument,
    *,
    min_words: int = 5,
    min_scene_count: int = 4,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Detect verbatim 5+ word dialogue phrases repeated across >= min_scene_count distinct scenes."""
    return [
        {
            "code": "DIAG_CATCHPHRASE_LOOP",
            "severity": "warn",
            "recommended_scope": 1,
            "scene_count": cnt,
            "quoted_text": phrase,
            "message": f"Verbatim phrase '{phrase}' repeats across {cnt} distinct scenes.",
        }
        for phrase, cnt in find_repeated_dialogue_phrases(
            [doc], min_words=min_words, min_count=min_scene_count, limit=limit
        )
    ]


def run_blind_speaker_verification(
    doc: FountainDocument,
    *,
    min_lines: int = 3,
    min_differentiability: float = 0.65,
    max_pair_confusion: float = 0.35,
) -> SpeakerVerificationResult:
    """Mask character cues/names and score leave-one-out speaker attribution accuracy."""
    utterances_by_char: dict[str, list[str]] = {}
    all_names = doc.all_characters()
    for sc in doc.scenes:
        for el in sc.elements:
            if isinstance(el, DialogueBlock) and el.character and el.spoken_text.strip():
                utterances_by_char.setdefault(el.character, []).append(el.spoken_text.strip())

    eligible = sorted([c for c, lines in utterances_by_char.items() if len(lines) >= max(2, min_lines)])
    if len(eligible) < 2:
        return SpeakerVerificationResult(
            passed=True,
            voice_differentiability=1.0,
            speakers_evaluated=eligible,
        )

    # Map real names to anonymous alphanumeric IDs (eliminating name-prior shortcuts)
    anon_map = {name: f"SPEAKER_{idx}" for idx, name in enumerate(eligible, start=1)}
    samples: list[tuple[str, str, list[float]]] = []  # (real_name, anon_id, vec)
    for name in eligible:
        for raw_txt in utterances_by_char[name]:
            masked = _redact_names(raw_txt, all_names)
            samples.append((name, anon_map[name], _featurize_utterance(masked)))

    confusion: dict[str, dict[str, int]] = {n: {m: 0 for m in eligible} for n in eligible}
    correct_per_speaker: dict[str, int] = {n: 0 for n in eligible}
    total_per_speaker: dict[str, int] = {n: 0 for n in eligible}

    for i, (true_name, _, vec) in enumerate(samples):
        # Leave-one-out centroids per anonymous speaker
        sums: dict[str, list[float]] = {n: [0.0] * (_STYLO_DIM + _EMBED_DIM) for n in eligible}
        counts: dict[str, int] = {n: 0 for n in eligible}
        for j, (other_name, _, o_vec) in enumerate(samples):
            if i == j:
                continue
            counts[other_name] += 1
            s_vec = sums[other_name]
            for d in range(len(vec)):
                s_vec[d] += o_vec[d]

        best_pred = eligible[0]
        best_sim = -1e9
        for cand in eligible:
            cnt = counts[cand]
            if cnt == 0:
                continue
            cent = [v / cnt for v in sums[cand]]
            c_norm = math.sqrt(sum(v * v for v in cent)) or 1.0
            cent = [v / c_norm for v in cent]
            sim = _cosine(vec, cent)
            if sim > best_sim:
                best_sim = sim
                best_pred = cand

        total_per_speaker[true_name] += 1
        confusion[true_name][best_pred] += 1
        if best_pred == true_name:
            correct_per_speaker[true_name] += 1

    recalls = [
        correct_per_speaker[n] / max(1, total_per_speaker[n]) for n in eligible
    ]
    macro_v = sum(recalls) / len(recalls)

    confused_pairs: list[dict[str, Any]] = []
    for s_a in eligible:
        tot_a = max(1, total_per_speaker[s_a])
        for s_b in eligible:
            if s_a == s_b:
                continue
            rate = confusion[s_a][s_b] / tot_a
            if rate > max_pair_confusion:
                confused_pairs.append({"speaker": s_a, "confused_with": s_b, "rate": round(rate, 3)})

    issues: list[dict[str, Any]] = []
    if macro_v < min_differentiability or confused_pairs:
        issues.append(
            {
                "code": "PROBE_VOICE_HOMOGENIZATION",
                "severity": "error",
                "recommended_scope": 2,
                "voice_differentiability": round(macro_v, 4),
                "message": (
                    f"Blind Voice Differentiability V={macro_v:.2f} (threshold {min_differentiability:.2f}); "
                    f"confused_pairs={len(confused_pairs)}."
                ),
            }
        )

    return SpeakerVerificationResult(
        passed=(len(issues) == 0),
        voice_differentiability=macro_v,
        speakers_evaluated=eligible,
        confusion_matrix=confusion,
        confused_pairs=confused_pairs,
        issues=issues,
    )


def run_subtext_and_tell_probe(
    doc: FountainDocument,
    router: ModelRouter | None = None,
    *,
    min_lines: int = 3,
    min_differentiability: float = 0.65,
    max_somatic_per_1k: float = 1.5,
    use_llm: bool = False,
    world_state: Any | None = None,
) -> VoiceSubtextReport:
    """Run blind speaker verification, somatic cliché density, theme lecture, and subtext probes."""
    sv = run_blind_speaker_verification(
        doc, min_lines=min_lines, min_differentiability=min_differentiability
    )

    action_chunks: list[str] = []
    dialogue_chunks: list[str] = []
    for sc in doc.scenes:
        for el in sc.elements:
            if isinstance(el, ActionBlock):
                action_chunks.append(el.text)
            elif isinstance(el, DialogueBlock) and el.spoken_text:
                dialogue_chunks.append(el.spoken_text)

    full_text = "\n".join(action_chunks + dialogue_chunks)
    total_words = len(full_text.split())
    somatic_hits = detect_somatic_cliches(full_text)
    somatic_density = (len(somatic_hits) / max(1, total_words)) * 1000.0 if total_words else 0.0

    dialogue_text = "\n".join(dialogue_chunks)
    lecture_hits: list[str] = []
    for pat in _THEME_LECTURE_PATTERNS:
        for m in pat.finditer(dialogue_text):
            lecture_hits.append(m.group(0))

    specificity_count = len(_SPECIFIC_REF_RE.findall(full_text))

    issues = list(sv.issues)
    if somatic_density > max_somatic_per_1k and somatic_hits:
        issues.append(
            {
                "code": "PROBE_SOMATIC_CLICHE_DENSITY",
                "severity": "error",
                "recommended_scope": 1,
                "message": f"Somatic cliche density {somatic_density:.2f}/1k exceeds {max_somatic_per_1k:.2f}/1k.",
            }
        )
    if lecture_hits:
        issues.append(
            {
                "code": "PROBE_EXPLICIT_THEME_LECTURE",
                "severity": "error",
                "recommended_scope": 1,
                "hits": lecture_hits,
                "message": f"Explicit theme lecturing detected in dialogue ({len(lecture_hits)} hit(s)).",
            }
        )

    implicature_gap: float | None = None
    exreflect_summary: dict[str, Any] | None = None
    if use_llm and router is not None and dialogue_text.strip():
        exreflect_summary = run_exreflect_subtext_audit(doc, router)
        implicature_gap = float(exreflect_summary.get("implicature_gap_score") or 0.0)
        if implicature_gap < 0.40:
            issues.append(
                {
                    "code": "PROBE_ON_THE_NOSE_SUBTEXT",
                    "severity": "error",
                    "recommended_scope": 2,
                    "message": f"ExReflect implicature gap {implicature_gap:.2f} below 0.40; dialogue states intent directly.",
                }
            )
        for hit in (exreflect_summary.get("on_the_nose_hits") or [])[:5]:
            sid = str(hit.get("scene_id") or "").strip()
            directive = str(hit.get("rewrite_directive") or "Rewrite obliquely through physical tactic/deflection.").strip()
            qt = str(hit.get("quoted_text") or "")[:120]
            issues.append(
                {
                    "code": "PROBE_EXREFLECT_ON_THE_NOSE",
                    "scene_id": sid,
                    "severity": "warn",
                    "recommended_scope": 1,
                    "quoted_text": qt,
                    "message": f"ExReflect on-the-nose line in {sid or 'script'}: {directive}",
                }
            )
        for ut in (exreflect_summary.get("unreadable_turns") or [])[:4]:
            sid = str(ut.get("scene_id") or "").strip()
            directive = str(ut.get("rewrite_directive") or ut.get("diagnosis") or "").strip()
            if directive:
                issues.append(
                    {
                        "code": "PROBE_EXREFLECT_OPAQUE",
                        "scene_id": sid,
                        "severity": "warn",
                        "recommended_scope": 1,
                        "quoted_text": "",
                        "message": f"ExReflect opaque subtext turn in {sid or 'script'}: {directive}",
                    }
                )

    craft_issues: list[dict[str, Any]] = []
    for idx, sc in enumerate(doc.scenes, start=1):
        sc_doc = FountainDocument(scenes=[sc])
        craft_issues.extend(
            lint_scene_dialogue_craft(sc_doc, scene_id=sc.scene_id or f"S{idx:03d}", participating_chars=None)
        )
    craft_issues.extend(detect_catchphrase_loops(doc))
    craft_issues.extend(detect_domain_lexicon_flanderization(doc, world_state))
    tr_rep = run_table_read_lint(doc)
    tr_summary = {
        "performability_score": round(tr_rep.performability_score, 3),
        "total_spoken_lines": tr_rep.total_spoken_lines,
        "total_spoken_words": tr_rep.total_spoken_words,
        "estimated_spoken_seconds": round(tr_rep.estimated_spoken_seconds, 1),
        "issue_count": len(tr_rep.issues),
        "issues": [i.to_dict() for i in tr_rep.issues[:12]],
    }
    for tr_iss in tr_rep.issues[:8]:
        craft_issues.append(
            {
                "code": tr_iss.code,
                "scene_id": tr_iss.scene_id,
                "severity": tr_iss.severity,
                "recommended_scope": 1,
                "quoted_text": tr_iss.quoted_text,
                "message": tr_iss.message,
            }
        )
    issues.extend(craft_issues)

    passed = not any(i.get("severity") == "error" for i in issues)
    return VoiceSubtextReport(
        passed=passed,
        speaker_verification=sv,
        total_words=total_words,
        somatic_cliche_count=len(somatic_hits),
        somatic_density_per_1k=somatic_density,
        theme_lecture_hits=lecture_hits,
        real_world_specificity_count=specificity_count,
        implicature_gap_score=implicature_gap,
        exreflect_audit=exreflect_summary,
        dialogue_craft_issues=craft_issues,
        issues=issues,
        table_read=tr_summary,
    )
