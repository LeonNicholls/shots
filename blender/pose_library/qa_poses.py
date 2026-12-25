"""Phase 3: Quantitative QA, pose_catalog.json, and side-by-side contact sheets.

Compares Blender verification renders (qa/renders/*.png + *.proj.json) against the
source studio mannequin WebPs and rtmlib 2D keypoints.

Run inside blender/pose_library/.venv:
    blender/pose_library/.venv/bin/python blender/pose_library/qa_poses.py
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent
DEFAULT_MANIFEST = SCRIPT_DIR / "pilot_manifest.json"
EXTRACTED_DIR = SCRIPT_DIR / "extracted"
PRESETS_DIR = SCRIPT_DIR / "presets"
RENDERS_DIR = SCRIPT_DIR / "qa" / "renders"
QA_DIR = SCRIPT_DIR / "qa"
CATALOG_PATH = SCRIPT_DIR / "pose_catalog.json"

VIEW_ORDER = ("front", "three_quarter", "side")
UPPER_COMPARE_JOINTS = (
    "l_shoulder", "r_shoulder", "l_elbow", "r_elbow", "l_wrist", "r_wrist",
    "nose", "l_ear", "r_ear",
)
FULL_COMPARE_JOINTS = UPPER_COMPARE_JOINTS + (
    "l_hip", "r_hip", "l_knee", "r_knee", "l_ankle", "r_ankle",
)


def _fg_mask(img_bgr: np.ndarray, thresh: int = 244) -> np.ndarray:
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    mask = (gray < thresh).astype(np.uint8)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    return mask


def _aligned_bbox_iou(src_mask: np.ndarray, ren_mask: np.ndarray, crop_top_frac: float | None = None) -> float:
    """Align two foreground masks via tight bbox crop + resize into a common canvas and compute IoU."""
    def _crop_norm(m: np.ndarray) -> np.ndarray | None:
        ys, xs = np.where(m > 0)
        if len(xs) < 40:
            return None
        x0, x1 = int(xs.min()), int(xs.max())
        y0, y1 = int(ys.min()), int(ys.max())
        crop = m[y0 : y1 + 1, x0 : x1 + 1]
        if crop_top_frac is not None:
            ch = max(10, int(crop.shape[0] * crop_top_frac))
            crop = crop[:ch, :]
        # Pad into square canvas preserving aspect ratio!
        ch, cw = crop.shape
        side = max(ch, cw, 1)
        canvas = np.zeros((side, side), dtype=np.uint8)
        oy = (side - ch) // 2
        ox = (side - cw) // 2
        canvas[oy : oy + ch, ox : ox + cw] = crop
        return cv2.resize(canvas, (192, 192), interpolation=cv2.INTER_NEAREST)

    c1 = _crop_norm(src_mask)
    c2 = _crop_norm(ren_mask)
    if c1 is None or c2 is None:
        return 0.0
    inter = int(np.sum((c1 > 0) & (c2 > 0)))
    union = int(np.sum((c1 > 0) | (c2 > 0)))
    return float(inter) / float(max(1, union))


def _aligned_kp_error(
    src_j2d: dict[str, list[float]],
    src_sc: dict[str, float],
    ren_j2d: dict[str, list[float]],
    joint_names: tuple[str, ...],
) -> float:
    """Similarity-aligned (scale + translation) RMS 2D keypoint error normalized by torso height."""
    pts_s, pts_r = [], []
    for jn in joint_names:
        if jn not in src_j2d or jn not in ren_j2d:
            continue
        if float(src_sc.get(jn, 0.0)) < 1.5:
            continue
        pts_s.append(src_j2d[jn])
        pts_r.append(ren_j2d[jn])
    if len(pts_s) < 4:
        return 1.0
    s_arr = np.asarray(pts_s, dtype=np.float64)
    r_arr = np.asarray(pts_r, dtype=np.float64)
    s_ctr = np.mean(s_arr, axis=0)
    r_ctr = np.mean(r_arr, axis=0)
    sc_s = float(np.sqrt(np.mean(np.sum((s_arr - s_ctr) ** 2, axis=1))))
    sc_r = float(np.sqrt(np.mean(np.sum((r_arr - r_ctr) ** 2, axis=1))))
    if sc_s < 1e-3 or sc_r < 1e-3:
        return 1.0
    s_n = (s_arr - s_ctr) / sc_s
    r_n = (r_arr - r_ctr) / sc_r
    rms = float(np.sqrt(np.mean(np.sum((s_n - r_n) ** 2, axis=1))))
    # Convert from RMS-spread units (~1.5x torso height) roughly to torso-height fraction
    return round(rms * 0.65, 5)


def _classify(
    kp_err: float,
    mean_iou: float,
    iou_side: float,
    chair_detected: bool,
    health: dict[str, Any],
    base_posture: str,
    reproj_rms_norm: float = 1.0,
) -> tuple[str, list[str]]:
    reasons: list[str] = []
    if health.get("has_nan"):
        return "rejected", ["nan_joints"]
    if float(health.get("roundtrip_max_err_m", 0.0)) > 0.01:
        reasons.append("roundtrip_drift")
    max_wrist_err = max(float(health.get("wrist_err_l_m", 0.0)), float(health.get("wrist_err_r_m", 0.0)))
    if max_wrist_err > 0.08:
        reasons.append(f"detached_wrist_{max_wrist_err:.2f}m")
    if base_posture in ("standing", "kneeling", "lying") and abs(float(health.get("min_mesh_z_m", 0.0))) > 0.03:
        reasons.append("grounding_offset")

    if chair_detected:
        reasons.append("chair_in_source")
    if iou_side < 0.55 and not chair_detected:
        reasons.append("side_iou_low")

    max_pen = float(health.get("max_penetration_m", 0.0))
    pen_count = int(health.get("penetrating_samples", 0))
    max_wbend = float(health.get("max_wrist_bend_deg", 0.0))
    if max_pen > 0.030 or pen_count >= 4:
        reasons.append("body_penetration")
    elif max_pen > 0.012 or pen_count >= 1:
        reasons.append("minor_penetration")
    if max_wbend > 60.0:
        reasons.append("unnatural_wrist")

    floor_pose_ok = kp_err <= 0.28 and mean_iou >= 0.52 and reproj_rms_norm <= 0.18
    if (
        "roundtrip_drift" in reasons
        or "body_penetration" in reasons
        or max_wrist_err > 0.14
        or (kp_err > 0.24 and not floor_pose_ok)
    ):
        if kp_err > 0.24 and "high_keypoint_error" not in reasons:
            reasons.append("high_keypoint_error")
        return "rejected", reasons

    if kp_err <= 0.14 and (mean_iou >= 0.72 or (chair_detected and kp_err <= 0.12)):
        blocking = (
            "minor_penetration",
            "unnatural_wrist",
            "grounding_offset",
        )
        if not any(r.startswith("detached_wrist") or r in blocking for r in reasons):
            return "verified", reasons

    if kp_err <= 0.24 or mean_iou >= 0.58 or floor_pose_ok:
        return "needs_review", reasons or ["moderate_alignment_gap"]

    return "rejected", reasons or ["high_keypoint_error"]


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _render_contact_sheets(
    rows: list[dict[str, Any]],
    per_page: int = 10,
    sheet_prefix: str = "pilot_contact_sheet",
) -> list[str]:
    QA_DIR.mkdir(parents=True, exist_ok=True)
    # Remove stale pages for this prefix
    for old in QA_DIR.glob(f"{sheet_prefix}_p*.png"):
        old.unlink()

    thumb_w, thumb_h = 180, 240
    label_w = 290
    pad = 8
    header_h = 36
    row_h = thumb_h + pad
    cols = 6  # src_f, ren_f, src_34, ren_34, src_s, ren_s
    sheet_w = label_w + cols * (thumb_w + pad) + pad

    font_title = _load_font(15)
    font_small = _load_font(12)
    font_hdr = _load_font(14)

    status_colors = {
        "verified": (34, 139, 34),
        "needs_review": (204, 136, 0),
        "rejected": (190, 38, 38),
    }

    written: list[str] = []
    n_pages = max(1, math.ceil(len(rows) / per_page))
    for p_idx in range(n_pages):
        chunk = rows[p_idx * per_page : (p_idx + 1) * per_page]
        sheet_h = header_h + len(chunk) * row_h + pad
        canvas = Image.new("RGB", (sheet_w, sheet_h), (245, 246, 248))
        draw = ImageDraw.Draw(canvas)

        headers = ["Src Front", "Ren Front", "Src 3/4", "Ren 3/4", "Src Side", "Ren Side"]
        draw.text((pad, 10), f"Pose Pilot QA — Page {p_idx + 1}/{n_pages}", fill=(25, 25, 30), font=font_hdr)
        for ci, htxt in enumerate(headers):
            x = label_w + ci * (thumb_w + pad)
            draw.text((x + 48, 10), htxt, fill=(40, 40, 50), font=font_hdr)

        for ri, row in enumerate(chunk):
            y = header_h + ri * row_h
            # Alternating subtle background
            if ri % 2 == 1:
                draw.rectangle((0, y - 2, sheet_w, y + thumb_h + 2), fill=(236, 238, 242))

            st = row["qa_status"]
            scol = status_colors.get(st, (90, 90, 90))
            draw.rectangle((pad, y + 6, pad + 14, y + 20), fill=scol)
            draw.text((pad + 20, y + 4), row["pose_id"], fill=(20, 20, 25), font=font_title)
            draw.text((pad + 20, y + 28), f"{st.upper()} ({row['layer']}, {row['base_posture']})", fill=scol, font=font_small)
            m = row["metrics"]
            lines = [
                f"kp_err: {m['kp_err_norm']:.3f}  reproj: {m['reproj_rms_norm']:.3f}",
                f"IoU F:{m['iou_front']:.2f}  3/4:{m['iou_34']:.2f}  S:{m['iou_side']:.2f}",
                f"wrist err: L={m['wrist_err_l_m']:.3f} R={m['wrist_err_r_m']:.3f}m",
                f"pen:{m['max_penetration_m']*100:.1f}cm({m['penetrating_samples']}) wbend:{m['max_wrist_bend_deg']:.0f}deg",
                f"flags: {', '.join(row['qa_reasons'][:3]) or 'none'}",
            ]
            for li, ltxt in enumerate(lines):
                draw.text((pad + 20, y + 52 + li * 20), ltxt, fill=(55, 55, 65), font=font_small)

            # Paste 6 thumbnails
            pairs = [
                (row["_src_paths"]["front"], row["_ren_paths"]["front"]),
                (row["_src_paths"]["three_quarter"], row["_ren_paths"]["three_quarter"]),
                (row["_src_paths"]["side"], row["_ren_paths"]["side"]),
            ]
            col_i = 0
            for src_p, ren_p in pairs:
                for pth in (src_p, ren_p):
                    x = label_w + col_i * (thumb_w + pad)
                    try:
                        im = Image.open(pth).convert("RGB").resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
                        canvas.paste(im, (x, y))
                        draw.rectangle((x, y, x + thumb_w - 1, y + thumb_h - 1), outline=(200, 204, 212))
                    except Exception:
                        draw.rectangle((x, y, x + thumb_w - 1, y + thumb_h - 1), fill=(220, 180, 180))
                    col_i += 1

        out_path = QA_DIR / f"{sheet_prefix}_p{p_idx + 1}.png"
        canvas.save(out_path)
        written.append(f"blender/pose_library/qa/{out_path.name}")
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description="Quantitative QA and contact sheet generation for solved poses.")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--sheet-prefix", type=str, default="pilot_contact_sheet")
    parser.add_argument("--prune-rejected", action="store_true", help="Exclude rejected poses from catalog and unlink their preset JSONs.")
    args = parser.parse_args()

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    catalog_entries: list[dict[str, Any]] = []
    sheet_rows: list[dict[str, Any]] = []
    pruned_ids: list[str] = []
    counts = {"verified": 0, "needs_review": 0, "rejected": 0}

    for entry in manifest:
        pid = entry["pose_id"]
        ext = json.loads((EXTRACTED_DIR / f"{pid}.3d.json").read_text(encoding="utf-8"))
        preset_path = PRESETS_DIR / f"{pid}.json"
        if not preset_path.is_file():
            pruned_ids.append(pid)
            continue
        preset = json.loads(preset_path.read_text(encoding="utf-8"))
        proj = json.loads((RENDERS_DIR / f"{pid}.proj.json").read_text(encoding="utf-8"))
        health = proj["health"]

        joint_names = UPPER_COMPARE_JOINTS if entry["layer"] == "upper_body" else FULL_COMPARE_JOINTS
        ious: dict[str, float] = {}
        kp_errs: dict[str, float] = {}
        src_paths: dict[str, Path] = {}
        ren_paths: dict[str, Path] = {}

        for vk in VIEW_ORDER:
            sp = REPO_ROOT / entry["views"][vk]
            rp = REPO_ROOT / proj["views"][vk]["render_path"]
            src_paths[vk] = sp
            ren_paths[vk] = rp
            src_img = cv2.imread(str(sp))
            ren_img = cv2.imread(str(rp))
            src_m = _fg_mask(src_img, thresh=242)
            ren_m = _fg_mask(ren_img, thresh=248)
            ious[vk] = round(_aligned_bbox_iou(src_m, ren_m), 4)
            kp_errs[vk] = _aligned_kp_error(
                ext["views"][vk]["joints_2d"],
                ext["views"][vk]["scores_2d"],
                proj["views"][vk]["joints_2d"],
                joint_names,
            )

        mean_iou = round(float(np.mean([ious[vk] for vk in VIEW_ORDER])), 4)
        mean_kp_err = round(float(np.mean([kp_errs[vk] for vk in VIEW_ORDER])), 5)
        chair_detected = bool(ext.get("chair_detected", False))

        status, reasons = _classify(
            kp_err=mean_kp_err,
            mean_iou=mean_iou,
            iou_side=ious["side"],
            chair_detected=chair_detected,
            health=health,
            base_posture=entry["base_posture"],
            reproj_rms_norm=float(ext["fit_metrics"]["reproj_rms_norm"]),
        )
        if args.prune_rejected and status == "rejected":
            pruned_ids.append(pid)
            if preset_path.is_file():
                preset_path.unlink()
            continue

        counts[status] += 1

        metrics = {
            "kp_err_norm": mean_kp_err,
            "kp_err_by_view": kp_errs,
            "reproj_rms_norm": ext["fit_metrics"]["reproj_rms_norm"],
            "max_bone_dev_pct": ext["fit_metrics"]["max_bone_dev_pct"],
            "iou_front": ious["front"],
            "iou_34": ious["three_quarter"],
            "iou_side": ious["side"],
            "mean_iou": mean_iou,
            "chair_detected": chair_detected,
            "wrist_err_l_m": health["wrist_err_l_m"],
            "wrist_err_r_m": health["wrist_err_r_m"],
            "max_penetration_m": health.get("max_penetration_m", 0.0),
            "penetrating_samples": health.get("penetrating_samples", 0),
            "max_wrist_bend_deg": health.get("max_wrist_bend_deg", 0.0),
            "max_wrist_twist_deg": health.get("max_wrist_twist_deg", 0.0),
            "min_mesh_z_m": health["min_mesh_z_m"],
            "roundtrip_max_err_m": health["roundtrip_max_err_m"],
        }

        cat_entry = {
            "pose_id": pid,
            "stem": entry["stem"],
            "preset_path": f"blender/pose_library/presets/{pid}.json",
            "layer": entry["layer"],
            "base_posture": entry["base_posture"],
            "category": entry["category"],
            "title": entry["title"],
            "description": entry["description"],
            "tags": preset.get("tags", entry.get("tags", [])),
            "camera_rig": ext.get("camera_rig"),
            "hip_z": preset.get("hip_z"),
            "seat_height_m": preset.get("seat_height_m"),
            "qa_status": status,
            "qa_reasons": reasons,
            "metrics": metrics,
        }
        catalog_entries.append(cat_entry)

        row = dict(cat_entry)
        row["_src_paths"] = src_paths
        row["_ren_paths"] = ren_paths
        sheet_rows.append(row)

    sheets = _render_contact_sheets(sheet_rows, per_page=10, sheet_prefix=args.sheet_prefix)
    catalog = {
        "schema_version": 1,
        "canonical_rig": "standing_neutral_01.blend",
        "total_poses": len(catalog_entries),
        "counts": counts,
        "contact_sheets": sheets,
        **({"pruned_rejected_ids": sorted(pruned_ids)} if args.prune_rejected else {}),
        "poses": catalog_entries,
    }
    CATALOG_PATH.write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")

    print(f"QA Summary: {counts} (pruned={len(pruned_ids)}) -> {CATALOG_PATH}")
    print(f"Contact sheets: {sheets}")
    for e in catalog_entries:
        m = e["metrics"]
        print(
            f"  {e['pose_id']:36s} {e['qa_status']:12s} "
            f"kp={m['kp_err_norm']:.3f} IoU=({m['iou_front']:.2f},{m['iou_34']:.2f},{m['iou_side']:.2f}) "
            f"pen={m['max_penetration_m']*100:.1f}cm({m['penetrating_samples']}) wb={m['max_wrist_bend_deg']:.0f}d "
            f"flags={e['qa_reasons']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
