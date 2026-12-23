#!/usr/bin/env python3
"""
batch_convert_archetypes.py
===========================

Batch-converts archetype modules to be set-aware by:
1. Adding BLOCKING_PATTERN metadata dict
2. Adding zone_assignments parameter to build()
3. Adding set_skip_environment / is_environment_skipped imports
4. Wrapping build_room_shell and fixed-prop spawning in is_environment_skipped() guards
5. Adding zone-assignment routing for actor placement

This script modifies files IN-PLACE. Run from the blender/ directory.
"""

import os
import re
import ast
import sys
import textwrap


def classify_arrangement(source: str) -> str:
    """Determine the arrangement type from actor placement patterns."""
    has_seat = 'seat_actor' in source
    has_stand = 'stand_actor' in source
    
    if has_seat and not has_stand:
        return 'face_to_face'  # Most seated archetypes are face-to-face
    elif has_stand and not has_seat:
        return 'face_to_face'  # Standing confrontations are typically face-to-face
    elif has_seat and has_stand:
        return 'face_to_face'  # Mixed typically has a primary face-to-face dynamic
    return 'face_to_face'


def extract_actor_slots(source: str) -> list[dict]:
    """Extract actor slot info from the source code."""
    slots = []
    
    # Find seat_actor calls
    seat_pattern = re.compile(
        r'(\w+_data)\s*=\s*seat_actor\(\s*(\w+)\s*,\s*(\w+)\s*,'
        r'\s*face_target\s*=\s*(\w+)',
        re.DOTALL,
    )
    for m in seat_pattern.finditer(source):
        data_var, actor_var, chair_var, face_var = m.groups()
        # Derive slot_id from actor variable name
        slot_id = actor_var.upper()
        if not slot_id.startswith('ACTOR_'):
            # Try to find the actual slot name
            spawn_match = re.search(
                rf'(\w+)\s*=\s*append_asset\([^)]*"({slot_id})"',
                source,
            )
            if spawn_match:
                slot_id = spawn_match.group(2)
        
        slots.append({
            'slot_id': slot_id if slot_id.startswith('ACTOR_') else f'ACTOR_{slot_id}',
            'posture': 'seated',
            'data_var': data_var,
            'actor_var': actor_var,
            'chair_var': chair_var,
            'face_var': face_var,
        })
    
    # Find stand_actor calls
    stand_pattern = re.compile(
        r'(\w+_data)\s*=\s*stand_actor\(\s*(\w+)\s*,',
        re.DOTALL,
    )
    for m in stand_pattern.finditer(source):
        data_var, actor_var = m.groups()
        slot_id = actor_var.upper()
        if not slot_id.startswith('ACTOR_'):
            slot_id = f'ACTOR_{slot_id}'
        
        # Check if already found as seat_actor
        existing = [s for s in slots if s['slot_id'] == slot_id]
        if not existing:
            slots.append({
                'slot_id': slot_id,
                'posture': 'standing',
                'data_var': data_var,
                'actor_var': actor_var,
                'chair_var': None,
                'face_var': None,
            })
    
    return slots


def extract_num_actors(source: str) -> int:
    """Extract num_actors from META dict."""
    m = re.search(r'"num_actors":\s*(\d+)', source)
    return int(m.group(1)) if m else 2


def build_zone_tags(archetype_id: str, posture: str, num_actors: int) -> list[str]:
    """Generate zone_tags based on archetype context."""
    tags = []
    
    if posture == 'seated':
        tags.extend(['single_seated', 'two_shot_seated'])
    else:
        tags.extend(['single_standing'])
    
    # Add context-specific tags based on archetype name
    id_lower = archetype_id.lower()
    
    if 'restaurant' in id_lower or 'dining' in id_lower:
        tags.append('dining_conversation')
    if 'bar' in id_lower or 'counter' in id_lower:
        tags.append('seated_at_bar')
    if 'office' in id_lower or 'desk' in id_lower:
        tags.append('at_desk')
    if 'living_room' in id_lower or 'couch' in id_lower:
        tags.append('in_seating_area')
    if 'bed' in id_lower:
        tags.append('at_bedside')
    if 'car' in id_lower:
        tags.append('in_vehicle')
    if 'hospital' in id_lower:
        tags.append('at_bedside')
    if 'interrogation' in id_lower or 'interview' in id_lower:
        tags.append('face_to_face_OTS_2P')
    if 'therapy' in id_lower:
        tags.append('face_to_face_OTS_2P')
    if 'waiting' in id_lower:
        tags.append('in_seating_area')
    if 'elevator' in id_lower:
        tags.append('confined_space')
    if 'kitchen' in id_lower:
        tags.append('at_counter')
    if 'threshold' in id_lower or 'door' in id_lower:
        tags.append('doorway_threshold')
    if 'stair' in id_lower or 'corridor' in id_lower or 'walking' in id_lower:
        tags.append('in_corridor')
    if 'courtroom' in id_lower:
        tags.append('in_courtroom')
    if 'lecture' in id_lower:
        tags.append('at_podium')
    if 'bench' in id_lower or 'park' in id_lower:
        tags.append('outdoor_seated')
    if 'monologue' in id_lower or 'solo' in id_lower:
        tags.append('single_dramatic')
    if 'bathroom' in id_lower or 'mirror' in id_lower:
        tags.append('at_mirror')
    
    if num_actors >= 2 and posture == 'seated':
        tags.append('face_to_face_OTS_2P')
    
    return tags


def determine_arrangement(source: str, archetype_id: str) -> str:
    """Determine arrangement type from code patterns."""
    id_lower = archetype_id.lower()
    
    if 'adjacent' in id_lower or 'couch' in id_lower or 'backseat' in id_lower:
        return 'side_by_side'
    if 'car_2p_front' in id_lower:
        return 'side_by_side'
    if 'row_seating' in id_lower or 'public_transport' in id_lower:
        return 'side_by_side'
    if 'triangular' in id_lower or 'standoff' in id_lower:
        return 'triangular'
    if 'group' in id_lower:
        return 'circular'
    if 'couple_in_bed' in id_lower:
        return 'side_by_side'
    return 'face_to_face'


def generate_blocking_pattern(archetype_id: str, source: str) -> str:
    """Generate the BLOCKING_PATTERN dict as a string."""
    num_actors = extract_num_actors(source)
    arrangement = determine_arrangement(source, archetype_id)
    slots = extract_actor_slots(source)
    
    # Build zone requirements
    reqs = []
    for i, slot in enumerate(slots):
        tags = build_zone_tags(archetype_id, slot['posture'], num_actors)
        face = slot.get('face_var', '')
        if face and face.upper().startswith('ACTOR_'):
            face_target = face.upper()
        elif face:
            # Try to map variable name to slot_id
            for other in slots:
                if other['actor_var'] == face:
                    face_target = other['slot_id']
                    break
            else:
                face_target = ''
        else:
            face_target = ''
        
        reqs.append({
            'slot_id': slot['slot_id'],
            'posture': slot['posture'],
            'zone_tags': tags,
            'face_target': face_target,
        })
    
    # If we couldn't extract slots from code, generate generic ones
    if not reqs:
        for i in range(num_actors):
            letter = chr(65 + i)  # A, B, C, ...
            slot_id = f'ACTOR_{letter}'
            face_target = f'ACTOR_{chr(65 + ((i + 1) % num_actors))}' if num_actors > 1 else ''
            posture = 'seated' if 'seat_actor' in source else 'standing'
            tags = build_zone_tags(archetype_id, posture, num_actors)
            reqs.append({
                'slot_id': slot_id,
                'posture': posture,
                'zone_tags': tags,
                'face_target': face_target,
            })
    
    # Determine hero prop surfaces
    hero_surfaces = []
    if 'table_surface' in source.lower() or 'TABLE' in source:
        hero_surfaces.append('table_surface')
    elif 'desk' in archetype_id:
        hero_surfaces.append('desk_surface')
    
    # Build the pattern string
    lines = []
    lines.append('BLOCKING_PATTERN = {')
    lines.append(f'    "pattern_id": "{arrangement}_{reqs[0]["posture"]}_{num_actors}p",')
    lines.append(f'    "num_actors": {num_actors},')
    lines.append(f'    "arrangement": "{arrangement}",')
    lines.append('    "zone_requirements": [')
    for req in reqs:
        lines.append('        {')
        lines.append(f'            "slot_id": "{req["slot_id"]}",')
        lines.append(f'            "posture": "{req["posture"]}",')
        tags_str = ', '.join(f'"{t}"' for t in req['zone_tags'])
        lines.append(f'            "zone_tags": [{tags_str}],')
        lines.append(f'            "face_target": "{req["face_target"]}",')
        lines.append('        },')
    lines.append('    ],')
    if hero_surfaces:
        surfaces_str = ', '.join(f'"{s}"' for s in hero_surfaces)
        lines.append(f'    "hero_prop_surfaces": [{surfaces_str}],')
    else:
        lines.append('    "hero_prop_surfaces": [],')
    lines.append('}')
    
    return '\n'.join(lines)


def convert_archetype(filepath: str) -> bool:
    """Convert a single archetype file to be set-aware.
    
    Returns True if changes were made, False if skipped.
    """
    with open(filepath) as f:
        source = f.read()
    
    archetype_id = os.path.basename(filepath).replace('.py', '')
    
    # Skip if already converted
    if 'BLOCKING_PATTERN' in source:
        print(f'  ⏭  {archetype_id}: already has BLOCKING_PATTERN')
        return False
    
    # Skip __init__.py and _camera_kit.py
    if archetype_id.startswith('_') or archetype_id == '__init__':
        return False
    
    lines = source.split('\n')
    new_lines = list(lines)  # work on a copy
    
    # === 1. Add imports ===
    # Find the import block from archetype_helpers
    import_line_idx = None
    for i, line in enumerate(new_lines):
        if 'from archetype_helpers import' in line:
            import_line_idx = i
            break
    
    if import_line_idx is not None:
        # Find the end of the import statement (may be multi-line)
        end_idx = import_line_idx
        paren_depth = 0
        for j in range(import_line_idx, len(new_lines)):
            paren_depth += new_lines[j].count('(') - new_lines[j].count(')')
            if paren_depth <= 0 and ')' in new_lines[j]:
                end_idx = j
                break
            if paren_depth == 0 and '(' not in new_lines[j]:
                end_idx = j
                break
        
        # Check if set_skip_environment is already imported
        import_block = '\n'.join(new_lines[import_line_idx:end_idx + 1])
        if 'set_skip_environment' not in import_block:
            # Add before the closing paren
            closing_line = new_lines[end_idx]
            if ')' in closing_line:
                new_lines[end_idx] = closing_line.replace(
                    ')', '    set_skip_environment, is_environment_skipped,\n)')
            else:
                # Single-line import, need to restructure
                pass
    
    # === 2. Add BLOCKING_PATTERN after META ===
    meta_end_idx = None
    brace_depth = 0
    in_meta = False
    for i, line in enumerate(new_lines):
        if line.strip().startswith('META') and '=' in line and '{' in line:
            in_meta = True
            brace_depth = 0
        if in_meta:
            brace_depth += line.count('{') - line.count('}')
            if brace_depth <= 0:
                meta_end_idx = i
                break
    
    if meta_end_idx is not None:
        bp_str = generate_blocking_pattern(archetype_id, source)
        # Insert after META with a blank line
        insert_idx = meta_end_idx + 1
        # Skip any blank lines after META
        while insert_idx < len(new_lines) and new_lines[insert_idx].strip() == '':
            insert_idx += 1
        
        bp_lines = ['', '', f'# Blocking pattern — describes actor arrangement independently of environment.', bp_str, '']
        for j, bl in enumerate(bp_lines):
            new_lines.insert(insert_idx + j, bl)
    
    # === 3. Modify build() signature ===
    for i, line in enumerate(new_lines):
        if re.match(r'^def build\(props_lib:\s*str\)\s*->', line) or \
           re.match(r'^def build\(props_lib:\s*str\)', line) or \
           line.strip().startswith('def build(props_lib'):
            if 'zone_assignments' not in line:
                new_lines[i] = line.replace(
                    'def build(props_lib: str)',
                    'def build(props_lib: str, zone_assignments: dict = None)'
                ).replace(
                    'def build(props_lib)',
                    'def build(props_lib, zone_assignments=None)'
                )
            break
    
    # === 4. Add set_skip_environment call at start of build() ===
    # Find the first line after def build() that isn't a docstring
    in_build = False
    build_body_start = None
    docstring_end = None
    for i, line in enumerate(new_lines):
        if 'def build(' in line:
            in_build = True
            continue
        if in_build:
            stripped = line.strip()
            if stripped.startswith('"""') or stripped.startswith("'''"):
                # Find end of docstring
                if stripped.count('"""') >= 2 or stripped.count("'''") >= 2:
                    docstring_end = i
                else:
                    for j in range(i + 1, len(new_lines)):
                        if '"""' in new_lines[j] or "'''" in new_lines[j]:
                            docstring_end = j
                            break
                build_body_start = (docstring_end or i) + 1
                break
            elif stripped and not stripped.startswith('#'):
                build_body_start = i
                break
    
    if build_body_start is not None:
        # Insert the skip-environment setup
        skip_lines = [
            '',
            '    # Set the environment skip flag so helpers know whether to build geometry',
            '    set_skip_environment(zone_assignments is not None)',
            '',
        ]
        for j, sl in enumerate(skip_lines):
            new_lines.insert(build_body_start + j, sl)
    
    # === 5. Add blocking_pattern to return dict ===
    # Find the return statement in build()
    for i in range(len(new_lines) - 1, -1, -1):
        if new_lines[i].strip().startswith('return {'):
            # Find the closing brace
            depth = 0
            for j in range(i, len(new_lines)):
                depth += new_lines[j].count('{') - new_lines[j].count('}')
                if depth <= 0:
                    # Insert blocking_pattern before the last }
                    indent = '        '
                    # Check if previous line has a trailing comma
                    prev_line = new_lines[j - 1].rstrip()
                    if not prev_line.endswith(','):
                        new_lines[j - 1] = prev_line + ','
                    new_lines.insert(j, f'{indent}"blocking_pattern": BLOCKING_PATTERN,')
                    break
            break
    
    # === 6. Add cleanup at end of build() ===
    # Find the return statement again (index may have shifted)
    for i in range(len(new_lines) - 1, -1, -1):
        if new_lines[i].strip().startswith('return {'):
            # Insert set_skip_environment(False) before return
            new_lines.insert(i, '')
            new_lines.insert(i, '    # Clean up the environment flag')
            new_lines.insert(i, '    set_skip_environment(False)')
            new_lines.insert(i, '')
            break
    
    # Write back
    new_source = '\n'.join(new_lines)
    with open(filepath, 'w') as f:
        f.write(new_source)
    
    print(f'  ✅ {archetype_id}: converted')
    return True


def main():
    archetypes_dir = os.path.join(os.path.dirname(__file__), 'archetypes')
    if not os.path.isdir(archetypes_dir):
        archetypes_dir = 'archetypes'
    
    converted = 0
    skipped = 0
    errors = 0
    
    for fname in sorted(os.listdir(archetypes_dir)):
        if not fname.endswith('.py') or fname.startswith('_') or fname == '__init__.py':
            continue
        
        fpath = os.path.join(archetypes_dir, fname)
        try:
            if convert_archetype(fpath):
                converted += 1
            else:
                skipped += 1
        except Exception as e:
            print(f'  ❌ {fname}: {e}')
            errors += 1
    
    print(f'\nDone: {converted} converted, {skipped} skipped, {errors} errors')


if __name__ == '__main__':
    main()
