"""Script verification module for the micro-video script writer.

Runs Logic Critic, Continuity Critic, and Format Critic calls alongside the TypeScript NSS linter
to produce a structured verification report and formatted feedback for self-correction.
"""

import asyncio
import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from schemas import (
    LogicAudit,
    FormatAudit,
    ContinuityAudit,
    CoverageSpec,
    ProductionConstraintsSpec,
    StoryOutline,
)
from agent_config import (
    SINGLE_TURN_BUDGET,
    create_agent_config,
    create_agent,
    inspect_turn_outcome,
)
from system_prompts import LOGIC_CRITIC_PROMPT, FORMAT_CRITIC_PROMPT, CONTINUITY_CRITIC_PROMPT
from genre_prompts import get_logic_critic_prompt, get_continuity_critic_prompt
from runtime_estimator import estimate_script_runtime
from nss_compiler import render_clean_screenplay, resolve_automatic_capability_constraints


@dataclass(frozen=True)
class LintDiagnostic:
    """One diagnostic from the TypeScript NSS linter (`cli.ts lint --json`)."""
    code: str
    severity: str  # 'error' | 'warning'
    entity: str
    line: int
    message: str
    suggestion: str | None = None

    def format(self) -> str:
        tag = "✗" if self.severity == "error" else "⚠"
        sug = f"  (did you mean {self.suggestion}?)" if self.suggestion else ""
        return f"{tag} {self.code} line {self.line}  {self.entity} — {self.message}{sug}"


@dataclass
class VerificationResult:
    """Structured result from a script verification audit."""
    passed: bool
    logic_audit: LogicAudit | None = None
    continuity_audit: ContinuityAudit | None = None
    format_audit: FormatAudit | None = None
    lint_output: str = ""
    lint_passed: bool = True
    summary: str = ""
    issues_for_agent: str = ""
    # Diagnostics located in the deterministically compiled header (not writer-fixable)
    header_lint_diagnostics: list[LintDiagnostic] = field(default_factory=list)
    # Diagnostics located in the writer-authored scene body
    body_lint_diagnostics: list[LintDiagnostic] = field(default_factory=list)
    # Deterministic coverage compliance failures (when == COVERAGE == is present)
    coverage_issues: list[str] = field(default_factory=list)
    # Deterministic exposition, dialogue & prose hygiene issues
    exposition_issues: list[str] = field(default_factory=list)
    # Non-empty when the linter itself could not be executed or its output could not be parsed
    lint_error: str = ""
    # Human-readable report of every finding, for the console log
    report: str = ""

    @property
    def header_lint_errors(self) -> list[LintDiagnostic]:
        return [d for d in self.header_lint_diagnostics if d.severity == "error"]

    @property
    def body_lint_errors(self) -> list[LintDiagnostic]:
        return [d for d in self.body_lint_diagnostics if d.severity == "error"]

    @property
    def has_writer_fixable_failures(self) -> bool:
        """True when a revision by the Screenplay Writer could plausibly fix a failure.

        Header lint errors and linter execution failures are excluded: the writer only
        authors the scene body, so retrying cannot resolve them.
        """
        critics_failed = any(
            audit is not None and not audit.passed
            for audit in (self.logic_audit, self.continuity_audit, self.format_audit)
        )
        return (
            critics_failed
            or bool(self.body_lint_errors)
            or bool(self.coverage_issues)
            or bool(self.exposition_issues)
        )


def count_compiled_header_lines(script_text: str, compiled_header: str | None) -> int:
    """Number of leading script lines that came verbatim from the compiled header (0 if the
    writer replaced the header with its own, in which case header errors are writer-fixable)."""
    if not compiled_header or not compiled_header.strip():
        return 0
    header = compiled_header.strip()
    if script_text.startswith(header):
        return len(header.splitlines())
    header_lines = header.splitlines()
    if header_lines and header_lines[-1].strip().startswith("#"):
        header_without_tag = "\n".join(header_lines[:-1]).rstrip()
        if header_without_tag and script_text.startswith(header_without_tag):
            return len(header_without_tag.splitlines())
    return 0


def split_lint_diagnostics(
    diagnostics: list[LintDiagnostic], header_line_count: int
) -> tuple[list[LintDiagnostic], list[LintDiagnostic]]:
    """Splits diagnostics into (header, body) by 1-based source line."""
    header = [d for d in diagnostics if d.line <= header_line_count]
    body = [d for d in diagnostics if d.line > header_line_count]
    return header, body


def run_nss_linter(draft_path: str, workspace_dir: str, mode: str) -> tuple[bool, list[LintDiagnostic], str]:
    """Runs the TypeScript NSS linter with JSON output.

    Returns:
        (render_ready, diagnostics, lint_error) — lint_error is non-empty if the linter could
        not be executed or produced unparseable output (render_ready is then False).
    """
    catalog_path = os.path.join(workspace_dir, "blender", "standing_sets_catalog.json")
    cmd = ["npx", "tsx", "scripts/generator/cli.ts", "lint", draft_path, "--json"]
    if os.path.exists(catalog_path):
        cmd.extend(["--registry", catalog_path])
    if mode == "draft":
        cmd.append("--draft")

    try:
        res = subprocess.run(
            cmd,
            cwd=workspace_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=15
        )
    except Exception as e:
        return False, [], f"Linter exception: {e}"

    try:
        payload = json.loads(res.stdout)
        diagnostics = [
            LintDiagnostic(
                code=d["code"],
                severity=d["severity"],
                entity=d["entity"],
                line=int(d["line"]),
                message=d["message"],
                suggestion=d.get("suggestion"),
            )
            for d in payload["diagnostics"]
        ]
        return bool(payload["render_ready"]), diagnostics, ""
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as e:
        stderr_tail = (res.stderr or "").strip()[-500:]
        return False, [], f"Unparseable linter output ({e}); exit={res.returncode}; stderr: {stderr_tail}"


def _format_diagnostics(diagnostics: list[LintDiagnostic]) -> str:
    return "\n".join(d.format() for d in diagnostics)


_SHOT_LINE_START_RE = re.compile(
    r"^(?:INSERT\s+SHOT\s*(?:—|--|-|:)\s*)?"
    r"\b(EWS|WS|MWS|MS|MCU|CU|ECU|OTS|POV|INSERT)\b",
    flags=re.IGNORECASE,
)


def parse_coverage_from_boneyard(script_text: str) -> CoverageSpec | None:
    """Extracts a `CoverageSpec` from the `== COVERAGE ==` section of an NSS header if present."""
    boneyard_match = re.search(r"/\\?\*==(.*?)==\\?\*/", script_text, flags=re.DOTALL)
    if not boneyard_match:
        return None
    boneyard = boneyard_match.group(1)
    cov_match = re.search(r"==\s*COVERAGE\s*==\s*\n(.*?)(?:\n==\s*[A-Z_]+\s*==|\Z)", boneyard, flags=re.DOTALL | re.IGNORECASE)
    if not cov_match:
        return None

    fields: dict = {}
    for line in cov_match.group(1).splitlines():
        stripped = line.strip()
        if not stripped or ":" not in stripped:
            continue
        k, v = [p.strip() for p in stripped.split(":", 1)]
        if k == "subject" and v:
            fields["subject"] = v if v.startswith("@") else f"@{v}"
        elif k == "min_shots" and v.isdigit():
            fields["min_shots"] = int(v)
        elif k in ("shot_sizes", "heights", "orientations") and v:
            fields[k] = [item.strip() for item in v.split(",") if item.strip()]

    if not fields:
        return None
    try:
        return CoverageSpec.model_validate(fields)
    except Exception:
        return None


def verify_coverage_compliance(
    script_text: str,
    coverage: CoverageSpec | None = None,
) -> list[str]:
    """Deterministically audits explicit shot callouts in the screenplay body against `== COVERAGE ==`.

    Counts shots, shot sizes, camera heights, and orientations strictly per target subject
    (so prop-only inserts like `ECU on the $WAVEFORM_MONITOR` are never credited to `@DANA`).
    Returns a list of human-readable failure strings (empty if all requirements are met).
    """
    cov = coverage or parse_coverage_from_boneyard(script_text)
    if not cov:
        return []

    body_text = re.split(r"==\\?\*/", script_text, maxsplit=1)[-1]
    target_subject = cov.subject.lstrip("@").upper() if cov.subject else None

    total_shots = 0
    subject_shots = 0
    two_shots_count = 0
    hands_only_violations: list[str] = []
    all_sizes: set[str] = set()
    subject_sizes: set[str] = set()
    subject_heights: set[str] = set()
    subject_orientations: set[str] = set()
    prop_only_sizes: dict[str, list[str]] = {}

    for raw_line in body_text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith(">>") or stripped.startswith("> >") or stripped.startswith("#"):
            continue
        m_start = _SHOT_LINE_START_RE.match(stripped)
        if not m_start:
            continue

        total_shots += 1
        shot_size = m_start.group(1).upper()
        all_sizes.add(shot_size)

        chars_in_line = set(re.findall(r"@([A-Z][A-Z0-9_]*)", stripped))
        if len(chars_in_line) >= 2 or shot_size == "OTS" or re.search(r"\btwo[- ]shot\b", stripped, flags=re.IGNORECASE):
            two_shots_count += 1
        if cov.hands_only_framing and (
            shot_size in ("EWS", "WS")
            or re.search(r"\b(?:face|eyes|headshot|portrait|expression)\b", stripped, flags=re.IGNORECASE)
        ):
            hands_only_violations.append(stripped[:80])

        # Isolate the camera framing clause before the first @CHARACTER or $PROP entity reference
        first_entity = re.search(r"([@$])([A-Z][A-Z0-9_]*)", stripped)
        prefix_clause = stripped[:first_entity.start()].lower() if first_entity else stripped.lower()
        primary_sigil = first_entity.group(1) if first_entity else None
        primary_name = first_entity.group(2).upper() if first_entity else None

        is_insert_prefix = stripped.upper().startswith("INSERT SHOT") or shot_size == "INSERT"
        if is_insert_prefix:
            all_sizes.add("INSERT")
        if target_subject:
            is_target_subject = (
                primary_sigil == "@"
                and primary_name == target_subject
                and not is_insert_prefix
            )
        else:
            is_target_subject = primary_sigil == "@" and not is_insert_prefix

        if not is_target_subject:
            if primary_sigil == "$":
                prop_only_sizes.setdefault(shot_size, []).append(f"${primary_name}")
            continue

        subject_shots += 1
        subject_sizes.add(shot_size)

        # Height extraction from camera prefix
        if re.search(r"\beye[_ ]level\b", prefix_clause):
            subject_heights.add("eye_level")
        elif re.search(r"\blow(?:\s+angle)?\b", prefix_clause):
            subject_heights.add("low")
        elif re.search(r"\bhigh(?:\s+angle)?\b", prefix_clause):
            subject_heights.add("high")
        elif re.search(r"\boverhead\b", prefix_clause):
            subject_heights.add("overhead")
        elif re.search(r"\bdutch\b", prefix_clause):
            subject_heights.add("dutch")

        # Orientation extraction from camera prefix
        if re.search(r"\b(?:three[_ -]quarter[_ -]front(?:al)?|3/4\s+front(?:al)?|3q[_ ]front(?:al)?)\b", prefix_clause):
            subject_orientations.add("three_quarter_front")
        elif re.search(r"\b(?:three[_ -]quarter[_ -]back|3/4\s+back|3q[_ ]back)\b", prefix_clause):
            subject_orientations.add("three_quarter_back")
        elif re.search(r"\bfrontal\b", prefix_clause):
            subject_orientations.add("frontal")
        elif re.search(r"\bprofile\b", prefix_clause):
            subject_orientations.add("profile")
        elif re.search(r"\bback\b", prefix_clause):
            subject_orientations.add("back")

    who = f"@{target_subject}" if target_subject else "on-camera cast"
    issues: list[str] = []

    if cov.min_shots and subject_shots < cov.min_shots:
        prop_count = total_shots - subject_shots
        issues.append(
            f"[COVERAGE_MIN_SHOTS] Required at least {cov.min_shots} shots on {who}, "
            f"but found only {subject_shots} shot(s) on {who} ({total_shots} total explicit shots including {prop_count} prop insert(s)). "
            f"Add {cov.min_shots - subject_shots} more explicit shot callout(s) with '{who}' as the primary subject."
        )

    missing_sizes = [
        s for s in (cov.shot_sizes or [])
        if s not in (all_sizes if s == "INSERT" else subject_sizes)
    ]
    if missing_sizes:
        prop_note = ""
        for ms in missing_sizes:
            if ms in prop_only_sizes:
                props_str = ", ".join(sorted(set(prop_only_sizes[ms])))
                prop_note += f" (Note: {ms} was only used on props [{props_str}], never on {who}!)"
        issues.append(
            f"[COVERAGE_SHOT_SIZES] Missing required shot size(s) on {who}: {', '.join(missing_sizes)}.{prop_note} "
            f"Every required shot_size in == COVERAGE == must appear on {who} (e.g., an ECU on {who}'s eyes or scar)."
        )

    missing_heights = [h for h in (cov.heights or []) if h not in subject_heights]
    if missing_heights:
        issues.append(
            f"[COVERAGE_HEIGHTS] Missing required camera height(s) on {who}: {', '.join(missing_heights)}."
        )

    missing_orientations = [o for o in (cov.orientations or []) if o not in subject_orientations]
    if missing_orientations:
        issues.append(
            f"[COVERAGE_ORIENTATIONS] Missing required subject orientation(s) on {who}: {', '.join(missing_orientations)}."
        )

    if cov.min_two_shots and total_shots > 0 and two_shots_count < cov.min_two_shots:
        issues.append(
            f"[COVERAGE_TWO_SHOTS] Required at least {cov.min_two_shots} two-shots (OTS / two-shot / multi-character WS/MS), "
            f"but found {two_shots_count}."
        )

    if cov.hands_only_framing and hands_only_violations:
        issues.append(
            f"[COVERAGE_HANDS_ONLY] Hands-only framing (C0) forbids wide full-body or face shots, "
            f"but found: '{hands_only_violations[0]}'."
        )

    return issues


_MUTED_SELF_PAREN_RE = re.compile(
    r"\(\s*(?:muted[^)]*|to\s+herself|to\s+himself|under\s+her\s+breath|under\s+his\s+breath)\s*\)",
    flags=re.IGNORECASE,
)
_MATH_EXPOSITION_RE = re.compile(
    r"\b(?:milliseconds?|meters?\s+per\s+second|metres?\s+per\s+second|subtract|network\s+latency|"
    r"harmonic\s+signature|hertz|four[- ]forty|three[- ]forty|fifteen\s+hundred)\b",
    flags=re.IGNORECASE,
)
_MEASUREMENT_TOKEN_RE = re.compile(
    r"\b(?:\d+(?:\.\d+)?|fifteen\s+hundred|five\s+hundred|one[- ]fifty|thirty|three\s+hundred(?:\s+and\s+forty)?|"
    r"three[- ]forty|eight\s+hundred|one\s+hundred(?:\s+and\s+sixty)?)\s*"
    r"(?:milliseconds?|ms|seconds?|meters?\s+per\s+second|metres?\s+per\s+second|m/s|meters?|metres?|kilometers?|km|hertz|hz)\b",
    flags=re.IGNORECASE,
)
_METRIC_DIST_RE = re.compile(r"\b(?:kilometers?|kilometres?|meters?|metres?)\b", flags=re.IGNORECASE)
_IMPERIAL_DIST_RE = re.compile(r"\b(?:miles?|yards?|feet|foot)\b", flags=re.IGNORECASE)


def lint_exposition_and_prose(
    script_text: str,
    test_focus: str = "",
    production_constraints: ProductionConstraintsSpec | None = None,
    coverage: CoverageSpec | None = None,
    outline: StoryOutline | None = None,
    genre_config: dict | None = None,
) -> list[str]:
    """Deterministically lints the screenplay for exposition anti-patterns, prose meta-jargon,
    unit mixing, deus-ex-machina notes, ambiguous prop duplicates, ensemble speaking/framing
    compliance, and production-vs-story contradictions.
    """
    issues: list[str] = []
    parts = re.split(r"==\\?\*/", script_text, maxsplit=1)
    boneyard = parts[0] if len(parts) > 1 else ""
    body = parts[-1]

    # 1. Production-spec vs. story-logic checks (headset covering both ears while hearing room sound; night window reflection)
    closed_headset = re.search(
        r"\b(?:dual[- ]ear\s+over[- ]ear|dual[- ]ear|over[- ]ear(?:\s+broadcast)?\s+headset|"
        r"earcups?\s+covering\s+both\s+ears|covering\s+both\s+ears|over\s+both\s+ears)\b",
        script_text,
        flags=re.IGNORECASE,
    )
    hears_room = re.search(
        r"\b(?:cathedral\s+bells?\s+toll|bells?\s+toll\s+outside|thunder\s+outside|hears?\b.*?\bwindow)\b",
        script_text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if closed_headset and hears_room:
        issues.append(
            f"[PRODUCTION_STORY_CONFLICT] Script specifies '{closed_headset.group(0)}', which blocks direct room sound "
            f"and makes hearing exterior bells/sounds through the window implausible. Use a single-ear headset leaving one ear open."
        )

    forbids_reflections = bool(
        re.search(r"\b(?:no\s+reflections?|zero\s+reflections?|never\s+reflect)\b", script_text, flags=re.IGNORECASE)
        or (production_constraints and production_constraints.no_night_window_reflections)
    )
    opens_blinds_at_night = re.search(
        r"\b(?:blinds\s+are\s+open|opens?\s+the\s+(?:venetian\s+)?blinds|parts?\s+the\s+blinds\s+wide)\b",
        body,
        flags=re.IGNORECASE,
    )
    if forbids_reflections and opens_blinds_at_night:
        issues.append(
            f"[PRODUCTION_STORY_CONFLICT] Action opens the blinds at night ('{opens_blinds_at_night.group(0)}'), "
            f"turning the lit room's window glass into a mirror and violating the no-reflections constraint."
        )

    # 2. Parse body into dialogue vs action lines (plus turn-level grouping per speaker)
    body_lines = body.splitlines()
    in_dialogue = False
    current_speaker = ""
    current_part_for_dlg = 1
    last_paren = ""
    dialogue_lines: list[tuple[int, str, str]] = []  # (line_no, parenthetical, text)
    dialogue_turns: list[tuple[int, int, str, list[str]]] = []  # (line_no, part_no, speaker, lines)
    action_lines: list[tuple[int, str]] = []

    header_offset = script_text[:script_text.find(body)].count("\n") if body in script_text else 0

    for idx, raw_line in enumerate(body_lines, start=header_offset + 1):
        stripped = raw_line.strip()
        if not stripped:
            in_dialogue = False
            current_speaker = ""
            last_paren = ""
            continue
        if stripped.startswith(">>") or stripped.startswith("> >") or stripped == "blocking:" or raw_line.startswith("    "):
            m_p = re.search(r"\bpart\s*:\s*(\d+)\b", stripped, flags=re.IGNORECASE)
            if (stripped.startswith(">>") or stripped.startswith("> >")) and m_p:
                current_part_for_dlg = int(m_p.group(1))
            in_dialogue = False
            current_speaker = ""
            continue
        if stripped.startswith("#"):
            in_dialogue = False
            current_speaker = ""
            continue
        # Dialogue cue
        if re.match(r"^[A-Z][A-Z0-9_ ]*(?:\s*\([^)]+\))?$", stripped) and stripped not in ("FADE OUT.", "CUT."):
            in_dialogue = True
            current_speaker = re.sub(r"\s*\([^)]+\)$", "", stripped).strip().replace(" ", "_")
            last_paren = ""
            dialogue_turns.append((idx, current_part_for_dlg, current_speaker, []))
            continue
        if in_dialogue and stripped.startswith("(") and stripped.endswith(")"):
            last_paren = stripped
            continue
        if in_dialogue:
            dialogue_lines.append((idx, last_paren, stripped))
            if dialogue_turns:
                dialogue_turns[-1][3].append(stripped)
        else:
            action_lines.append((idx, stripped))

    # 3. Check muted self-narration and number recaps in dialogue
    has_metric = False
    has_imperial = False
    for line_no, paren, dtext in dialogue_lines:
        if _METRIC_DIST_RE.search(dtext):
            has_metric = True
        if _IMPERIAL_DIST_RE.search(dtext):
            has_imperial = True

        if paren and _MUTED_SELF_PAREN_RE.search(paren):
            word_count = len(dtext.split())
            if _MATH_EXPOSITION_RE.search(dtext) or word_count > 10:
                issues.append(
                    f"[EXPOSITION_MUTED_NARRATION] Line {line_no}: Character speaks math/exposition aloud to themselves "
                    f"while muted ({paren}: \"{dtext[:80]}...\"). Do not use muted self-talk to narrate calculations or plot to the audience."
                )

        measurements = _MEASUREMENT_TOKEN_RE.findall(dtext)
        if len(measurements) >= 3:
            issues.append(
                f"[EXPOSITION_NUMBER_RECAP] Line {line_no}: Dialogue line recites {len(measurements)} technical measurements/numbers "
                f"({', '.join(measurements[:4])}). Show the mechanism once in intuitive terms and never recap a log of numbers in dialogue."
            )

    if has_metric and has_imperial:
        issues.append(
            "[PROSE_MIXED_UNITS] Spoken dialogue mixes metric ('kilometers'/'meters') and imperial ('miles'/'feet') units. "
            "Use consistent audience-localized units (miles, blocks, counting seconds like lightning and thunder)."
        )

    # 4. Check action prose for pipeline meta-jargon ("Z-axis", raw Kelvin values)
    z_axis_lines = [str(ln) for ln, text in action_lines if re.search(r"\bz[- ]axis\b", text, flags=re.IGNORECASE)]
    if z_axis_lines:
        issues.append(
            f"[PROSE_META_JARGON] Action lines ({', '.join(z_axis_lines)}) contain literal 'Z-axis' camera jargon. "
            f"Describe physical movement between zones naturally without writing 'along the Z-axis'."
        )

    kelvin_lines = [str(ln) for ln, text in action_lines if re.search(r"\b\d{4}K\b", text)]
    if kelvin_lines:
        issues.append(
            f"[PROSE_META_JARGON] Action lines ({', '.join(kelvin_lines)}) contain raw Kelvin temperature tags (e.g. '3200K'). "
            f"Keep Kelvin specs in the SETS boneyard and describe light cinematically in the prose."
        )

    # 5. Check for magic database/archive readouts on an analog/audio waveform monitor
    magic_readout_lines = [
        str(ln)
        for ln, text in action_lines
        if re.search(r"waveform|oscilloscope", text, flags=re.IGNORECASE)
        and re.search(r"\b(?:archive\s+hash|hash\s+stamp|database\s+match|voicemail\s+metadata|file\s+header)\b", text, flags=re.IGNORECASE)
    ]
    if magic_readout_lines:
        issues.append(
            f"[PROSE_MAGIC_FORENSICS] Action lines ({', '.join(magic_readout_lines)}) attribute magic database/hash-stamp text "
            f"to an audio waveform monitor. Prove a recording acoustically (e.g. the live hourly bell cutting out during the spliced hostage clip or a repeating waveform loop seam)."
        )

    # 6. Check for skipped hourly bell in 4-hour bell progressions (6, 7, 8, 9 o'clock)
    has_6 = bool(re.search(r"\b(?:six\s+o'clock|6:00\s*PM)\b", body, flags=re.IGNORECASE))
    has_7 = bool(re.search(r"\b(?:seven\s+o'clock|7:00\s*PM)\b", body, flags=re.IGNORECASE))
    has_8 = bool(re.search(r"\b(?:eight\s+o'clock|8:00\s*PM)\b", body, flags=re.IGNORECASE))
    has_9 = bool(re.search(r"\b(?:nine\s+o'clock|9:00\s*PM)\b", body, flags=re.IGNORECASE))
    if has_6 and has_7 and has_9 and not has_8:
        issues.append(
            "[TIMELINE_MISSING_BELL] The screenplay body rings the 6:00, 7:00, and 9:00 bells but skips the 8:00 (eight o'clock) bell in Part 3. "
            "Every hourly bell across the four-hour span must occur on the page."
        )

    # 7. Check for deus-ex-machina margin notes/inscriptions from absent/dead parties announcing the solution
    for ln, d_or_a in [(ln, t) for ln, _, t in dialogue_lines] + action_lines:
        if re.search(
            r"\b(?:margin\s+note|father's\s+note|dad's\s+note|handwritten\s+note)\s*:\s*[\"']?\s*if\s+[a-z]+\s+sits\b.*?\bcheck\s+the\b",
            d_or_a,
            flags=re.IGNORECASE,
        ):
            issues.append(
                f"[DEUS_EX_MACHINA_NOTE] Line {ln}: A note from an absent/deceased party states the solution outright (\"{d_or_a[:90]}...\"). "
                f"The protagonist must earn the deduction from physical evidence rather than reading an explicit answer note aloud."
            )

    # 8. Check for ambiguous generic vs specific prop IDs in == PROPS == (e.g. $PEN alongside $FOUNTAIN_PEN)
    props_sec = re.search(r"==\s*PROPS\s*==\s*\n(.*?)(?:\n==\s*[A-Z_]+\s*==|\Z)", boneyard, flags=re.DOTALL)
    if props_sec:
        declared_props = re.findall(r"^\$([A-Z][A-Z0-9_]*)\s*:", props_sec.group(1), flags=re.MULTILINE)
        generic_singles = {p for p in declared_props if "_" not in p}
        for gp in sorted(generic_singles):
            compounds = [cp for cp in declared_props if cp != gp and cp.endswith(f"_{gp}")]
            if compounds:
                issues.append(
                    f"[PROP_AMBIGUOUS_DUPLICATE] == PROPS == declares both generic '${gp}' and specific "
                    f"{', '.join('$' + c for c in compounds)}, which confuses readers in the clean screenplay layer. "
                    f"Give '${gp}' a distinct qualifier (e.g. '$SIGNING_{gp}' or '$BALLPOINT_{gp}')."
                )

    # 9. Check speaking & multi-character framing invariants from structured production_constraints/coverage or test_focus
    tf_lower = (test_focus or "").lower()
    require_all_speak = bool(
        (production_constraints and production_constraints.all_on_camera_speak_per_part)
        or "every character speaks in every part" in tf_lower
        or "both characters speak in every part" in tf_lower
    )
    if require_all_speak:
        cast_sec = re.search(r"==\s*CAST\s*==\s*\n(.*?)(?:\n==\s*[A-Z_]+\s*==|\Z)", boneyard, flags=re.DOTALL)
        on_cam_cast: list[str] = []
        if cast_sec:
            cur_c: str | None = None
            cur_pres = "on_camera"
            for cline in cast_sec.group(1).splitlines():
                cstrip = cline.strip()
                m_c = re.match(r"^@([A-Z][A-Z0-9_]*)$", cstrip)
                if m_c:
                    if cur_c and cur_pres not in ("voice_only", "flashback_only", "host"):
                        on_cam_cast.append(cur_c)
                    cur_c = m_c.group(1)
                    cur_pres = "on_camera"
                elif cstrip.startswith("presence:"):
                    cur_pres = cstrip.split(":", 1)[1].strip().lower()
            if cur_c and cur_pres not in ("voice_only", "flashback_only", "host"):
                on_cam_cast.append(cur_c)
        if on_cam_cast:
            cur_part: int | None = None
            speakers_by_part: dict[int, set[str]] = {}
            for raw_line in body_lines:
                stripped = raw_line.strip()
                m_part = re.search(r"\bpart\s*:\s*(\d+)\b", stripped, flags=re.IGNORECASE)
                if (stripped.startswith(">>") or stripped.startswith("> >")) and m_part:
                    cur_part = int(m_part.group(1))
                    speakers_by_part.setdefault(cur_part, set())
                    continue
                if cur_part is not None and re.match(r"^[A-Z][A-Z0-9_ ]*(?:\s*\([^)]+\))?$", stripped) and stripped not in ("FADE OUT.", "CUT."):
                    cue_name = re.sub(r"\s*\([^)]+\)$", "", stripped).strip().replace(" ", "_")
                    speakers_by_part[cur_part].add(cue_name)
            for p_num in sorted(speakers_by_part):
                missing_spk = [f"@{c}" for c in on_cam_cast if c not in speakers_by_part[p_num]]
                if missing_spk:
                    issues.append(
                        f"[CAST_SPEAKING_COVERAGE] Part {p_num} is missing spoken dialogue from {', '.join(missing_spk)} "
                        f"(production constraints require every on-camera character to speak in every part)."
                    )

    require_ensemble_group_framing = bool(
        (coverage and coverage.min_group_shot_ratio and coverage.min_group_shot_ratio >= 0.5)
        or (production_constraints and "C4" in (production_constraints.active_axes or []))
        or "at least half the shots hold three or four" in tf_lower
    )
    if require_ensemble_group_framing:
        non_insert_shots = 0
        group_3plus_shots = 0
        for _, al_text in action_lines:
            m_s = _SHOT_LINE_START_RE.match(al_text)
            if not m_s:
                continue
            s_size = m_s.group(1).upper()
            if s_size == "INSERT" or al_text.upper().startswith("INSERT SHOT"):
                continue
            non_insert_shots += 1
            chars_in_shot = set(re.findall(r"@([A-Z][A-Z0-9_]*)", al_text))
            has_group_tag = bool(re.search(r"\b(?:three[- ]shot|four[- ]shot|master)\b", al_text, flags=re.IGNORECASE))
            if len(chars_in_shot) >= 3 or has_group_tag:
                group_3plus_shots += 1
        if non_insert_shots > 0 and group_3plus_shots * 2 < non_insert_shots:
            issues.append(
                f"[ENSEMBLE_GROUP_FRAMING] Only {group_3plus_shots}/{non_insert_shots} non-insert shots hold 3 or 4 characters in frame "
                f"(ensemble framing requires at least half the shots to hold three or four characters at once: wide master, three-shots across the table, or OTS with two characters in background)."
            )

    require_direction_mirroring = bool(
        (production_constraints and production_constraints.mirror_direction_of_travel)
        or (coverage and coverage.mirror_direction_of_travel)
        or "reverse angles mirror it correctly" in tf_lower
        or "direction of travel stays consistent" in tf_lower
    )
    if require_direction_mirroring:
        has_ltr = bool(re.search(r"\bleft[- ]to[- ]right\b", body, flags=re.IGNORECASE))
        has_rtl = bool(re.search(r"\bright[- ]to[- ]left\b", body, flags=re.IGNORECASE))
        if not (has_ltr and has_rtl):
            issues.append(
                "[DIRECTION_MIRRORING_MISSING] Production constraints require consistent direction of travel where reverse angles mirror window motion correctly. "
                "Explicitly state both screen-direction vectors in action/shot lines (e.g., tunnel walls streaming 'left-to-right' behind the west-bench subject and mirroring 'right-to-left' behind the grab-pole subject on reverse angles)."
            )

    # 9b. Multi-set count & per-part set transition checks when multiple sets are required
    require_three_sets = bool(
        (production_constraints and (production_constraints.min_sets or 0) >= 3)
        or "three distinct sets" in tf_lower
        or "3 distinct sets" in tf_lower
    )
    if require_three_sets:
        sets_sec = re.search(r"==\s*SETS\s*==\s*\n(.*?)(?:\n==\s*[A-Z_]+\s*==|\Z)", boneyard, flags=re.DOTALL)
        declared_set_tags = re.findall(r"^#([A-Z][A-Z0-9_]*)$", sets_sec.group(1) if sets_sec else "", flags=re.MULTILINE)
        body_set_tags = set(re.findall(r"^#([A-Z][A-Z0-9_]*)\b", body, flags=re.MULTILINE))
        if len(declared_set_tags) < 3 or len(body_set_tags) < 3:
            issues.append(
                f"[MULTI_SET_MISSING] Production constraints require three distinct sets, but == SETS == declares {len(declared_set_tags)} set(s) "
                f"and the screenplay body transitions across {len(body_set_tags)} `#SET_TAG` heading(s). "
                f"Declare all 3 sets in == SETS == and use explicit `#SET_TAG` headings when switching sets."
            )

    require_two_sets_per_part = bool(
        (production_constraints and (production_constraints.min_sets_per_part or 0) >= 2)
        or "every part visits at least two sets" in tf_lower
    )
    if require_two_sets_per_part:
        current_set: str | None = None
        current_part: int | None = None
        sets_by_part: dict[int, set[str]] = {}
        pending_set_before_beat: str | None = None
        for raw_line in body_lines:
            stripped = raw_line.strip()
            m_set_line = re.match(r"^#([A-Z][A-Z0-9_]*)\b", stripped)
            if m_set_line:
                current_set = m_set_line.group(1)
                pending_set_before_beat = current_set
                continue
            m_part = re.search(r"\bpart\s*:\s*(\d+)\b", stripped, flags=re.IGNORECASE)
            if (stripped.startswith(">>") or stripped.startswith("> >")) and m_part:
                current_part = int(m_part.group(1))
                sets_by_part.setdefault(current_part, set())
                active_set = pending_set_before_beat or current_set
                if active_set:
                    sets_by_part[current_part].add(active_set)
                pending_set_before_beat = None
        for p_num in sorted(sets_by_part):
            if len(sets_by_part[p_num]) < 2:
                visited_str = ", ".join(f"#{s}" for s in sorted(sets_by_part[p_num])) or "none"
                issues.append(
                    f"[MULTI_SET_PER_PART] Part {p_num} only visits {len(sets_by_part[p_num])} set ({visited_str}), "
                    f"but TEST FOCUS requires every part to visit at least two distinct sets. "
                    f"Insert explicit `#SET_TAG` scene headings before `>>` beats when transitioning between sets."
                )

    # 9c. Unused declared motifs in == MOTIFS ==
    motifs_sec = re.search(r"==\s*MOTIFS\s*==\s*\n(.*?)(?:\n==\s*[A-Z_]+\s*==|\Z)", boneyard, flags=re.DOTALL)
    if motifs_sec:
        declared_motifs = re.findall(r"^&([A-Z][A-Z0-9_]*)$", motifs_sec.group(1), flags=re.MULTILINE)
        unused_motifs = [f"&{m}" for m in declared_motifs if not re.search(rf"&{re.escape(m)}\b", body)]
        if unused_motifs:
            issues.append(
                f"[UNUSED_DECLARED_MOTIF] == MOTIFS == declares {', '.join(unused_motifs)} which are never referenced in the screenplay body. "
                f"Either reference them in action lines or omit unused motifs."
            )

    # 9d. Contrived "hung the frame on the wall without ever looking at it" dialogue/action excuse
    for ln, d_or_a in [(ln, t) for ln, _, t in dialogue_lines] + action_lines:
        if re.search(
            r"\b(?:hung\s+the\s+frame\s+on\s+the\s+wall\s+without\s+looking|"
            r"never\s+looks?\s+up\s+at\s+the\s+\$[A-Z0-9_]+\s+mounted\s+plainly)\b",
            d_or_a,
            flags=re.IGNORECASE,
        ):
            issues.append(
                f"[CONTRIVED_BLINDNESS_EXCUSE] Line {ln}: Character claims to have hung a photo in plain view on their own wall for years without ever looking at it. "
                f"Give a natural physical reason why the photo wasn't seen until Part 3 (e.g., the photo side of the hinged/double-sided frame was folded or turned to the wall after the funeral, or covered by pinned shift-shortage slips)."
            )

    # 10. Check for unmotivated 3+ compass flips of `a_side` on a stationary `axis: A<->B`
    axis_sides: dict[str, set[str]] = {}
    has_zone_transition = bool(re.search(r"\{[a-z0-9_]+\}\s*->\s*\{[a-z0-9_]+\}", body))
    if not has_zone_transition:
        for raw_line in body_lines:
            stripped = raw_line.strip()
            if stripped.startswith(">>") or stripped.startswith("> >"):
                m_ax = re.search(r"\baxis\s*:\s*([A-Z0-9_<>\-]+)", stripped)
                m_as = re.search(r"\ba_side\s*:\s*([a-z]+)", stripped, flags=re.IGNORECASE)
                if m_ax and m_as:
                    axis_sides.setdefault(m_ax.group(1), set()).add(m_as.group(1).lower())
        for ax_name, sides in axis_sides.items():
            if len(sides) >= 3:
                issues.append(
                    f"[AXIS_SIDE_FLIP] Beats on stationary axis '{ax_name}' flip `a_side` across {len(sides)} compass directions ({', '.join(sorted(sides))}) "
                    f"despite zero character zone transitions. Lock `a_side` to one consistent side of the 180-degree line (e.g., `a_side: north`)."
                )

    # 11. Subtext & Natural Dialogue Hygiene (thesis leaks, colleague insider exposition, monologue bloat)
    unspoken_ngrams: list[tuple[int, str]] = []
    char_word_caps: dict[str, int] = {}
    char_forbidden_phrases: dict[str, list[str]] = {}
    if outline:
        for p in outline.parts or []:
            ut = (getattr(p, "unspoken_truth", "") or "").strip()
            if ut:
                ut_words = re.findall(r"[a-z0-9']+", ut.lower())
                for i in range(max(0, len(ut_words) - 4)):
                    window = ut_words[i : i + 5]
                    if sum(1 for w in window if len(w) >= 4) >= 3:
                        unspoken_ngrams.append((p.part_number, " ".join(window)))
        for ch in outline.characters or []:
            vc = getattr(ch, "voice_constraints", None)
            if not vc:
                continue
            raw_cname = ch.name.lstrip("@").strip()
            keys = {
                re.sub(r"[^A-Z0-9_]", "_", raw_cname.upper()).strip("_"),
            }
            if raw_cname:
                keys.add(re.sub(r"[^A-Z0-9_]", "_", raw_cname.split()[0].upper()).strip("_"))
            for k in keys:
                if k:
                    if getattr(vc, "max_words_per_turn", None):
                        char_word_caps[k] = int(vc.max_words_per_turn)
                    tics = getattr(vc, "forbidden_tics", None)
                    if tics:
                        char_forbidden_phrases[k] = [fp.strip() for fp in tics if fp and fp.strip()]

    insider_expo_re = re.compile(
        r"\b(?:as\s+you\s+(?:both\s+|all\s+|well\s+|already\s+)?know\b|"
        r"declined\s+to\s+retain\s+me\s+so\s+I(?:'d|\s+would)\s+stay\s+conflict[- ]free\b|"
        r"(?:under|pursuant\s+to)\s+(?:bureau|agency|department|company)\s+(?:protocol|regulation|statute)s?\b.*?\b(?:Form\s+[A-Z]{1,4}-\d+|Section\s+\d+)\b|"
        r"Form\s+[A-Z]{1,4}-\d+\b.*?\b(?:which\s+means|proves\s+that|under\s+bureau\s+protocol)\b)",
        flags=re.IGNORECASE,
    )
    leaked_lines_seen: set[int] = set()
    for line_no, _, dtext in dialogue_lines:
        if insider_expo_re.search(dtext):
            issues.append(
                f"[DIALOGUE_INSIDER_EXPOSITION] Line {line_no}: Dialogue uses stiff colleague 'As You Know, Bob' recap or legalistic patch-speak "
                f"(\"{dtext[:85]}...\"). Dramatize friction through natural human behavior instead of explaining shared workplace protocols or legal disclaimers aloud."
            )
        if unspoken_ngrams and line_no not in leaked_lines_seen:
            norm_dtext = " ".join(re.findall(r"[a-z0-9']+", dtext.lower()))
            for p_num, ngram in unspoken_ngrams:
                if ngram in norm_dtext:
                    leaked_lines_seen.add(line_no)
                    issues.append(
                        f"[DIALOGUE_THESIS_LEAK] Line {line_no}: Character speaks Part {p_num}'s `unspoken_truth` almost verbatim ('{ngram}'). "
                        f"Keep the emotional truth unspoken beneath the `surface_proxy`."
                    )
                    break

    for turn_ln, _, spk, tlines in dialogue_turns:
        if not tlines:
            continue
        turn_text = " ".join(tlines)
        turn_words = len(turn_text.split())
        cap = char_word_caps.get(spk)
        if cap and turn_words > max(int(cap * 2.2), 55):
            issues.append(
                f"[DIALOGUE_MONOLOGUE_BLOAT] Line {turn_ln}: @{spk} speaks {turn_words} words in a single uninterrupted turn "
                f"(character voice cap is {cap} words/turn). Break up speeches with interruptions, reactions, or physical action."
            )
        for fp in char_forbidden_phrases.get(spk, []):
            if fp.lower() in turn_text.lower():
                issues.append(
                    f"[DIALOGUE_FORBIDDEN_PHRASE] Line {turn_ln}: @{spk} uses forbidden cliché/phrase '{fp}' from `voice_constraints`."
                )

    # 12. Runtime Budget & Diegetic Countdown Clock Alignment
    if genre_config:
        struct = genre_config.get("structure") or {}
        struct_parts = struct.get("parts")
        target_total = 0.0
        if isinstance(struct_parts, list):
            target_total = sum(
                float(p.get("target_seconds", 0) or 0)
                for p in struct_parts
                if isinstance(p, dict)
            )
        elif (
            isinstance(struct_parts, (int, float))
            and not isinstance(struct_parts, bool)
            and struct.get("target_duration_per_part_seconds")
        ):
            target_total = float(struct_parts) * float(struct["target_duration_per_part_seconds"])
        if target_total <= 0 and struct.get("total_duration_minutes"):
            target_total = float(struct["total_duration_minutes"]) * 60.0
        if target_total <= 0 and genre_config.get("target_seconds"):
            target_total = float(genre_config["target_seconds"])
        if target_total > 0:
            est = estimate_script_runtime(script_text)
            budget_cap = min(600.0, max(target_total * 1.65, target_total + 90.0))
            if est.total_seconds > budget_cap:
                issues.append(
                    f"[RUNTIME_BUDGET_OVERRUN] Estimated runtime is {est.total_seconds:.0f}s (~{est.total_seconds / 60.0:.1f}m), "
                    f"exceeding the genre runtime ceiling of {budget_cap:.0f}s (target {target_total:.0f}s). "
                    f"Trim redundant dialogue beats and shot padding so the short stays tight."
                )
            minute_map = {"two": 120, "2": 120, "three": 180, "3": 180, "four": 240, "4": 240, "five": 300, "5": 300}
            for turn_ln, part_no, _, tlines in dialogue_turns:
                if part_no != 1 or not tlines:
                    continue
                m_clk = re.search(
                    r"\b(two|three|four|five|2|3|4|5)\s+minutes?\s+(?:left|until|before|remaining)\b",
                    " ".join(tlines),
                    flags=re.IGNORECASE,
                )
                if m_clk:
                    stated_sec = minute_map[m_clk.group(1).lower()]
                    if est.total_seconds > stated_sec + 90.0:
                        issues.append(
                            f"[DIEGETIC_CLOCK_MISMATCH] Line {turn_ln}: Part 1 dialogue announces '{m_clk.group(0)}' ({stated_sec}s), "
                            f"but the continuous scene's estimated runtime is {est.total_seconds:.0f}s. Align the spoken countdown or trim the scene."
                        )
                    break

    return issues


def _collect_issue_sections(
    logic: LogicAudit | None,
    continuity: ContinuityAudit | None,
    fmt: FormatAudit | None,
    lint_out: str,
    lint_passed: bool,
    coverage_issues: list[str] | None = None,
    exposition_issues: list[str] | None = None,
) -> list[str]:
    """Consolidates logic, continuity, format, coverage, exposition, and lint issues into report lines."""
    issues = []

    # 1. Lint Errors / Warnings
    if not lint_passed:
        issues.append("=== NSS LINTER ERRORS & DIAGNOSTICS (CRITICAL) ===")
        issues.append(lint_out)
        issues.append("")

    # 1b. Deterministic Camera Coverage Issues (when == COVERAGE == is active)
    if coverage_issues:
        issues.append("=== DETERMINISTIC CAMERA COVERAGE REQUIREMENTS (CRITICAL) ===")
        for ci in coverage_issues:
            issues.append(f"- [FAIL] {ci}")
        issues.append("")

    # 1c. Deterministic Exposition, Dialogue & Prose Hygiene Issues
    if exposition_issues:
        issues.append("=== DETERMINISTIC EXPOSITION & PROSE HYGIENE ISSUES ===")
        for ei in exposition_issues:
            issues.append(f"- [FAIL] {ei}")
        issues.append("")

    # 2. Logic Critic Issues (Timeline integrity, causal exclusivity, physical plausibility, dramatic turns, subtext)
    if logic:
        logic_issues = []
        if logic.fair_play.status in ("FAIL", "WARN"):
            logic_issues.append(f"- [{logic.fair_play.status}] Fair Play: {logic.fair_play.details}")
        if logic.plausibility.status in ("FAIL", "WARN"):
            logic_issues.append(f"- [{logic.plausibility.status}] Physical Plausibility: {logic.plausibility.details}")
        if hasattr(logic, "timeline_integrity") and logic.timeline_integrity.status in ("FAIL", "WARN"):
            logic_issues.append(f"- [{logic.timeline_integrity.status}] Timeline Integrity: {logic.timeline_integrity.details}")
        if hasattr(logic, "causal_exclusivity") and logic.causal_exclusivity.status in ("FAIL", "WARN"):
            logic_issues.append(f"- [{logic.causal_exclusivity.status}] Causal Exclusivity: {logic.causal_exclusivity.details}")
        if hasattr(logic, "escalation_and_turns") and logic.escalation_and_turns.status in ("FAIL", "WARN"):
            logic_issues.append(f"- [{logic.escalation_and_turns.status}] Escalation & Qualitative Turns: {logic.escalation_and_turns.details}")
        if hasattr(logic, "dialogue_subtext_and_exposition") and logic.dialogue_subtext_and_exposition.status in ("FAIL", "WARN"):
            logic_issues.append(f"- [{logic.dialogue_subtext_and_exposition.status}] Dialogue Subtext & Exposition: {logic.dialogue_subtext_and_exposition.details}")
        for c in logic.contradictions:
            sev_tag = "FAIL" if str(c.severity).upper() == "MAJOR" else "WARN"
            logic_issues.append(f"- [{sev_tag}] Contradiction ({c.severity}): {c.description}")

        if logic_issues:
            issues.append("=== DRAMATIC & CAUSAL LOGIC ISSUES ===")
            issues.extend(logic_issues)
            issues.append("")

    # 3. Continuity Critic Issues (Prop lifecycle, environment, zone posture, blocking synchrony)
    if continuity:
        cont_issues = []
        if continuity.prop_lifecycle.status in ("FAIL", "WARN"):
            cont_issues.append(f"- [{continuity.prop_lifecycle.status}] Prop Lifecycle: {continuity.prop_lifecycle.details}")
        if continuity.environment_consistency.status in ("FAIL", "WARN"):
            cont_issues.append(f"- [{continuity.environment_consistency.status}] Environmental Consistency: {continuity.environment_consistency.details}")
        if continuity.zone_posture_compatibility.status in ("FAIL", "WARN"):
            cont_issues.append(f"- [{continuity.zone_posture_compatibility.status}] Zone Posture Compatibility: {continuity.zone_posture_compatibility.details}")
        if continuity.blocking_prose_synchrony.status in ("FAIL", "WARN"):
            cont_issues.append(f"- [{continuity.blocking_prose_synchrony.status}] Blocking-Prose Synchrony: {continuity.blocking_prose_synchrony.details}")
        for c in continuity.contradictions:
            sev_tag = "FAIL" if str(c.severity).upper() == "MAJOR" else "WARN"
            cont_issues.append(f"- [{sev_tag}] Continuity Violation ({c.severity}): {c.description}")

        if cont_issues:
            issues.append("=== SCENE & PHYSICAL CONTINUITY ISSUES ===")
            issues.extend(cont_issues)
            issues.append("")

    # 4. Format Critic Issues
    if fmt:
        fmt_issues = []
        if fmt.word_count.status in ("FAIL", "WARN"):
            fmt_issues.append(f"- [{fmt.word_count.status}] Word Count & Pacing: {fmt.word_count.details}")
        if fmt.z_axis_staging.status in ("FAIL", "WARN"):
            fmt_issues.append(f"- [{fmt.z_axis_staging.status}] Z-Axis Staging: {fmt.z_axis_staging.details}")
        if fmt.visual_anchors.status in ("FAIL", "WARN"):
            fmt_issues.append(f"- [{fmt.visual_anchors.status}] Visual Anchors: {fmt.visual_anchors.details}")
        if fmt.pacing_hooks.status in ("FAIL", "WARN"):
            fmt_issues.append(f"- [{fmt.pacing_hooks.status}] Pacing Hooks: {fmt.pacing_hooks.details}")

        if fmt_issues:
            issues.append("=== VERTICAL FORMAT & PACING ISSUES ===")
            issues.extend(fmt_issues)
            issues.append("")

    return issues


def _format_issues_for_agent(issue_sections: list[str]) -> str:
    """Wraps writer-fixable issue sections into the revision request sent to the writer agent."""
    if not issue_sections:
        return ""

    header = (
        "[SCRIPT VERIFICATION REPORT — REVISION REQUIRED]\n"
        "The automated script verification critics found the following issues in your draft screenplay:\n\n"
    )
    footer = (
        "\nYou MUST modify the screenplay script using `write_screenplay` to address all FAIL items. "
        "Address WARN items only when doing so improves clarity without bloating the scene. "
        "ANTI-PATCH-SPEAK RULE: Fix logic or continuity issues through natural human behavior, cuts, INSERT shots, or physical action—"
        "NEVER insert stiff legalistic disclaimer sentences, form-number definitions, 'As You Know' recaps, 3D prop-prompt taxonomy, stacked written modifiers, or clipped checklist recaps into spoken dialogue when an INSERT shot or plain everyday phrasing resolves the finding. "
        "Also NEVER introduce em-dashes ('—' or '--') into spoken dialogue; punctuate spoken pauses and clause joins with commas (or periods) instead."
    )

    return header + "\n".join(issue_sections) + footer


def _format_verification_report(
    issue_sections: list[str],
    header_lint_errors: list[LintDiagnostic],
    lint_error: str
) -> str:
    """Builds the human-readable console report covering every finding, including the ones
    that are not sent to the writer (compiled-header lint errors, linter execution failures)."""
    lines: list[str] = []
    if header_lint_errors:
        lines.append("=== COMPILED HEADER LINT ERRORS (nss_compiler output — not writer-fixable) ===")
        lines.append(_format_diagnostics(header_lint_errors))
        lines.append("")
    if lint_error:
        lines.append("=== NSS LINTER EXECUTION FAILURE ===")
        lines.append(lint_error)
        lines.append("")
    lines.extend(issue_sections)
    return "\n".join(lines).strip()


async def verify_script(
    draft_path: str,
    genre_config: dict,
    api_key: str,
    mode: str = "draft",
    compiled_header: str | None = None,
    test_focus: str = "",
    outline: StoryOutline | None = None,
    premise: str = "",
    provider: str | None = None,
    model_name: str | None = None,
) -> VerificationResult:
    """Audits the screenplay draft file using Logic Critic, Continuity Critic, Format Critic, and the NSS Linter.

    Args:
        draft_path: Absolute path to the draft .nss.md file.
        genre_config: Genre configuration dictionary.
        api_key: Gemini API key.
        mode: 'draft' or 'render'.
        compiled_header: The deterministic header prepended to the draft (if any). Lint
            diagnostics inside it are reported but not sent to the writer for revision.
        test_focus: Legacy explicit TEST FOCUS string (optional).
        outline: Structured StoryOutline carrying production_constraints and coverage (optional).
    """
    if not os.path.exists(draft_path):
        return VerificationResult(passed=False, summary="Draft script file not found.")

    try:
        with open(draft_path, "r", encoding="utf-8") as f:
            script_text = f.read()
    except Exception as e:
        return VerificationResult(passed=False, summary=f"Failed to read draft file: {e}")

    workspace_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

    # Resolve structured production_constraints and coverage from outline or genre_config
    prod_constraints = outline.production_constraints if outline else None
    cov_spec = outline.coverage if outline else None
    if prod_constraints is None and genre_config:
        _, prod_constraints, auto_cov = resolve_automatic_capability_constraints(
            genre_config, explicit_test_focus=test_focus
        )
        if cov_spec is None and (test_focus or genre_config.get("genre_id") in ("transit_ride", "oral_history")):
            cov_spec = auto_cov

    # 1. Run TypeScript NSS Linter + Deterministic Coverage & Exposition Linters
    lint_passed, lint_diagnostics, lint_error = run_nss_linter(draft_path, workspace_dir, mode)
    lint_output = lint_error or _format_diagnostics(lint_diagnostics)
    header_lint_diagnostics, body_lint_diagnostics = split_lint_diagnostics(
        lint_diagnostics, count_compiled_header_lines(script_text, compiled_header)
    )
    coverage_issues = verify_coverage_compliance(script_text, coverage=cov_spec if parse_coverage_from_boneyard(script_text) else None)
    exposition_issues = lint_exposition_and_prose(
        script_text,
        test_focus=test_focus,
        production_constraints=prod_constraints,
        coverage=cov_spec,
        outline=outline,
        genre_config=genre_config,
    )
    clean_reading_view = render_clean_screenplay(script_text)

    genre_id = genre_config.get("genre_id", "one_room_mystery")

    critic_routing_kwargs: dict = {}
    if provider:
        critic_routing_kwargs["provider"] = provider
    if model_name:
        critic_routing_kwargs["model_name"] = model_name

    # 2. Run Logic Critic Agent (evaluates both NSS and Clean Reading Layer)
    logic_config = create_agent_config(
        api_key=api_key,
        system_instructions=get_logic_critic_prompt(genre_id, genre_config, premise=premise),
        response_schema=LogicAudit,
        budget_config=SINGLE_TURN_BUDGET,
        **critic_routing_kwargs,
    )

    logic_audit: LogicAudit | None = None
    try:
        async with create_agent(logic_config) as logic_agent:
            logic_prompt = (
                f"Audit this screenplay for dramatic/physical logic, timeline integrity, Fair Play, "
                f"qualitative part-by-part escalation turns, and dialogue subtext:\n\n"
                f"=== CLEAN READING LAYER (Dramatic Story & Dialogue View) ===\n{clean_reading_view}\n\n"
                f"=== FULL NSS SOURCE ===\n{script_text}"
            )
            resp = await logic_agent.chat(logic_prompt)
            raw_logic = await resp.structured_output()
            if not inspect_turn_outcome("Stage 3 Logic Critic", logic_agent, resp, SINGLE_TURN_BUDGET):
                if raw_logic and isinstance(raw_logic, dict):
                    logic_audit = LogicAudit.model_validate(raw_logic)
                elif raw_logic:
                    logic_audit = raw_logic
    except Exception as e:
        print(f"[Verification] Logic Critic failed: {e}")

    # 3. Run Continuity Critic Agent
    continuity_config = create_agent_config(
        api_key=api_key,
        system_instructions=get_continuity_critic_prompt(genre_id, genre_config),
        response_schema=ContinuityAudit,
        budget_config=SINGLE_TURN_BUDGET,
        **critic_routing_kwargs,
    )

    continuity_audit: ContinuityAudit | None = None
    try:
        async with create_agent(continuity_config) as cont_agent:
            resp = await cont_agent.chat(f"Audit this screenplay for physical continuity, prop lifecycle, environment consistency, and 3D blocking synchrony:\n\n{script_text}")
            raw_cont = await resp.structured_output()
            if not inspect_turn_outcome("Stage 3 Continuity Critic", cont_agent, resp, SINGLE_TURN_BUDGET):
                if raw_cont and isinstance(raw_cont, dict):
                    continuity_audit = ContinuityAudit.model_validate(raw_cont)
                elif raw_cont:
                    continuity_audit = raw_cont
    except Exception as e:
        print(f"[Verification] Continuity Critic failed: {e}")

    # 4. Run Format Critic Agent (grounded in deterministic runtime & word counts)
    est = estimate_script_runtime(script_text)
    target_part_sec = int(((genre_config or {}).get("structure") or {}).get("target_duration_per_part_seconds") or 60)
    target_words_per_part = max(120, int(round(target_part_sec * 140 / 60)))
    aspect_ratio = ((genre_config or {}).get("vertical_format") or {}).get("aspect_ratio", "16:9")
    framing_label = "9:16 vertical" if aspect_ratio == "9:16" else f"{aspect_ratio} widescreen"
    genre_display_name = genre_config.get("display_name") or genre_config.get("name") or genre_id
    format_config = create_agent_config(
        api_key=api_key,
        system_instructions=f"{FORMAT_CRITIC_PROMPT}\n\nGENRE: {genre_display_name}\nTARGET ASPECT RATIO: {aspect_ratio}",
        response_schema=FormatAudit,
        budget_config=SINGLE_TURN_BUDGET,
        **critic_routing_kwargs,
    )

    format_audit: FormatAudit | None = None
    try:
        async with create_agent(format_config) as format_agent:
            format_prompt = (
                f"Audit this screenplay for {framing_label} video pacing and formatting.\n\n"
                f"=== DETERMINISTIC RUNTIME & DIALOGUE WORD COUNTS (GROUND TRUTH — DO NOT ESTIMATE WORD COUNTS BY EYE) ===\n"
                f"Genre target duration per part: ~{target_part_sec}s (~{target_words_per_part} spoken words/part at 140 WPM).\n"
                f"{est.formatted_summary}\n\n"
                f"Judge pacing strictly against the deterministic per-part word counts and genre target above "
                f"(never fail a part for minor ~5-10% overages).\n\n"
                f"{script_text}"
            )
            resp = await format_agent.chat(format_prompt)
            raw_fmt = await resp.structured_output()
            if not inspect_turn_outcome("Stage 3 Format Critic", format_agent, resp, SINGLE_TURN_BUDGET):
                if raw_fmt and isinstance(raw_fmt, dict):
                    format_audit = FormatAudit.model_validate(raw_fmt)
                elif raw_fmt:
                    format_audit = raw_fmt
    except Exception as e:
        print(f"[Verification] Format Critic failed: {e}")

    # Determine overall pass
    logic_pass = logic_audit.passed if logic_audit else True
    continuity_pass = continuity_audit.passed if continuity_audit else True
    format_pass = format_audit.passed if format_audit else True
    coverage_pass = len(coverage_issues) == 0
    exposition_pass = len(exposition_issues) == 0
    overall_passed = (
        lint_passed
        and logic_pass
        and continuity_pass
        and format_pass
        and coverage_pass
        and exposition_pass
    )

    summary_parts = []
    if lint_passed:
        summary_parts.append("Linter: PASS")
    elif lint_error:
        summary_parts.append("Linter: FAIL (linter did not run)")
    elif not any(d.severity == "error" for d in body_lint_diagnostics):
        summary_parts.append("Linter: FAIL (compiled header only)")
    else:
        summary_parts.append("Linter: FAIL")

    if parse_coverage_from_boneyard(script_text) is not None:
        summary_parts.append(f"Coverage: {'PASS' if coverage_pass else f'FAIL ({len(coverage_issues)})'}")
    summary_parts.append(f"Prose/Exposition: {'PASS' if exposition_pass else f'FAIL ({len(exposition_issues)})'}")

    if logic_audit:
        summary_parts.append(f"Logic: {'PASS' if logic_audit.passed else 'FAIL'}")
    if continuity_audit:
        summary_parts.append(f"Continuity: {'PASS' if continuity_audit.passed else 'FAIL'}")
    if format_audit:
        summary_parts.append(f"Format: {'PASS' if format_audit.passed else 'FAIL'}")

    summary_parts.append(f"Est Runtime: ~{est.formatted_time}")

    # Only body diagnostics go to the writer: it does not author the compiled header.
    body_lint_errors = [d for d in body_lint_diagnostics if d.severity == "error"]
    issue_sections = _collect_issue_sections(
        logic_audit, continuity_audit, format_audit,
        _format_diagnostics(body_lint_diagnostics),
        lint_passed=not body_lint_errors,
        coverage_issues=coverage_issues,
        exposition_issues=exposition_issues,
    )
    header_lint_errors = [d for d in header_lint_diagnostics if d.severity == "error"]

    return VerificationResult(
        passed=overall_passed,
        logic_audit=logic_audit,
        continuity_audit=continuity_audit,
        format_audit=format_audit,
        lint_output=lint_output,
        lint_passed=lint_passed,
        summary=" | ".join(summary_parts),
        issues_for_agent=_format_issues_for_agent(issue_sections),
        header_lint_diagnostics=header_lint_diagnostics,
        body_lint_diagnostics=body_lint_diagnostics,
        coverage_issues=coverage_issues,
        exposition_issues=exposition_issues,
        lint_error=lint_error,
        report=_format_verification_report(issue_sections, header_lint_errors, lint_error),
    )
