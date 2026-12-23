"""Deterministic sync of generated Overlord set IDs into project state and NSS exports."""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from .nss_exporter import _to_snake_id

_INT_EXT_PREFIX_RE = re.compile(r"^(?:INT\.?/EXT\.?|EXT\.?/INT\.?|INT\.?|EXT\.?|I/E\.?)\s+", re.IGNORECASE)
_TOD_SUFFIX_RE = re.compile(
    r"\s*[-–—]\s*(?:DAY|NIGHT|CONTINUOUS|LATER|DUSK|DAWN|MORNING|EVENING|SAME\s+TIME|MOMENTS\s+LATER)\s*$",
    re.IGNORECASE,
)
_SET_ID_LINE_RE = re.compile(r"^(\s*set_id:\s*)(\S+)(.*)$")
_SECTION_HEADER_RE = re.compile(r"^==\s*([A-Z0-9_ ]+?)\s*==$")


def _atomic_write_text(path: Path, text: str) -> None:
    """Atomically write UTF-8 text preserving exact line endings."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _clean_slug_for_key(raw: str) -> str:
    """Strip leading INT./EXT. and trailing time-of-day suffixes before snake-casing."""
    cleaned = (raw or "").strip()
    cleaned = _INT_EXT_PREFIX_RE.sub("", cleaned)
    cleaned = _TOD_SUFFIX_RE.sub("", cleaned)
    return _to_snake_id(cleaned, fallback="")


def _load_set_specs(set_spec_paths: list[str | Path] | None, warnings: list[str]) -> list[dict[str, Any]]:
    specs: list[dict[str, Any]] = []
    for raw_path in set_spec_paths or []:
        p = Path(raw_path)
        if not p.exists():
            warnings.append(f"Set spec file not found: {p}")
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("sets"), list) and len(data["sets"]) > 0:
            specs.extend(s for s in data["sets"] if isinstance(s, dict))
        elif isinstance(data, dict) and data.get("set_id"):
            specs.append(data)
        elif isinstance(data, list):
            specs.extend(s for s in data if isinstance(s, dict))
        else:
            warnings.append(f"Unrecognized set spec format in: {p}")
    return specs


def _discover_nss_files(proj_dir: Path, nss_paths: list[str | Path] | None, warnings: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()

    def _add(p: Path) -> None:
        rp = p.resolve()
        if rp not in seen:
            seen.add(rp)
            found.append(p)

    if nss_paths:
        for raw in nss_paths:
            p = Path(raw)
            if p.is_dir():
                for child in sorted(p.glob("*.nss.md")):
                    _add(child)
            elif p.is_file():
                _add(p)
            else:
                warnings.append(f"NSS path not found: {p}")
        return found

    episodes_dir = proj_dir / "exports" / "episodes"
    if episodes_dir.is_dir():
        for child in sorted(episodes_dir.glob("*.nss.md")):
            _add(child)
    exports_dir = proj_dir / "exports"
    if exports_dir.is_dir():
        for child in sorted(exports_dir.glob("*.nss.md")):
            _add(child)
    return found


def sync_project_set_ids(
    project_dir: str | Path,
    *,
    set_spec_paths: list[str | Path] | None = None,
    nss_paths: list[str | Path] | None = None,
    sets_dir: str | Path = "blender/sets",
    catalog_path: str | Path = "blender/standing_sets_catalog.json",
    dry_run: bool = False,
    allow_unbuilt: bool = False,
) -> dict[str, Any]:
    """Sync finalized Overlord set IDs into entities.json, NSS exports, and season_manifest.json.

    Preserves all per-scene NSS blocking/enrichment by rewriting only ``set_id:`` lines
    inside ``== SETS ==`` blocks within the ``/* ... ==*/`` header comment.
    """
    proj_dir = Path(project_dir).resolve()
    sets_path = Path(sets_dir)
    cat_path = Path(catalog_path)

    warnings: list[str] = []
    skipped_unbuilt: list[dict[str, str]] = []
    resolved_map: dict[str, str] = {}
    entities_updated: list[dict[str, str]] = []
    nss_files_updated: list[dict[str, Any]] = []
    manifest_updated: list[dict[str, Any]] = []

    # 1. Discover verified sets on disk and in the standing set catalog.
    blend_lower: dict[str, str] = {}
    if sets_path.is_dir():
        for bf in sorted(sets_path.glob("*.blend")):
            stem = bf.stem
            blend_lower[stem.lower()] = stem
    else:
        warnings.append(f"Sets directory not found: {sets_path}")

    catalog_sets: dict[str, Any] = {}
    catalog_lower: dict[str, str] = {}
    if cat_path.is_file():
        cat_data = json.loads(cat_path.read_text(encoding="utf-8"))
        raw_sets = cat_data.get("sets") if isinstance(cat_data, dict) else {}
        if isinstance(raw_sets, dict):
            catalog_sets = raw_sets
            for sid in catalog_sets:
                catalog_lower[sid.lower()] = sid
    else:
        warnings.append(f"Catalog file not found: {cat_path}")

    def _resolve_verified(candidate: str) -> str | None:
        key = (candidate or "").strip().lower()
        if not key:
            return None
        if key in blend_lower:
            return blend_lower[key]
        if key in catalog_lower:
            return catalog_lower[key]
        return None

    # 2. Parse optional --set-spec files.
    specs = _load_set_specs(set_spec_paths, warnings)
    spec_by_slug: dict[str, str] = {}
    spec_by_loc_id: dict[str, str] = {}
    spec_by_blueprint: dict[str, list[str]] = {}

    for spec in specs:
        target_id = str(spec.get("set_id") or "").strip()
        if not target_id:
            continue
        spec_by_slug.setdefault(target_id.lower(), target_id)
        canonical_name = str(spec.get("canonical_name") or "").strip()
        if canonical_name:
            cname_key = _to_snake_id(canonical_name, fallback="")
            if cname_key:
                spec_by_slug.setdefault(cname_key, target_id)
        slug_str = str(spec.get("slug") or "").strip()
        if slug_str:
            slug_norm = _clean_slug_for_key(slug_str)
            if slug_norm:
                spec_by_slug.setdefault(slug_norm, target_id)
        loc_key = str(spec.get("location_id") or "").strip()
        if loc_key:
            spec_by_loc_id.setdefault(loc_key, target_id)
        bp = str(spec.get("layout_blueprint") or "").strip()
        if bp:
            bucket = spec_by_blueprint.setdefault(bp, [])
            if target_id not in bucket:
                bucket.append(target_id)

    # 3. Target picker with verification check.
    def _pick_target(
        slug_key: str,
        *,
        loc_id: str | None = None,
        current_set_id: str | None = None,
    ) -> tuple[str | None, str | None, str | None]:
        """Return (resolved_id, skipped_candidate, reason)."""
        candidate: str | None = None
        if loc_id and loc_id in spec_by_loc_id:
            candidate = spec_by_loc_id[loc_id]
        elif slug_key and slug_key in spec_by_slug:
            candidate = spec_by_slug[slug_key]
        else:
            direct_slug = _resolve_verified(slug_key) if slug_key else None
            if direct_slug is not None:
                candidate = direct_slug
            elif loc_id and loc_id.lower() in blend_lower:
                candidate = blend_lower[loc_id.lower()]
            elif current_set_id and current_set_id in spec_by_blueprint:
                bp_candidates = spec_by_blueprint[current_set_id]
                if len(bp_candidates) == 1:
                    candidate = bp_candidates[0]

        if candidate is None:
            return None, None, None

        verified = _resolve_verified(candidate)
        if verified is not None:
            return verified, None, None
        if allow_unbuilt:
            return candidate, None, None
        return None, candidate, f"set_id '{candidate}' not found in {sets_path}/*.blend or {cat_path}"

    # 4. Sync state/entities.json (locations only; never rewrite unrelated files or props).
    entity_slug_to_set_id: dict[str, str] = {}
    entity_loc_to_set_id: dict[str, str] = {}
    entities_path = proj_dir / "state" / "entities.json"
    if entities_path.is_file():
        entities_data = json.loads(entities_path.read_text(encoding="utf-8"))
        locations = entities_data.get("locations") if isinstance(entities_data, dict) else None
        if isinstance(locations, dict):
            for loc_id, loc_obj in locations.items():
                if not isinstance(loc_obj, dict):
                    continue
                canonical_name = str(loc_obj.get("canonical_name") or loc_id)
                old_id = str(loc_obj.get("nss_set_id") or "")
                slug_key = _to_snake_id(canonical_name, fallback="")
                new_id, skipped_cand, reason = _pick_target(
                    slug_key, loc_id=loc_id, current_set_id=old_id
                )
                if skipped_cand and reason:
                    skipped_unbuilt.append(
                        {
                            "source": str(entities_path),
                            "key": loc_id,
                            "candidate_set_id": skipped_cand,
                            "reason": reason,
                        }
                    )
                    continue
                if new_id:
                    if slug_key:
                        entity_slug_to_set_id[slug_key] = new_id
                    entity_loc_to_set_id[loc_id] = new_id
                    resolved_map[loc_id] = new_id
                    if old_id and old_id != new_id:
                        resolved_map[old_id] = new_id
                    if new_id != old_id:
                        loc_obj["nss_set_id"] = new_id
                        entities_updated.append(
                            {
                                "loc_id": loc_id,
                                "canonical_name": canonical_name,
                                "old_set_id": old_id,
                                "new_set_id": new_id,
                            }
                        )
            if entities_updated and not dry_run:
                _atomic_write_text(entities_path, json.dumps(entities_data, indent=2) + "\n")

    # 5 & 6. Patch == SETS == blocks inside /* ... ==*/ header comment of each .nss.md file.
    nss_files = _discover_nss_files(proj_dir, nss_paths, warnings)
    total_nss_replacements = 0
    for nss_file in nss_files:
        # Read preserving exact CRLF/LF endings using newline="".
        with nss_file.open("r", encoding="utf-8", newline="") as fh:
            raw_text = fh.read()
        lines = raw_text.splitlines(keepends=True)

        in_header = False
        in_sets_section = False
        current_set_const: str | None = None
        file_changes: list[dict[str, Any]] = []
        new_lines: list[str] = []

        for line_no, full_line in enumerate(lines, start=1):
            if full_line.endswith("\r\n"):
                content, eol = full_line[:-2], "\r\n"
            elif full_line.endswith("\n"):
                content, eol = full_line[:-1], "\n"
            else:
                content, eol = full_line, ""

            stripped = content.strip()
            updated_content = content

            if not in_header and stripped.startswith("/*"):
                in_header = True
                after_open = stripped[2:].strip()
                hdr_match = _SECTION_HEADER_RE.match(after_open)
                if hdr_match:
                    in_sets_section = hdr_match.group(1).strip() == "SETS"
                    current_set_const = None
                if stripped.endswith("==*/") and stripped != "/*":
                    in_header = False
                    in_sets_section = False
                    current_set_const = None
                new_lines.append(updated_content + eol)
                continue

            if in_header:
                if stripped == "==*/" or stripped.endswith("==*/"):
                    in_header = False
                    in_sets_section = False
                    current_set_const = None
                    new_lines.append(updated_content + eol)
                    continue

                hdr_match = _SECTION_HEADER_RE.match(stripped)
                if hdr_match:
                    in_sets_section = hdr_match.group(1).strip() == "SETS"
                    current_set_const = None
                    new_lines.append(updated_content + eol)
                    continue

                if in_sets_section:
                    if stripped.startswith("#"):
                        current_set_const = stripped[1:].strip()
                    elif current_set_const:
                        m = _SET_ID_LINE_RE.match(content)
                        if m:
                            prefix, old_id, suffix = m.group(1), m.group(2), m.group(3)
                            header_slug = _to_snake_id(current_set_const, fallback="")
                            new_id, skipped_cand, reason = _pick_target(
                                header_slug, current_set_id=old_id
                            )
                            if skipped_cand and reason:
                                skipped_unbuilt.append(
                                    {
                                        "source": str(nss_file),
                                        "key": current_set_const,
                                        "candidate_set_id": skipped_cand,
                                        "reason": reason,
                                    }
                                )
                            else:
                                if not new_id and header_slug in entity_slug_to_set_id:
                                    new_id = entity_slug_to_set_id[header_slug]
                                if new_id:
                                    resolved_map[header_slug] = new_id
                                    if old_id and old_id != new_id:
                                        resolved_map.setdefault(old_id, new_id)
                                    if new_id != old_id:
                                        updated_content = f"{prefix}{new_id}{suffix}"
                                        file_changes.append(
                                            {
                                                "set_const": current_set_const,
                                                "old_set_id": old_id,
                                                "new_set_id": new_id,
                                                "line": line_no,
                                            }
                                        )

            new_lines.append(updated_content + eol)

        if file_changes:
            total_nss_replacements += len(file_changes)
            nss_files_updated.append({"path": str(nss_file), "changes": file_changes})
            if not dry_run:
                _atomic_write_text(nss_file, "".join(new_lines))

    # 7. Sync exports/season_manifest.json (if present).
    manifest_path = proj_dir / "exports" / "season_manifest.json"
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        asset_summary = manifest.get("asset_summary") if isinstance(manifest, dict) else None
        standing_sets = asset_summary.get("standing_sets") if isinstance(asset_summary, dict) else None
        if isinstance(standing_sets, list):
            for entry in standing_sets:
                if not isinstance(entry, dict):
                    continue
                loc_id = str(entry.get("loc_id") or "")
                canonical_name = str(entry.get("canonical_name") or "")
                old_id = str(entry.get("set_id") or "")
                slug_key = _to_snake_id(canonical_name, fallback="")

                new_id: str | None = (
                    entity_loc_to_set_id.get(loc_id)
                    or entity_slug_to_set_id.get(slug_key)
                )
                if not new_id:
                    picked_id, skipped_cand, reason = _pick_target(
                        slug_key, loc_id=loc_id or None, current_set_id=old_id
                    )
                    if skipped_cand and reason:
                        skipped_unbuilt.append(
                            {
                                "source": str(manifest_path),
                                "key": loc_id or canonical_name,
                                "candidate_set_id": skipped_cand,
                                "reason": reason,
                            }
                        )
                        continue
                    new_id = picked_id

                if new_id and new_id != old_id:
                    in_catalog = bool(new_id.lower() in catalog_lower or new_id.lower() in blend_lower)
                    entry["set_id"] = new_id
                    entry["in_catalog"] = in_catalog
                    manifest_updated.append(
                        {
                            "loc_id": loc_id,
                            "canonical_name": canonical_name,
                            "old_set_id": old_id,
                            "new_set_id": new_id,
                            "in_catalog": in_catalog,
                        }
                    )
            if manifest_updated and not dry_run:
                _atomic_write_text(manifest_path, json.dumps(manifest, indent=2) + "\n")

    return {
        "project_dir": str(proj_dir),
        "dry_run": dry_run,
        "resolved_map": resolved_map,
        "entities_updated": entities_updated,
        "nss_files_updated": nss_files_updated,
        "nss_replacements": total_nss_replacements,
        "manifest_updated": manifest_updated,
        "skipped_unbuilt": skipped_unbuilt,
        "warnings": warnings,
    }
