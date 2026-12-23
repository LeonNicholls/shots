"""Sandboxed LLM Python bmesh / scene_lib bespoke hero-prop builder for Overlord v2."""

from __future__ import annotations

import ast
import os
import re
from typing import Any

ALLOWED_IMPORTS = frozenset({"math", "bmesh", "bpy", "mathutils", "scene_lib"})
FORBIDDEN_CALLS = frozenset(
    {
        "exec",
        "eval",
        "compile",
        "__import__",
        "open",
        "input",
        "breakpoint",
        "globals",
        "locals",
        "vars",
        "delattr",
        "getattr",
        "setattr",
    }
)
FORBIDDEN_MODULES = frozenset(
    {
        "sys",
        "os",
        "subprocess",
        "shutil",
        "pathlib",
        "socket",
        "urllib",
        "http",
        "ctypes",
        "pickle",
        "importlib",
        "builtins",
        "io",
        "tempfile",
    }
)
FORBIDDEN_BPY_OPS_PREFIXES = ("wm", "script", "preferences")
FORBIDDEN_ATTR_NAMES = frozenset({"remove", "unlink", "clear"})
_FORBIDDEN_HALLUCINATED_ATTRS = frozenset({"may_depend", "collocation"})


def _dotted_name(node: ast.AST) -> str:
    parts: list[str] = []
    cur = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
    parts.reverse()
    return ".".join(parts)


def _normalize_hero_code(code: str) -> str:
    """Normalizes LLM tabs and redundant self-imports (`from mathutils import mathutils, Vector`)."""
    out = str(code or "").replace("\t", "    ")
    mods_pat = "|".join(sorted(ALLOWED_IMPORTS))
    from_re = re.compile(rf"^(\s*)from\s+({mods_pat})\s+import\s+(.+)$")
    rebuilt: list[str] = []
    for line in out.splitlines():
        m = from_re.match(line)
        if not m:
            rebuilt.append(line)
            continue
        indent, mod, raw_names = m.group(1), m.group(2), m.group(3)
        parts = [p.strip() for p in raw_names.split(",") if p.strip()]
        has_self = False
        kept: list[str] = []
        for part in parts:
            tokens = part.split()
            base_name = tokens[0]
            alias_name = tokens[2] if len(tokens) == 3 and tokens[1] == "as" else base_name
            if base_name == mod and alias_name == mod:
                has_self = True
            else:
                kept.append(part)
        if has_self:
            rebuilt.append(f"{indent}import {mod}")
            if kept:
                rebuilt.append(f"{indent}from {mod} import {', '.join(kept)}")
        else:
            rebuilt.append(line)
    return "\n".join(rebuilt)


def validate_hero_builder_code(code: str) -> tuple[bool, list[str]]:
    """Validates bespoke hero builder Python source with strict AST safety checks."""
    errors: list[str] = []
    src = str(code or "").strip()
    if not src:
        return False, ["Empty python_code."]

    try:
        tree = ast.parse(src)
    except SyntaxError as exc:
        return False, [f"SyntaxError at line {exc.lineno}: {exc.msg}"]

    builder_fn: ast.FunctionDef | None = None
    for top in tree.body:
        if isinstance(top, ast.FunctionDef) and top.name == "build_hero_prop":
            builder_fn = top
            break

    if builder_fn is None:
        errors.append("Missing required top-level function 'build_hero_prop(root, dims, mat, trim_mat, coll)'.")
    else:
        total_pos = len(builder_fn.args.posonlyargs) + len(builder_fn.args.args)
        if total_pos < 5 and builder_fn.args.vararg is None:
            errors.append(
                f"'build_hero_prop' must accept at least 5 positional args (root, dims, mat, trim_mat, coll); found {total_pos}."
            )

    def _check_geom_call(call: ast.Call, fn_label: str, is_cube: bool) -> None:
        for kw in call.keywords:
            if kw.arg in ("size", "pos", "position", "location", "scale"):
                errors.append(
                    f"Invalid keyword argument '{kw.arg}=' in {fn_label}(); "
                    "pass positional (name, (x, y, z), (sx, sy, sz), mat, parent=root, coll=coll)."
                )
        pos_indices = (1, 2) if is_cube else (1,)
        for idx in pos_indices:
            if idx < len(call.args):
                arg = call.args[idx]
                if isinstance(arg, (ast.Tuple, ast.List)) and len(arg.elts) != 3:
                    errors.append(
                        f"{fn_label}() argument {idx} must be a 3-tuple (x, y, z), got {len(arg.elts)} items."
                    )

    creates_mesh_datablock = False
    creates_blender_object = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                if root_mod not in ALLOWED_IMPORTS:
                    errors.append(f"Disallowed import '{alias.name}' (allowed: {sorted(ALLOWED_IMPORTS)}).")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            root_mod = mod.split(".")[0]
            if not root_mod or root_mod not in ALLOWED_IMPORTS:
                errors.append(f"Disallowed from-import '{mod}' (allowed: {sorted(ALLOWED_IMPORTS)}).")
            else:
                for alias in node.names:
                    if alias.name == mod:
                        errors.append(f"Invalid self-import 'from {mod} import {mod}'; use 'import {mod}' instead.")
        elif isinstance(node, ast.Name):
            if node.id in FORBIDDEN_MODULES:
                errors.append(f"Disallowed identifier '{node.id}'.")
            if node.id.startswith("__"):
                errors.append(f"Disallowed dunder identifier '{node.id}'.")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__"):
                errors.append(f"Disallowed dunder attribute '{node.attr}'.")
            dotted = _dotted_name(node)
            if dotted.startswith("bpy.ops."):
                sub = dotted.split(".")[2] if len(dotted.split(".")) >= 3 else ""
                if sub in FORBIDDEN_BPY_OPS_PREFIXES:
                    errors.append(f"Disallowed Blender operator path '{dotted}'.")
            if dotted.startswith("bpy.data.") and node.attr in FORBIDDEN_ATTR_NAMES:
                errors.append(f"Disallowed destructive bpy.data operation '{dotted}'.")
            if node.attr in _FORBIDDEN_HALLUCINATED_ATTRS:
                errors.append(
                    f"Invalid Blender API attribute '.{node.attr}'; use 'obj.parent = root' and 'coll.objects.link(obj)'."
                )
            if dotted == "children.link" or dotted.endswith(".children.link"):
                errors.append(
                    "Invalid Blender API 'children.link(...)': Object.children is a read-only tuple. "
                    "Set 'obj.parent = root' (or pass 'parent=root' to scene_lib.cube/cylinder) instead."
                )
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                errors.append(f"Disallowed builtin call '{node.func.id}()'.")
            elif isinstance(node.func, ast.Name) and node.func.id in ("cube", "cylinder"):
                _check_geom_call(node, node.func.id, node.func.id == "cube")
            elif isinstance(node.func, ast.Attribute):
                dotted = _dotted_name(node.func)
                if dotted == "bpy.data.meshes.new" or node.func.attr == "to_mesh":
                    creates_mesh_datablock = True
                elif dotted == "bpy.data.objects.new":
                    creates_blender_object = True
                if dotted.startswith("bpy.ops."):
                    sub = dotted.split(".")[2] if len(dotted.split(".")) >= 3 else ""
                    if sub in FORBIDDEN_BPY_OPS_PREFIXES:
                        errors.append(f"Disallowed Blender operator call '{dotted}()'.")
                if dotted in ("scene_lib.cube", "scene_lib.cylinder"):
                    _check_geom_call(node, dotted, dotted == "scene_lib.cube")

    if creates_mesh_datablock and not creates_blender_object:
        errors.append(
            "Created a mesh datablock via bpy.data.meshes.new / to_mesh without creating an object via "
            "bpy.data.objects.new(name, mesh) and linking it to coll / parenting to root."
        )

    # Check bmesh lookup table staleness (e.g. indexing bm.verts[i] after bm.verts.new() without ensure_lookup_table())
    def _scan_bmesh_stmts(stmts: list[ast.stmt], dirty: set[tuple[str, str]]) -> None:
        for stmt in stmts:
            for sub in ast.walk(stmt):
                if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute):
                    if isinstance(sub.func.value, ast.Attribute) and isinstance(sub.func.value.value, ast.Name):
                        bm_name = sub.func.value.value.id
                        seq_name = sub.func.value.attr
                        if seq_name in ("verts", "edges", "faces"):
                            if sub.func.attr == "ensure_lookup_table":
                                dirty.discard((bm_name, seq_name))
                            elif sub.func.attr == "new":
                                dirty.add((bm_name, seq_name))
                elif isinstance(sub, ast.Subscript) and isinstance(sub.value, ast.Attribute):
                    if isinstance(sub.value.value, ast.Name):
                        bm_name = sub.value.value.id
                        seq_name = sub.value.attr
                        if seq_name in ("verts", "edges", "faces") and (bm_name, seq_name) in dirty:
                            errors.append(
                                f"bmesh sequence '{bm_name}.{seq_name}[...]' indexed after adding elements "
                                f"without calling '{bm_name}.{seq_name}.ensure_lookup_table()' first."
                            )
            if isinstance(stmt, ast.If):
                d_body = set(dirty)
                _scan_bmesh_stmts(stmt.body, d_body)
                d_else = set(dirty)
                _scan_bmesh_stmts(stmt.orelse, d_else)
                dirty.update(d_body | d_else)
            elif isinstance(stmt, (ast.For, ast.While)):
                _scan_bmesh_stmts(stmt.body, dirty)
                _scan_bmesh_stmts(stmt.orelse, dirty)
            elif isinstance(stmt, ast.With):
                _scan_bmesh_stmts(stmt.body, dirty)
            elif isinstance(stmt, ast.Try):
                _scan_bmesh_stmts(stmt.body, dirty)
                for h in stmt.handlers:
                    _scan_bmesh_stmts(h.body, dirty)
                _scan_bmesh_stmts(stmt.orelse, dirty)
                _scan_bmesh_stmts(stmt.finalbody, dirty)

    for top in tree.body:
        if isinstance(top, ast.FunctionDef):
            _scan_bmesh_stmts(top.body, set())

    # Check undefined identifiers / typos (e.g. coll=cll)
    _SAFE_BUILTINS = frozenset(
        {
            "abs", "all", "any", "bool", "dict", "enumerate", "float", "int", "isinstance",
            "len", "list", "max", "min", "pow", "print", "range", "reversed", "round",
            "set", "sorted", "str", "sum", "tuple", "zip", "True", "False", "None",
            "Exception", "ValueError", "TypeError", "RuntimeError", "IndexError", "KeyError",
        }
    )

    def _collect_target_names(node: ast.AST, out: set[str]) -> None:
        if isinstance(node, ast.Name):
            out.add(node.id)
        elif isinstance(node, (ast.Tuple, ast.List)):
            for elt in node.elts:
                _collect_target_names(elt, out)
        elif isinstance(node, ast.Starred):
            _collect_target_names(node.value, out)

    def _collect_scope_bindings(stmts: list[ast.stmt], out: set[str]) -> None:
        for stmt in stmts:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                out.add(stmt.name)
            elif isinstance(stmt, ast.Import):
                for alias in stmt.names:
                    out.add(alias.asname or alias.name.split(".")[0])
            elif isinstance(stmt, ast.ImportFrom):
                for alias in stmt.names:
                    out.add(alias.asname or alias.name)
            elif isinstance(stmt, ast.Assign):
                for t in stmt.targets:
                    _collect_target_names(t, out)
            elif isinstance(stmt, (ast.AnnAssign, ast.AugAssign)):
                _collect_target_names(stmt.target, out)
            elif isinstance(stmt, (ast.For, ast.AsyncFor)):
                _collect_target_names(stmt.target, out)
                _collect_scope_bindings(stmt.body, out)
                _collect_scope_bindings(stmt.orelse, out)
            elif isinstance(stmt, (ast.While, ast.If)):
                _collect_scope_bindings(stmt.body, out)
                _collect_scope_bindings(stmt.orelse, out)
            elif isinstance(stmt, (ast.With, ast.AsyncWith)):
                for item in stmt.items:
                    if item.optional_vars is not None:
                        _collect_target_names(item.optional_vars, out)
                _collect_scope_bindings(stmt.body, out)
            elif isinstance(stmt, ast.Try):
                _collect_scope_bindings(stmt.body, out)
                for h in stmt.handlers:
                    if h.name:
                        out.add(h.name)
                    _collect_scope_bindings(h.body, out)
                _collect_scope_bindings(stmt.orelse, out)
                _collect_scope_bindings(stmt.finalbody, out)

    def _check_undefined_in_node(node: ast.AST, bound: set[str], reported: set[str]) -> None:
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            if node.id not in bound and node.id not in reported:
                reported.add(node.id)
                errors.append(f"Undefined identifier '{node.id}' (possible typo).")
            return
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            comp_bound = set(bound)
            for gen in node.generators:
                _check_undefined_in_node(gen.iter, comp_bound, reported)
                _collect_target_names(gen.target, comp_bound)
                for if_clause in gen.ifs:
                    _check_undefined_in_node(if_clause, comp_bound, reported)
            if isinstance(node, ast.DictComp):
                _check_undefined_in_node(node.key, comp_bound, reported)
                _check_undefined_in_node(node.value, comp_bound, reported)
            else:
                _check_undefined_in_node(node.elt, comp_bound, reported)
            return
        if isinstance(node, ast.Lambda):
            lam_bound = set(bound)
            for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
                lam_bound.add(a.arg)
            if node.args.vararg:
                lam_bound.add(node.args.vararg.arg)
            if node.args.kwarg:
                lam_bound.add(node.args.kwarg.arg)
            for d in node.args.defaults + node.args.kw_defaults:
                if d is not None:
                    _check_undefined_in_node(d, bound, reported)
            _check_undefined_in_node(node.body, lam_bound, reported)
            return
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fn_bound = set(bound)
            for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
                fn_bound.add(a.arg)
            if node.args.vararg:
                fn_bound.add(node.args.vararg.arg)
            if node.args.kwarg:
                fn_bound.add(node.args.kwarg.arg)
            for d in node.args.defaults + node.args.kw_defaults:
                if d is not None:
                    _check_undefined_in_node(d, bound, reported)
            _collect_scope_bindings(node.body, fn_bound)
            for stmt in node.body:
                _check_undefined_in_node(stmt, fn_bound, reported)
            return
        for child in ast.iter_child_nodes(node):
            _check_undefined_in_node(child, bound, reported)

    global_bound = set(_SAFE_BUILTINS)
    _collect_scope_bindings(tree.body, global_bound)
    reported_undef: set[str] = set()
    for top in tree.body:
        _check_undefined_in_node(top, global_bound, reported_undef)

    return (len(errors) == 0), errors


_HERO_CODEGEN_SYSTEM = """You write concise, self-contained Blender Python geometry builders for unmatched film hero props.
Output JSON matching {"python_code": "<python code>", "notes": "<brief note>"}.

Strict Rules:
1. Define ONLY `def build_hero_prop(root, dims, mat, trim_mat, coll):` (and optional small pure helpers).
2. Allowed imports ONLY: `math`, `bpy`, `bmesh`, `mathutils`, `scene_lib`. NO file I/O, `os`, `sys`, `subprocess`, `open`, `exec`, `eval`, or dunders (`__...`).
3. Keep all geometry centered in XY inside `X in [-w/2, w/2]`, `Y in [-d/2, d/2]`, resting on `Z in [0, h]`, where `w, d, h = float(dims[0]), float(dims[1]), float(dims[2])`.
4. Parent EVERY created mesh object to `root` using `scene_lib.cube(name, (x, y, z), (sx, sy, sz), mat, parent=root, coll=coll)` (full side lengths in meters; NEVER pass `size=`, `scale=`, `pos=`, `position=`, or `location=` kwargs), `scene_lib.cylinder(name, (x, y, z), radius, depth, mat, parent=root, coll=coll)` (also NO `pos=`/`size=`/`scale=`), or `bmesh` populated with real vertices and faces via `bm.to_mesh(mesh)`. Prefer scene_lib.cube(...) and scene_lib.cylinder(...) for all parts; only use bmesh when needed, and link any bpy.data.meshes.new via obj = bpy.data.objects.new(name, mesh); coll.objects.link(obj); obj.parent = root. NEVER create empty `bpy.data.meshes.new(...)` objects without vertices/faces, NEVER call `root.children.link(...)` (`Object.children` is a read-only tuple), NEVER mix tabs and spaces, and do NOT call `bpy.ops.wm.*` or delete scene objects.
5. Make multi-part silhouettes clearly recognizable at film previs scale (base/chassis, secondary trim/accents using `trim_mat`, crisp proportions)."""


def _hero_codegen_schema() -> dict[str, Any]:
    return {
        "type": "OBJECT",
        "properties": {
            "python_code": {"type": "STRING"},
            "notes": {"type": "STRING"},
        },
        "required": ["python_code", "notes"],
    }


def synthesize_hero_prop_code(
    placement: dict[str, Any],
    set_spec: dict[str, Any],
    *,
    provider: str,
    model: str,
    session_id: str | None = None,
) -> tuple[str | None, list[str], float]:
    """Asks LLM for a safe multi-part Python geometry builder for one unmatched hero prop."""
    from llm_client import generate_structured_json

    pid = str(placement.get("id") or "hero_prop")
    label = str(placement.get("label") or pid)
    dims = [round(float(v), 3) for v in (placement.get("dims_m") or [0.3, 0.3, 0.3])[:3]]
    desc = str(set_spec.get("description") or set_spec.get("slug") or "")[:400]

    total_cost = 0.0
    last_errors: list[str] = []
    feedback = ""

    for attempt in range(2):
        prompt = (
            f"Build bespoke multi-part Blender prop geometry for:\n"
            f"- prop_id: {pid}\n"
            f"- label: {label}\n"
            f"- target_dims_m [w, d, h]: {dims}\n"
            f"- scene_context: {desc}\n"
        )
        if feedback:
            prompt += f"\nFix these validation errors from the previous attempt:\n{feedback}\n"

        try:
            res = generate_structured_json(
                _HERO_CODEGEN_SYSTEM,
                prompt,
                _hero_codegen_schema(),
                provider=provider,
                model=model,
                role="fast",
                session_id=session_id,
                temperature=0.2,
            )
            total_cost += float(getattr(res, "cost_usd", 0.0) or 0.0)
            data = res.data if isinstance(res.data, dict) else {}
            code = str(data.get("python_code") or "").strip()
        except Exception as exc:
            last_errors = [f"LLM codegen call failed: {exc}"]
            feedback = last_errors[0]
            continue

        # Strip optional markdown code fences if a model emits them inside JSON and normalize tabs
        if code.startswith("```"):
            code = re.sub(r"^```(?:python)?\s*", "", code)
            code = re.sub(r"\s*```$", "", code).strip()
        code = _normalize_hero_code(code)

        ok, errs = validate_hero_builder_code(code)
        if ok:
            return code, [], total_cost
        last_errors = errs
        feedback = "\n".join(errs)

    return None, last_errors, total_cost


def _is_codegen_candidate(placement: Any) -> bool:
    asset_id = getattr(placement, "asset_id", None) if not isinstance(placement, dict) else placement.get("asset_id")
    role = getattr(placement, "role", "") if not isinstance(placement, dict) else placement.get("role", "")
    pid = str(getattr(placement, "id", "") if not isinstance(placement, dict) else placement.get("id", ""))
    label = str(getattr(placement, "label", "") if not isinstance(placement, dict) else placement.get("label", ""))
    dims = getattr(placement, "dims_m", [0.0, 0.0, 0.0]) if not isinstance(placement, dict) else placement.get("dims_m", [0.0, 0.0, 0.0])

    blob = f"{pid} {label}".lower()
    if asset_id is not None:
        return False
    is_special_furniture = role == "furniture" and any(
        tok in blob
        for tok in (
            "iv_pole",
            "iv pole",
            "iv_stand",
            "iv stand",
            "drip",
            "trolley",
            "cart",
            "easel",
            "podium",
            "lectern",
            "gurney",
            "stretcher",
            "pie_case",
            "pie_display",
        )
    )
    if role not in ("hero_prop", "dynamic_prop") and not is_special_furniture:
        return False
    if any(tok in blob for tok in ("wainscot", "baseboard", "crown_molding", "wall_molding")):
        return False
    max_dim = max([float(v) for v in (dims or [0.0, 0.0, 0.0])[:3]], default=0.0)
    return max_dim >= 0.18


_REUSE_STRIP_TOKENS = frozenset(
    {
        "booth",
        "table",
        "counter",
        "sideboard",
        "desk",
        "north",
        "south",
        "east",
        "west",
        "left",
        "right",
        "front",
        "back",
        "rear",
        "center",
        "upper",
        "lower",
        "main",
        "w",
        "e",
        "n",
        "s",
        "nw",
        "ne",
        "sw",
        "se",
        "w1",
        "w2",
        "e1",
        "e2",
        "n1",
        "n2",
        "s1",
        "s2",
    }
)


def _codegen_reuse_key(p: Any) -> str:
    pid = str(getattr(p, "id", "") if not isinstance(p, dict) else p.get("id", ""))
    label = str(getattr(p, "label", "") if not isinstance(p, dict) else p.get("label", ""))
    raw = pid.strip() or label.strip() or "hero_prop"
    tokens = re.findall(r"[a-z0-9]+", raw.lower())
    kept = [t for t in tokens if t not in _REUSE_STRIP_TOKENS and not t.isdigit()]
    return "_".join(kept) if kept else raw.lower()


def generate_bespoke_hero_scripts(
    solved: Any,
    set_spec: dict[str, Any],
    session_dir: str,
    *,
    provider: str,
    model: str,
    session_id: str | None = None,
    max_props: int = 4,
) -> tuple[dict[str, str], float]:
    """Synthesizes & validates sandboxed builder scripts for unmatched hero props, reusing by stem."""
    placements = getattr(solved, "placements", None) or []
    candidates = [p for p in placements if _is_codegen_candidate(p)]
    if not candidates or max_props <= 0:
        return {}, 0.0

    scripts_dir = os.path.join(os.path.abspath(session_dir), "hero_props")
    os.makedirs(scripts_dir, exist_ok=True)
    generated: dict[str, str] = {}
    script_by_key: dict[str, str | None] = {}
    synth_calls = 0
    synth_limit = max(0, int(max_props))
    total_cost = 0.0

    for p in candidates:
        key = _codegen_reuse_key(p)
        if key in script_by_key:
            cached_path = script_by_key[key]
            if cached_path:
                p.bespoke_script_path = cached_path
                generated[p.id] = cached_path
                print(f"[HeroCodegen] Reusing bespoke builder for '{p.id}' -> {cached_path}")
            continue
        if synth_calls >= synth_limit:
            continue

        synth_calls += 1
        p_dict = {
            "id": p.id,
            "label": p.label,
            "role": p.role,
            "dims_m": list(p.dims_m),
        }
        code, errs, cost = synthesize_hero_prop_code(
            p_dict,
            set_spec,
            provider=provider,
            model=model,
            session_id=session_id,
        )
        total_cost += cost
        if code is None:
            script_by_key[key] = None
            print(f"[HeroCodegen] Skipping bespoke build for '{p.id}' ({errs}); keeping beveled proxy.")
            continue
        safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "_", p.id).strip("_") or "hero_prop"
        out_path = os.path.abspath(os.path.join(scripts_dir, f"{safe_name}.py"))
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(code.rstrip() + "\n")
        script_by_key[key] = out_path
        p.bespoke_script_path = out_path
        generated[p.id] = out_path
        print(f"[HeroCodegen] Synthesized bespoke builder for '{p.id}' -> {out_path}")

    return generated, total_cost


def execute_sandboxed_hero_builder(
    script_path: str,
    root: Any,
    dims: tuple[float, float, float],
    mat_obj: Any,
    trim_mat: Any,
    coll: Any,
) -> tuple[bool, str]:
    """Re-validates and runs a hero builder script inside a restricted Python namespace."""
    if not script_path or not os.path.isfile(script_path):
        return False, f"Script file not found: {script_path}"

    with open(script_path, "r", encoding="utf-8") as f:
        code = _normalize_hero_code(f.read())

    ok, errs = validate_hero_builder_code(code)
    if not ok:
        return False, f"AST validation rejected '{script_path}': {'; '.join(errs)}"

    import importlib

    def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
        root_mod = str(name).split(".")[0]
        if root_mod not in ALLOWED_IMPORTS:
            raise ImportError(f"Disallowed import in hero sandbox: {name}")
        return importlib.import_module(name)

    safe_builtins = {
        "__import__": _safe_import,
        "abs": abs,
        "all": all,
        "any": any,
        "bool": bool,
        "dict": dict,
        "enumerate": enumerate,
        "float": float,
        "int": int,
        "len": len,
        "list": list,
        "max": max,
        "min": min,
        "range": range,
        "round": round,
        "set": set,
        "sorted": sorted,
        "reversed": reversed,
        "map": map,
        "filter": filter,
        "pow": pow,
        "divmod": divmod,
        "isinstance": isinstance,
        "issubclass": issubclass,
        "slice": slice,
        "str": str,
        "sum": sum,
        "tuple": tuple,
        "zip": zip,
        "Exception": Exception,
        "ValueError": ValueError,
        "TypeError": TypeError,
        "KeyError": KeyError,
        "IndexError": IndexError,
        "RuntimeError": RuntimeError,
        "ZeroDivisionError": ZeroDivisionError,
    }
    ns: dict[str, Any] = {"__builtins__": safe_builtins}

    def _cleanup_children() -> None:
        try:
            import bpy

            for ch in list(getattr(root, "children_recursive", ())):
                try:
                    bpy.data.objects.remove(ch, do_unlink=True)
                except Exception:
                    pass
        except Exception:
            pass

    try:
        exec(compile(code, script_path, "exec"), ns, ns)
        fn = ns.get("build_hero_prop")
        if not callable(fn):
            _cleanup_children()
            return False, "Missing callable 'build_hero_prop'."
        fn(root, tuple(float(v) for v in dims[:3]), mat_obj, trim_mat, coll)
        mesh_children = [ch for ch in getattr(root, "children_recursive", ()) if getattr(ch, "type", "") == "MESH"]
        if not mesh_children:
            _cleanup_children()
            return False, "build_hero_prop created zero MESH children parented to root."

        def _has_real_geometry(ch: Any) -> bool:
            if not hasattr(ch, "data"):
                return True  # Pure-Python unit-test mock without bpy.types.Mesh .data
            data = getattr(ch, "data", None)
            if data is None:
                return False
            verts = getattr(data, "vertices", None)
            polys = getattr(data, "polygons", None)
            return bool(verts is not None and len(verts) >= 4 and (polys is None or len(polys) >= 1))

        if not any(_has_real_geometry(ch) for ch in mesh_children):
            _cleanup_children()
            return False, "build_hero_prop created only empty MESH children with no vertices/faces."
        return True, ""
    except Exception as exc:
        _cleanup_children()
        return False, f"Execution error: {exc}"
