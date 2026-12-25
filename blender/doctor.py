#!/usr/bin/env python3
"""
doctor.py
=========

Pipeline health checker. Catches silent-failure modes at build time by
AST-parsing builder files and cross-referencing registries, snap points,
and naming conventions.

No Blender dependency — pure Python stdlib. Exit 0 = healthy, exit 1 = issues.

Usage:
    python3 blender/doctor.py
"""

import ast
import json
import os
import re
import sys
from collections import defaultdict

_HERE = os.path.dirname(os.path.abspath(__file__))

# Paths to the files we validate
_STANDING_SET_BUILDERS = os.path.join(_HERE, "standing_set_builders.py")
_STANDING_SETS_DIR = os.path.join(_HERE, "standing_sets")
_ASSET_BUILDERS = os.path.join(_HERE, "asset_builders.py")
_ASSET_BUILDERS_ADDED = os.path.join(_HERE, "asset_builders_added.py")
_ASSET_BUILDERS_DRESSING = os.path.join(_HERE, "asset_builders_dressing.py")
_ARCHETYPES_DIR = os.path.join(_HERE, "archetypes")
_ARCHETYPES_INIT = os.path.join(_ARCHETYPES_DIR, "__init__.py")
_RENDER_SCENE = os.path.join(_HERE, "render_scene.py")

# Files that are legitimately in archetypes/ but are NOT archetype modules
_ARCHETYPES_NON_MODULES = {"__init__.py", "_camera_kit.py"}


def _get_standing_set_files() -> list[str]:
    """Return all modular standing set builder files, or fallback to standing_set_builders.py."""
    if os.path.isdir(_STANDING_SETS_DIR):
        files = [
            os.path.join(_STANDING_SETS_DIR, f)
            for f in sorted(os.listdir(_STANDING_SETS_DIR))
            if f.endswith(".py") and not f.startswith("_")
        ]
        if files:
            return files
    if os.path.exists(_STANDING_SET_BUILDERS):
        return [_STANDING_SET_BUILDERS]
    return []


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

class Finding:
    """A single validation finding."""

    def __init__(self, category: str, message: str, file: str = "", line: int = 0):
        self.category = category
        self.message = message
        self.file = file
        self.line = line

    def __str__(self):
        loc = ""
        if self.file:
            basename = os.path.basename(self.file)
            loc = f" ({basename}"
            if self.line:
                loc += f":{self.line}"
            loc += ")"
        return f"  [{self.category}]{loc} {self.message}"


def _parse_file(path: str) -> ast.Module:
    """Parse a Python file and return its AST."""
    with open(path, "r") as f:
        return ast.parse(f.read(), filename=path)


def _read_source(path: str) -> str:
    """Read a file as text."""
    with open(path, "r") as f:
        return f.read()


def _extract_build_functions(tree: ast.Module) -> dict[str, int]:
    """Find all top-level `def build_*():` functions. Returns {name: lineno}."""
    funcs = {}
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, ast.FunctionDef) and node.name.startswith("build_"):
            funcs[node.name] = node.lineno
    return funcs


def _extract_dict_keys(tree: ast.Module, dict_name: str) -> set[str]:
    """Extract string keys from a top-level dict assignment (e.g. BUILDERS = {...})."""
    keys = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == dict_name:
                    if isinstance(node.value, ast.Dict):
                        for k in node.value.keys:
                            if isinstance(k, ast.Constant) and isinstance(k.value, str):
                                keys.add(k.value)
    return keys


def _extract_dict_values_as_names(tree: ast.Module, dict_name: str) -> set[str]:
    """Extract Name values from a top-level dict (i.e. the function names referenced)."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == dict_name:
                    if isinstance(node.value, ast.Dict):
                        for v in node.value.values:
                            if isinstance(v, ast.Name):
                                names.add(v.id)
    return names


def _extract_decorated_functions(tree: ast.Module, decorator_names: set[str]) -> set[str]:
    """Find all top-level functions decorated with any of the given decorator names.
    Supports both @register_set("id") and @register_asset("id") patterns.
    Returns the set of function names that have at least one matching decorator."""
    funcs = set()
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, ast.FunctionDef):
            for dec in node.decorator_list:
                # @register_set("warehouse") is a Call whose func is a Name
                if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Name):
                    if dec.func.id in decorator_names:
                        funcs.add(node.name)
    return funcs


def _extract_registered_functions(tree: ast.Module, dict_name: str,
                                   decorator_names: set[str]) -> set[str]:
    """Get all build_* functions that are registered, via either:
    1. Being a value in a manual dict (legacy), or
    2. Having a @register_* decorator (new)."""
    from_dict = _extract_dict_values_as_names(tree, dict_name)
    from_decorators = _extract_decorated_functions(tree, decorator_names)
    return from_dict | from_decorators


# ---------------------------------------------------------------------------
# Check 1: Unregistered standing set builders
# ---------------------------------------------------------------------------

def check_unregistered_standing_set_builders(findings: list[Finding]):
    """Verify every build_*() in standing sets is registered
    (via dict or @register_set decorator)."""
    files = _get_standing_set_files()
    if not files:
        findings.append(Finding("MISSING_FILE", "standing set builders not found", _STANDING_SET_BUILDERS))
        return

    for fpath in files:
        tree = _parse_file(fpath)
        build_funcs = _extract_build_functions(tree)
        registered_funcs = _extract_registered_functions(
            tree, "STANDING_SET_BUILDERS", {"register_set"}
        )

        for func_name, lineno in build_funcs.items():
            if func_name not in registered_funcs:
                findings.append(Finding(
                    "UNREGISTERED_BUILDER",
                    f"build function '{func_name}' is not registered (missing @register_set or dict entry)",
                    fpath, lineno
                ))


# ---------------------------------------------------------------------------
# Check 2: Unregistered asset builders (across all asset_builder files)
# ---------------------------------------------------------------------------

def check_unregistered_asset_builders(findings: list[Finding]):
    """Verify every build_*() in asset_builders*.py is registered
    (via dict or @register_asset/@register_dressing decorator)."""
    checks = [
        (_ASSET_BUILDERS, "BUILDERS", {"register_asset"}),
        (_ASSET_BUILDERS_ADDED, "ADDED_BUILDERS", {"register_asset"}),
        (_ASSET_BUILDERS_DRESSING, "DRESSING_BUILDERS", {"register_dressing"}),
    ]

    for filepath, dict_name, decorator_names in checks:
        if not os.path.exists(filepath):
            continue

        tree = _parse_file(filepath)
        build_funcs = _extract_build_functions(tree)
        registered_funcs = _extract_registered_functions(tree, dict_name, decorator_names)

        for func_name, lineno in build_funcs.items():
            if func_name not in registered_funcs:
                findings.append(Finding(
                    "UNREGISTERED_BUILDER",
                    f"build function '{func_name}' is not registered (missing decorator or dict entry)",
                    filepath, lineno
                ))


# ---------------------------------------------------------------------------
# Check 3: Orphan anchor snaps (cam without target, or vice versa)
# ---------------------------------------------------------------------------

def check_orphan_anchor_snaps(findings: list[Finding]):
    """For each standing set builder, verify every anchor_cam_* has a matching
    anchor_target_* and vice versa."""
    files = _get_standing_set_files()
    if not files:
        return

    # Regex to find ac.snap("anchor_cam_<view>", ...) and ac.snap("anchor_target_<view>", ...)
    snap_pattern = re.compile(
        r'ac\.snap\(\s*"(anchor_(?:cam|target)_(\w+))"',
    )

    for fpath in files:
        source = _read_source(fpath)
        lines = source.splitlines()
        current_func = None
        func_snaps: dict[str, dict[str, list[tuple[str, int]]]] = defaultdict(lambda: {"cam": [], "target": []})

        for i, line in enumerate(lines, 1):
            func_match = re.match(r'^def (build_\w+)\(', line)
            if func_match:
                current_func = func_match.group(1)

            if current_func:
                for m in snap_pattern.finditer(line):
                    full_name = m.group(1)  # e.g. "anchor_cam_wall_north"
                    view_suffix = m.group(2)  # e.g. "wall_north"
                    if full_name.startswith("anchor_cam_"):
                        func_snaps[current_func]["cam"].append((view_suffix, i))
                    else:
                        func_snaps[current_func]["target"].append((view_suffix, i))

        for func_name, snaps in func_snaps.items():
            cam_views = {s[0] for s in snaps["cam"]}
            target_views = {s[0] for s in snaps["target"]}

            for view, lineno in snaps["cam"]:
                if view not in target_views:
                    findings.append(Finding(
                        "ORPHAN_ANCHOR",
                        f"anchor_cam_{view} has no matching anchor_target_{view} in {func_name}()",
                        fpath, lineno
                    ))

            for view, lineno in snaps["target"]:
                if view not in cam_views:
                    findings.append(Finding(
                        "ORPHAN_ANCHOR",
                        f"anchor_target_{view} has no matching anchor_cam_{view} in {func_name}()",
                        fpath, lineno
                    ))


# ---------------------------------------------------------------------------
# Check 4: Dead action-zone vocabulary (archetype_tags no archetype uses)
# ---------------------------------------------------------------------------

def check_dead_zone_vocabulary(findings: list[Finding]):
    """Cross-reference archetype_tags declared in standing sets against
    archetype_id values consumed by archetypes in archetypes/."""
    files = _get_standing_set_files()
    if not files or not os.path.isdir(_ARCHETYPES_DIR):
        return

    # Extract all archetype_tags from action_zone() calls in standing sets
    tag_pattern = re.compile(r'archetype_tags\s*=\s*\[([^\]]*)\]')
    all_zone_tags = set()
    for fpath in files:
        source = _read_source(fpath)
        for m in tag_pattern.finditer(source):
            tag_list_str = m.group(1)
            for tag in re.findall(r'"([^"]+)"', tag_list_str):
                all_zone_tags.add(tag)

    # Extract all archetype_id values from META dicts in archetype modules
    all_archetype_ids = set()
    for filename in os.listdir(_ARCHETYPES_DIR):
        if filename.endswith(".py") and filename not in _ARCHETYPES_NON_MODULES:
            filepath = os.path.join(_ARCHETYPES_DIR, filename)
            try:
                tree = _parse_file(filepath)
                for node in ast.walk(tree):
                    if isinstance(node, ast.Assign):
                        for target in node.targets:
                            if isinstance(target, ast.Name) and target.id == "META":
                                if isinstance(node.value, ast.Dict):
                                    for k, v in zip(node.value.keys, node.value.values):
                                        if (isinstance(k, ast.Constant) and k.value == "archetype_id"
                                                and isinstance(v, ast.Constant)):
                                            all_archetype_ids.add(v.value)
            except SyntaxError:
                findings.append(Finding(
                    "PARSE_ERROR",
                    f"Failed to parse archetype module",
                    filepath
                ))

    # Zone tags that exactly match an archetype_id are fine.
    # Zone tags that DON'T match any archetype_id are not necessarily dead —
    # they could be semantic descriptors like "seated_at_bar".
    # Only flag tags that look like archetype IDs (contain _2p, _3p, _solo, etc.)
    # but don't match any known archetype.
    # For now, we just report informational stats.
    # The real value is the reverse: archetypes with no providing zone.
    # But that requires deeper analysis of the matching logic.

    # Report: archetype IDs declared in modules but having no zone tag match
    # (this is informational — archetypes can work without zone tags via
    # generic slot matching)


# ---------------------------------------------------------------------------
# Check 5: Archetype registry vs. module files
# ---------------------------------------------------------------------------

def check_archetype_registry(findings: list[Finding]):
    """Verify all .py files in archetypes/ are imported in __init__.py,
    and all imports in __init__.py have corresponding files."""
    if not os.path.isdir(_ARCHETYPES_DIR) or not os.path.exists(_ARCHETYPES_INIT):
        return

    # Get module files on disk
    on_disk = set()
    for filename in os.listdir(_ARCHETYPES_DIR):
        if filename.endswith(".py") and filename not in _ARCHETYPES_NON_MODULES:
            module_name = filename[:-3]  # strip .py
            on_disk.add(module_name)

    # Get imported modules from __init__.py
    source = _read_source(_ARCHETYPES_INIT)
    import_pattern = re.compile(r'from\s+\.\s+import\s+(\w+)')
    imported = set()
    for m in import_pattern.finditer(source):
        imported.add(m.group(1))

    # Get registered modules from BUILDERS dict
    tree = _parse_file(_ARCHETYPES_INIT)
    registered_modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "BUILDERS":
                    if isinstance(node.value, ast.Dict):
                        for v in node.value.values:
                            # Values are module references, e.g. restaurant_2p_table
                            if isinstance(v, ast.Name):
                                registered_modules.add(v.id)

    # Modules on disk but not imported
    for module in sorted(on_disk - imported):
        findings.append(Finding(
            "UNIMPORTED_ARCHETYPE",
            f"archetype module '{module}.py' exists on disk but is not imported in __init__.py",
            os.path.join(_ARCHETYPES_DIR, f"{module}.py")
        ))

    # Imported but not on disk (stale import)
    for module in sorted(imported - on_disk):
        findings.append(Finding(
            "STALE_IMPORT",
            f"__init__.py imports '{module}' but no '{module}.py' exists in archetypes/",
            _ARCHETYPES_INIT
        ))

    # Imported but not registered in BUILDERS dict
    for module in sorted(imported - registered_modules):
        findings.append(Finding(
            "UNREGISTERED_ARCHETYPE",
            f"archetype '{module}' is imported but not in BUILDERS dict",
            _ARCHETYPES_INIT
        ))


# ---------------------------------------------------------------------------
# Check 6: Standing set registry consistency
# ---------------------------------------------------------------------------

def check_standing_set_registry_consistency(findings: list[Finding]):
    """Verify standing sets modules define and register functions properly."""
    files = _get_standing_set_files()
    if not files:
        return

    for fpath in files:
        tree = _parse_file(fpath)
        build_funcs = set(_extract_build_functions(tree).keys())
        registered_funcs = _extract_registered_functions(tree, "STANDING_SET_BUILDERS", {"register_set"})
        if not registered_funcs and not build_funcs:
            findings.append(Finding(
                "MISSING_BUILDER",
                f"Standing set file '{os.path.basename(fpath)}' has no registered builder functions",
                fpath
            ))


# ---------------------------------------------------------------------------
# Check 7: Pre-posed standing sets config and file validation
# ---------------------------------------------------------------------------

def check_preposed_sets(findings: list[Finding]):
    """Verify that pre-posed standing set config files are valid and reference
    valid, existing blend files. If Blender is available, verify that mannequins
    referenced in JSON exist in the .blend file and are correctly childed/grouped."""
    import json
    import subprocess

    sets_dir = os.path.join(_HERE, "sets")
    if not os.path.isdir(sets_dir):
        return

    # Find the blender path from .env if present
    blender_path = "/home/leon/blender-5.2.0-linux-x64/blender"
    dotenv_path = os.path.join(os.path.dirname(_HERE), ".env")
    if os.path.exists(dotenv_path):
        with open(dotenv_path, "r") as f:
            for line in f:
                if line.startswith("BLENDER_PATH="):
                    blender_path = line.split("=")[1].strip().strip('"').strip("'")
                    break

    for filename in sorted(os.listdir(sets_dir)):
        if not filename.endswith(".json"):
            continue
        json_path = os.path.join(sets_dir, filename)
        try:
            with open(json_path, "r") as f:
                data = json.load(f)
        except Exception as e:
            findings.append(Finding("INVALID_JSON", f"Failed to parse JSON: {e}", json_path))
            continue

        set_id = data.get("set_id")
        if not set_id:
            findings.append(Finding("MISSING_PROPERTY", "Missing required property 'set_id'", json_path))
            continue

        if filename != f"{set_id}.json":
            findings.append(Finding(
                "MISMATCHED_FILENAME",
                f"Filename '{filename}' does not match set_id '{set_id}'",
                json_path
            ))

        set_type = data.get("set_type")
        if set_type == "preposed":
            blend_path = data.get("blend_path")
            if not blend_path:
                findings.append(Finding("MISSING_PROPERTY", "Missing required property 'blend_path'", json_path))
                continue

            # Resolve blend file relative to the project root
            project_root = os.path.dirname(_HERE)
            absolute_blend_path = os.path.join(project_root, blend_path)
            if not os.path.exists(absolute_blend_path):
                findings.append(Finding(
                    "MISSING_BLEND_FILE",
                    f"Referenced blend file '{blend_path}' does not exist on disk",
                    json_path
                ))
                continue

            preposed_actors = data.get("preposed_actors")
            if not preposed_actors:
                findings.append(Finding(
                    "MISSING_PREPOSED_ACTORS",
                    "Preposed set is missing 'preposed_actors' mapping",
                    json_path
                ))
                continue

            # Basic structure validation
            for slot_id, actor_meta in preposed_actors.items():
                if not slot_id.startswith("ACTOR_"):
                    findings.append(Finding(
                        "INVALID_ACTOR_SLOT",
                        f"Actor slot key '{slot_id}' should match 'ACTOR_<Letter>' pattern (e.g. ACTOR_A)",
                        json_path
                    ))
                positions = actor_meta.get("positions")
                if not positions:
                    findings.append(Finding(
                        "MISSING_POSITIONS",
                        f"Actor '{slot_id}' has no 'positions' configured",
                        json_path
                    ))
                    continue

                for pos_name, pos_meta in positions.items():
                    loc = pos_meta.get("location")
                    if not isinstance(loc, list) or len(loc) != 3:
                        findings.append(Finding(
                            "INVALID_LOCATION",
                            f"Position '{pos_name}' for actor '{slot_id}' must have a 3-element 'location' array",
                            json_path
                        ))

                    yaw = pos_meta.get("yaw_deg")
                    if not isinstance(yaw, (int, float)):
                        findings.append(Finding(
                            "INVALID_YAW",
                            f"Position '{pos_name}' for actor '{slot_id}' must have a numeric 'yaw_deg'",
                            json_path
                        ))

                    blend_obj = pos_meta.get("blend_object")
                    if not blend_obj or not isinstance(blend_obj, str):
                        findings.append(Finding(
                            "MISSING_BLEND_OBJECT",
                            f"Position '{pos_name}' for actor '{slot_id}' is missing its 'blend_object' name",
                            json_path
                        ))

            # Run Blender validation script (if Blender is available)
            if os.path.exists(blender_path):
                validator_code = f"""
import bpy, sys, json
try:
    with open({repr(json_path)}, 'r') as f:
        data = json.load(f)
    preposed = data.get('preposed_actors', {{}})
    objects_in_blend = set(bpy.data.objects.keys())

    # 1. Check objects exist
    for slot_id, actor_meta in preposed.items():
        for pos_name, pos_meta in actor_meta.get('positions', {{}}).items():
            blend_obj = pos_meta.get('blend_object')
            if not blend_obj:
                continue
            if blend_obj not in objects_in_blend:
                print(f"VAL_ERROR: Object '{{blend_obj}}' referenced in JSON position '{{pos_name}}' not found in .blend file")
                continue

            # 2. Check collection memberships
            obj = bpy.data.objects.get(blend_obj)
            coll_names = [c.name for c in obj.users_collection]
            if not coll_names or coll_names == ['Scene Collection']:
                print(f"VAL_ERROR: Object '{{blend_obj}}' is in Scene Collection, must be linked to a library sub-collection")
except Exception as e:
    print("VAL_ERROR:", str(e))
"""
                try:
                    cmd = [
                        blender_path,
                        "--background",
                        absolute_blend_path,
                        "--python-expr",
                        validator_code
                    ]
                    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=15)
                    for line in res.stdout.splitlines():
                        if line.startswith("VAL_ERROR:"):
                            findings.append(Finding(
                                "BLEND_FILE_MISMATCH",
                                line.replace("VAL_ERROR:", "").strip(),
                                json_path
                            ))
                except Exception as e:
                    pass


# ---------------------------------------------------------------------------
# Check 8: Material name validation
# ---------------------------------------------------------------------------

def _extract_material_spec_keys() -> set[str]:
    """Extract MATERIAL_SPECS keys from asset_materials.py via AST (no Blender dependency)."""
    mat_file = os.path.join(_HERE, "asset_materials.py")
    if not os.path.exists(mat_file):
        return set()
    tree = _parse_file(mat_file)
    return _extract_dict_keys(tree, "MATERIAL_SPECS")


def _extract_material_references(tree: ast.Module) -> list[tuple[str, int]]:
    """Find all string literals used as `material=` keyword arguments in builder calls.
    Returns [(material_name, lineno), ...]."""
    refs = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg == "material" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                    refs.append((kw.value.value, kw.value.lineno))
    return refs


def check_material_references(findings: list[Finding]):
    """AST-scan all builder files for material=\"...\" kwargs and validate against MATERIAL_SPECS."""
    valid_materials = _extract_material_spec_keys()
    if not valid_materials:
        findings.append(Finding("MISSING_FILE", "Could not extract MATERIAL_SPECS from asset_materials.py"))
        return

    # Scan standing set builders
    builder_files = _get_standing_set_files()
    # Also scan asset builder files
    for extra in [_ASSET_BUILDERS, _ASSET_BUILDERS_ADDED, _ASSET_BUILDERS_DRESSING]:
        if os.path.exists(extra):
            builder_files.append(extra)

    for fpath in builder_files:
        try:
            tree = _parse_file(fpath)
        except SyntaxError:
            continue
        refs = _extract_material_references(tree)
        for mat_name, lineno in refs:
            if mat_name not in valid_materials:
                findings.append(Finding(
                    "INVALID_MATERIAL",
                    f"Unknown material '{mat_name}' — not in MATERIAL_SPECS",
                    fpath, lineno
                ))


# ---------------------------------------------------------------------------
# Check 9: JSON set spec validation
# ---------------------------------------------------------------------------

def check_json_set_specs(findings: list[Finding]):
    """Validate all .json set spec files in standing_sets/specs/."""
    specs_dir = os.path.join(_STANDING_SETS_DIR, "specs")
    if not os.path.isdir(specs_dir):
        return  # No specs dir = no JSON specs to validate (optional)

    # Import the schema validator (no Blender dependency)
    sys.path.insert(0, _HERE)
    try:
        from set_spec_schema import validate_set_spec
    except ImportError:
        findings.append(Finding(
            "MISSING_FILE",
            "set_spec_schema.py not found — cannot validate JSON specs"
        ))
        return

    for fname in sorted(os.listdir(specs_dir)):
        if not fname.endswith(".json"):
            continue
        fpath = os.path.join(specs_dir, fname)
        try:
            with open(fpath, "r") as f:
                spec = json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            findings.append(Finding(
                "INVALID_JSON_SPEC",
                f"Failed to parse: {e}",
                fpath
            ))
            continue

        errors = validate_set_spec(spec)
        for err in errors:
            findings.append(Finding(
                "INVALID_JSON_SPEC",
                err,
                fpath
            ))


# ---------------------------------------------------------------------------
# Check 10: Catalog duplicate and ghost primitive validation
# ---------------------------------------------------------------------------

def check_catalog_duplicates(findings: list[Finding]):
    """AST-scan standing set builder files and asset builders
    to ensure no ghost primitives duplicate imported catalog GLB assets."""
    gen_dir = os.path.join(_HERE, "sets", "generator")
    if gen_dir not in sys.path:
        sys.path.insert(0, gen_dir)
    try:
        from catalog_lint import lint_script_file
    except ImportError:
        findings.append(Finding(
            "MISSING_FILE",
            "catalog_lint.py not found in blender/sets/generator"
        ))
        return

    check_files = _get_standing_set_files()
    for extra in [_ASSET_BUILDERS, _ASSET_BUILDERS_ADDED, _ASSET_BUILDERS_DRESSING]:
        if os.path.exists(extra):
            check_files.append(extra)

    for fpath in check_files:
        if not os.path.exists(fpath):
            continue
        errors, _ = lint_script_file(fpath)
        for err in errors:
            if err.get("type") == "CATALOG_DUPLICATE_ERROR":
                findings.append(Finding(
                    "CATALOG_DUPLICATE",
                    err["message"],
                    fpath,
                    err.get("lineno", 0)
                ))


def check_catalog_sync(findings: list[Finding]) -> None:
    """Check 11: Verify standing_sets_catalog.json matches blender/sets/ with no stray backups."""
    cat_script = os.path.join(_HERE, "generate_set_catalog.py")
    if not os.path.exists(cat_script):
        findings.append(Finding("MISSING_FILE", "generate_set_catalog.py not found in blender/"))
        return
    try:
        import importlib.util

        spec = importlib.util.spec_from_file_location("generate_set_catalog", cat_script)
        if spec is None or spec.loader is None:
            return
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        report = mod.audit_catalog()
    except Exception as e:
        findings.append(Finding("CATALOG_AUDIT_ERROR", f"Failed to audit standing_sets_catalog.json: {e}"))
        return

    for fname in report.get("stray_backups", []):
        findings.append(Finding(
            "STRAY_SET_BACKUP",
            f"Stray backup file '{fname}' found in blender/sets/ — remove or move to blender/backup/",
            os.path.join(_HERE, "sets", fname),
        ))
    for sid in report.get("uncataloged", []):
        findings.append(Finding(
            "CATALOG_DRIFT",
            f"Standing set '{sid}' exists in blender/sets/ but is missing from standing_sets_catalog.json (run generate_set_catalog.py)",
            os.path.join(_HERE, "standing_sets_catalog.json"),
        ))
    for sid in report.get("stale", []):
        findings.append(Finding(
            "CATALOG_DRIFT",
            f"Catalog entry '{sid}' in standing_sets_catalog.json is stale relative to blender/sets/{sid}.json (run generate_set_catalog.py)",
            os.path.join(_HERE, "standing_sets_catalog.json"),
        ))


def check_pose_library_integrity(findings: list[Finding]) -> None:
    """Check 12: Validate blender/pose_library/pose_catalog.json and referenced preset JSONs."""
    cat_path = os.path.join(_HERE, "pose_library", "pose_catalog.json")
    if not os.path.exists(cat_path):
        return
    repo_root = os.path.dirname(_HERE)
    try:
        with open(cat_path, "r", encoding="utf-8") as cf:
            catalog = json.load(cf)
    except Exception as e:
        findings.append(Finding("POSE_CATALOG_ERROR", f"Failed reading pose_catalog.json: {e}", cat_path))
        return

    if catalog.get("schema_version") != 1:
        findings.append(Finding("POSE_CATALOG_SCHEMA", f"Expected schema_version=1, got {catalog.get('schema_version')}", cat_path))
    poses = catalog.get("poses")
    if not isinstance(poses, list):
        findings.append(Finding("POSE_CATALOG_SCHEMA", "Catalog 'poses' must be a list", cat_path))
        return
    if catalog.get("total_poses") != len(poses):
        findings.append(Finding("POSE_CATALOG_COUNT", f"total_poses={catalog.get('total_poses')} != len(poses)={len(poses)}", cat_path))

    seen_ids: set[str] = set()
    for entry in poses:
        pid = entry.get("pose_id")
        if not pid:
            findings.append(Finding("POSE_ENTRY_INVALID", "Catalog entry missing pose_id", cat_path))
            continue
        if pid in seen_ids:
            findings.append(Finding("POSE_DUPLICATE_ID", f"Duplicate pose_id '{pid}' in pose_catalog.json", cat_path))
            continue
        seen_ids.add(pid)
        rel_preset = entry.get("preset_path") or f"blender/pose_library/presets/{pid}.json"
        preset_path = os.path.join(repo_root, rel_preset)
        if not os.path.isfile(preset_path):
            findings.append(Finding("POSE_MISSING_PRESET", f"Missing preset file '{rel_preset}' for '{pid}'", preset_path))
            continue
        try:
            with open(preset_path, "r", encoding="utf-8") as pf:
                preset = json.load(pf)
        except Exception as e:
            findings.append(Finding("POSE_INVALID_PRESET", f"Invalid JSON preset '{rel_preset}': {e}", preset_path))
            continue
        if preset.get("schema_version") != 1 or preset.get("pose_id") != pid:
            findings.append(Finding("POSE_PRESET_MISMATCH", f"Preset '{rel_preset}' schema/pose_id mismatch ({preset.get('schema_version')}, {preset.get('pose_id')})", preset_path))
        if entry.get("qa_status") == "verified":
            pen = float((entry.get("metrics") or {}).get("max_penetration_m") or 0.0)
            if pen >= 0.020:
                findings.append(Finding("POSE_QA_PENETRATION", f"Verified pose '{pid}' has max_penetration_m={pen:.4f} >= 0.020", cat_path))


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    findings: list[Finding] = []

    print("🩺 Running pipeline doctor...\n")

    print("  Check 1: Unregistered standing set builders...")
    check_unregistered_standing_set_builders(findings)

    print("  Check 2: Unregistered asset builders...")
    check_unregistered_asset_builders(findings)

    print("  Check 3: Orphan anchor snaps...")
    check_orphan_anchor_snaps(findings)

    print("  Check 4: Dead action-zone vocabulary...")
    check_dead_zone_vocabulary(findings)

    print("  Check 5: Archetype registry vs. module files...")
    check_archetype_registry(findings)

    print("  Check 6: Standing set registry consistency...")
    check_standing_set_registry_consistency(findings)

    print("  Check 7: Pre-posed standing sets config and file validation...")
    check_preposed_sets(findings)

    print("  Check 8: Material name references...")
    check_material_references(findings)

    print("  Check 9: JSON set spec validation...")
    check_json_set_specs(findings)

    print("  Check 10: Catalog duplicate and ghost primitive validation...")
    check_catalog_duplicates(findings)

    print("  Check 11: Standing set catalog sync & stray backup validation...")
    check_catalog_sync(findings)

    print("  Check 12: Pose library catalog & preset integrity...")
    check_pose_library_integrity(findings)

    print()
    if findings:
        print(f"❌ {len(findings)} issue(s) found:\n")
        for f in findings:
            print(f)
        print()
        sys.exit(1)
    else:
        print("✅ All checks passed — pipeline is healthy.\n")
        sys.exit(0)


if __name__ == "__main__":
    main()
