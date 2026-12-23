"""Deterministic forensic clock-math & timeline chronology verifier."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_CLOCK_12H_RE = re.compile(
    r"\b(1[0-2]|0?[1-9]):([0-5]\d)(?::([0-5]\d))?\s*(A\.?M\.?|P\.?M\.?)\b",
    re.IGNORECASE,
)
_CLOCK_24H_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?\b")
_DAY_NUM_RE = re.compile(r"\bday\s*([1-9]\d*)\b", re.IGNORECASE)
_PLUS_DAY_RE = re.compile(r"\+\s*([1-9]\d*)\s*d(?:ay)?s?\b", re.IGNORECASE)
_NEXT_DAY_RE = re.compile(r"\b(?:next\s+day|following\s+(?:day|morning))\b", re.IGNORECASE)

_NON_CHRONO_EVENT_RE = re.compile(
    r"\b(?:flashback|earlier|prior\s+to|backdated|forged|altered\s+stamp|retroactive)\b",
    re.IGNORECASE,
)

_DURATION_CLAIM_RE = re.compile(
    r"\b(\d+)\s*[-\s]?\s*(?:min(?:ute)?s?)\b",
    re.IGNORECASE,
)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?;\n])\s+|\n+")


@dataclass
class ClockIssue:
    code: str
    severity: str
    message: str
    entry_index: int | None = None
    scene_id: str = ""
    expected_delta_min: int | None = None
    claimed_delta_min: int | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
        }
        if self.entry_index is not None:
            out["entry_index"] = self.entry_index
        if self.scene_id:
            out["scene_id"] = self.scene_id
        if self.expected_delta_min is not None:
            out["expected_delta_min"] = self.expected_delta_min
        if self.claimed_delta_min is not None:
            out["claimed_delta_min"] = self.claimed_delta_min
        return out


@dataclass
class ClockVerificationReport:
    passed: bool
    issues: list[ClockIssue] = field(default_factory=list)
    corrected_timeline: list[dict[str, Any]] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "issues": [i.to_dict() for i in self.issues],
            "corrected_timeline": list(self.corrected_timeline) if self.corrected_timeline is not None else None,
        }


def parse_clock_minutes(raw: str) -> int | None:
    """Parse HH:MM[:SS] or H:MM AM/PM into minutes since midnight [0, 1439]."""
    txt = str(raw or "").strip()
    if not txt:
        return None
    m12 = _CLOCK_12H_RE.search(txt)
    if m12:
        hh = int(m12.group(1))
        mm = int(m12.group(2))
        ss = int(m12.group(3) or 0)
        ampm = m12.group(4).replace(".", "").upper()
        if ampm == "PM" and hh != 12:
            hh += 12
        elif ampm == "AM" and hh == 12:
            hh = 0
        return hh * 60 + mm + (1 if ss >= 30 else 0)

    m24 = _CLOCK_24H_RE.search(txt)
    if m24:
        hh = int(m24.group(1))
        mm = int(m24.group(2))
        ss = int(m24.group(3) or 0)
        return hh * 60 + mm + (1 if ss >= 30 else 0)
    return None


def _extract_day_offset(raw: str) -> int | None:
    txt = str(raw or "").strip()
    if not txt:
        return None
    m_day = _DAY_NUM_RE.search(txt)
    if m_day:
        return int(m_day.group(1)) - 1
    m_plus = _PLUS_DAY_RE.search(txt)
    if m_plus:
        return int(m_plus.group(1))
    if _NEXT_DAY_RE.search(txt):
        return 1
    return None


def clock_delta_minutes(t1_min: int, t2_min: int, *, allow_midnight_wrap: bool = True) -> int:
    """Compute elapsed minutes from t1 to t2, handling late-night -> early-morning rollover."""
    if t2_min >= t1_min:
        return t2_min - t1_min
    if allow_midnight_wrap and t1_min >= 18 * 60 and t2_min <= 6 * 60:
        return (1440 - t1_min) + t2_min
    return t2_min - t1_min


def _parse_numeric_delta(raw: Any) -> int | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        return int(round(float(raw)))
    s = str(raw).strip()
    if not s:
        return None
    m = re.search(r"([+-]?\d+(?:\.\d+)?)", s)
    if not m:
        return None
    return int(round(float(m.group(1))))


def verify_forensic_timeline(spine: dict[str, Any]) -> ClockVerificationReport:
    """Deterministically verify timestamps, chronological order, and verified_delta_min arithmetic."""
    raw_tl = spine.get("forensic_timeline") or []
    if not isinstance(raw_tl, list) or not raw_tl:
        return ClockVerificationReport(passed=True)

    issues: list[ClockIssue] = []
    corrected: list[dict[str, Any]] = []
    anchor_min: int | None = None
    prev_min: int | None = None
    prev_day: int = 0
    cum_min: int = 0
    any_delta_fix = False

    for idx, item in enumerate(raw_tl):
        if not isinstance(item, dict):
            continue
        entry = dict(item)
        tm_raw = str(entry.get("time_mark") or entry.get("clock") or entry.get("time") or "").strip()
        ev_raw = str(entry.get("event") or entry.get("summary") or "").strip()
        t_min = parse_clock_minutes(tm_raw)
        day_hint = _extract_day_offset(f"{tm_raw} {ev_raw}")

        if t_min is None:
            corrected.append(entry)
            continue

        if anchor_min is None:
            anchor_min = t_min
            prev_min = t_min
            if day_hint is not None:
                prev_day = day_hint
            claimed = _parse_numeric_delta(entry.get("verified_delta_min"))
            if claimed is not None and claimed != 0:
                issues.append(
                    ClockIssue(
                        code="CLOCK_DELTA_MISMATCH",
                        severity="error",
                        entry_index=idx,
                        expected_delta_min=0,
                        claimed_delta_min=claimed,
                        message=(
                            f"forensic_timeline[{idx}] ({tm_raw}) is the opening mark so "
                            f"verified_delta_min should be 0, got {claimed}."
                        ),
                    )
                )
                entry["verified_delta_min"] = 0
                any_delta_fix = True
            corrected.append(entry)
            continue

        assert prev_min is not None
        if day_hint is not None and day_hint > prev_day:
            step_delta = (day_hint - prev_day) * 1440 + (t_min - prev_min)
            prev_day = day_hint
        else:
            step_delta = clock_delta_minutes(prev_min, t_min, allow_midnight_wrap=True)

        if step_delta < 0 and not _NON_CHRONO_EVENT_RE.search(f"{tm_raw} {ev_raw}"):
            issues.append(
                ClockIssue(
                    code="CLOCK_CHRONOLOGY_INVERSION",
                    severity="error",
                    entry_index=idx,
                    expected_delta_min=step_delta,
                    message=(
                        f"forensic_timeline[{idx}] ({tm_raw}: {ev_raw[:60]}) occurs {abs(step_delta)} min "
                        f"earlier than the previous mark without a flashback/backdated marker."
                    ),
                )
            )
            corrected.append(entry)
            prev_min = t_min
            continue

        cum_min += max(0, step_delta)
        claimed = _parse_numeric_delta(entry.get("verified_delta_min"))
        if claimed is not None and claimed != step_delta and claimed != cum_min:
            issues.append(
                ClockIssue(
                    code="CLOCK_DELTA_MISMATCH",
                    severity="error",
                    entry_index=idx,
                    expected_delta_min=step_delta,
                    claimed_delta_min=claimed,
                    message=(
                        f"forensic_timeline[{idx}] ({tm_raw}) claims verified_delta_min={claimed}, "
                        f"but clock arithmetic gives +{step_delta} min from previous mark "
                        f"(+{cum_min} min cumulative)."
                    ),
                )
            )
            entry["verified_delta_min"] = step_delta
            any_delta_fix = True

        prev_min = t_min
        corrected.append(entry)

    passed = not any(i.severity == "error" for i in issues)
    return ClockVerificationReport(
        passed=passed,
        issues=issues,
        corrected_timeline=corrected if any_delta_fix else None,
    )


def _extract_clock_mentions(sentence: str) -> list[tuple[int, int, str]]:
    """Return ordered (start_pos, minutes_since_midnight, raw_str) clock mentions in a sentence."""
    hits: list[tuple[int, int, str]] = []
    occupied: list[tuple[int, int]] = []
    for m in _CLOCK_12H_RE.finditer(sentence):
        val = parse_clock_minutes(m.group(0))
        if val is not None:
            hits.append((m.start(), val, m.group(0)))
            occupied.append((m.start(), m.end()))
    for m in _CLOCK_24H_RE.finditer(sentence):
        if any(a <= m.start() < b for a, b in occupied):
            continue
        val = parse_clock_minutes(m.group(0))
        if val is not None:
            hits.append((m.start(), val, m.group(0)))
    hits.sort(key=lambda item: item[0])
    return hits


def audit_text_clock_claims(
    text: str,
    spine: dict[str, Any] | None = None,
    *,
    scene_id: str = "",
) -> list[ClockIssue]:
    """Detect explicit two-timestamp + N-minute interval arithmetic errors inside prose/beat text."""
    del spine  # Reserved for future canonical clock cross-checks
    if not text or not text.strip():
        return []
    issues: list[ClockIssue] = []
    for sent in _SENTENCE_SPLIT_RE.split(text):
        sent_s = sent.strip()
        if not sent_s:
            continue
        clocks = _extract_clock_mentions(sent_s)
        if len(clocks) != 2:
            continue
        dur_matches = list(_DURATION_CLAIM_RE.finditer(sent_s))
        if len(dur_matches) != 1:
            continue
        claimed = int(dur_matches[0].group(1))
        (_, t1, raw1), (_, t2, raw2) = clocks
        actual = clock_delta_minutes(t1, t2, allow_midnight_wrap=True)
        if actual < 0:
            # Handle ambiguous reverse phrasing like "14 minutes before 21:14, at 21:06"
            rev_actual = clock_delta_minutes(t2, t1, allow_midnight_wrap=True)
            actual = rev_actual if rev_actual >= 0 else abs(actual)
        if abs(claimed - actual) > 1:
            issues.append(
                ClockIssue(
                    code="CLOCK_TEXT_ARITHMETIC_ERROR",
                    severity="error",
                    scene_id=scene_id,
                    expected_delta_min=actual,
                    claimed_delta_min=claimed,
                    message=(
                        f"{scene_id or 'Text'} claims {claimed} min between {raw1} and {raw2}, "
                        f"but actual elapsed time is {actual} min."
                    ),
                )
            )
    return issues
