"""Canonical character face fixer using InsightFace InSwapper + Forge CodeFormer."""

import argparse
import base64
import io
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import cv2
import numpy as np
from insightface.app import FaceAnalysis
from insightface.model_zoo import get_model
from PIL import Image, ImageDraw, ImageFilter, ImageOps

DEFAULT_CONFIG = Path(__file__).resolve().parent / "face_canon_refs.json"


def img_to_b64(img: Image.Image) -> str:
    """Encode PIL Image as base64 PNG string."""
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def post_json(url: str, path: str, data: dict, timeout: int = 180) -> dict:
    """POST JSON payload to Forge WebUI API."""
    req = urllib.request.Request(
        f"{url.rstrip('/')}{path}",
        data=json.dumps(data).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise RuntimeError(
            f"Forge API unavailable at {url}. Start D:\\stable-diffusion-webui-forge\\webui-user.bat or pass --no-codeformer."
        ) from exc


def read_bgr(path: Path) -> np.ndarray:
    """Read image with EXIF orientation normalized as BGR numpy array."""
    pil = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    return cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)


def save_output_bgr(bgr: np.ndarray, out_path: Path, resize_1280x720: bool = False, webp_quality: int = 88) -> None:
    """Save BGR array to PNG or WebP with optional 1280x720 fit/resize."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pil = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    if resize_1280x720 and pil.size != (1280, 720):
        pil = pil.resize((1280, 720), Image.Resampling.LANCZOS)
    ext = out_path.suffix.lower()
    if ext == ".webp":
        pil.save(out_path, format="WEBP", quality=webp_quality, method=6)
    elif ext in {".jpg", ".jpeg"}:
        pil.save(out_path, format="JPEG", quality=92)
    else:
        pil.save(out_path, format="PNG")


def load_config(config_path: Path) -> dict:
    """Load JSON configuration for canonical face references."""
    return json.loads(config_path.read_text(encoding="utf-8"))


def init_app(cfg: dict) -> FaceAnalysis:
    """Initialize CPU InsightFace buffalo_l analyzer."""
    app = FaceAnalysis(
        name="buffalo_l",
        root=cfg["insightface_root"],
        providers=["CPUExecutionProvider"],
    )
    app.prepare(ctx_id=-1, det_size=(640, 640))
    return app


def detect_faces_robust(app: FaceAnalysis, bgr: np.ndarray):
    """Detect faces, falling back to grey-padded detection for macro portraits."""
    faces = app.get(bgr)
    if faces:
        return faces, 0
    h, w = bgr.shape[:2]
    pad = int(max(h, w) * 0.35)
    padded = cv2.copyMakeBorder(bgr, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=(128, 128, 128))
    faces = app.get(padded)
    for f in faces:
        f.bbox = np.array(
            [f.bbox[0] - pad, f.bbox[1] - pad, f.bbox[2] - pad, f.bbox[3] - pad],
            dtype=np.float32,
        )
        if hasattr(f, "kps") and f.kps is not None:
            f.kps = f.kps - pad
    return faces, pad


def build_source_face(app: FaceAnalysis, ref_paths: list[str]):
    """Build averaged multi-angle canonical source Face object."""
    embs = []
    template = None
    for p_str in ref_paths:
        p = Path(p_str)
        if not p.exists():
            raise FileNotFoundError(f"Canonical reference missing: {p}")
        faces, _ = detect_faces_robust(app, read_bgr(p))
        if not faces:
            raise RuntimeError(f"No face detected in canonical reference: {p}")
        faces.sort(key=lambda f: float((f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1])), reverse=True)
        emb = faces[0].embedding.astype("float32")
        emb /= np.linalg.norm(emb)
        embs.append(emb)
        if template is None:
            template = faces[0]
    mean_emb = np.mean(embs, axis=0).astype("float32")
    mean_emb /= np.linalg.norm(mean_emb)
    template["embedding"] = mean_emb
    return template, mean_emb


def pick_target_face(faces, pick: str = "largest", bbox=None):
    """Select target face by explicit bbox, position (left/right), or area."""
    if not faces:
        return None
    if bbox is not None:
        fx, fy, fw, fh = bbox
        cx, cy = fx + fw * 0.5, fy + fh * 0.5
        return min(
            faces,
            key=lambda f: ((f.bbox[0] + f.bbox[2]) * 0.5 - cx) ** 2 + ((f.bbox[1] + f.bbox[3]) * 0.5 - cy) ** 2,
        )
    if pick == "left":
        return min(faces, key=lambda f: float(f.bbox[0] + f.bbox[2]) * 0.5)
    if pick == "right":
        return max(faces, key=lambda f: float(f.bbox[0] + f.bbox[2]) * 0.5)
    return max(faces, key=lambda f: float((f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1])))


def apply_codeformer_masked(
    bgr: np.ndarray,
    face_bbox,
    forge_url: str,
    cf_vis: float,
    cf_weight: float,
) -> np.ndarray:
    """Restore face sharpness on 2.4x crop via Forge CodeFormer and blend back with elliptical mask."""
    pil = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    w, h = pil.size
    x1, y1, x2, y2 = [float(v) for v in face_bbox]
    fw, fh = max(1.0, x2 - x1), max(1.0, y2 - y1)
    side = max(128, min(int(round(max(fw, fh) * 2.4)), w, h))
    cx, cy = (x1 + x2) * 0.5, (y1 + y2) * 0.5
    left = max(0, min(int(round(cx - side * 0.5)), w - side))
    top = max(0, min(int(round(cy - side * 0.5)), h - side))

    crop = pil.crop((left, top, left + side, top + side))
    payload = {
        "resize_mode": 0,
        "upscaling_resize": 1,
        "codeformer_visibility": float(cf_vis),
        "codeformer_weight": float(cf_weight),
        "gfpgan_visibility": 0.0,
        "image": img_to_b64(crop),
    }
    res = post_json(forge_url, "/sdapi/v1/extra-single-image", payload)
    restored = Image.open(io.BytesIO(base64.b64decode(res["image"]))).convert("RGB")
    if restored.size != (side, side):
        restored = restored.resize((side, side), Image.Resampling.LANCZOS)

    mask = Image.new("L", (side, side), 0)
    rx, ry = fw * 0.58, fh * 0.62
    cxl, cyl = cx - left, cy - top
    ImageDraw.Draw(mask).ellipse((cxl - rx, cyl - ry, cxl + rx, cyl + ry), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(radius=max(6, int(round(side * 0.05)))))

    comp = pil.copy()
    comp.paste(restored, (left, top), mask)
    return cv2.cvtColor(np.array(comp), cv2.COLOR_RGB2BGR)


def cos_sim(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    """Compute cosine similarity between two embeddings."""
    a = vec_a.astype("float32")
    b = vec_b.astype("float32")
    a /= max(1e-8, float(np.linalg.norm(a)))
    b /= max(1e-8, float(np.linalg.norm(b)))
    return float(np.dot(a, b))


def process_one(
    app: FaceAnalysis,
    swapper,
    cfg: dict,
    char_cache: dict,
    in_path: Path,
    out_path: Path,
    swaps: list[dict],
    cf_vis: float,
    cf_weight: float,
    use_codeformer: bool,
    resize_1280x720: bool,
    webp_quality: int,
) -> None:
    """Apply canonical face swaps and CodeFormer restoration to a single image."""
    bgr = read_bgr(in_path)
    for step in swaps:
        char = step["char"]
        if char not in char_cache:
            char_cache[char] = build_source_face(app, cfg["characters"][char])
        src_face, ref_emb = char_cache[char]

        faces, _ = detect_faces_robust(app, bgr)
        bbox = step.get("bbox")
        pick = step.get("pick", "closest" if bbox is not None else "largest")
        t_face = pick_target_face(faces, pick=pick, bbox=bbox)
        if t_face is None:
            raise RuntimeError(f"No target face found in {in_path} for '{char}'")

        sim_before = cos_sim(ref_emb, t_face.embedding)
        t_bbox = [float(v) for v in t_face.bbox]
        bgr = swapper.get(bgr, t_face, src_face, paste_back=True)

        if use_codeformer:
            bgr = apply_codeformer_masked(bgr, t_bbox, cfg["forge_url"], cf_vis, cf_weight)

        # Measure after-swap similarity nearest to original face box
        faces_after, _ = detect_faces_robust(app, bgr)
        bx, by, bx2, by2 = t_bbox
        t_after = pick_target_face(faces_after, pick="closest", bbox=(bx, by, bx2 - bx, by2 - by))
        sim_after = cos_sim(ref_emb, t_after.embedding) if t_after is not None else float("nan")
        print(f"{in_path.name} [{char}]: sim {sim_before:.3f} -> {sim_after:.3f}", flush=True)

    save_output_bgr(bgr, out_path, resize_1280x720=resize_1280x720, webp_quality=webp_quality)
    print(f"SAVED: {out_path}", flush=True)


def list_chars(cfg: dict, app: FaceAnalysis) -> int:
    """Validate all configured character references and print readiness table."""
    ok_all = True
    for name, paths in cfg["characters"].items():
        statuses = []
        valid_count = 0
        for p_str in paths:
            p = Path(p_str)
            if not p.exists():
                statuses.append(f"MISSING({p.name})")
                ok_all = False
                continue
            faces, _ = detect_faces_robust(app, read_bgr(p))
            if not faces:
                statuses.append(f"NO_FACE({p.name})")
                ok_all = False
                continue
            valid_count += 1
            statuses.append(f"OK({p.name})")
        state = "OK" if valid_count == len(paths) and valid_count > 0 else "ERR"
        print(f"{state:4s} {name:10s} [{valid_count}/{len(paths)}]: {', '.join(statuses)}")
    return 0 if ok_all else 1


def parse_bbox(raw: str):
    """Parse comma-separated x,y,w,h bounding box."""
    parts = [float(v.strip()) for v in raw.split(",")]
    if len(parts) != 4:
        raise ValueError("--bbox must be 4 comma-separated numbers: x,y,w,h")
    return tuple(parts)


def main() -> int:
    parser = argparse.ArgumentParser(description="Canonical character face swap + CodeFormer fixer.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--list-chars", action="store_true", help="Check and list configured character refs.")
    parser.add_argument("--input", type=Path, help="Input image path.")
    parser.add_argument("--output", type=Path, help="Output image path (.webp or .png).")
    parser.add_argument("--char", type=str, help="Character key from face_canon_refs.json.")
    parser.add_argument("--bbox", type=str, help="Optional hint bbox x,y,w,h.")
    parser.add_argument("--pick", choices=["largest", "left", "right", "closest"], default="largest")
    parser.add_argument("--batch", type=Path, help="JSON batch file of swap jobs.")
    parser.add_argument("--cf-vis", type=float, default=None)
    parser.add_argument("--cf-weight", type=float, default=None)
    parser.add_argument("--no-codeformer", action="store_true")
    parser.add_argument("--resize-1280x720", action="store_true")
    parser.add_argument("--webp-quality", type=int, default=88)
    args = parser.parse_args()

    cfg = load_config(args.config)
    app = init_app(cfg)

    if args.list_chars:
        return list_chars(cfg, app)

    swapper = get_model(cfg["swapper_model"], providers=["CPUExecutionProvider"])
    cf_vis = cfg["codeformer_visibility"] if args.cf_vis is None else args.cf_vis
    cf_weight = cfg["codeformer_weight"] if args.cf_weight is None else args.cf_weight
    use_cf = not args.no_codeformer
    char_cache = {}

    if args.batch:
        jobs = json.loads(args.batch.read_text(encoding="utf-8"))
        for job in jobs:
            process_one(
                app,
                swapper,
                cfg,
                char_cache,
                Path(job["input"]),
                Path(job["output"]),
                job["swaps"],
                cf_vis=job.get("cf_vis", cf_vis),
                cf_weight=job.get("cf_weight", cf_weight),
                use_codeformer=job.get("use_codeformer", use_cf),
                resize_1280x720=job.get("resize_1280x720", args.resize_1280x720),
                webp_quality=job.get("webp_quality", args.webp_quality),
            )
        return 0

    if not args.input or not args.output or not args.char:
        parser.error("Provide --list-chars, --batch <file>, or (--input, --output, --char).")

    bbox = parse_bbox(args.bbox) if args.bbox else None
    process_one(
        app,
        swapper,
        cfg,
        char_cache,
        args.input,
        args.output,
        [{"char": args.char, "bbox": bbox, "pick": args.pick}],
        cf_vis=cf_vis,
        cf_weight=cf_weight,
        use_codeformer=use_cf,
        resize_1280x720=args.resize_1280x720,
        webp_quality=args.webp_quality,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
