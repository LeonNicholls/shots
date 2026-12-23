import os
import json
import urllib.request
import urllib.error
import urllib.parse
import time

_COMFYUI_VRAM_DIRTY = False


def is_vram_flush_disabled() -> bool:
    """Returns True when automatic GPU VRAM eviction is explicitly disabled via env."""
    return (
        os.environ.get("OVERLORD_OLLAMA_FREE_VRAM", "1").strip() == "0"
        or os.environ.get("OVERLORD_FREE_VRAM", "1").strip() == "0"
    )


def free_vram(
    comfyui_url: str | None = None,
    *,
    unload_models: bool = True,
    free_memory: bool = True,
    timeout: float = 10.0,
) -> bool:
    """Best-effort POST /free to flush ComfyUI GPU models and execution caches."""
    global _COMFYUI_VRAM_DIRTY
    _COMFYUI_VRAM_DIRTY = False
    if is_vram_flush_disabled():
        return False
    base_url = (comfyui_url or os.getenv("COMFYUI_URL", "http://127.0.0.1:8188")).rstrip("/")
    payload = json.dumps(
        {
            "unload_models": bool(unload_models),
            "free_memory": bool(free_memory),
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url}/free",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ok = 200 <= getattr(resp, "status", 200) < 300
            if ok:
                print(f"[ComfyUI] Freed GPU VRAM (/free, unload_models={bool(unload_models)}).")
            return ok
    except Exception:
        return False


def free_vram_if_dirty(comfyui_url: str | None = None) -> bool:
    """Flushes ComfyUI VRAM only if this process previously queued a ComfyUI job."""
    if not _COMFYUI_VRAM_DIRTY:
        return False
    return free_vram(comfyui_url=comfyui_url)


def generate_texture(prompt: str, output_path: str, width: int = 1024, height: int = 1024, seed: int = None) -> str:
    """Queues a texture generation request to local ComfyUI and saves the result to output_path.

    Args:
        prompt: Prompt describing the texture.
        output_path: Path where the downloaded texture will be saved.
        width: Image width.
        height: Image height.
        seed: Random seed. If None, uses current timestamp.

    Returns:
        The absolute path of the generated texture image.
    """
    comfyui_url = os.getenv("COMFYUI_URL", "http://127.0.0.1:8188").rstrip('/')
    
    # 1. Locate and load workflow JSON template
    # Since comfyui_client.py is in blender/sets/generator, comfy/ is at../../../comfy/
    generator_dir = os.path.dirname(os.path.abspath(__file__))
    workspace_dir = os.path.abspath(os.path.join(generator_dir, "..", "..", ".."))
    workflow_path = os.path.join(workspace_dir, "comfy", "text_to_image.json")
    
    if not os.path.exists(workflow_path):
        raise FileNotFoundError(f"Workflow template not found at {workflow_path}")
        
    with open(workflow_path, "r", encoding="utf-8") as f:
        workflow = json.load(f)
        
    # 2. Patch workflow nodes
    # '57:27' is CLIPTextEncode (Prompt)
    if "57:27" in workflow:
        workflow["57:27"]["inputs"]["text"] = prompt
    else:
        raise KeyError("Expected CLIPTextEncode node '57:27' in ComfyUI workflow JSON.")
        
    # '57:13' is EmptySD3LatentImage (Width, Height)
    if "57:13" in workflow:
        workflow["57:13"]["inputs"]["width"] = width
        workflow["57:13"]["inputs"]["height"] = height
    else:
        raise KeyError("Expected EmptySD3LatentImage node '57:13' in ComfyUI workflow JSON.")
        
    # '57:3' is KSampler (Seed)
    if "57:3" in workflow:
        if seed is None:
            # ComfyUI seeds are standard 64-bit unsigned ints or similar
            seed = int(time.time() * 1000) % 1125899906842624
        workflow["57:3"]["inputs"]["seed"] = seed
        
    # 3. Post prompt request to ComfyUI
    payload = json.dumps({"prompt": workflow}).encode("utf-8")
    req = urllib.request.Request(
        f"{comfyui_url}/prompt",
        data=payload,
        headers={"Content-Type": "application/json"}
    )
    
    print(f"[ComfyUI] Connecting to {comfyui_url}/prompt ...")
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            res_data = json.loads(response.read().decode("utf-8"))
    except urllib.error.URLError as e:
        raise ConnectionError(f"Could not connect to ComfyUI at {comfyui_url}. Is ComfyUI running? Error: {e}")
        
    prompt_id = res_data.get("prompt_id")
    if not prompt_id:
        raise RuntimeError(f"Failed to queue prompt to ComfyUI. Response: {res_data}")

    global _COMFYUI_VRAM_DIRTY
    _COMFYUI_VRAM_DIRTY = True
    print(f"[ComfyUI] Prompt queued successfully. Prompt ID: {prompt_id}")

    # 4. Poll history endpoint for completion
    poll_interval = 2.0
    timeout = 600.0
    elapsed = 0.0
    
    saved_filename = None
    saved_subfolder = None
    saved_type = None
    
    while elapsed < timeout:
        time.sleep(poll_interval)
        elapsed += poll_interval
        
        history_url = f"{comfyui_url}/history/{prompt_id}"
        req_hist = urllib.request.Request(history_url)
        try:
            with urllib.request.urlopen(req_hist, timeout=10) as response:
                hist_data = json.loads(response.read().decode("utf-8"))
        except Exception as e:
            print(f"[ComfyUI] Warning: Polling history failed: {e}")
            continue
            
        if prompt_id in hist_data:
            # Execution finished! Check output
            prompt_info = hist_data[prompt_id]
            outputs = prompt_info.get("outputs", {})
            
            # Find the SaveImage node ID (usually '9') or grab any image output
            image_info = None
            if "9" in outputs and "images" in outputs["9"]:
                image_info = outputs["9"]["images"][0]
            else:
                # Fallback to any node with images output
                for node_id, node_out in outputs.items():
                    if "images" in node_out and len(node_out["images"]) > 0:
                        image_info = node_out["images"][0]
                        break
                        
            if not image_info:
                raise RuntimeError(
                    f"ComfyUI execution finished without output images (status={prompt_info.get('status')})."
                )
                
            saved_filename = image_info.get("filename")
            saved_subfolder = image_info.get("subfolder", "")
            saved_type = image_info.get("type", "output")
            break
            
    if not saved_filename:
        raise TimeoutError(f"ComfyUI texture generation timed out after {timeout} seconds.")
        
    # 5. Download the image
    view_url = f"{comfyui_url}/view?filename={urllib.parse.quote(saved_filename)}&subfolder={urllib.parse.quote(saved_subfolder)}&type={urllib.parse.quote(saved_type)}"
    print(f"[ComfyUI] Downloading generated image from {view_url} ...")
    
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    
    try:
        with urllib.request.urlopen(view_url, timeout=30) as response:
            with open(output_path, "wb") as out_file:
                out_file.write(response.read())
    except Exception as e:
        raise IOError(f"Failed to download image from ComfyUI: {e}")
        
    print(f"[ComfyUI] Successfully saved texture to {output_path}")
    return os.path.abspath(output_path)

def upload_image(image_path: str, comfyui_url: str) -> str:
    """Uploads an image to ComfyUI and returns the filename to be used in LoadImage."""
    filename = os.path.basename(image_path)
    
    with open(image_path, "rb") as f:
        img_data = f.read()
        
    boundary = "----WebKitFormBoundaryAntigravity"
    body = []
    body.append(f"--{boundary}".encode('utf-8'))
    body.append(f'Content-Disposition: form-data; name="image"; filename="{filename}"'.encode('utf-8'))
    body.append(b'Content-Type: image/png')
    body.append(b'')
    body.append(img_data)
    body.append(f"--{boundary}--".encode('utf-8'))
    
    payload = b'\r\n'.join(body)
    
    req = urllib.request.Request(
        f"{comfyui_url}/upload/image",
        data=payload,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Content-Length": str(len(payload))
        }
    )
    
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            res = json.loads(response.read().decode('utf-8'))
            return res.get("name", filename)
    except Exception as e:
        raise RuntimeError(f"Failed to upload image to ComfyUI: {e}")

def make_seamless(input_image_path: str, output_path: str) -> str:
    """Queues a seamless texture processing request using comfy/seamless_image_textures.json.
    
    Args:
        input_image_path: Path to the input image file to process.
        output_path: Path where the processed seamless image will be saved.
    """
    comfyui_url = os.getenv("COMFYUI_URL", "http://127.0.0.1:8188").rstrip('/')
    
    # 1. Upload the image to ComfyUI
    input_filename = upload_image(input_image_path, comfyui_url)
    
    # 2. Locate and load the seamless workflow JSON template
    generator_dir = os.path.dirname(os.path.abspath(__file__))
    workspace_dir = os.path.abspath(os.path.join(generator_dir, "..", "..", ".."))
    workflow_path = os.path.join(workspace_dir, "comfy", "seamless_image_textures.json")
    
    if not os.path.exists(workflow_path):
        raise FileNotFoundError(f"Workflow template not found at {workflow_path}")
        
    with open(workflow_path, "r", encoding="utf-8") as f:
        workflow = json.load(f)
        
    # 3. Patch LoadImage node "1"
    if "1" in workflow:
        workflow["1"]["inputs"]["image"] = input_filename
    else:
        raise KeyError("Expected LoadImage node '1' in ComfyUI workflow JSON.")
        
    # 4. Post prompt request to ComfyUI
    payload = json.dumps({"prompt": workflow}).encode("utf-8")
    req = urllib.request.Request(
        f"{comfyui_url}/prompt",
        data=payload,
        headers={"Content-Type": "application/json"}
    )
    
    print(f"[ComfyUI] Connecting to {comfyui_url}/prompt for seamless processing...")
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            res_data = json.loads(response.read().decode("utf-8"))
    except urllib.error.URLError as e:
        raise ConnectionError(f"Could not connect to ComfyUI at {comfyui_url}. Is ComfyUI running? Error: {e}")
        
    prompt_id = res_data.get("prompt_id")
    if not prompt_id:
        raise RuntimeError(f"Failed to queue prompt to ComfyUI. Response: {res_data}")

    global _COMFYUI_VRAM_DIRTY
    _COMFYUI_VRAM_DIRTY = True
    print(f"[ComfyUI] Prompt queued successfully. Prompt ID: {prompt_id}")

    # 5. Poll history endpoint for completion
    poll_interval = 2.0
    timeout = 300.0
    elapsed = 0.0
    
    saved_filename = None
    saved_subfolder = None
    saved_type = None
    
    while elapsed < timeout:
        time.sleep(poll_interval)
        elapsed += poll_interval
        
        history_url = f"{comfyui_url}/history/{prompt_id}"
        req_hist = urllib.request.Request(history_url)
        try:
            with urllib.request.urlopen(req_hist, timeout=10) as response:
                hist_data = json.loads(response.read().decode("utf-8"))
        except Exception as e:
            print(f"[ComfyUI] Warning: Polling history failed: {e}")
            continue
            
        if prompt_id in hist_data:
            prompt_info = hist_data[prompt_id]
            outputs = prompt_info.get("outputs", {})
            
            # Node ID "6" is the "Preview Image - Made Seamless" node
            image_info = None
            if "6" in outputs and "images" in outputs["6"]:
                image_info = outputs["6"]["images"][0]
            else:
                for node_id, node_out in outputs.items():
                    if "images" in node_out and len(node_out["images"]) > 0:
                        image_info = node_out["images"][0]
                        break
                        
            if not image_info:
                raise RuntimeError(
                    f"ComfyUI execution finished without output images (status={prompt_info.get('status')})."
                )
                
            saved_filename = image_info.get("filename")
            saved_subfolder = image_info.get("subfolder", "")
            saved_type = image_info.get("type", "temp")
            break
            
    if not saved_filename:
        raise TimeoutError(f"ComfyUI seamless processing timed out after {timeout} seconds.")
        
    # 6. Download the image
    view_url = f"{comfyui_url}/view?filename={urllib.parse.quote(saved_filename)}&subfolder={urllib.parse.quote(saved_subfolder)}&type={urllib.parse.quote(saved_type)}"
    print(f"[ComfyUI] Downloading generated image from {view_url} ...")
    
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    
    try:
        with urllib.request.urlopen(view_url, timeout=30) as response:
            with open(output_path, "wb") as out_file:
                out_file.write(response.read())
    except Exception as e:
        raise IOError(f"Failed to download image from ComfyUI: {e}")
        
    print(f"[ComfyUI] Successfully saved seamless texture to {output_path}")
    return os.path.abspath(output_path)
