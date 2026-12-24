import os
import shutil
import subprocess
import tempfile
import json
import sys
import re
import importlib.util
from datetime import datetime, timezone

_GENERIC_GLTF_TEXTURE_RE = re.compile(
    r"^Image_\d+(?:\.\d+)?\.(?:png|jpe?g|webp|tga|bmp|exr|hdr)$",
    re.IGNORECASE,
)

try:
    from dotenv import load_dotenv
    # Load env vars from the workspace root (parent of blender/sets/generator/../../)
    workspace_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    load_dotenv(os.path.join(workspace_dir, ".env"))
except ImportError:
    workspace_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))

def get_blender_path():
    # 1. Check .env
    blender_path = os.getenv("BLENDER_PATH") or os.getenv("blender")
    if blender_path:
        return blender_path
    # 2. Check common paths / system path
    for p in ["/home/leon/blender-5.3.0-linux-x64/blender", "/home/leon/blender-5.2.0-linux-x64/blender", "blender"]:
        if shutil.which(p) or os.path.exists(p):
            return p
    return "blender"

def extract_physical_metadata(blend_file_path: str, blender_path: str) -> dict:
    """Runs extract_metadata.py in Blender on the given blend file and returns the parsed metadata dict."""
    generator_dir = os.path.dirname(os.path.abspath(__file__))
    extractor_script = os.path.join(generator_dir, "extract_metadata.py")
    
    if not os.path.exists(blend_file_path):
        raise FileNotFoundError(f"Blend file not found: {blend_file_path}")
        
    print(f"[Finalize] Running metadata extractor on {blend_file_path}...")
    result = subprocess.run(
        [blender_path, "-b", blend_file_path, "-P", extractor_script],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=True
    )
    
    # Extract the JSON block between METADATA_START and METADATA_END
    stdout = result.stdout
    if "METADATA_START" not in stdout or "METADATA_END" not in stdout:
        print(stdout)
        print(result.stderr)
        raise ValueError("Failed to find metadata markers in Blender output.")
        
    start_idx = stdout.find("METADATA_START") + len("METADATA_START")
    end_idx = stdout.find("METADATA_END")
    json_str = stdout[start_idx:end_idx].strip()
    
    return json.loads(json_str)

def _reconcile_wall_features(raw_wall_features: dict | None, spec_walls: dict | None) -> dict:
    """Ensures every cardinal wall has a faithful description grounded in SetSpec.walls when available."""
    defaults = {
        "north": "standard wall",
        "south": "standard wall",
        "east": "standard wall with door",
        "west": "standard wall",
    }
    raw = raw_wall_features if isinstance(raw_wall_features, dict) else {}
    spec = spec_walls if isinstance(spec_walls, dict) else {}
    merged = {}
    for cardinal in ("north", "south", "east", "west"):
        spec_val = str(spec.get(cardinal) or "").strip()
        cand_val = str(raw.get(cardinal) or "").strip()
        if not cand_val or cand_val.lower() in ("none", "standard wall"):
            merged[cardinal] = spec_val or cand_val or defaults[cardinal]
        else:
            merged[cardinal] = cand_val
    return merged


def generate_cinematic_metadata(
    scene_description: str,
    api_key: str,
    spec_walls: dict | None = None,
    *,
    provider: str = "gemini",
    model_name: str | None = None,
) -> dict:
    """Calls Gemini or Ollama to generate cinematic/creative metadata based on the scene description."""
    eff_provider = (provider or "gemini").strip().lower()
    if eff_provider == "gemini" and not api_key:
        print("[Warning] No API key provided for cinematic metadata generation. Using fallback values.")
        return get_fallback_cinematic_metadata(scene_description, spec_walls=spec_walls)

    walls_block = ""
    if isinstance(spec_walls, dict) and any(spec_walls.get(w) for w in ("north", "south", "east", "west")):
        walls_lines = "\n".join(
            f"  - {w.upper()}: {spec_walls.get(w) or 'solid wall'}"
            for w in ("north", "south", "east", "west")
        )
        walls_block = (
            "Authoritative Cardinal Wall Assignments (from SetSpec — NEVER copy fixtures from one cardinal wall onto another):\n"
            f"{walls_lines}\n\n"
        )
    prompt = (
        "You are a cinematic metadata assistant. Based on the following description of a 3D standing set, "
        "please generate a JSON object containing descriptive metadata for the scene.\n\n"
        "The JSON must have EXACTLY this structure:\n"
        "{\n"
        '  "lighting_style": "string describing the lighting style (e.g. \'interior warm\', \'dark sci-fi\')",\n'
        '  "lighting_preset": "canonical preset identifier (e.g. \'warm_indoors\', \'luxury_warm_night\', \'moody_desk_lamp\', \'domestic_warm\', \'neutral_daylight\', \'noir_diner\', \'hospital_clinical\', \'courtroom_institutional\', \'warehouse_industrial\', \'interrogation_box\', \'emergency_dispatch\', \'fbi_listening_post\', \'elevator_brass_dim\', \'intimate_dining_booth\')",\n'
        '  "summary": "a short 1-sentence summary of the set",\n'
        '  "description": "a detailed 2-3 sentence description of the set and its mood",\n'
        '  "keywords": ["list", "of", "relevant", "keywords", "for", "searching"],\n'
        '  "compatible_archetypes": ["list of compatible archetype classes, e.g. \'interior_standing_2p\', \'office_sitting\'"],\n'
        '  "wall_features": {\n'
        '    "north": "description of the north wall features or openings (e.g. \'brick wall with high windows\') or \'none\'",\n'
        '    "south": "description of the south wall features or openings or \'none\'",\n'
        '    "east": "description of the east wall features or openings or \'none\'",\n'
        '    "west": "description of the west wall features or openings or \'none\'"\n'
        "  }\n"
        "}\n\n"
        f"{walls_block}"
        f"Scene Description:\n{scene_description}"
    )

    metadata_schema = {
        "type": "OBJECT",
        "properties": {
            "lighting_style": {"type": "STRING"},
            "lighting_preset": {"type": "STRING"},
            "summary": {"type": "STRING"},
            "description": {"type": "STRING"},
            "keywords": {"type": "ARRAY", "items": {"type": "STRING"}},
            "compatible_archetypes": {"type": "ARRAY", "items": {"type": "STRING"}},
            "wall_features": {
                "type": "OBJECT",
                "properties": {
                    "north": {"type": "STRING"},
                    "south": {"type": "STRING"},
                    "east": {"type": "STRING"},
                    "west": {"type": "STRING"},
                },
                "required": ["north", "south", "east", "west"],
            },
        },
        "required": [
            "lighting_style",
            "lighting_preset",
            "summary",
            "description",
            "keywords",
            "compatible_archetypes",
            "wall_features",
        ],
    }

    if eff_provider in ("ollama", "ollama-cloud"):
        print("[Finalize] Calling Ollama to generate cinematic metadata...")
        try:
            from ollama_adapter import ollama_chat_structured, resolve_overlord_model_target

            meta_model = model_name or resolve_overlord_model_target("fast", provider=eff_provider)["model"]
            parsed, _usage = ollama_chat_structured(
                meta_model,
                "You are a cinematic metadata assistant.",
                prompt,
                metadata_schema,
                timeout_s=120.0,
            )
            parsed["wall_features"] = _reconcile_wall_features(parsed.get("wall_features"), spec_walls)
            return parsed
        except Exception as e:
            print(f"[Warning] Failed to generate cinematic metadata via Ollama: {e}. Using fallback values.")
            return get_fallback_cinematic_metadata(scene_description, spec_walls=spec_walls)

    try:
        from google import genai
        from google.genai import types
    except ImportError:
        print("[Warning] google-genai package not found. Using fallback values.")
        return get_fallback_cinematic_metadata(scene_description, spec_walls=spec_walls)

    print("[Finalize] Calling Gemini to generate cinematic metadata...")
    try:
        client = genai.Client(api_key=api_key, http_options={"timeout": 120_000})
        meta_model = model_name or os.environ.get(
            'GEMINI_FAST_MODEL',
            os.environ.get('GEMINI_MODEL', 'gemini-helium'),
        )
        meta_level = (
            types.ThinkingLevel.MINIMAL
            if 'flash-lite' in meta_model.lower()
            else types.ThinkingLevel.LOW
        )
        cfg_kwargs = {
            "response_mime_type": "application/json",
            "response_schema": metadata_schema,
            "thinking_config": types.ThinkingConfig(thinking_level=meta_level),
        }
        try:
            from llm_client import gemini_cache_off_http_options
            cache_http = gemini_cache_off_http_options(meta_model)
        except ImportError:
            env_mode = (os.environ.get("GEMINI_CACHE_CONTROL") or "").strip().lower()
            cache_http = (
                types.HttpOptions(extra_body={"cacheControl": {"mode": "OFF"}})
                if str(meta_model or "").strip().lower().startswith(("gemini-4", "gemini-helium")) and env_mode != "auto"
                else None
            )
        if cache_http is not None:
            cfg_kwargs["http_options"] = cache_http
        response = client.models.generate_content(
            model=meta_model,
            contents=prompt,
            config=types.GenerateContentConfig(**cfg_kwargs)
        )
        
        parsed = json.loads(response.text.strip())
        parsed["wall_features"] = _reconcile_wall_features(parsed.get("wall_features"), spec_walls)
        return parsed
    except Exception as e:
        print(f"[Warning] Failed to generate cinematic metadata via Gemini: {e}. Using fallback values.")
        return get_fallback_cinematic_metadata(scene_description, spec_walls=spec_walls)

def get_fallback_cinematic_metadata(scene_description: str = "", spec_walls: dict | None = None) -> dict:
    summary = "A procedurally generated 3D standing set."
    description = "A procedurally generated 3D standing set built using the Project Overlord scene generator pipeline."
    keywords = ["procedural", "standing_set", "3d", "interior"]
    
    if scene_description:
        desc_clean = scene_description.strip()
        if desc_clean:
            description = desc_clean
            # Extract first sentence for summary (or first 80 chars)
            sentences = [s.strip() for s in desc_clean.split(".") if s.strip()]
            if sentences:
                summary = sentences[0]
                if not summary.endswith("."):
                    summary += "."
            
            # Simple keywords extraction from prompt nouns/adjectives
            words = re.findall(r"\b[a-zA-Z]{4,15}\b", desc_clean.lower())
            stop_words = {
                "this", "that", "with", "from", "here", "there", "their", "under", "about",
                "these", "those", "built", "using", "project", "overlord", "scene", "generator",
                "pipeline", "standing", "includes", "many", "included", "above", "each", "move",
                "into", "different", "divide", "large", "available", "opportunities"
            }
            extra_keywords = [w for w in words if w not in stop_words]
            # De-duplicate preserving order
            seen = set(keywords)
            for k in extra_keywords:
                if k not in seen:
                    seen.add(k)
                    keywords.append(k)
            # Cap keywords
            keywords = keywords[:12]

    return {
        "lighting_style": "interior warm",
        "lighting_preset": "warm_indoors",
        "summary": summary,
        "description": description,
        "keywords": keywords,
        "compatible_archetypes": ["interior_standing_2p"],
        "wall_features": _reconcile_wall_features(None, spec_walls),
    }

def ensure_zone_empties_in_blend(blend_path: str, set_spec_path: str, blender_path: str):
    """Ensures every zone declared in set_spec.json exists as a PLAIN_AXES Empty in 06_Markers in the blend file."""
    if not os.path.exists(blend_path) or not os.path.exists(set_spec_path):
        return

    try:
        with open(set_spec_path, "r", encoding="utf-8") as f:
            spec_data = json.load(f)
        spec_zones = spec_data.get("zones", [])
        spec_hero_props = spec_data.get("hero_props", [])
        if not spec_zones and not spec_hero_props:
            return
    except Exception as e:
        print(f"[Finalize] Warning reading set_spec for zone injection: {e}")
        return

    session_dir = os.path.dirname(blend_path)
    injector_script = os.path.join(session_dir, "inject_missing_zones_temp.py")

    script_content = """import bpy
import json
import mathutils

set_spec_path = """ + json.dumps(set_spec_path) + """

try:
    with open(set_spec_path, 'r', encoding='utf-8') as f:
        spec_data = json.load(f)
    spec_zones = spec_data.get('zones', [])
    spec_hero_props = spec_data.get('hero_props', [])
except Exception as e:
    spec_zones = []
    spec_hero_props = []

if spec_zones or spec_hero_props:
    markers_coll = bpy.data.collections.get('06_Markers') or bpy.data.collections.get('Markers')
    if not markers_coll:
        markers_coll = bpy.data.collections.new('06_Markers')
        bpy.context.scene.collection.children.link(markers_coll)

    existing_markers = set()
    for obj in bpy.data.objects:
        if obj.type == 'EMPTY':
            sn = obj.get('snap_name') or obj.name
            existing_markers.add(str(sn).lower())
            existing_markers.add(obj.name.lower())

    facing_map = {'north': 0.0, 'east': 90.0, 'south': 180.0, 'west': 270.0}
    radius_map = {'seated': 0.6, 'standing': 0.5, 'lying': 0.8}
    tags_map = {
        'seated': '["single_seated", "two_shot_seated", "face_to_face_OTS_2P", "interior_standing"]',
        'seated_at_bar': '["single_seated", "two_shot_seated", "seated_at_bar", "face_to_face_OTS_2P", "interior_standing"]',
        'standing': '["single_standing", "interior_standing"]',
        'leaning': '["single_standing", "interior_standing"]',
        'lying': '["single_seated", "at_bedside", "single_lying", "lying_propped", "in_bed", "interior_standing"]'
    }

    dims = spec_data.get('dimensions_m', [6.0, 7.0, 3.0])
    half_w = max(0.5, (float(dims[0]) / 2.0) - 0.5) if len(dims) > 0 else 2.5
    half_l = max(0.5, (float(dims[1]) / 2.0) - 0.5) if len(dims) > 1 else 3.0

    added_count = 0
    zone_locs = {}
    zone_surface_objs = {}

    for sz in spec_zones:
        zid = sz.get('id') or sz.get('name')
        if not zid:
            continue
        
        posture = sz.get('posture', 'standing').lower()
        archetype_tags = tags_map.get(posture, '["single_standing", "interior_standing"]')

        if str(zid).lower() in existing_markers:
            # Update archetype_tags on existing empty and save location for hero props
            for obj in bpy.data.objects:
                sn = obj.get('snap_name') or obj.name
                if str(sn).lower() == str(zid).lower() or obj.name.lower() == str(zid).lower():
                    try:
                        curr_raw = obj.get('archetype_tags', '[]')
                        curr_tags = json.loads(curr_raw) if isinstance(curr_raw, str) else list(curr_raw)
                        new_tags = json.loads(archetype_tags) if isinstance(archetype_tags, str) else list(archetype_tags)
                        merged = list(dict.fromkeys(curr_tags + new_tags))
                        obj['archetype_tags'] = json.dumps(merged)
                    except Exception:
                        obj['archetype_tags'] = archetype_tags
                    if sz.get('role'):
                        obj['role'] = sz.get('role')
                    zone_locs[str(zid).lower()] = obj.matrix_world.translation.copy()
                    surf_name = obj.get('surface_object')
                    if surf_name:
                        surf_obj = bpy.data.objects.get(str(surf_name))
                        if surf_obj is not None:
                            zone_surface_objs[str(zid).lower()] = surf_obj
                    added_count += 1
            continue

        furniture_keyword = sz.get('furniture', '').lower()
        wall_dir = sz.get('wall', '').lower()
        facing_dir = sz.get('facing', 'north').lower()
        role = sz.get('role', '')

        # Find matching furniture object in scene
        target_obj = None
        if furniture_keyword:
            words = [w for w in furniture_keyword.replace('_', ' ').split() if len(w) > 2]
            best_score = 0
            for obj in bpy.data.objects:
                if obj.type in ('CAMERA', 'LIGHT') or (obj.users_collection and any(c.name == '06_Markers' for c in obj.users_collection)):
                    continue
                oname = obj.name.lower()
                score = sum(1 for w in words if w in oname)
                if score > best_score:
                    best_score = score
                    target_obj = obj

        # Determine location
        if target_obj:
            loc = target_obj.matrix_world.translation.copy()
            if posture in ('seated', 'seated_at_bar'):
                loc.z = 0.45 if 'bar' not in furniture_keyword else 0.75
            elif posture == 'lying':
                loc.z = 0.55
            elif posture == 'standing':
                loc.z = 0.0
        else:
            # Fallback to wall placement
            # Fallback to wall placement using room dimensions
            z_val = 0.45 if posture == 'seated' else (0.55 if posture == 'lying' else 0.0)
            if wall_dir == 'north': loc = mathutils.Vector((0.0, 3.5, z_val))
            elif wall_dir == 'south': loc = mathutils.Vector((0.0, -3.5, z_val))
            elif wall_dir == 'east': loc = mathutils.Vector((3.0, 0.0, z_val))
            elif wall_dir == 'west': loc = mathutils.Vector((-3.0, 0.0, z_val))
            if wall_dir == 'north': loc = mathutils.Vector((0.0, half_l, z_val))
            elif wall_dir == 'south': loc = mathutils.Vector((0.0, -half_l, z_val))
            elif wall_dir == 'east': loc = mathutils.Vector((half_w, 0.0, z_val))
            elif wall_dir == 'west': loc = mathutils.Vector((-half_w, 0.0, z_val))
            else: loc = mathutils.Vector((0.0, 0.0, z_val))

        zone_locs[str(zid).lower()] = loc

        facing_deg = facing_map.get(facing_dir, 0.0) if isinstance(facing_dir, str) else float(facing_dir)
        footprint_radius = radius_map.get(posture, 0.5)
        archetype_tags = tags_map.get(posture, '["single_standing", "interior_standing"]')

        e = bpy.data.objects.new(zid, None)
        e.empty_display_type = 'PLAIN_AXES'
        e.location = loc
        e['snap_name'] = zid
        e['is_action_zone'] = True
        e['footprint_radius'] = footprint_radius
        e['facing_deg'] = facing_deg
        e['archetype_tags'] = archetype_tags
        if role:
            e['role'] = role

        e.id_properties_ui('footprint_radius').update(min=-1e39, max=1e39, step=1)
        e.id_properties_ui('facing_deg').update(min=0, max=360, step=1)

        markers_coll.objects.link(e)
        added_count += 1
        print(f"[Finalize Injector] Added missing zone Empty '{zid}' at {list(loc)}")

    # Inject missing Hero Props
    for hp in spec_hero_props:
        if not isinstance(hp, dict):
            continue
        hpid = hp.get('id')
        if not hpid:
            continue
        placement = hp.get('placement', {})
        ptype = placement.get('type', 'surface').lower()
        if ptype == 'held':
            continue

        snap_name = str(hpid).lower()
        if snap_name in existing_markers:
            continue

        pzone = str(placement.get('zone', '')).lower()
        base_loc = zone_locs.get(pzone, mathutils.Vector((0.0, 0.0, 0.0)))
        loc = base_loc.copy()
        if ptype == 'floor':
            loc.z = 0.0
        elif ptype == 'surface':
            surf_obj = zone_surface_objs.get(pzone)
            if surf_obj is not None:
                try:
                    import scene_lib
                    s_xy = scene_lib.get_object_xy_bounds(surf_obj)
                    if s_xy is not None:
                        loc.x = (s_xy[0] + s_xy[1]) * 0.5
                        loc.y = (s_xy[2] + s_xy[3]) * 0.5
                    surf_top = surf_obj.get('surface_top_z')
                    top_z = float(surf_top) if isinstance(surf_top, (int, float)) else scene_lib.get_object_top_z(surf_obj)
                    loc.z = top_z + 0.002
                except Exception:
                    loc.z = loc.z + 0.01 if loc.z > 0 else 0.46
            else:
                loc.z = loc.z + 0.01 if loc.z > 0 else 0.46
        elif ptype == 'wall':
            loc.z = 1.5

        e = bpy.data.objects.new(str(hpid), None)
        e.empty_display_type = 'PLAIN_AXES'
        e.location = loc
        e['snap_name'] = snap_name
        e['is_hero_prop'] = True
        e['facing_deg'] = 0.0
        e.id_properties_ui('facing_deg').update(min=0, max=360, step=1)

        markers_coll.objects.link(e)
        added_count += 1
        print(f"[Finalize Injector] Added missing hero prop Empty '{hpid}' at {list(loc)}")

    if added_count > 0:
        bpy.ops.wm.save_mainfile()
        print(f"[Finalize Injector] Successfully injected {added_count} missing Empties into blend file.")
"""

    try:
        with open(injector_script, "w", encoding="utf-8") as f:
            f.write(script_content)

        print(f"[Finalize] Checking and injecting missing zone/hero prop empties into {blend_path}...")
        subprocess.run(
            [blender_path, "-b", blend_path, "-P", injector_script],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=30,
            check=True
        )
    except Exception as e:
        print(f"[Finalize] Warning running zone/hero prop injector: {e}")
    finally:
        if os.path.exists(injector_script):
            try:
                os.remove(injector_script)
            except Exception:
                pass

def generate_coverage_cameras_in_blend(blend_path: str, blender_path: str, set_spec_path: str = None):
    """Automatically generates cinematic coverage camera kits per declared action zone."""
    generator_dir = os.path.dirname(os.path.abspath(__file__))
    rigs_script = os.path.join(generator_dir, "camera_rigs.py")
    if not os.path.exists(rigs_script) or not os.path.exists(blend_path):
        return

    print(f"[Finalize] Generating action-zone coverage camera kits in {blend_path}...")
    try:
        env = os.environ.copy()
        if set_spec_path and os.path.exists(set_spec_path):
            env["OVERLORD_SET_SPEC_PATH"] = set_spec_path
        subprocess.run(
            [blender_path, "-b", blend_path, "-P", rigs_script],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=45,
            check=True,
            env=env,
        )
        print("[Finalize] Action zone camera kits successfully generated and saved.")
    except Exception as e:
        print(f"[Finalize] Warning generating camera kits: {e}")

def relink_and_pack_textures_in_blend(blend_path: str, blender_path: str):
    """Relinks external image textures to relative //textures/<filename> and packs them into the blend file.
    
    Prevents missing texture pink walls/floors when opening the blend file from different directories.
    """
    generator_dir = os.path.dirname(os.path.abspath(__file__))
    packer_script = os.path.join(generator_dir, "_pack_textures_tmp.py")

    script_content = """import bpy
import os

blend_dir = os.path.dirname(bpy.data.filepath)
textures_dir = os.path.join(blend_dir, "textures")

modified = False
for img in bpy.data.images:
    if not img.filepath:
        continue
    fname = os.path.basename(img.filepath)
    target_path = os.path.join(textures_dir, fname)
    if os.path.exists(target_path):
        img.filepath = f"//textures/{fname}"
        try:
            img.reload()
            if not img.packed_file:
                img.pack()
            modified = True
            print(f"[TexturePacker] Relinked and packed {img.name} -> //textures/{fname}")
        except Exception as e:
            print(f"[TexturePacker] Error packing {img.name}: {e}")

try:
    bpy.ops.file.pack_all()
    modified = True
except Exception:
    pass

if modified:
    bpy.ops.wm.save_mainfile()
    print("[TexturePacker] Successfully saved packed textures into blend file.")
"""
    try:
        with open(packer_script, "w", encoding="utf-8") as f:
            f.write(script_content)

        subprocess.run(
            [blender_path, "-b", blend_path, "-P", packer_script],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=30,
            check=True
        )
    except Exception as e:
        print(f"[Finalize] Warning running texture relinker and packer: {e}")
    finally:
        if os.path.exists(packer_script):
            try:
                os.remove(packer_script)
            except Exception:
                pass


def configure_cycles_in_blend(blend_path: str, blender_path: str):
    """Configures the default rendering engine to CYCLES (GPU) with OptiX / CUDA denoising in the blend file."""
    generator_dir = os.path.dirname(os.path.abspath(__file__))
    cycles_script = os.path.join(generator_dir, "_configure_cycles_tmp.py")

    script_content = """import bpy
scene = bpy.context.scene
scene.render.engine = 'CYCLES'
scene.cycles.device = 'GPU'
scene.cycles.samples = 128
scene.cycles.preview_samples = 32
scene.cycles.use_denoising = True
try:
    scene.cycles.denoiser = 'OPTIX'
except Exception:
    pass

bpy.ops.wm.save_mainfile()
print("[ConfigureCycles] Successfully set default render engine to CYCLES (GPU).")
"""
    try:
        with open(cycles_script, "w", encoding="utf-8") as f:
            f.write(script_content)

        print(f"[Finalize] Configuring CYCLES (GPU) default render engine in {blend_path}...")
        subprocess.run(
            [blender_path, "-b", blend_path, "-P", cycles_script],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=30,
            check=True
        )
    except Exception as e:
        print(f"[Finalize] Warning configuring Cycles in blend file: {e}")
    finally:
        if os.path.exists(cycles_script):
            try:
                os.remove(cycles_script)
            except Exception:
                pass


def _composite_coverage_contact_sheet(panel_dir: str, output_png_path: str) -> str | None:
    """Composites up to 6 rendered 640x360 camera panels into a labeled 3x2 1920x720 contact sheet."""
    panels_json = os.path.join(panel_dir, "panels.json")
    if not os.path.isfile(panels_json):
        return None
    try:
        from PIL import Image, ImageDraw, ImageFont

        with open(panels_json, "r", encoding="utf-8") as f:
            panels = json.load(f)
        if not panels:
            return None

        cell_w, cell_h = 640, 360
        cols, rows = 3, 2
        sheet = Image.new("RGB", (cell_w * cols, cell_h * rows), color=(18, 20, 22))
        draw = ImageDraw.Draw(sheet)
        font = ImageFont.load_default()

        for idx, meta in enumerate(panels[: cols * rows]):
            p_path = meta.get("path", "")
            if not p_path or not os.path.isfile(p_path):
                continue
            col_i = idx % cols
            row_i = idx // cols
            x0, y0 = col_i * cell_w, row_i * cell_h
            with Image.open(p_path) as im:
                tile = im.convert("RGB").resize((cell_w, cell_h))
                sheet.paste(tile, (x0, y0))
            label = f"{meta.get('camera', 'CAM')} ({meta.get('lens_mm', 35)}mm)"
            draw.rectangle([x0, y0 + cell_h - 24, x0 + cell_w, y0 + cell_h], fill=(10, 12, 14))
            draw.text((x0 + 8, y0 + cell_h - 18), label, fill=(235, 240, 245), font=font)

        os.makedirs(os.path.dirname(os.path.abspath(output_png_path)), exist_ok=True)
        sheet.save(output_png_path, "PNG")
        print(f"[Finalize] Wrote 6-panel coverage contact sheet to {output_png_path}")
        return output_png_path
    except Exception as e:
        print(f"[Finalize] Warning compositing coverage contact sheet: {e}")
        return None


def finalize_blend_in_single_pass(
    blend_path: str,
    set_spec_path: str,
    blender_path: str,
    render_coverage_sheet: bool = False,
    coverage_sheet_out: str | None = None,
    render_engine: str = "EEVEE",
) -> dict:
    """Executes texture relink/pack, zone/hero-prop Empty injection, camera-ray backface passthrough,
    coverage camera kit generation, renderer config (EEVEE default or Cycles opt-in), single atomic save,
    optional 6-panel contact sheet rendering, and physical metadata extraction in ONE headless Blender subprocess.
    """
    if not os.path.exists(blend_path):
        raise FileNotFoundError(f"Blend file not found: {blend_path}")

    generator_dir = os.path.dirname(os.path.abspath(__file__))
    worker_script = os.path.join(generator_dir, "_finalize_single_pass_worker.py")

    spec_arg = os.path.abspath(set_spec_path) if (set_spec_path and os.path.exists(set_spec_path)) else ""
    env = os.environ.copy()
    if spec_arg:
        env["OVERLORD_SET_SPEC_PATH"] = spec_arg

    temp_panel_ctx = tempfile.TemporaryDirectory() if render_coverage_sheet else None
    panel_dir_arg = temp_panel_ctx.name if temp_panel_ctx is not None else ""
    engine_arg = (render_engine or "EEVEE").strip().upper()

    try:
        cmd = [
            blender_path,
            "-b",
            blend_path,
            "--python-exit-code",
            "1",
            "-P",
            worker_script,
            "--",
            spec_arg,
            panel_dir_arg,
            engine_arg,
        ]

        timeout_sec = 240 if render_coverage_sheet else 120
        print(f"[Finalize] Running single-pass Blender finalizer on {blend_path}...")
        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout_sec,
            check=True,
            env=env,
        )

        stdout = result.stdout
        if "METADATA_START" not in stdout or "METADATA_END" not in stdout:
            print(stdout)
            print(result.stderr)
            raise ValueError("Failed to find metadata markers in single-pass Blender output.")

        start_idx = stdout.find("METADATA_START") + len("METADATA_START")
        end_idx = stdout.find("METADATA_END")
        physical_meta = json.loads(stdout[start_idx:end_idx].strip())

        if render_coverage_sheet and panel_dir_arg and coverage_sheet_out:
            _composite_coverage_contact_sheet(panel_dir_arg, coverage_sheet_out)

        return physical_meta
    finally:
        if temp_panel_ctx is not None:
            temp_panel_ctx.cleanup()


def _clean_action_zones(physical_meta: dict) -> list[dict]:
    """Normalize extracted action zones to the canonical catalog schema."""
    cleaned: list[dict] = []
    for zone in physical_meta.get("action_zones", []):
        z_item = {
            "name": zone["name"],
            "blender_name": zone["blender_name"],
            "aliases": zone["aliases"],
            "archetype_tags": zone["archetype_tags"],
            "facing_deg": zone.get("facing_deg", 0.0),
            "location": zone.get("location", [0.0, 0.0, 0.0]),
        }
        for opt_key in ("chair_object", "surface_object", "seat_pan_z"):
            if opt_key in zone:
                z_item[opt_key] = zone[opt_key]
        cleaned.append(z_item)
    return cleaned


def _clean_hero_props(physical_meta: dict) -> list[dict]:
    """Normalize extracted hero props to the canonical catalog schema."""
    cleaned: list[dict] = []
    for hp in physical_meta.get("hero_props", []):
        hp_item = {
            "name": hp["name"],
            "blender_name": hp["blender_name"],
            "aliases": hp["aliases"],
            "facing_deg": hp.get("facing_deg", 0.0),
            "location": hp.get("location", [0.0, 0.0, 0.0]),
        }
        for opt_key in ("prop_id", "is_movable_prop"):
            if opt_key in hp:
                hp_item[opt_key] = hp[opt_key]
        cleaned.append(hp_item)
    return cleaned


def _load_catalog_module():
    """Load blender/generate_set_catalog.py cleanly without polluting sys.path."""
    cat_script = os.path.join(workspace_dir, "blender", "generate_set_catalog.py")
    if not os.path.exists(cat_script):
        return None
    spec = importlib.util.spec_from_file_location("generate_set_catalog", cat_script)
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _refresh_standing_sets_catalog(output_dir: str) -> bool:
    """Atomically regenerate blender/standing_sets_catalog.json when finalizing into canonical blender/sets/."""
    canonical_sets_dir = os.path.abspath(os.path.join(workspace_dir, "blender", "sets"))
    if os.path.abspath(output_dir) != canonical_sets_dir:
        return False
    try:
        mod = _load_catalog_module()
        if mod is None:
            return False
        source_path = getattr(mod, "_DEFAULT_SOURCE", os.path.join(workspace_dir, "blender", "standing_sets"))
        catalog_path = getattr(mod, "_DEFAULT_OUT", os.path.join(workspace_dir, "blender", "standing_sets_catalog.json"))
        catalog = mod.generate_catalog(source_path, emit_json_descriptors=False)
        tmp_path = f"{catalog_path}.tmp.{os.getpid()}"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(catalog, f, indent=2)
            f.write("\n")
        os.replace(tmp_path, catalog_path)
        print(f"[Finalize] Refreshed {catalog_path} ({catalog.get('set_count', 0)} sets)")
        return True
    except Exception as e:
        print(f"[Finalize] Warning refreshing standing_sets_catalog.json: {e}")
        return False


def _atomic_write_json(target_path: str, payload: dict) -> None:
    tmp_path = f"{target_path}.tmp.{os.getpid()}"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
        f.write("\n")
    os.replace(tmp_path, target_path)


def finalize_set(
    set_id: str,
    session_dir: str,
    scene_description: str,
    api_key: str = None,
    target_archetypes: list[str] = None,
    render_coverage_sheet: bool = False,
    output_dir: str | None = None,
    *,
    provider: str = "gemini",
    model_name: str | None = None,
    local_ollama_models: list[str] | None = None,
    render_engine: str = "EEVEE",
    skip_llm_metadata: bool = False,
) -> str:
    """Copies the session's blend file to the final destination and creates the companion JSON metadata file.

    Args:
        set_id: The unique string identifier for the set (e.g. 'ballroom', 'cyberpunk_bar').
        session_dir: The directory containing the temporary session files.
        scene_description: Text description of what the scene contains.
        api_key: Gemini API key.
        target_archetypes: List of target archetype IDs to enforce.
        render_coverage_sheet: When True, renders a 6-panel 3x2 coverage contact sheet into session_dir.
        output_dir: Optional directory to export <set_id>.blend/.json into (defaults to blender/sets/).

    Returns:
        The path to the generated JSON metadata file.
    """
    blender_path = get_blender_path()
    session_blend = os.path.join(session_dir, "session_scene.blend")
    
    if not os.path.exists(session_blend):
        raise FileNotFoundError(f"No session blend file found at {session_blend}. Build the scene first.")

    # Define output paths
    output_dir = os.path.abspath(output_dir) if output_dir else os.path.abspath(os.path.join(workspace_dir, "blender", "sets"))
    os.makedirs(output_dir, exist_ok=True)
    
    final_blend_path = os.path.join(output_dir, f"{set_id}.blend")
    final_json_path = os.path.join(output_dir, f"{set_id}.json")

    print(f"[Finalize] Copying blend file to {final_blend_path}...")
    shutil.copy2(session_blend, final_blend_path)

    # Copy texture assets from session/textures to output_dir/textures
    session_textures = os.path.join(session_dir, "textures")
    if os.path.isdir(session_textures):
        final_textures_dir = os.path.join(output_dir, "textures")
        os.makedirs(final_textures_dir, exist_ok=True)
        print(f"[Finalize] Copying session textures to final textures directory: {final_textures_dir}")
        for item in os.listdir(session_textures):
            if _GENERIC_GLTF_TEXTURE_RE.match(item):
                continue
            src_item = os.path.join(session_textures, item)
            dst_item = os.path.join(final_textures_dir, item)
            if os.path.isdir(src_item):
                if os.path.exists(dst_item):
                    shutil.rmtree(dst_item)
                shutil.copytree(src_item, dst_item)
            else:
                shutil.copy2(src_item, dst_item)

    # Free local Ollama & ComfyUI VRAM before Phase 5 Cycles OptiX finalization renders
    try:
        from ollama_adapter import prepare_gpu_for_blender

        prepare_gpu_for_blender(local_ollama_models)
    except Exception:
        pass

    # Run all Blender finalization stages and physical metadata extraction in ONE headless pass
    set_spec_path = os.path.join(session_dir, "set_spec.json")
    coverage_sheet_path = os.path.join(session_dir, "coverage_contact_sheet.png") if render_coverage_sheet else None
    physical_meta = finalize_blend_in_single_pass(
        final_blend_path,
        set_spec_path,
        blender_path,
        render_coverage_sheet=render_coverage_sheet,
        coverage_sheet_out=coverage_sheet_path,
        render_engine=render_engine,
    )

    # Generate creative cinematic metadata using LLM (grounded on SetSpec.walls if available)
    spec_walls = None
    if os.path.exists(set_spec_path):
        try:
            with open(set_spec_path, "r", encoding="utf-8") as f:
                spec_walls = json.load(f).get("walls")
        except Exception:
            spec_walls = None
    if skip_llm_metadata:
        cinematic_meta = get_fallback_cinematic_metadata(scene_description, spec_walls=spec_walls)
    else:
        if (provider or "").strip().lower() == "ollama":
            try:
                from ollama_adapter import prepare_gpu_for_ollama

                prepare_gpu_for_ollama(model_name or "", local_ollama_models)
            except Exception:
                pass
        cinematic_meta = generate_cinematic_metadata(
            scene_description,
            api_key,
            spec_walls=spec_walls,
            provider=provider,
            model_name=model_name,
        )

    # Calculate relative path to the blend file from the workspace root for the JSON
    rel_blend_path = os.path.relpath(final_blend_path, workspace_dir)

    # Clean up and combine action zones to match the exact schema (preserving ergonomic chair/seat metadata)
    cleaned_action_zones = _clean_action_zones(physical_meta)

    # Clean up hero props to match schema
    cleaned_hero_props = _clean_hero_props(physical_meta)

    # Check for set_spec.json in session_dir to reconcile zones, hero props, and posture tags
    spec_lighting_preset: str | None = None
    set_spec_path = os.path.join(session_dir, "set_spec.json")
    if os.path.exists(set_spec_path):
        try:
            with open(set_spec_path, "r", encoding="utf-8") as f:
                spec_data = json.load(f)
            raw_lp = spec_data.get("lighting_preset")
            if isinstance(raw_lp, str) and raw_lp.strip():
                spec_lighting_preset = raw_lp.strip()
            spec_zones = spec_data.get("zones", [])
            POSTURE_TAGS = {
                "seated": ["single_seated", "two_shot_seated", "face_to_face_OTS_2P", "interior_standing"],
                "seated_at_bar": ["single_seated", "two_shot_seated", "seated_at_bar", "face_to_face_OTS_2P", "interior_standing"],
                "lying": ["single_seated", "at_bedside", "single_lying", "lying_propped", "in_bed", "interior_standing"],
                "standing": ["single_standing", "interior_standing"],
                "leaning": ["single_standing", "interior_standing"],
            }
            for sz in spec_zones:
                zid = sz.get("id") or sz.get("name")
                if not zid:
                    continue
                posture = sz.get("posture", "standing")
                target_tags = POSTURE_TAGS.get(posture, ["single_standing", "interior_standing"])

                # Find or map matching action zone
                matched = None
                for az in cleaned_action_zones:
                    name_l = az["name"].lower()
                    b_l = az["blender_name"].lower()
                    a_l = [a.lower() for a in az["aliases"]]
                    if zid.lower() in name_l or zid.lower() in b_l or zid.lower() in a_l:
                        matched = az
                        break
                
                if matched:
                    if zid not in matched["aliases"]:
                        matched["aliases"].append(zid)
                    existing = set(matched["archetype_tags"])
                    for t in target_tags:
                        if t not in existing:
                            matched["archetype_tags"].append(t)
                else:
                    # Synthesize zone entry for declared SetSpec zone
                    cleaned_action_zones.append({
                        "name": f"{zid}_zone" if not zid.endswith("_zone") else zid,
                        "blender_name": zid,
                        "aliases": [zid],
                        "archetype_tags": target_tags
                    })

            # Reconcile set_spec hero props
            spec_hero_props = spec_data.get("hero_props", [])
            for hp in spec_hero_props:
                if not isinstance(hp, dict):
                    continue
                hpid = hp.get("id")
                placement = hp.get("placement", {})
                if not hpid or placement.get("type", "").lower() == "held":
                    continue
                
                hpid_l = str(hpid).lower()
                matched_hp = None
                for chp in cleaned_hero_props:
                    if hpid_l == chp["name"].lower() or hpid_l == chp["blender_name"].lower() or hpid_l in [a.lower() for a in chp["aliases"]]:
                        matched_hp = chp
                        break
                
                if not matched_hp:
                    cleaned_hero_props.append({
                        "name": hpid_l,
                        "blender_name": str(hpid),
                        "aliases": [hpid_l],
                        "facing_deg": 0.0,
                        "location": [0.0, 0.0, 0.0]
                    })
        except Exception as e:
            print(f"[Finalize] Warning reconciling set_spec zones/hero_props: {e}")

    # Enforce target archetypes directly if provided
    compat_archs = target_archetypes if target_archetypes is not None else cinematic_meta.get("compatible_archetypes", ["interior_standing_2p"])

    # Combine everything into the final JSON schema
    final_metadata = {
        "set_id": set_id,
        "blend_path": rel_blend_path,
        "collection_name": "Collection",  # Standard default collection
        "dimensions_m": physical_meta["dimensions_m"],
        "lighting_style": cinematic_meta.get("lighting_style", "interior warm"),
        "lighting_preset": spec_lighting_preset or cinematic_meta.get("lighting_preset", "warm_indoors"),
        "summary": cinematic_meta.get("summary", ""),
        "description": cinematic_meta.get("description", ""),
        "keywords": cinematic_meta.get("keywords", []),
        "compatible_archetypes": compat_archs,
        "action_zones": cleaned_action_zones,
        "hero_props": cleaned_hero_props,
        **({"dynamic_props": physical_meta["dynamic_props"]} if physical_meta.get("dynamic_props") else {}),
        "wall_features": cinematic_meta.get("wall_features", {
            "north": "none",
            "south": "none",
            "east": "none",
            "west": "none"
        }),
        "cameras": physical_meta.get("camera_descriptors", physical_meta.get("cameras", [])),
        "camera_backdrops": physical_meta.get("camera_backdrops", {})
    }

    # Time-of-day lighting states (Lighting_State_<id> collections) so the director can switch per shot
    if os.path.exists(set_spec_path):
        try:
            with open(set_spec_path, "r", encoding="utf-8") as f:
                spec_extra = json.load(f)
            spec_lighting_states = spec_extra.get("lighting_states")
            if spec_lighting_states:
                final_metadata["lighting_states"] = spec_lighting_states
            if spec_extra.get("explicit_dimensions") or spec_extra.get("dimensions_m"):
                final_metadata["explicit_dimensions"] = True
            if spec_extra.get("layout_blueprint"):
                final_metadata["layout_blueprint"] = spec_extra["layout_blueprint"]
        except (OSError, json.JSONDecodeError) as e:
            print(f"[Finalize] Warning reading lighting_states from {set_spec_path}: {e}")

    # Synchronize cameras and camera_backdrops to session set_spec.json if present
    if os.path.exists(set_spec_path):
        try:
            with open(set_spec_path, "r", encoding="utf-8") as f:
                spec_json = json.load(f)
            spec_json["cameras"] = physical_meta.get("camera_descriptors", physical_meta.get("cameras", []))
            spec_json["camera_backdrops"] = physical_meta.get("camera_backdrops", {})
            with open(set_spec_path, "w", encoding="utf-8") as f:
                json.dump(spec_json, f, indent=2)
            print(f"[Finalize] Synchronized coverage cameras and raycast backdrop metadata to {set_spec_path}.")
        except Exception as e:
            print(f"[Finalize] Warning synchronizing set_spec.json: {e}")

    # Write companion JSON
    print(f"[Finalize] Writing companion JSON metadata to {final_json_path}...")
    _atomic_write_json(final_json_path, final_metadata)
    _refresh_standing_sets_catalog(output_dir)

    print(f"[Finalize] Set '{set_id}' successfully finalized and exported!")
    return final_json_path


def refinalize_existing_set(
    set_id: str,
    *,
    sets_dir: str | None = None,
    backup_dir: str | None = None,
    dry_run: bool = False,
    render_coverage_sheet: bool = False,
) -> dict:
    """Upgrade an existing .blend + .json set in-place with $0 LLM cost via single-pass finalization.

    Preserves existing cinematic metadata (summary, description, keywords, wall_features,
    lighting_style, lighting_preset, compatible_archetypes) while injecting breakaway walls,
    updated camera_rigs, Cycles GPU defaults, raycast camera_backdrops, and zone coordinates.
    """
    eff_sets_dir = os.path.abspath(sets_dir) if sets_dir else os.path.abspath(os.path.join(workspace_dir, "blender", "sets"))
    blend_path = os.path.join(eff_sets_dir, f"{set_id}.blend")
    json_path = os.path.join(eff_sets_dir, f"{set_id}.json")
    if not os.path.exists(blend_path):
        raise FileNotFoundError(f"Standing set blend file not found: {blend_path}")

    existing_meta: dict = {}
    if os.path.exists(json_path):
        with open(json_path, "r", encoding="utf-8") as f:
            existing_meta = json.load(f)

    cat_mod = _load_catalog_module()
    if cat_mod is not None:
        current_tier = cat_mod.classify_set_readiness(
            {"set_id": set_id, "blend_path": blend_path, **existing_meta},
            workspace_dir=workspace_dir,
        )["readiness_tier"]
    else:
        current_tier = "modern" if existing_meta.get("camera_backdrops") else "early_overlord"

    spec_candidate = os.path.join(os.path.dirname(os.path.abspath(__file__)), "specs", f"{set_id}_spec.json")
    spec_path_used = spec_candidate if os.path.exists(spec_candidate) else ""

    eff_backup_dir = (
        os.path.abspath(backup_dir)
        if backup_dir
        else os.path.abspath(os.path.join(workspace_dir, "blender", "backup", "sets"))
    )
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_blend = os.path.join(eff_backup_dir, f"{set_id}_{stamp}.blend")
    backup_json = os.path.join(eff_backup_dir, f"{set_id}_{stamp}.json")

    actions = [
        "breakaway_walls",
        "camera_rigs",
        "cycles_optix",
        "camera_backdrops",
        "zone_coords",
    ]
    if dry_run:
        return {
            "set_id": set_id,
            "dry_run": True,
            "blend_path": blend_path,
            "json_path": json_path,
            "current_tier": current_tier,
            "spec_path_used": spec_path_used or None,
            "would_backup_to": {"blend": backup_blend, "json": backup_json if os.path.exists(json_path) else None},
            "actions": actions,
        }

    os.makedirs(eff_backup_dir, exist_ok=True)
    shutil.copy2(blend_path, backup_blend)
    if os.path.exists(json_path):
        shutil.copy2(json_path, backup_json)

    blender_path = get_blender_path()
    coverage_sheet_out = os.path.join(eff_sets_dir, f"{set_id}_coverage_sheet.png") if render_coverage_sheet else None
    physical_meta = finalize_blend_in_single_pass(
        blend_path,
        spec_path_used,
        blender_path,
        render_coverage_sheet=render_coverage_sheet,
        coverage_sheet_out=coverage_sheet_out,
    )

    cleaned_zones = _clean_action_zones(physical_meta)
    cleaned_props = _clean_hero_props(physical_meta)
    has_chair_binding = any("chair_object" in z or "seat_pan_z" in z for z in cleaned_zones)
    has_dynamic_props = bool(physical_meta.get("dynamic_props"))

    try:
        rel_blend_path = os.path.relpath(blend_path, workspace_dir)
    except ValueError:
        rel_blend_path = blend_path

    updated_meta = {
        "set_id": set_id,
        "blend_path": rel_blend_path,
        "collection_name": existing_meta.get("collection_name", "Collection"),
        "dimensions_m": physical_meta.get("dimensions_m", existing_meta.get("dimensions_m", [8.0, 8.0, 3.0])),
        "lighting_style": existing_meta.get("lighting_style", "interior warm"),
        "lighting_preset": existing_meta.get("lighting_preset", "warm_indoors"),
        "summary": existing_meta.get("summary", ""),
        "description": existing_meta.get("description", ""),
        "keywords": existing_meta.get("keywords", [set_id]),
        "compatible_archetypes": existing_meta.get("compatible_archetypes", ["interior_standing_2p"]),
        "action_zones": cleaned_zones,
        "hero_props": cleaned_props,
        **({"dynamic_props": physical_meta["dynamic_props"]} if physical_meta.get("dynamic_props") else {}),
        "wall_features": existing_meta.get(
            "wall_features",
            {"north": "solid wall", "south": "solid wall", "east": "solid wall", "west": "solid wall"},
        ),
        "cameras": physical_meta.get("camera_descriptors", physical_meta.get("cameras", [])),
        "camera_backdrops": physical_meta.get("camera_backdrops", {}),
    }
    for opt_key in ("environment_type", "supersedes", "lighting_states", "explicit_dimensions", "layout_blueprint"):
        if opt_key in existing_meta:
            updated_meta[opt_key] = existing_meta[opt_key]

    if not has_dynamic_props and not has_chair_binding and current_tier != "modern":
        updated_meta["refinalized_from_legacy"] = True

    _atomic_write_json(json_path, updated_meta)
    _refresh_standing_sets_catalog(eff_sets_dir)

    return {
        "set_id": set_id,
        "dry_run": False,
        "blend_path": blend_path,
        "json_path": json_path,
        "previous_tier": current_tier,
        "backup": {"blend": backup_blend, "json": backup_json if os.path.exists(backup_json) else None},
        "cameras_count": len(updated_meta["cameras"]),
        "camera_backdrops_count": len(updated_meta["camera_backdrops"]),
        "refinalized_from_legacy": bool(updated_meta.get("refinalized_from_legacy", False)),
    }


if __name__ == "__main__":
    import argparse

    if "--re-finalize" in sys.argv[1:]:
        parser = argparse.ArgumentParser(description="Re-finalize an existing Blender set ($0 LLM cost)")
        parser.add_argument("--re-finalize", required=True, dest="set_id", help="Standing set ID to re-finalize")
        parser.add_argument("--dry-run", action="store_true", help="Print plan without modifying files")
        parser.add_argument("--sets-dir", default=None, help="Directory containing <set_id>.blend/.json")
        parser.add_argument("--backup-dir", default=None, help="Directory for pre-modification backups")
        parser.add_argument("--render-coverage-sheet", action="store_true", help="Render 6-panel coverage sheet")
        parsed = parser.parse_args()
        res = refinalize_existing_set(
            parsed.set_id,
            sets_dir=parsed.sets_dir,
            backup_dir=parsed.backup_dir,
            dry_run=parsed.dry_run,
            render_coverage_sheet=parsed.render_coverage_sheet,
        )
        print(json.dumps(res, indent=2))
        sys.exit(0)

    raw_args = [a for a in sys.argv[1:] if a != "--render-coverage-sheet"]
    want_sheet = "--render-coverage-sheet" in sys.argv[1:]
    if len(raw_args) < 3:
        print("Usage: python finalize.py <set_id> <session_dir> <scene_description> [<comma_separated_archetypes>] [--render-coverage-sheet]")
        print("   or: python finalize.py --re-finalize <set_id> [--dry-run] [--sets-dir DIR] [--backup-dir DIR]")
        sys.exit(1)

    sid = raw_args[0]
    sdir = raw_args[1]
    desc = raw_args[2]

    archs = None
    if len(raw_args) >= 4:
        archs = [a.strip() for a in raw_args[3].split(",") if a.strip()]

    # Try to load API key
    key = os.getenv("GEMINI_API_KEY")
    try:
        json_path = finalize_set(sid, sdir, desc, key, target_archetypes=archs, render_coverage_sheet=want_sheet)
        print(f"Success: {json_path}")
    except Exception as ex:
        print(f"Error finalising: {ex}")
        sys.exit(1)
