# Implementation Plan: Update Blender Archetype Generating Pipeline

## Phase 1: Update Generator to Output Standalone Script [checkpoint: 3544e5b]
- [x] Task: Modify `blender/archetype_generator.py` to generate the `source.py` string content instead of copying itself. [e84b994]
    - [ ] Update imports to remove `shutil` and prepare code generation logic.
    - [ ] Create a template string for the new `source.py` that includes necessary `bpy` imports, geometry helpers, and lighting.
    - [ ] Write logic to dynamically format the template string, hardcoding absolute paths, archetype ID, and base configurations based on generation arguments.
    - [ ] Implement the scene clearing command (`bpy.ops.wm.read_homefile(use_empty=True)` or similar) at the start of the generated script template.
- [x] Task: Update the tests to expect the new `source.py` behavior. [2f78dd5]
    - [ ] Inspect and update `shots/tests/archetype-generator.test.ts` to assert `source.py` contains standalone generation code instead of matching `archetype_generator.py`.
- [x] Task: Conductor - User Manual Verification 'Update Generator to Output Standalone Script' (Protocol in workflow.md)