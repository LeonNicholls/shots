"""
registry.py
============

Decorator-based registration for builders. Eliminates manual registry dicts
by making registration happen at the definition site.

Usage in builder files:

    from registry import register_set

    @register_set("warehouse")
    def build_warehouse():
        ...

The decorated function is returned unmodified. Its reference is stored in
the appropriate registry dict, which downstream code imports:

    from registry import get_set_builder
"""

import importlib
import os


# ---------------------------------------------------------------------------
# Standing set builders
# ---------------------------------------------------------------------------

STANDING_SET_BUILDERS: dict[str, callable] = {}

# Lazy index: maps set_id -> module name (relative to standing_sets package).
# Populated by standing_sets/__init__.py filesystem scan. Entries are
# imported on-demand by get_set_builder().
_STANDING_SET_LAZY_INDEX: dict[str, str] = {}

# Spec index: maps set_id -> absolute path to declarative SetSpec JSON file.
_STANDING_SET_SPEC_INDEX: dict[str, str] = {}


def register_set(set_id: str):
    """Register a standing set builder function under the given set_id."""
    def decorator(func):
        if set_id in STANDING_SET_BUILDERS:
            raise ValueError(
                f"Duplicate standing set registration: '{set_id}' "
                f"(already registered to {STANDING_SET_BUILDERS[set_id].__name__})"
            )
        STANDING_SET_BUILDERS[set_id] = func
        return func
    return decorator


def get_set_builder(set_id: str) -> callable:
    """Get a standing set builder by ID.

    Checks the eagerly-loaded registry first; falls back to declarative
    JSON specs, then to the lazy module index, importing on-demand.
    Raises KeyError if the set_id is unknown.
    """
    # Already loaded?
    if set_id in STANDING_SET_BUILDERS:
        return STANDING_SET_BUILDERS[set_id]

    # Declarative SetSpec JSON
    if set_id in _STANDING_SET_SPEC_INDEX:
        spec_path = _STANDING_SET_SPEC_INDEX[set_id]
        from set_engine import build_set_from_json
        builder = lambda: build_set_from_json(spec_path)
        builder.__name__ = f"build_{set_id}_from_spec"
        return builder

    # Lazy-load from index
    if set_id in _STANDING_SET_LAZY_INDEX:
        module_name = _STANDING_SET_LAZY_INDEX[set_id]
        importlib.import_module(module_name, package="standing_sets")
        # The @register_set decorator should have populated STANDING_SET_BUILDERS
        if set_id in STANDING_SET_BUILDERS:
            return STANDING_SET_BUILDERS[set_id]

    raise KeyError(
        f"Unknown standing set '{set_id}'. "
        f"Available: {sorted(set(STANDING_SET_BUILDERS) | set(_STANDING_SET_LAZY_INDEX) | set(_STANDING_SET_SPEC_INDEX))}"
    )


def list_available_set_ids() -> list[str]:
    """Return all known set IDs (loaded, lazy-indexed, and declarative specs)."""
    return sorted(set(STANDING_SET_BUILDERS) | set(_STANDING_SET_LAZY_INDEX) | set(_STANDING_SET_SPEC_INDEX))


# ---------------------------------------------------------------------------
# Asset builders (props, furniture, etc.)
# ---------------------------------------------------------------------------

ASSET_BUILDERS: dict[str, callable] = {}


def register_asset(asset_id: str):
    """Register an asset builder function under the given asset_id."""
    def decorator(func):
        if asset_id in ASSET_BUILDERS:
            raise ValueError(
                f"Duplicate asset registration: '{asset_id}' "
                f"(already registered to {ASSET_BUILDERS[asset_id].__name__})"
            )
        ASSET_BUILDERS[asset_id] = func
        return func
    return decorator


# ---------------------------------------------------------------------------
# Dressing builders (convenience store billboard assets, etc.)
# ---------------------------------------------------------------------------

DRESSING_BUILDERS: dict[str, callable] = {}


def register_dressing(dressing_id: str):
    """Register a dressing builder function under the given dressing_id."""
    def decorator(func):
        if dressing_id in DRESSING_BUILDERS:
            raise ValueError(
                f"Duplicate dressing registration: '{dressing_id}' "
                f"(already registered to {DRESSING_BUILDERS[dressing_id].__name__})"
            )
        DRESSING_BUILDERS[dressing_id] = func
        return func
    return decorator
