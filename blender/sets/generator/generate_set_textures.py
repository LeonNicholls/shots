#!/usr/bin/env python3
"""Generates photorealistic filmic PBR diffuse maps and telemetry graphics for 3D sets using Gemini 3.1 Flash Image (Nano Banana).

Generates:
1. dark_wood_wall_panel_weathered (diffuse + normal + roughness)
2. dark_wood_parquet_worn (diffuse + normal + roughness)
3. monitor_spectral_fft (16:9 screen emission graphic)
4. console_meter_faceplate (16:9 mixer control surface & meter graphic)
5. rainy_city_backdrop (16:9 rainy night cityscape window backdrop)
"""

import os
import sys
from pathlib import Path
from google import genai
from google.genai import types

# Add generator directory to path for texture_maps
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import texture_maps

TEXTURE_SPECS = [
    {
        "id": "dark_wood_wall_panel_weathered",
        "prompt": (
            "Top-down flat overhead view of vertical dark wood wall planks, aged vintage walnut paneling, "
            "vertical wood boards with subtle seams, rich dark brown grain, natural wood fissures and slight varnish weathering, "
            "flat lighting, high resolution, seamless tileable PBR texture, no perspective, no shadows."
        ),
        "aspect_ratio": "1:1",
        "generate_maps": True
    },
    {
        "id": "dark_wood_parquet_worn",
        "prompt": (
            "Top-down flat overhead view of dark wood parquet flooring, aged herringbone wood pattern, "
            "scuffed and worn finish, subtle grime in the board crevices, authentic dark oak floorboards, "
            "flat lighting, high resolution, seamless tileable PBR texture, no perspective, no shadows."
        ),
        "aspect_ratio": "1:1",
        "generate_maps": True
    },
    {
        "id": "monitor_spectral_fft",
        "prompt": (
            "Direct screen screenshot graphic of a forensic audio spectral analyzer display, high contrast dark theme, "
            "multiple frequency graph panels, green and yellow FFT audio waterfall spectrogram heatmap, "
            "cyan oscilloscope waveform trace, decibel dB meter bars, vintage wiretap telemetry interface, crisp digital UI."
        ),
        "aspect_ratio": "16:9",
        "generate_maps": False
    },
    {
        "id": "console_meter_faceplate",
        "prompt": (
            "Flat direct front view of a vintage professional audio mixing console meter bridge and control panel, "
            "backlit analog needle VU meters with warm amber glow, decibel markings, channel fader tracks, rotary knobs, "
            "matte black and brushed steel chassis, flat industrial equipment faceplate graphic."
        ),
        "aspect_ratio": "16:9",
        "generate_maps": False
    },
    {
        "id": "rainy_city_backdrop",
        "prompt": (
            "Cinematic establishing view through a rainy window at night, rainy overcast moody metropolitan city skyline, "
            "tall skyscraper office buildings with glowing warm windows, wet glass with vertical rain streaks and water droplets, "
            "dark gloomy blue-grey atmospheric fog and bokeh, film noir mood."
            "A realistic, cinematic exterior background view seen straight out from an upper-floor office window in a dense metropolitan downtown. "
            "A completely flat, horizontal, eye-level perspective looking directly across at neighboring multi-story brick and concrete commercial buildings across the street. "
            "Overcast, dark, moody stormy daytime/dusk sky with heavy falling rain and rain haze. "
            "The frame shows the middle and upper floors of neighboring office buildings across the street with illuminated rectangular windows. "
            "STRICT COMPOSITION REQUIREMENTS: "
            "1. Pure eye-level horizontal gaze looking straight across at the opposite buildings. "
            "2. NO street ground, NO cars below, NO rooftops below the camera, NO foreground air conditioning units or roof gravel. "
            "3. NO balcony, NO terrace, NO railings, NO foreground floor, NO deck, NO walls of the viewer building, NO window frames, NO people. "
            "4. Only the exterior open air and neighboring architecture across the street during a heavy rainstorm."
        ),
        "aspect_ratio": "16:9",
        "generate_maps": False
    }
]

def main():
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("ERROR: GEMINI_API_KEY environment variable is not set.", file=sys.stderr)
        sys.exit(1)

    client = genai.Client(api_key=api_key, http_options={"timeout": 180_000})
    generator_dir = Path(__file__).parent.resolve()
    repo_root = generator_dir.parent.parent.parent
    
    session_tex_dir = generator_dir / "sessions" / "police_captain_office_session" / "textures"
    global_tex_dir = repo_root / "blender" / "sets" / "textures"
    
    session_tex_dir.mkdir(parents=True, exist_ok=True)
    global_tex_dir.mkdir(parents=True, exist_ok=True)

    print(f"Generating {len(TEXTURE_SPECS)} textures using gemini-nano-banana-3 (Nano Banana)...\n")

    for spec in TEXTURE_SPECS:
        tex_id = spec["id"]
        aspect_ratio = spec["aspect_ratio"]
        prompt = spec["prompt"]
        generate_maps = spec["generate_maps"]

        out_name = f"{tex_id}_diffuse.png" if generate_maps else f"{tex_id}.png"
        session_file = session_tex_dir / out_name
        global_file = global_tex_dir / out_name

        print(f"[{tex_id}] Generating with aspect ratio {aspect_ratio}...")
        img_config = types.GenerateContentConfig(
            response_modalities=["IMAGE"],
            image_config=types.ImageConfig(
                aspect_ratio=aspect_ratio,
                image_size="1K"
            )
        )

        try:
            response = client.models.generate_content(
                model="gemini-nano-banana-3",
                contents=prompt,
                config=img_config
            )

            image_bytes = None
            if response.candidates and response.candidates[0].content:
                for part in response.candidates[0].content.parts:
                    if part.inline_data and part.inline_data.data:
                        image_bytes = part.inline_data.data
                        break

            if not image_bytes:
                print(f"  ERROR: No image bytes received for {tex_id}", file=sys.stderr)
                continue

            # Save to session and global directories
            with open(session_file, "wb") as f:
                f.write(image_bytes)
            with open(global_file, "wb") as f:
                f.write(image_bytes)
            print(f"  Saved: {session_file.name} ({len(image_bytes)} bytes)")

            # Generate normal and roughness maps if requested
            if generate_maps:
                norm_session = session_tex_dir / f"{tex_id}_normal.png"
                rough_session = session_tex_dir / f"{tex_id}_roughness.png"
                norm_global = global_tex_dir / f"{tex_id}_normal.png"
                rough_global = global_tex_dir / f"{tex_id}_roughness.png"

                texture_maps.generate_normal_map(str(session_file), str(norm_session), strength=1.6)
                texture_maps.generate_roughness_map(str(session_file), str(rough_session), invert=True)

                # Copy maps to global dir
                import shutil
                shutil.copy2(str(norm_session), str(norm_global))
                shutil.copy2(str(rough_session), str(rough_global))
                print(f"  Derived: {norm_session.name} and {rough_session.name}")

        except Exception as e:
            print(f"  ERROR generating {tex_id}: {e}", file=sys.stderr)

    print("\nTexture generation complete!")

if __name__ == "__main__":
    main()

