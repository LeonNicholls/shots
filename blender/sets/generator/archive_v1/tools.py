import ast
import hashlib
import os
import re
import shutil
import subprocess
import sys
import json
import comfyui_client
import texture_maps

_READ_LINE_PREFIX_RE = re.compile(r"^\s*\d+\s*\|\s?")
_GENERIC_GLTF_TEXTURE_RE = re.compile(
    r"^Image_\d+(?:\.\d+)?\.(?:png|jpe?g|webp|tga|bmp|exr|hdr)$",
    re.IGNORECASE,
)


def _strip_read_line_numbers(text: str) -> tuple[str, bool]:
    """Strip accidental ``read_blender_script`` line prefixes when all non-empty lines match."""
    lines = text.splitlines(keepends=True)
    non_empty = [ln for ln in lines if ln.strip()]
    if not non_empty or not all(_READ_LINE_PREFIX_RE.match(ln) for ln in non_empty):
        return text, False
    cleaned = [
        _READ_LINE_PREFIX_RE.sub("", ln, count=1) if ln.strip() else ln
        for ln in lines
    ]
    return "".join(cleaned), True


def _find_rstrip_line_matches(content_norm: str, target_norm: str) -> list[tuple[int, int]]:
    """Find character spans in ``content_norm`` matching ``target_norm`` modulo trailing line whitespace."""
    content_lines = content_norm.splitlines(keepends=True)
    target_lines = target_norm.splitlines()
    if not target_lines or len(target_lines) > len(content_lines):
        return []

    offsets = [0]
    for ln in content_lines:
        offsets.append(offsets[-1] + len(ln))

    content_rstripped = [ln.rstrip() for ln in content_lines]
    target_rstripped = [ln.rstrip() for ln in target_lines]
    n_target = len(target_rstripped)
    keep_trailing_nl = target_norm.endswith("\n")

    matches: list[tuple[int, int]] = []
    for i in range(len(content_rstripped) - n_target + 1):
        if content_rstripped[i : i + n_target] == target_rstripped:
            start = offsets[i]
            end = offsets[i + n_target]
            if not keep_trailing_nl and end > start and content_norm[end - 1 : end] == "\n":
                end -= 1
            matches.append((start, end))
    return matches


def _preview_first_line(text: str, max_len: int = 80) -> str:
    for ln in text.splitlines():
        s = ln.strip()
        if s:
            return s[:max_len]
    return ""


TOOL_ONLY_NAMES = (
    "generate_diffusion_texture",
    "generate_material_maps",
    "query_asset_catalog",
    "render_viewport",
    "run_blender",
)


def _count_tool_only_calls_in_script(code: str) -> dict[str, int]:
    """Counts calls or scene_lib imports of agent-only tools inside a Blender script."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return {}
    tool_set = set(TOOL_ONLY_NAMES)
    counts: dict[str, int] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in tool_set:
            counts[node.func.id] = counts.get(node.func.id, 0) + 1
        elif isinstance(node, ast.ImportFrom) and node.module == "scene_lib":
            for alias in node.names:
                if alias.name in tool_set:
                    counts[alias.name] = counts.get(alias.name, 0) + 1
    return counts


def _find_tool_only_calls_in_script(code: str) -> list[str]:
    """Returns any agent-only tool names called or imported inside a Blender script."""
    return sorted(_count_tool_only_calls_in_script(code))


def _tool_only_error_message(found: list[str]) -> str:
    names = ", ".join(found)
    return (
        f"Error: Script calls agent tool(s) ({names}) inside scene_builder.py, "
        "which do not exist in Blender Python / scene_lib. "
        "Call those tools directly via tool-calling first, then pass the returned "
        "'//textures/...' paths to textured_mat(...) inside scene_builder.py."
    )

_ASSET_CATALOG_CACHE = None
_SESSION_TURN_STATE: dict[str, dict] = {}
_SESSION_PHASE_STATE: dict[str, str] = {}
_DIFFUSE_TO_CACHE_DIR: dict[str, str] = {}


def set_session_phase(session_dir: str, phase_id: str | None) -> None:
    """Records the active build phase for a session (not cleared by reset_session_turn_state)."""
    if not session_dir:
        return
    key = os.path.abspath(session_dir)
    if phase_id:
        _SESSION_PHASE_STATE[key] = str(phase_id).strip()
    else:
        _SESSION_PHASE_STATE.pop(key, None)


def reset_session_turn_state(session_dir: str) -> None:
    """Resets per-turn tool counters (such as the clean render cap) at the start of an LLM turn."""
    if not session_dir:
        return
    _SESSION_TURN_STATE[os.path.abspath(session_dir)] = {
        "active": True,
        "clean_renders": 0,
        "last_result": "",
    }


def _get_texture_cache_root() -> str:
    override = os.environ.get("OVERLORD_TEXTURE_CACHE_DIR", "").strip()
    if override:
        return override
    blender_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(blender_dir, "sets", "textures", "_cache")

def get_asset_catalog_data() -> list[dict]:
    """Loads and caches the 3D asset catalog from blender/assets/asset_catalog.json."""
    global _ASSET_CATALOG_CACHE
    if _ASSET_CATALOG_CACHE is not None:
        return _ASSET_CATALOG_CACHE
    blender_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    catalog_path = os.path.join(blender_dir, "assets", "asset_catalog.json")
    if os.path.exists(catalog_path):
        try:
            with open(catalog_path, "r", encoding="utf-8") as f:
                _ASSET_CATALOG_CACHE = json.load(f).get("assets", [])
        except Exception:
            _ASSET_CATALOG_CACHE = []
    else:
        _ASSET_CATALOG_CACHE = []
    return _ASSET_CATALOG_CACHE

def search_asset_catalog(
    query: str = None,
    category: str = None,
    context: str = None,
    max_results: int = 10,
    *,
    fast_provider: str = "gemini",
    fast_model: str | None = None,
) -> list[dict]:
    """Pure-Python search and ranking across asset_catalog.json.
    
    Supports multi-genre aliases, word-boundary tokenization, category filtering,
    and optional context filtering via Gemini or Ollama.
    """
    assets = get_asset_catalog_data()
    if not assets:
        return []

    filtered = assets

    # 1. Filter by category
    if category:
        cat_lower = category.strip().lower()
        filtered = [a for a in filtered if a.get("category", "").lower() == cat_lower]

    # 2. Filter by search query keywords
    if query:
        import re
        stopwords = {
            "a", "an", "the", "and", "or", "in", "on", "at", "to", "for", "with", "of", "from", "by",
            "heavy", "industrial", "professional", "tactical", "vintage", "sturdy", "commercial",
            "custom", "high", "resolution", "grade", "standard"
        }
        alias_map = {
            # Electronics & Comms
            "speakerphone": ["office_phone", "conference_phone", "telephone", "phone", "intercom"],
            "speaker": ["speakerphone", "phone", "boombox"],
            "headset": ["headphones"],
            "headphones": ["headphones"],
            "console": ["mixer", "audio_mixer"],
            "audio_console": ["audio_mixer", "mixer"],
            "monitor": ["desktop_monitor", "display", "screen", "mac_computer"],
            "computer": ["mac_computer", "desktop_monitor"],
            "tv": ["tv", "television", "desktop_monitor"],
            "television": ["tv", "desktop_monitor"],
            "camera": ["cctv_camera", "camera"],
            # Lighting
            "lamp": ["desk_lamp", "black_desk_lamp", "floor_lamp", "standing_lamp"],
            "task_lamp": ["black_desk_lamp", "desk_lamp"],
            "desk_lamp": ["black_desk_lamp"],
            "floor_lamp": ["floor_lamp", "standing_lamp"],
            # Office & Desk Ephemera
            "mug": ["ceramic_mug", "black_mug", "cup"],
            "coffee": ["mug", "coffee_mug", "ceramic_mug"],
            "notebook": ["leather_notebook", "spiral_notepad", "book"],
            "notepad": ["spiral_notepad", "leather_notebook"],
            "log": ["leather_notebook", "document_file_folder", "file_folder"],
            "clipboard": ["leather_notebook", "document_file_folder", "file_folder"],
            "folder": ["document_file_folder", "file_folder"],
            "file_folder": ["document_file_folder", "file_folder"],
            "binder": ["ring_binder"],
            "phone": ["office_phone", "telephone", "smartphone_android"],
            "telephone": ["office_phone", "telephone"],
            "smartphone": ["smartphone_android"],
            "pencil": ["pencil"],
            "pen": ["ballpoint_pen", "tactical_pen", "pencil"],
            "paperweight": ["paperweight"],
            "waste_basket": ["waste_basket", "trash_bin"],
            "trash_can": ["waste_basket", "trash_bin"],
            # Seating
            "chair": ["office_chair", "dark_wood_chair", "armchair", "stool"],
            "armchair": ["armchair", "leather_armchair"],
            "couch": ["sofa", "couch", "leather_sofa"],
            "sofa": ["sofa", "couch", "leather_sofa"],
            "stool": ["stool", "bar_stool"],
            # Tables & Storage
            "desk": ["dark_wood_desk", "desk"],
            "table": ["dining_table", "coffee_table", "table"],
            "shelf": ["book_shelf", "dark_bookshelf", "book_case"],
            "bookshelf": ["dark_bookshelf", "book_shelf", "book_case"],
            "bookcase": ["book_case", "book_case2", "dark_bookshelf"],
            "cabinet": ["filing_cabinet"],
            "filing_cabinet": ["filing_cabinet"],
            "bed": ["bed", "double_bed", "hospital_bed"],
            "nightstand": ["nightstand", "bedside_table"],
            # Dining, Kitchen & Food
            "plate": ["dinner_plate", "plate", "dish"],
            "dish": ["dinner_plate", "plate", "bowl"],
            "bowl": ["soup_bowl", "bowl"],
            "glass": ["wine_glass", "water_glass", "glass"],
            "wine_glass": ["wine_glass"],
            "bottle": ["wine_bottle", "water_bottle", "bottle"],
            "cup": ["ceramic_mug", "tea_cup", "cup"],
            "fork": ["dinner_fork", "fork"],
            "knife": ["dinner_knife", "knife"],
            "spoon": ["soup_spoon", "spoon"],
            "silverware": ["dinner_fork", "dinner_knife", "soup_spoon"],
            "cutlery": ["dinner_fork", "dinner_knife", "soup_spoon"],
            "pot": ["cooking_pot", "pot"],
            "pan": ["frying_pan", "pan"],
            "tray": ["serving_tray", "tray"],
            # Decor & Props
            "clock": ["black_clock", "wall_clock"],
            "mirror": ["wall_mirror", "mirror"],
            "briefcase": ["briefcase"],
            "backpack": ["backpack"],
            "box": ["cardboard_box", "storage_box"],
        }
        raw_keywords = [k.strip().lower() for k in re.split(r"[\s\-_,]+", query.strip().lower()) if k.strip()]
        keywords = [k for k in raw_keywords if k not in stopwords] or raw_keywords
        expanded_keywords = set(keywords)
        for kw in keywords:
            if kw in alias_map:
                expanded_keywords.update(alias_map[kw])

        # Try strict match first across current candidates
        strict = filtered
        for kw in keywords:
            strict = [
                a for a in strict
                if kw in a.get("filename", "").lower()
                or kw in a.get("description", "").lower()
                or any(kw in t.lower() for t in a.get("tags", []))
            ]

        if strict:
            filtered = strict
        else:
            # Scored ranking fallback across all assets (or category-filtered if specified)
            candidate_pool = filtered if (category and filtered) else assets
            scored = []
            for a in candidate_pool:
                score = 0
                fn = a.get("filename", "").lower()
                desc = a.get("description", "").lower()
                tags = [t.lower() for t in a.get("tags", [])]
                for kw in expanded_keywords:
                    if kw in fn:
                        score += 5
                    if kw in desc:
                        score += 2
                    if any(kw == t or kw in t for t in tags):
                        score += 3
                if score > 0:
                    scored.append((score, a))
            scored.sort(key=lambda x: x[0], reverse=True)
            filtered = [s[1] for s in scored[:max_results]]

    # 3. Filter using configured fast LLM if context is provided and we have candidates
    if context and filtered:
        candidates_str = ""
        for a in filtered:
            candidates_str += f"- {a['filename']}: {a['description']} (category: {a.get('category')})\n"

        prompt = (
            "You are a professional 3D set decorator. Filter the list of candidate assets to ONLY "
            "include the ones that make sense to place in the target room/context.\n\n"
            f"Target Room/Scene Context: {context}\n"
            f"Requested Item: {query if query else 'N/A'}\n\n"
            "Candidate Assets:\n"
            f"{candidates_str}\n"
            "Determine if each candidate asset is appropriate for the context (e.g. do not place commercial/supermarket display fridges in a cozy home kitchen, do not place sports cars in a living room, etc.).\n"
            "Return the matching filenames in `suitable_filenames`."
        )
        filter_schema = {
            "type": "OBJECT",
            "properties": {
                "suitable_filenames": {
                    "type": "ARRAY",
                    "items": {"type": "STRING"},
                }
            },
            "required": ["suitable_filenames"],
        }

        if (fast_provider or "gemini").strip().lower() in ("ollama", "ollama-cloud"):
            try:
                from ollama_adapter import ollama_chat_structured, resolve_overlord_model_target

                f_model = fast_model or resolve_overlord_model_target("fast", provider=fast_provider)["model"]
                parsed, _usage = ollama_chat_structured(
                    f_model,
                    "You are a professional 3D set decorator.",
                    prompt,
                    filter_schema,
                    timeout_s=60.0,
                )
                suitable = parsed.get("suitable_filenames", []) if isinstance(parsed, dict) else []
                if suitable:
                    filtered = [a for a in filtered if a["filename"] in suitable]
            except Exception as e:
                print(f"[Warning] Ollama catalog filtering failed: {e}. Falling back to keyword search.")
        else:
            api_key = os.getenv("GEMINI_API_KEY")
            if api_key:
                try:
                    from google import genai
                    from google.genai import types

                    client = genai.Client(api_key=api_key, http_options={"timeout": 60_000})
                    resolved_fast = fast_model or os.environ.get(
                        'GEMINI_FAST_MODEL',
                        os.environ.get('GEMINI_MODEL', 'gemini-helium'),
                    )
                    fast_level = (
                        types.ThinkingLevel.MINIMAL
                        if 'flash-lite' in resolved_fast.lower()
                        else types.ThinkingLevel.LOW
                    )
                    cfg_kwargs = {
                        "response_mime_type": "application/json",
                        "response_schema": filter_schema,
                        "thinking_config": types.ThinkingConfig(thinking_level=fast_level),
                    }
                    try:
                        from agent_config import gemini_cache_off_http_options
                        cache_http = gemini_cache_off_http_options(resolved_fast)
                    except ImportError:
                        env_mode = (os.environ.get("GEMINI_CACHE_CONTROL") or "").strip().lower()
                        cache_http = (
                            types.HttpOptions(extra_body={"cacheControl": {"mode": "OFF"}})
                            if str(resolved_fast or "").strip().lower().startswith("gemini-4") and env_mode != "auto"
                            else None
                        )
                    if cache_http is not None:
                        cfg_kwargs["http_options"] = cache_http
                    response = client.models.generate_content(
                        model=resolved_fast,
                        contents=prompt,
                        config=types.GenerateContentConfig(**cfg_kwargs)
                    )
                    parsed = json.loads(response.text.strip())
                    suitable = parsed.get("suitable_filenames", [])
                    if suitable:
                        filtered = [a for a in filtered if a["filename"] in suitable]
                except Exception as e:
                    print(f"[Warning] Gemini filtering failed: {e}. Falling back to keyword search.")

    return filtered[:max_results]

def resolve_default_render_engine(output_filename: str, engine: str = "") -> str:
    """Selects render engine for viewport captures when not explicitly specified.

    - Phase 1a / 1b / 2 blockout renders (`phase1*`, `phase2*`, `blockout*`) -> EEVEE (fast geometry check)
    - Phase 3 / 3b / 4 lighting & PBR renders -> CYCLES_FAST (32spp OptiX GPU so bounce/mirrors/contrast match Cycles)
    - Final / Phase 5 exports (`final_*`, `phase5*`) -> CYCLES (64spp OptiX GPU)
    """
    if engine and engine.strip():
        return engine.strip().upper()
    fname = os.path.basename(output_filename or "render.png").lower()
    if fname.startswith(("final_", "phase5")):
        return os.environ.get("SHOTS_RENDER_ENGINE", "CYCLES").upper()
    if fname.startswith(("phase1", "phase2", "blockout")):
        return "EEVEE"
    return os.environ.get("SHOTS_RENDER_ENGINE", "CYCLES_FAST").upper()


def _free_local_ollama_vram(local_ollama_models: list[str] | None) -> None:
    if not local_ollama_models:
        return
    try:
        from ollama_adapter import prepare_gpu_for_comfyui

        prepare_gpu_for_comfyui(local_ollama_models)
    except Exception:
        pass


def _prepare_gpu_for_blender(local_ollama_models: list[str] | None) -> None:
    try:
        from ollama_adapter import prepare_gpu_for_blender

        prepare_gpu_for_blender(local_ollama_models)
    except Exception:
        pass


def _contains_compacted_placeholder(text: str) -> bool:
    low = (text or "").lower()
    return (
        "[previous blender script payload compacted" in low
        or "[compacted — call read_blender_script" in low
        or "[compacted - call read_blender_script" in low
    )


def create_tools(
    session_dir: str,
    blender_path: str,
    *,
    fast_provider: str = "gemini",
    fast_model: str | None = None,
    local_ollama_models: list[str] | None = None,
):
    """Factory that returns a list of custom tools for the Project Overlord agent,
    bound to the specific session directory and Blender path.
    """
    script_path = os.path.join(session_dir, "scene_builder.py")
    blend_path = os.path.join(session_dir, "session_scene.blend")
    generator_dir = os.path.dirname(os.path.abspath(__file__))
    render_script = os.path.join(generator_dir, "render_viewport.py")

    # Ensure scene_lib.py is copied to the session directory to guarantee local resolution
    lib_src = os.path.join(generator_dir, "scene_lib.py")
    lib_dst = os.path.join(session_dir, "scene_lib.py")
    if os.path.exists(lib_src):
        try:
            import shutil
            shutil.copy2(lib_src, lib_dst)
        except Exception as e:
            print(f"[Tools] Warning: Failed to copy scene_lib.py to session directory: {e}")

    # Seed common set textures (backdrops, monitor screens) into session directory
    textures_src = os.path.abspath(os.path.join(generator_dir, "..", "textures"))
    textures_dst = os.path.join(session_dir, "textures")
    if os.path.exists(textures_src):
        try:
            import shutil
            os.makedirs(textures_dst, exist_ok=True)
            for fname in os.listdir(textures_src):
                if _GENERIC_GLTF_TEXTURE_RE.match(fname):
                    continue
                if fname.endswith((".png", ".jpg", ".exr", ".hdr")):
                    src_f = os.path.join(textures_src, fname)
                    dst_f = os.path.join(textures_dst, fname)
                    if not os.path.exists(dst_f):
                        shutil.copy2(src_f, dst_f)
        except Exception as e:
            print(f"[Tools] Warning: Failed to seed textures to session directory: {e}")

    def write_blender_script(code: str) -> str:
        """Saves the Blender Python script to the current session directory.

        Args:
            code: The complete Python script to execute in Blender.
        """
        # Validate that the code is not empty
        if not code or not code.strip():
            return "Error: Cannot write empty code."

        if _contains_compacted_placeholder(code):
            print("[Tools] write_blender_script rejected: compacted history placeholder passed in code")
            return (
                "Error: Your code contains a compacted conversation history placeholder "
                "(e.g. '[compacted — call read_blender_script() before patching]'). "
                "Write complete, executable Python code directly (or call read_blender_script first)."
            )

        # Guard against destructive late-phase overwrites that wipe out an established scene_builder.py
        if os.path.exists(script_path):
            try:
                with open(script_path, "r", encoding="utf-8") as _ef:
                    existing_text = _ef.read()
                auto_marker = "# Automatically appended by Project Overlord"
                old_body = existing_text.split(auto_marker, 1)[0]
                new_body = code.split(auto_marker, 1)[0]
                old_lines = sum(
                    1
                    for ln in old_body.splitlines()
                    if ln.strip() and not ln.strip().startswith("#")
                )
                new_lines = sum(
                    1
                    for ln in new_body.splitlines()
                    if ln.strip() and not ln.strip().startswith("#")
                )
                if old_lines >= 80 and new_lines < int(old_lines * 0.40):
                    return (
                        f"Error: Destructive overwrite blocked: existing scene_builder.py has {old_lines} code lines "
                        f"and this write_blender_script() call would shrink it to {new_lines} lines, wiping out the scene. "
                        "Use read_blender_script() and patch_blender_script(target_code, replacement_code) for targeted edits instead."
                    )

                def _has_geom(src: str) -> bool:
                    return any(
                        tok in src
                        for tok in (
                            "cube(",
                            "cylinder(",
                            "build_room_shell_from_spec(",
                            "import_glb_asset(",
                            "primitive_cube_add(",
                            "primitive_plane_add(",
                        )
                    )

                def _has_cam(src: str) -> bool:
                    return any(
                        tok in src
                        for tok in ("camera(", "camera_add(", "cameras.new(")
                    )

                if old_lines >= 40 and (
                    (_has_geom(old_body) and not _has_geom(new_body))
                    or (_has_cam(old_body) and not _has_cam(new_body))
                ):
                    return (
                        "Error: Destructive overwrite blocked: existing scene_builder.py builds scene geometry/cameras, "
                        "but this write_blender_script() call drops them. "
                        "Use read_blender_script() and patch_blender_script(target_code, replacement_code) for incremental edits instead."
                    )

                active_phase = _SESSION_PHASE_STATE.get(os.path.abspath(session_dir))
                if active_phase in ("1b", "2", "3", "3b", "4", "5") and old_lines >= 40 and _has_geom(old_body):
                    return (
                        f"Error: Full rewrite via write_blender_script() is disabled after Phase 1a (currently in Phase {active_phase}). "
                        "Use read_blender_script() and patch_blender_script(target_code, replacement_code) "
                        "to make surgical edits to the existing scene_builder.py."
                    )
            except Exception as _ow_exc:
                print(f"[Tools] Overwrite guard check warning: {_ow_exc}")

        tool_only_found = _find_tool_only_calls_in_script(code)
        if tool_only_found:
            return _tool_only_error_message(tool_only_found)

        # AST Lint for catalog duplicate primitives and missing catalog GLB usage
        try:
            from catalog_lint import lint_script_code, CatalogLinter
            lint_errors, lint_warnings = lint_script_code(code)
            catalog_errors = [
                e for e in lint_errors
                if e.get("type") in (
                    "CATALOG_DUPLICATE_ERROR",
                    "CATALOG_PRIMITIVE_ERROR",
                    "CATALOG_MONITOR_UNTEXTURED_ERROR",
                    "CATALOG_MISSING_ASSET_ERROR",
                    "DUPLICATE_FUNCTION_DEF_ERROR",
                    "SCENE_LIB_IMPORT_ERROR",
                    "SCENE_LIB_SIGNATURE_ERROR",
                )
            ]
            if catalog_errors:
                err_types = sorted({str(e.get("type", "")) for e in catalog_errors})
                print(f"[Tools] write_blender_script rejected: catalog lint violation {err_types}")
                linter = CatalogLinter()
                report = linter.format_report(catalog_errors, lint_warnings)
                return (
                    f"Error: Script rejected due to catalog asset violation:\n\n"
                    f"{report}\n"
                    f"Please use import_glb_asset() to import the high-fidelity GLB asset from the catalog, "
                    f"or wrap procedural primitives in an explicit fallback branch (if not os.path.exists(...): <primitive>)."
                    f"and call apply_screen_texture() for any imported monitors/displays."
                )
        except Exception as lint_exc:
            print(f"[Tools] Catalog lint warning: {lint_exc}")

        # Automatically append the code block to save the scene to session_scene.blend
        # so that it is always saved and updated.
        auto_save_suffix = (
            "\n\n# ======================================================================\n"
            "# Automatically appended by Project Overlord to validate and save scene\n"
            "# ======================================================================\n"
            "import bpy\n"
            "import os\n"
            "try:\n"
            "    bpy.context.view_layer.update()\n"
            "    from scene_lib import validate_scene_integrity\n"
            "    validate_scene_integrity()\n"
            "except Exception as e:\n"
            "    print(f'SCENE_VALIDATION_ERROR: {e}')\n"
            "\n"
            "try:\n"
            "    blend_out = os.path.abspath('session_scene.blend')\n"
            "    bpy.ops.wm.save_as_mainfile(filepath=blend_out)\n"
            "    print(f'AUTOMATIC_SAVE_SUCCESS: {blend_out}')\n"
            "except Exception as e:\n"
            "    print(f'AUTOMATIC_SAVE_FAILED: {e}')\n"
        )
        
        sys_path_prefix = (
            "import sys, os\n"
            "sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))\n\n"
        )
        full_code = sys_path_prefix + code + auto_save_suffix

        # Back up previous script if it exists
        backup_msg = ""
        if os.path.exists(script_path):
            i = 1
            while True:
                backup_name = f"scene_builder_{i:03d}.py"
                backup_path = os.path.join(session_dir, backup_name)
                if not os.path.exists(backup_path):
                    break
                i += 1
            try:
                import shutil
                shutil.copy2(script_path, backup_path)
                backup_msg = f" (Backed up previous version to {backup_name})"
            except Exception as backup_err:
                backup_msg = f" (Failed to back up previous version: {str(backup_err)})"

        try:
            with open(script_path, "w", encoding="utf-8") as f:
                f.write(full_code)
            return f"Successfully wrote Blender script to {script_path}.{backup_msg}"
        except Exception as e:
            return f"Error writing script file: {str(e)}"

    def read_blender_script(start_line: int = 1, line_count: int = 100) -> str:
        """Reads a range of numbered lines from the current scene_builder.py script.
        Use this to inspect existing code before calling patch_blender_script.

        Args:
            start_line: 1-indexed starting line number (default: 1).
            line_count: Number of lines to return (default: 100, max: 200).
        """
        if not os.path.exists(script_path):
            return "Error: No scene_builder.py script found in this session."

        try:
            with open(script_path, "r", encoding="utf-8") as f:
                lines = f.readlines()
        except Exception as e:
            return f"Error reading script file: {str(e)}"

        total_lines = len(lines)
        if total_lines == 0:
            return "scene_builder.py is empty."

        start_idx = max(0, start_line - 1)
        if start_idx >= total_lines:
            return f"Error: start_line {start_line} exceeds total lines ({total_lines})."

        count = min(max(1, line_count), 200)
        end_idx = min(total_lines, start_idx + count)

        numbered = [f"{i+1:4d} | {lines[i]}" for i in range(start_idx, end_idx)]
        header = f"--- scene_builder.py (lines {start_idx+1} to {end_idx} of {total_lines}) ---\n"
        return header + "".join(numbered)

    def patch_blender_script(target_code: str, replacement_code: str) -> str:
        """Surgically replaces a specific block of code in scene_builder.py with new code.
        Use this for incremental changes (adding props in Phase 1b, secondary architecture in Phase 2,
        lighting details in Phase 3, or PBR materials in Phase 4) instead of rewriting the entire script.

        Args:
            target_code: The exact block of code currently in scene_builder.py to replace.
            replacement_code: The new code to replace target_code with.
        """
        if not os.path.exists(script_path):
            return "Error: No scene_builder.py script found. You must call write_blender_script first."

        if not target_code or not target_code.strip():
            return "Error: target_code cannot be empty."

        try:
            with open(script_path, "r", encoding="utf-8") as f:
                content = f.read()
        except Exception as e:
            return f"Error reading script file: {str(e)}"

        # Normalize line endings
        content_norm = content.replace("\r\n", "\n")
        target_norm = target_code.replace("\r\n", "\n")
        replacement_norm = replacement_code.replace("\r\n", "\n")

        if _contains_compacted_placeholder(target_norm):
            print("[Tools] patch_blender_script rejected: compacted history placeholder passed as target_code")
            return (
                "Error: You passed a compacted conversation history placeholder as target_code. "
                "Call read_blender_script(start_line, line_count) to read the actual code on disk first, "
                "then pass exact lines from scene_builder.py as target_code."
            )

        if _contains_compacted_placeholder(replacement_norm):
            print("[Tools] patch_blender_script rejected: compacted history placeholder passed as replacement_code")
            return (
                "Error: Your replacement_code contains a compacted conversation history placeholder. "
                "Call read_blender_script(start_line, line_count) to inspect the actual code on disk first "
                "and write valid Python in replacement_code."
            )

        matched_exact = True
        if target_norm not in content_norm:
            if target_norm.strip() in content_norm:
                target_norm = target_norm.strip()
            else:
                stripped_target, had_target_nums = _strip_read_line_numbers(target_norm)
                if had_target_nums:
                    target_norm = stripped_target
                    stripped_repl, had_repl_nums = _strip_read_line_numbers(replacement_norm)
                    if had_repl_nums:
                        replacement_norm = stripped_repl
                if target_norm in content_norm:
                    matched_exact = True
                elif target_norm.strip() in content_norm:
                    target_norm = target_norm.strip()
                    matched_exact = True
                else:
                    matched_exact = False

        if matched_exact:
            count = content_norm.count(target_norm)
            if count > 1:
                print(
                    f"[Tools] patch_blender_script failed: ambiguous target ({count} matches, "
                    f"first={_preview_first_line(target_norm)!r})"
                )
                return (
                    f"Error: target_code was found {count} times in scene_builder.py. "
                    "Please provide more surrounding context lines so the target is unique."
                )
            new_content = content_norm.replace(target_norm, replacement_norm, 1)
        else:
            matches = _find_rstrip_line_matches(content_norm, target_norm)
            if not matches:
                # Also allow .strip() on line-normalized target when leading/trailing blank lines differ
                stripped_target_block = target_norm.strip("\n")
                if stripped_target_block and stripped_target_block != target_norm:
                    matches = _find_rstrip_line_matches(content_norm, stripped_target_block)
            if not matches:
                line_count_t = len(target_norm.splitlines())
                print(
                    f"[Tools] patch_blender_script failed: target_code not found "
                    f"(lines={line_count_t}, first={_preview_first_line(target_norm)!r})"
                )
                return (
                    "Error: target_code was not found in scene_builder.py. "
                    "Make sure indentation, spacing, and comments match exactly. "
                    "You can call read_blender_script() to inspect the current code lines."
                )
            if len(matches) > 1:
                print(
                    f"[Tools] patch_blender_script failed: ambiguous normalized target "
                    f"({len(matches)} matches, first={_preview_first_line(target_norm)!r})"
                )
                return (
                    f"Error: target_code was found {len(matches)} times in scene_builder.py. "
                    "Please provide more surrounding context lines so the target is unique."
                )
            start, end = matches[0]
            if end > start and content_norm[end - 1 : end] == "\n" and not replacement_norm.endswith("\n"):
                end -= 1
            new_content = content_norm[:start] + replacement_norm + content_norm[end:]

        old_tool_counts = _count_tool_only_calls_in_script(content_norm)
        new_tool_counts = _count_tool_only_calls_in_script(new_content)
        if new_tool_counts and (not old_tool_counts or sum(new_tool_counts.values()) >= sum(old_tool_counts.values())):
            print(f"[Tools] patch_blender_script rejected: agent-only tool calls {sorted(new_tool_counts)}")
            return _tool_only_error_message(sorted(new_tool_counts))

        # AST Lint for catalog duplicate primitives and missing catalog GLB usage
        try:
            from catalog_lint import lint_script_code, CatalogLinter
            lint_errors, lint_warnings = lint_script_code(new_content)
            catalog_errors = [
                e for e in lint_errors
                if e.get("type") in (
                    "CATALOG_DUPLICATE_ERROR",
                    "CATALOG_PRIMITIVE_ERROR",
                    "CATALOG_MONITOR_UNTEXTURED_ERROR",
                    "CATALOG_MISSING_ASSET_ERROR",
                    "DUPLICATE_FUNCTION_DEF_ERROR",
                    "SCENE_LIB_IMPORT_ERROR",
                    "SCENE_LIB_SIGNATURE_ERROR",
                )
            ]
            if catalog_errors:
                err_types = sorted({str(e.get("type", "")) for e in catalog_errors})
                print(f"[Tools] patch_blender_script rejected: catalog lint violation {err_types}")
                linter = CatalogLinter()
                report = linter.format_report(catalog_errors, lint_warnings)
                return (
                    f"Error: Patch rejected due to catalog asset violation:\n\n"
                    f"{report}\n"
                    f"Please use import_glb_asset() to import the high-fidelity GLB asset from the catalog, "
                    f"or wrap procedural primitives in an explicit fallback branch (if not os.path.exists(...): <primitive>)."
                    f"and call apply_screen_texture() for any imported monitors/displays."
                )
        except Exception as lint_exc:
            print(f"[Tools] Catalog lint warning: {lint_exc}")

        # Back up previous script
        backup_msg = ""
        i = 1
        while True:
            backup_name = f"scene_builder_{i:03d}.py"
            backup_path = os.path.join(session_dir, backup_name)
            if not os.path.exists(backup_path):
                break
            i += 1
        try:
            import shutil
            shutil.copy2(script_path, backup_path)
            backup_msg = f" (Backed up previous version to {backup_name})"
        except Exception as backup_err:
            backup_msg = f" (Failed to back up previous version: {str(backup_err)})"

        try:
            with open(script_path, "w", encoding="utf-8") as f:
                f.write(new_content)
            old_lines = len(target_norm.splitlines())
            new_lines = len(replacement_norm.splitlines())
            return f"Successfully patched scene_builder.py: replaced {old_lines} lines with {new_lines} lines.{backup_msg}"
        except Exception as e:
            return f"Error writing patched script file: {str(e)}"

    def run_blender() -> str:
        """Executes the saved Blender Python script headlessly.

        Returns:
            The combined stdout and stderr from the Blender execution.
        """
        if not os.path.exists(script_path):
            return "Error: No script found. You must call write_blender_script first."

        print(f"[Tools] Running Blender script headlessly...")
        try:
            # Run Blender headlessly with the script
            result = subprocess.run(
                [blender_path, "-b", "-P", "scene_builder.py"],
                cwd=session_dir,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=60,  # Prevent infinite hangs
            )
            stdout = result.stdout
            has_tb = "Traceback (most recent call last):" in stdout
            save_failed = "AUTOMATIC_SAVE_FAILED" in stdout or "AUTOMATIC_SAVE_SUCCESS" not in stdout
            if result.returncode != 0 or has_tb or save_failed:
                non_empty = [ln.strip() for ln in stdout.splitlines() if ln.strip()]
                err_lines = [
                    ln for ln in non_empty
                    if "Error:" in ln or "Exception:" in ln or "AUTOMATIC_SAVE_FAILED" in ln or "SCENE_VALIDATION_ERROR" in ln
                ]
                summary = (err_lines[-1] if err_lines else (non_empty[-1] if non_empty else "no output"))[:180]
                print(f"[Tools] run_blender failed (rc={result.returncode}): {summary}")
            warnings = []
            for line in stdout.splitlines():
                line_str = line.strip()
                if any(kw in line_str for kw in (
                    "FLOOR_DATUM_WARNING",
                    "WALL_COLLISION_WARNING",
                    "FLOATING_PROP_WARNING",
                    "DOOR_ELEVATION_WARNING",
                    "LIGHTING_VALIDATION_WARNING",
                    "WINDOW_BACKDROP_WARNING",
                    "STAIRCASE_INCOMPLETE_WARNING",
                    "FURNITURE_COLLISION_WARNING",
                )):
                    warnings.append(line_str)
            if warnings:
                warn_block = "\n".join([f"  ! {w}" for w in warnings])
                header = (
                    f"\n********************************************************************************\n"
                    f"CRITICAL SCENE INTEGRITY ISSUES DETECTED ({len(warnings)} WARNINGS):\n"
                    f"{warn_block}\n"
                    f"You MUST resolve these collisions / alignment errors in your next script patch!\n"
                    f"********************************************************************************\n\n"
                )
                return header + stdout
            return stdout
        except subprocess.TimeoutExpired as e:
            return f"Error: Blender execution timed out (60s limit). Output so far:\n{e.output}"
        except Exception as e:
            return f"Error executing Blender: {str(e)}"

    def render_viewport(camera_name: str = "", output_filename: str = "render.png", engine: str = "") -> str:
        """Renders the scene viewport to a PNG file using EEVEE (fast) or Cycles (high realism).

        Args:
            camera_name: The name of the camera to render from (optional, defaults to active camera).
            output_filename: The filename for the output PNG (defaults to 'render.png').
            engine: Optional render engine override ('EEVEE', 'CYCLES_FAST', or 'CYCLES'). Defaults to EEVEE for Phase 1–2 blockouts, CYCLES_FAST for Phase 3–4 lighting/PBR, and CYCLES for final/Phase 5 exports.
        """
        if not os.path.exists(blend_path):
            return "Error: No blend file found. You must run a valid Blender script first to generate the scene."

        turn_state = _SESSION_TURN_STATE.get(os.path.abspath(session_dir))
        try:
            max_renders = int(os.environ.get("OVERLORD_MAX_RENDERS_PER_TURN", "1"))
        except ValueError:
            max_renders = 1
        if turn_state and turn_state.get("active") and max_renders > 0 and turn_state.get("clean_renders", 0) >= max_renders:
            prev_out = turn_state.get("last_result") or "render.png"
            print(f"[Tools] Per-turn render cap ({max_renders}) reached; skipping redundant render '{output_filename}'.")
            return (
                f"RENDER_CAP_REACHED: Already completed {turn_state['clean_renders']} clean render_viewport() call(s) "
                f"in this turn ('{prev_out}'). Do NOT chain additional re-render loops within a single turn; "
                f"inspect the rendered image already produced and conclude your turn."
            )

        # Ensure the output filename has a .png extension
        if not output_filename.lower().endswith(".png"):
            output_filename += ".png"

        # Determine default engine (EEVEE for Phase 1-2 blockout, CYCLES_FAST for Phase 3-4 lighting/materials, CYCLES for final)
        target_engine = resolve_default_render_engine(output_filename, engine)

        out_img_path = os.path.join(session_dir, output_filename)
        if os.path.exists(out_img_path):
            try:
                os.remove(out_img_path)
            except Exception:
                pass

        camera_label = camera_name or "<auto: CAM_master_wide, else first camera, else interior eye-level>"
        _prepare_gpu_for_blender(local_ollama_models)
        print(f"[Tools] Rendering viewport from camera '{camera_label}' to '{output_filename}' (engine={target_engine or 'EEVEE'})...")
        try:
            cmd = [
                blender_path,
                "-b",
                "session_scene.blend",
                "-P",
                render_script,
                "--",
                os.path.abspath(out_img_path),
                camera_name,
            ]
            if target_engine:
                cmd.append(target_engine)

            render_timeout = 120 if target_engine == "CYCLES" else 90
            result = subprocess.run(
                cmd,
                cwd=session_dir,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=render_timeout,
            )
            
            overview_path = os.path.abspath(out_img_path).replace(".png", "_overview.png")
            topdown_path = os.path.abspath(out_img_path).replace(".png", "_topdown.png")
            if os.path.exists(out_img_path):
                if turn_state and turn_state.get("active"):
                    turn_state["clean_renders"] = int(turn_state.get("clean_renders", 0)) + 1
                    turn_state["last_result"] = os.path.basename(out_img_path)
                # Return paths to main viewport image, wireframe overview, and top-down plan
                return f"RENDER_SUCCESS: {os.path.abspath(out_img_path)} | OVERVIEW_SUCCESS: {overview_path} | TOPDOWN_SUCCESS: {topdown_path}"
            else:
                return f"Error: Render did not produce the expected image file. Output:\n{result.stdout}"
        except subprocess.TimeoutExpired as e:
            return f"Error: Render execution timed out ({render_timeout}s limit). Output so far:\n{e.output}"
        except Exception as e:
            return f"Error executing render: {str(e)}"

    def generate_diffusion_texture(prompt: str, asset_name: str, seamless: bool = True) -> str:
        """Calls the generative texture API to generate a diffuse texture map,
        saves it to the workspace under textures/, and returns its relative filepath.
        Reuses pre-downloaded high-fidelity textures from the local library if a keyword match exists.

        Args:
            prompt: Text prompt describing the texture (e.g. 'weathered brick wall').
            asset_name: A simple snake_case identifier to name the file (e.g. 'brick_wall').
            seamless: If True, appends instructions to prioritize tileable/seamless output.
        """
        # Clean/sanitize asset name to avoid file path injection issues
        safe_name = "".join(c for c in asset_name if c.isalnum() or c in ("_", "-")).strip()
        if not safe_name:
            safe_name = "texture"

        textures_dir = os.path.join(session_dir, "textures")
        os.makedirs(textures_dir, exist_ok=True)

        filename = f"{safe_name}_diffuse.png"
        output_path = os.path.join(textures_dir, filename)

        # Check if prompt or asset name matches a pre-downloaded high-fidelity texture from the local library
        prompt_lower = prompt.lower()
        name_lower = asset_name.lower()
        matched_folder = None

        blender_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        sets_tex_dir = os.path.join(blender_dir, "sets", "textures")

        # Check for telemetry / screen / UI requests using word boundaries (avoid matching 'ui' inside 'buildings')
        import re as _re

        _screen_kw_re = _re.compile(
            r"\b(?:screen|monitor|display|telemetry|waveform|radar|fft|interface|ui|hud|dashboard)\b"
        )
        _name_tokens = name_lower.replace("_", " ").replace("-", " ")
        is_screen_or_ui = bool(
            _screen_kw_re.search(_name_tokens) or _screen_kw_re.search(prompt_lower)
        )
        if is_screen_or_ui:
            fft_path = os.path.join(sets_tex_dir, "monitor_spectral_fft.png")
            _fft_re = _re.compile(r"\b(?:fft|spectral|audio|wiretap|listening)\b")
            if os.path.exists(fft_path) and (_fft_re.search(_name_tokens) or _fft_re.search(prompt_lower)):
                print(f"[Tools] Reusing high-fidelity telemetry display texture for '{asset_name}'...")
                shutil.copyfile(fft_path, output_path)
                return f"textures/{filename}"

        if "wood" in name_lower or "wood" in prompt_lower or "timber" in prompt_lower or "plank" in prompt_lower:
            if "dark" in name_lower or "dark" in prompt_lower:
                matched_folder = "wood_dark"
            elif "pale" in name_lower or "pale" in prompt_lower or "light" in name_lower or "light" in prompt_lower:
                matched_folder = "wood_pale"
            elif "mahogany" in name_lower or "mahogany" in prompt_lower:
                matched_folder = "wood_mahogany"
            elif "walnut" in name_lower or "walnut" in prompt_lower:
                matched_folder = "wood_walnut"
            elif "oak" in name_lower or "oak" in prompt_lower:
                matched_folder = "wood_oak"
            else:
                matched_folder = "wood_medium"
        elif "concrete" in name_lower or "concrete" in prompt_lower or "cement" in prompt_lower or "screed" in prompt_lower or "basalt" in name_lower or "basalt" in prompt_lower or "slate" in name_lower or "slate" in prompt_lower or "stone_floor" in name_lower or "stone_floor" in prompt_lower:
            matched_folder = "concrete_floor"
        elif "carpet" in name_lower or "carpet" in prompt_lower:
            matched_folder = "carpet_dark"
        elif "leather" in name_lower or "leather" in prompt_lower:
            if "dark" in name_lower or "dark" in prompt_lower:
                matched_folder = "leather_black"
            elif "brown" in name_lower or "brown" in prompt_lower:
                if "dark_brown" in name_lower or "dark_brown" in prompt_lower:
                    matched_folder = "leather_dark_brown"
                else:
                    matched_folder = "leather_brown"
            else:
                matched_folder = "leather_black"
        elif "fabric" in name_lower or "fabric" in prompt_lower or "cloth" in prompt_lower or "linen" in prompt_lower:
            if "napkin" in name_lower or "napkin" in prompt_lower:
                matched_folder = "fabric_napkin"
            else:
                matched_folder = "fabric_neutral"
        elif "plaster" in name_lower or "plaster" in prompt_lower or "wall_paint" in name_lower or "wall_paint" in prompt_lower:
            if "green" in name_lower or "green" in prompt_lower:
                matched_folder = "wall_paint_institutional_green"
            else:
                matched_folder = "wall_paint_off_white"
        elif "marble" in name_lower or "marble" in prompt_lower or "granite" in name_lower or "granite" in prompt_lower:
            if "bar" in name_lower or "bar" in prompt_lower or "counter" in name_lower or "counter" in prompt_lower:
                matched_folder = "marble_bar_top"
            else:
                matched_folder = "stone_counter_light"
        elif "brushed_steel" in name_lower or "brushed_steel" in prompt_lower or "brushed_metal" in prompt_lower:
            matched_folder = "metal_brushed_steel"
        elif "rusted" in name_lower or "rusted" in prompt_lower or "rust" in name_lower or "rust" in prompt_lower:
            matched_folder = "rusted_metal_warm"
        elif "iron" in name_lower or "iron" in prompt_lower or "steel" in name_lower or "steel" in prompt_lower or "metal" in name_lower or "metal" in prompt_lower:
            if "blue" in name_lower or "blue" in prompt_lower:
                matched_folder = "steel_blue_drum"
            else:
                matched_folder = "steel_grey_dark"
        elif "linoleum" in name_lower or "linoleum" in prompt_lower or "vinyl" in prompt_lower or "tiles" in prompt_lower:
            matched_folder = "linoleum_pale"
        elif "rubber" in name_lower or "rubber" in prompt_lower:
            matched_folder = "rubber_black"
        elif "plastic" in name_lower or "plastic" in prompt_lower:
            matched_folder = "plastic_black"
        elif "paper" in name_lower or "paper" in prompt_lower:
            if "manila" in name_lower or "manila" in prompt_lower:
                matched_folder = "paper_manila"
            else:
                matched_folder = "paper_white"
        elif "red_velvet" in name_lower or "red_velvet" in prompt_lower:
            matched_folder = "cake_red_velvet"
        elif "frosting" in name_lower or "frosting" in prompt_lower or "cream" in prompt_lower:
            matched_folder = "frosting_white"
        elif "ceramic" in name_lower or "ceramic" in prompt_lower:
            matched_folder = "ceramic_white"
        elif "canvas" in name_lower or "canvas" in prompt_lower:
            matched_folder = "canvas_tan"

        if matched_folder:
            blender_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            pbr_src_dir = os.path.join(blender_dir, "textures", "pbr", matched_folder)
            src_albedo = os.path.join(pbr_src_dir, "albedo.jpg")
            
            # Intent signals: "dark" or "light"/"pale"/"bright"/"white"
            is_dark_intent = "dark" in name_lower or "dark" in prompt_lower or "black" in name_lower or "black" in prompt_lower or "basalt" in name_lower or "basalt" in prompt_lower or "charcoal" in name_lower or "charcoal" in prompt_lower
            is_light_intent = any(w in name_lower or w in prompt_lower for w in ["light", "pale", "bright", "white"])
            
            rejected = False
            if (is_dark_intent or is_light_intent) and os.path.exists(src_albedo):
                try:
                    from PIL import Image
                    albedo_img = Image.open(src_albedo).convert('L')
                    pixels = list(albedo_img.getdata())
                    mean_lum = sum(pixels) / len(pixels) / 255.0
                    
                    if is_dark_intent and mean_lum > 0.35:
                        print(f"[Tools] Rejecting texture match '{matched_folder}' for '{asset_name}': Dark intent requested but candidate mean luminance is {mean_lum:.3f} (> 0.35). Falling back to synthesis.")
                        rejected = True
                        matched_folder = None
                    elif is_light_intent and mean_lum < 0.30:
                        print(f"[Tools] Rejecting texture match '{matched_folder}' for '{asset_name}': Light intent requested but candidate mean luminance is {mean_lum:.3f} (< 0.30). Falling back to synthesis.")
                        rejected = True
                        matched_folder = None
                except Exception as le:
                    print(f"[Tools] Luminance gate check failed: {le}. Proceeding with default match.")
            
            if not rejected:
                src_normal = os.path.join(pbr_src_dir, "normal.jpg")
                src_roughness = os.path.join(pbr_src_dir, "roughness.jpg")

                if os.path.exists(src_albedo) and os.path.exists(src_normal) and os.path.exists(src_roughness):
                    print(f"[Tools] Reusing pre-downloaded seamless PBR library texture '{matched_folder}' directly for '{asset_name}'...")
                    try:
                        from PIL import Image

                        with Image.open(src_albedo) as im_alb:
                            im_alb.save(output_path, "PNG")
                        with Image.open(src_normal) as im_nrm:
                            im_nrm.save(os.path.join(textures_dir, f"{safe_name}_normal.png"), "PNG")
                        with Image.open(src_roughness) as im_rgh:
                            im_rgh.save(os.path.join(textures_dir, f"{safe_name}_roughness.png"), "PNG")

                        return f"textures/{filename}"
                    except Exception as e:
                        print(f"[Tools] Failed to copy library PBR textures '{matched_folder}': {e}. Falling back to generation.")

        # Fallback to ComfyUI texture generation (with SHA-256 content-addressed disk cache)
        pbr_guidelines = "flat lighting, high resolution, PBR texture, top-down view"
        if is_screen_or_ui:
            enhanced_prompt = (
                f"{prompt}, structured dark UI dashboard display, 4-quadrant forensic telemetry interface, "
                "frequency spectrum FFT graphs, audio waveform visualizer, numeric status readouts, "
                "dark border bezel framing, non-repeating, no wallpaper pattern, 16:9 aspect ratio graphical user interface"
            )
            seamless = False
        elif seamless:
            enhanced_prompt = f"{prompt}, seamless tileable texture, {pbr_guidelines}"
        else:
            enhanced_prompt = f"{prompt}, texture, {pbr_guidelines}"

        cache_key = f"{enhanced_prompt.strip()}|seamless={bool(seamless)}|1024x1024"
        cache_hash = hashlib.sha256(cache_key.encode("utf-8")).hexdigest()[:16]
        cache_entry_dir = os.path.join(_get_texture_cache_root(), cache_hash)
        cached_diffuse = os.path.join(cache_entry_dir, "diffuse.png")
        cached_normal = os.path.join(cache_entry_dir, "normal.png")
        cached_roughness = os.path.join(cache_entry_dir, "roughness.png")
        _DIFFUSE_TO_CACHE_DIR[os.path.abspath(output_path)] = cache_entry_dir

        if os.path.isfile(cached_diffuse):
            print(f"[Tools] Cache hit ({cache_hash}) for texture '{asset_name}'; reusing cached PBR maps...")
            shutil.copyfile(cached_diffuse, output_path)
            if os.path.isfile(cached_normal):
                shutil.copyfile(cached_normal, os.path.join(textures_dir, f"{safe_name}_normal.png"))
            if os.path.isfile(cached_roughness):
                shutil.copyfile(cached_roughness, os.path.join(textures_dir, f"{safe_name}_roughness.png"))
            return f"textures/{filename}"

        print(f"[Tools] Generating texture for prompt '{prompt}' (enhanced: '{enhanced_prompt}') ...")
        _free_local_ollama_vram(local_ollama_models)
        try:
            try:
                temp_gen = os.path.join(textures_dir, f"{safe_name}_diffuse_raw.png")
                comfyui_client.generate_texture(
                    prompt=enhanced_prompt,
                    output_path=temp_gen,
                    width=1024,
                    height=1024
                )
                
                if seamless:
                    # Make the generated diffuse texture seamless
                    print(f"[Tools] Processing generated diffuse texture through seamless ComfyUI workflow...")
                    comfyui_client.make_seamless(temp_gen, output_path)
                else:
                    print(f"[Tools] Non-seamless texture requested (screen/UI display). Preserving original layout...")
                    shutil.copyfile(temp_gen, output_path)
            finally:
                comfyui_client.free_vram()

            if os.path.exists(temp_gen):
                os.remove(temp_gen)

            try:
                os.makedirs(cache_entry_dir, exist_ok=True)
                shutil.copyfile(output_path, cached_diffuse)
                with open(os.path.join(cache_entry_dir, "meta.json"), "w", encoding="utf-8") as mf:
                    json.dump({"prompt": prompt, "enhanced_prompt": enhanced_prompt, "seamless": bool(seamless)}, mf, indent=2)
            except Exception as ce:
                print(f"[Tools] Texture cache write warning: {ce}")
                
            return f"textures/{filename}"
        except Exception as e:
            return f"ERROR: Failed to generate texture: {str(e)}. Consider using a procedural Blender material fallback."

    def generate_material_maps(diffuse_image_path: str) -> str:
        """Processes a diffuse texture image to algorithmically generate normal and roughness PBR maps.
        Saves them in the same directory and returns their relative file paths.
        Skips generation if high-fidelity library maps are already present.

        Args:
            diffuse_image_path: The relative or absolute path to the diffuse texture file
                                (e.g., 'textures/brick_wall_diffuse.png').
        """
        if not os.path.isabs(diffuse_image_path):
            full_diffuse_path = os.path.abspath(os.path.join(session_dir, diffuse_image_path))
        else:
            full_diffuse_path = diffuse_image_path

        if not os.path.exists(full_diffuse_path):
            return f"ERROR: Diffuse image not found at '{diffuse_image_path}'"

        # Determine safe names and locations
        base_dir = os.path.dirname(full_diffuse_path)
        base_name = os.path.basename(full_diffuse_path)
        
        name_part, ext = os.path.splitext(base_name)
        if name_part.endswith("_diffuse"):
            name_part = name_part[:-8]

        normal_filename = f"{name_part}_normal.png"
        roughness_filename = f"{name_part}_roughness.png"

        normal_path = os.path.join(base_dir, normal_filename)
        roughness_path = os.path.join(base_dir, roughness_filename)

        # Get relative paths from session_dir
        rel_normal = os.path.relpath(normal_path, session_dir)
        rel_roughness = os.path.relpath(roughness_path, session_dir)

        # Skip Pillow fallback generation if high-fidelity library maps or cached maps were already copied
        if os.path.exists(normal_path) and os.path.exists(roughness_path):
            print(f"[Tools] Reusing pre-existing high-fidelity normal and roughness maps for '{diffuse_image_path}'...")
            return f"MAPS_SUCCESS: normal_path: {rel_normal} | roughness_path: {rel_roughness}"

        print(f"[Tools] Generating normal and roughness maps for '{diffuse_image_path}' ...")
        try:
            texture_maps.generate_normal_map(full_diffuse_path, normal_path, strength=1.5)
            texture_maps.generate_roughness_map(full_diffuse_path, roughness_path, invert=True)

            cache_entry_dir = _DIFFUSE_TO_CACHE_DIR.get(os.path.abspath(full_diffuse_path))
            if cache_entry_dir and os.path.isdir(cache_entry_dir):
                try:
                    shutil.copyfile(normal_path, os.path.join(cache_entry_dir, "normal.png"))
                    shutil.copyfile(roughness_path, os.path.join(cache_entry_dir, "roughness.png"))
                except Exception as ce:
                    print(f"[Tools] Texture map cache write warning: {ce}")

            return f"MAPS_SUCCESS: normal_path: {rel_normal} | roughness_path: {rel_roughness}"
        except Exception as e:
            return f"ERROR: Failed to generate material maps: {str(e)}"

    def import_glb_asset(
        filename: str,
        name: str,
        location: list,
        rotation_z: float = 0.0,
        scale: float = 1.0,
        collection_name: str = "04_Furniture"
    ) -> str:
        """Imports a pre-made GLB asset from the asset library into the current scene using its native model origin.

        Args:
            filename: The GLB filename from the asset catalog (e.g. 'office_chair.glb').
            name: The desired Blender object name for the imported asset (e.g. 'OfficeChair_1').
            location: The [x, y, z] world position to place the asset at.
            rotation_z: Yaw rotation in degrees for South-facing (-Y) GLB assets (0=South/-Y, 90=East/+X, 180=North/+Y, 270=West/-X).
            scale: Uniform scale factor (1.0 = original size).
            collection_name: Target Blender collection (default: '04_Furniture').
        """
        # Validate files
        blender_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        assets_dir = os.path.join(blender_dir, "assets")
        glb_path = os.path.join(assets_dir, filename)
        if not os.path.exists(glb_path):
            return f"ERROR: GLB asset file '{filename}' not found in {assets_dir}."

        if not os.path.exists(blend_path):
            return "ERROR: No session blend file found. You must run a valid Blender script first to initialize the scene."

        # Prepare a temporary python script to run inside Blender
        temp_script = os.path.join(session_dir, "import_asset_temp.py")
        
        # Escaping path strings
        escaped_glb_path = glb_path.replace("\\", "\\\\").replace("'", "\\'")
        
        script_content = f"""
import bpy
import os
import math
import mathutils

def run_import():
    glb_path = '{escaped_glb_path}'
    name = '{name}'
    loc = {location}
    rot_z = {rotation_z}
    s = {scale}
    coll_name = '{collection_name}'

    coll = bpy.data.collections.get(coll_name)
    if not coll:
        coll = bpy.data.collections.new(coll_name)
        bpy.context.scene.collection.children.link(coll)

    pre_import_objs = set(bpy.data.objects.keys())
    
    # Import GLTF/GLB
    bpy.ops.import_scene.gltf(filepath=glb_path)
    
    post_import_objs = set(bpy.data.objects.keys())
    new_objs = [bpy.data.objects[o] for o in (post_import_objs - pre_import_objs)]
    
    if not new_objs:
        print("ERROR: No objects imported.")
        return False

    roots = [obj for obj in new_objs if obj.parent not in new_objs]
    
    # Create parent empty
    bpy.ops.object.empty_add(type='PLAIN_AXES')
    parent_empty = bpy.context.active_object
    parent_empty.name = name
    
    # Move parent to target collection
    for c in list(parent_empty.users_collection):
        c.objects.unlink(parent_empty)
    coll.objects.link(parent_empty)
    
    # Link all new objects to target collection and unlink from other collections
    for obj in new_objs:
        for c in list(obj.users_collection):
            c.objects.unlink(obj)
        coll.objects.link(obj)
        
    for r in roots:
        r.parent = parent_empty
        
    bpy.context.view_layer.update()
    
    # Set parent transformations using native model origin
    parent_empty.location = loc
    parent_empty.rotation_euler = (0.0, 0.0, math.radians(rot_z))
    parent_empty.scale = (s, s, s)
    
    bpy.context.view_layer.update()
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath('session_scene.blend'))
    print("IMPORT_SUCCESS")
    return True

try:
    run_import()
except Exception as e:
    print(f"IMPORT_EXCEPTION: {{e}}")
"""
        try:
            with open(temp_script, "w", encoding="utf-8") as f:
                f.write(script_content)
            
            # Execute Blender headlessly on the existing blend file with the import script
            result = subprocess.run(
                [blender_path, "-b", "session_scene.blend", "-P", "import_asset_temp.py"],
                cwd=session_dir,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=30,
            )
            
            if os.path.exists(temp_script):
                os.remove(temp_script)
                
            stdout = result.stdout
            if "IMPORT_SUCCESS" in stdout:
                snippet = (
                    f"import_glb_asset('{filename}', '{name}', {location}, rotation_z={rotation_z}, scale={scale}, collection_name='{collection_name}')"
                )
                return (
                    f"SUCCESS: GLB asset '{filename}' successfully imported into scene as '{name}' at {location}. "
                    f"IMPORTANT: To persist this object in future scene updates, you MUST include the following line "
                    f"in your scene_builder.py script:\n\n{snippet}"
                )
            else:
                return f"ERROR: Failed to import GLB asset. Blender output:\n{stdout}"
        except Exception as e:
            if os.path.exists(temp_script):
                os.remove(temp_script)
            return f"ERROR: Exception while importing asset: {str(e)}"

    def query_asset_catalog(query: str = None, category: str = None, context: str = None) -> str:
        """Queries the GLB asset library catalog to find matching assets.

        Args:
            query: Search term matching against filename, description, or tags (e.g. 'office chair', 'sports car').
            category: Match assets belonging to a specific category (e.g. 'seating', 'vehicle', 'table', 'prop').
            context: Description of the room or scene context to filter assets contextually using Gemini (e.g. 'a cozy residential kitchen').
        """
        assets = get_asset_catalog_data()
        if not assets:
            return "ERROR: Asset catalog not found on disk."


        filtered = search_asset_catalog(
            query=query,
            category=category,
            context=context,
            max_results=10,
            fast_provider=fast_provider,
            fast_model=fast_model,
        )

        if not filtered:
            categories = sorted(list(set(a.get("category", "prop") for a in assets)))
            cat_list = ", ".join(categories)
            return (
                f"No assets matching query='{query}' category='{category}' found in the catalog.\n"
                f"Available asset categories: {cat_list}"
            )
            
        # Format results
        results = []
        for a in filtered:
            dims = a.get("dimensions_m", [0.0, 0.0, 0.0])
            rec_scale = a.get("recommended_scale")
            if rec_scale:
                eff = [round(float(d) * float(rec_scale), 3) for d in dims]
                dim_str = (
                    f"{eff[0]}x{eff[1]}x{eff[2]}m at scale=1.0 "
                    f"(auto recommended_scale={rec_scale} applies ONLY when scale=1.0; "
                    f"if passing a custom scale/tuple, divide target by RAW {dims[0]}x{dims[1]}x{dims[2]}m)"
                )
            else:
                dim_str = f"{dims[0]}x{dims[1]}x{dims[2]}m"
            results.append(
                f"- filename: {a['filename']} | description: {a['description']} "
                f"| dimensions: {dim_str} | category: {a.get('category')}"
            )
            
        return f"Found {len(results)} matching assets:\n" + "\n".join(results)

    # Expose custom names and docstrings for the agent
    write_blender_script.__name__ = "write_blender_script"
    patch_blender_script.__name__ = "patch_blender_script"
    read_blender_script.__name__ = "read_blender_script"
    run_blender.__name__ = "run_blender"
    render_viewport.__name__ = "render_viewport"
    generate_diffusion_texture.__name__ = "generate_diffusion_texture"
    generate_material_maps.__name__ = "generate_material_maps"
    import_glb_asset.__name__ = "import_glb_asset"
    query_asset_catalog.__name__ = "query_asset_catalog"

    return [
        write_blender_script,
        patch_blender_script,
        read_blender_script,
        run_blender,
        render_viewport,
        generate_diffusion_texture,
        generate_material_maps,
        import_glb_asset,
        query_asset_catalog
    ]
