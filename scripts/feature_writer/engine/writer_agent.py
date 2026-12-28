"""Phase B Screenplay Writer Agent: translates improv transcripts into lean visual Fountain."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

from ..fountain.paginator import paginate_document
from ..fountain.parser import _is_transition, _looks_like_character_cue, _parse_slugline, parse_fountain
from ..runtime.router import BudgetExceededError, ModelRouter, ModelTier, PromptPacket, _strip_control_tokens
from ..state.schemas import WorldState, format_voice_fingerprint
from .architect import format_spine_proof_ledger
from .schemas import BeatCard, ImprovTranscript

logger = logging.getLogger("feature_writer.writer")

_SYNTHETIC_CHAR_ID_RE = re.compile(r"^(?:C|CHAR|CHR|CHARACTER|ACTOR|PERSON)[_-]?\d+$", re.IGNORECASE)
_HONORIFIC_PREFIX_RE = re.compile(
    r"^(?:DR|MR|MS|MRS|PROF|CAPT|CAPTAIN|DET|DETECTIVE|LT|SGT)\.?\s+",
    re.IGNORECASE,
)
_BARE_HONORIFICS = frozenset({"DR", "DR.", "MR", "MR.", "MS", "MS.", "MRS", "MRS."})
_GENERIC_ROLE_TOKENS = frozenset({"MAN", "WOMAN", "VOICE", "PERSON", "GUARD", "CLERK", "OFFICER", "AGENT"})

SOMATIC_CLICHE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bracing\s+heart\b", re.IGNORECASE),
    re.compile(r"\bheart\s+raced\b", re.IGNORECASE),
    re.compile(r"\btightening\s+chest\b", re.IGNORECASE),
    re.compile(r"\bchest\s+tightened\b", re.IGNORECASE),
    re.compile(r"\bknot\s+in\s+(?:his|her|their)\s+stomach\b", re.IGNORECASE),
    re.compile(r"\bblood\s+ran\s+cold\b", re.IGNORECASE),
    re.compile(r"\bbreath\s+caught\b", re.IGNORECASE),
    re.compile(r"\bshiver\s+down\s+(?:his|her|their)\s+spine\b", re.IGNORECASE),
)


def detect_somatic_cliches(text: str) -> list[str]:
    hits: list[str] = []
    for pat in SOMATIC_CLICHE_PATTERNS:
        for m in pat.finditer(text):
            hits.append(m.group(0))
    return hits


def format_live_physical_state(world_state: WorldState) -> str:
    """Format compact character location/possession and prop-ownership state for scene-boundary handoffs."""
    locs = world_state.entities.locations or {}
    chars = world_state.entities.characters or {}
    props = world_state.entities.props or {}

    def _loc_label(loc_id: str) -> str:
        clean = str(loc_id or "").strip()
        if not clean:
            return ""
        rec = locs.get(clean)
        if rec is None:
            resolved = world_state.entities.resolve_location(clean)
            rec = locs.get(resolved) if resolved else None
        return rec.canonical_name if (rec is not None and rec.canonical_name.strip()) else clean

    char_lines: list[str] = []
    for cid in sorted(chars):
        c = chars[cid]
        disp = _display_char_cue(cid, world_state)
        bits: list[str] = []
        if c.presence in {"voice_only", "voiceover"}:
            bits.append(f"[remote/{c.presence}]")
        else:
            loc_str = _loc_label(c.current_location_id)
            if loc_str:
                bits.append(f"loc={loc_str}")
        if c.status and c.status != "alive":
            bits.append(f"status={c.status}")
        if c.possessions:
            bits.append("possessions=" + ", ".join(str(p) for p in c.possessions[:6]))
        if c.injuries:
            bits.append("injuries=" + ", ".join(str(inj) for inj in c.injuries[:4]))
        if bits:
            char_lines.append(f"  - {disp}: " + " | ".join(bits))

    prop_lines: list[str] = []
    for pid in sorted(props)[:12]:
        pr = props[pid]
        pbits: list[str] = [f"state={pr.state or 'intact'}"]
        if pr.owner_char_id:
            owner_res = world_state.entities.resolve_alias(pr.owner_char_id)
            pbits.append(f"holder={_display_char_cue(owner_res if owner_res in chars else pr.owner_char_id, world_state)}")
        if pr.location_id:
            pbits.append(f"loc={_loc_label(pr.location_id)}")
        prop_lines.append(f"  - {pr.name}: " + " | ".join(pbits))

    if not char_lines and not prop_lines:
        return ""
    sections: list[str] = []
    if char_lines:
        sections.append("CHARACTERS:\n" + "\n".join(char_lines))
    if prop_lines:
        sections.append("TRACKED PROPS:\n" + "\n".join(prop_lines))
    return "\n".join(sections)


def _measure_scene_pages(fountain_text: str) -> float:
    """Measure a single scene's 12pt Courier page weight (<1ms)."""
    if not fountain_text or not fountain_text.strip():
        return 0.0
    pag = paginate_document(parse_fountain(fountain_text))
    return round(sum(st.page_weight for st in pag.scene_stats), 3)


def _scene_length_band(beat_card: BeatCard | None, is_limited_series: bool) -> tuple[float, float]:
    """Return target (min_pages, max_pages) envelope for a single scene/chapter."""
    if beat_card is None:
        return (1.75, 2.50) if is_limited_series else (0.75, 4.00)
    t_pages = max(4, int(beat_card.target_eighths or 12)) / 8.0
    if is_limited_series:
        min_p = round(max(1.75, t_pages * 0.80), 2)
        max_p = round(min(2.50, t_pages * 1.25), 2)
        if min_p > max_p:
            min_p = max_p
        return (min_p, max_p)
    min_p = round(max(0.50, t_pages * 0.70), 2)
    max_p = round(max(t_pages + 0.50, t_pages * 1.35), 2)
    return (min_p, max_p)


def _band_distance(pages: float, min_p: float, max_p: float) -> float:
    if pages < min_p:
        return round(min_p - pages, 4)
    if pages > max_p:
        return round(pages - max_p, 4)
    return 0.0


def _strip_markdown_fences(raw: str) -> str:
    txt = raw.strip()
    if txt.startswith("```"):
        lines = txt.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        txt = "\n".join(lines).strip()
    return txt


def normalize_fountain_slugline(raw: str) -> str:
    """Normalize Fountain scene headings (dots after INT/EXT, spaces instead of underscores)."""
    slug = _parse_slugline(raw, notes=[])
    if slug is None:
        return raw.strip()
    loc = re.sub(r"\s+", " ", slug.location.replace("_", " ")).strip()
    prefix = f".{slug.int_ext}" if slug.is_forced else slug.int_ext
    head = f"{prefix} {loc}".strip() if prefix else loc
    if slug.time_of_day:
        head = f"{head} - {slug.time_of_day}"
    if slug.notes:
        head += "".join(f" [[{n}]]" for n in slug.notes)
    if slug.scene_number:
        head = f"{head} #{slug.scene_number}#"
    return head


def _display_char_cue(char_id: str, world_state: WorldState) -> str:
    """Resolve synthetic/underscored character IDs to uppercase display cue names."""
    ch = world_state.entities.characters.get(char_id)
    if ch is not None and ch.name.strip() and (_SYNTHETIC_CHAR_ID_RE.match(char_id) or "_" in char_id):
        return re.sub(r"\s+", " ", ch.name.strip().replace("_", " ")).upper()
    if "_" in char_id:
        return re.sub(r"\s+", " ", char_id.replace("_", " ")).strip().upper()
    return char_id


def _format_cast_cap_guard(world_state: WorldState) -> str:
    """Format allowed on-camera/remote speakers to stop drafting throwaway bit parts or ALL-CAPS cue false positives."""
    max_cam = world_state.charter.max_on_camera_characters
    if not max_cam:
        return ""
    on_cam = [
        _display_char_cue(cid, world_state)
        for cid, rec in sorted(world_state.entities.characters.items())
        if rec.presence == "on_camera"
    ]
    if not on_cam:
        return ""
    vo_list = [
        _display_char_cue(cid, world_state)
        for cid, rec in sorted(world_state.entities.characters.items())
        if rec.presence != "on_camera"
    ]
    parts = [f"ALLOWED ON-CAMERA SPEAKERS (CAP={int(max_cam)}): {', '.join(on_cam)}"]
    if vo_list:
        parts.append(f"REMOTE VOICE-ONLY (V.O./O.S.): {', '.join(vo_list)}")
    return (
        "CAST CAP & FORMATTING GUARD ("
        + " | ".join(parts)
        + "): NEVER invent unnamed on-camera speaking bit parts (RUNNER, VALET, GUEST, WAITER, GUARD, etc.) — "
        "keep incidental staff/bystanders strictly silent in action lines. "
        "NEVER place ALL-CAPS timestamps, prop readouts, or ledger lines above another line (keep readouts inline in action prose)."
    )


def normalize_scene_fountain(text: str, world_state: WorldState) -> str:
    """Normalize synthetic character IDs, cue aliases, voice-only extensions, and scene sluglines."""
    text = _strip_control_tokens(text)
    repl_map: dict[str, tuple[str, str]] = {}
    claimants: dict[str, set[tuple[str, str]]] = {}
    presence_by_cid: dict[str, str] = {}

    for cid, rec in world_state.entities.characters.items():
        canonical_cue = _display_char_cue(cid, world_state).upper()
        presence_by_cid[cid] = rec.presence
        cands: set[str] = {
            cid.strip().upper(),
            re.sub(r"[_-]+", " ", cid).strip().upper(),
        }
        if rec.name.strip():
            clean_full = re.sub(r"\s+", " ", rec.name.strip().replace("_", " ")).strip().upper()
            if clean_full:
                cands.add(clean_full)
                stripped_hon = _HONORIFIC_PREFIX_RE.sub("", clean_full).strip()
                if stripped_hon:
                    cands.add(stripped_hon)
        for alias in rec.aliases:
            a_clean = re.sub(r"\s+", " ", str(alias).strip().replace("_", " ")).strip().upper()
            if a_clean:
                cands.add(a_clean)
        for cand in cands:
            if not cand or cand in _BARE_HONORIFICS:
                continue
            claimants.setdefault(cand, set()).add((cid, canonical_cue))

        if not _SYNTHETIC_CHAR_ID_RE.match(cid):
            continue
        clean_name = re.sub(r"\s+", " ", rec.name.strip().replace("_", " ")).strip()
        if not clean_name:
            continue
        cue_name = clean_name.upper()
        prose_name = clean_name.title() if clean_name.isupper() and len(clean_name) > 1 else clean_name
        if cid.upper() != cue_name:
            repl_map[cid] = (cue_name, prose_name)

    alias_to_canonical_cue: dict[str, str] = {
        cand: next(iter(owners))[1]
        for cand, owners in claimants.items()
        if len(owners) == 1
    }
    canonical_cue_presence: dict[str, str] = {
        next(iter(owners))[1]: presence_by_cid.get(next(iter(owners))[0], "on_camera")
        for owners in claimants.values()
        if len(owners) == 1
    }
    canonical_tokens_by_cue: dict[str, set[str]] = {}
    alias_tok_owners: dict[str, set[str]] = {}
    for cid, rec in world_state.entities.characters.items():
        canonical_cue = _display_char_cue(cid, world_state).upper()
        toks = set(re.findall(r"[A-Z0-9]+", canonical_cue))
        if toks:
            canonical_tokens_by_cue[canonical_cue] = toks
        for alias in rec.aliases:
            a_tok = str(alias or "").strip().upper()
            if (
                len(a_tok) >= 3
                and a_tok.isalpha()
                and a_tok not in _BARE_HONORIFICS
                and a_tok not in _GENERIC_ROLE_TOKENS
            ):
                alias_tok_owners.setdefault(a_tok, set()).add(canonical_cue)
    unique_alias_token_to_cue: dict[str, str] = {
        tok: next(iter(owners))
        for tok, owners in alias_tok_owners.items()
        if len(owners) == 1
    }
    ci_repl = {k.upper(): v for k, v in repl_map.items()}
    prose_patterns = [
        (re.compile(rf"\b{re.escape(cid)}\b", re.IGNORECASE), repl_map[cid][1])
        for cid in sorted(repl_map.keys(), key=len, reverse=True)
    ]

    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    n = len(lines)
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            out.append("")
            continue
        prev_blank = idx == 0 or not lines[idx - 1].strip()
        next_blank = idx + 1 >= n or not lines[idx + 1].strip()

        if prev_blank and _parse_slugline(stripped, notes=[]) is not None:
            out.append(normalize_fountain_slugline(stripped))
            continue

        is_cue, char_name, _raw, ext, dual = _looks_like_character_cue(stripped)
        if is_cue and prev_blank and not next_blank:
            key = char_name.upper()
            ext_key = ext.strip().upper() if ext else ""
            if ext_key and ext_key in ci_repl:
                new_name = ci_repl[ext_key][0]
                ext = None
            elif key in ci_repl:
                new_name = ci_repl[key][0]
            elif key in alias_to_canonical_cue:
                new_name = alias_to_canonical_cue[key]
            else:
                cue_toks = set(re.findall(r"[A-Z0-9]+", key))
                tok_matches = (
                    [c_cue for c_cue, c_toks in canonical_tokens_by_cue.items() if cue_toks < c_toks]
                    if len(cue_toks) >= 2
                    else []
                )
                if len(tok_matches) == 1:
                    new_name = tok_matches[0]
                else:
                    alias_hits = {
                        unique_alias_token_to_cue[t]
                        for t in cue_toks
                        if t in unique_alias_token_to_cue
                    }
                    if len(alias_hits) == 1 and cue_toks:
                        new_name = next(iter(alias_hits))
                    elif "_" in char_name:
                        new_name = re.sub(r"\s+", " ", char_name.replace("_", " ")).strip()
                    else:
                        new_name = char_name
            cue_pres = canonical_cue_presence.get(new_name.upper(), "on_camera")
            if not ext and cue_pres in {"voice_only", "voiceover"}:
                ext = "V.O." if cue_pres == "voiceover" else "O.S."
            rebuilt = f"@{new_name}" if stripped.startswith("@") else new_name
            if ext:
                rebuilt = f"{rebuilt} ({ext})"
            if dual:
                rebuilt = f"{rebuilt} ^" if " ^" in stripped else f"{rebuilt}^"
            out.append(rebuilt)
            continue

        updated = line
        for pat, prose_name in prose_patterns:
            updated = pat.sub(prose_name, updated)
        out.append(updated)

    # Drop leading preamble / CoT / FADE IN: transitions before the opening slugline
    first_slug_idx = next(
        (
            k
            for k, ln in enumerate(out)
            if ln.strip() and not ln.strip().startswith(".") and _parse_slugline(ln.strip(), notes=[]) is not None
        ),
        None,
    )
    if first_slug_idx is not None and first_slug_idx > 0:
        out = out[first_slug_idx:]
        out[0] = normalize_fountain_slugline(out[0].strip())

    # Drop empty orphan sluglines followed only by blank lines (or bare transitions like FADE IN:) and another slugline
    cleaned_out: list[str] = []
    i = 0
    while i < len(out):
        cur = out[i].strip()
        is_first_line_slug = (i == 0 or not out[i - 1].strip()) and bool(cur) and _parse_slugline(cur, notes=[]) is not None
        if is_first_line_slug:
            j = i + 1
            while j < len(out) and (
                not out[j].strip()
                or _is_transition(out[j].strip(), prev_blank=True, next_blank=True)[0]
            ):
                j += 1
            if j < len(out) and _parse_slugline(out[j].strip(), notes=[]) is not None:
                i = j
                continue
        cleaned_out.append(out[i])
        i += 1

    return "\n".join(cleaned_out).rstrip() + "\n"


def find_repeated_dialogue_phrases(
    docs: list[Any],
    *,
    min_words: int = 5,
    min_count: int = 3,
    limit: int = 15,
) -> list[tuple[str, int]]:
    """Return frequent maximal verbatim dialogue phrases [(phrase, distinct_scene_count)] across scenes."""
    if min_words < 2 or not docs:
        return []

    block_tokens: list[tuple[int, list[str]]] = []
    gram_scenes: dict[str, set[int]] = {}
    scene_cursor = 0
    for doc in docs:
        if hasattr(doc, "scenes"):
            parsed_doc = doc
        elif isinstance(doc, str) and doc.strip():
            parsed_doc = parse_fountain(doc)
        else:
            continue
        for sc in parsed_doc.scenes:
            s_idx = scene_cursor
            scene_cursor += 1
            for el in sc.elements:
                spoken = getattr(el, "spoken_text", "")
                if not spoken or not spoken.strip():
                    continue
                tokens = re.findall(r"[a-z0-9']+", spoken.lower())
                if len(tokens) < min_words:
                    continue
                block_tokens.append((s_idx, tokens))
                for start in range(len(tokens) - min_words + 1):
                    gram = " ".join(tokens[start : start + min_words])
                    gram_scenes.setdefault(gram, set()).add(s_idx)

    qualifying = {g for g, s_ids in gram_scenes.items() if len(s_ids) >= min_count}
    if not qualifying:
        return []

    # Merge overlapping/adjacent qualifying spans within each block into full catchphrases
    phrase_scenes: dict[str, set[int]] = {}
    for s_idx, tokens in block_tokens:
        spans: list[list[int]] = []
        for start in range(len(tokens) - min_words + 1):
            if " ".join(tokens[start : start + min_words]) in qualifying:
                end = start + min_words
                if spans and start <= spans[-1][1]:
                    spans[-1][1] = end
                else:
                    spans.append([start, end])
        for a, b in spans:
            phrase = " ".join(tokens[a:b])
            phrase_scenes.setdefault(phrase, set()).add(s_idx)

    candidates = [
        (len(s_ids), len(phrase.split()), phrase)
        for phrase, s_ids in phrase_scenes.items()
        if len(s_ids) >= min_count
    ]
    candidates.sort(key=lambda item: (-item[0], -item[1], item[2]))

    selected: list[tuple[str, int]] = []
    for cnt, _, phrase in candidates:
        if any(phrase in prev_p or prev_p in phrase for prev_p, _ in selected):
            continue
        selected.append((phrase, cnt))
        if len(selected) >= limit:
            break
    return selected


def extract_repeated_dialogue_phrases(
    scenes_text: list[str],
    *,
    min_words: int = 5,
    min_count: int = 3,
    limit: int = 15,
) -> list[str]:
    """Return frequent verbatim dialogue phrases appearing across >= min_count distinct scenes."""
    return [
        phrase
        for phrase, _ in find_repeated_dialogue_phrases(
            list(scenes_text), min_words=min_words, min_count=min_count, limit=limit
        )
    ]


def normalize_project_fountain(project_dir: Path, world_state: WorldState) -> int:
    """Normalize all per-scene Fountain files in a project and re-assemble full_script.fountain if changed."""
    scenes_dir = project_dir / "script" / "scenes"
    if not scenes_dir.exists():
        return 0
    modified = 0
    for s_file in sorted(scenes_dir.glob("*.fountain")):
        orig = s_file.read_text(encoding="utf-8")
        cleaned = normalize_scene_fountain(orig, world_state)
        if cleaned != orig:
            s_file.write_text(cleaned, encoding="utf-8")
            modified += 1
    if modified > 0:
        ScreenplayWriterAgent.assemble_full_script(project_dir)
    return modified


class ScreenplayWriterAgent:
    """Translates raw dramatic transcripts into concise visual Fountain pages."""

    def __init__(self, router: ModelRouter) -> None:
        self.router = router

    def build_frozen_bible_prefix(
        self,
        world_state: WorldState,
        plan_dir: Path | None = None,
        *,
        playbooks_dir: str | Path | None = None,
        narrative_stage: str = "scene_drafting",
    ) -> str:
        """Build an immutable prefix shared across scene drafts for KV-cache hits."""
        charter_data = {}
        if plan_dir and (plan_dir / "01_charter.json").exists():
            charter_data = json.loads((plan_dir / "01_charter.json").read_text(encoding="utf-8"))

        dossier_lines = []
        for cid in sorted(world_state.personas):
            d = world_state.personas[cid]
            ch_rec = world_state.entities.characters.get(cid)
            pres = ch_rec.presence if ch_rec is not None else "on_camera"
            disp_name = _display_char_cue(cid, world_state)
            pres_tag = f" [{pres}]" if pres != "on_camera" else ""
            cadence_samples = "; ".join(str(x) for x in d.lexical_exemplars[:1] if str(x).strip())
            sample_clause = (
                f"; cadence_samples=[TONE REFERENCE ONLY — NEVER QUOTE VERBATIM: {cadence_samples}]"
                if cadence_samples
                else ""
            )
            fp_summary = format_voice_fingerprint(d.voice_fingerprint)
            fp_clause = f"; voice_fingerprint=[{fp_summary}]" if fp_summary else ""
            dossier_lines.append(
                f"- {disp_name}{pres_tag}: rhythm={d.syntactic_rhythm}{fp_clause}{sample_clause}; prohibitions={'; '.join(d.hard_prohibitions)}"
            )

        parts = [
            "SYSTEM: You are the Screenplay Writer Agent. Output lean, visual Fountain screenplay pages.",
            (
                "STYLE INVARIANTS: Action paragraphs <= 3 lines. Show behavior, forbid somatic cliches, unfilmable "
                "cognitive verbs ('realizes', 'knows that', 'remembers'), explanatory parentheticals that state the "
                "meaning of a gesture, and on-the-nose thesis statements. Keep dialogue blocks concise (1-3 spoken "
                "lines), strictly follow each character's voice_fingerprint (contraction_policy, "
                "target_words_per_sentence, question_habit, forbidden_vocabulary), cap occasional_register words to "
                "AT MOST 1 per character per scene (strip defensive jargon to raw plain speech once a character's "
                "mask cracks), break Q&A ping-pong, eliminate solo talking-to-self, trim preamble/summary tops and "
                "tails, and never repeat catchphrases or personal prop tics mechanically across scenes."
            ),
            f"GENRE: {world_state.charter.genre} | CONTROLLING IDEA: {charter_data.get('controlling_idea', '')}",
            "PERSONA DOSSIERS:\n" + ("\n".join(dossier_lines) if dossier_lines else "(none)"),
        ]
        if world_state.charter.is_limited_series:
            parts.append(
                "CONTAINED SERIES KINETIC STAGING INVARIANTS: Keep talk-heavy scenes physically alive across the "
                "standing set's zones — anchor exposition in active physical labor ('Busy Witness' workplace/service "
                "task), move characters to flank or close interpersonal distance on power shifts, use threshold "
                "entrances/exits to punctuate beats, freeze physical business into sudden dead stillness at the "
                "emotional turn, and format any [voice_only] speakers strictly with (O.S.) or (V.O.) cues."
            )
        if world_state.charter.concept_brief:
            cb = world_state.charter.concept_brief
            parts.append(
                f"TONAL & LENS LOCK: equation_hook={cb.get('equation_hook', '')} | "
                f"tone_register={cb.get('tone_register', '')} | "
                f"why_not_generic={cb.get('why_not_generic', '')} "
                "(Preserve this exact tonal/structural lens in every scene; do NOT flatten into generic procedural dialogue.)"
            )
        if plan_dir and (plan_dir / "04_plot_spine_and_subplots.json").exists():
            try:
                spine_data = json.loads((plan_dir / "04_plot_spine_and_subplots.json").read_text(encoding="utf-8"))
                proof_ledger = format_spine_proof_ledger(spine_data)
                if proof_ledger:
                    parts.append(proof_ledger)
            except Exception:
                pass
        if playbooks_dir and Path(playbooks_dir).exists():
            from ..learning.playbooks import ACEPlaybookCurator
            pb_txt = ACEPlaybookCurator(playbooks_dir).render_for_prefix(
                world_state.charter.genre, world_state.charter.tier, narrative_stage
            )
            if pb_txt:
                parts.append(pb_txt)
        return "\n".join(parts)

    def _adjust_scene_length(
        self,
        *,
        scene_id: str,
        scene_fountain: str,
        world_state: WorldState,
        stable_prefix: str,
        min_p: float,
        max_p: float,
        current_pages: float,
        orig_slug: str,
        active_router: ModelRouter,
        purpose: str,
    ) -> str:
        """Single targeted tighten/expand pass to bring a scene inside [min_p, max_p] pages."""
        direction = "TIGHTEN / TRIM" if current_pages > max_p else "EXPAND VISUAL STAGING & SUBTEXT"
        action_rule = (
            f"The scene is {current_pages:.2f} pages (> {max_p:.2f} ceiling). Cut redundant dialogue exchanges, "
            "verbose action prose, and repetitive beats until it lands inside "
            f"{min_p:.2f}-{max_p:.2f} pages WITHOUT losing any plot event, reversal, or clock mark."
            if current_pages > max_p
            else f"The scene is {current_pages:.2f} pages (< {min_p:.2f} floor). Add 1-2 concrete physical/prop "
            f"forensics beats and subtextual exchanges until it lands inside {min_p:.2f}-{max_p:.2f} pages "
            "WITHOUT padding speeches into monologues."
        )
        try:
            resp = active_router.call(
                PromptPacket(
                    stable_prefix=stable_prefix,
                    dynamic_suffix=(
                        f"{direction} PASS for {scene_id} (PRESERVE EXACT SLUGLINE: {orig_slug}).\n"
                        f"{action_rule}\n"
                        "- Preserve every character's voice_fingerprint, exact forensic timestamps, and single heading.\n"
                        "Return ONLY valid Fountain scene text starting with the slugline.\n\n"
                        f"CURRENT SCENE:\n{scene_fountain}"
                    ),
                    purpose=purpose,
                    tier=ModelTier.WORKHORSE.value,
                    response_json=False,
                    temperature=0.45,
                    max_output_tokens=6144,
                    thinking_budget=1024,
                    metadata={
                        "scene_id": scene_id,
                        "original_scene": scene_fountain,
                        "current_pages": current_pages,
                        "min_pages": min_p,
                        "max_pages": max_p,
                    },
                )
            )
        except BudgetExceededError:
            raise
        except Exception as exc:
            logger.warning("[writer] %s failed on %s (%s); keeping prior text", purpose, scene_id, exc)
            return scene_fountain

        raw_out = _strip_markdown_fences(resp.text).strip()
        if not raw_out:
            return scene_fountain
        cand = normalize_scene_fountain(raw_out + "\n", world_state)
        parsed = parse_fountain(cand)
        if not parsed.scenes or not any(el for sc in parsed.scenes for el in sc.elements):
            return scene_fountain
        if not any(sc.slugline is not None for sc in parsed.scenes) and orig_slug:
            cand = f"{orig_slug}\n\n{cand}"
        return cand

    def draft_scene(
        self,
        beat_card: BeatCard,
        transcript: ImprovTranscript,
        world_state: WorldState,
        stable_prefix: str,
        *,
        prior_scene_tail: str = "",
        prior_scene_id: str = "",
        next_beat_card: BeatCard | None = None,
        extra_constraints: list[str] | None = None,
        project_dir: Path | None = None,
        commit_sha: str = "",
        enforce_length_band: bool = True,
    ) -> str:
        tier = ModelTier.FRONTIER.value if beat_card.is_high_stakes else ModelTier.WORKHORSE.value
        norm_slugline = normalize_fountain_slugline(beat_card.slugline)
        on_cam_cids: list[str] = []
        voice_only_cids: list[str] = []
        for cid in beat_card.participating_chars:
            resolved = world_state.entities.resolve_alias(cid)
            rec = world_state.entities.characters.get(resolved) or world_state.entities.characters.get(cid)
            if rec is not None and rec.presence in {"voice_only", "voiceover"}:
                voice_only_cids.append(_display_char_cue(resolved, world_state))
            else:
                on_cam_cids.append(_display_char_cue(resolved if rec else cid, world_state))
        is_solo = len(on_cam_cids) <= 1 and len(voice_only_cids) == 0
        def _fmt_improv_beat(b: Any) -> str:
            cue = _display_char_cue(b.speaker, world_state)
            tactic_tag = f" [tactic={b.internal_tactic}]" if getattr(b, "internal_tactic", "") else ""
            thought_tag = (
                f" [HIDDEN_THOUGHT_DELETE_FROM_SCRIPT: {b.subtext_thought}]"
                if getattr(b, "subtext_thought", "")
                else ""
            )
            return f"{cue}{tactic_tag}{thought_tag}: ({b.action}) {b.utterance}"

        transcript_text = "\n".join(_fmt_improv_beat(b) for b in transcript.beats)
        constraints_txt = "\n".join(f"- {c}" for c in (extra_constraints or []))
        target_eighths = max(4, int(beat_card.target_eighths or 12))
        target_pages = target_eighths / 8.0
        is_ls = world_state.charter.is_limited_series
        if is_ls:
            min_words = max(220, int(target_pages * 200))
            max_words = max(min_words + 110, int(target_pages * 265))
        else:
            min_words = max(160, int(target_pages * 170))
            max_words = max(min_words + 90, int(target_pages * 235))
        ls_pacing_line = (
            "LIMITED-SERIES CHAPTER PACING: Build 2-3 distinct tactical escalations/complications before landing "
            "the chapter's epistemic reversal so this chapter hits its full ~2.0-2.4 page / 2-minute slot.\n"
            if is_ls
            else ""
        )
        summary_line = f"BEAT SUMMARY: {beat_card.summary}\n" if beat_card.summary else ""
        third_thing_line = f"THIRD THING (physical anchor): {beat_card.third_thing}\n" if beat_card.third_thing else ""
        c_plot_line = (
            f"C-PLOT HUMAN RUNNER (preserve this behavioral/petty runner): {beat_card.c_plot_beat}\n"
            if beat_card.c_plot_beat
            else ""
        )
        strand_line = f"PLOT STRAND: {beat_card.plot_strand}\n" if beat_card.plot_strand else ""
        reversal_line = (
            f"EPISTEMIC REVERSAL (MUST LAND AT CHAPTER CLOSE): {beat_card.epistemic_reversal}\n"
            if beat_card.epistemic_reversal
            else ""
        )
        prop_line = f"HERO PROP FOCUS: {beat_card.hero_prop_focus}\n" if beat_card.hero_prop_focus else ""
        vo_line = (
            f"VOICE-ONLY REMOTE SPEAKERS (format with (O.S.) or (V.O.); NEVER place physically in room): {voice_only_cids}\n"
            if voice_only_cids
            else ""
        )
        solo_rule = (
            "9. SOLO SCENE SILENT PASS: Only one character is in the room. Write visual storytelling with ZERO talking-to-self (speak ONLY if an explicit phone/intercom/voice-memo listener is established).\n"
            if is_solo
            else "9. SILENT PASS: Cut any spoken line already communicated by a prop, screen, look, or physical action.\n"
        )
        live_state_txt = format_live_physical_state(world_state)
        live_state_block = (
            "LIVE PHYSICAL & PROP STATE (MUST OBEY — NEVER TELEPORT CHARACTERS ACROSS LOCKED ROOMS OR RE-USE DESTROYED/MOVED PROPS WITHOUT SHOWING HOW):\n"
            f"{live_state_txt}\n"
            if live_state_txt
            else ""
        )
        cast_guard_txt = _format_cast_cap_guard(world_state)
        cast_guard_block = f"{cast_guard_txt}\n" if cast_guard_txt else ""
        prior_tail_block = (
            f"PRIOR SCENE CLOSING ({prior_scene_id or 'PREVIOUS'} — ALREADY HAPPENED ON SCREEN; DO NOT REPLAY ITS CLOSING ACTION, RE-SHRED/RE-SEND PROPS, OR RE-DELIVER ITS FINAL REVEAL):\n"
            f"{prior_scene_tail}\n"
            if prior_scene_tail.strip()
            else ""
        )
        next_scene_block = ""
        if next_beat_card is not None:
            next_scene_block = (
                f"NEXT SCENE BOUNDARY ({next_beat_card.scene_id} — RESERVED FOR THE NEXT CHAPTER; DO NOT STEAL OR PREMATURELY EXECUTE THIS BEAT HERE):\n"
                f"- Slugline: {normalize_fountain_slugline(next_beat_card.slugline)}\n"
                f"- Summary: {next_beat_card.summary}\n"
                + (
                    f"- Reserved Reversal: {next_beat_card.epistemic_reversal}\n"
                    if next_beat_card.epistemic_reversal
                    else ""
                )
            )

        resp = self.router.call(
            PromptPacket(
                stable_prefix=stable_prefix,
                dynamic_suffix=(
                    f"TARGET SCENE: {beat_card.scene_id}\n"
                    f"SLUGLINE: {norm_slugline}\n"
                    "Use this EXACT standard Fountain slugline verbatim (e.g. INT. LOCATION - DAY); do not invent sub-location variants.\n"
                    "Always use human-readable UPPERCASE character cue names (never internal IDs like C_01, CHR-01, or LOC-01); emit ONLY ONE scene heading at the top with no FADE IN: before it.\n"
                    f"VALUE SHIFT: {beat_card.entering_value} -> {beat_card.exiting_value}\n"
                    f"TARGET LENGTH: {target_eighths}/8 pages (~{target_pages:.2f} pages; target {min_words}-{max_words} words, driven by visual staging/subtext — NEVER pad speeches to hit word counts)\n"
                    f"{summary_line}"
                    f"{third_thing_line}"
                    f"{c_plot_line}"
                    f"{strand_line}"
                    f"{prop_line}"
                    f"{reversal_line}"
                    f"{vo_line}"
                    f"{ls_pacing_line}"
                    f"{cast_guard_block}"
                    f"{live_state_block}"
                    f"{prior_tail_block}"
                    f"{next_scene_block}"
                    f"EXTRA CONSTRAINTS:\n{constraints_txt}\n"
                    f"IMPROV TRANSCRIPT (BEAT & SUBTEXT MAP — DELETE 100% OF [HIDDEN_THOUGHT_DELETE_FROM_SCRIPT] TAGS & COGNITIVE VERBS; CONVEY SUBTEXT STRICTLY VIA PLAYABLE PHYSICAL BLOCKING & OBLIQUE SPEECH):\n{transcript_text}\n\n"
                    "SUBTEXT, KINETIC STAGING & DIALOGUE CRAFT RULES:\n"
                    "1. KINETIC BLOCKING & INTERRUPTED ACTION: Stage physical movement across the room's stations/zones anchored in the THIRD THING (active labor, crossing to flank/corner a partner on a power shift, doorway thresholds), and use the sudden STOP/FREEZE of physical business to punctuate the emotional turn.\n"
                    "2. BURY LITERAL INTENT & STRIP THOUGHTS: Delete 100% of [HIDDEN_THOUGHT_DELETE_FROM_SCRIPT] notes and ban unfilmable cognitive verbs ('realizes', 'knows', 'remembers'); if a transcript beat states what a character wants or fears, rewrite it obliquely.\n"
                    "3. Break Q&A tennis: characters deflect with questions, ignore the question to answer tone/detail, lie, or answer with a physical beat.\n"
                    "4. Weaponize exposition: share plot/backstory facts only as ammunition to pressure, deflect, or wound — never neutral briefings.\n"
                    "5. Trim tops & tails & anti-Flanderization: cap normal dialogue blocks at 1-3 screen lines (~35 words); cut preamble openers and summary closers; use AT MOST 1 domain-register word per character in this scene (0 once their facade cracks). Honor each speaker's contraction_policy; never put stage directions inside dialogue blocks.\n"
                    "6. VOICE CONTRAST: Differentiate every character's sentence length, contraction policy, question habit, and forbidden_vocabulary strictly per PERSONA DOSSIERS (never let two characters sound alike in blind transcript checks).\n"
                    "7. CLOCK & PROOF DISCIPLINE: Any spoken or written clock mark, minute delta, or exhibit reference MUST match the IMMUTABLE FORENSIC TIMELINE & PROOF CHAIN verbatim — never invent conflicting timestamps or miscalculate intervals.\n"
                    "8. SCENE-BOUNDARY & PROP HANDOFF: Pick up cleanly AFTER the prior scene's closing beat without replaying its final action, prop destruction, or transmission. Obey LIVE PHYSICAL & PROP STATE (show doors unlocking or props changing hands before using them), and stop cleanly before NEXT SCENE BOUNDARY so you never steal the next chapter's reversal.\n"
                    f"{solo_rule}\n"
                    f"Return valid Fountain scene text starting with the slugline (keeping each action paragraph <= 3 lines; ~{target_pages:.2f} pages)."
                ),
                purpose="writer_scene",
                tier=tier,
                response_json=False,
                temperature=0.72,
                min_p=0.05,
                max_output_tokens=6144,
                thinking_budget=0,
                metadata={
                    "scene_id": beat_card.scene_id,
                    "slugline": norm_slugline,
                    "chars": beat_card.participating_chars,
                },
            )
        )
        fountain_txt = normalize_scene_fountain(_strip_markdown_fences(resp.text).rstrip() + "\n", world_state)
        parsed = parse_fountain(fountain_txt)
        if not any(sc.slugline is not None for sc in parsed.scenes):
            fountain_txt = f"{norm_slugline}\n\n{fountain_txt}"

        if enforce_length_band:
            prov_name = getattr(getattr(self.router, "provider", None), "name", "")
            prov_handlers = getattr(getattr(self.router, "provider", None), "handlers", {}) or {}
            if prov_name != "mock" or "writer_length_adjust" in prov_handlers:
                min_p, max_p = _scene_length_band(beat_card, is_ls)
                cur_pages = _measure_scene_pages(fountain_txt)
                if _band_distance(cur_pages, min_p, max_p) > 0.0:
                    adj_txt = self._adjust_scene_length(
                        scene_id=beat_card.scene_id,
                        scene_fountain=fountain_txt,
                        world_state=world_state,
                        stable_prefix=stable_prefix,
                        min_p=min_p,
                        max_p=max_p,
                        current_pages=cur_pages,
                        orig_slug=norm_slugline,
                        active_router=self.router,
                        purpose="writer_length_adjust",
                    )
                    adj_pages = _measure_scene_pages(adj_txt)
                    if _band_distance(adj_pages, min_p, max_p) < _band_distance(cur_pages, min_p, max_p):
                        logger.info(
                            "[writer] %s draft length adjusted %.2fp -> %.2fp (band %.2f-%.2f)",
                            beat_card.scene_id,
                            cur_pages,
                            adj_pages,
                            min_p,
                            max_p,
                        )
                        fountain_txt = adj_txt

        del commit_sha
        if project_dir is not None:
            scene_path = project_dir / "script" / "scenes" / f"{beat_card.scene_id}.fountain"
            scene_path.parent.mkdir(parents=True, exist_ok=True)
            scene_path.write_text(fountain_txt, encoding="utf-8")
            self.assemble_full_script(project_dir)

        return fountain_txt

    def polish_scene_dialogue(
        self,
        scene_id: str,
        scene_fountain: str,
        beat_card: BeatCard | None,
        world_state: WorldState,
        stable_prefix: str,
        *,
        banned_repeats: list[str] | None = None,
        extra_constraints: list[str] | None = None,
        polish_router: ModelRouter | None = None,
        project_dir: Path | None = None,
        enforce_length_band: bool = True,
        prior_scene_tail: str = "",
        prior_scene_id: str = "",
        next_beat_card: BeatCard | None = None,
    ) -> str:
        """Pass 2: surgical Subtext, Trim Tops/Tails, Oblique Response & Silent Pass rewrite."""
        active_router = polish_router or self.router
        parsed_orig = parse_fountain(scene_fountain)
        orig_slug = ""
        for sc in parsed_orig.scenes:
            if sc.slugline is not None:
                orig_slug = normalize_fountain_slugline(sc.slugline.raw)
                break
        if not orig_slug and beat_card is not None:
            orig_slug = normalize_fountain_slugline(beat_card.slugline)

        if beat_card is not None and beat_card.participating_chars:
            on_cam_n = 0
            vo_n = 0
            for cid in beat_card.participating_chars:
                resolved = world_state.entities.resolve_alias(cid)
                rec = world_state.entities.characters.get(resolved) or world_state.entities.characters.get(cid)
                if rec is not None and rec.presence in {"voice_only", "voiceover"}:
                    vo_n += 1
                else:
                    on_cam_n += 1
            is_solo = on_cam_n <= 1 and vo_n == 0
        else:
            is_solo = len({b.character for sc in parsed_orig.scenes for b in sc.elements if hasattr(b, "character")}) <= 1
        third_thing = beat_card.third_thing if beat_card is not None else ""
        c_plot_beat = beat_card.c_plot_beat if beat_card is not None else ""
        banned_txt = "\n".join(f'- "{p}"' for p in (banned_repeats or []))
        third_thing_block = (
            f"THIRD THING TO ANCHOR SUBTEXT: {third_thing}\n"
            if third_thing
            else (
                "THIRD THING (INVENT IF ABSENT): Anchor the emotional subtext in one grounded, mundane physical "
                "task or prop natural to this room (wiping glasses, pouring stale coffee, fumbling a badge/pen) "
                "so characters talk around the real fault line instead of stating protocol.\n"
            )
        )
        c_plot_block = (
            f"C-PLOT HUMAN RUNNER (PRESERVE & SHARPEN): {c_plot_beat}\n"
            if c_plot_beat
            else ""
        )
        banned_block = (
            f"BANNED OVERUSED PHRASES (rewrite or delete any occurrences):\n{banned_txt}\n"
            if banned_txt
            else ""
        )
        constraints_txt = "\n".join(f"- {c}" for c in (extra_constraints or []) if str(c).strip())
        extra_constraints_block = (
            f"ADDITIONAL CRAFT / VOICE CONSTRAINTS:\n{constraints_txt}\n"
            if constraints_txt
            else ""
        )
        solo_note = (
            "- SILENT PASS (SOLO SCENE): Delete any line spoken aloud to an empty room or narrating a screen/document, and replace it with crisp visual action. Keep spoken lines ONLY if a real phone/intercom/voice-memo listener is explicitly present.\n"
            if is_solo
            else "- SILENT PASS: Cross out any dialogue already shown by props, screens, physical behavior, or a look; let an action beat carry it.\n"
        )
        min_p, max_p = _scene_length_band(beat_card, world_state.charter.is_limited_series)
        length_band_note = ""
        if beat_card is not None:
            t_eighths = max(4, int(beat_card.target_eighths or 12))
            t_pages = t_eighths / 8.0
            length_band_note = (
                f"- LENGTH BAND ({t_eighths}/8 pages = ~{t_pages:.2f} pages; HARD BAND {min_p:.2f}-{max_p:.2f} pages): "
                f"Do NOT compress below {min_p:.2f} pages AND do NOT bloat above {max_p:.2f} pages; "
                "trim verbose dialogue cleanly instead of expanding the scene.\n"
            )
        elif world_state.charter.is_limited_series:
            length_band_note = (
                f"- LENGTH BAND (HARD BAND {min_p:.2f}-{max_p:.2f} pages): "
                f"Keep this chapter strictly between {min_p:.2f} and {max_p:.2f} pages.\n"
            )

        boundary_bits: list[str] = []
        if prior_scene_tail.strip():
            boundary_bits.append(
                f"PRIOR SCENE CLOSING ({prior_scene_id or 'PREVIOUS'} — DO NOT REPLAY):\n{prior_scene_tail.strip()}"
            )
        if next_beat_card is not None:
            boundary_bits.append(
                f"NEXT SCENE RESERVED ({next_beat_card.scene_id} — DO NOT STEAL): "
                f"{next_beat_card.summary}"
                + (
                    f" | Reserved Reversal: {next_beat_card.epistemic_reversal}"
                    if next_beat_card.epistemic_reversal
                    else ""
                )
            )
        boundary_block = (
            "SCENE-BOUNDARY HANDOFF:\n" + "\n".join(boundary_bits) + "\n"
            if boundary_bits
            else ""
        )
        boundary_rule = (
            "- SCENE-BOUNDARY GUARD: Do NOT replay the prior scene's closing action or pull in the next scene's reserved reversal.\n"
            if boundary_bits
            else ""
        )

        try:
            resp = active_router.call(
                PromptPacket(
                    stable_prefix=stable_prefix,
                    dynamic_suffix=(
                        f"DIALOGUE DOCTOR PASS (SUBTEXT, MERGE REDUNDANT Q&A, TRIM & SILENT PASS) for {scene_id}.\n"
                        f"PRESERVE EXACT SLUGLINE: {orig_slug}\n"
                        f"{third_thing_block}"
                        f"{c_plot_block}"
                        f"{banned_block}"
                        f"{extra_constraints_block}"
                        f"{boundary_block}"
                        "Rewrite as a sharp Dialogue Doctor pass — do NOT preserve robotic turns 1-for-1. Preserve ALL plot events, state changes, and participating characters while applying these craft rules:\n"
                        f"{solo_note}"
                        f"{length_band_note}"
                        f"{boundary_rule}"
                        "- VOICE CONTRAST GUARD: Preserve and sharpen each character's distinct syntactic rhythm, voice_fingerprint (contraction_policy, sentence length, question_habit, forbidden_vocabulary), and register from PERSONA DOSSIERS — NEVER homogenize multiple speakers into identical clipped cadence.\n"
                        "- COLLAPSE REDUNDANT Q&A & CHECKLISTS: When a character repeats the same procedural question, approval request, or checklist step multiple times ('timestamps first?', 'enrollment path next?'), merge/cut redundant turns into fewer, sharper escalating exchanges. Real people speak to get something, hide something, or avoid a fight — never to read a protocol aloud.\n"
                        "- BURY ON-THE-NOSE & OBLIQUE MOVES: Replace literal intent, flat exposition, and direct Q&A tennis with oblique responses (`deflect` with a question, `ignore` to answer tone/detail, `lie`, or act silently) or weaponized barbs.\n"
                        "- TRIM TOPS & TAILS: Cut preamble openers ('Restated plainly', 'Here is the thing', 'I am testing whether', 'You are telling me') and closing thesis summaries; tighten speeches > 3 lines down to 1-3 crisp spoken lines (<= 35-40 words).\n"
                        "- 2ND-PERSON DIRECTNESS & HYGIENE: Never refer to someone standing in the room in the 3rd person ('under Mara's credentials' -> 'under your credentials'); preserve each speaker's contraction_policy, fragments, and interruptions; move any leaked 3rd-person stage directions out of dialogue into action blocks.\n"
                        "- CLOCK & PROOF DISCIPLINE: Any spoken or written clock mark, minute delta, or exhibit reference MUST match the IMMUTABLE FORENSIC TIMELINE & PROOF CHAIN verbatim — never invent conflicting timestamps or miscalculate intervals.\n"
                        "- SINGLE HEADING ONLY: Preserve ONLY ONE scene heading (slugline) for this chapter — do NOT insert secondary or CONTINUOUS scene headings mid-chapter.\n"
                        "Return ONLY the revised Fountain scene starting with the slugline (no commentary, no markdown fences).\n\n"
                        f"ORIGINAL SCENE:\n{scene_fountain}"
                    ),
                    purpose="dialogue_polish",
                    tier=ModelTier.WORKHORSE.value,
                    response_json=False,
                    temperature=0.70,
                    min_p=0.05,
                    max_output_tokens=6144,
                    thinking_budget=0,
                    metadata={
                        "scene_id": scene_id,
                        "original_scene": scene_fountain,
                        "is_solo": is_solo,
                        "banned_repeats": list(banned_repeats or []),
                    },
                )
            )
        except BudgetExceededError:
            raise
        except Exception as exc:
            logger.warning(
                "[writer] dialogue_polish failed on %s (%s); keeping original drafted scene",
                scene_id,
                exc,
            )
            return scene_fountain
        raw_out = _strip_markdown_fences(resp.text).strip()
        if not raw_out:
            return scene_fountain

        polished = normalize_scene_fountain(raw_out + "\n", world_state)
        parsed_new = parse_fountain(polished)
        has_content = any(
            el for sc in parsed_new.scenes for el in sc.elements
        )
        if not parsed_new.scenes or not has_content:
            return scene_fountain

        def _strip_leading_slugline(text: str) -> str:
            lines = text.splitlines()
            if lines and _parse_slugline(lines[0], notes=[]) is not None:
                return "\n".join(lines[1:]).strip()
            return text.strip()

        orig_body = _strip_leading_slugline(scene_fountain)
        new_body = _strip_leading_slugline(polished)
        orig_words = re.findall(r"[A-Za-z0-9']+", orig_body)
        new_words = re.findall(r"[A-Za-z0-9']+", new_body)
        non_ws = re.sub(r"\s+", "", new_body)
        alnum_ratio = (sum(1 for c in non_ws if c.isalnum()) / len(non_ws)) if non_ws else 0.0
        if (
            not new_words
            or alnum_ratio < 0.35
            or (len(orig_words) >= 40 and len(new_words) < max(15, int(len(orig_words) * 0.30)))
            or (len(orig_words) >= 80 and len(new_words) > int(len(orig_words) * 2.5))
        ):
            logger.warning(
                "[writer] dialogue_polish produced degenerate output on %s (words %d->%d, alnum_ratio=%.2f); keeping original drafted scene",
                scene_id,
                len(orig_words),
                len(new_words),
                alnum_ratio,
            )
            return scene_fountain

        if not any(sc.slugline is not None for sc in parsed_new.scenes):
            if not orig_slug:
                return scene_fountain
            polished = f"{orig_slug}\n\n{polished}"

        if enforce_length_band:
            orig_pages = _measure_scene_pages(scene_fountain)
            pol_pages = _measure_scene_pages(polished)
            needs_len_retry = pol_pages > max_p or (orig_pages >= min_p and pol_pages < min_p)
            if needs_len_retry:
                cand = self._adjust_scene_length(
                    scene_id=scene_id,
                    scene_fountain=polished,
                    world_state=world_state,
                    stable_prefix=stable_prefix,
                    min_p=min_p,
                    max_p=max_p,
                    current_pages=pol_pages,
                    orig_slug=orig_slug,
                    active_router=active_router,
                    purpose="dialogue_length_adjust",
                )
                cand_pages = _measure_scene_pages(cand)
                best_txt, best_pages = polished, pol_pages
                if _band_distance(cand_pages, min_p, max_p) < _band_distance(best_pages, min_p, max_p):
                    best_txt, best_pages = cand, cand_pages
                if _band_distance(orig_pages, min_p, max_p) < _band_distance(best_pages, min_p, max_p):
                    logger.warning(
                        "[writer] dialogue_polish drifted out of band on %s (orig=%.2fp -> pol=%.2fp -> adj=%.2fp, band=%.2f-%.2f); keeping original draft",
                        scene_id,
                        orig_pages,
                        pol_pages,
                        cand_pages,
                        min_p,
                        max_p,
                    )
                    return scene_fountain
                polished = best_txt

        if project_dir is not None:
            scene_path = project_dir / "script" / "scenes" / f"{scene_id}.fountain"
            scene_path.parent.mkdir(parents=True, exist_ok=True)
            scene_path.write_text(polished, encoding="utf-8")
            self.assemble_full_script(project_dir)

        return polished

    def polish_episode_showrunner(
        self,
        episode_num: int,
        episode_scenes: list[tuple[str, str, BeatCard | None]],
        world_state: WorldState,
        stable_prefix: str,
        *,
        showrunner_router: ModelRouter | None = None,
        prior_episode_summary: str = "",
        prior_episode_tail: str = "",
        next_episode_preview: str = "",
        episode_directives: list[str] | None = None,
        target_episode_pages: tuple[float, float] | None = None,
        total_page_pressure: str = "",
        enforce_length_band: bool = True,
    ) -> dict[str, Any]:
        """Frontier Showrunner whole-episode polish/revision pass across all chapters of one episode."""
        active_router = showrunner_router or self.router
        if not episode_scenes:
            return {
                "episode_num": episode_num,
                "scenes": {},
                "episode_summary": "",
                "before_pages": 0.0,
                "after_pages": 0.0,
                "changed_scenes": [],
                "fallback_scenes": [],
            }

        is_ls = world_state.charter.is_limited_series
        before_ep_pages = round(sum(_measure_scene_pages(txt) for _, txt, _ in episode_scenes), 3)
        ep_min_p, ep_max_p = target_episode_pages or (
            (
                float(world_state.charter.episode_pages_min or 10),
                float(world_state.charter.episode_pages_max or 12),
            )
            if is_ls
            else (8.0, 15.0)
        )

    def _prepare_episode_inputs(
        self,
        episode_scenes: list[tuple[str, str, BeatCard | None]],
        world_state: WorldState,
    ) -> tuple[
        list[str],
        list[dict[str, str]],
        dict[str, tuple[str, BeatCard | None, str]],
        str,
    ]:
        chapter_blocks: list[str] = []
        meta_scenes: list[dict[str, str]] = []
        orig_by_sid: dict[str, tuple[str, BeatCard | None, str]] = {}
        for sid, orig_txt, card in episode_scenes:
            parsed_orig = parse_fountain(orig_txt)
            orig_slug = ""
            for sc in parsed_orig.scenes:
                if sc.slugline is not None:
                    orig_slug = normalize_fountain_slugline(sc.slugline.raw)
                    break
            if not orig_slug and card is not None:
                orig_slug = normalize_fountain_slugline(card.slugline)
            orig_by_sid[sid] = (orig_txt, card, orig_slug)
            meta_scenes.append({"scene_id": sid, "fountain": orig_txt})
            beat_hint = f" | Goal: {card.summary}" if (card is not None and card.summary) else ""
            rev_hint = f" | Turn: {card.epistemic_reversal}" if (card is not None and card.epistemic_reversal) else ""
            c_hint = f" | C-Plot: {card.c_plot_beat}" if (card is not None and card.c_plot_beat) else ""
            prop_hint = f" | Prop: {card.hero_prop_focus}" if (card is not None and card.hero_prop_focus) else ""
            chapter_blocks.append(
                f"=== CHAPTER {sid} (Slugline: {orig_slug}{beat_hint}{rev_hint}{c_hint}{prop_hint}) ===\n{orig_txt.strip()}"
            )

        voice_lines: list[str] = []
        for cid in sorted(world_state.personas):
            d = world_state.personas[cid]
            disp_name = _display_char_cue(cid, world_state)
            fp_summary = format_voice_fingerprint(d.voice_fingerprint)
            fp_clause = f" | voice_fingerprint=[{fp_summary}]" if fp_summary else ""
            rhythm_clause = f"rhythm={d.syntactic_rhythm}" if d.syntactic_rhythm else ""
            if rhythm_clause or fp_clause:
                voice_lines.append(f"- {disp_name}: {rhythm_clause}{fp_clause}")
        voice_block = (
            "CAST VOICE CONTRAST (PRESERVE STRICTLY):\n" + "\n".join(voice_lines) + "\n\n"
            if voice_lines
            else ""
        )
        return chapter_blocks, meta_scenes, orig_by_sid, voice_block

    def _parse_and_validate_episode_scenes(
        self,
        *,
        episode_num: int,
        episode_scenes: list[tuple[str, str, BeatCard | None]],
        orig_by_sid: dict[str, tuple[str, BeatCard | None, str]],
        before_ep_pages: float,
        resp: Any,
        world_state: WorldState,
        stable_prefix: str,
        active_router: ModelRouter,
        enforce_length_band: bool,
        tag: str,
    ) -> dict[str, Any]:
        is_ls = world_state.charter.is_limited_series
        raw_obj: dict[str, Any] = {}
        if isinstance(resp.raw_json, dict):
            raw_obj = resp.raw_json
        elif resp.text:
            try:
                parsed_json = json.loads(_strip_markdown_fences(resp.text))
                if isinstance(parsed_json, dict):
                    raw_obj = parsed_json
            except Exception:
                raw_obj = {}

        ep_summary = str(raw_obj.get("episode_summary") or "").strip()
        returned_by_upper: dict[str, str] = {}
        raw_scenes_val = raw_obj.get("scenes")
        if isinstance(raw_scenes_val, list):
            for item in raw_scenes_val:
                if not isinstance(item, dict):
                    continue
                r_sid = str(item.get("scene_id") or "").strip()
                r_txt = str(item.get("fountain") or item.get("text") or "").strip()
                if r_sid and r_txt:
                    returned_by_upper[r_sid.upper()] = r_txt
        elif isinstance(raw_scenes_val, dict):
            for k, v in raw_scenes_val.items():
                if str(k).strip() and str(v or "").strip():
                    returned_by_upper[str(k).strip().upper()] = str(v).strip()

        final_scenes: dict[str, str] = {}
        changed_scenes: list[str] = []
        fallback_scenes: list[dict[str, str]] = []

        for sid, orig_txt, card in episode_scenes:
            _, _, orig_slug = orig_by_sid[sid]
            cand_raw = returned_by_upper.get(sid.upper())
            if not cand_raw:
                final_scenes[sid] = orig_txt
                fallback_scenes.append({"scene_id": sid, "reason": f"missing_in_{tag}_json"})
                continue

            cand = _strip_markdown_fences(cand_raw).rstrip() + "\n"
            cand = normalize_scene_fountain(cand, world_state)
            parsed_cand = parse_fountain(cand)
            has_content = bool(parsed_cand.scenes and any(el for sc in parsed_cand.scenes for el in sc.elements))
            orig_body = "\n".join(orig_txt.splitlines()[1:])
            new_body = "\n".join(cand.splitlines()[1:])
            orig_words = re.findall(r"[A-Za-z0-9']+", orig_body)
            new_words = re.findall(r"[A-Za-z0-9']+", new_body)
            non_ws = re.sub(r"\s+", "", new_body)
            alnum_ratio = (sum(1 for ch in non_ws if ch.isalnum()) / len(non_ws)) if non_ws else 0.0

            if (
                not has_content
                or not new_words
                or alnum_ratio < 0.35
                or (len(orig_words) >= 40 and len(new_words) < max(15, int(len(orig_words) * 0.25)))
            ):
                logger.warning(
                    "[%s] Degenerate chapter %s (words %d->%d); keeping prior text",
                    tag,
                    sid,
                    len(orig_words),
                    len(new_words),
                )
                final_scenes[sid] = orig_txt
                fallback_scenes.append({"scene_id": sid, "reason": "degenerate_fountain"})
                continue

            if not any(sc.slugline is not None for sc in parsed_cand.scenes) and orig_slug:
                cand = f"{orig_slug}\n\n{cand}"

            if enforce_length_band:
                min_p, max_p = _scene_length_band(card, is_ls)
                cand_pages = _measure_scene_pages(cand)
                if _band_distance(cand_pages, min_p, max_p) > 0.25:
                    adj = self._adjust_scene_length(
                        scene_id=sid,
                        scene_fountain=cand,
                        world_state=world_state,
                        stable_prefix=stable_prefix,
                        min_p=min_p,
                        max_p=max_p,
                        current_pages=cand_pages,
                        orig_slug=orig_slug,
                        active_router=active_router,
                        purpose="dialogue_length_adjust",
                    )
                    adj_pages = _measure_scene_pages(adj)
                    if _band_distance(adj_pages, min_p, max_p) < _band_distance(cand_pages, min_p, max_p):
                        cand = adj

            final_scenes[sid] = cand
            if cand != orig_txt:
                changed_scenes.append(sid)

        after_ep_pages = round(sum(_measure_scene_pages(txt) for txt in final_scenes.values()), 3)
        return {
            "episode_num": episode_num,
            "scenes": final_scenes,
            "episode_summary": ep_summary,
            "before_pages": before_ep_pages,
            "after_pages": after_ep_pages,
            "changed_scenes": changed_scenes,
            "fallback_scenes": fallback_scenes,
        }

    def polish_episode_showrunner(
        self,
        episode_num: int,
        episode_scenes: list[tuple[str, str, BeatCard | None]],
        world_state: WorldState,
        stable_prefix: str,
        *,
        showrunner_router: ModelRouter | None = None,
        prior_episode_summary: str = "",
        prior_episode_tail: str = "",
        next_episode_preview: str = "",
        episode_directives: list[str] | None = None,
        target_episode_pages: tuple[float, float] | None = None,
        total_page_pressure: str = "",
        enforce_length_band: bool = True,
    ) -> dict[str, Any]:
        """Frontier Showrunner whole-episode STRUCTURAL & CONTINUITY polish pass."""
        active_router = showrunner_router or self.router
        if not episode_scenes:
            return {
                "episode_num": episode_num,
                "scenes": {},
                "episode_summary": "",
                "before_pages": 0.0,
                "after_pages": 0.0,
                "changed_scenes": [],
                "fallback_scenes": [],
            }

        is_ls = world_state.charter.is_limited_series
        before_ep_pages = round(sum(_measure_scene_pages(txt) for _, txt, _ in episode_scenes), 3)
        ep_min_p, ep_max_p = target_episode_pages or (
            (
                float(world_state.charter.episode_pages_min or 10),
                float(world_state.charter.episode_pages_max or 12),
            )
            if is_ls
            else (8.0, 15.0)
        )

        chapter_blocks, meta_scenes, orig_by_sid, voice_block = self._prepare_episode_inputs(
            episode_scenes, world_state
        )

        dir_clean = [str(d).strip() for d in (episode_directives or []) if str(d).strip()]
        directives_block = (
            "SPECIFIC EPISODE AUDIT & COVERAGE NOTES TO FIX IN THIS PASS:\n"
            + "\n".join(f"- {d}" for d in dir_clean)
            + "\n\n"
            if dir_clean
            else ""
        )
        prior_block = ""
        if prior_episode_summary.strip() or prior_episode_tail.strip():
            prior_block = "PRIOR EPISODE CONTINUITY (ALREADY HAPPENED — DO NOT REPLAY):\n"
            if prior_episode_summary.strip():
                prior_block += f"- Summary: {prior_episode_summary.strip()}\n"
            if prior_episode_tail.strip():
                prior_block += f"- Closing lines:\n{prior_episode_tail.strip()}\n"
            prior_block += "\n"
        next_block = (
            f"NEXT EPISODE HANDOFF (RESERVED FOR NEXT EPISODE — DO NOT STEAL):\n{next_episode_preview.strip()}\n\n"
            if next_episode_preview.strip()
            else ""
        )
        pressure_line = f"- {total_page_pressure.strip()}\n" if total_page_pressure.strip() else ""
        live_state = format_live_physical_state(world_state)
        state_block = f"TRACKED PHYSICAL & PROP STATE:\n{live_state}\n\n" if live_state else ""
        cast_guard_txt = _format_cast_cap_guard(world_state)
        cast_guard_line = f"- {cast_guard_txt}\n" if cast_guard_txt else ""
        unit_label = "EPISODE" if is_ls else "SEQUENCE"

        resp = active_router.call(
            PromptPacket(
                stable_prefix=stable_prefix,
                dynamic_suffix=(
                    f"SHOWRUNNER STRUCTURAL & CONTINUITY POLISH for {unit_label} {episode_num} "
                    f"({len(episode_scenes)} chapters, current={before_ep_pages:.2f}p, target={ep_min_p:.2f}-{ep_max_p:.2f}p).\n\n"
                    f"{prior_block}"
                    f"{next_block}"
                    f"{directives_block}"
                    f"{state_block}"
                    f"{voice_block}"
                    "STRUCTURAL & CONTINUITY REWRITE MANDATE (LOCK PLOT & CONTINUITY FIRST; DO NOT OVER-STUFF WITH UNRELATED JOKES):\n"
                    "- Treat all chapters in this episode as ONE continuous, causally airtight dramatic unit.\n"
                    "- ZERO REPLAYS OR PROP/ROOM TELEPORTS: Never let Chapter N+1 re-enact Chapter N's closing action, re-shred/re-transmit a prop, move a prop/key/slip without showing how, or teleport anyone across a locked door.\n"
                    "- CANONICAL EXHIBITS, CLOCKS & RULES: Obey SCRIPT COORDINATOR'S CANONICAL EXHIBIT & PROPER-NOUN SHEET, CANONICAL STORY & INSTITUTIONAL RULES, and IMMUTABLE FORENSIC TIMELINE verbatim; remove contradictory statutory sub-clauses or misnumbered boxes/dockets.\n"
                    "- VOICE CONTRAST GUARD: Preserve and sharpen each character's distinct syntactic rhythm and voice_fingerprint from CAST VOICE CONTRAST — NEVER flatten multiple speakers into one uniform Showrunner cadence.\n"
                    "- PRESERVE B/C-PLOT THREADS: Keep each chapter's C-Plot human runner intact (do NOT delete it as off-topic).\n"
                    "- REBALANCE ACROSS CHAPTERS: Cut redundant checklists/re-confirmations and pace cleanly toward the episode's final turn while keeping EVERY chapter's exact `scene_id` and single opening `SLUGLINE` intact.\n"
                    f"- LENGTH DISCIPLINE: Keep the whole {unit_label.lower()} within {ep_min_p:.2f}-{ep_max_p:.2f} pages total (12pt Courier), ~1.8-2.4 pages per chapter.\n"
                    f"{cast_guard_line}"
                    f"{pressure_line}"
                    "\nCHAPTER INPUTS:\n"
                    + "\n\n".join(chapter_blocks)
                    + "\n\nReturn strict JSON ONLY starting immediately with '{' and ending with '}' (ZERO preamble, planning notes, or commentary): "
                    '{"episode_summary": "1-2 sentence handoff summary of ending physical/emotional state", '
                    '"scenes": [{"scene_id": "<EXACT_SID>", "fountain": "<complete Fountain scene starting with its slugline>"}]}.'
                ),
                purpose="showrunner_episode_polish",
                tier=ModelTier.FRONTIER.value,
                response_json=True,
                temperature=0.45,
                min_p=0.05,
                max_output_tokens=16384,
                thinking_budget=2048,
                metadata={
                    "episode_num": episode_num,
                    "episode_scenes": meta_scenes,
                },
            )
        )

        return self._parse_and_validate_episode_scenes(
            episode_num=episode_num,
            episode_scenes=episode_scenes,
            orig_by_sid=orig_by_sid,
            before_ep_pages=before_ep_pages,
            resp=resp,
            world_state=world_state,
            stable_prefix=stable_prefix,
            active_router=active_router,
            enforce_length_band=enforce_length_band,
            tag="showrunner",
        )

    def punchup_episode_dialogue(
        self,
        episode_num: int,
        episode_scenes: list[tuple[str, str, BeatCard | None]],
        world_state: WorldState,
        stable_prefix: str,
        *,
        punchup_router: ModelRouter | None = None,
        table_read_notes: list[str] | None = None,
        target_episode_pages: tuple[float, float] | None = None,
        enforce_length_band: bool = True,
    ) -> dict[str, Any]:
        """Plot-locked Comedy / Subtext / Spoken-Rhythm Punch-Up pass on a structurally locked episode."""
        active_router = punchup_router or self.router
        if not episode_scenes:
            return {
                "episode_num": episode_num,
                "scenes": {},
                "episode_summary": "",
                "before_pages": 0.0,
                "after_pages": 0.0,
                "changed_scenes": [],
                "fallback_scenes": [],
            }

        is_ls = world_state.charter.is_limited_series
        before_ep_pages = round(sum(_measure_scene_pages(txt) for _, txt, _ in episode_scenes), 3)
        ep_min_p, ep_max_p = target_episode_pages or (
            (
                float(world_state.charter.episode_pages_min or 10),
                float(world_state.charter.episode_pages_max or 12),
            )
            if is_ls
            else (8.0, 15.0)
        )
        chapter_blocks, meta_scenes, orig_by_sid, voice_block = self._prepare_episode_inputs(
            episode_scenes, world_state
        )
        tr_clean = [str(n).strip() for n in (table_read_notes or []) if str(n).strip()]
        tr_block = (
            "TABLE-READ SPOKEN RHYTHM FLAGS TO FIX IN THIS PASS:\n"
            + "\n".join(f"- {n}" for n in tr_clean)
            + "\n\n"
            if tr_clean
            else ""
        )
        unit_label = "EPISODE" if is_ls else "SEQUENCE"

        resp = active_router.call(
            PromptPacket(
                stable_prefix=stable_prefix,
                dynamic_suffix=(
                    f"PLOT-LOCKED PUNCH-UP PASS (SUBTEXT, SATIRE, CADENCE & BUTTONS) for {unit_label} {episode_num} "
                    f"({len(episode_scenes)} chapters, current={before_ep_pages:.2f}p, target={ep_min_p:.2f}-{ep_max_p:.2f}p).\n\n"
                    f"{tr_block}"
                    f"{voice_block}"
                    "PLOT-LOCK CONTRACT (STRICT — STRUCTURE IS ALREADY LOCKED):\n"
                    "- DO NOT change sluglines, participating characters, entrance/exit order, prop custody, `canonical_exhibits` IDs/numbers, `forensic_timeline` timestamps, `rule_ledger` facts, or chapter reversals.\n"
                    "PUNCH-UP MANDATE:\n"
                    "- SHARPER SUBTEXT & OBLIQUE TURNS: Replace flat explanatory lines and on-the-nose thesis statements with oblique deflection, status barbed-wire, and character-specific wit.\n"
                    "- HEIGHTEN THE C-PLOT HUMAN RUNNER: Make small petty/behavioral/tactile runners land with specificity and timing.\n"
                    "- SPOKEN PERFORMABILITY: Fix any long multi-clause 'paper prose' sentences so every line reads aloud cleanly in one breath with sharp speaker rhythm contrast.\n"
                    f"- KEEP LENGTH INSIDE {ep_min_p:.2f}-{ep_max_p:.2f} PAGES TOTAL without inflating chapter counts.\n\n"
                    "CHAPTER INPUTS:\n"
                    + "\n\n".join(chapter_blocks)
                    + "\n\nReturn strict JSON ONLY: "
                    '{"episode_summary": "concise episode summary", '
                    '"scenes": [{"scene_id": "<EXACT_SID>", "fountain": "<complete Fountain scene starting with its slugline>"}]}.'
                ),
                purpose="episode_punchup",
                tier=ModelTier.FRONTIER.value,
                response_json=True,
                temperature=0.72,
                min_p=0.05,
                max_output_tokens=16384,
                thinking_budget=0,
                metadata={
                    "episode_num": episode_num,
                    "episode_scenes": meta_scenes,
                },
            )
        )

        return self._parse_and_validate_episode_scenes(
            episode_num=episode_num,
            episode_scenes=episode_scenes,
            orig_by_sid=orig_by_sid,
            before_ep_pages=before_ep_pages,
            resp=resp,
            world_state=world_state,
            stable_prefix=stable_prefix,
            active_router=active_router,
            enforce_length_band=enforce_length_band,
            tag="punchup",
        )

    def shoot_the_silence_episode(
        self,
        episode_num: int,
        episode_scenes: list[tuple[str, str, BeatCard | None]],
        world_state: WorldState,
        stable_prefix: str,
        *,
        director_router: ModelRouter | None = None,
        spoken_button_sids: list[str] | None = None,
        talky_sids: list[str] | None = None,
        target_episode_pages: tuple[float, float] | None = None,
        enforce_length_band: bool = True,
    ) -> dict[str, Any]:
        """Plot-locked Director's 'Shoot the Silence' & Timing-Trim pass (visual buttons over spoken buttons)."""
        active_router = director_router or self.router
        if not episode_scenes:
            return {
                "episode_num": episode_num,
                "scenes": {},
                "episode_summary": "",
                "before_pages": 0.0,
                "after_pages": 0.0,
                "changed_scenes": [],
                "fallback_scenes": [],
            }

        is_ls = world_state.charter.is_limited_series
        before_ep_pages = round(sum(_measure_scene_pages(txt) for _, txt, _ in episode_scenes), 3)
        ep_min_p, ep_max_p = target_episode_pages or (
            (
                float(world_state.charter.episode_pages_min or 10),
                float(world_state.charter.episode_pages_max or 12),
            )
            if is_ls
            else (8.0, 15.0)
        )
        chapter_blocks, meta_scenes, orig_by_sid, voice_block = self._prepare_episode_inputs(
            episode_scenes, world_state
        )
        btn_note = (
            f"CHAPTERS CURRENTLY ENDING ON SPOKEN LINES (CONVERT >= HALF TO VISUAL/PROP/SOUND BUTTONS): {', '.join(spoken_button_sids)}\n"
            if spoken_button_sids
            else ""
        )
        talky_note = (
            f"TALKY CHAPTERS (HIGH DIALOGUE-TO-ACTION RATIO — TRIM & VISUALIZE): {', '.join(talky_sids)}\n"
            if talky_sids
            else ""
        )
        unit_label = "EPISODE" if is_ls else "SEQUENCE"

        resp = active_router.call(
            PromptPacket(
                stable_prefix=stable_prefix,
                dynamic_suffix=(
                    f"DIRECTOR'S 'SHOOT THE SILENCE' & TIMING-TRIM PASS for {unit_label} {episode_num} "
                    f"({len(episode_scenes)} chapters, current={before_ep_pages:.2f}p, target={ep_min_p:.2f}-{ep_max_p:.2f}p).\n\n"
                    f"{btn_note}"
                    f"{talky_note}"
                    f"{voice_block}"
                    "PLOT-LOCK CONTRACT (STRICT):\n"
                    "- DO NOT alter sluglines, participating cast, `canonical_exhibits` IDs/numbers, `forensic_timeline` timestamps, `rule_ledger` facts, or plot revelations.\n"
                    "DIRECTOR MANDATE (BLENDER + AI VIDEO SERIES):\n"
                    "1. ENTER LATE, LEAVE EARLY: Cut arrival/greeting throat-clearing at scene tops and summary/goodbye dialogue at scene tails.\n"
                    "2. SHOOT THE SILENCE (VISUAL BUTTONS OVER SPOKEN BUTTONS): On flagged chapters (so >= 50% of chapters in this episode end on a non-spoken beat), "
                    "cut the final 1-3 spoken lines and replace them with concrete physical blocking, a close-up on the chapter's `Prop` (`hero_prop_focus`) or tracked prop, "
                    "or a diegetic sound cue (an intercom click, a hand hesitating over a keycard, a mag-lock engaging).\n"
                    "3. VISUALIZE EXPOSITION: Wherever an action/reaction shot or screen/prop insert already shows the point, delete the redundant spoken explanation; drive `dialogue_to_action_ratio` <= 1.50 while keeping action paragraphs <= 3 lines.\n"
                    f"4. PAGE DISCIPLINE: Keep the whole {unit_label.lower()} within {ep_min_p:.2f}-{ep_max_p:.2f} pages total.\n\n"
                    "CHAPTER INPUTS:\n"
                    + "\n\n".join(chapter_blocks)
                    + "\n\nReturn strict JSON ONLY: "
                    '{"episode_summary": "concise episode summary", '
                    '"scenes": [{"scene_id": "<EXACT_SID>", "fountain": "<complete Fountain scene starting with its slugline>"}]}.'
                ),
                purpose="director_silence_pass",
                tier=ModelTier.FRONTIER.value,
                response_json=True,
                temperature=0.45,
                max_output_tokens=16384,
                thinking_budget=1024,
                metadata={
                    "episode_num": episode_num,
                    "episode_scenes": meta_scenes,
                },
            )
        )

        return self._parse_and_validate_episode_scenes(
            episode_num=episode_num,
            episode_scenes=episode_scenes,
            orig_by_sid=orig_by_sid,
            before_ep_pages=before_ep_pages,
            resp=resp,
            world_state=world_state,
            stable_prefix=stable_prefix,
            active_router=active_router,
            enforce_length_band=enforce_length_band,
            tag="shoot_silence",
        )

    @staticmethod
    def assemble_full_script(project_dir: Path) -> Path:
        title_path = project_dir / "script" / "title_page.fountain"
        scenes_dir = project_dir / "script" / "scenes"
        parts: list[str] = []
        if title_path.exists():
            parts.append(title_path.read_text(encoding="utf-8").strip())
        if scenes_dir.exists():
            for s_file in sorted(scenes_dir.glob("*.fountain")):
                content = s_file.read_text(encoding="utf-8").strip()
                if content:
                    parts.append(content)
        full_path = project_dir / "script" / "full_script.fountain"
        full_path.write_text("\n\n".join(parts).rstrip() + "\n", encoding="utf-8")
        return full_path
