import os
import math
from PIL import Image, ImageFilter, ImageOps, ImageStat

def generate_normal_map(diffuse_path: str, output_path: str, strength: float = 1.5) -> str:
    """Generates a tangent-space normal map from a diffuse image using a Sobel filter.

    Args:
        diffuse_path: Path to the source diffuse image.
        output_path: Path to save the derived normal map.
        strength: Intensity scale of the normal perturbations.

    Returns:
        The absolute path of the generated normal map.
    """
    if not os.path.exists(diffuse_path):
        raise FileNotFoundError(f"Diffuse image not found at {diffuse_path}")

    img = Image.open(diffuse_path)
    gray = ImageOps.grayscale(img)
    width, height = gray.size

    # Sobel X: measures horizontal gradient (right minus left)
    kernel_x = ImageFilter.Kernel(
        (3, 3),
        [-1, 0, 1,
         -2, 0, 2,
         -1, 0, 1],
        scale=8.0 / strength,
        offset=128
    )

    # Sobel Y: measures vertical gradient in UV space (top minus bottom)
    kernel_y = ImageFilter.Kernel(
        (3, 3),
        [ 1,  2,  1,
          0,  0,  0,
         -1, -2, -1],
        scale=8.0 / strength,
        offset=128
    )

    grad_x = gray.filter(kernel_x)
    grad_y = gray.filter(kernel_y)

    pixels_x = grad_x.load()
    pixels_y = grad_y.load()

    normal_img = Image.new("RGB", (width, height))
    pixels_out = normal_img.load()

    for y in range(height):
        for x in range(width):
            # Map [0, 255] to [-1.0, 1.0]
            gx = (pixels_x[x, y] - 128) / 128.0
            gy = (pixels_y[x, y] - 128) / 128.0

            # Calculate nz to ensure the normal is a unit vector
            mag_sq = gx * gx + gy * gy
            if mag_sq >= 1.0:
                nz = 0.0
                mag = math.sqrt(mag_sq)
                nx = gx / mag
                ny = gy / mag
            else:
                nz = math.sqrt(1.0 - mag_sq)
                nx = gx
                ny = gy

            # Map [-1.0, 1.0] back to [0, 255]
            r = int((nx * 127.5) + 128.0)
            g = int((ny * 127.5) + 128.0)
            b = int((nz * 127.5) + 128.0)

            # Ensure strict clamping to 0..255
            pixels_out[x, y] = (
                max(0, min(255, r)),
                max(0, min(255, g)),
                max(0, min(255, b))
            )

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    normal_img.save(output_path)
    return os.path.abspath(output_path)

def generate_roughness_map(diffuse_path: str, output_path: str, invert: bool = True) -> str:
    """Generates a roughness map from a diffuse image by mapping luminance values.

    Args:
        diffuse_path: Path to the source diffuse image.
        output_path: Path to save the derived roughness map.
        invert: If True, brighter areas in diffuse map to lower roughness (shinier).

    Returns:
        The absolute path of the generated roughness map.
    """
    if not os.path.exists(diffuse_path):
        raise FileNotFoundError(f"Diffuse image not found at {diffuse_path}")

    img = Image.open(diffuse_path)
    gray = ImageOps.grayscale(img)
    
    # Optional blur to reduce micro-noise on roughness map
    gray = gray.filter(ImageFilter.GaussianBlur(radius=1.0))

    if invert:
        rough = ImageOps.invert(gray)
    else:
        rough = gray

    # Map roughness to a safe PBR range [0.1, 0.85] (represented as [25, 217] in 8-bit)
    # to avoid unrealistic extremes (perfect mirrors or absolute black bodies)
    pixels = rough.load()
    width, height = rough.size
    
    for y in range(height):
        for x in range(width):
            val = pixels[x, y]
            # Remap [0, 255] -> [25, 217]
            mapped_val = int(25 + (217 - 25) * (val / 255.0))
            pixels[x, y] = max(0, min(255, mapped_val))

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    rough.save(output_path)
    return os.path.abspath(output_path)


def _detect_uniform_frame_margins(
    img: Image.Image,
    max_frame_frac: float = 0.14,
) -> tuple[int, int, int, int]:
    """Detects uniform contrasting border frames (e.g. white gallery margins + drop shadows).

    Returns (left, top, right, bottom) pixel trim widths.
    """
    rgb = img.convert("RGB")
    w, h = rgb.size
    if w < 32 or h < 32:
        return (0, 0, 0, 0)

    inner = rgb.crop((int(w * 0.2), int(h * 0.2), int(w * 0.8), int(h * 0.8)))
    inner_mean = ImageStat.Stat(inner).mean
    pad = max(4, int(round(min(w, h) * 0.015)))

    def _is_frame_strip(strip: Image.Image) -> bool:
        st = ImageStat.Stat(strip)
        if max(st.stddev) > 20.0:
            return False
        dist = math.sqrt(sum((st.mean[i] - inner_mean[i]) ** 2 for i in range(3)))
        return dist >= 45.0

    def _scan_side(dim: int, crop_fn) -> int:
        limit = int(dim * max_frame_frac)
        count = 0
        for i in range(limit):
            if _is_frame_strip(crop_fn(i)):
                count += 1
            else:
                break
        if count > 0:
            cap = int(dim * (max_frame_frac + 0.04))
            return min(cap, count + pad)
        return 0

    left = _scan_side(w, lambda i: rgb.crop((i, 0, i + 1, h)))
    top = _scan_side(h, lambda i: rgb.crop((0, i, w, i + 1)))
    right = _scan_side(w, lambda i: rgb.crop((w - 1 - i, 0, w - i, h)))
    bottom = _scan_side(h, lambda i: rgb.crop((0, h - 1 - i, w, h - i)))
    # Require at least 2 bordered sides so smooth one-sided lighting falloff doesn't false-positive.
    if sum(1 for m in (left, top, right, bottom) if m > 0) < 2:
        return (0, 0, 0, 0)
    return (left, top, right, bottom)


def has_uniform_frame_border(image_path: str, max_frame_frac: float = 0.14) -> bool:
    """Returns True if the image has a uniform contrasting outer frame border."""
    if not os.path.exists(image_path):
        raise FileNotFoundError(f"Image not found at {image_path}")
    with Image.open(image_path) as img:
        return any(m > 0 for m in _detect_uniform_frame_margins(img, max_frame_frac=max_frame_frac))


def trim_border_margin(
    image_path: str,
    border_frac: float = 0.025,
    auto_detect_frame: bool = True,
) -> str:
    """Crops an outer border margin (and detected flat swatch frames) and resizes back."""
    if not os.path.exists(image_path):
        raise FileNotFoundError(f"Image not found at {image_path}")

    img = Image.open(image_path)
    width, height = img.size
    dx = int(round(width * border_frac))
    dy = int(round(height * border_frac))
    left, top, right, bottom = dx, dy, dx, dy
    if auto_detect_frame:
        fl, ft, fr, fb = _detect_uniform_frame_margins(img)
        left = max(left, fl)
        top = max(top, ft)
        right = max(right, fr)
        bottom = max(bottom, fb)
    if (left > 0 or top > 0 or right > 0 or bottom > 0) and (width - left - right) >= 16 and (height - top - bottom) >= 16:
        cropped = img.crop((left, top, width - right, height - bottom))
        resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.LANCZOS)
        resized = cropped.resize((width, height), resample)
        resized.save(image_path)
    return os.path.abspath(image_path)
