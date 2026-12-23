"""Runtime estimation module for Noosphere Screenplay Syntax (NSS) screenplays.

Estimates spoken dialogue duration (at ~140 WPM) plus visual action/staging duration
to calculate the estimated video running time.
"""

import re
from dataclasses import dataclass, field
from typing import List, Dict


@dataclass
class PartEstimate:
    part_id: str
    part_name: str
    dialogue_words: int
    dialogue_seconds: float
    action_seconds: float
    total_seconds: float


@dataclass
class RuntimeEstimate:
    total_seconds: float
    formatted_time: str
    dialogue_words: int
    dialogue_seconds: float
    action_seconds: float
    part_estimates: List[PartEstimate] = field(default_factory=list)
    formatted_summary: str = ""


def estimate_script_runtime(script_text: str, wpm: float = 140.0) -> RuntimeEstimate:
    """Estimates the total video running time for an NSS screenplay.

    Args:
        script_text: The complete NSS screenplay markdown text.
        wpm: Spoken dialogue words per minute (default: 140 WPM / 2.33 WPS).
    """
    if not script_text or not script_text.strip():
        return RuntimeEstimate(
            total_seconds=0.0,
            formatted_time="0s",
            dialogue_words=0,
            dialogue_seconds=0.0,
            action_seconds=0.0,
            formatted_summary="Empty screenplay."
        )

    # 1. Strip Fountain title page metadata & declaration block (/*== ... ==*/)
    clean_text = script_text
    boneyard_match = re.search(r'/\*==.*?==\*/', clean_text, re.DOTALL)
    if boneyard_match:
        clean_text = clean_text[:boneyard_match.start()] + "\n" + clean_text[boneyard_match.end():]

    lines = clean_text.splitlines()

    # Detect dialogue vs action
    dialogue_words = 0
    action_seconds = 0.0
    in_dialogue = False
    current_char = None

    part_estimates: List[PartEstimate] = []
    current_part_id = "part_1"
    current_part_name = "Full Script"
    part_diag_words = 0
    part_action_sec = 0.0

    character_cue_re = re.compile(r'^[A-Z][A-Z0-9_\s]*$')
    beat_directive_re = re.compile(r'^\s*>>')
    scene_heading_re = re.compile(r'^\s*(#[A-Z0-9_]+|INT\.|EXT\.|EST\.|PART\s+\d+)', re.IGNORECASE)

    for line in lines:
        stripped = line.strip()

        # Skip empty lines
        if not stripped:
            in_dialogue = False
            continue

        # Check for Part or Scene headers to group estimates
        if stripped.startswith("# PART") or stripped.startswith("#PART") or "PART " in stripped.upper() and stripped.startswith("#"):
            if part_diag_words > 0 or part_action_sec > 0:
                d_sec = part_diag_words / (wpm / 60.0)
                part_estimates.append(PartEstimate(
                    part_id=current_part_id,
                    part_name=current_part_name,
                    dialogue_words=part_diag_words,
                    dialogue_seconds=d_sec,
                    action_seconds=part_action_sec,
                    total_seconds=d_sec + part_action_sec
                ))
            current_part_name = stripped.lstrip("#").strip()
            current_part_id = f"part_{len(part_estimates) + 1}"
            part_diag_words = 0
            part_action_sec = 0.0
            continue

        # Staging beat (>>) -> recognize NSS v0.2 `part: N` transitions and add visual screen time (~2.5s per beat)
        if beat_directive_re.match(stripped):
            in_dialogue = False
            m_part = re.search(r"\bpart\s*:\s*(\d+)\b", stripped, flags=re.IGNORECASE)
            if m_part:
                next_part_num = int(m_part.group(1))
                next_part_id = f"part_{next_part_num}"
                if current_part_name == "Full Script" and next_part_num == 1:
                    current_part_id = next_part_id
                    current_part_name = f"Part {next_part_num}"
                elif next_part_id != current_part_id:
                    if part_diag_words > 0 or part_action_sec > 0:
                        d_sec = part_diag_words / (wpm / 60.0)
                        part_estimates.append(PartEstimate(
                            part_id=current_part_id,
                            part_name=current_part_name,
                            dialogue_words=part_diag_words,
                            dialogue_seconds=d_sec,
                            action_seconds=part_action_sec,
                            total_seconds=d_sec + part_action_sec,
                        ))
                    current_part_id = next_part_id
                    current_part_name = f"Part {next_part_num}"
                    part_diag_words = 0
                    part_action_sec = 0.0
            action_seconds += 2.5
            part_action_sec += 2.5
            continue

        # Indented blocking metadata lines inside a `>>` beat header do not add separate action screen time
        if stripped == "blocking:" or line.startswith("    "):
            continue

        # Scene heading (#SET_NAME or INT./EXT.) -> adds ~1.5s visual setup
        if scene_heading_re.match(stripped):
            in_dialogue = False
            action_seconds += 1.5
            part_action_sec += 1.5
            continue

        # Character cue line (e.g. LEO or @LEO or MILLER)
        clean_cue = stripped.lstrip("@").strip()
        if (clean_cue.isupper() and len(clean_cue) > 1 and not clean_cue.startswith(">") and not clean_cue.startswith("#")):
            in_dialogue = True
            current_char = clean_cue
            continue

        # Parenthetical line in dialogue (e.g. (sighs)) -> adds ~1.0s pause
        if in_dialogue and stripped.startswith("(") and stripped.endswith(")"):
            action_seconds += 1.0
            part_action_sec += 1.0
            continue

        # Dialogue text line
        if in_dialogue:
            # Strip inline prop descriptions like $COFFEE_CUP{description}
            clean_line = re.sub(r'\{.*?\}', '', stripped)
            # Remove sigils @ $ #
            clean_line = re.sub(r'[@$#]', '', clean_line)
            words = clean_line.split()
            word_count = len(words)
            dialogue_words += word_count
            part_diag_words += word_count
            continue

        # Action line (non-dialogue, non-beat, non-heading) -> adds ~2.0s per action line + word timing
        clean_action = re.sub(r'\{.*?\}', '', stripped)
        clean_action = re.sub(r'[@$#]', '', clean_action)
        words = clean_action.split()
        # Action screen time: base 1.5s + ~0.05s per word for reading/staging rhythm
        line_sec = 1.5 + (len(words) * 0.05)
        action_seconds += line_sec
        part_action_sec += line_sec

    # Flush last part if any
    if part_diag_words > 0 or part_action_sec > 0:
        d_sec = part_diag_words / (wpm / 60.0)
        part_estimates.append(PartEstimate(
            part_id=current_part_id,
            part_name=current_part_name,
            dialogue_words=part_diag_words,
            dialogue_seconds=d_sec,
            action_seconds=part_action_sec,
            total_seconds=d_sec + part_action_sec
        ))

    dialogue_seconds = dialogue_words / (wpm / 60.0)
    total_seconds = dialogue_seconds + action_seconds

    # Formatting time
    mins = int(total_seconds // 60)
    secs = int(round(total_seconds % 60))
    if mins > 0:
        formatted_time = f"{mins}m {secs}s"
    else:
        formatted_time = f"{secs}s"

    # Build human-readable formatted summary string
    lines_out = [
        f"⏱ ESTIMATED RUNTIME: ~{formatted_time} ({int(round(total_seconds))} sec total)",
        f"  - Dialogue: {dialogue_words} words (~{int(round(dialogue_seconds))}s @ {int(wpm)} WPM)",
        f"  - Action & Staging: ~{int(round(action_seconds))}s visual screen time"
    ]

    if len(part_estimates) > 1:
        lines_out.append("  - Part Breakdown:")
        for p in part_estimates:
            p_mins = int(p.total_seconds // 60)
            p_secs = int(round(p.total_seconds % 60))
            p_str = f"{p_mins}m {p_secs}s" if p_mins > 0 else f"{p_secs}s"
            lines_out.append(f"    * {p.part_name}: ~{p_str} ({p.dialogue_words} words)")

    formatted_summary = "\n".join(lines_out)

    return RuntimeEstimate(
        total_seconds=total_seconds,
        formatted_time=formatted_time,
        dialogue_words=dialogue_words,
        dialogue_seconds=dialogue_seconds,
        action_seconds=action_seconds,
        part_estimates=part_estimates,
        formatted_summary=formatted_summary
    )
