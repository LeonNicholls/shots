"""
archetype_generator.py
======================

Main CLI orchestrator for archetype seed generation.

Given an archetype_id, this script:
  1. Resets the active Blender scene
  2. Calls the archetype module's build(props_lib) to construct geometry
  3. Saves out/scene.blend
  4. Writes out/template.json from the build's returned metadata
  5. Writes out/source.py — a self-contained snapshot of the build code,
     runnable inside Blender's text editor, useful as a diff record
     when archetypes are revised.

Usage:
    blender --background --python archetype_generator.py -- \\
        --archetype-id restaurant_2p_table \\
        --props-lib /path/to/props_library.blend \\
        --out /path/to/output_dir
"""

import bpy
import json
import os
import sys
import inspect

# ---------------------------------------------------------------------------
# Path setup — robust against Blender quirks
# ---------------------------------------------------------------------------

def _resolve_script_dir():
    """Find the directory holding this script. Tries __file__, sys.argv,
    and Blender's own text-data path before giving up."""
    # 1. The normal case
    try:
        return os.path.dirname(os.path.abspath(__file__))
    except NameError:
        pass

    # 2. Inspect argv for the script path Blender was given
    for arg in sys.argv:
        if arg.endswith("archetype_generator.py") and os.path.exists(arg):
            return os.path.dirname(os.path.abspath(arg))

    # 3. Last-ditch: use cwd
    return os.getcwd()


SCRIPT_DIR = _resolve_script_dir()
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)


# ---------------------------------------------------------------------------
# Imports — with diagnostics if they fail
# ---------------------------------------------------------------------------

try:
    import archetype_helpers
    from archetypes import BUILDERS
except ModuleNotFoundError as e:
    print()
    print("=" * 70)
    print("❌ Import failed:", e)
    print("=" * 70)
    print(f"SCRIPT_DIR resolved to: {SCRIPT_DIR}")
    print(f"sys.path[0:3]:          {sys.path[:3]}")
    print()
    print(f"Contents of {SCRIPT_DIR}:")
    if os.path.isdir(SCRIPT_DIR):
        for entry in sorted(os.listdir(SCRIPT_DIR)):
            full = os.path.join(SCRIPT_DIR, entry)
            kind = "DIR " if os.path.isdir(full) else "FILE"
            print(f"  [{kind}] {entry}")
    else:
        print(f"  ⚠️  {SCRIPT_DIR} is not a directory")

    archetypes_dir = os.path.join(SCRIPT_DIR, "archetypes")
    print()
    print(f"Looking for archetypes package at: {archetypes_dir}")
    if os.path.isdir(archetypes_dir):
        print(f"  Directory exists. Contents:")
        for entry in sorted(os.listdir(archetypes_dir)):
            print(f"    {entry}")
        init_path = os.path.join(archetypes_dir, "__init__.py")
        if not os.path.exists(init_path):
            print(f"  ❌ __init__.py is MISSING — this is why the import fails.")
            print(f"     The archetypes/ directory must contain __init__.py")
            print(f"     to be importable as a package.")
    else:
        print(f"  ❌ Directory does NOT exist.")
        print(f"     Expected file layout (next to archetype_generator.py):")
        print(f"       archetype_helpers.py")
        print(f"       archetype_generator.py    ← this script")
        print(f"       archetypes/")
        print(f"         __init__.py")
        print(f"         _camera_kit.py")
        print(f"         restaurant_2p_table.py")
        print(f"         office_desk_2p.py")
        print(f"         living_room_2p_seated_facing.py")
        print(f"         kitchen_counter_2p.py")
        print(f"         car_2p_front_seats.py")
        print(f"         monologue_solo.py")
        print(f"         bedside_visitor.py")
        print(f"         bar_counter_2p.py")
    print("=" * 70)
    sys.exit(1)


# ---------------------------------------------------------------------------
# Source.py snapshot generation
# ---------------------------------------------------------------------------

# Lines we strip when assembling source.py: import lines that reference
# the package layout (we inline everything, so these become unnecessary
# and would fail at runtime inside Blender's text editor).
_STRIP_IMPORT_PREFIXES = (
    "from archetype_helpers ",
    "from archetypes._camera_kit ",
    "from archetypes ",
    "import archetype_helpers",
)


def _strip_package_imports(src: str) -> str:
    """Remove imports that only make sense in the package layout.

    Handles single-line imports (`from foo import bar`) and multi-line
    parenthesized imports (`from foo import (\\n  bar,\\n  baz,\\n)`).
    Whitespace-only and comment lines are preserved.
    """
    out_lines = []
    skip_until_close_paren = False

    for line in src.splitlines():
        if skip_until_close_paren:
            # We're inside a multi-line import that we're stripping.
            # Skip everything up through (and including) the closing paren.
            if ")" in line:
                skip_until_close_paren = False
            continue

        stripped = line.lstrip()
        if any(stripped.startswith(p) for p in _STRIP_IMPORT_PREFIXES):
            # This is a package import we want to remove.
            if "(" in line and ")" not in line:
                # Multi-line: remember to skip through the closing paren.
                out_lines.append("# (inlined from package modules)")
                skip_until_close_paren = True
            # Single-line: just drop it.
            continue
        out_lines.append(line)

    return "\n".join(out_lines)


def _read_module_source(module) -> str:
    """Return the cleaned source of a module."""
    return _strip_package_imports(inspect.getsource(module))


def write_source_py(out_path: str,
                    archetype_module,
                    props_lib_path: str) -> None:
    """Assemble a self-contained source.py snapshot.

    Layout of the output file:
      1. Header docstring (archetype id + version + props_lib path)
      2. Inlined archetype_helpers module body
      3. Inlined archetypes._camera_kit module body
      4. Inlined archetype module body
      5. __main__ guard that resets and runs build()
    """
    # 1. Read package modules
    helpers_src = _read_module_source(archetype_helpers)

    from archetypes import _camera_kit
    camera_kit_src = _read_module_source(_camera_kit)

    archetype_src = _read_module_source(archetype_module)

    meta = archetype_module.META
    archetype_id = meta["archetype_id"]
    version = meta["version"]

    header = (
        f'"""\n'
        f'source.py — snapshot of {archetype_id} v{version}\n'
        f'\n'
        f'This file is a self-contained, runnable record of the seed-build\n'
        f'code at the time the archetype was generated. To re-run inside\n'
        f"Blender's text editor:\n"
        f'    1. Open Blender\n'
        f'    2. Open this file in the Text Editor (Text → Open)\n'
        f'    3. Adjust PROPS_LIB at the bottom if needed\n'
        f'    4. Run Script (Alt-P)\n'
        f'\n'
        f'Generated by archetype_generator.py.\n'
        f'"""\n'
    )

    runner = (
        '\n'
        '# ---------------------------------------------------------------------------\n'
        '# Standalone runner\n'
        '# ---------------------------------------------------------------------------\n'
        '\n'
        f'PROPS_LIB = {props_lib_path!r}\n'
        '\n'
        'if __name__ == "__main__":\n'
        '    reset_scene()\n'
        '    template = build(PROPS_LIB)\n'
        '    print()\n'
        f'    print("✅ Built archetype: {archetype_id} v{version}")\n'
        '    print(f"   actors:      {len(template[\'slots\'][\'actors\'])}")\n'
        '    print(f"   hero_props:  {len(template[\'slots\'][\'hero_props\'])}")\n'
        '    print(f"   fixed_props: {len(template[\'slots\'][\'fixed_props\'])}")\n'
        '    print(f"   cameras:     {len(template[\'cameras\'])}")\n'
    )

    parts = [
        header,
        "# ===========================================================================",
        "# 1. Helpers (inlined from archetype_helpers.py)",
        "# ===========================================================================",
        helpers_src,
        "",
        "# ===========================================================================",
        "# 2. Camera kit (inlined from archetypes/_camera_kit.py)",
        "# ===========================================================================",
        camera_kit_src,
        "",
        "# ===========================================================================",
        f"# 3. Archetype: {archetype_id}",
        "# ===========================================================================",
        archetype_src,
        runner,
    ]

    with open(out_path, "w") as f:
        f.write("\n".join(parts))


# ---------------------------------------------------------------------------
# Main generation pipeline
# ---------------------------------------------------------------------------

def generate(archetype_id: str, out_dir: str, props_lib: str) -> None:
    """Build a single archetype and emit scene.blend, template.json, source.py."""

    if archetype_id not in BUILDERS:
        avail = ", ".join(sorted(BUILDERS.keys()))
        print(f"❌ Unknown archetype_id: {archetype_id}")
        print(f"   Available: {avail}")
        sys.exit(2)

    archetype_module = BUILDERS[archetype_id]

    print(f"🚀 Generating archetype: {archetype_id} "
          f"v{archetype_module.META['version']}")
    print(f"   out_dir:   {out_dir}")
    print(f"   props_lib: {props_lib}")

    if not os.path.exists(props_lib):
        print(f"⚠️  props_lib not found at {props_lib} — "
              f"build will use proxy boxes for missing assets.")

    os.makedirs(out_dir, exist_ok=True)

    # 1. Reset scene to a clean state
    archetype_helpers.reset_scene()

    # 2. Build the seed geometry
    template = archetype_module.build(props_lib)

    # 3. Save scene.blend
    blend_path = os.path.join(out_dir, "scene.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
    print(f"   💾 wrote {blend_path}")

    # 4. Write template.json — inject BLOCKING_PATTERN if the module has one
    if hasattr(archetype_module, "BLOCKING_PATTERN") and "blocking_pattern" not in template:
        template["blocking_pattern"] = archetype_module.BLOCKING_PATTERN

    if hasattr(archetype_module, "META") and "posture_variants" in archetype_module.META:
        template["posture_variants"] = archetype_module.META["posture_variants"]

    tmpl_path = os.path.join(out_dir, "template.json")
    with open(tmpl_path, "w") as f:
        json.dump(template, f, indent=2)
    print(f"   📄 wrote {tmpl_path}")

    # 5. Write source.py snapshot
    src_path = os.path.join(out_dir, "source.py")
    write_source_py(src_path, archetype_module, os.path.abspath(props_lib))
    print(f"   📜 wrote {src_path}")

    n_actors  = len(template["slots"]["actors"])
    n_hero    = len(template["slots"]["hero_props"])
    n_fixed   = len(template["slots"]["fixed_props"])
    n_cameras = len(template["cameras"])
    print(f"✅ Done. {n_actors} actors, {n_hero} hero props, "
          f"{n_fixed} fixed props, {n_cameras} cameras.")


# ---------------------------------------------------------------------------
# CLI parsing — Blender passes args after `--`
# ---------------------------------------------------------------------------

def _parse_argv():
    import argparse

    if "--" in sys.argv:
        argv = sys.argv[sys.argv.index("--") + 1:]
    else:
        argv = sys.argv[1:]

    p = argparse.ArgumentParser(
        description="Generate scene archetype seed (.blend + template.json + source.py)"
    )
    p.add_argument("--archetype-id", required=True,
                   help="One of: " + ", ".join(sorted(BUILDERS.keys())))
    p.add_argument("--props-lib", required=True,
                   help="Path to props_library.blend")
    p.add_argument("--out", required=True,
                   help="Output directory")
    p.add_argument("--list", action="store_true",
                   help="Print the registered archetypes and exit")

    args = p.parse_args(argv)
    return args


def main():
    args = _parse_argv()
    if args.list:
        print("Registered archetypes:")
        for aid in sorted(BUILDERS.keys()):
            mod = BUILDERS[aid]
            print(f"  {aid:40s}  v{mod.META['version']}  "
                  f"({mod.META['num_actors']} actor(s))")
        return
    generate(args.archetype_id, args.out, args.props_lib)


if __name__ == "__main__":
    main()