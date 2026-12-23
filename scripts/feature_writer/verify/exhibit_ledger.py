"""Deterministic Script Coordinator Canonical Exhibit & Proper-Noun Sheet Auditor."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import Any

# Standard exhibit / physical dossier prefixes that often drift across episodes
TRACKED_EXHIBIT_PREFIXES: tuple[str, ...] = (
    "box",
    "docket",
    "exhibit",
    "form",
    "file",
    "folder",
    "tape",
    "reel",
    "vault",
    "safe",
    "case",
    "ledger",
    "seal",
    "badge",
    "parcel",
    "cabinet",
    "locker",
    "log",
)

_VERB_AMBIGUOUS_PLURALS: frozenset[str] = frozenset({"logs", "files", "seals", "forms", "tapes", "cases", "boxes"})
_CLOCK_SUFFIX_RE = re.compile(r"^\s*:\s*\d{2}\b|^\s*(?:a\.?m\.?|p\.?m\.?)\b", re.IGNORECASE)

_PREFIX_PLURAL_MAP: dict[str, str] = {
    "box": "boxes",
    "boxes": "box",
}

_PREFIX_GROUP = "|".join(
    sorted(
        {
            *TRACKED_EXHIBIT_PREFIXES,
            *(f"{p}s" for p in TRACKED_EXHIBIT_PREFIXES if not p.endswith(("x", "s"))),
            "boxes",
        },
        key=len,
        reverse=True,
    )
)

# Matches e.g. "Box 19", "Boxes 19-22", "Boxes 4–7", "Docket #44-B", "Exhibit C", "Form 1099-B"
_EXHIBIT_MENTION_RE = re.compile(
    rf"\b(?P<prefix>{_PREFIX_GROUP})\b"
    r"(?:\s*(?:No\.?|Numbers?|#))?\s*"
    r"(?P<code1>(?:\d+[A-Za-z]?|[A-Z](?=\b))(?:\s*[-/]\s*[A-Za-z0-9]+)?)"
    r"(?:\s*(?:-|–|—|to|through)\s*(?P<code2>\d+[A-Za-z]?))?",
    re.IGNORECASE,
)

# Candidate multi-word or single capitalized proper names in prose/dialogue
_PROPER_CANDIDATE_RE = re.compile(r"\b([A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,}){0,2})\b")

_HONORIFIC_SURNAME_RE = re.compile(
    r"\b(?P<honorific>Mr\.?|Mrs\.?|Ms\.?|Miss)\s+(?P<surname>[A-Z][a-z]{2,}(?:-[A-Z][a-z]{2,})?)\b"
)
_MALE_HONORIFICS: frozenset[str] = frozenset({"mr"})
_FEMALE_HONORIFICS: frozenset[str] = frozenset({"mrs", "ms", "miss"})
_HONORIFIC_DISPLAY: dict[str, str] = {
    "mr": "Mr.",
    "mrs": "Mrs.",
    "ms": "Ms.",
    "miss": "Miss",
}


@dataclass
class ExhibitIssue:
    code: str
    severity: str
    message: str
    scene_id: str = ""
    quoted_text: str = ""

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
        }
        if self.scene_id:
            out["scene_id"] = self.scene_id
        if self.quoted_text:
            out["quoted_text"] = self.quoted_text
        return out


@dataclass
class ExhibitAuditReport:
    passed: bool
    issues: list[ExhibitIssue] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "issues": [i.to_dict() for i in self.issues],
        }


def _normalize_prefix(raw: str) -> str:
    low = re.sub(r"[^a-z]+", "", raw.strip().lower())
    if low == "boxes":
        return "box"
    if low.endswith("s") and low[:-1] in TRACKED_EXHIBIT_PREFIXES:
        return low[:-1]
    return low


def _normalize_code(raw: str) -> str:
    return re.sub(r"\s+", "", raw.strip().upper().lstrip("#"))


def _expand_code_range(code1: str, code2: str | None) -> list[str]:
    c1 = _normalize_code(code1)
    if not c1:
        return []
    if not code2:
        m_range = re.fullmatch(r"(\d+)-(\d+)", c1)
        if m_range:
            n1, n2 = int(m_range.group(1)), int(m_range.group(2))
            if n1 <= n2 and (n2 - n1) <= 25:
                return [str(n) for n in range(n1, n2 + 1)]
        return [c1]
    c2 = _normalize_code(code2)
    if c1.isdigit() and c2.isdigit():
        n1, n2 = int(c1), int(c2)
        if n1 <= n2 and (n2 - n1) <= 25:
            return [str(n) for n in range(n1, n2 + 1)]
    return [c1, c2]


def _is_prose_false_positive(text: str, match: re.Match[str]) -> bool:
    """Return True when an exhibit mention is actually a clock time or verb+count prose."""
    raw_prefix = match.group("prefix")
    code1 = (match.group("code1") or "").strip()
    code2 = match.group("code2")
    snippet = match.group(0)
    has_marker = bool(re.search(r"(?:\bNo\.?|\bNumbers?|#)", snippet, re.IGNORECASE))
    if not has_marker:
        if code1.isdigit() and _CLOCK_SUFFIX_RE.match(text[match.end("code1") :]):
            return True
        if code2 and code2.strip().isdigit() and _CLOCK_SUFFIX_RE.match(text[match.end("code2") :]):
            return True
        if raw_prefix.islower() and raw_prefix in _VERB_AMBIGUOUS_PLURALS and code2 is None and code1.isdigit():
            return True
    return False


def extract_declared_exhibits(
    spine: dict[str, Any] | None,
) -> tuple[dict[str, set[str]], list[dict[str, Any]]]:
    """Return ({normalized_prefix: {declared_codes}}, normalized_exhibit_records)."""
    if not isinstance(spine, dict):
        return {}, []
    raw_ex = spine.get("canonical_exhibits") or []
    if not isinstance(raw_ex, list):
        return {}, []

    by_prefix: dict[str, set[str]] = {}
    records: list[dict[str, Any]] = []
    for item in raw_ex:
        if isinstance(item, str):
            text = item.strip()
            if not text:
                continue
            rec = {"exhibit_id": "", "label": text, "ref_code": "", "description": text}
        elif isinstance(item, dict):
            rec = dict(item)
        else:
            continue
        records.append(rec)
        search_blobs = [
            str(rec.get("label") or ""),
            str(rec.get("ref_code") or ""),
            str(rec.get("description") or ""),
            str(rec.get("exhibit_id") or ""),
        ]
        blob = " ".join(b for b in search_blobs if b)
        for m in _EXHIBIT_MENTION_RE.finditer(blob):
            if _is_prose_false_positive(blob, m):
                continue
            pref = _normalize_prefix(m.group("prefix"))
            if pref not in TRACKED_EXHIBIT_PREFIXES:
                continue
            codes = _expand_code_range(m.group("code1"), m.group("code2"))
            if codes:
                by_prefix.setdefault(pref, set()).update(codes)
        # Also honor explicit ref_code paired with a label containing a tracked prefix
        explicit_ref = _normalize_code(str(rec.get("ref_code") or ""))
        if explicit_ref:
            label_low = str(rec.get("label") or "").lower()
            for pref in TRACKED_EXHIBIT_PREFIXES:
                if re.search(rf"\b{pref}(?:es|s)?\b", label_low):
                    by_prefix.setdefault(pref, set()).add(explicit_ref)
    return by_prefix, records


def audit_text_exhibit_claims(
    text: str,
    spine: dict[str, Any] | None,
    *,
    scene_id: str = "",
) -> list[ExhibitIssue]:
    """Audit text against locked `canonical_exhibits` IDs and `canonical_proper_nouns` spellings."""
    if not text or not text.strip() or not isinstance(spine, dict):
        return []

    issues: list[ExhibitIssue] = []
    declared_by_prefix, _ = extract_declared_exhibits(spine)

    if declared_by_prefix:
        seen_ex_hits: set[tuple[str, str]] = set()
        for m in _EXHIBIT_MENTION_RE.finditer(text):
            if _is_prose_false_positive(text, m):
                continue
            pref = _normalize_prefix(m.group("prefix"))
            if pref not in declared_by_prefix:
                continue
            allowed = declared_by_prefix[pref]
            # Avoid false positives on single-letter prose articles like "file A" unless single-letter codes are declared
            c1 = _normalize_code(m.group("code1"))
            if len(c1) == 1 and c1.isalpha() and not any(len(a) == 1 and a.isalpha() for a in allowed):
                continue
            codes = _expand_code_range(m.group("code1"), m.group("code2"))
            bad_codes = [c for c in codes if c not in allowed]
            if bad_codes:
                key = (pref, ",".join(bad_codes))
                if key in seen_ex_hits:
                    continue
                seen_ex_hits.add(key)
                snippet = m.group(0).strip()
                allowed_disp = ", ".join(sorted(allowed))
                issues.append(
                    ExhibitIssue(
                        code="EXHIBIT_UNDECLARED_ID",
                        severity="error",
                        scene_id=scene_id,
                        quoted_text=snippet,
                        message=(
                            f"{scene_id or 'Text'} cites undeclared '{snippet}' under tracked '{pref}' exhibits; "
                            f"canonical declared codes are [{allowed_disp}]."
                        ),
                    )
                )

    raw_nouns = spine.get("canonical_proper_nouns") or []
    canonical_names: list[str] = []
    if isinstance(raw_nouns, list):
        for item in raw_nouns:
            if isinstance(item, dict):
                nm = str(item.get("name") or item.get("noun") or item.get("label") or "").strip()
            elif isinstance(item, str):
                nm = item.strip()
            else:
                nm = ""
            if len(nm) >= 5:
                canonical_names.append(nm)

    if canonical_names:
        canon_lower_set = {n.lower() for n in canonical_names}
        seen_drift: set[tuple[str, str]] = set()
        for cand_m in _PROPER_CANDIDATE_RE.finditer(text):
            cand = cand_m.group(1).strip()
            if len(cand) < 5 or cand.lower() in canon_lower_set:
                continue
            for target in canonical_names:
                cand_toks = cand.split()
                targ_toks = target.split()
                if len(cand_toks) != len(targ_toks):
                    continue
                if cand.lower() == target.lower():
                    continue
                ratio = difflib.SequenceMatcher(None, cand.lower(), target.lower()).ratio()
                if ratio >= 0.84:
                    key = (cand, target)
                    if key in seen_drift:
                        continue
                    seen_drift.add(key)
                    issues.append(
                        ExhibitIssue(
                            code="PROPER_NOUN_DRIFT",
                            severity="warn",
                            scene_id=scene_id,
                            quoted_text=cand,
                            message=(
                                f"{scene_id or 'Text'} uses '{cand}' which drifts from canonical proper noun '{target}'."
                            ),
                        )
                    )

    return issues


def _normalize_sex(raw: Any) -> str:
    val = str(raw or "").strip().lower()
    if val in {"female", "f", "woman", "girl"}:
        return "female"
    if val in {"male", "m", "man", "boy"}:
        return "male"
    return ""


def _extract_cast_surnames(
    characters: Any,
) -> tuple[dict[str, set[str]], dict[str, list[str]], set[str]]:
    """Return ``(sexes_by_surname, names_by_surname, unknown_sex_surnames)`` from cast records."""
    items: list[Any]
    if isinstance(characters, dict):
        if isinstance(characters.get("characters"), list):
            items = list(characters["characters"])
        else:
            items = list(characters.values())
    elif isinstance(characters, (list, tuple, set)):
        items = list(characters)
    else:
        items = list(characters) if characters else []

    sexes_by_surname: dict[str, set[str]] = {}
    names_by_surname: dict[str, list[str]] = {}
    unknown_sex_surnames: set[str] = set()
    for rec in items:
        if isinstance(rec, dict):
            raw_name = str(rec.get("name") or rec.get("canonical_name") or "").strip()
            raw_sex = rec.get("sex")
        else:
            raw_name = str(getattr(rec, "name", "") or "").strip()
            raw_sex = getattr(rec, "sex", "")
        if not raw_name or raw_name.upper().startswith("THE "):
            continue
        tokens = [t for t in raw_name.split() if t.strip()]
        if len(tokens) < 2:
            continue
        surname = re.sub(r"[^A-Za-z-]", "", tokens[-1]).strip("-")
        if len(surname) < 3:
            continue
        surname_low = surname.lower()
        names_by_surname.setdefault(surname_low, [])
        if raw_name not in names_by_surname[surname_low]:
            names_by_surname[surname_low].append(raw_name)
        norm_sex = _normalize_sex(raw_sex)
        if norm_sex:
            sexes_by_surname.setdefault(surname_low, set()).add(norm_sex)
        else:
            unknown_sex_surnames.add(surname_low)
    return sexes_by_surname, names_by_surname, unknown_sex_surnames


def audit_honorific_address_consistency(
    scene_texts: dict[str, str],
    characters: Any,
) -> list[ExhibitIssue]:
    """Audit honorific + surname forms of address across scenes against cast dossiers."""
    if not scene_texts or not characters:
        return []

    sexes_by_surname, names_by_surname, unknown_sex_surnames = _extract_cast_surnames(characters)
    if not names_by_surname:
        return []

    mentions: list[tuple[str, str, str, str, str, str]] = []
    established_by_sex: dict[str, dict[str, int]] = {"male": {}, "female": {}}
    female_forms_by_surname: dict[str, dict[str, list[tuple[str, str]]]] = {}

    for sid, txt in scene_texts.items():
        if not txt:
            continue
        for m in _HONORIFIC_SURNAME_RE.finditer(txt):
            hon_stem = m.group("honorific").rstrip(".").lower()
            surname = m.group("surname")
            surname_low = surname.lower()
            if surname_low not in names_by_surname:
                continue
            hon_sex = "male" if hon_stem in _MALE_HONORIFICS else "female"
            snippet = m.group(0).strip()
            mentions.append((sid, snippet, hon_stem, hon_sex, surname, surname_low))
            if hon_sex in sexes_by_surname.get(surname_low, set()):
                disp_form = f"{_HONORIFIC_DISPLAY.get(hon_stem, m.group('honorific'))} {surname}"
                established_by_sex[hon_sex][disp_form] = established_by_sex[hon_sex].get(disp_form, 0) + 1
                if hon_sex == "female":
                    female_forms_by_surname.setdefault(surname_low, {}).setdefault(hon_stem, []).append(
                        (sid, snippet)
                    )

    issues: list[ExhibitIssue] = []
    seen_mismatch: set[tuple[str, str]] = set()
    for sid, snippet, _hon_stem, hon_sex, surname, surname_low in mentions:
        if surname_low in unknown_sex_surnames:
            continue
        allowed_sexes = sexes_by_surname.get(surname_low)
        if not allowed_sexes or hon_sex in allowed_sexes:
            continue
        dedup_key = (sid, snippet.lower())
        if dedup_key in seen_mismatch:
            continue
        seen_mismatch.add(dedup_key)
        cast_desc = ", ".join(
            f"{nm} [{'/'.join(sorted(allowed_sexes))}]" for nm in names_by_surname[surname_low]
        )
        est_forms = sorted(
            established_by_sex.get(hon_sex, {}).items(),
            key=lambda kv: (-kv[1], kv[0]),
        )
        est_note = (
            f"; established {hon_sex} form(s): {', '.join(k for k, _ in est_forms[:3])}"
            if est_forms
            else ""
        )
        issues.append(
            ExhibitIssue(
                code="HONORIFIC_SURNAME_MISMATCH",
                severity="warn",
                scene_id=sid,
                quoted_text=snippet,
                message=(
                    f"{sid or 'Text'} addresses a character as '{snippet}', which does not match any "
                    f"{hon_sex} cast dossier surname (cast '{surname}' is {cast_desc}{est_note}). "
                    f"Keep each character's surname and form of address consistent across episodes."
                ),
            )
        )

    for surname_low, form_map in sorted(female_forms_by_surname.items()):
        if len(form_map) < 2:
            continue
        ranked = sorted(form_map.items(), key=lambda kv: (-len(kv[1]), kv[0]))
        dom_stem, dom_hits = ranked[0]
        dom_count = len(dom_hits)
        if dom_count < 3:
            continue
        dom_surname = re.sub(r"^\S+\s+", "", dom_hits[0][1])
        dom_label = f"{_HONORIFIC_DISPLAY.get(dom_stem, dom_stem)} {dom_surname}"
        for min_stem, min_hits in ranked[1:]:
            min_count = len(min_hits)
            if not (dom_count >= 2 * min_count or (dom_count >= 3 and min_count <= 2)):
                continue
            seen_scenes: set[tuple[str, str]] = set()
            for sid, snippet in min_hits:
                key = (sid, min_stem)
                if key in seen_scenes:
                    continue
                seen_scenes.add(key)
                issues.append(
                    ExhibitIssue(
                        code="HONORIFIC_STYLE_DRIFT",
                        severity="warn",
                        scene_id=sid,
                        quoted_text=snippet,
                        message=(
                            f"{sid or 'Text'} uses '{snippet}', drifting from established form "
                            f"'{dom_label}' ({dom_count}x vs {min_count}x). Standardize on '{dom_label}'."
                        ),
                    )
                )

    return issues
