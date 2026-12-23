"""Paths and atomic file helpers shared by the ideation modules."""

import json
import os
import re
import tempfile
from typing import Any

from idea_schemas import DramaticEngine

IDEATION_DIR = os.path.dirname(os.path.abspath(__file__))
WRITER_DIR = os.path.dirname(IDEATION_DIR)
PROJECT_ROOT = os.path.dirname(os.path.dirname(WRITER_DIR))

DATA_DIR = os.path.join(IDEATION_DIR, "data")
SPARKS_DIR = os.path.join(DATA_DIR, "sparks")
ARCHETYPES_PATH = os.path.join(DATA_DIR, "archetypes.json")
BUILD_CACHE_DIR = os.path.join(DATA_DIR, ".build_cache")
SEED_LIBRARY_PATH = os.path.join(IDEATION_DIR, "seed_library.json")

GENRES_DIR = os.path.join(WRITER_DIR, "genres")
STORY_MATRIX_PATH = os.path.join(WRITER_DIR, "fixtures", "story_matrix.json")
STANDING_SETS_CATALOG_PATH = os.path.join(PROJECT_ROOT, "blender", "standing_sets_catalog.json")

IDEAS_DIR = os.path.join(WRITER_DIR, "ideas")


def atomic_write_json(path: str, payload: Any) -> None:
    """Write JSON via temp file + os.replace so readers never see a half-written file."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        os.replace(tmp_path, path)
    except BaseException:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise


def read_json(path: str, default: Any) -> Any:
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def append_jsonl(path: str, record: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def load_genre_config(genre_id: str) -> dict:
    path = os.path.join(GENRES_DIR, genre_id, "genre.json")
    if not os.path.exists(path):
        available = sorted(d for d in os.listdir(GENRES_DIR) if os.path.isfile(os.path.join(GENRES_DIR, d, "genre.json")))
        raise ValueError(f"Unknown genre '{genre_id}'. Available: {', '.join(available)}")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def list_genre_ids() -> list[str]:
    return sorted(d for d in os.listdir(GENRES_DIR) if os.path.isfile(os.path.join(GENRES_DIR, d, "genre.json")))


def _soften_gotcha_rule(text: str, dramatic_engine: DramaticEngine | None) -> str:
    """When running a non-mystery dramatic engine, relax forensic/alibi-only phrasing into general dramatic staging."""
    if dramatic_engine is None or dramatic_engine == DramaticEngine.EPISTEMIC_REVERSAL:
        return text
    softened = re.sub(
        r"\bsolving evidence item\b|\btrap exhibit\b|\bdecisive object\b|\bsettling artifact\b",
        "key dramatic prop",
        text,
        flags=re.IGNORECASE,
    )
    softened = softened.replace("role: solving_clue", "role: hero (or solving_clue)")
    softened = re.sub(
        r"shatter an unshakeable alibi",
        "force an irreversible shift in leverage, loyalty, or truth",
        softened,
        flags=re.IGNORECASE,
    )
    softened = re.sub(r"Fair Play:\s*", "", softened, flags=re.IGNORECASE)
    return softened


def _format_rules_block(rules: Any, dramatic_engine: DramaticEngine | None) -> list[str]:
    """Render either list-shaped `structure.rules` or dict-shaped top-level `rules` into readable bullet lines."""
    if isinstance(rules, list):
        return [f"- {_soften_gotcha_rule(str(rule), dramatic_engine)}" for rule in rules]
    if isinstance(rules, dict):
        out: list[str] = []
        for key, value in rules.items():
            if key == "twist_requirement" and dramatic_engine not in (None, DramaticEngine.EPISTEMIC_REVERSAL):
                label = "turning_point"
                rendered = (
                    "A grounded physical action, prop, or environmental detail crystallizes an irreversible "
                    "emotional, relational, or moral shift (no forensic 'gotcha' puzzle required)."
                )
                out.append(f"- {label}: {rendered}")
                continue
            label = key.replace("_", " ")
            if isinstance(value, list):
                joined = "; ".join(str(item) for item in value)
                out.append(f"- {label}: {_soften_gotcha_rule(joined, dramatic_engine)}")
            else:
                out.append(f"- {label}: {_soften_gotcha_rule(str(value), dramatic_engine)}")
        return out
    return []


def genre_brief(genre_config: dict, dramatic_engine: DramaticEngine | None = None) -> str:
    """Compact genre context: description, part goals and rules from genre.json.

    Supports both genre.json shapes:
    - `structure.parts` as a list of part objects with `structure.rules` (list of strings);
    - `structure.parts` as an int with `structure.part_names` and top-level `rules` (list or dict).
    When `dramatic_engine` is a non-mystery engine, arena/cast/staging constraints are preserved while
    alibi-gotcha plot prescriptions are opened up to general dramatic turns.
    """
    structure = genre_config.get("structure", {})
    name = genre_config.get("display_name") or genre_config.get("name") or genre_config.get("genre_id")
    desc = _soften_gotcha_rule(genre_config.get("description", ""), dramatic_engine)
    lines = [f"GENRE: {name}", desc]
    parts = structure.get("parts", [])
    if isinstance(parts, list):
        for part in parts:
            goal = _soften_gotcha_rule(str(part.get("dramatic_goal", "")), dramatic_engine)
            if dramatic_engine not in (None, DramaticEngine.EPISTEMIC_REVERSAL):
                # Keep structural part cadence and spatial staging without mandating alibi-trap plot beats.
                lines.append(f"- {part.get('name')} (~{part.get('target_seconds')}s) [stage benchmark]: {goal}")
            else:
                lines.append(f"- {part.get('name')} (~{part.get('target_seconds')}s): {goal}")
    else:
        seconds = structure.get("target_duration_per_part_seconds")
        for part_name in structure.get("part_names", []):
            lines.append(f"- {part_name}" + (f" (~{seconds}s)" if seconds else ""))
    rules = structure.get("rules") or genre_config.get("rules", [])
    rule_lines = _format_rules_block(rules, dramatic_engine)
    if rule_lines:
        lines.append("RULES:")
        lines.extend(rule_lines)
    return "\n".join(lines)
