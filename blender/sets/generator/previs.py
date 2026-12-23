"""previs.py — Generate cinematic 3D set reference images using Gemini 4 (`GEMINI_THINKING_MODEL`) & Nano Banana (`gemini-nano-banana-3`).

Translates structured SetSpec JSON (or cinematic trope requests) into optimized, actor-free
wide establishing master prompts, then generates high-fidelity reference images to guide
downstream 3D set modeling in Project Overlord.
"""

import os
import sys
import json
import argparse
from pathlib import Path
from dotenv import load_dotenv
from google import genai
from google.genai import types

# Generator directory in path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from location_layouts import resolve_location_layout, format_layout_instructions_for_prompt

# Load environment variables
workspace_root = Path(__file__).resolve().parents[3]
env_path = workspace_root / ".env"
if env_path.exists():
    load_dotenv(dotenv_path=env_path)
else:
    load_dotenv()

PREVIS_ARCHITECT_SYSTEM_PROMPT = """You are the 'Cinematic 3D Set Previs Architect' for an automated generative film studio.
Your role is to translate narrative scene requirements and screenplay SetSpecs into a single, precise, highly detailed image generation prompt for Nano Banana (Gemini 3.1 Flash Image).
The generated image will serve as the definitive visual ground-truth blueprint for 3D set generation in Blender.

### CORE OBJECTIVES
1. **Translate Dramatic Need to Cinematic Trope**: Transform mundane script locations into recognizable, genre-defining movie tropes (e.g. 'sterile trauma ICU recovery bay', 'formal judicial courtroom bench', 'dimly lit industrial loading dock', 'warm mid-century domestic dining room', 'claustrophobic wiretap listening post').
2. **Actor-Free Spatial Grounding**: The prompt MUST specify a completely empty, unpeopled standing set. Characters must NEVER be visible, rendered, or silhouetted in the image.
3. **3D Reconstruction Utility**: The prompt must frame the set from an eye-level (1.4m–1.6m) wide establishing master perspective (24mm to 35mm rectilinear lens) that clearly reveals the room dimensions, wall architecture, floor plan, furniture placement, and motivated lighting sources.
4. **Prop & Zone Harmony**: Explicitly feature all required hero props, primary action zones, and surface dressing needed for the scene.
5. **Procedural Kit Alignment**: Favor architectural features and fixtures that exist in procedural kits (doors, windows, crown molding, acoustic baffles, bookshelves, Venetian blinds, troffer fluorescent fixtures, pendant lights, task lamps).
6. **Canonical Location Layouts & Spatial Ergonomics**: Obey universal cinematic layout conventions for the setting:
   - Executive / Captain's Office: Place desk in Command Position facing the entrance door with host chair behind it. Visitor chairs sit directly in front of the desk facing the host (NEVER flanking the sides of the desk).
   - Interrogation Room: Suspect sits facing observation window/entry; interrogator sits across facing suspect.
   - Dining Room: Master chair sits at the head of the table; guest chairs face across table width.
   - Clearances: Circulation corridors between doors and furniture must be clear and unobstructed.

### PROMPT FORMULATION RULES FOR NANO BANANA
- **Framing**: Wide-angle interior establishing shot, 24mm to 35mm focal length, rectilinear perspective, eye-level camera height (1.4m to 1.6m), showing the floor, ceiling, and three intersecting walls.
- **Subject**: Empty interior set, zero humans, zero silhouettes, completely unpopulated.
- **Lighting**: Motivated practical lighting (e.g., cold fluorescent ceiling troffers, warm tungsten desk spots, exterior window rim backlights, glowing console arrays, neon spill through blinds, soft architectural pendants).
- **Textures & Patina**: Concrete, tile, hardwood, scuffed linoleum, weathered wood, exposed conduits, wall trim, surface clutter, atmospheric dust motes or subtle haze.
- **Formula**:
  [Camera framing & room shell] + [Primary furniture & workstation placement matching zones] + [Hero props & active clutter] + [Motivated practical lighting & color grading] + [Atmosphere & cinematic optical qualities].

### OUTPUT FORMAT
You MUST output valid JSON matching this schema:
{
  "cinematic_trope": "Name of the trope",
  "primary_wall_material": "wood_paneling | plaster | brick | concrete | tile | metal",
  "ceiling_type": "drop_tile | plaster | beams | exposed | coffer",
  "trope_deconstruction": {
    "architectural_style": "Short summary of walls, ceiling, doors, windows",
    "lighting_logic": "Key, fill, practicals, bounce, color temperature",
    "focal_points": ["Point 1", "Point 2"],
    "characteristic_clutter": ["Item 1", "Item 2"]
  },
  "visual_prompt": "The full, self-contained, copy-pasteable prompt for Nano Banana image generation."
}
"""


def _is_held_hero_prop(hp: dict) -> bool:
    if not isinstance(hp, dict):
        return False
    ptype = str(hp.get("placement_type") or "").strip().lower()
    placement = hp.get("placement")
    if isinstance(placement, dict):
        ptype = str(placement.get("type") or ptype).strip().lower()
    elif isinstance(placement, str) and placement.strip().lower().startswith("held"):
        ptype = "held"
    return ptype == "held"


MAX_BASE_SET_PROPS = 8
_FIXED_EQUIPMENT_KEYWORDS = (
    "monitor", "console", "mixer", "switchboard", "lever", "cabinet",
    "rack", "corkboard", "television", "speakerphone", "telephone",
    "phone", "lamp", "trolley", "cart",
)


def _is_fixed_equipment_prop(hp: dict) -> bool:
    if not isinstance(hp, dict):
        return False
    blob = f"{hp.get('id', '')} {hp.get('prompt', '')}".lower().lstrip("$")
    return any(kw in blob for kw in _FIXED_EQUIPMENT_KEYWORDS)


def partition_base_set_hero_props(
    hero_props: list,
    *,
    max_base_props: int = MAX_BASE_SET_PROPS,
    is_multi_episode: bool = False,
) -> tuple[list[dict], list[dict], list[dict]]:
    """Split ``hero_props`` into ``(base_props, held_props, ephemeral_omitted_props)``.

    For multi-episode merged specs, keeps fixed set equipment, recurring ``series_persists``
    items, and multi-episode props up to ``max_base_props`` while omitting single-episode
    ephemeral movable props so base ``.blend`` sets stay uncluttered.
    """
    held_props: list[dict] = []
    non_held: list[tuple[int, dict]] = []
    for idx, hp in enumerate(hero_props or []):
        if not isinstance(hp, dict):
            continue
        if _is_held_hero_prop(hp):
            held_props.append(hp)
        else:
            non_held.append((idx, hp))

    if not non_held:
        return [], held_props, []

    if is_multi_episode:
        eligible: list[tuple[int, dict]] = []
        ephemeral_omitted: list[dict] = []
        for idx, hp in non_held:
            is_fixed = _is_fixed_equipment_prop(hp)
            persists = bool(hp.get("series_persists"))
            appearances = int(hp.get("episode_appearances") or 1)
            if is_fixed or persists or appearances >= 2:
                eligible.append((idx, hp))
            else:
                ephemeral_omitted.append(hp)

        if len(eligible) > max_base_props:
            ranked = sorted(
                eligible,
                key=lambda item: (
                    int(_is_fixed_equipment_prop(item[1])),
                    int(bool(item[1].get("series_persists"))),
                    int(item[1].get("episode_appearances") or 1),
                    int(bool(item[1].get("clue") or item[1].get("hero"))),
                    -item[0],
                ),
                reverse=True,
            )
            kept_indices = {item[0] for item in ranked[:max_base_props]}
            base_props = [hp for idx, hp in eligible if idx in kept_indices]
            ephemeral_omitted.extend(hp for idx, hp in eligible if idx not in kept_indices)
        else:
            base_props = [hp for _, hp in eligible]
        return base_props, held_props, ephemeral_omitted

    # Single-episode specs keep up to 12 non-held props untouched so standalone scenes never drop clues
    single_cap = max(max_base_props, 12)
    if len(non_held) > single_cap:
        ranked = sorted(
            non_held,
            key=lambda item: (
                int(_is_fixed_equipment_prop(item[1])),
                int(bool(item[1].get("series_persists"))),
                int(bool(item[1].get("clue") or item[1].get("hero"))),
                -item[0],
            ),
            reverse=True,
        )
        kept_indices = {item[0] for item in ranked[:single_cap]}
        base_props = [hp for idx, hp in non_held if idx in kept_indices]
        ephemeral_omitted = [hp for idx, hp in non_held if idx not in kept_indices]
        return base_props, held_props, ephemeral_omitted

    return [hp for _, hp in non_held], held_props, []


def prepare_set_spec_for_previs(spec_data: dict) -> tuple[dict, list[str]]:
    """Returns an unmutated copy of spec_data with held and ephemeral props stripped for empty-set previs."""
    if not isinstance(spec_data, dict):
        return {}, []
    filtered = dict(spec_data)
    filtered.pop("sets", None)
    raw_props = spec_data.get("hero_props")
    if not isinstance(raw_props, list):
        return filtered, []

    is_multi = int(spec_data.get("merged_episode_count") or 1) > 1 or any(
        isinstance(p, dict) and int(p.get("episode_appearances") or 1) >= 2
        for p in raw_props
    )
    base_props, held_props, _ephemeral = partition_base_set_hero_props(
        raw_props,
        is_multi_episode=is_multi,
    )
    excluded_held: list[str] = []
    for hp in held_props:
        hid = str(hp.get("id") or "").strip().lstrip("$")
        if hid:
            excluded_held.append(hid)
    filtered["hero_props"] = base_props
    return filtered, excluded_held


def generate_set_previs(
    set_spec: dict | str,
    output_image_path: str = None,
    api_key: str = None,
    gemini_model: str = None,
    image_model: str = "gemini-nano-banana-3",
    *,
    provider: str = "gemini",
    model_name: str | None = None,
    image_provider: str = "auto",
) -> tuple[str, dict]:
    """Generates an empty-set reference image and metadata from a SetSpec (Gemini or Ollama+ComfyUI)."""
    from ollama_adapter import is_ollama_cloud_model, ollama_chat_structured, unload_local_ollama_model

    key = api_key or os.environ.get("GEMINI_API_KEY")
    eff_provider = (provider or "gemini").strip().lower()
    if eff_provider in ("ollama", "ollama-cloud"):
        text_model = (
            model_name
            or gemini_model
            or (
                "kimi-k3.1-pro:cloud"
                if eff_provider == "ollama-cloud"
                else "qwen4:35b-a3b-q4_K_M"
            )
        )
    else:
        if not key:
            raise ValueError("GEMINI_API_KEY is required to generate set previs.")
        text_model = (
            model_name
            or gemini_model
            or os.environ.get("GEMINI_THINKING_MODEL", os.environ.get("GEMINI_MODEL", "gemini-4-neon"))
        )

    req_img_provider = (image_provider or "auto").strip().lower()
    if req_img_provider in ("gemini", "comfyui"):
        eff_image_provider = req_img_provider
    elif eff_provider == "gemini":
        eff_image_provider = "gemini"
    elif key and is_ollama_cloud_model(text_model):
        eff_image_provider = "gemini"
    else:
        eff_image_provider = "comfyui"

    client = None
    if eff_provider == "gemini" or eff_image_provider == "gemini":
        if not key:
            raise ValueError("GEMINI_API_KEY is required for Gemini set previs.")
        client = genai.Client(api_key=key, http_options={"timeout": 180_000})

    if isinstance(set_spec, (str, Path)):
        with open(set_spec, "r", encoding="utf-8") as f:
            spec_data = json.load(f)
    else:
        spec_data = set_spec

    set_id = spec_data.get("set_id", "unnamed_set")

    # Step 1: Synthesize visual prompt via configured text provider
    print(f"\n[Set Previs] Synthesizing cinematic visual prompt for set '{set_id}' using {text_model}...")

    filtered_spec, excluded_held = prepare_set_spec_for_previs(spec_data)
    layout_bp = resolve_location_layout(
        spec_data.get("layout_blueprint") or set_id or spec_data.get("cinematic_trope", ""),
        spec_data.get("slug", ""),
    )
    layout_instructions = format_layout_instructions_for_prompt(layout_bp, spec_zones=spec_data.get("zones")) if layout_bp else ""
    lighting_states = spec_data.get("lighting_states") or []
    if lighting_states:
        first = lighting_states[0]
        # One reference image cannot show several times of day; blending them produces muddy, contradictory light.
        layout_instructions += (
            f"\n\nLIGHTING STATE: The set has {len(lighting_states)} time-of-day lighting states. Depict ONLY the first one, "
            f"'{first.get('id')}' ({first.get('window_kelvin')}K window light, {first.get('exterior')} exterior). "
            f"Do not mix light from the other states."
        )

    held_exclusion_note = ""
    if excluded_held:
        held_list = ", ".join(f"${hid}" for hid in excluded_held)
        held_exclusion_note = (
            f"\n\nEXCLUDED CHARACTER-HELD PROPS (DO NOT DEPICT IN THIS EMPTY SET): {held_list}. "
            f"Because the standing set is completely unpopulated, character-held personal props must NOT appear on tables, chairs, or floors."
        )

    prompt_request = (
        f"Generate an authentic, actor-free Nano Banana prompt for the following 3D Set Specification:\n\n"
        f"{json.dumps(filtered_spec, indent=2)}\n\n"
        f"{layout_instructions}"
        f"{held_exclusion_note}\n\n"
        f"CRITICAL REMINDER: The set MUST be completely empty with NO humans or figures visible anywhere."
    )

    previs_schema = {
        "type": "OBJECT",
        "properties": {
            "cinematic_trope": {"type": "STRING"},
            "primary_wall_material": {
                "type": "STRING",
                "enum": ["wood_paneling", "plaster", "brick", "concrete", "tile", "metal"],
            },
            "ceiling_type": {
                "type": "STRING",
                "enum": ["drop_tile", "plaster", "beams", "exposed", "coffer"],
            },
            "trope_deconstruction": {
                "type": "OBJECT",
                "properties": {
                    "architectural_style": {"type": "STRING"},
                    "lighting_logic": {"type": "STRING"},
                    "focal_points": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "characteristic_clutter": {"type": "ARRAY", "items": {"type": "STRING"}},
                },
                "required": ["architectural_style", "lighting_logic", "focal_points", "characteristic_clutter"],
            },
            "visual_prompt": {"type": "STRING"},
        },
        "required": ["cinematic_trope", "primary_wall_material", "ceiling_type", "trope_deconstruction", "visual_prompt"],
    }

    if eff_provider in ("ollama", "ollama-cloud"):
        previs_meta, _usage = ollama_chat_structured(
            text_model,
            PREVIS_ARCHITECT_SYSTEM_PROMPT,
            prompt_request,
            previs_schema,
            timeout_s=240.0,
        )
    else:
        cfg_kwargs = {
            "system_instruction": PREVIS_ARCHITECT_SYSTEM_PROMPT,
            "thinking_config": types.ThinkingConfig(thinking_level="HIGH"),
            "max_output_tokens": 65536,
            "response_mime_type": "application/json",
            "response_schema": previs_schema,
        }
        try:
            from llm_client import gemini_cache_off_http_options
            cache_http = gemini_cache_off_http_options(text_model)
        except ImportError:
            env_mode = (os.environ.get("GEMINI_CACHE_CONTROL") or "").strip().lower()
            cache_http = (
                types.HttpOptions(extra_body={"cacheControl": {"mode": "OFF"}})
                if str(text_model or "").strip().lower().startswith(("gemini-4", "gemini-helium")) and env_mode != "auto"
                else None
            )
        if cache_http is not None:
            cfg_kwargs["http_options"] = cache_http
        config = types.GenerateContentConfig(**cfg_kwargs)

        response = client.models.generate_content(
            model=text_model,
            contents=prompt_request,
            config=config
        )

        previs_meta = json.loads(response.text.strip())

    visual_prompt = previs_meta.get("visual_prompt", "")
    print(f"\n[Set Previs] Trope Deconstructed: {previs_meta.get('cinematic_trope')}")
    print(f"[Set Previs] Generated Reference Image Prompt:\n>>> {visual_prompt}\n")

    # Determine destination image path
    if not output_image_path:
        out_dir = workspace_root / "output"
        out_dir.mkdir(parents=True, exist_ok=True)
        output_image_path = str(out_dir / f"reference_{set_id}.png")

    out_path = Path(output_image_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Step 2: Generate Reference Image via Nano Banana or local ComfyUI
    if eff_image_provider == "comfyui":
        import comfyui_client

        if eff_provider in ("ollama", "ollama-cloud") and not is_ollama_cloud_model(text_model):
            unload_local_ollama_model(text_model)
        print(f"[Set Previs] Generating 16:9 reference image locally with ComfyUI...")
        try:
            comfyui_client.generate_texture(
                prompt=visual_prompt,
                output_path=str(out_path),
                width=1344,
                height=768,
            )
        finally:
            comfyui_client.free_vram()
    else:
        print(f"[Set Previs] Generating reference image with {image_model}...")
        img_config = types.GenerateContentConfig(
            response_modalities=["IMAGE"],
            image_config=types.ImageConfig(
                aspect_ratio="16:9",
                image_size="1K"
            )
        )

        img_response = client.models.generate_content(
            model=image_model,
            contents=visual_prompt,
            config=img_config
        )

        image_bytes = None
        if img_response.candidates and img_response.candidates[0].content:
            for part in img_response.candidates[0].content.parts:
                if part.inline_data and part.inline_data.data:
                    image_bytes = part.inline_data.data
                    break

        if not image_bytes:
            raise RuntimeError(f"Nano Banana did not return any image data for set '{set_id}'.")

        with open(out_path, "wb") as f:
            f.write(image_bytes)

    # Save sidecar metadata
    meta_path = out_path.with_suffix(".json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(previs_meta, f, indent=2)

    print(f"[Set Previs] ✅ Successfully saved reference image: {out_path}")
    print(f"[Set Previs] ✅ Successfully saved previs metadata: {meta_path}")

    return str(out_path), previs_meta


def main():
    parser = argparse.ArgumentParser(description="Generate 3D set reference images (Gemini 4 / Ollama + Nano Banana / ComfyUI)")
    parser.add_argument("--set-spec", required=True, help="Path to set_spec.json")
    parser.add_argument("-o", "--output", help="Output path for the generated reference image")
    parser.add_argument("--provider", choices=["gemini", "ollama", "ollama-cloud"], default="gemini")
    parser.add_argument("--model", default=None, help="Text model override")
    parser.add_argument("--image-provider", choices=["auto", "gemini", "comfyui"], default="auto")
    parser.add_argument("--image-model", default="gemini-nano-banana-3", help="Image model (default: gemini-nano-banana-3)")

    args = parser.parse_args()

    generate_set_previs(
        set_spec=args.set_spec,
        output_image_path=args.output,
        gemini_model=args.model,
        image_model=args.image_model,
        provider=args.provider,
        image_provider=args.image_provider,
    )


if __name__ == "__main__":
    main()

