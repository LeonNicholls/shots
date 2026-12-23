"""
beat_schema.py
==============

Defines the Beat and BeatActorState data classes for staging and blocking,
along with methods to resolve their world-space positions within standing sets.
"""

from __future__ import annotations
import os
import json
import math
from dataclasses import dataclass, field, asdict
from typing import Optional, Any
import bpy
from mathutils import Vector

def _load_set_catalog_entry(catalog_path, set_id):
    if catalog_path and os.path.exists(catalog_path):
        try:
            with open(catalog_path, 'r') as f:
                catalog = json.load(f)
            entry = catalog.get("sets", {}).get(set_id)
            if entry:
                return entry
        except Exception as e:
            print(f"  ⚠️  Failed to read catalog: {e}")

    # Fallback to custom sets directory
    if catalog_path:
        custom_path = os.path.join(os.path.dirname(catalog_path), 'sets', f'{set_id}.json')
        if os.path.exists(custom_path):
            try:
                with open(custom_path, 'r') as f:
                    entry = json.load(f)
                return entry
            except Exception as e:
                print(f"  ⚠️  Failed to read custom set file {custom_path}: {e}")
    return None

@dataclass
class BeatActorState:
    actor_id: str           # Character ID (e.g., "SARAH")
    zone: str = ""          # Action zone name in the standing set
    posture: str = "standing" # e.g. "standing", "seated", "seated_at_table", "seated_at_bar"
    face: str = ""          # Target: another actor ID, zone name, or "camera"
    position_xyz: Optional[list[float]] = None # Optional manual coordinates

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> BeatActorState:
        actor_id = d.get("id") or d.get("actor_id")
        if not actor_id:
            raise ValueError("BeatActorState must have 'id' or 'actor_id'")
        return cls(
            actor_id=str(actor_id),
            zone=str(d.get("zone", "")),
            posture=str(d.get("posture", "standing")),
            face=str(d.get("face", "")),
            position_xyz=d.get("position_xyz"),
        )


@dataclass
class ResolvedBeatActor:
    actor_id: str
    posture: str
    position: Vector
    yaw_deg: float
    face: str
    beat_id: str = ""
    zone: str = ""


@dataclass
class Beat:
    beat_id: str
    description: str
    actors: list[BeatActorState] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> Beat:
        actor_list = d.get("actors", [])
        actors = [BeatActorState.from_dict(act) for act in actor_list]
        return cls(
            beat_id=str(d.get("beat_id", "")),
            description=str(d.get("description", "")),
            actors=actors,
        )

    def resolve_positions(self, set_root: bpy.types.Object, binding: dict = None, slot_to_obj_name: dict = None, catalog_path: str = None) -> list[ResolvedBeatActor]:
        """Resolves zones and coordinates into world-space positions.
        
        Returns a list of ResolvedBeatActor objects.
        """
        resolved_actors = []
        
        set_entry = None
        if catalog_path and binding and "standing_set_id" in binding:
            set_entry = _load_set_catalog_entry(catalog_path, binding["standing_set_id"])
            
        is_preposed_set = False
        if set_entry and set_entry.get("set_type") == "preposed":
            is_preposed_set = True
            
        for state in self.actors:
            pos = None
            yaw = 0.0
            resolved_posture = state.posture
            
            # 0. Pre-posed mannequin set resolution path
            if is_preposed_set:
                target_slot = None
                actor_id_upper = state.actor_id.upper()
                if actor_id_upper in ["ACTOR_A", "ACTOR_B", "ACTOR_1", "ACTOR_2", "ACTOR_C"]:
                    target_slot = actor_id_upper
                elif binding and "slots" in binding:
                    for slot_id, slot_data in binding["slots"].items():
                        char_id = slot_data.get("character_id", "")
                        if char_id and char_id.upper() == actor_id_upper:
                            target_slot = slot_id
                            break
                            
                if target_slot and "preposed_actors" in set_entry:
                    preposed_entry = set_entry["preposed_actors"].get(target_slot)
                    if preposed_entry:
                        pos_data = None
                        if state.zone:
                            # Strip prefix/suffix
                            zone_clean = state.zone
                            if zone_clean.endswith("_zone"):
                                zone_clean = zone_clean[:-5]
                            if zone_clean.startswith("room."):
                                zone_clean = zone_clean[5:]
                            
                            # Match positions
                            pos_data = preposed_entry["positions"].get(zone_clean) or preposed_entry["positions"].get(state.zone)
                            if not pos_data:
                                # Try case insensitive
                                for p_name, p_val in preposed_entry["positions"].items():
                                    if p_name.lower() == zone_clean.lower() or p_name.lower() == state.zone.lower():
                                        pos_data = p_val
                                        break
                                        
                        # Fallback to default
                        if pos_data is None:
                            pos_data = next((p for p in preposed_entry["positions"].values() if p.get("is_default")), None)
                            if pos_data is None and preposed_entry["positions"]:
                                pos_data = list(preposed_entry["positions"].values())[0]
                                
                        if pos_data:
                            pos = Vector(pos_data["location"])
                            yaw = pos_data["yaw_deg"]
                            resolved_posture = pos_data.get("posture", state.posture)
                            print(f"  🎯 [preposed-resolve] Resolved preposed actor {state.actor_id} (slot {target_slot}) to '{pos_data.get('label')}' at {list(pos)} with yaw {yaw}")
                            
            if pos is not None:
                resolved_actors.append(
                    ResolvedBeatActor(
                        actor_id=state.actor_id,
                        posture=resolved_posture,
                        position=pos,
                        yaw_deg=float(yaw),
                        face=state.face,
                        beat_id=self.beat_id,
                        zone=state.zone
                    )
                )
                continue
                
            # 1. If explicit position_xyz is given, use it
            if state.position_xyz is not None and len(state.position_xyz) == 3:
                pos = Vector(state.position_xyz)
                yaw = 0.0
            
            # 2. Otherwise lookup the action zone
            elif state.zone:
                # Normalize zone name by stripping "room." prefix if present
                zone_name = state.zone
                if zone_name.startswith("room."):
                    zone_name = zone_name[len("room."):]
                
                zone_obj = self._find_zone_object(set_root, zone_name)
                if zone_obj is not None:
                    pos = zone_obj.matrix_world.translation.copy()
                    yaw = zone_obj.get("facing_deg", 0.0)
                    
                    # Doorway Exit Rule:
                    # Check if the beat_id or description indicates an exit/departure,
                    # and the zone is a doorway/entry/exit zone.
                    is_exit_beat = any(w in self.beat_id.lower() or w in self.description.lower() for w in ["exit", "leave", "depart"])
                    is_door_zone = any(w in zone_name.lower() for w in ["door", "entry", "exit", "entrance"])
                    if is_exit_beat and is_door_zone:
                        yaw = (yaw + 180.0) % 360.0
                        print(f"  🚪 Doorway Exit Rule triggered for {state.actor_id} at {zone_name} in beat {self.beat_id}. Flipped yaw to {yaw:.1f}")
                else:
                    print(f"  ⚠️  Action zone '{zone_name}' (from state.zone='{state.zone}') not found on set.")

            # 3. High-priority slot-based fallback if still unresolved
            if pos is None:
                if binding and "slots" in binding and "zone_assignments" in binding:
                    target_slot = None
                    actor_id_upper = state.actor_id.upper()
                    for slot_id, slot_data in binding["slots"].items():
                        char_id = slot_data.get("character_id", "")
                        if char_id and char_id.upper() == actor_id_upper:
                            target_slot = slot_id
                            break
                    
                    if target_slot:
                        assigned_zone = binding["zone_assignments"].get(target_slot)
                        if assigned_zone:
                            zone_obj = self._find_zone_object(set_root, assigned_zone)
                            if zone_obj is not None:
                                pos = zone_obj.matrix_world.translation.copy()
                                yaw = zone_obj.get("facing_deg", 0.0)
                                print(f"  ℹ️  Resolved actor '{state.actor_id}' via slot '{target_slot}' zone assignment '{assigned_zone}'.")
            
            # 4. Low-priority fallback matching for bound hero props (e.g. rusted_forklift_zone -> PROP_HERO_PROP_1)
            if pos is None and state.zone:
                # Normalize zone name by stripping "room." prefix if present
                zone_name = state.zone
                if zone_name.startswith("room."):
                    zone_name = zone_name[len("room."):]
                if binding and "slots" in binding:
                    norm_zone = zone_name.lower()
                    for suffix in ["_zone", "_position", "_area", "_spot", "_location"]:
                        if norm_zone.endswith(suffix):
                            norm_zone = norm_zone[:-len(suffix)]
                    norm_zone = norm_zone.replace(" ", "_").strip("_")
                    
                    found_prop_obj = None
                    found_prop_slot = None
                    for slot_id, prop_data in binding["slots"].items():
                        if slot_id.startswith("HERO_"):
                            asset_id = prop_data.get("asset", "")
                            if asset_id:
                                norm_asset = asset_id.lower().replace(" ", "_").strip("_")
                                if norm_zone == norm_asset or norm_zone in norm_asset or norm_asset in norm_zone:
                                    # Match! Get Blender object name
                                    blender_name = slot_to_obj_name.get(slot_id) if slot_to_obj_name else None
                                    if not blender_name:
                                        blender_name = f"PROP_{slot_id}"
                                    
                                    p_obj = bpy.data.objects.get(blender_name)
                                    if p_obj:
                                        found_prop_obj = p_obj
                                        found_prop_slot = slot_id
                                        break
                    
                    if not found_prop_obj:
                        # Fallback: search all objects in the scene for a matching word (e.g., "crate" or "forklift")
                        words = [w for w in norm_zone.split("_") if w not in ["zone", "position", "area", "spot", "location", "wooden", "rusted"]]
                        for obj in bpy.data.objects:
                            obj_name_lower = obj.name.lower()
                            if any(word in obj_name_lower for word in words if len(word) > 2):
                                found_prop_obj = obj
                                found_prop_slot = "SCENE_OBJECT"
                                break
                                
                    if found_prop_obj:
                        pos = found_prop_obj.matrix_world.translation.copy()
                        # Offset slightly (e.g. Y - 0.6) to avoid character standing inside prop
                        pos.y -= 0.6
                        if state.posture == "standing":
                            pos.z = 0.0
                        yaw = 0.0
                        print(f"  ℹ️  Resolved actor '{state.actor_id}' to bound hero prop '{found_prop_slot}' ({found_prop_obj.name}) location with offset Y-0.6.")
            
            # 4. Fallback to origin if nothing resolved
            if pos is None:
                pos = Vector((0.0, 0.0, 0.0))
                yaw = 0.0
                print(f"  ⚠️  Could not resolve position for actor '{state.actor_id}', defaulting to origin.")
            
            resolved_actors.append(
                ResolvedBeatActor(
                    actor_id=state.actor_id,
                    posture=state.posture,
                    position=pos,
                    yaw_deg=float(yaw),
                    face=state.face,
                    beat_id=self.beat_id,
                    zone=state.zone
                )
            )
            
        # Post-process to avoid exact or near-identical overlaps
        pos_to_actors = {}
        for ra in resolved_actors:
            key = (round(ra.position.x, 1), round(ra.position.y, 1))
            pos_to_actors.setdefault(key, []).append(ra)
            
        for key, group in pos_to_actors.items():
            if len(group) > 1:
                # Sort group deterministically by actor_id so character side ordering never flips
                group.sort(key=lambda ra: ra.actor_id)
                print(f"  📍 Resolving exact collision for {len(group)} actors near position {key}")
                n = len(group)
                spacing = 1.0
                # Use fixed room X-axis lateral vector (rx=1.0, ry=0.0) so character side ordering never flips
                rx, ry = 1.0, 0.0
                for i, ra in enumerate(group):
                    offset_factor = (i - (n - 1) / 2) * spacing
                    ra.position.x += rx * offset_factor
                    ra.position.y += ry * offset_factor
                    print(f"    - Offset {ra.actor_id} by {offset_factor:.2f}m to {list(ra.position)}")

        # Sort resolved_actors deterministically by actor_id
        resolved_actors.sort(key=lambda ra: ra.actor_id)

        # Pairwise collision resolution to ensure all active actors maintain min 1.0m clearance
        for i in range(len(resolved_actors)):
            for j in range(i + 1, len(resolved_actors)):
                a = resolved_actors[i]
                b = resolved_actors[j]
                dx = b.position.x - a.position.x
                dy = b.position.y - a.position.y
                dist = math.hypot(dx, dy)
                if dist < 1.0:
                    needed = 1.0 - dist
                    if dist < 0.01:
                        yaw_rad = math.radians(a.yaw_deg)
                        rx, ry = math.cos(yaw_rad), -math.sin(yaw_rad)
                        a.position.x -= rx * 0.5
                        a.position.y -= ry * 0.5
                        b.position.x += rx * 0.5
                        b.position.y += ry * 0.5
                    else:
                        nx = dx / dist
                        ny = dy / dist
                        a.position.x -= nx * (needed / 2)
                        a.position.y -= ny * (needed / 2)
                        b.position.x += nx * (needed / 2)
                        b.position.y += ny * (needed / 2)
                    print(f"  📍 [proximity-resolution] Separated {a.actor_id} and {b.actor_id} to 1.0m clearance")
            
        return resolved_actors

    def _find_zone_object(self, set_root: bpy.types.Object, zone_name: str) -> Optional[bpy.types.Object]:
        """Finds the zone Empty object recursively in the set hierarchy."""
        if not set_root or not zone_name:
            return None

        # Normalize: strip trailing "_zone" suffix that LLMs often append
        normalized = zone_name
        if normalized.endswith("_zone"):
            normalized = normalized[:-5]

        # Search recursively for exact snap_name (try both original and normalized)
        for child in set_root.children_recursive:
            if getattr(child, 'type', None) == 'MESH' and "wall_" in child.name.lower():
                continue
            sn = child.get("snap_name")
            if sn == zone_name or sn == normalized:
                return child
            if child.name == zone_name or child.name == normalized:
                return child
            # Check aliases stamped from metadata JSON
            aliases_str = child.get("aliases")
            if aliases_str:
                aliases = [a.strip().lower().replace(" ", "_").strip("_") for a in str(aliases_str).split(",")]
                z_clean = zone_name.lower().replace(" ", "_").strip("_")
                n_clean = normalized.lower().replace(" ", "_").strip("_")
                if z_clean in aliases or n_clean in aliases:
                    return child
                # Substring matching for aliases to handle variations (e.g. street_bench_zone matching alias bench)
                for alias in aliases:
                    if len(alias) > 2:
                        if alias in z_clean or alias in n_clean or z_clean in alias or n_clean in alias:
                            return child

        # Search recursively for partial matches (both directions)
        for child in set_root.children_recursive:
            if getattr(child, 'type', None) == 'MESH' and "wall_" in child.name.lower():
                continue
            sn = child.get("snap_name")
            if sn and (zone_name in sn or sn in zone_name):
                return child
            if zone_name in child.name or child.name in zone_name:
                return child

        return None
