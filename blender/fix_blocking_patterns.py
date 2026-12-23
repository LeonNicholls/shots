#!/usr/bin/env python3
"""
fix_blocking_patterns.py
========================

Fixes BLOCKING_PATTERN zone_requirements for archetypes where the batch
converter's regex missed actors.  For each file, reads the source to
count actual seat_actor/stand_actor calls and adds missing zone requirements.
"""

import os
import re


def count_actor_calls(source: str) -> list[dict]:
    """Count all seat_actor and stand_actor calls and extract actor info."""
    actors = []
    seen_slots = set()
    
    # Find seat_actor calls - more permissive pattern
    for m in re.finditer(
        r'(\w+_data)\s*=\s*seat_actor\(\s*(\w+)',
        source,
    ):
        data_var, actor_var = m.groups()
        # Find the ACTOR_ slot ID from the append_asset call
        slot_match = re.search(
            rf'{re.escape(actor_var)}\s*=\s*(?:append_asset|make_proxy)\([^)]*["\'](\w+)["\']',
            source,
        )
        if slot_match:
            slot_id = slot_match.group(1)
        else:
            slot_id = actor_var.upper()
        
        if not slot_id.startswith('ACTOR_'):
            slot_id = f'ACTOR_{slot_id}'
        
        if slot_id not in seen_slots:
            seen_slots.add(slot_id)
            actors.append({'slot_id': slot_id, 'posture': 'seated', 'data_var': data_var})
    
    # Find stand_actor calls
    for m in re.finditer(
        r'(\w+_data)\s*=\s*stand_actor\(\s*(\w+)',
        source,
    ):
        data_var, actor_var = m.groups()
        slot_match = re.search(
            rf'{re.escape(actor_var)}\s*=\s*(?:append_asset|make_proxy)\([^)]*["\'](\w+)["\']',
            source,
        )
        if slot_match:
            slot_id = slot_match.group(1)
        else:
            slot_id = actor_var.upper()
        
        if not slot_id.startswith('ACTOR_'):
            slot_id = f'ACTOR_{slot_id}'
        
        if slot_id not in seen_slots:
            seen_slots.add(slot_id)
            actors.append({'slot_id': slot_id, 'posture': 'standing', 'data_var': data_var})
    
    # Also look for append_asset calls spawning ACTOR_ objects that didn't
    # have seat_actor/stand_actor calls (some archetypes use loops or
    # direct placement)
    for m in re.finditer(
        r'append_asset\([^)]*["\']character_\w+["\'],\s*["\'](\w+)["\']',
        source,
    ):
        slot_id = m.group(1)
        if not slot_id.startswith('ACTOR_'):
            slot_id = f'ACTOR_{slot_id}'
        
        if slot_id not in seen_slots:
            seen_slots.add(slot_id)
            # Determine posture from asset name
            context = source[max(0, m.start()-200):m.end()+200]
            posture = 'seated' if 'seated' in context else 'standing'
            actors.append({'slot_id': slot_id, 'posture': posture, 'data_var': None})
    
    return actors


def build_zone_tags(archetype_id: str, posture: str) -> list[str]:
    """Generate zone_tags based on archetype context."""
    tags = []
    
    if posture == 'seated':
        tags.extend(['single_seated', 'two_shot_seated'])
    else:
        tags.extend(['single_standing'])
    
    id_lower = archetype_id.lower()
    
    if 'car' in id_lower:
        tags.append('in_vehicle')
    if 'office' in id_lower or 'desk' in id_lower:
        tags.append('at_desk')
    if 'interrogation' in id_lower:
        tags.append('face_to_face_OTS_2P')
    if 'courtroom' in id_lower:
        tags.append('in_courtroom')
    if 'lecture' in id_lower:
        tags.append('at_podium')
    if 'crowd' in id_lower:
        tags.append('in_crowd')
    if 'table' in id_lower:
        tags.append('dining_conversation')
    if 'standoff' in id_lower or 'mexican' in id_lower:
        tags.append('face_to_face_OTS_2P')
    if 'group' in id_lower:
        tags.append('group_around_object')
    
    return tags


def fix_blocking_pattern(filepath: str) -> bool:
    """Fix the BLOCKING_PATTERN in a single archetype file."""
    with open(filepath) as f:
        source = f.read()
    
    archetype_id = os.path.basename(filepath).replace('.py', '')
    
    # Extract num_actors from META
    m = re.search(r'"num_actors":\s*(\d+)', source)
    if not m:
        return False
    num_actors = int(m.group(1))
    
    # Count actual zone_requirements in BLOCKING_PATTERN
    req_count = len(re.findall(r'"slot_id":', source))
    
    if req_count >= num_actors:
        return False  # Already correct
    
    # Count actual actor calls
    actors = count_actor_calls(source)
    
    # If we found more actors than requirements, rebuild the zone_requirements
    if len(actors) <= req_count:
        # Use META num_actors to generate generic requirements
        actors = []
        for i in range(num_actors):
            letter = chr(65 + i)
            slot_id = f'ACTOR_{letter}'
            # Check if this actor is seated or standing
            pattern = rf'"{slot_id}"[^)]*character_(\w+)'
            am = re.search(pattern, source)
            posture = 'standing'
            if am and 'seated' in am.group(1):
                posture = 'seated'
            elif f'seat_actor' in source:
                posture = 'seated'
            actors.append({'slot_id': slot_id, 'posture': posture, 'data_var': None})
    
    # Determine arrangement
    if 'side_by_side' in source:
        arrangement_from_source = 'side_by_side'
    elif 'triangular' in source:
        arrangement_from_source = 'triangular'
    elif 'circular' in source:
        arrangement_from_source = 'circular'
    else:
        arrangement_from_source = 'face_to_face'
    
    # Build the new zone_requirements block
    req_lines = []
    for i, actor in enumerate(actors):
        tags = build_zone_tags(archetype_id, actor['posture'])
        # Determine face_target
        if num_actors == 1:
            face_target = ''
        elif i == 0:
            face_target = actors[1]['slot_id'] if len(actors) > 1 else ''
        elif i == 1:
            face_target = actors[0]['slot_id']
        else:
            face_target = actors[0]['slot_id']  # All face actor A
        
        req_lines.append(f'        {{\n'
                        f'            "slot_id": "{actor["slot_id"]}",\n'
                        f'            "posture": "{actor["posture"]}",\n'
                        f'            "zone_tags": {tags},\n'
                        f'            "face_target": "{face_target}",\n'
                        f'        }},')
    
    new_reqs = '\n'.join(req_lines)
    
    # Replace the zone_requirements section in the BLOCKING_PATTERN
    # Find the zone_requirements array
    pattern = re.compile(
        r'("zone_requirements":\s*\[)(.*?)(\s*\])',
        re.DOTALL,
    )
    
    def replacer(m):
        return f'{m.group(1)}\n{new_reqs}\n    {m.group(3).strip()}'
    
    new_source = pattern.sub(replacer, source, count=1)
    
    if new_source == source:
        print(f'  ⚠️  {archetype_id}: could not find zone_requirements to replace')
        return False
    
    with open(filepath, 'w') as f:
        f.write(new_source)
    
    print(f'  ✅ {archetype_id}: fixed {req_count} → {len(actors)} zone requirements')
    return True


def main():
    archetypes_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'archetypes')
    if not os.path.isdir(archetypes_dir):
        archetypes_dir = 'archetypes'
    
    # Only fix the known mismatches
    targets = [
        'car_2p_front_seats',
        'car_2p_one_outside_at_window',
        'courtroom_witness_stand',
        'crowd_protagonist',
        'group_around_object',
        'interrogation_room_2p',
        'lecture_hall_speaker',
        'mexican_standoff_triangular',
        'office_executive_desk',
        'table_seated_3_to_6p',
    ]
    
    fixed = 0
    for name in targets:
        fpath = os.path.join(archetypes_dir, f'{name}.py')
        if os.path.exists(fpath):
            if fix_blocking_pattern(fpath):
                fixed += 1
    
    print(f'\nFixed {fixed}/{len(targets)} archetypes')


if __name__ == '__main__':
    main()
