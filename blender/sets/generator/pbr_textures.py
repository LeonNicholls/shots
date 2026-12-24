"""AI PBR texture synthesis (diffuse + Sobel normal + roughness) with style caching for Overlord v2."""

from __future__ import annotations

import os
import re
from typing import Any

_HERE = os.path.dirname(os.path.abspath(__file__))
_WORKSPACE_ROOT = os.path.abspath(os.path.join(_HERE, "..", "..", ".."))


def _quantize_rgb_tag(rgb: Any, default: tuple[float, float, float]) -> str:
    vals = list(rgb) if isinstance(rgb, (list, tuple)) and len(rgb) >= 3 else list(default)
    parts = [str(max(0, min(10, int(round(float(vals[i]) * 10.0))))) for i in range(3)]
    return "_".join(parts)


def _sanitize_style_slug(style: str, fallback: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", str(style or "").strip().lower()).strip("_")
    return cleaned or fallback


_HARD_FLOOR_TOKENS = (
    "wood",
    "walnut",
    "oak",
    "parquet",
    "herringbone",
    "plank",
    "hardwood",
    "tile",
    "marble",
    "stone",
    "slate",
    "concrete",
    "terrazzo",
    "brick",
    "linoleum",
    "vinyl",
)
_FLOOR_OVERLAY_RE = re.compile(
    r"\b(?:with|over|under|plus|and)\b[^,;]*?\b(?:rug|rugs|carpet|carpeting|runner|runners|mat|mats)\b[^,;]*",
    re.IGNORECASE,
)


_WALL_CARDINAL_PAT = r"(?:north|south|east|west|other|remaining|side|accent)"


def _clean_surface_style(surface: str, style: str) -> str:
    raw = str(style or "").strip()
    if not raw:
        return raw
    if surface == "wall":
        readable = raw.replace("_", " ").strip()
        low = readable.lower()
        if re.search(rf"\b(?:{_WALL_CARDINAL_PAT}|walls?)\b", low):
            primary = re.split(r"[,;]", readable, maxsplit=1)[0].strip()
            primary = re.sub(
                rf"\s+\bon\s+(?:the\s+)?{_WALL_CARDINAL_PAT}(?:[/,\s]+(?:and\s+)?{_WALL_CARDINAL_PAT})*\s+walls?\s*$",
                "",
                primary,
                flags=re.IGNORECASE,
            ).strip()
            primary = re.sub(
                rf"\s+\b{_WALL_CARDINAL_PAT}(?:\s+walls?)?\s*$",
                "",
                primary,
                flags=re.IGNORECASE,
            ).strip(" ,;-")
            if primary:
                return primary
        return raw
    if surface != "floor":
        return raw
    readable = raw.replace("_", " ").strip()
    low = readable.lower()
    if any(tok in low for tok in _HARD_FLOOR_TOKENS):
        cleaned = _FLOOR_OVERLAY_RE.sub("", readable)
        cleaned = re.sub(r"[,;\s]+$", "", re.sub(r"\s{2,}", " ", cleaned)).strip()
        if cleaned:
            return cleaned
    return raw


_NATURAL_PIGMENT_TOKENS = (
    "brick",
    "terracotta",
    "walnut",
    "mahogany",
    "cherry",
    "oak",
    "wood",
    "parquet",
    "herringbone",
    "hardwood",
    "slate",
    "cinderblock",
    "concrete",
    "granite",
)
_LIGHT_PAINT_TOKENS = ("white", "cream", "ivory", "pale", "bleached", "painted")


def _describe_rgb_color(vals_3: list[float]) -> str:
    """Converts normalized [r, g, b] into coarse English luminance + hue words for image prompts."""
    r, g, b = vals_3[0], vals_3[1], vals_3[2]
    luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
    cmax, cmin = max(r, g, b), min(r, g, b)
    chroma = cmax - cmin

    if luma < 0.16:
        lum_word = "deep dark"
    elif luma < 0.32:
        lum_word = "dark"
    elif luma < 0.55:
        lum_word = "medium"
    elif luma < 0.78:
        lum_word = "light"
    else:
        lum_word = "bright"

    if chroma < 0.05:
        if luma < 0.18:
            hue_word = "charcoal black"
        elif luma < 0.72:
            hue_word = "neutral grey"
        else:
            hue_word = "off-white"
        return f"{lum_word} {hue_word}"

    if r >= g and r >= b:
        if g > b * 1.15 and g >= r * 0.55:
            hue_word = "warm amber tan" if luma >= 0.45 else "warm brown"
        elif r > g * 1.25 and r > b * 1.25 and luma < 0.42:
            hue_word = "warm brown"
        else:
            hue_word = "reddish brown" if luma < 0.45 else "muted terracotta"
    elif g >= r and g >= b:
        hue_word = "olive green" if r > b * 1.1 else "muted green"
    else:
        hue_word = "slate blue"

    return f"{lum_word} {hue_word}"


def _surface_texture_prompt(surface: str, style: str, rgb: Any, set_spec: dict[str, Any]) -> str:
    del set_spec  # Never inject scene narrative objects/windows into material swatch prompts
    eff_style = _clean_surface_style(surface, style)
    style_desc = str(eff_style or ("hardwood" if surface == "floor" else "painted plaster")).replace("_", " ")
    vals = list(rgb) if isinstance(rgb, (list, tuple)) and len(rgb) >= 3 else [0.5, 0.5, 0.5]
    vals_3 = [max(0.0, min(1.0, float(v))) for v in vals[:3]]
    rgb_pct = ", ".join(f"{int(round(v * 100))}%" for v in vals_3)
    style_low = style_desc.lower()
    is_naturally_pigmented = (
        any(tok in style_low for tok in _NATURAL_PIGMENT_TOKENS)
        and not any(tok in style_low for tok in _LIGHT_PAINT_TOKENS)
    )
    if is_naturally_pigmented and min(vals_3) >= 0.68:
        color_clause = "rich authentic natural material color"
    else:
        color_clause = f"{_describe_rgb_color(vals_3)} tone, base color RGB ({rgb_pct})"
    orient = "top-down flat floor" if surface == "floor" else "straight-on flat interior wall"
    return (
        f"Orthographic 90-degree flat macro close-up surface texture swatch of {style_desc} material only "
        f"({orient}), {color_clause}, filling 100% of frame edge to edge, uniform flat shadowless "
        f"studio lighting, seamless repeating architectural material sample, full-bleed edge-to-edge texture, "
        f"strictly no border, no white margin, no frame, no drop shadow, strictly no room, no walls, "
        f"no windows, no furniture, no objects, no horizon, no perspective."
    )


def _generate_gemini_diffuse(prompt: str, output_path: str) -> str:
    from google import genai
    from google.genai import types

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set")
    model = os.environ.get("GEMINI_IMAGE_MODEL", "gemini-nano-banana-3").strip() or "gemini-nano-banana-3"
    client = genai.Client(api_key=api_key, http_options={"timeout": 180_000})
    cfg = types.GenerateContentConfig(
        response_modalities=["IMAGE"],
        image_config=types.ImageConfig(aspect_ratio="1:1", image_size="1K"),
    )
    resp = client.models.generate_content(model=model, contents=prompt, config=cfg)
    for part in getattr(resp, "parts", None) or []:
        inline = getattr(part, "inline_data", None)
        if inline is not None and getattr(inline, "data", None):
            os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
            with open(output_path, "wb") as f:
                f.write(inline.data)
            return os.path.abspath(output_path)
    raise RuntimeError(f"Gemini model '{model}' returned no image bytes")


def synthesize_set_pbr_textures(
    solved: Any,
    set_spec: dict[str, Any],
    session_dir: str,
    *,
    provider: str = "auto",
    image_provider: str = "auto",
    cache_dir: str | None = None,
    enabled: bool = True,
    local_ollama_models: list[str] | None = None,
) -> dict[str, dict[str, str]]:
    """Synthesizes/caches diffuse + Sobel normal + roughness PBR maps for shell walls & floor."""
    if not enabled or os.environ.get("OVERLORD_DISABLE_TEXTURES", "").strip() == "1":
        return {}

    import comfyui_client
    import texture_maps

    palette = (getattr(solved, "palette", None) if not isinstance(solved, dict) else solved.get("palette")) or {}
    base_cache = os.path.abspath(
        cache_dir or os.path.join(_WORKSPACE_ROOT, "blender", "sets", "textures", "overlord_cache")
    )
    os.makedirs(base_cache, exist_ok=True)

    req_img = (image_provider or "auto").strip().lower()
    if req_img in ("comfyui", "gemini"):
        backend = req_img
    elif (provider or "").strip().lower() == "gemini":
        backend = "gemini"
    else:
        backend = "comfyui"

    surfaces = [
        ("wall", str(palette.get("wall_style") or "painted"), palette.get("wall_rgb"), (0.68, 0.67, 0.63)),
        ("floor", str(palette.get("floor_style") or "hardwood"), palette.get("floor_rgb"), (0.24, 0.20, 0.17)),
    ]

    result: dict[str, dict[str, str]] = {}
    used_comfy = False
    vram_prepared = False

    for surface, style, rgb, default_rgb in surfaces:
        eff_style = _clean_surface_style(surface, style)
        slug = f"{surface}_{_sanitize_style_slug(eff_style, surface)}_{_quantize_rgb_tag(rgb, default_rgb)}"
        surf_dir = os.path.join(base_cache, slug)
        diff_p = os.path.join(surf_dir, "diffuse.png")
        norm_p = os.path.join(surf_dir, "normal.png")
        rough_p = os.path.join(surf_dir, "roughness.png")

        if os.path.isfile(diff_p) and os.path.isfile(norm_p) and os.path.isfile(rough_p):
            if texture_maps.has_uniform_frame_border(diff_p):
                texture_maps.trim_border_margin(diff_p, border_frac=0.025)
                texture_maps.generate_normal_map(diff_p, norm_p, strength=1.5)
                texture_maps.generate_roughness_map(diff_p, rough_p, invert=True)
                print(f"[PBRTextures] Auto-trimmed white/flat border frame on cached {surface} ({slug})")
            else:
                print(f"[PBRTextures] Cache hit for {surface} ({slug})")
            result[surface] = {"diffuse": diff_p, "normal": norm_p, "roughness": rough_p}
            continue

        os.makedirs(surf_dir, exist_ok=True)
        prompt = _surface_texture_prompt(surface, eff_style, rgb or default_rgb, set_spec)
        try:
            if backend == "gemini":
                _generate_gemini_diffuse(prompt, diff_p)
            else:
                if not vram_prepared:
                    vram_prepared = True
                    try:
                        import ollama_adapter

                        ollama_adapter.prepare_gpu_for_comfyui(local_ollama_models)
                    except Exception:
                        pass
                used_comfy = True
                comfyui_client.generate_texture(prompt, diff_p, width=1024, height=1024)
            texture_maps.trim_border_margin(diff_p, border_frac=0.025)
            texture_maps.generate_normal_map(diff_p, norm_p, strength=1.5)
            texture_maps.generate_roughness_map(diff_p, rough_p, invert=True)
            result[surface] = {"diffuse": diff_p, "normal": norm_p, "roughness": rough_p}
            print(f"[PBRTextures] Synthesized {surface} PBR set ({backend}) -> {surf_dir}")
        except Exception as exc:
            print(f"[PBRTextures] Skipping {surface} texture synthesis ({exc}); falling back to procedural shader.")

    if used_comfy:
        comfyui_client.free_vram_if_dirty()

    return result
