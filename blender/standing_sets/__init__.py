"""
standing_sets
=============
Modular registry of all standing set builders.
Each set lives in its own module and registers via @register_set.

Lazy-loading: at import time, only the filesystem is scanned to discover
set IDs. The actual module containing the builder is imported on-demand
when get_set_builder(set_id) is first called. This keeps startup fast
even with 100+ sets.
"""

import ast
import json
import os
from registry import (
    STANDING_SET_BUILDERS,
    _STANDING_SET_LAZY_INDEX,
    _STANDING_SET_SPEC_INDEX,
    register_set,
    get_set_builder,
    list_available_set_ids,
)

_HERE = os.path.dirname(os.path.abspath(__file__))


def _scan_set_ids():
    """Scan set module files via AST and declarative JSON specs to discover set_ids."""
    # 1. Scan Python builder modules
    for fname in sorted(os.listdir(_HERE)):
        if not fname.endswith(".py") or fname.startswith("_"):
            continue
        fpath = os.path.join(_HERE, fname)
        try:
            with open(fpath, "r", encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=fpath)
        except SyntaxError:
            continue

        mod_name = fname[:-3]  # e.g. "warehouse"
        for node in ast.iter_child_nodes(tree):
            if isinstance(node, ast.FunctionDef):
                for dec in node.decorator_list:
                    if (
                        isinstance(dec, ast.Call)
                        and isinstance(dec.func, ast.Name)
                        and dec.func.id == "register_set"
                        and dec.args
                        and isinstance(dec.args[0], ast.Constant)
                        and isinstance(dec.args[0].value, str)
                    ):
                        set_id = dec.args[0].value
                        if set_id not in _STANDING_SET_LAZY_INDEX:
                            _STANDING_SET_LAZY_INDEX[set_id] = f".{mod_name}"

    # 2. Scan declarative SetSpec JSON files
    specs_dir = os.path.join(_HERE, "specs")
    if os.path.isdir(specs_dir):
        for fname in sorted(os.listdir(specs_dir)):
            if fname.endswith(".json"):
                spec_path = os.path.join(specs_dir, fname)
                try:
                    with open(spec_path, "r", encoding="utf-8") as f:
                        spec = json.load(f)
                    set_id = spec.get("set_id")
                    if set_id and set_id not in _STANDING_SET_SPEC_INDEX:
                        _STANDING_SET_SPEC_INDEX[set_id] = spec_path
                except Exception:
                    pass


# Populate the lazy index on first import of this package
_scan_set_ids()

__all__ = [
    "STANDING_SET_BUILDERS",
    "register_set",
    "get_set_builder",
    "list_available_set_ids",
]
