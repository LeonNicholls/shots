#!/usr/bin/env python3
"""
catalog_lint.py
===============

Pure Python AST-based linter that verifies Blender scene-building scripts
do not introduce ghost primitive meshes (cubes, cylinders, cones, spheres) that
duplicate imported 3D GLB catalog assets, and warns when common objects with
dedicated catalog counterparts are constructed procedurally without justification.

No Blender runtime dependencies — executes in milliseconds.
"""

import ast
import difflib
import json
import os
import re
import sys
from typing import Dict, List, Optional, Set, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CATALOG_PATH = os.path.abspath(
    os.path.join(_HERE, "..", "..", "assets", "asset_catalog.json")
)
DEFAULT_SCENE_LIB_PATH = os.path.join(_HERE, "scene_lib.py")
_SCENE_LIB_SIG_CACHE: Dict[str, Dict] = {}


def _load_scene_lib_signatures(scene_lib_path: str = DEFAULT_SCENE_LIB_PATH) -> Dict[str, Dict]:
    """Parse exported top-level function signatures from scene_lib.py via AST (cached)."""
    abs_path = os.path.abspath(scene_lib_path)
    if abs_path in _SCENE_LIB_SIG_CACHE:
        return _SCENE_LIB_SIG_CACHE[abs_path]
    if not os.path.exists(abs_path):
        return {}
    try:
        with open(abs_path, "r", encoding="utf-8") as f:
            src = f.read()
        lib_tree = ast.parse(src, filename=abs_path)
    except Exception:
        return {}

    sigs: Dict[str, Dict] = {}
    for stmt in lib_tree.body:
        if not isinstance(stmt, ast.FunctionDef) or stmt.name.startswith("_"):
            continue
        args_obj = stmt.args
        pos_names = [a.arg for a in args_obj.posonlyargs] + [a.arg for a in args_obj.args]
        kwonly_names = [a.arg for a in args_obj.kwonlyargs]
        reg_pos_names = [a.arg for a in args_obj.args]
        all_kw_names = set(reg_pos_names) | set(kwonly_names)
        required_pos_count = len(pos_names) - len(args_obj.defaults)
        required_kwonly = {
            a.arg
            for a, d in zip(args_obj.kwonlyargs, args_obj.kw_defaults)
            if d is None
        }
        try:
            sig_str = f"{stmt.name}({ast.unparse(args_obj)})"
        except Exception:
            sig_str = f"{stmt.name}(...)"
        sigs[stmt.name] = {
            "pos_names": pos_names,
            "kwonly_names": kwonly_names,
            "all_kw_names": all_kw_names,
            "required_pos_count": required_pos_count,
            "required_kwonly": required_kwonly,
            "has_vararg": args_obj.vararg is not None,
            "has_kwarg": args_obj.kwarg is not None,
            "signature": sig_str,
        }
    _SCENE_LIB_SIG_CACHE[abs_path] = sigs
    return sigs

# Architectural, structural, and tooling terms exempt from catalog duplicate checks
EXEMPT_STRUCTURAL_TOKENS = {
    "wall", "walls", "floor", "ceiling", "baseboard", "crown", "rail",
    "trim", "lintel", "sill", "casing", "partition", "beam",
    "pillar", "column", "pier", "step", "threshold", "room", "exterior",
    "backdrop", "curtain", "blind", "cornice", "soffit", "ground",
    "root", "empty", "null", "group", "anchor", "snap", "zone",
    "collision", "proxy", "marker", "guide", "helper", "baffle",
    "conduit", "pipe", "bracket", "shelf", "counter", "countertop", "molding", "stud", "joist",
    "window", "win", "glazing", "mullion", "sash", "casement", "jamb", "entablature", "transom", "pediment", "architrave"
}

# Location, zone, and spatial prefixes that indicate WHERE an item is placed,
# rather than WHAT the item is. These must not trigger duplicate errors across
# different items placed on the same surface (e.g. Sideboard_Tray vs Sideboard_Glass).
LOCATION_PREFIXES = {
    "sideboard", "desk", "table", "shelf", "counter", "mantel", "bar",
    "bedside", "nightstand", "vanity", "credenza", "kitchen", "office",
    "room", "captain", "visitor", "east", "west", "north", "south",
    "room", "lead", "host", "visitor", "primary", "secondary", "east", "west", "north", "south",
    "upper", "lower", "left", "right", "center", "front", "back",
    "floor", "ceiling", "wall", "corner", "perimeter"
}

# Catalog item keywords that should use GLB assets or approved scene_lib compound builders rather than raw primitives
CATALOG_ITEM_KEYWORDS = {
    # Seating & Comfort
    "chair": "seating (e.g. office_chair.glb, armchair.glb, stool.glb, or add_institutional_metal_chair() for detention/interrogation)",
    "armchair": "seating (e.g. armchair.glb, leather_armchair.glb)",
    "sofa": "seating (e.g. sofa.glb, leather_sofa.glb)",
    "couch": "seating (e.g. sofa.glb, leather_sofa.glb)",
    "stool": "seating (e.g. stool.glb, bar_stool.glb)",
    "bed": "furniture (e.g. bed.glb, double_bed.glb, hospital_bed.glb)",
    # Tables & Desks
    "desk": "furniture (e.g. dark_wood_desk.glb, desk.glb, or add_executive_desk())",
    "table": "furniture (e.g. dining_table.glb, coffee_table.glb, or add_interrogation_table() for institutional/holding rooms)",
    "lamp": "lighting (e.g. black_desk_lamp.glb, floor_lamp.glb)",
    "lamp": "lighting (e.g. black_desk_lamp.glb, wood_desk_lamp.glb, standing_lamp.glb)",
    "nightstand": "furniture (e.g. nightstand.glb, bedside_table.glb)",
    # Lighting
    "lamp": "lighting (e.g. black_desk_lamp.glb, floor_lamp.glb, standing_lamp.glb)",
    "desk_lamp": "lighting (e.g. black_desk_lamp.glb)",
    "task_lamp": "lighting (e.g. black_desk_lamp.glb)",
    "floor_lamp": "lighting (e.g. floor_lamp.glb, standing_lamp.glb)",
    # Dining, Tableware & Kitchen
    "plate": "dinnerware (e.g. large_plate.glb, dinner_plate.glb)",
    "dish": "dinnerware (e.g. large_plate.glb, plate.glb)",
    "bowl": "dinnerware (e.g. soup_bowl.glb, bowl.glb)",
    "glass": "glassware (e.g. wine_glass.glb, water_glass.glb)",
    "wine_glass": "glassware (e.g. wine_glass.glb)",
    "bottle": "props (e.g. wine_bottle.glb, bottle.glb)",
    "mug": "props (e.g. ceramic_mug.glb, black_mug.glb, white_mug.glb)",
    "coffee_mug": "props (e.g. ceramic_mug.glb, black_mug.glb)",
    "cup": "props (e.g. ceramic_mug.glb, tea_cup.glb)",
    "fork": "cutlery (e.g. dinner_fork.glb)",
    "knife": "cutlery (e.g. dinner_knife.glb)",
    "spoon": "cutlery (e.g. soup_spoon.glb)",
    "silverware": "cutlery (e.g. dinner_fork.glb, dinner_knife.glb, soup_spoon.glb)",
    "cutlery": "cutlery (e.g. dinner_fork.glb, dinner_knife.glb, soup_spoon.glb)",
    "tray": "kitchenware / serving (e.g. serving_tray.glb)",
    "pot": "kitchenware (e.g. cooking_pot.glb)",
    "pan": "kitchenware (e.g. frying_pan.glb)",
    # Electronics & Comms
    "mixer": "electronics (e.g. audio_mixer.glb)",
    "audio_mixer": "electronics (e.g. audio_mixer.glb)",
    "audio_console": "electronics (e.g. audio_mixer.glb)",
    "console": "electronics / audio (e.g. audio_mixer.glb)",
    "monitor": "electronics (e.g. desktop_monitor.glb, mac_computer.glb)",
    "display": "electronics (e.g. desktop_monitor.glb)",
    "screen": "electronics (e.g. desktop_monitor.glb or apply_screen_texture())",
    "tv": "electronics (e.g. tv.glb, desktop_monitor.glb)",
    "television": "electronics (e.g. tv.glb, desktop_monitor.glb)",
    "computer": "electronics (e.g. mac_computer.glb, desktop_monitor.glb)",
    "headphones": "electronics (e.g. headphones.glb)",
    "headset": "electronics (e.g. headphones.glb)",
    "phone": "props / electronics (e.g. office_phone.glb, smartphone_android.glb)",
    "telephone": "props / electronics (e.g. office_phone.glb)",
    "speakerphone": "props / electronics (e.g. conference_phone.glb, office_phone.glb)",
    "speakerphone": "props / electronics (e.g. office_phone.glb)",
    "intercom": "props / electronics (e.g. office_phone.glb)",
    "speaker": "props / electronics (e.g. office_phone.glb, boombox.glb)",
    "smartphone": "props / electronics (e.g. smartphone_android.glb)",
    "walkie_talkie": "props / electronics (e.g. walkie_talkie.glb)",
    "mug": "props (e.g. ceramic_mug.glb, black_mug.glb)",
    "mug": "props (e.g. ceramic_mug.glb, black_mug.glb, white_mug.glb)",
    "coffee_mug": "props (e.g. ceramic_mug.glb, black_mug.glb)",
    "cup": "props (e.g. ceramic_mug.glb)",
    # Storage
    "filing_cabinet": "storage (e.g. filing_cabinet.glb)",
    "bookshelf": "storage (e.g. dark_bookshelf.glb, book_case.glb, book_shelf.glb)",
    "bookcase": "storage (e.g. dark_bookshelf.glb, book_case.glb, book_case2.glb)",
    # Ephemera & Stationery
    "briefcase": "props (e.g. briefcase.glb)",
    "backpack": "props (e.g. backpack.glb)",
    "clipboard": "props (e.g. clipboard.glb)",
    "clipboard": "props (e.g. clipboard.glb, document_file_folder.glb)",
    "pencil": "props (e.g. pencil.glb)",
    "pen": "props (e.g. ballpoint_pen.glb)",
    "notebook": "props (e.g. leather_notebook.glb)",
    "waste_basket": "props (e.g. waste_basket.glb)",
    "trash_can": "props (e.g. waste_basket.glb)",
    "bookshelf": "storage (e.g. book_case.glb, book_shelf.glb, dark_bookshelf.glb)",
    "bookcase": "storage (e.g. book_case.glb, book_case2.glb)",
    "pen": "props (e.g. ballpoint_pen.glb, tactical_pen.glb)",
    "notebook": "props (e.g. leather_notebook.glb, spiral_notepad.glb)",
    "folder": "props / dressing (e.g. file_folder.glb, document_file_folder.glb)",
    "file_folder": "props / dressing (e.g. file_folder.glb, document_file_folder.glb)",
    "binder": "props / dressing (e.g. ring_binder.glb)",
    "book": "props / dressing (e.g. book_row.glb, book_stack.glb)",
    "books": "props / dressing (e.g. book_row.glb, book_stack.glb)",
    "paperweight": "props / dressing (e.g. paperweight.glb)",
    "waste_basket": "props (e.g. waste_basket.glb, trash_bin.glb)",
    "trash_can": "props (e.g. waste_basket.glb, trash_bin.glb)",
    "bookshelf": "storage (e.g. dark_bookshelf.glb, book_case.glb, book_shelf.glb)",
    "bookcase": "storage (e.g. dark_bookshelf.glb, book_case.glb)",
    # Infrastructure & Timekeeping
    "clock": "props / timekeeping (e.g. black_clock.glb or add_wall_clock())",
    "radiator": "infrastructure (e.g. heater_radiator.glb or add_radiator())",
    "air_vent": "infrastructure (e.g. air_vent_grille.glb or add_air_vent())",
    "light_switch": "infrastructure (e.g. light_switch.glb or add_light_switch())",
    "outlet": "infrastructure (e.g. electric_outlet.glb or add_electrical_outlet())",
}

PRIMITIVE_FUNCTIONS = {
    "cube", "cylinder", "cone", "sphere",
    "primitive_cube_add", "primitive_cylinder_add",
    "primitive_cone_add", "primitive_uv_sphere_add"
}


def _tokenize(name: str) -> Set[str]:
    """Split identifier into lowercase tokens, stripping digits and separators."""
    tokens = re.findall(r"[A-Za-z]+", name.lower())
    return set(tokens)


APPROVED_COMPOUND_BUILDERS = {
    "add_institutional_metal_chair",
    "add_interrogation_table",
    "add_door",
    "add_executive_desk",
    "add_listening_post_suite",
    "add_server_rack_bank",
    "add_surveillance_corkboard",
    "add_fluorescent_fixture",
    "add_radiator",
    "add_air_vent",
    "add_electrical_outlet",
    "add_light_switch",
}


def _is_inside_approved_builder(node: ast.AST, parents: Dict[ast.AST, ast.AST]) -> bool:
    curr = node
    while curr in parents:
        parent = parents[curr]
        if isinstance(parent, ast.FunctionDef) and parent.name in APPROVED_COMPOUND_BUILDERS:
            return True
        curr = parent
    return False


def _is_fallback_branch(node: ast.AST, parents: Dict[ast.AST, ast.AST], catalog_filenames: Set[str] = None) -> bool:
    """Check if node is inside a genuine procedural fallback branch.
    
    Adversarial checks (e.g. testing 'nonexistent_*.glb' or testing assets that actually exist)
    are NOT considered valid fallback branches.
    """
    curr = node
    while curr in parents:
        parent = parents[curr]
        if isinstance(parent, ast.If):
            # Check if curr is in parent.orelse (i.e. 'else' branch)
            if curr in parent.orelse:
                return True
            # Check if test has 'not os.path.exists' or 'not glb'
            # Check test condition
            test_str = ""
            try:
                test_str = ast.unparse(parent.test).lower()
            except Exception:
                pass
            # Check for dummy/fake non-existent file tests
            if "nonexistent" in test_str or "dummy" in test_str or "fake" in test_str:
                return False
            # If checking 'not os.path.exists(path)':
            if "not" in test_str and ("exist" in test_str or "glb" in test_str):
                # If checking a real catalog asset that DOES exist on disk / in catalog,
                # it's not a valid fallback because the file actually exists!
                if catalog_filenames:
                    for cf in catalog_filenames:
                        if cf in test_str:
                            return False
                return True
            # Check if curr is in parent.orelse (i.e. 'else' branch)
            if curr in parent.orelse:
                return True
        curr = parent
    return False


def _is_existence_guarded(node: ast.AST, parents: Dict[ast.AST, ast.AST]) -> bool:
    """Return True if node sits inside a positive os.path.exists / isfile guard."""
    curr: ast.AST = node
    while curr in parents:
        parent = parents[curr]
        if isinstance(parent, ast.If) and curr in parent.body:
            try:
                t_str = ast.unparse(parent.test).lower()
            except Exception:
                t_str = ""
            if (
                ("exists(" in t_str or "isfile(" in t_str)
                and "not" not in t_str
                and "nonexistent" not in t_str
                and "dummy" not in t_str
                and "fake" not in t_str
            ):
                return True
        curr = parent
    return False


class CatalogLinter:
    """AST linter for Blender scene generation scripts."""

    def __init__(self, catalog_path: Optional[str] = None):
        self.catalog_path = catalog_path or DEFAULT_CATALOG_PATH
        self.assets: List[Dict] = []
        self.catalog_filenames: Set[str] = set()
        self.disk_filenames: Set[str] = set()
        self._load_catalog()

    def _load_catalog(self):
        catalog_dir = os.path.dirname(self.catalog_path)
        if os.path.isdir(catalog_dir):
            try:
                self.disk_filenames = {
                    fn.lower()
                    for fn in os.listdir(catalog_dir)
                    if fn.lower().endswith(".glb")
                }
            except Exception:
                self.disk_filenames = set()
        if not os.path.exists(self.catalog_path):
            return
        try:
            with open(self.catalog_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                self.assets = data.get("assets", [])
                self.catalog_filenames = {a.get("filename", "").lower() for a in self.assets}
        except Exception:
            pass

    @staticmethod
    def _collect_scope_bindings(stmts: List[ast.AST]) -> Tuple[Set[str], Set[str], bool, bool]:
        """Collect (local_non_scene_lib_defs, scene_lib_imports, has_star, has_explicit) within one lexical scope."""
        local_defs: Set[str] = set()
        scene_lib_imports: Set[str] = set()
        has_star = False
        has_explicit = False

        def _extract_target_names(target: ast.AST) -> None:
            if isinstance(target, ast.Name):
                local_defs.add(target.id)
            elif isinstance(target, (ast.Tuple, ast.List)):
                for elt in target.elts:
                    _extract_target_names(elt)

        def _walk_stmt(stmt: ast.AST) -> None:
            nonlocal has_star, has_explicit
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                local_defs.add(stmt.name)
                return  # do not descend into child scope
            if isinstance(stmt, ast.ImportFrom):
                mod = stmt.module or ""
                if mod == "scene_lib" or mod.endswith(".scene_lib"):
                    for alias in stmt.names:
                        if alias.name == "*":
                            has_star = True
                        else:
                            has_explicit = True
                            scene_lib_imports.add(alias.asname or alias.name)
                else:
                    for alias in stmt.names:
                        if alias.name != "*":
                            local_defs.add(alias.asname or alias.name)
                return
            if isinstance(stmt, ast.Import):
                for alias in stmt.names:
                    local_defs.add(alias.asname or alias.name.split(".")[0])
                return
            if isinstance(stmt, ast.Assign):
                for tgt in stmt.targets:
                    _extract_target_names(tgt)
            elif isinstance(stmt, (ast.AnnAssign, ast.AugAssign)):
                _extract_target_names(stmt.target)
            elif isinstance(stmt, (ast.For, ast.AsyncFor)):
                _extract_target_names(stmt.target)
            elif isinstance(stmt, (ast.With, ast.AsyncWith)):
                for item in stmt.items:
                    if item.optional_vars is not None:
                        _extract_target_names(item.optional_vars)
            elif isinstance(stmt, ast.Try):
                for h in stmt.handlers:
                    if h.name:
                        local_defs.add(h.name)

            # Descend into compound block attributes (except nested defs handled above)
            for field_name in ("body", "orelse", "finalbody"):
                sub = getattr(stmt, field_name, None)
                if isinstance(sub, list):
                    for child in sub:
                        _walk_stmt(child)
            handlers = getattr(stmt, "handlers", None)
            if isinstance(handlers, list):
                for h in handlers:
                    for child in getattr(h, "body", []):
                        _walk_stmt(child)
            cases = getattr(stmt, "cases", None)
            if isinstance(cases, list):
                for c in cases:
                    for child in getattr(c, "body", []):
                        _walk_stmt(child)

        for top_stmt in stmts:
            _walk_stmt(top_stmt)
        return local_defs, scene_lib_imports, has_star, has_explicit

    def _validate_scene_lib_calls(
        self,
        tree: ast.Module,
        parents: Dict[ast.AST, ast.AST],
        scene_lib_sigs: Dict[str, Dict],
        errors: List[Dict],
    ) -> None:
        """Check bare calls to exported scene_lib functions for missing imports and invalid signatures."""
        mod_defs, mod_lib_imports, mod_star, has_explicit_scene_lib_import = self._collect_scope_bindings(
            tree.body
        )

        # Cache per-function lexical bindings keyed by FunctionDef/AsyncFunctionDef AST node
        func_scope_cache: Dict[ast.AST, Tuple[Set[str], Set[str], bool]] = {}

        def _get_func_scope(fnode: ast.AST) -> Tuple[Set[str], Set[str], bool]:
            if fnode not in func_scope_cache:
                f_defs, f_imp, f_star, _ = self._collect_scope_bindings(getattr(fnode, "body", []))
                args_obj = getattr(fnode, "args", None)
                if args_obj is not None:
                    for a in list(args_obj.posonlyargs) + list(args_obj.args) + list(args_obj.kwonlyargs):
                        f_defs.add(a.arg)
                    if args_obj.vararg is not None:
                        f_defs.add(args_obj.vararg.arg)
                    if args_obj.kwarg is not None:
                        f_defs.add(args_obj.kwarg.arg)
                func_scope_cache[fnode] = (f_defs, f_imp, f_star)
            return func_scope_cache[fnode]

        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                continue
            fn_name = node.func.id
            sig_info = scene_lib_sigs.get(fn_name)
            if sig_info is None:
                continue

            # Walk enclosing function scopes upward to gather shadows & local imports
            shadowed = fn_name in mod_defs
            imported_from_scene_lib = mod_star or (fn_name in mod_lib_imports)
            curr: ast.AST = node
            while curr in parents:
                p = parents[curr]
                if isinstance(p, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    f_defs, f_imp, f_star = _get_func_scope(p)
                    if fn_name in f_defs:
                        shadowed = True
                        break
                    if f_star or fn_name in f_imp:
                        imported_from_scene_lib = True
                curr = p

            if shadowed:
                continue

            # 1. Missing from explicit `from scene_lib import ...`
            if has_explicit_scene_lib_import and not imported_from_scene_lib:
                errors.append({
                    "type": "SCENE_LIB_IMPORT_ERROR",
                    "message": (
                        f"'{fn_name}()' called at line {node.lineno} is not imported from scene_lib "
                        f"(would raise NameError at runtime). Add '{fn_name}' to your `from scene_lib import ...` "
                        f"statement. Signature: {sig_info['signature']}"
                    ),
                    "lineno": node.lineno,
                    "primitive_name": fn_name,
                    "asset_name": None,
                })

            # 2. Static call-signature validation against scene_lib.py
            has_starred = any(isinstance(a, ast.Starred) for a in node.args)
            has_kw_unpack = any(kw.arg is None for kw in node.keywords)
            kw_names = [kw.arg for kw in node.keywords if kw.arg is not None]
            pos_names = sig_info["pos_names"]

            sig_issues: List[str] = []

            if not sig_info["has_kwarg"]:
                bad_kws = [k for k in kw_names if k not in sig_info["all_kw_names"]]
                if bad_kws:
                    sig_issues.append(f"unexpected keyword argument(s): {', '.join(bad_kws)}")

            if not has_starred and not sig_info["has_vararg"] and len(node.args) > len(pos_names):
                sig_issues.append(
                    f"takes at most {len(pos_names)} positional argument(s) but {len(node.args)} were given"
                )

            if not has_starred:
                bound_pos = pos_names[:len(node.args)]
                dup_kws = [k for k in kw_names if k in bound_pos]
                if dup_kws:
                    sig_issues.append(f"multiple values for argument(s): {', '.join(dup_kws)}")

            if not has_starred and not has_kw_unpack:
                req_pos = pos_names[:sig_info["required_pos_count"]]
                bound_set = set(pos_names[:len(node.args)]) | set(kw_names)
                missing_pos = [p for p in req_pos if p not in bound_set]
                missing_kwonly = [k for k in sorted(sig_info["required_kwonly"]) if k not in set(kw_names)]
                missing_all = missing_pos + missing_kwonly
                if missing_all:
                    sig_issues.append(f"missing required argument(s): {', '.join(missing_all)}")

            # Special catch for cylinder(..., radius, depth) passed a list/tuple vector
            if fn_name == "cylinder":
                radius_node = node.args[2] if (not has_starred and len(node.args) > 2) else next(
                    (kw.value for kw in node.keywords if kw.arg == "radius"),
                    None,
                )
                depth_node = node.args[3] if (not has_starred and len(node.args) > 3) else next(
                    (kw.value for kw in node.keywords if kw.arg == "depth"),
                    None,
                )
                if isinstance(radius_node, (ast.List, ast.Tuple)):
                    sig_issues.append("cylinder() expects numeric `radius` and `depth` floats, not a list/tuple vector")
                elif isinstance(depth_node, (ast.List, ast.Tuple)):
                    sig_issues.append("cylinder() expects numeric `depth` float, not a list/tuple vector")

            if sig_issues:
                errors.append({
                    "type": "SCENE_LIB_SIGNATURE_ERROR",
                    "message": (
                        f"Invalid call to scene_lib.{fn_name}() at line {node.lineno}: "
                        f"{'; '.join(sig_issues)}. Signature: {sig_info['signature']}"
                    ),
                    "lineno": node.lineno,
                    "primitive_name": fn_name,
                    "asset_name": None,
                })

    def lint_source(self, source_code: str) -> Tuple[List[Dict], List[Dict]]:
        """Lint source code AST for duplicate primitives and missed catalog opportunities.

        Returns:
            (errors, warnings) where each item is a dict:
            {
                "type": "CATALOG_DUPLICATE_ERROR" | "CATALOG_PRIMITIVE_WARNING",
                "message": str,
                "lineno": int,
                "primitive_name": str,
                "asset_name": Optional[str]
            }
        """
        errors: List[Dict] = []
        warnings: List[Dict] = []

        try:
            tree = ast.parse(source_code)
        except SyntaxError as e:
            errors.append({
                "type": "SYNTAX_ERROR",
                "message": f"Syntax error in script: {e}",
                "lineno": e.lineno or 1,
                "primitive_name": "",
                "asset_name": None
            })
            return errors, warnings

        # Build parent mapping for AST nodes to inspect enclosing scopes
        parents: Dict[ast.AST, ast.AST] = {}
        for parent in ast.walk(tree):
            for child in ast.iter_child_nodes(parent):
                parents[child] = parent

        # 0. Reject duplicate top-level function definitions that silently shadow earlier defs
        seen_top_funcs: Dict[str, int] = {}
        for stmt in tree.body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if stmt.name in seen_top_funcs:
                    first_line = seen_top_funcs[stmt.name]
                    errors.append({
                        "type": "DUPLICATE_FUNCTION_DEF_ERROR",
                        "message": (
                            f"Duplicate top-level function definition '{stmt.name}' at line {stmt.lineno} "
                            f"(first defined at line {first_line}): the later definition silently shadows "
                            f"the earlier one and causes patches to hit dead code. Remove or merge the duplicate definition."
                        ),
                        "lineno": stmt.lineno,
                        "primitive_name": stmt.name,
                        "asset_name": None,
                    })
                else:
                    seen_top_funcs[stmt.name] = stmt.lineno

        # 0b. Validate scene_lib imports and call signatures statically
        scene_lib_sigs = _load_scene_lib_signatures()
        if scene_lib_sigs:
            self._validate_scene_lib_calls(tree, parents, scene_lib_sigs, errors)

        # 1. Collect all import_glb_asset calls
        imported_assets: List[Dict] = []
        reported_missing_glbs: Set[tuple] = set()
        valid_names = self.catalog_filenames | self.disk_filenames
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func_name = ""
                if isinstance(node.func, ast.Name):
                    func_name = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    func_name = node.func.attr

                if func_name == "import_glb_asset":
                    filename = ""
                    asset_obj_name = ""

                    # Extract filename (arg 0 or kwarg 'filename')
                    if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                        filename = node.args[0].value
                    for kw in node.keywords:
                        if kw.arg == "filename" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                            filename = kw.value.value

                    # Extract name (arg 1 or kwarg 'name')
                    if len(node.args) > 1 and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str):
                        asset_obj_name = node.args[1].value
                    for kw in node.keywords:
                        if kw.arg == "name" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                            asset_obj_name = kw.value.value

                    imported_assets.append({
                        "filename": filename,
                        "name": asset_obj_name,
                        "lineno": node.lineno,
                        "tokens": _tokenize(filename) | _tokenize(asset_obj_name)
                    })

                    if (
                        filename
                        and valid_names
                        and not _is_fallback_branch(node, parents, self.catalog_filenames)
                        and not _is_existence_guarded(node, parents)
                    ):
                        fn_base = os.path.basename(filename).lower()
                        if fn_base not in valid_names:
                            suggestions = difflib.get_close_matches(
                                fn_base, sorted(valid_names), n=5, cutoff=0.45
                            )
                            sug_msg = (
                                f" Closest valid filenames: {', '.join(suggestions)}."
                                if suggestions
                                else ""
                            )
                            errors.append({
                                "type": "CATALOG_MISSING_ASSET_ERROR",
                                "message": (
                                    f"Missing catalog asset '{filename}' ('{asset_obj_name}') at line {node.lineno}: "
                                    f"this .glb file does not exist in blender/assets/ and would spawn a 1m cyan "
                                    f"fallback proxy cube (ProxyMat).{sug_msg} Call query_asset_catalog() to pick "
                                    f"exact existing .glb filenames or build custom procedural geometry instead."
                                ),
                                "lineno": node.lineno,
                                "primitive_name": asset_obj_name,
                                "asset_name": filename,
                            })
                            reported_missing_glbs.add((node.lineno, fn_base))

        # 1b. Catch missing .glb references passed via wrapper helpers (e.g. safe_import('plate.glb'))
        # or stored in asset lists/dicts that bypass direct import_glb_asset(...) AST matching.
        if valid_names:
            exempt_call_names = {
                "print", "exists", "isfile", "isdir", "lexists",
                "endswith", "startswith", "debug", "info", "warning", "error",
            }
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
                    continue
                raw_val = node.value.strip()
                if not raw_val or len(raw_val) > 120 or any(ch.isspace() for ch in raw_val):
                    continue
                if not raw_val.lower().endswith(".glb"):
                    continue
                fn_base = os.path.basename(raw_val).lower()
                if not fn_base or fn_base == ".glb" or fn_base in valid_names:
                    continue
                if (node.lineno, fn_base) in reported_missing_glbs:
                    continue

                direct_parent = parents.get(node)
                if isinstance(direct_parent, (ast.Expr, ast.JoinedStr)):
                    continue
                if _is_fallback_branch(node, parents, self.catalog_filenames) or _is_existence_guarded(node, parents):
                    continue

                # Skip safe checks/logs/suffix matches inside enclosing calls.
                is_exempt = False
                curr: ast.AST = node
                while curr in parents:
                    p = parents[curr]
                    if isinstance(p, ast.Call):
                        call_name = ""
                        if isinstance(p.func, ast.Name):
                            call_name = p.func.id
                        elif isinstance(p.func, ast.Attribute):
                            call_name = p.func.attr
                        if call_name in exempt_call_names:
                            is_exempt = True
                            break
                    curr = p
                if is_exempt:
                    continue

                suggestions = difflib.get_close_matches(
                    fn_base, sorted(valid_names), n=5, cutoff=0.45
                )
                sug_msg = (
                    f" Closest valid filenames: {', '.join(suggestions)}."
                    if suggestions
                    else ""
                )
                errors.append({
                    "type": "CATALOG_MISSING_ASSET_ERROR",
                    "message": (
                        f"Missing catalog asset '{raw_val}' referenced at line {node.lineno}: "
                        f"this .glb file does not exist in blender/assets/ and would spawn a 1m cyan "
                        f"fallback proxy cube (ProxyMat).{sug_msg} Call query_asset_catalog() to pick "
                        f"exact existing .glb filenames or build custom procedural geometry instead."
                    ),
                    "lineno": node.lineno,
                    "primitive_name": "",
                    "asset_name": raw_val,
                })
                reported_missing_glbs.add((node.lineno, fn_base))

        # 2. Inspect primitive creation calls
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func_name = ""
                if isinstance(node.func, ast.Name):
                    func_name = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    func_name = node.func.attr

                if func_name in PRIMITIVE_FUNCTIONS:
                    prim_name = ""
                    if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                        prim_name = node.args[0].value
                    for kw in node.keywords:
                        if kw.arg == "name" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                            prim_name = kw.value.value

                    if not prim_name:
                        continue

                    prim_tokens = _tokenize(prim_name)

                    # Check if structural exemption applies
                    if prim_tokens.intersection(EXEMPT_STRUCTURAL_TOKENS):
                        continue

                    # Check if this primitive call is inside an approved compound builder or procedural fallback branch
                    if _is_inside_approved_builder(node, parents) or _is_fallback_branch(node, parents, self.catalog_filenames):
                        continue

                    # Check 1: Does this primitive duplicate an imported GLB asset?
                    duplicate_found = False
                    for imp in imported_assets:
                        imp_name_lower = imp["name"].lower()
                        prim_name_lower = prim_name.lower()

                        # Exact name match
                        exact_match = (prim_name_lower == imp_name_lower and imp_name_lower != "")
                        # Prefix match (e.g. Desk_Lamp vs Desk_Lamp_Stem, Desk_Lamp_Base)
                        prefix_match = (
                            imp_name_lower != "" and
                            prim_name_lower.startswith(imp_name_lower + "_")
                        )
                        # Filename stem match (e.g. black_desk_lamp -> desk_lamp in primitive)
                        fn_stem = os.path.splitext(imp["filename"])[0].lower()
                        stem_match = (
                            len(fn_stem) > 3 and
                            (prim_name_lower == fn_stem or prim_name_lower.startswith(fn_stem + "_"))
                        )

                        # Semantic token overlap for multi-token props
                        # e.g., imp has {'desk', 'lamp'}, prim has {'desk', 'lamp', 'stem'}
                        shared_core = (
                            imp["tokens"].intersection(prim_tokens)
                            - EXEMPT_STRUCTURAL_TOKENS
                            - LOCATION_PREFIXES
                        )
                        semantic_overlap = len(shared_core) >= 2

                        if exact_match or prefix_match or stem_match or semantic_overlap:
                            errors.append({
                                "type": "CATALOG_DUPLICATE_ERROR",
                                "message": (
                                    f"Primitive mesh '{prim_name}' ({func_name}) on line {node.lineno} "
                                    f"duplicates imported catalog asset '{imp['name'] or imp['filename']}' "
                                    f"(line {imp['lineno']}). Remove the duplicate procedural primitive."
                                ),
                                "lineno": node.lineno,
                                "primitive_name": prim_name,
                                "asset_name": imp["name"] or imp["filename"]
                            })
                            duplicate_found = True
                            break

                    if duplicate_found:
                        continue

                    # Check 2: Primitive created for a standard item available in catalog
                    # Only check if not already flagged as duplicate
                    for kw, recommendation in CATALOG_ITEM_KEYWORDS.items():
                        pattern = rf"(^|_){re.escape(kw)}(_|$)"
                        if re.search(pattern, prim_name.lower()) or kw in prim_tokens:
                            errors.append({
                                "type": "CATALOG_PRIMITIVE_ERROR",
                                "message": (
                                    f"Primitive mesh '{prim_name}' ({func_name}) on line {node.lineno} constructs an item "
                                    f"that should be imported from the asset catalog: {recommendation}. "
                                    f"Call import_glb_asset() instead of modeling procedural primitives, "
                                    f"or wrap in an explicit fallback branch (if not os.path.exists(...): <primitive>)."
                                    f"Call import_glb_asset() instead of modeling procedural primitives."
                                ),
                                "lineno": node.lineno,
                                "primitive_name": prim_name,
                                "asset_name": None
                            })
                            break

        # Check 3: Imported monitors must call apply_screen_texture
        monitor_assets = [
            imp for imp in imported_assets
            if any(m in imp["filename"].lower() for m in ("monitor", "mac_computer", "tv"))
        ]
        if monitor_assets:
            has_screen_texture_call = False
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    fname = ""
                    if isinstance(node.func, ast.Name):
                        fname = node.func.id
                    elif isinstance(node.func, ast.Attribute):
                        fname = node.func.attr
                    if fname == "apply_screen_texture":
                        has_screen_texture_call = True
                        break
            if not has_screen_texture_call:
                for imp in monitor_assets:
                    errors.append({
                        "type": "CATALOG_MONITOR_UNTEXTURED_ERROR",
                        "message": (
                            f"Monitor asset '{imp['filename']}' ('{imp['name']}') was imported on line {imp['lineno']}, "
                            f"but apply_screen_texture() was never called. "
                            f"You MUST call apply_screen_texture('{imp['name'] or imp['filename']}', '//textures/monitor_spectral_fft.png') "
                            f"You MUST call apply_screen_texture('{imp['name'] or imp['filename']}', texture_path) "
                            f"(e.g. '//textures/monitor_spectral_fft.png' for telemetry, '//textures/monitor_medical_ecg.png' for hospital, or '//textures/desktop_screen.png' for computer display) "
                            f"so the display is textured and emissive rather than blank black."
                        ),
                        "lineno": imp["lineno"],
                        "primitive_name": imp["name"],
                        "asset_name": imp["filename"]
                    })

        return errors, warnings

    def lint_file(self, file_path: str) -> Tuple[List[Dict], List[Dict]]:
        """Lint a Python file on disk."""
        if not os.path.exists(file_path):
            return [{
                "type": "FILE_NOT_FOUND",
                "message": f"File not found: {file_path}",
                "lineno": 0,
                "primitive_name": "",
                "asset_name": None
            }], []
        with open(file_path, "r", encoding="utf-8") as f:
            code = f.read()
        return self.lint_source(code)

    def format_report(self, errors: List[Dict], warnings: List[Dict]) -> str:
        """Format errors and warnings into a readable string report."""
        lines = []
        if errors:
            lines.append("=== CATALOG DUPLICATE ERRORS (Action Required) ===")
            for err in errors:
                lines.append(f"  [ERROR line {err.get('lineno', '?')}] {err['message']}")
            lines.append("")
        if warnings:
            lines.append("=== CATALOG BEST PRACTICE WARNINGS ===")
            for warn in warnings:
                lines.append(f"  [WARNING line {warn.get('lineno', '?')}] {warn['message']}")
            lines.append("")
        return "\n".join(lines)


def lint_script_code(code: str, catalog_path: Optional[str] = None) -> Tuple[List[Dict], List[Dict]]:
    """Convenience functional interface for linting Python code."""
    linter = CatalogLinter(catalog_path=catalog_path)
    return linter.lint_source(code)


def lint_script_file(file_path: str, catalog_path: Optional[str] = None) -> Tuple[List[Dict], List[Dict]]:
    """Convenience functional interface for linting a file."""
    linter = CatalogLinter(catalog_path=catalog_path)
    return linter.lint_file(file_path)


def main():
    """CLI runner: exit 0 on clean/warnings only, exit 1 on duplicate errors."""
    if len(sys.argv) < 2:
        print("Usage: python3 catalog_lint.py <script_path>")
        sys.exit(1)

    target_path = sys.argv[1]
    linter = CatalogLinter()
    errors, warnings = linter.lint_file(target_path)
    report = linter.format_report(errors, warnings)

    if report:
        print(report)

    if errors:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
