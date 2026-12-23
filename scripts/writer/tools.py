"""Custom tools for the micro-video script writer agent pipeline."""

import os
import re
import sys
import json
import subprocess

def create_tools(session_dir: str, genre_id: str = "one_room_mystery"):
    """Factory returning custom tool closures bound to session_dir and genre_id."""

    workspace_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    script_path = os.path.join(session_dir, "draft.nss.md")
    genre_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "genres", genre_id)
    header_snippet_path = os.path.join(session_dir, "header.nss.snippet")

    def write_screenplay(nss_content: str) -> str:
        """Saves the complete NSS screenplay content to the draft file in the current session.

        Args:
            nss_content: Complete screenplay formatted in Noosphere Screenplay Syntax (NSS).
        """
        if not nss_content or not nss_content.strip():
            return "Error: Cannot write empty screenplay content."

        # If header snippet was compiled, ALWAYS lock it cleanly as the canonical header
        # so the writer cannot overwrite Title / CAST / PROPS / ZONES / SETS in Stage 2A/2B/3.
        if os.path.exists(header_snippet_path):
            try:
                with open(header_snippet_path, "r", encoding="utf-8") as hf:
                    header = hf.read().strip()
            except Exception:
                header = ""
            if header:
                if re.search(r"==\\?\*/", nss_content):
                    body_stripped = re.split(r"==\\?\*/", nss_content, maxsplit=1)[1].strip()
                else:
                    raw_lines = nss_content.lstrip().splitlines()
                    idx = 0
                    meta_re = re.compile(
                        r"^(?:Title|Author|Draft date|Format|Genre|Global Style)\s*:.*$"
                    )
                    if raw_lines and meta_re.match(raw_lines[0].strip()):
                        while idx < len(raw_lines) and (
                            not raw_lines[idx].strip() or meta_re.match(raw_lines[idx].strip())
                        ):
                            idx += 1
                    body_stripped = "\n".join(raw_lines[idx:]).strip()

                if not body_stripped:
                    return (
                        "Error: Screenplay body is empty after boneyard header. "
                        "Please include the full scene beats and dialogue."
                    )

                header_lines = header.splitlines()
                body_lines = body_stripped.splitlines()
                header_last_line = header_lines[-1].strip() if header_lines else ""
                body_first_line = body_lines[0].strip() if body_lines else ""
                if header_last_line.startswith("#") and body_first_line == header_last_line:
                    body_stripped = "\n".join(body_lines[1:]).lstrip()
                elif header_last_line.startswith("#") and re.match(r"^#[A-Z][A-Z0-9_]*$", body_first_line):
                    if body_first_line not in header:
                        body_stripped = "\n".join(body_lines[1:]).lstrip()
                    else:
                        header = "\n".join(header_lines[:-1]).rstrip()

                nss_content = f"{header}\n\n{body_stripped}"

        # Back up previous versions if present
        backup_msg = ""
        if os.path.exists(script_path):
            i = 1
            while True:
                backup_name = f"draft_{i:03d}.nss.md"
                backup_path = os.path.join(session_dir, backup_name)
                if not os.path.exists(backup_path):
                    break
                i += 1
            try:
                import shutil
                shutil.copy2(script_path, backup_path)
                backup_msg = f" (Backed up previous draft to {backup_name})"
            except Exception as e:
                backup_msg = f" (Warning: backup failed: {e})"

        try:
            final_nss = nss_content.strip() + "\n"
            with open(script_path, "w", encoding="utf-8") as f:
                f.write(final_nss)
            try:
                from nss_compiler import render_clean_screenplay
                clean_path = os.path.join(session_dir, "draft.clean.md")
                with open(clean_path, "w", encoding="utf-8") as cf:
                    cf.write(render_clean_screenplay(final_nss))
            except Exception:
                pass
            return f"Successfully wrote NSS screenplay to {script_path}.{backup_msg}"
        except Exception as e:
            return f"Error writing screenplay file: {e}"

    def read_screenplay() -> str:
        """Reads the current on-disk NSS screenplay draft (`draft.nss.md`) verbatim."""
        if not os.path.exists(script_path):
            return "Error: No draft screenplay found on disk yet. Write a screenplay first."
        try:
            with open(script_path, "r", encoding="utf-8") as f:
                return f.read()
        except Exception as e:
            return f"Error reading screenplay file: {e}"

    def lint_screenplay(mode: str = "draft") -> str:
        """Runs the NSS linter CLI tool against the current draft screenplay.

        Args:
            mode: 'draft' (allows ? stubs) or 'render' (strict validation).
        """
        if not os.path.exists(script_path):
            return "Error: No draft screenplay found to lint. Write a screenplay first."

        try:
            try:
                from verify_script import (
                    _format_diagnostics,
                    count_compiled_header_lines,
                    run_nss_linter,
                    split_lint_diagnostics,
                )
            except ImportError:
                from scripts.writer.verify_script import (
                    _format_diagnostics,
                    count_compiled_header_lines,
                    run_nss_linter,
                    split_lint_diagnostics,
                )

            _lint_ok, diagnostics, lint_error = run_nss_linter(script_path, workspace_dir, mode)
            if lint_error:
                return f"Error executing linter: {lint_error}"

            header_line_count = 0
            if os.path.exists(header_snippet_path):
                with open(script_path, "r", encoding="utf-8") as sf:
                    script_text = sf.read()
                with open(header_snippet_path, "r", encoding="utf-8") as hf:
                    compiled_header_text = hf.read()
                header_line_count = count_compiled_header_lines(script_text, compiled_header_text)

            header_diags, body_diags = split_lint_diagnostics(diagnostics, header_line_count)
            body_errors = [d for d in body_diags if getattr(d, "severity", "") == "error"]
            parts: list[str] = []
            if body_diags:
                if body_errors:
                    parts.append(f"Body lint FAILED ({len(body_errors)} body error(s) to fix):")
                else:
                    parts.append("Body lint PASSED (0 body errors).")
                parts.append(_format_diagnostics(body_diags))
            else:
                parts.append("Body lint PASSED (0 errors, 0 warnings).")

            if header_diags:
                parts.append(
                    f"[Note: {len(header_diags)} diagnostic(s) inside the locked compiled header "
                    f"(lines 1..{header_line_count}) are compiler-owned and CANNOT be edited via "
                    f"write_screenplay — ignore them and fix ONLY body diagnostics above.]"
                )
            return "\n".join(parts)
        except ImportError:
            pass

        catalog_path = os.path.join(workspace_dir, "blender", "standing_sets_catalog.json")
        cmd = ["npx", "tsx", "scripts/generator/cli.ts", "lint", script_path]
        if os.path.exists(catalog_path):
            cmd.extend(["--registry", catalog_path])
        if mode == "draft":
            cmd.append("--draft")

        try:
            result = subprocess.run(
                cmd,
                cwd=workspace_dir,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=15,
            )
            return result.stdout.strip()
        except subprocess.TimeoutExpired:
            return "Error: Linter execution timed out (15s limit)."
        except Exception as e:
            return f"Error executing linter: {e}"

    def query_standing_sets(query: str = None) -> str:
        """Queries the physical 3D standing set asset catalog to find matching location set_ids and zones.

        Args:
            query: Search keyword matching set_id, summary, or description (e.g. 'office', 'hospital', 'store', 'bar').
        """
        catalog_path = os.path.join(workspace_dir, "blender", "standing_sets_catalog.json")
        if not os.path.exists(catalog_path):
            return "Error: Standing sets catalog file not found."

        try:
            with open(catalog_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            return f"Error loading catalog: {e}"

        sets = data.get("sets", {})
        if not sets:
            return "No standing sets found in catalog."

        if query:
            q_lower = query.strip().lower()
            matching = {}
            for set_id, sdata in sets.items():
                summary = sdata.get("summary", "").lower()
                desc = sdata.get("description", "").lower()
                if q_lower in set_id.lower() or q_lower in summary or q_lower in desc:
                    matching[set_id] = sdata
            sets = matching

        if not sets:
            return f"No standing sets match query '{query}'."

        from nss_compiler import select_playable_catalog_zones

        results = []
        for set_id, sdata in list(sets.items())[:10]:  # Limit to 10 candidates
            summary = sdata.get("summary", "")
            dims = sdata.get("dimensions_m", [])
            dim_str = f"{dims[0]}m x {dims[1]}m x {dims[2]}m" if len(dims) == 3 else "N/A"
            playable = select_playable_catalog_zones(
                sdata.get("action_zones", []), limit=8, wall_features=sdata.get("wall_features")
            )
            zones = [z.get("name", "") for z in playable if z.get("name")]
            zone_str = ", ".join(zones)
            results.append(
                f"- set_id: '{set_id}' | Summary: {summary} | Dimensions: {dim_str} | Key Zones: [{zone_str}]"
            )

        return f"Found {len(sets)} matching standing set(s):\n" + "\n".join(results)

    def read_genre_example() -> str:
        """Reads the golden example screenplay for the current genre."""
        example_path = os.path.join(genre_dir, "example.nss.md")
        if not os.path.exists(example_path):
            return "Error: No golden example found for this genre."

        try:
            with open(example_path, "r", encoding="utf-8") as f:
                return f.read()
        except Exception as e:
            return f"Error reading genre example: {e}"

    write_screenplay.__name__ = "write_screenplay"
    read_screenplay.__name__ = "read_screenplay"
    lint_screenplay.__name__ = "lint_screenplay"
    query_standing_sets.__name__ = "query_standing_sets"
    read_genre_example.__name__ = "read_genre_example"

    return [write_screenplay, read_screenplay, lint_screenplay, query_standing_sets, read_genre_example]
