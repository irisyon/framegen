"""
FrameGen Server — FastAPI bridge between the React canvas and ComfyUI.

Endpoints
---------
GET  /api/health              — ping ComfyUI, return connection status
POST /api/upload              — receive a file from the canvas, proxy image files to ComfyUI
POST /api/pipeline/run        — receive the graph JSON, start async execution, return run_id
WS   /ws/{run_id}             — stream execution progress back to the canvas
GET  /api/file/{filename}     — serve uploaded files back to the canvas (for previews)
"""

import asyncio
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from collections import defaultdict, deque
from pathlib import Path

# Disable HuggingFace XET/CAS storage protocol — causes read timeouts on large files
os.environ.setdefault('HF_HUB_DISABLE_XET', '1')

from PIL import Image as PILImage, ImageDraw as PILImageDraw
import math as _math
try:
    from rembg import remove as rembg_remove
    _REMBG_AVAILABLE = True
except (ImportError, SystemExit):
    _REMBG_AVAILABLE = False

import httpx
import uvicorn
from fastapi import Body, FastAPI, File, Form, Query, UploadFile, WebSocket, WebSocketDisconnect

# ── EVAL BLOCK — post-generation image evaluator (removable) ─────────────────
# Delete this try/except block AND the _eval_hook call in _execute_pipeline
# to fully remove the evaluator. eval_service.py can be deleted too.
try:
    import eval_service as _eval
    _EVAL_ENABLED = True
    print("[eval] eval_service loaded — BLIP models will download on first use")
except Exception as _eval_import_err:
    _EVAL_ENABLED = False
    print(f"[eval] eval_service unavailable ({_eval_import_err}) — skipping post-gen evaluation")
# ── END EVAL BLOCK ────────────────────────────────────────────────────────────

# ── LLM BLOCK — local Gemma 3 via Ollama (removable) ─────────────────────────
# Requires: brew install ollama && ollama serve && ollama pull gemma3
# Falls back silently when Ollama is not running.
# Delete this block AND the llm calls in _execute_pipeline to fully remove.
try:
    import llm_service as _llm
    _LLM_ENABLED = True
    print("[llm] llm_service loaded — Gemma 3 via Ollama (connects on first use)")
except Exception as _llm_import_err:
    _LLM_ENABLED = False
    print(f"[llm] llm_service unavailable ({_llm_import_err}) — skipping LLM enrichment")
# ── END LLM BLOCK ─────────────────────────────────────────────────────────────
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

# Pipeline server's own public URL — used to rewrite ComfyUI image URLs through our proxy
# so the browser never makes direct requests to ComfyUI (avoids CORS errors).
_PIPELINE_BASE = os.environ.get("PIPELINE_SERVER_URL", "http://127.0.0.1:8765")

# ── ComfyUI path detection ────────────────────────────────────────────────────

def _detect_comfy_path() -> str | None:
    """Try to find the ComfyUI installation directory automatically."""
    candidates = [
        Path(os.environ.get("COMFY_PATH", "")),
        Path.home() / "ComfyUI",
        Path.home() / "Desktop" / "ComfyUI",
        Path.home() / "Documents" / "ComfyUI",
        Path("/opt/ComfyUI"),
        Path("/workspace/ComfyUI"),
        Path("/content/ComfyUI"),  # Google Colab
    ]
    # Try to find from a running ComfyUI process (macOS/Linux)
    try:
        result = subprocess.run(
            ["pgrep", "-f", "main.py"], capture_output=True, text=True, timeout=2
        )
        for pid in result.stdout.strip().split("\n"):
            pid = pid.strip()
            if not pid:
                continue
            cwd_path = Path(f"/proc/{pid}/cwd")
            if cwd_path.exists():
                candidates.insert(0, Path(os.readlink(cwd_path)))
    except Exception:
        pass
    for p in candidates:
        if _is_comfy_path(p):
            return str(p)
    return None


def _is_comfy_path(p: Path) -> bool:
    """Accept any directory that looks like a ComfyUI root."""
    if not p or not p.exists():
        return False
    return (
        (p / "models").exists()
        or (p / "custom_nodes").exists()
        or (p / "main.py").exists()
    )

_comfy_base_path: str | None = _detect_comfy_path()

# ── Setup requirements catalogue ──────────────────────────────────────────────

REQUIREMENTS = [
    {
        "id": "juggernaut_xl",
        "label": "Juggernaut XL v9 — default checkpoint",
        "desc": "Required for all generation stages. 7.3 GB — download once and all stages work.",
        "stage": "concept",
        "type": "model",
        "models": [
            {
                "name": "Juggernaut-XL_v9.safetensors",
                "subdir": "models/checkpoints",
                "url": "https://huggingface.co/RunDiffusion/Juggernaut-XL-v9/resolve/main/Juggernaut-XL_v9_RunDiffusionPhoto_v2.safetensors",
                "size_mb": 7300,
            }
        ],
    },
    {
        "id": "controlnet_aux",
        "label": "ControlNet Aux Preprocessors",
        "desc": "DWPose, DepthAnything, Canny — required for the Layout stage",
        "stage": "layout",
        "type": "custom_node",
        "repo": "https://github.com/Fannovel16/comfyui_controlnet_aux",
        "dir_name": "comfyui_controlnet_aux",
        "check_node": "DWPreprocessor",
    },
    {
        "id": "controlnet_openpose",
        "label": "ControlNet OpenPose model",
        "desc": "Pose conditioning for Layout stage",
        "stage": "layout",
        "type": "model",
        "models": [{"name": "control_v11p_sd15_openpose.pth", "subdir": "models/controlnet",
                    "url": "https://huggingface.co/lllyasviel/ControlNet-v1-1/resolve/main/control_v11p_sd15_openpose.pth"}],
    },
    {
        "id": "controlnet_depth",
        "label": "ControlNet Depth model",
        "desc": "Depth conditioning for Layout stage",
        "stage": "layout",
        "type": "model",
        "models": [{"name": "control_v11f1p_sd15_depth.pth", "subdir": "models/controlnet",
                    "url": "https://huggingface.co/lllyasviel/ControlNet-v1-1/resolve/main/control_v11f1p_sd15_depth.pth"}],
    },
    {
        "id": "controlnet_canny",
        "label": "ControlNet Canny model",
        "desc": "Edge/sketch conditioning for Layout stage",
        "stage": "layout",
        "type": "model",
        "models": [{"name": "control_v11p_sd15_canny.pth", "subdir": "models/controlnet",
                    "url": "https://huggingface.co/lllyasviel/ControlNet-v1-1/resolve/main/control_v11p_sd15_canny.pth"}],
    },
    {
        "id": "facerestore",
        "label": "Face Restore (comfyui-facerestore)",
        "desc": "GFPGAN / CodeFormer face restoration — required for Refine (Face Restore method)",
        "stage": "refine",
        "type": "custom_node",
        "repo": "https://github.com/ltdrdata/ComfyUI-facerestore",
        "dir_name": "ComfyUI-facerestore",
        "check_node": "FaceRestoreCFWithModel",
        "models": [
            {"name": "GFPGANv1.4.pth", "subdir": "models/facerestore_models",
             "url": "https://github.com/TencentARC/GFPGAN/releases/download/v1.3.4/GFPGANv1.4.pth"},
            {"name": "codeformer.pth",  "subdir": "models/facerestore_models",
             "url": "https://github.com/sczhou/CodeFormer/releases/download/v0.1.0/codeformer.pth"},
        ],
    },
    {
        "id": "impact_pack",
        "label": "ComfyUI Impact Pack",
        "desc": "ADetailer face/hand detection — required for Refine (ADetailer method)",
        "stage": "refine",
        "type": "custom_node",
        "repo": "https://github.com/ltdrdata/ComfyUI-Impact-Pack",
        "dir_name": "ComfyUI-Impact-Pack",
        "check_node": "UltralyticsDetectorProvider",
        "models": [
            {"name": "face_yolov8n.pt", "subdir": "models/ultralytics/bbox",
             "url": "https://huggingface.co/Bingsu/adetailer/resolve/main/face_yolov8n.pt"},
            {"name": "hand_yolov8n.pt", "subdir": "models/ultralytics/bbox",
             "url": "https://huggingface.co/Bingsu/adetailer/resolve/main/hand_yolov8n.pt"},
        ],
    },
    {
        "id": "iclight",
        "label": "ComfyUI-IC-Light",
        "desc": "IC-Light relighting node — optional for Lighting stage (img2img works without it)",
        "stage": "lighting",
        "type": "custom_node",
        "repo": "https://github.com/kijai/ComfyUI-IC-Light",
        "dir_name": "ComfyUI-IC-Light",
        "check_node": "LoadAndApplyICLightUnet",
        "models": [
            {
                "name": "ic-light-fbc.safetensors",
                "url": "https://huggingface.co/lllyasviel/ic-light/resolve/main/ic-light-fbc.safetensors",
                "dest": "models/unet/ic-light-fbc.safetensors",
                "size_mb": 680,
            },
        ],
    },
    {
        "id": "vhs",
        "label": "Video Helper Suite (VHS)",
        "desc": "Video/audio loading and export — required for Lip Sync and Sequence MP4 output",
        "stage": "lipsync",
        "type": "custom_node",
        "repo": "https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite",
        "dir_name": "ComfyUI-VideoHelperSuite",
        "check_node": "VHS_LoadAudio",
        "pip_deps": ["imageio-ffmpeg"],
        "post_install": "ffmpeg_symlink",
    },
    {
        "id": "sadtalker",
        "label": "ComfyUI-SadTalker",
        "desc": "Audio-driven face animation — required for Lip Sync stage",
        "stage": "lipsync",
        "type": "custom_node",
        "repo": "https://github.com/haomole/Comfyui-SadTalker",
        "dir_name": "Comfyui-SadTalker",
        "check_node": "SadTalker",
    },
    {
        "id": "ipadapter",
        "label": "IPAdapter Plus (SDXL)",
        "desc": "Visual identity conditioning — carries character/style from reference images into every generation via CLIP embeddings (far more accurate than pixel blending)",
        "stage": "concept",
        "type": "custom_node",
        "repo": "https://github.com/cubiq/ComfyUI_IPAdapter_plus",
        "dir_name": "ComfyUI_IPAdapter_plus",
        "check_node": "IPAdapterUnifiedLoader",
        "models": [
            {"name": "ip-adapter-plus_sdxl_vit-h.safetensors",      "subdir": "models/ipadapter",
             "url": "https://huggingface.co/h94/IP-Adapter/resolve/main/sdxl_models/ip-adapter-plus_sdxl_vit-h.safetensors"},
            {"name": "ip-adapter-plus-face_sdxl_vit-h.safetensors", "subdir": "models/ipadapter",
             "url": "https://huggingface.co/h94/IP-Adapter/resolve/main/sdxl_models/ip-adapter-plus-face_sdxl_vit-h.safetensors"},
            {"name": "CLIP-ViT-bigG-14-laion2B-39B-b160k.safetensors", "subdir": "models/clip_vision",
             "url": "https://huggingface.co/h94/IP-Adapter/resolve/main/sdxl_models/image_encoder/model.safetensors"},
        ],
    },
    {
        "id": "controlnet_sdxl",
        "label": "ControlNet SDXL models",
        "desc": "SDXL-compatible ControlNet for pose, depth, and edge — required for Scene Layout stage to work with Juggernaut/RealVisXL",
        "stage": "layout",
        "type": "model",
        "models": [
            {"name": "controlnet-openpose-sdxl.safetensors", "subdir": "models/controlnet",
             "url": "https://huggingface.co/xinsir/controlnet-openpose-sdxl-1.0/resolve/main/diffusion_pytorch_model_promax.safetensors"},
            {"name": "controlnet-canny-sdxl.safetensors", "subdir": "models/controlnet",
             "url": "https://huggingface.co/xinsir/controlnet-canny-sdxl-1.0/resolve/main/diffusion_pytorch_model.safetensors"},
            {"name": "controlnet-depth-sdxl.safetensors", "subdir": "models/controlnet",
             "url": "https://huggingface.co/xinsir/controlnet-depth-sdxl-1.0-small/resolve/main/diffusion_pytorch_model.safetensors"},
        ],
    },
    {
        "id": "animatediff",
        "label": "AnimateDiff Evolved",
        "desc": "Image-to-video animation — requires SD 1.5 checkpoint + motion module",
        "stage": "sequence",
        "type": "custom_node",
        "repo": "https://github.com/Kosinkadink/ComfyUI-AnimateDiff-Evolved",
        "dir_name": "ComfyUI-AnimateDiff-Evolved",
        "check_node": "ADE_AnimateDiffLoaderWithContext",
        "models": [
            {"name": "v1-5-pruned-emaonly.safetensors", "subdir": "models/checkpoints",
             "url": "https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5/resolve/main/v1-5-pruned-emaonly.safetensors",
             "size_mb": 4000},
            {"name": "mm_sd_v15_v2.ckpt", "subdir": "models/animatediff_models",
             "url": "https://huggingface.co/guoyww/animatediff/resolve/main/mm_sd_v15_v2.ckpt",
             "size_mb": 1700},
        ],
    },
    {
        "id": "wan21_i2v",
        "label": "Wan2.1 Image-to-Video 14B (480p)",
        "desc": "Best local i2v quality on M1 Max 64GB. Native ComfyUI support, no custom nodes needed. ~27 GB total download (model + encoders).",
        "stage": "sequence",
        "type": "model",
        "check_node": "WanImageToVideo",
        "models": [
            {
                "name": "wan2.1_i2v_480p_14B_fp16.safetensors",
                "subdir": "models/diffusion_models",
                "url": "https://huggingface.co/Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/main/split_files/diffusion_models/wan2.1_i2v_480p_14B_fp16.safetensors",
                "size_mb": 31000,
            },
            {
                "name": "umt5_xxl_fp16.safetensors",
                "subdir": "models/text_encoders",
                "url": "https://huggingface.co/Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/main/split_files/text_encoders/umt5_xxl_fp16.safetensors",
                "size_mb": 11000,
            },
            {
                "name": "clip_vision_h.safetensors",
                "subdir": "models/clip_vision",
                "url": "https://huggingface.co/Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/main/split_files/clip_vision/clip_vision_h.safetensors",
                "size_mb": 1200,
            },
            {
                "name": "wan_2.1_vae.safetensors",
                "subdir": "models/vae",
                "url": "https://huggingface.co/Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/main/split_files/vae/wan_2.1_vae.safetensors",
                "size_mb": 240,
            },
        ],
    },
    {
        "id": "triposr",
        "label": "TripoSR — fast 3D mesh",
        "desc": "Single-image 3D reconstruction. Fast (~15s). Works on Apple Silicon MPS and CPU.",
        "stage": "mesh",
        "type": "custom_node",
        "repo": "https://github.com/flowtyone/ComfyUI-Flowty-TripoSR",
        "dir_name": "ComfyUI-Flowty-TripoSR",
        "check_node": "TripoSRModelLoader",
        "hardware": "any",
    },
    {
        "id": "hunyuan3d",
        "label": "Hunyuan3D — quality 3D mesh",
        "desc": "Tencent's high-quality image-to-3D with multi-view. Works on Apple Silicon. Needs ~8 GB RAM.",
        "stage": "mesh",
        "type": "custom_node",
        "repo": "https://github.com/BIMer-99/Comfyui_Hunyuan3D_EX",
        "dir_name": "Comfyui_Hunyuan3D_EX",
        "check_node": "Hunyuan3DNode",
        "hardware": "any",
    },
    {
        "id": "3d_pack",
        "label": "ComfyUI-3D-Pack (CUDA only)",
        "desc": "TRELLIS / TripoSG — requires NVIDIA GPU with CUDA. Not compatible with Apple Silicon.",
        "stage": "mesh",
        "type": "custom_node",
        "repo": "https://github.com/MrForExample/ComfyUI-3D-Pack",
        "dir_name": "ComfyUI-3D-Pack",
        "check_node": "[Comfy3D] Save 3D Mesh",
        "hardware": "cuda",
    },
]

# in-flight install tasks: task_id → {status, log, progress}
_install_tasks: dict[str, dict] = {}

import sys
import platform as _platform

import re as _re

def _extract_script_cues(script: str) -> str:
    """Extract key compositional cues from a scene script for use in image prompts.

    Maps cinematic script language to vocabulary the diffusion model understands:
      - Character count + arrangement
      - Room / space geometry
      - Camera POV / perspective
    Returns a concise cue string, or "" if nothing meaningful found.
    """
    if not script:
        return ""
    low = script.lower()
    cues: list[str] = []

    # ── Camera POV ────────────────────────────────────────────────────────────
    # "from X's perspective", "X's pov", "camera from X", "main char perspective"
    pov_patterns = [
        r"from\s+(?:the\s+)?(?:main\s+char|protagonist|character|her|his)\s+(?:perspective|pov|point of view)",
        r"(?:main\s+char|protagonist|character|her|his)\s+(?:perspective|pov|point of view)",
        r"subjective\s+camera",
        r"camera\s+(?:as\s+)?(?:the\s+)?(?:main\s+char|protagonist|character|her|his)",
    ]
    if any(_re.search(p, low) for p in pov_patterns):
        # Avoid "first-person POV" / "subjective camera" — these trigger tunnel/portal perspective
        # in SD training data. "Standing eye level" describes the spatial position without the artifact.
        cues.append("protagonist's standing eye level, looking horizontally across the interior space")

    # ── Character count ────────────────────────────────────────────────────────
    count_match = _re.search(
        r"(\d+|two|three|four|five|six|seven|eight|nine|ten)\s+"
        r"(?:characters?|people|persons?|figures?|individuals?)",
        low,
    )
    _WORD_TO_NUM = {"two":2,"three":3,"four":4,"five":5,"six":6,"seven":7,"eight":8,"nine":9,"ten":10}
    if count_match:
        raw_n = count_match.group(1)
        n = int(raw_n) if raw_n.isdigit() else _WORD_TO_NUM.get(raw_n, 0)
        if n >= 4:
            cues.append(f"group of {n} people, ensemble wide shot, {n} figures")
        elif n >= 2:
            cues.append(f"{n} figures, {n} people")

    # ── Circular / ring arrangement ────────────────────────────────────────────
    if _re.search(r"(?:standing|arranged?|organized?|standing)\s+in\s+a\s+(?:circle|ring|circular)", low) \
       or _re.search(r"in\s+a\s+(?:circle|ring)\s+(?:formation|pattern|shape)?", low):
        cues.append("circular formation, figures arranged in a ring")

    # ── Room / space geometry ──────────────────────────────────────────────────
    # "circular room" triggers fisheye frames in SD. "cylindrical" triggers tunnels.
    # Use: bilateral wall curvature + flat floor + horizontal eye level.
    if _re.search(r"circular\s+room|round\s+room|circular\s+chamber|round\s+chamber|circular\s+space|cylindrical\s+room", low):
        cues.append(
            "round building interior, walls curving gently left and right, flat floor underfoot, "
            "horizontal eye-level view across the room, NOT a tunnel, NOT a portal, NOT a circular frame"
        )
    if _re.search(r"circular\s+(?:entryway|entrance|doorway|arch)", low):
        cues.append("round archway entrance")

    return ", ".join(cues)


_WORD_TO_NUM_GLOBAL = {"two":2,"three":3,"four":4,"five":5,"six":6,"seven":7,"eight":8,"nine":9,"ten":10}

def _extract_script_meta(script: str) -> dict:
    """Extract structured arrangement metadata from a script for layout reference generation.
    Returns {n_figures, arrangement, is_pov}.
    """
    if not script:
        return {}
    low = script.lower()

    count_match = _re.search(
        r"(\d+|two|three|four|five|six|seven|eight|nine|ten)\s+"
        r"(?:characters?|people|persons?|figures?|individuals?)",
        low,
    )
    n_figures = 0
    if count_match:
        raw_n = count_match.group(1)
        n_figures = int(raw_n) if raw_n.isdigit() else _WORD_TO_NUM_GLOBAL.get(raw_n, 0)

    arrangement = None
    if _re.search(r"(?:standing|arranged?|organized?)\s+in\s+a\s+(?:circle|ring)", low) or \
       _re.search(r"in\s+a\s+(?:circle|ring)", low):
        arrangement = "circle"

    is_pov = bool(_re.search(
        r"from\s+(?:the\s+)?(?:main\s+char|protagonist|character|her|his)\s+(?:perspective|pov|point\s+of\s+view)|"
        r"(?:main\s+char|protagonist|character|her|his)\s+(?:perspective|pov)|"
        r"looking\s+out|subjective\s+camera",
        low,
    ))

    return {"n_figures": n_figures, "arrangement": arrangement, "is_pov": is_pov}


def _draw_figure(draw, fx, fy, fig_h, fill=(220, 220, 220)):
    """Draw a simple head+body silhouette centred at (fx, fy)."""
    head_r = max(6, fig_h // 8)
    body_w = max(8, fig_h // 6)
    top    = fy - fig_h // 2
    draw.ellipse([fx - head_r, top, fx + head_r, top + head_r * 2], fill=fill)
    bx0 = fx - body_w // 2
    bx1 = fx + body_w // 2
    by0 = top + head_r * 2
    by1 = top + fig_h
    draw.rectangle([bx0, by0, bx1, by1], fill=(190, 190, 190))


def _generate_arrangement_image(n: int, arrangement: str, width: int = 512, height: int = 512) -> bytes:
    """Procedurally generate a figure-layout reference image for ControlNet composition guidance.

    Draws N human silhouettes (head + body) arranged according to `arrangement`.
    For unknown arrangements, places figures in rows evenly distributed across the frame.
    """
    img  = PILImage.new("RGB", (width, height), (0, 0, 0))
    draw = PILImageDraw.Draw(img)

    cx, cy = width // 2, height // 2
    n = max(1, n)

    if arrangement == "circle" and n >= 2:
        ring_r = int(min(width, height) * 0.30)
        fig_h  = max(40, int(min(width, height) * 0.13))
        for i in range(n):
            angle = (2 * _math.pi * i / n) - (_math.pi / 2)
            fx = int(cx + ring_r * _math.cos(angle))
            fy = int(cy + ring_r * _math.sin(angle))
            _draw_figure(draw, fx, fy, fig_h)
    else:
        # Row layout: fit figures across the frame, wrapping to 2 rows for large groups
        cols   = min(n, max(3, int(_math.ceil(_math.sqrt(n * 2)))))
        rows   = int(_math.ceil(n / cols))
        fig_h  = max(40, int(height * 0.55 / rows))
        margin = int(width * 0.08)
        xs     = [int(margin + (width - 2 * margin) * i / max(cols - 1, 1)) for i in range(cols)]
        ys     = [int(height * 0.45 + (height * 0.35) * r / max(rows - 1, 1)) for r in range(rows)]
        placed = 0
        for r in range(rows):
            cols_in_row = min(cols, n - placed)
            for c in range(cols_in_row):
                row_xs = [int(margin + (width - 2 * margin) * c2 / max(cols_in_row - 1, 1))
                          for c2 in range(cols_in_row)]
                _draw_figure(draw, row_xs[c], ys[r], fig_h)
                placed += 1

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


async def _get_first_available_checkpoint() -> str | None:
    """Return the first checkpoint name ComfyUI reports, or None."""
    try:
        r = await comfy._http.get(f"{comfy.base}/object_info/CheckpointLoaderSimple", timeout=5)
        info = r.json().get("CheckpointLoaderSimple", {})
        ckpts = info.get("input", {}).get("required", {}).get("ckpt_name", [[]])[0]
        if isinstance(ckpts, list) and ckpts:
            return ckpts[0]
    except Exception:
        pass
    return None


async def _generate_layout_via_comfy(n_figures: int, arrangement: str, scene_desc: str, ckpt: str) -> tuple[str | None, str | None]:
    """Generate a layout composition sketch via ComfyUI for use as a ControlNet reference.

    Runs a fast 12-step generation with a sketch-style prompt that describes the spatial
    arrangement. The output is downloaded from ComfyUI's output dir and re-uploaded to
    the input dir so it can be used as a ControlNet image.

    Returns the uploaded input filename, or None on failure.
    """
    import random

    _num_words = {1:"one",2:"two",3:"three",4:"four",5:"five",6:"six",7:"seven",8:"eight",9:"nine",10:"ten"}
    n_word = _num_words.get(n_figures, str(n_figures))

    if arrangement == "circle" and n_figures >= 2:
        pos = (
            f"interior composition sketch, exactly {n_figures} ({n_word}) people standing arranged "
            f"in a perfect ring on the floor, wide interior view of a round room, figures evenly "
            f"spaced in a circle, {n_figures} distinct human silhouettes, "
            f"simple sketch style, black and white line art, architectural composition guide, "
            f"visible floor, curved walls left and right, no color, flat shading, "
            f"clear figure silhouettes, schematic diagram"
        )
    elif n_figures >= 2:
        pos = (
            f"composition layout sketch, exactly {n_figures} ({n_word}) standing human figures, "
            f"{scene_desc[:120]}, "
            f"{n_figures} distinct people visible, evenly spaced across the scene, "
            f"simple black and white line art, architectural composition guide, "
            f"no color, flat shading, clear silhouettes, schematic"
        )
    else:
        pos = (
            f"simple interior composition sketch, {scene_desc[:180]}, "
            f"black and white line art, schematic, architectural composition guide"
        )

    neg = (
        "realistic, photographic, detailed texture, colorful, complex background, "
        "fisheye lens, circular frame, portal, tunnel, circular border, vignette"
    )

    wf = {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": ckpt}},
        "2": {"class_type": "CLIPTextEncode",  "inputs": {"text": pos, "clip": ["1", 1]}},
        "3": {"class_type": "CLIPTextEncode",  "inputs": {"text": neg, "clip": ["1", 1]}},
        "4": {"class_type": "EmptyLatentImage","inputs": {"width": 512, "height": 512, "batch_size": 1}},
        "5": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0],
                "latent_image": ["4", 0],
                "seed": random.randint(0, 2**32 - 1),
                "steps": 12, "cfg": 8.0,
                "sampler_name": "euler_ancestral", "scheduler": "normal",
                "denoise": 1.0,
            },
        },
        "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
        "7": {"class_type": "SaveImage", "inputs": {"images": ["6", 0], "filename_prefix": "layout_sketch"}},
    }

    # Resolve checkpoint — always auto-detect if caller didn't supply one
    if not ckpt:
        resolved = await _get_first_available_checkpoint()
        if not resolved:
            return None, "could not list checkpoints from ComfyUI — is it running?"
        ckpt = resolved

    print(f"[layout_gen] using checkpoint: {ckpt}")
    wf["1"]["inputs"]["ckpt_name"] = ckpt

    try:
        prompt_id = await comfy.submit(wf)
        result    = await comfy.wait_for_result(prompt_id, timeout=120.0)
        if result.get("type") == "image":
            r = await comfy._http.get(result["url"])
            r.raise_for_status()
            input_name = f"layout_sketch_{uuid.uuid4().hex[:8]}.png"
            stored = await comfy.upload_image_bytes(input_name, r.content)
            print(f"[layout_gen] ComfyUI sketch → {stored}")
            return stored, None
        return None, f"unexpected result type: {result.get('type')} — raw: {result}"
    except Exception as exc:
        print(f"[layout_gen] ComfyUI sketch failed: {exc}")
        return None, str(exc)


def _detect_hardware() -> dict:
    cuda, mps = False, False
    try:
        import torch
        cuda = torch.cuda.is_available()
        mps  = hasattr(torch.backends, "mps") and torch.backends.mps.is_available()
    except Exception:
        pass
    return {
        "cuda": cuda,
        "mps":  mps,
        "cpu":  True,
        "platform": _platform.system(),        # Darwin / Linux / Windows
        "device": "cuda" if cuda else "mps" if mps else "cpu",
    }

from comfy_client import ComfyClient
from workflow_builder import WorkflowBuilder

# ── App setup ────────────────────────────────────────────────────────────────

app = FastAPI(title="FrameGen", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

STATIC_DIR = Path(__file__).parent / "static"

# Temp dir for server-generated audio (MusicGen/ElevenLabs output).
# User image uploads go directly to ComfyUI and are never written to disk here.
_AUDIO_TEMP_DIR = Path(tempfile.mkdtemp(prefix="framegen_audio_"))

# Tracks alpha-channel filenames for transparent PNGs so the concept stage can
# use them as inpainting masks. Lives only in memory; repopulated on each upload.
_alpha_map: dict[str, str] = {}

comfy   = ComfyClient()
builder = WorkflowBuilder()

# run_id → list of connected WebSockets
_ws_clients: dict[str, list[WebSocket]] = defaultdict(list)
# run_id → buffered messages (replayed to clients that connect after pipeline starts/finishes)
_ws_buffer: dict[str, list[dict]] = defaultdict(list)
_ws_lock = asyncio.Lock()


# ── Health ────────────────────────────────────────────────────────────────────

@app.get("/api/health")
async def health():
    comfy_ok = await comfy.ping()
    return {"status": "ok", "comfy_connected": comfy_ok, "comfy_url": comfy.base}


# ── Setup / dependency management ────────────────────────────────────────────

@app.get("/api/setup/comfy-path")
async def get_comfy_path():
    return {"path": _comfy_base_path, "detected": _comfy_base_path is not None}

@app.post("/api/setup/comfy-path")
async def set_comfy_path(body: dict = Body(...)):
    global _comfy_base_path
    p = body.get("path", "").strip()
    if p and _is_comfy_path(Path(p)):
        _comfy_base_path = p
        return {"path": _comfy_base_path, "ok": True}
    return JSONResponse({"error": "Path does not look like a ComfyUI installation (no models/, custom_nodes/, or main.py found)"}, status_code=400)

@app.get("/api/setup/check")
async def setup_check():
    results = []
    for req in REQUIREMENTS:
        item = {
            "id":    req["id"],
            "label": req["label"],
            "desc":  req["desc"],
            "stage": req["stage"],
            "type":  req["type"],
            "repo":  req.get("repo"),
            "node_ok":       None,   # True = active, False = not installed, "needs_restart" = installed but not loaded
            "dir_installed": False,  # directory exists on disk
            "models":        [],
        }
        # Check disk presence first (works even if ComfyUI hasn't restarted)
        if _comfy_base_path and req.get("dir_name"):
            node_dir = Path(_comfy_base_path) / "custom_nodes" / req["dir_name"]
            item["dir_installed"] = node_dir.exists()

        # Check if the custom node is actually registered in running ComfyUI
        if req.get("check_node"):
            try:
                import urllib.parse
                encoded = urllib.parse.quote(req["check_node"], safe="")
                r = await comfy._http.get(f"{comfy.base}/object_info/{encoded}", timeout=5)
                registered = r.status_code == 200 and req["check_node"] in r.json()
            except Exception:
                registered = False
            if registered:
                item["node_ok"] = True
            elif item["dir_installed"]:
                item["node_ok"] = "needs_restart"   # on disk but ComfyUI doesn't know about it yet
            else:
                item["node_ok"] = False

        # Check pip dependencies
        if req.get("pip_deps"):
            import importlib.util
            item["pip_deps"] = [
                {"name": pkg, "installed": importlib.util.find_spec(pkg.replace("-", "_")) is not None}
                for pkg in req["pip_deps"]
            ]
            # Special check: ffmpeg symlink/binary present in ComfyUI root
            if req.get("post_install") == "ffmpeg_symlink" and _comfy_base_path:
                ffmpeg_ok = (Path(_comfy_base_path) / "ffmpeg").exists()
                item["pip_deps"].append({"name": "ffmpeg (ComfyUI/ffmpeg)", "installed": ffmpeg_ok})
        else:
            item["pip_deps"] = []

        # Check model files on disk
        # Models use "dest" (relative path from comfy root) and "name" (filename)
        if _comfy_base_path and req.get("models"):
            for m in req["models"]:
                dest_path = Path(_comfy_base_path) / m["dest"] if "dest" in m else \
                            Path(_comfy_base_path) / m.get("subdir", "") / m["name"]
                file_exists = dest_path.exists()
                # Reject corrupt/incomplete files: use declared size_mb if available (80% threshold),
                # otherwise require at least 10 MB
                if file_exists:
                    actual_mb   = dest_path.stat().st_size / 1_048_576
                    expected_mb = m.get("size_mb")
                    if expected_mb:
                        installed = actual_mb >= expected_mb * 0.8
                    else:
                        installed = actual_mb >= 10
                else:
                    installed = False
                item["models"].append({
                    "name":      m["name"],
                    "installed": installed,
                    "size_mb":   m.get("size_mb") or (round(dest_path.stat().st_size / 1_048_576) if installed else None),
                })
        item["hardware"] = req.get("hardware", "any")
        results.append(item)
    hw = _detect_hardware()
    comfy_connected = await comfy.ping()

    # ── Ollama / LLM status ───────────────────────────────────────────────────
    ollama_status = {"running": False, "models": [], "gemma_available": False}
    try:
        async with httpx.AsyncClient(timeout=2.0) as hc:
            r = await hc.get("http://localhost:11434/api/tags")
            if r.status_code == 200:
                models = [m["name"] for m in r.json().get("models", [])]
                gemma_ok = any("gemma" in m.lower() for m in models)
                ollama_status = {"running": True, "models": models, "gemma_available": gemma_ok}
    except Exception:
        pass

    # ── Soft Python deps per stage (not ComfyUI nodes) ───────────────────────
    def _pkg_ok(name: str) -> bool:
        import importlib.util
        return importlib.util.find_spec(name) is not None

    soft_deps = {
        "audio": {
            "audiocraft": _pkg_ok("audiocraft"),
            "torch":      _pkg_ok("torch"),
        },
    }

    # ── Video generation capability check ────────────────────────────────────
    video_caps = {"animatediff": False, "wan21": False}
    if comfy_connected:
        async def _node_ok_local(name: str) -> bool:
            try:
                r = await comfy._http.get(f"{comfy.base}/object_info/{name}", timeout=3)
                return r.status_code == 200 and name in r.json()
            except Exception:
                return False
        _sdxl_kw2 = ("xl", "sdxl", "juggernaut", "realvis", "playground", "dreamshaperxl",
                      "flux", "sd3", "cascade", "aura", "hunyuan", "kolors")
        sd15_ckpts_check: list[str] = []
        wan_models_check: list[str] = []
        if _comfy_base_path:
            ckpt_d = Path(_comfy_base_path) / "models" / "checkpoints"
            if ckpt_d.exists():
                sd15_ckpts_check = [f.name for f in ckpt_d.iterdir()
                                    if f.suffix in (".safetensors", ".ckpt", ".pt")
                                    and not any(k in f.name.lower() for k in _sdxl_kw2)]
            dm_d = Path(_comfy_base_path) / "models" / "diffusion_models"
            if dm_d.exists():
                wan_models_check = [f.name for f in dm_d.iterdir()
                                    if f.suffix in (".safetensors", ".pt", ".ckpt")
                                    and "wan" in f.name.lower()]
        ad_node_ok = await _node_ok_local("ADE_AnimateDiffLoaderWithContext")
        video_caps = {
            "animatediff": ad_node_ok and bool(sd15_ckpts_check),
            "wan21":       bool(wan_models_check),
        }

    return {"comfy_path": _comfy_base_path, "requirements": results, "hardware": hw,
            "comfy_connected": comfy_connected, "ollama": ollama_status,
            "soft_deps": soft_deps, "video_caps": video_caps}

@app.post("/api/setup/install-comfyui")
async def install_comfyui(body: dict = Body(...)):
    install_dir = body.get("install_dir", "~/ComfyUI").strip() or "~/ComfyUI"
    install_dir = str(Path(install_dir).expanduser().resolve())
    task_id = str(uuid.uuid4())
    _install_tasks[task_id] = {"status": "running", "progress": 0, "log": []}
    asyncio.create_task(_do_install_comfyui(task_id, install_dir))
    return {"task_id": task_id}

@app.post("/api/setup/launch-comfyui")
async def launch_comfyui_endpoint():
    global _comfy_base_path
    if not _comfy_base_path:
        return JSONResponse({"error": "ComfyUI not installed"}, status_code=400)
    comfy_ok = await comfy.ping()
    if comfy_ok:
        return {"ok": True, "already_running": True}
    try:
        import subprocess as _subprocess
        _subprocess.Popen(
            [sys.executable, "main.py", "--listen", "127.0.0.1", "--port", "8000"],
            cwd=_comfy_base_path,
            stdout=_subprocess.DEVNULL, stderr=_subprocess.DEVNULL,
            start_new_session=True,
        )
        return {"ok": True, "already_running": False}
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)

async def _do_install_comfyui(task_id: str, install_dir: str):
    global _comfy_base_path
    task = _install_tasks[task_id]
    def log(msg: str):
        print(f"[comfyui-install] {msg}")
        task["log"].append(msg)
    try:
        import tempfile as _tempfile, zipfile as _zipfile
        target = Path(install_dir)

        if target.exists() and _is_comfy_path(target):
            _comfy_base_path = str(target)
            task["status"] = "done"; task["progress"] = 100
            log(f"ComfyUI already present at {target} — path set.")
            return

        if target.exists() and any(target.iterdir()):
            raise RuntimeError(
                f"{target} exists and is not empty. "
                "Choose a different install path or empty the directory first."
            )

        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            target.rmdir()  # remove the empty dir so rename works

        log("Downloading ComfyUI from GitHub …")
        zip_url = "https://github.com/comfyanonymous/ComfyUI/archive/refs/heads/master.zip"
        tmp_zip = Path(_tempfile.mktemp(suffix=".zip"))
        async with httpx.AsyncClient(timeout=300, follow_redirects=True) as client:
            async with client.stream("GET", zip_url) as resp:
                resp.raise_for_status()
                total   = int(resp.headers.get("content-length", 0))
                done_b  = 0
                with open(tmp_zip, "wb") as fh:
                    async for chunk in resp.aiter_bytes(chunk_size=1 << 20):
                        fh.write(chunk)
                        done_b += len(chunk)
                        if total:
                            task["progress"] = int(done_b / total * 40)

        log("Extracting …")
        task["progress"] = 42
        tmp_dir = Path(_tempfile.mkdtemp())
        with _zipfile.ZipFile(tmp_zip) as zf:
            zf.extractall(tmp_dir)
        tmp_zip.unlink(missing_ok=True)
        extracted = next(tmp_dir.iterdir())
        extracted.rename(target)
        log(f"Extracted to {target}")

        log("Installing Python dependencies (this may take a minute) …")
        task["progress"] = 55
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "pip", "install", "-r",
            str(target / "requirements.txt"), "--quiet",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        )
        out, _ = await proc.communicate()
        if out:
            last = out.decode(errors="replace").strip().splitlines()
            for line in last[-8:]:  # show last 8 lines of pip output
                log(line)

        _comfy_base_path = str(target)
        task["status"]   = "done"
        task["progress"] = 100
        log(f"✓ ComfyUI installed at {target}")
        log("Click 'Start ComfyUI' to launch it.")

    except Exception as exc:
        import traceback
        task["status"] = "error"
        log(f"ERROR: {exc}")
        log(traceback.format_exc())

@app.post("/api/setup/install/{req_id}")
async def install_requirement(req_id: str):
    req = next((r for r in REQUIREMENTS if r["id"] == req_id), None)
    if not req:
        return JSONResponse({"error": "Unknown requirement"}, status_code=404)
    if not _comfy_base_path:
        return JSONResponse({"error": "ComfyUI path not set — configure it in Setup first"}, status_code=400)
    task_id = str(uuid.uuid4())
    _install_tasks[task_id] = {"status": "running", "progress": 0, "log": []}
    asyncio.create_task(_do_install(task_id, req, _comfy_base_path))
    return {"task_id": task_id}

@app.get("/api/setup/task/{task_id}")
async def install_task_status(task_id: str):
    return _install_tasks.get(task_id, {"status": "not_found"})

@app.post("/api/setup/pull-ollama-model")
async def pull_ollama_model(body: dict = Body(...)):
    model = body.get("model", "gemma3")
    task_id = f"__ollama_{model}__"
    if _install_tasks.get(task_id, {}).get("status") == "running":
        return {"task_id": task_id}   # already in progress
    _install_tasks[task_id] = {"status": "running", "progress": 0, "log": []}
    asyncio.create_task(_do_ollama_pull(task_id, model))
    return {"task_id": task_id}

async def _do_ollama_pull(task_id: str, model: str):
    task = _install_tasks[task_id]
    task["log"].append(f"Pulling {model} from Ollama library…")
    import subprocess, json as _json
    try:
        proc = await asyncio.create_subprocess_exec(
            "ollama", "pull", model,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        total = 1
        done  = 0
        async for line in proc.stdout:
            text = line.decode(errors="replace").strip()
            if not text:
                continue
            # Ollama outputs JSON progress lines during pull
            try:
                obj = _json.loads(text)
                if obj.get("total"):
                    total = obj["total"]
                if obj.get("completed"):
                    done = obj["completed"]
                    task["progress"] = round(done / total * 100) if total else 0
                status_msg = obj.get("status", "")
                if status_msg:
                    task["log"].append(status_msg)
            except Exception:
                task["log"].append(text)
        await proc.wait()
        if proc.returncode == 0:
            task["status"] = "done"
            task["progress"] = 100
            task["log"].append(f"{model} ready")
            # Reset the LLM availability cache so it re-checks
            if _LLM_ENABLED:
                _llm._available = None
        else:
            task["status"] = "error"
            task["log"].append(f"ollama pull exited with code {proc.returncode}")
    except FileNotFoundError:
        task["status"] = "error"
        task["log"].append("ollama not found — install it first: brew install ollama")
    except Exception as e:
        task["status"] = "error"
        task["log"].append(str(e))

def _setup_ffmpeg_symlink(comfy_base: Path, log=print):
    """Ensure ComfyUI/ffmpeg exists — symlink to imageio-ffmpeg bundled binary if needed."""
    ffmpeg_dest = comfy_base / "ffmpeg"
    if ffmpeg_dest.exists() or ffmpeg_dest.is_symlink():
        log("ffmpeg already linked in ComfyUI root — skipping")
        return
    try:
        import imageio_ffmpeg
        ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
        ffmpeg_dest.symlink_to(ffmpeg_exe)
        log(f"Linked ffmpeg → {ffmpeg_exe}")
    except Exception as e:
        log(f"Warning: could not create ffmpeg symlink: {e}")

async def _do_install(task_id: str, req: dict, comfy_path: str):
    task = _install_tasks[task_id]
    def log(msg: str):
        print(f"[setup/{req['id']}] {msg}")
        task["log"].append(msg)

    try:
        base = Path(comfy_path)

        # Install custom node via GitHub zip tarball (avoids macOS git credential issues)
        if req.get("repo") and req.get("dir_name"):
            node_dir = base / "custom_nodes" / req["dir_name"]
            if not node_dir.exists():
                repo_url = req["repo"].rstrip("/")
                log(f"Downloading {repo_url} …")
                import tempfile as _tempfile, zipfile as _zipfile
                # Ask GitHub API for the default branch first (handles non-main/master repos)
                owner_repo = repo_url.replace("https://github.com/", "")
                branches_to_try = ["main", "master"]
                try:
                    async with httpx.AsyncClient(timeout=10) as client:
                        api_r = await client.get(f"https://api.github.com/repos/{owner_repo}",
                                                  headers={"Accept": "application/vnd.github.v3+json"})
                    if api_r.status_code == 200:
                        default_branch = api_r.json().get("default_branch", "main")
                        branches_to_try = [default_branch] + [b for b in ("main", "master") if b != default_branch]
                    elif api_r.status_code == 404:
                        raise RuntimeError(f"Repository not found: {repo_url}\nIt may have been deleted or moved. Check the URL and try installing manually.")
                except RuntimeError:
                    raise
                except Exception:
                    pass  # API unreachable — fall back to trying main/master
                downloaded = False
                for branch in branches_to_try:
                    zip_url = f"{repo_url}/archive/refs/heads/{branch}.zip"
                    try:
                        async with httpx.AsyncClient(timeout=120, follow_redirects=True) as client:
                            r = await client.get(zip_url)
                        if r.status_code == 200:
                            tmp_zip = Path(_tempfile.mktemp(suffix=".zip"))
                            tmp_zip.write_bytes(r.content)
                            tmp_dir = Path(_tempfile.mkdtemp())
                            with _zipfile.ZipFile(tmp_zip) as zf:
                                zf.extractall(tmp_dir)
                            tmp_zip.unlink(missing_ok=True)
                            # GitHub extracts as "{repo_name}-{branch}/"
                            extracted = next(tmp_dir.iterdir())
                            extracted.rename(node_dir)
                            log(f"Downloaded and extracted ({branch} branch)")
                            downloaded = True
                            break
                    except RuntimeError:
                        raise
                    except Exception as e:
                        log(f"zip download failed for {branch}: {e}")
                if not downloaded:
                    raise RuntimeError(f"Could not download {repo_url}")
                # Run pip install if requirements.txt exists
                req_txt = node_dir / "requirements.txt"
                if req_txt.exists():
                    log("Installing Python dependencies …")
                    proc2 = await asyncio.create_subprocess_exec(
                        "pip", "install", "-r", str(req_txt), "--quiet",
                        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
                    )
                    out2, _ = await proc2.communicate()
                    log(out2.decode(errors="replace").strip())
            else:
                log(f"Custom node already present at {node_dir}")

        # Install extra Python pip dependencies declared on the requirement
        for pkg in req.get("pip_deps", []):
            log(f"Installing Python package: {pkg} …")
            proc_pip = await asyncio.create_subprocess_exec(
                sys.executable, "-m", "pip", "install", pkg, "--quiet",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            )
            out_pip, _ = await proc_pip.communicate()
            if out_pip:
                log(out_pip.decode(errors="replace").strip()[-200:])

        # Run any post-install hooks
        if req.get("post_install") == "ffmpeg_symlink" and _comfy_base_path:
            _setup_ffmpeg_symlink(Path(_comfy_base_path), log)

        # Download model files
        models = req.get("models", [])
        for i, m in enumerate(models):
            if "dest" in m:
                dest = base / m["dest"]
                dest.parent.mkdir(parents=True, exist_ok=True)
            else:
                dest_dir = base / m.get("subdir", "")
                dest_dir.mkdir(parents=True, exist_ok=True)
                dest = dest_dir / m["name"]
            if dest.exists():
                log(f"{m['name']} already present — skipping")
                continue
            log(f"Downloading {m['name']} …")
            task["progress"] = int((i / max(len(models), 1)) * 80)
            _HF_URL_RE = re.compile(
                r'https://huggingface\.co/([^/]+/[^/]+)/resolve/[^/]+/(.+)'
            )
            hf_match = _HF_URL_RE.match(m["url"])
            if hf_match:
                # Use hf_hub_download (XET disabled via env) to avoid CAS bridge timeouts
                repo_id  = hf_match.group(1)
                hf_fname = hf_match.group(2)
                tmp_dir  = Path(tempfile.mkdtemp())
                try:
                    from huggingface_hub import hf_hub_download
                    loop = asyncio.get_event_loop()
                    dl_path = await loop.run_in_executor(
                        None,
                        lambda repo=repo_id, fn=hf_fname, td=str(tmp_dir): hf_hub_download(
                            repo_id=repo, filename=fn,
                            local_dir=td, local_dir_use_symlinks=False,
                        )
                    )
                    shutil.move(str(dl_path), str(dest))
                finally:
                    shutil.rmtree(str(tmp_dir), ignore_errors=True)
            else:
                async with httpx.AsyncClient(timeout=600, follow_redirects=True) as client:
                    async with client.stream("GET", m["url"]) as resp:
                        resp.raise_for_status()
                        total = int(resp.headers.get("content-length", 0))
                        downloaded_bytes = 0
                        with open(dest, "wb") as fh:
                            async for chunk in resp.aiter_bytes(chunk_size=1 << 20):
                                fh.write(chunk)
                                downloaded_bytes += len(chunk)
                                if total:
                                    pct = int(downloaded_bytes / total * 100)
                                    task["progress"] = int((i / max(len(models), 1)) * 80) + pct // max(len(models), 1)
            log(f"{m['name']} downloaded ({round(dest.stat().st_size/1_048_576)} MB)")

        task["status"]   = "done"
        task["progress"] = 100
        log("Done. Restart ComfyUI to load new custom nodes.")

    except Exception as exc:
        import traceback
        task["status"] = "error"
        task["log"].append(f"ERROR: {exc}")
        task["log"].append(traceback.format_exc())

@app.get("/api/comfy/queue")
async def comfy_queue():
    """Proxy ComfyUI's queue status — useful for confirming jobs are being submitted."""
    try:
        r = await comfy._http.get(f"{comfy.base}/queue")
        return r.json()
    except Exception as exc:
        return {"error": str(exc)}


@app.get("/api/comfy/models")
async def get_comfy_models():
    """Return actual installed model lists from the connected ComfyUI instance."""
    result: dict = {}
    checks = [
        ("CheckpointLoaderSimple", "ckpt_name",  "checkpoints"),
        ("UpscaleModelLoader",     "model_name", "upscalers"),
        ("LoraLoader",             "lora_name",  "loras"),
    ]
    for node_type, field, key in checks:
        try:
            r    = await comfy._http.get(f"{comfy.base}/object_info/{node_type}", timeout=10)
            data = r.json()
            raw  = data[node_type]["input"]["required"][field]
            # ComfyUI has two formats:
            #   Old: [["model1.safetensors", ...], {}]  → raw[0] is the list
            #   New: ["COMBO", {"options": [...]}]       → raw[1]["options"] is the list
            if isinstance(raw[0], list):
                result[key] = raw[0]
            elif raw[0] == "COMBO" and len(raw) > 1:
                result[key] = raw[1].get("options", []) if isinstance(raw[1], dict) else []
            else:
                result[key] = []
        except Exception:
            result[key] = []
    # Textual-inversion embeddings — ComfyUI exposes a dedicated endpoint.
    try:
        r = await comfy._http.get(f"{comfy.base}/embeddings", timeout=10)
        emb = r.json()
        result["embeddings"] = emb if isinstance(emb, list) else []
    except Exception:
        result["embeddings"] = []
    return result


@app.get("/api/comfy/view")
async def comfy_view_proxy(
    filename: str       = Query(...),
    subfolder: str      = Query(""),
    type:     str       = Query("output"),
):
    """Proxy ComfyUI's /view endpoint so the browser never hits ComfyUI directly (CORS fix)."""
    url = f"{comfy.base}/view?filename={filename}&subfolder={subfolder}&type={type}"
    r   = await comfy._http.get(url)
    return Response(
        content      = r.content,
        status_code  = r.status_code,
        media_type   = r.headers.get("content-type", "image/png"),
    )


@app.get("/api/comfy/raw/{node_type}")
async def comfy_raw_object_info(node_type: str):
    """Return raw ComfyUI object_info for a node — for debugging model list parsing."""
    try:
        r = await comfy._http.get(f"{comfy.base}/object_info/{node_type}", timeout=10)
        return r.json()
    except Exception as exc:
        return {"error": str(exc)}


# ── File upload ───────────────────────────────────────────────────────────────

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"}
AUDIO_EXTS = {".mp3", ".wav", ".aiff", ".aif", ".flac", ".ogg", ".aac"}

@app.post("/api/upload")
async def upload_file(
    file: UploadFile = File(...),
    node_id: str     = Form(...),
    slot: str        = Form(...),     # "import" | "direction"
):
    ext      = Path(file.filename).suffix.lower()
    filename = f"{node_id}_{slot}_{uuid.uuid4().hex[:8]}{ext}"
    raw      = await file.read()
    alpha_filename = None

    if ext in IMAGE_EXTS:
        # Flatten transparency onto white — transparent PNGs become black through the VAE.
        # Also upload the original RGBA as _alpha.png so the concept stage can use the
        # alpha channel as an inpainting mask. All processing stays in-memory.
        try:
            img = PILImage.open(io.BytesIO(raw))
            orig_rgba = None
            if img.mode in ("RGBA", "LA", "P"):
                orig_rgba = img.copy()
                if orig_rgba.mode in ("P", "LA"):
                    orig_rgba = orig_rgba.convert("RGBA")
                white_base = PILImage.new("RGBA", orig_rgba.size, (255, 255, 255, 255))
                white_base.paste(orig_rgba, mask=orig_rgba.split()[3])
                r, g, b, _ = white_base.split()
                _, _, _, a = orig_rgba.split()
                orig_rgba = PILImage.merge("RGBA", (r, g, b, a))
                bg = PILImage.new("RGB", img.size, (255, 255, 255))
                if img.mode == "P":
                    img = img.convert("RGBA")
                bg.paste(img, mask=img.split()[-1] if img.mode in ("RGBA", "LA") else None)
                img = bg
            elif img.mode != "RGB":
                img = img.convert("RGB")
            out = io.BytesIO()
            img.save(out, format="PNG")
            raw = out.getvalue()
            filename = Path(filename).stem + ".png"
            if orig_rgba is not None:
                alpha_filename = Path(filename).stem + "_alpha.png"
                alpha_buf = io.BytesIO()
                orig_rgba.save(alpha_buf, format="PNG")
                try:
                    await comfy.upload_image_bytes(alpha_filename, alpha_buf.getvalue())
                    _alpha_map[filename] = alpha_filename
                except Exception as e:
                    print(f"[upload] ComfyUI alpha upload failed (non-fatal): {e}")
        except Exception as e:
            print(f"[upload] image pre-process failed (non-fatal): {e}")

        try:
            await comfy.upload_image_bytes(filename, raw)
        except Exception as e:
            print(f"[upload] ComfyUI upload failed (non-fatal): {e}")
    else:
        # Non-image uploads (audio, video, 3D) go to ComfyUI directly as well
        try:
            await comfy.upload_image_bytes(filename, raw, content_type="application/octet-stream")
        except Exception as e:
            print(f"[upload] ComfyUI upload failed (non-fatal): {e}")

    return {"filename": filename, "alpha_filename": alpha_filename}


# ── Pipeline run ──────────────────────────────────────────────────────────────

@app.post("/api/pipeline/run")
async def run_pipeline(payload: dict):
    run_id = str(uuid.uuid4())
    asyncio.create_task(_execute_pipeline(run_id, payload))
    return {"run_id": run_id}


@app.post("/api/pipeline/preview")
async def preview_pipeline(payload: dict):
    """Build ComfyUI workflow dicts for each node without submitting — for debug inspection."""
    results = {}
    for node in payload.get("nodes", []):
        nid       = node["id"]
        node_type = node["type"]
        data      = node["data"]
        try:
            workflow = builder.build(node_type, data, upstream={})
            results[nid] = {"type": node_type, "mode": data.get("mode"), "workflow": workflow}
        except Exception as exc:
            results[nid] = {"type": node_type, "error": str(exc)}
    return results


@app.post("/api/preview-prompt")
async def preview_prompt(payload: dict):
    """Return the translated positive + negative prompts for a concept config without running generation."""
    cfg               = payload.get("config", {})
    narrative_context = payload.get("narrative_context", {})
    result = builder.build_concept_prompt(cfg, narrative_context)
    return result


@app.post("/api/layout/generate-sketch")
async def generate_layout_sketch(body: dict = Body(...)):
    """Generate a layout composition sketch via ComfyUI from a text description.

    Accepts: { description, checkpoint (optional) }
    Returns: { filename, url }  — filename is in ComfyUI's input dir, ready for ControlNet.
    """
    description = body.get("description", "").strip()
    checkpoint  = body.get("checkpoint", "") or ""

    if not description:
        return JSONResponse({"error": "description is required"}, status_code=400)

    # Parse description — LLM first (Gemma 3), regex fallback
    meta = _extract_script_meta(description)
    if _LLM_ENABLED:
        _parsed = await _llm.parse_scene(description)
        if _parsed:
            if _parsed["n_characters"]:
                meta["n_figures"] = _parsed["n_characters"]
            if _parsed["arrangement"] and _parsed["arrangement"] != "none":
                meta["arrangement"] = _parsed["arrangement"]
    n    = meta.get("n_figures", 0)
    arr  = meta.get("arrangement", "circle") if n >= 2 else "circle"

    filename, gen_error = await _generate_layout_via_comfy(n or 0, arr, description, checkpoint)
    if not filename:
        detail = f": {gen_error}" if gen_error else ""
        return JSONResponse({"error": f"layout generation failed{detail}"}, status_code=500)

    url = f"{_PIPELINE_BASE}/api/file/{filename}"
    return {"filename": filename, "url": url}


# ── WebSocket progress channel ────────────────────────────────────────────────

@app.websocket("/ws/{run_id}")
async def ws_endpoint(websocket: WebSocket, run_id: str):
    await websocket.accept()
    async with _ws_lock:
        _ws_clients[run_id].append(websocket)
        buffered = list(_ws_buffer.get(run_id, []))

    # Replay any messages already broadcast before this client connected.
    # This fixes the race condition where the pipeline finishes before the
    # WebSocket handshake completes, causing pipeline_complete to be lost.
    for msg in buffered:
        try:
            await websocket.send_json(msg)
        except Exception:
            break

    try:
        while True:
            await asyncio.sleep(30)
            await websocket.send_json({"type": "ping"})
    except (WebSocketDisconnect, Exception):
        pass
    finally:
        async with _ws_lock:
            try:
                _ws_clients[run_id].remove(websocket)
            except ValueError:
                pass
        # Clean up buffer after 5 minutes
        asyncio.create_task(_cleanup_run(run_id, delay=300))


async def _cleanup_run(run_id: str, delay: float = 300):
    await asyncio.sleep(delay)
    _ws_buffer.pop(run_id, None)
    _ws_clients.pop(run_id, None)


# ── File serving (for canvas previews) ───────────────────────────────────────

@app.get("/api/file/{filename}")
async def serve_file(filename: str):
    # Audio files are server-generated and live in the temp dir
    if Path(filename).suffix.lower() in AUDIO_EXTS:
        path = _AUDIO_TEMP_DIR / filename
        if path.exists():
            return FileResponse(path)
        return JSONResponse({"error": "not found"}, status_code=404)

    # Images: proxy from ComfyUI's input directory (where uploads land)
    try:
        r = await comfy._http.get(
            f"{comfy.base}/view",
            params={"filename": filename, "subfolder": "", "type": "input"},
            timeout=15,
        )
        if r.status_code == 200:
            ct = r.headers.get("content-type", "image/png")
            return Response(content=r.content, media_type=ct)
    except Exception:
        pass
    return JSONResponse({"error": "not found"}, status_code=404)


# ── Execution engine ──────────────────────────────────────────────────────────

async def _broadcast(run_id: str, msg: dict):
    async with _ws_lock:
        _ws_buffer[run_id].append(msg)
        clients = list(_ws_clients.get(run_id, []))
    dead = []
    for ws in clients:
        try:
            await ws.send_json(msg)
        except Exception:
            dead.append(ws)
    if dead:
        async with _ws_lock:
            for ws in dead:
                try:
                    _ws_clients[run_id].remove(ws)
                except ValueError:
                    pass


# ── EVAL BLOCK — eval broadcast helper (removable with the eval block above) ──
async def _eval_and_broadcast(run_id: str, node_id: str, result: dict, stage_data: dict):
    """Download the generated image, run BLIP evaluation, broadcast eval_report."""
    try:
        filename  = result.get("filename", "")
        if not filename:
            return
        # Fetch directly from ComfyUI using the result metadata — avoids proxy URL ambiguity
        # (import-mode results have relative URLs; generated results go through /api/comfy proxy)
        subfolder = result.get("subfolder", "")
        img_type  = result.get("img_type", "output")
        fetch_url = f"{comfy.base}/view?filename={filename}&subfolder={subfolder}&type={img_type}"
        r = await comfy._http.get(fetch_url, timeout=30)
        if r.status_code != 200:
            return
        img_bytes = r.content

        # Build metadata from whatever the concept stage stored in stage_data
        cfg       = stage_data.get("config", {})
        pos_prompt = result.get("concept_prompt", "") or cfg.get("prompt", "")
        meta      = _eval.extract_meta_from_prompt(pos_prompt, stage_data)

        prev_patch = stage_data.get("_eval_patch")
        report = await _eval.evaluate(img_bytes, pos_prompt, meta)
        patch  = _eval.generate_patch(report["checks"], meta, prev_patch)
        report["patch"] = patch
        print(f"[eval] node {node_id}: score={report['score']:.2f}  caption={report['caption'][:80]}")
        if patch.get("failed_checks"):
            print(f"[eval]   patch for retry: {patch}")
        await _broadcast(run_id, {
            "type":       "eval_report",
            "node_id":    node_id,
            "report":     report,
            "auto_retry": report["score"] < 0.6 and patch["retry_count"] <= 3,
        })
    except Exception as exc:
        print(f"[eval] evaluation failed for {node_id}: {exc}")
# ── END EVAL BLOCK ────────────────────────────────────────────────────────────


async def _execute_pipeline(run_id: str, graph: dict):
    nodes = {n["id"]: n for n in graph.get("nodes", [])}
    edges = graph.get("edges", [])

    if not nodes:
        await _broadcast(run_id, {"type": "pipeline_complete"})
        return

    # ── Topological sort ──────────────────────────────────────
    adj       = defaultdict(list)
    in_degree = {nid: 0 for nid in nodes}

    for e in edges:
        src, tgt = e["source"], e["target"]
        if src in nodes and tgt in nodes:
            adj[src].append(tgt)
            in_degree[tgt] += 1

    queue = deque([nid for nid in nodes if in_degree[nid] == 0])
    order = []
    while queue:
        nid = queue.popleft()
        order.append(nid)
        for neighbor in adj[nid]:
            in_degree[neighbor] -= 1
            if in_degree[neighbor] == 0:
                queue.append(neighbor)

    if len(order) != len(nodes):
        await _broadcast(run_id, {"type": "pipeline_error", "error": "Cycle detected in pipeline graph"})
        return

    # ── Execute each node in order ────────────────────────────
    # upstream_seed: pre-computed stage outputs from a prior run — these nodes are
    # skipped so you can "run from stage X" without re-running everything upstream.
    upstream_seed: dict[str, dict] = graph.get("upstream_seed", {})
    outputs: dict[str, dict] = dict(upstream_seed)
    # Track failed nodes so we can skip their downstream dependents while still
    # running independent branches. Core vision: progress compounds — one stage
    # failing must NOT discard the completed upstream work (no 0→1 reset).
    failed: set[str] = set()

    for nid in order:
        # Broadcast cached result and skip re-execution for seeded stages
        if nid in upstream_seed:
            await _broadcast(run_id, {"type": "node_complete", "node_id": nid, "output": upstream_seed[nid]})
            continue

        # Skip nodes whose upstream failed — they can't run without that input.
        # Their own dependents will cascade-skip via this same check (topo order).
        if any(e["target"] == nid and e["source"] in failed for e in edges):
            failed.add(nid)
            await _broadcast(run_id, {"type": "node_skipped", "node_id": nid,
                                      "reason": "upstream stage failed"})
            continue

        node      = nodes[nid]
        node_type = node["type"]
        mode      = node["data"].get("mode", "generate")
        print(f"\n[pipeline] ▶ {node_type} ({nid}) — mode={mode}")
        await _broadcast(run_id, {"type": "node_progress", "node_id": nid, "status": "running"})

        # Collect outputs from upstream nodes, keyed by targetHandle (port type)
        upstream: dict[str, dict] = {}
        for e in edges:
            if e["target"] == nid:
                src_output = outputs.get(e["source"])
                if src_output:
                    handle = e.get("targetHandle") or e.get("sourceHandle") or "input"
                    upstream[handle] = src_output

        try:
            # Log the ComfyUI workflow being submitted (skip audio/import — no workflow)
            if mode not in ("import",) and node_type not in ("audio", "marketing", "script", "storyboard", "layout"):
                wf_preview = builder.build(node_type, node["data"], upstream)
                if wf_preview and not wf_preview.get("__audio_request__"):
                    import json
                    print(f"[pipeline]   → submitting to ComfyUI:\n{json.dumps(wf_preview, indent=2)}")

            result = await _execute_node(node, upstream)
            outputs[nid] = result
            print(f"[pipeline]   ✓ {node_type} done — output type: {result.get('type')}")
            await _broadcast(run_id, {
                "type":    "node_complete",
                "node_id": nid,
                "output":  result,
            })

            # ── EVAL BLOCK — post-generation evaluator (removable) ────────────
            # Remove this entire block to disable evaluation. Leave the rest intact.
            if _EVAL_ENABLED and node_type == "concept" and result.get("type") == "image":
                asyncio.create_task(_eval_and_broadcast(run_id, nid, result, node["data"]))
            # ── END EVAL BLOCK ────────────────────────────────────────────────
        except Exception as exc:
            import traceback
            traceback.print_exc()
            failed.add(nid)
            await _broadcast(run_id, {"type": "node_error",  "node_id": nid, "error": str(exc)})
            # Do NOT abort the whole run — completed stages stay valid and any
            # branch not depending on this node keeps going. The user's compounded
            # work is preserved; they can fix this stage and resume from here.

    await _broadcast(run_id, {"type": "pipeline_complete", "failed": sorted(failed)})


async def _generate_multi_clip(workflow: dict, num_clips: int, timeout: float,
                                cfg: dict, comfy) -> dict:
    """Run a sequence workflow num_clips times and concatenate output MP4s.

    Returns a result dict identical to wait_for_result but pointing at the
    concatenated file served from ComfyUI's output directory.
    """
    import tempfile as _tf

    clip_paths: list[Path] = []
    comfy_output = Path(_comfy_base_path) / "output" if _comfy_base_path else None

    for i in range(num_clips):
        # Give each clip a unique seed by nudging the workflow's noise node
        wf = dict(workflow)
        for nid, nd in wf.items():
            if nd.get("class_type") in ("KSampler", "KSamplerAdvanced", "RandomNoise"):
                inp = dict(nd["inputs"])
                seed_key = "seed" if "seed" in inp else "noise_seed"
                if seed_key in inp and isinstance(inp[seed_key], int):
                    import random as _rnd
                    inp[seed_key] = _rnd.randint(0, 2**32 - 1)
                wf[nid] = {**nd, "inputs": inp}

        print(f"[sequence] clip {i+1}/{num_clips} submitting…")
        pid    = await comfy.submit(wf)
        result = await comfy.wait_for_result(pid, timeout=timeout)

        if result.get("type") == "video" and result.get("filename") and comfy_output:
            subfolder = result.get("subfolder", "")
            fpath = comfy_output / subfolder / result["filename"] if subfolder else comfy_output / result["filename"]
            if fpath.exists():
                clip_paths.append(fpath)
                print(f"[sequence] clip {i+1} → {fpath.name}")
            else:
                print(f"[sequence] clip {i+1} file not found at {fpath}, skipping concat")
                return result  # fall back: return last result
        else:
            print(f"[sequence] clip {i+1} returned non-video result type={result.get('type')}, skipping concat")
            return result

    if len(clip_paths) < 2:
        return result  # type: ignore[possibly-unbound]

    # Concatenate using ffmpeg (imageio_ffmpeg binary or PATH)
    ffmpeg_bin = _find_ffmpeg()
    if not ffmpeg_bin:
        print("[sequence] ffmpeg not found — returning last clip without concatenation")
        return result  # type: ignore[possibly-unbound]

    out_name = f"pipeline_sequence_{uuid.uuid4().hex[:8]}.mp4"
    out_path = comfy_output / out_name  # type: ignore[operator]

    with _tf.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as lst:
        for p in clip_paths:
            lst.write(f"file '{p}'\n")
        list_path = lst.name

    cmd = [ffmpeg_bin, "-y", "-f", "concat", "-safe", "0",
           "-i", list_path, "-c", "copy", str(out_path)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    Path(list_path).unlink(missing_ok=True)

    if proc.returncode != 0:
        print(f"[sequence] ffmpeg concat failed: {proc.stderr[-400:]}")
        return result  # type: ignore[possibly-unbound]

    print(f"[sequence] concatenated {len(clip_paths)} clips → {out_name}")
    url = f"{comfy.base}/view?filename={out_name}&subfolder=&type=output"
    return {"type": "video", "filename": out_name, "subfolder": "", "url": url}


def _extract_seed(workflow: dict) -> int | None:
    """Pull the primary generation seed out of a built workflow so the UI can show
    and lock it. Prefers a KSampler-family 'seed'; falls back to RandomNoise 'noise_seed'
    (flow-matching samplers like Wan2.1) or a SamplerCustomAdvanced upstream noise node."""
    if not isinstance(workflow, dict):
        return None
    noise_fallback = None
    for nd in workflow.values():
        if not isinstance(nd, dict):
            continue
        ct  = nd.get("class_type")
        inp = nd.get("inputs", {})
        if ct in ("KSampler", "KSamplerAdvanced") and isinstance(inp.get("seed"), int):
            return inp["seed"]
        if ct == "RandomNoise" and isinstance(inp.get("noise_seed"), int):
            noise_fallback = inp["noise_seed"]
    return noise_fallback


def _find_ffmpeg() -> str | None:
    """Return path to ffmpeg binary: imageio_ffmpeg > ComfyUI root symlink > PATH."""
    try:
        import imageio_ffmpeg
        p = imageio_ffmpeg.get_ffmpeg_exe()
        if p and Path(p).exists():
            return p
    except Exception:
        pass
    if _comfy_base_path:
        sym = Path(_comfy_base_path) / "ffmpeg"
        if sym.exists():
            return str(sym)
    return shutil.which("ffmpeg")


async def _execute_node(node: dict, upstream: dict) -> dict:
    node_type = node["type"]
    data      = node["data"]
    mode      = data.get("mode", "generate")

    # ── Pinned output: return a saved result directly, skip generation ────────
    # Allows "Continue from Run N · Concept" — the pinned stage returns its past
    # output immediately; all downstream stages then run normally from that point.
    pinned = data.get("pinned_output")
    if pinned and isinstance(pinned, dict) and node_type not in ("storyboard", "script"):
        print(f"[{node_type}] pinned — returning saved output ({pinned.get('filename', '?')})")
        result = {**pinned}
        # Preserve narrative_context so downstream stages stay anchored to story brief
        if data.get("narrative_context"):
            result["narrative_context"] = data["narrative_context"]
        return result

    # ── Storyboard / Script: always runs its own handler regardless of mode ──
    # (Sketch uploads put mode='import' which would otherwise bypass narrative_context)
    if node_type in ("storyboard", "script"):
        result = _execute_storyboard(node)
        # If sketch images were uploaded, attach their filenames so concept can use them
        import_files = data.get("importFiles", [])
        if import_files:
            result["sketch_files"] = [f["filename"] for f in import_files if f.get("filename")]
        elif data.get("importFile"):
            result["sketch_files"] = [data["importFile"]]
        return result

    # ── Import mode: pass file through without hitting ComfyUI ───
    if mode == "import":
        import_file = data.get("importFile")
        if not import_file:
            raise ValueError(f"Node '{node_type}' is in Import mode but no file was provided.")

        ext = Path(import_file).suffix.lower()

        if ext in {".glb", ".obj", ".fbx", ".abc", ".usd", ".usda", ".usdc", ".usdz"}:
            return {"type": "mesh",  "filename": import_file}
        if ext in {".hdr", ".exr"} and node_type == "lighting":
            return {"type": "hdri",  "filename": import_file}
        if ext in {".mp4", ".mov", ".avi", ".webm"}:
            return {"type": "video", "filename": import_file, "url": f"/api/file/{import_file}"}
        if ext in AUDIO_EXTS:
            cfg = data.get("config", {})
            return {"type": "audio", "audio_type": cfg.get("audio_type", "music"),
                    "prompt": cfg.get("prompt", ""), "filename": import_file, "url": f"/api/file/{import_file}"}
        # Default: treat as image (already in ComfyUI input dir from upload)
        return {"type": "image", "filename": import_file, "subfolder": "", "img_type": "input",
                "url": f"/api/file/{import_file}"}

    # ── Audio (combined audio + lipsync) ─────────────────────────────────────
    if node_type == "audio":
        return await _execute_media(node, upstream)

    # ── Marketing (social export / brand poster / placement) ─────────────────
    if node_type == "marketing":
        return await _execute_marketing(node, upstream)

    # ── Layout: return structured metadata, no ComfyUI ──
    if node_type == "layout":
        # Auto-fill description from storyboard scene if the user left it blank
        sb_up = next((v for v in upstream.values() if v and v.get("type") in ("script", "storyboard")), None)
        if sb_up:
            nc = sb_up.get("narrative_context", {})
            sb_scene  = nc.get("scene", "") or nc.get("script", "")
            cfg_layout = node["data"].get("config", {})
            if sb_scene and not cfg_layout.get("description", "").strip():
                node = {**node, "data": {**node["data"],
                        "config": {**cfg_layout, "description": sb_scene}}}
        return await _execute_layout(node)

    # ── Lipsync: upload audio to ComfyUI input dir, inject path ──
    if node_type == "lipsync":
        audio_up = next((v for v in upstream.values() if v and v.get("type") == "audio"), None)
        if audio_up:
            audio_filename = await _upload_audio_to_comfy(audio_up)
            data = {**data, "audioFile": audio_filename}

    # ── Shared ComfyUI node availability checker ──────────────────────────────
    async def _node_ok(name):
        try:
            r = await comfy._http.get(f"{comfy.base}/object_info/{name}", timeout=3)
            return r.status_code == 200 and name in r.json()
        except Exception:
            return False

    # ── Concept: check IPAdapter + SDXL ControlNet availability ──────────────
    if node_type == "concept":
        ipa_ok = await _node_ok("IPAdapterUnifiedLoader")
        cn_ok  = await _node_ok("ControlNetApplyAdvanced")

        # Check which ControlNet models actually exist on disk
        sdxl_cn_models = {}
        if _comfy_base_path:
            cn_dir = Path(_comfy_base_path) / "models" / "controlnet"
            for slot, fname in [("pose",  "controlnet-openpose-sdxl.safetensors"),
                                 ("canny", "controlnet-canny-sdxl.safetensors"),
                                 ("depth", "controlnet-depth-sdxl.safetensors")]:
                if (cn_dir / fname).exists():
                    sdxl_cn_models[slot] = fname

        # Check IPAdapter models exist
        ipa_model_ok = False
        if _comfy_base_path and ipa_ok:
            ipa_dir = Path(_comfy_base_path) / "models" / "ipadapter"
            ipa_model_ok = (ipa_dir / "ip-adapter-plus_sdxl_vit-h.safetensors").exists()

        # Check ControlNet preprocessors (comfyui_controlnet_aux)
        pp_ok       = await _node_ok("DWPreprocessor")
        adetailer_ok = await _node_ok("UltralyticsDetectorProvider")

        # Also check which SD1.5 ControlNet models exist as fallback
        sd15_cn_models = {}
        if _comfy_base_path:
            cn_dir = Path(_comfy_base_path) / "models" / "controlnet"
            for slot, fname in [("pose",  "control_v11p_sd15_openpose.pth"),
                                 ("depth", "control_v11f1p_sd15_depth.pth"),
                                 ("canny", "control_v11p_sd15_canny.pth")]:
                if (cn_dir / fname).exists():
                    sd15_cn_models[slot] = fname

        data = {**data,
                "ipadapter_available": ipa_ok and ipa_model_ok,
                "controlnet_available": cn_ok,
                "preprocessors_available": pp_ok,
                "adetailer_available": adetailer_ok,
                "sdxl_cn_models": sdxl_cn_models,
                "sd15_cn_models": sd15_cn_models}

    # ── Storyboard: inject narrative_context + sketch files into concept ──
    if node_type == "concept":
        sb_up = next((v for v in upstream.values() if v and v.get("type") in ("script", "storyboard")), None)
        if sb_up:
            nc = sb_up.get("narrative_context", {})
            data = {**data, "narrative_context": nc}
            # Merge story brief into concept config.
            # Story Brief = world foundation; Concept = visual refinement layer.
            # When both have values, merge them so BOTH inform the generation.
            cfg = data.get("config", {})
            patch = {}
            nc_char   = nc.get("character", "").strip()
            nc_scene  = nc.get("scene",     "").strip()
            nc_script = nc.get("script",    "").strip()
            c_subj    = cfg.get("subject",  "").strip()
            c_scene   = cfg.get("scene",    "").strip()

            if nc_char and c_subj:
                patch["subject"] = f"{nc_char}. {c_subj}"   # brief anchors who, concept adds visual detail
            elif nc_char:
                patch["subject"] = nc_char

            # Extract key compositional cues from the script (POV, group size, room shape).
            # Short scripts pass through verbatim; long ones get cue-extracted so full
            # screenplays don't pollute the prompt with exposition.
            #
            # If a layout sketch ControlNet is already active (from the Layout stage), skip
            # spatial cues (count, arrangement, room shape) — they're encoded in the sketch
            # and repeating them in text dilutes the prompt without improving accuracy.
            has_layout_sketch = bool(data.get("layoutData", {}).get("sketchFile"))
            if has_layout_sketch:
                script_cue = ""  # ControlNet carries spatial info; text carries aesthetics only
            elif len(nc_script) <= 250:
                script_cue = nc_script
            else:
                script_cue = _extract_script_cues(nc_script)
            scene_parts = [s for s in [nc_scene, script_cue, c_scene] if s]
            if scene_parts:
                patch["scene"] = ". ".join(scene_parts)

            # Mood + camera style always flow from story brief (concept can override with its own)
            if nc.get("mood") and not cfg.get("mood"):
                patch["mood"] = nc["mood"]
            if nc.get("camera_style"):
                patch["camera_style"] = nc["camera_style"]

            # Propagate POV and group-scene flags so workflow_builder can adjust
            # negatives and framing without re-parsing the script.
            meta = _extract_script_meta(nc_script)
            if meta.get("is_pov"):
                patch["scene_is_pov"] = True
            if meta.get("n_figures", 0) >= 3:
                patch["scene_group_size"] = meta["n_figures"]

            if patch:
                data = {**data, "config": {**cfg, **patch}}

            # Generate a composition reference image for ControlNet when the script describes
            # a specific spatial layout (e.g. 8 figures in a circle in a round room).
            # First attempt: ComfyUI-generated sketch (real model, better composition cues).
            # Fallback: procedural PIL silhouette image.
            if (meta.get("arrangement") and meta.get("n_figures", 0) >= 2
                    and not data.get("arrangement_cn_file")
                    and not has_layout_sketch):  # layout sketch already provides ControlNet ref
                ckpt      = data.get("config", {}).get("checkpoint") or ""
                scene_ref = (nc_script or nc_scene)[:200]
                stored, _ = await _generate_layout_via_comfy(meta["n_figures"], meta["arrangement"], scene_ref, ckpt)
                if not stored:
                    # PIL fallback — simple silhouette arrangement
                    try:
                        arr_bytes = _generate_arrangement_image(meta["n_figures"], meta["arrangement"])
                        arr_name  = f"arrangement_{meta['arrangement']}_{meta['n_figures']}_{uuid.uuid4().hex[:6]}.png"
                        stored    = await comfy.upload_image_bytes(arr_name, arr_bytes)
                        print(f"[concept] PIL arrangement ref → {stored}")
                    except Exception as e:
                        print(f"[concept] arrangement ref skipped: {e}")
                if stored:
                    data = {**data, "arrangement_cn_file": stored}
            # If storyboard had sketch uploads, use first sketch as concept's start image
            sketches = sb_up.get("sketch_files", [])
            if sketches and not data.get("importFile") and not data.get("importFiles"):
                data = {**data, "importFiles": [{"filename": f} for f in sketches],
                                "importFile": sketches[0]}

    # ── Pass narrative_context through to all visual stages so workflow_builder
    #    can generate from scratch when no upstream image exists.
    #    Also look inside image-type outputs (e.g. concept → render) so the
    #    storyboard narrative flows through multi-hop chains, not just direct edges.
    if node_type not in ("storyboard", "script", "layout", "audio", "marketing"):
        if not data.get("narrative_context"):
            nc_source = next(
                (v for v in upstream.values()
                 if v and (v.get("type") in ("script", "storyboard") or v.get("narrative_context"))),
                None,
            )
            if nc_source:
                nc_val = nc_source.get("narrative_context", {})
                if nc_val:
                    data = {**data, "narrative_context": nc_val}

    # ── Downstream stages: anchor to concept image, add only what the image can't say ──
    # When an upstream image exists, it already encodes subject + scene + style — repeating
    # those appearance tokens in text causes img2img to drift away from the source image.
    # Use the shortest possible anchor: concept_style (user's art-direction words) only.
    # Use concept_prompt only when there is NO upstream image (text-to-image path).
    _STAGE_SUFFIX = {
        "lighting":  "",
        "render":    "highly detailed, sharp focus, 8k resolution, best quality",
        "texture":   "detailed surface textures, pbr materials, crisp detail",
        "composite": "matching lighting, seamless blend, same art style, harmonized",
    }
    if node_type in _STAGE_SUFFIX:
        concept_up = next(
            (v for v in upstream.values() if v and v.get("concept_prompt")), None
        )
        if not concept_up:
            sb_any = next((v for v in upstream.values() if v and v.get("type") in ("script", "storyboard")), None)
            if sb_any:
                concept_up = {"concept_prompt": sb_any.get("narrative_context", {}).get("narrative_brief", "")}
        if concept_up and concept_up.get("concept_prompt"):
            has_upstream_image = any(v and v.get("type") == "image" for v in upstream.values())
            concept_style   = concept_up.get("concept_style", "")
            concept_prompt  = concept_up["concept_prompt"]
            existing_prompt = data.get("config", {}).get("prompt", "").strip()
            suffix          = _STAGE_SUFFIX[node_type]

            if has_upstream_image:
                # Image already encodes the subject — text only specifies the delta:
                # user's style direction + any stage-specific quality tokens.
                # Keep this SHORT (< 40 tokens) so it doesn't override the image signal.
                parts = [p for p in [concept_style, existing_prompt, suffix] if p]
                merged = ", ".join(parts)
            else:
                # No image upstream (text-to-image path) — use full concept anchor.
                nc       = data.get("narrative_context", {})
                nc_anchor = ", ".join(p for p in [nc.get("character",""), nc.get("scene","")] if p)
                if nc_anchor:
                    style_clause = f"in the visual style of {concept_style}" if concept_style else ""
                    parts = [p for p in [nc_anchor, existing_prompt, style_clause, suffix] if p]
                    merged = ", ".join(parts)
                else:
                    if existing_prompt:
                        merged = f"{concept_prompt}, {existing_prompt}"
                    else:
                        merged = f"{concept_prompt}, {suffix}" if suffix else concept_prompt
            data = {**data, "config": {**data.get("config", {}), "prompt": merged}}

    # ── Refine: carry layout sketch forward as structural ControlNet anchor ──────
    # Prevents composition drift when refine img2img's on the concept output.
    if node_type == "refine":
        concept_up = next((v for v in upstream.values() if v and v.get("type") == "image"), None)
        if concept_up and concept_up.get("_layout_sketch"):
            cn_ok = await _node_ok("ControlNetApplyAdvanced")
            pp_ok = await _node_ok("DWPreprocessor")
            sdxl_cn: dict = {}
            sd15_cn: dict = {}
            if _comfy_base_path:
                cn_dir = Path(_comfy_base_path) / "models" / "controlnet"
                for slot, fname in [("canny", "controlnet-canny-sdxl.safetensors")]:
                    if (cn_dir / fname).exists():
                        sdxl_cn[slot] = fname
                for slot, fname in [("canny", "control_v11p_sd15_canny.pth")]:
                    if (cn_dir / fname).exists():
                        sd15_cn[slot] = fname
            data = {**data,
                    "layoutAnchorSketch": concept_up["_layout_sketch"],
                    "controlnet_available": cn_ok,
                    "preprocessors_available": pp_ok,
                    "sdxl_cn_models": sdxl_cn,
                    "sd15_cn_models": sd15_cn}

    # ── Render / Lighting / Texture: inject IPAdapter availability for reference embedding ─
    if node_type in ("render", "lighting", "texture"):
        ipa_ok = await _node_ok("IPAdapterUnifiedLoader")
        ipa_model_ok = False
        if _comfy_base_path and ipa_ok:
            ipa_dir = Path(_comfy_base_path) / "models" / "ipadapter"
            ipa_model_ok = (ipa_dir / "ip-adapter-plus_sdxl_vit-h.safetensors").exists()
        data = {**data, "ipadapter_available": ipa_ok and ipa_model_ok}
        # Pass available checkpoints so lighting IC-Light can find an SD1.5 model
        if node_type == "lighting" and _comfy_base_path:
            ckpt_dir = Path(_comfy_base_path) / "models" / "checkpoints"
            available_ckpts = [f.name for f in ckpt_dir.iterdir() if f.suffix in (".safetensors", ".ckpt", ".pt")] if ckpt_dir.exists() else []
            data = {**data, "available_checkpoints": available_ckpts}

    # ── Inject layout upstream into concept ControlNet data ───────
    if node_type == "concept":
        layout_up = next((v for v in upstream.values() if v and v.get("type") == "layout"), None)
        if layout_up:
            data = {**data, "layoutData": layout_up}
            # Propagate figure count from layout so workflow_builder enforces it in the prompt
            n_fig = layout_up.get("n_figures", 0)
            if n_fig >= 2:
                cfg = data.get("config", {})
                if not cfg.get("scene_group_size"):
                    data = {**data, "config": {**cfg, "scene_group_size": n_fig}}
            # If layout produced a sketch image AND the user didn't upload their own reference,
            # pass it as the img2img anchor so concept builds on the rough composition instead
            # of generating from pure noise — closer to the 3D "grey render → paint-over" flow.
            sketch = layout_up.get("sketchFile") or layout_up.get("layoutImageFile")
            has_user_import = bool(data.get("importFile") or data.get("importFiles"))
            if sketch and not has_user_import:
                data = {**data, "layoutAnchorFile": sketch}
        # If importFile was a transparent PNG, pass the alpha version for inpainting
        import_file = data.get("importFile")
        if import_file:
            alpha_name = _alpha_map.get(import_file)
            if alpha_name:
                data = {**data, "importFileAlpha": alpha_name}

    # ── Merge script + audio upstream into sequence ───────────────
    if node_type == "sequence":
        # Check VHS availability so the workflow builder can fall back to SaveAnimatedWEBP
        try:
            r = await comfy._http.get(f"{comfy.base}/object_info/VHS_VideoCombine", timeout=3)
            vhs_ok = r.status_code == 200 and "VHS_VideoCombine" in r.json()
        except Exception:
            vhs_ok = False
        # Check AnimateDiff availability — falls back to sdxl_vid if not installed
        try:
            r = await comfy._http.get(f"{comfy.base}/object_info/ADE_AnimateDiffLoaderWithContext", timeout=3)
            animatediff_ok = r.status_code == 200 and "ADE_AnimateDiffLoaderWithContext" in r.json()
        except Exception:
            animatediff_ok = False
        # Detect available SD1.5 checkpoints for AnimateDiff (requires SD1.5 base, NOT SDXL)
        sd15_ckpts: list[str] = []
        if _comfy_base_path:
            ckpt_dir = Path(_comfy_base_path) / "models" / "checkpoints"
            _sdxl_kw = ("xl", "sdxl", "juggernaut", "realvis", "playground", "dreamshaperxl",
                        "flux", "sd3", "cascade", "aura", "hunyuan", "kolors")
            if ckpt_dir.exists():
                for f in ckpt_dir.iterdir():
                    if f.suffix in (".safetensors", ".ckpt", ".pt"):
                        fname_lower = f.name.lower()
                        if not any(k in fname_lower for k in _sdxl_kw):
                            sd15_ckpts.append(f.name)
        # Detect available Wan2.1 diffusion models so workflow builder can auto-select
        wan_models: list[str] = []
        if _comfy_base_path:
            dm_dir = Path(_comfy_base_path) / "models" / "diffusion_models"
            if dm_dir.exists():
                wan_models = [f.name for f in dm_dir.iterdir()
                              if f.suffix in (".safetensors", ".pt", ".ckpt")
                              and "wan" in f.name.lower()]
        # Collect ALL checkpoints (SDXL + SD1.5) so sdxl fallback can auto-select
        all_ckpts: list[str] = []
        if _comfy_base_path:
            ckpt_dir2 = Path(_comfy_base_path) / "models" / "checkpoints"
            if ckpt_dir2.exists():
                all_ckpts = [f.name for f in ckpt_dir2.iterdir()
                             if f.suffix in (".safetensors", ".ckpt", ".pt")]
        data = {**data, "vhs_available": vhs_ok, "animatediff_available": animatediff_ok,
                "sd15_checkpoints": sd15_ckpts, "wan_models_available": wan_models,
                "all_checkpoints": all_ckpts}

        cfg_patch = {}

        # For sequence, extract ONLY motion-relevant cues from upstream context.
        # The concept image already encodes subject/scene/style — repeating appearance
        # descriptions in the motion prompt confuses the video model.
        # Wan2.1's UMT5 encoder works best with short, motion-specific prompts (~20 tokens).
        _MOOD_TO_MOTION = {
            "cinematic":  "slow cinematic push",
            "dramatic":   "dramatic slow motion, tension building",
            "dreamlike":  "dreamy floating drift, soft ambient motion",
            "gritty":     "gritty handheld motion, raw energy",
            "euphoric":   "energetic flowing motion, uplifting movement",
            "horror":     "creeping slow push, unsettling subtle movement",
            "whimsical":  "gentle playful sway, light floating motion",
            "action":     "fast dynamic motion, kinetic energy",
        }
        _CAMERA_TO_MOTION = {
            "smooth":     "smooth camera glide",
            "handheld":   "subtle handheld sway",
            "dolly":      "slow dolly push toward subject",
            "orbital":    "smooth orbit around subject",
            "static":     "locked camera, subject moves",
        }

        script_up = next((v for v in upstream.values() if v and v.get("type") in ("script", "storyboard")), None)
        if script_up:
            nc   = script_up.get("narrative_context", {})
            mood = (nc.get("mood") or script_up.get("mood", "")).lower().strip()
            cam  = (nc.get("camera_style") or script_up.get("camera", "")).lower().strip()
            existing_story = data.get("config", {}).get("story", "").strip()
            if not existing_story:
                motion_parts = [p for p in [
                    _MOOD_TO_MOTION.get(mood, ""),
                    _CAMERA_TO_MOTION.get(cam, ""),
                ] if p]
                if motion_parts:
                    cfg_patch["story"] = ", ".join(motion_parts)

        audio_up = next((v for v in upstream.values() if v and v.get("type") == "audio"), None)
        if audio_up:
            audio_type = audio_up.get("audio_type", "music")
            motion_map = {"music": "smooth", "sfx": "dynamic", "ambient": "static", "mixed": "dynamic"}
            fps_map    = {"music": "24",     "sfx": "30",      "ambient": "24",     "mixed": "30"}
            existing   = data.get("config", {})
            if not existing.get("motion_style"):
                cfg_patch["motion_style"] = motion_map.get(audio_type, "smooth")
            if not existing.get("fps"):
                cfg_patch["fps"] = fps_map.get(audio_type, "24")

        if cfg_patch:
            data = {**data, "config": {**data.get("config", {}), **cfg_patch}}

    # ── Mesh: background removal preprocessing (rembg) ───────────
    # Remove bg → white fill → upload to ComfyUI so TripoSR/Hunyuan3D gets a
    # clean isolated subject, which dramatically improves 3D reconstruction.
    if node_type == "mesh" and _REMBG_AVAILABLE and data.get("config", {}).get("remove_bg", "yes") != "no":
        img_up = next((v for v in upstream.values() if v and v.get("type") == "image"), None)
        if img_up:
            try:
                # Fetch the source image (either from ComfyUI output or our upload dir)
                src_filename = img_up.get("filename", "")
                src_type     = img_up.get("img_type", img_up.get("type", "output"))
                # Fetch source image from ComfyUI (either input or output type)
                img_type_param = "input" if src_type == "input" else "output"
                r = await comfy._http.get(
                    f"{comfy.base}/view",
                    params={"filename": src_filename, "subfolder": img_up.get("subfolder", ""), "type": img_type_param},
                    timeout=30,
                )
                src_bytes = r.content

                # Remove background and composite onto white — all in memory
                nobg_bytes = rembg_remove(src_bytes)
                img_rgba   = PILImage.open(io.BytesIO(nobg_bytes)).convert("RGBA")
                white = PILImage.new("RGB", img_rgba.size, (255, 255, 255))
                white.paste(img_rgba, mask=img_rgba.split()[3])
                out = io.BytesIO()
                white.save(out, format="PNG")
                nobg_name = f"mesh_nobg_{uuid.uuid4().hex[:8]}.png"
                await comfy.upload_image_bytes(nobg_name, out.getvalue())

                print(f"[mesh] background removed → {nobg_name}")
                upstream = {**upstream, "_nobg": {
                    "type": "image", "filename": nobg_name,
                    "subfolder": "", "img_type": "input",
                }}
            except Exception as e:
                print(f"[mesh] rembg failed (non-fatal, using original): {e}")

    # ── LLM prompt enrichment (Gemma 3 via Ollama, concept stage only) ──────────
    if _LLM_ENABLED and node_type == "concept":
        cfg_now = data.get("config", {})
        _desc = " ".join(p for p in [
            cfg_now.get("subject", ""), cfg_now.get("scene", ""), cfg_now.get("prompt", "")
        ] if p).strip()
        if _desc:
            _enriched = await _llm.enrich_concept_prompt(
                _desc,
                style=cfg_now.get("style_preset", ""),
                mood=cfg_now.get("mood", ""),
            )
            if _enriched:
                data = {**data, "_llm_enriched": _enriched}
                print(f"[llm] enriched concept — text_g: {_enriched['text_g'][:60]}…")

    # ── Promote layout sketch → synthetic image when no real image is upstream ──
    # When render is off and layout feeds sequence/audio directly, the layout result
    # has type="layout" which workflow_builder._find("image") won't match.
    # Inject the sketchFile as a synthetic image so downstream stages have a start frame.
    if node_type not in ("storyboard", "script", "layout", "concept"):
        has_image = any(v and v.get("type") == "image" for v in upstream.values())
        if not has_image:
            layout_up = next((v for v in upstream.values() if v and v.get("type") == "layout"), None)
            if layout_up:
                sketch = layout_up.get("sketchFile") or layout_up.get("poseFile") or layout_up.get("depthFile")
                if sketch:
                    upstream = {**upstream, "_layout_img": {
                        "type":     "image",
                        "filename": sketch,
                        "subfolder": "",
                        "img_type": "input",
                    }}
                    print(f"[{node_type}] no upstream image — promoting layout sketch '{sketch}' as start frame")

    # ── Generate / Refine: build and submit a ComfyUI workflow ───
    workflow = builder.build(node_type, data, upstream)

    if workflow is None:
        # No upstream image — if the node has its own importFile, treat that as
        # a synthetic upstream so stages like Lighting/Mesh can start from scratch.
        import_file = data.get("importFile")
        if import_file:
            synthetic = {"type": "image", "filename": import_file,
                         "subfolder": "", "img_type": "input"}
            workflow = builder.build(node_type, data,
                                     {"_import": synthetic})

    if workflow is None:
        # Still nothing — pass whatever upstream exists through unchanged
        for v in upstream.values():
            if v:
                return v
        return {"type": "passthrough"}

    _STAGE_TIMEOUTS = {
        "render":   1800,   # hires_fix at 2048 wide can take 15-20 min on M1 Max
        "sequence": 1800,   # AnimateDiff / Wan2.1 81-frame generation
        "texture":  1200,
        "lipsync":  1200,
    }
    job_timeout = _STAGE_TIMEOUTS.get(node_type, 600)

    # ── Multi-clip sequence: generate N clips and concatenate them ───────────
    if node_type == "sequence":
        cfg_seq   = data.get("config", {})
        num_clips = max(1, int(cfg_seq.get("num_clips", 1)))
        if num_clips > 1:
            result = await _generate_multi_clip(
                workflow, num_clips, job_timeout, cfg_seq, comfy
            )
            if result.get("url", "").startswith(comfy.base + "/view"):
                result = {**result, "url": _PIPELINE_BASE + "/api/comfy" + result["url"][len(comfy.base):]}
            return result

    used_seed = _extract_seed(workflow)
    prompt_id = await comfy.submit(workflow)
    result    = await comfy.wait_for_result(prompt_id, timeout=job_timeout)
    # Rewrite direct ComfyUI URLs through our proxy so the browser never hits ComfyUI
    # directly — avoids CORS errors when displaying output images.
    if result.get("url", "").startswith(comfy.base + "/view"):
        result = {**result, "url": _PIPELINE_BASE + "/api/comfy" + result["url"][len(comfy.base):]}
    # Surface the seed actually used so the UI can show it and let the user lock onto
    # a result they like — the basis of controlled, non-gamble iteration.
    if used_seed is not None and "seed" not in result:
        result = {**result, "seed": used_seed}
    # Stamp concept results so downstream stages stay anchored to the vision.
    # concept_prompt  = the full merged prompt (subject + scene + user text + narrative brief)
    # narrative_context = propagated so render/lighting/texture can all access the story brief
    if node_type == "concept":
        cfg_final = data.get("config", {})
        nc        = data.get("narrative_context", {})
        # concept_style = what the user typed as style inspiration (raw prompt field)
        # concept_prompt = full merged description for downstream reference
        concept_style = cfg_final.get("prompt", "").strip()
        cp_parts = [p for p in [
            cfg_final.get("subject", ""),
            cfg_final.get("scene",   ""),
            concept_style,
            nc.get("narrative_brief", ""),
        ] if p]
        seen, deduped = set(), []
        for p in cp_parts:
            if p not in seen:
                seen.add(p); deduped.append(p)
        concept_prompt = ", ".join(deduped)
        if concept_prompt:
            result = {**result, "concept_prompt": concept_prompt}
        if concept_style:
            result = {**result, "concept_style": concept_style}
        if nc:
            result = {**result, "narrative_context": nc}
        # Propagate layout sketch reference so refine/render can use it as ControlNet anchor,
        # preventing composition drift across the full pipeline chain.
        layout_sketch = data.get("layoutData", {}).get("sketchFile")
        if layout_sketch:
            result = {**result, "_layout_sketch": layout_sketch}
    return result


# ── Script stage (no ComfyUI — just formats story data for Sequence) ─────────

async def _execute_layout(node: dict) -> dict:
    """Layout metadata — reference files + shot info passed to Concept.

    If the user filled in a description but didn't upload a sketch, auto-generates
    a composition sketch via ComfyUI and uses it as the sketch/lines ControlNet ref.
    """
    data        = node["data"]
    cfg         = node["data"].get("config", {})
    sketch_file = data.get("zone1File")
    description = cfg.get("description", "").strip()

    # Extract explicit count — prefer the dedicated field, fall back to NLP parse
    explicit_count = int(cfg.get("num_figures", 0) or 0)
    meta = _extract_script_meta(description)
    n_figures = explicit_count or meta.get("n_figures", 0)
    arrangement = meta.get("arrangement", "")

    # Auto-generate sketch when description is given but no sketch was uploaded
    if description and not sketch_file:
        print(f"[layout] no sketch uploaded — generating from description: {description[:80]}")
        generated, err = await _generate_layout_via_comfy(
            n_figures,
            arrangement,
            description,
            "",  # auto-detect checkpoint
        )
        if generated:
            sketch_file = generated
            print(f"[layout] auto-generated sketch: {sketch_file}")
        else:
            print(f"[layout] sketch generation failed ({err}), proceeding without sketch")

    # When count is specified but no sketch generated yet, make a procedural silhouette reference
    if n_figures >= 2 and not sketch_file:
        try:
            arr_bytes = _generate_arrangement_image(n_figures, arrangement)
            arr_name  = f"layout_count_{n_figures}_{uuid.uuid4().hex[:6]}.png"
            sketch_file = await comfy.upload_image_bytes(arr_name, arr_bytes)
            print(f"[layout] procedural {n_figures}-figure arrangement → {sketch_file}")
        except Exception as e:
            print(f"[layout] procedural arrangement skipped: {e}")

    result = {
        "type":        "layout",
        "poseFile":    data.get("importFile"),
        "depthFile":   data.get("directionFile"),
        "sketchFile":  sketch_file,
        "shot_type":   cfg.get("shot_type",   ""),
        "cn_strength": float(cfg.get("cn_strength", 0.85)),
        "description": description,
        "n_figures":   n_figures,   # propagated to concept for count-enforcement
    }
    if sketch_file:
        result["url"] = f"{_PIPELINE_BASE}/api/comfy/view?filename={sketch_file}&subfolder=&type=output"
    return result


def _execute_storyboard(node: dict) -> dict:
    cfg = node["data"].get("config", {})
    character    = cfg.get("character",    "")
    scene        = cfg.get("scene",        "")
    script_text  = cfg.get("script",  cfg.get("story", ""))
    shots        = cfg.get("shots",        "")
    mood         = cfg.get("mood",         "")
    camera_style = cfg.get("camera_style", "")

    # Assemble a narrative_brief string that downstream stages use as a style anchor
    brief_parts = []
    if character:  brief_parts.append(character)
    if scene:      brief_parts.append(scene)
    if mood:       brief_parts.append(f"{mood} mood")
    narrative_brief = ", ".join(brief_parts)

    return {
        "type": "storyboard",
        "narrative_context": {
            "character":     character,
            "scene":         scene,
            "script":        script_text,
            "shots":         shots,
            "mood":          mood,
            "camera_style":  camera_style,
            "narrative_brief": narrative_brief,
        },
        # Legacy fields for sequence stage compatibility
        "story":  script_text or shots,
        "shots":  shots,
        "mood":   mood,
        "camera": camera_style,
    }


# ── Audio generation ─────────────────────────────────────────────────────────

async def _upload_audio_to_comfy(audio_result: dict) -> str:
    """Ensure an audio file is available in ComfyUI's input directory."""
    # Audio imports go to ComfyUI directly at upload time — nothing to do here.
    filename = audio_result.get("filename", "")
    return filename


async def _execute_audio(node: dict, data_override: dict | None = None) -> dict:
    data     = data_override or node["data"]
    cfg      = data.get("config", {})
    atype    = cfg.get("audio_type", "music")
    prompt   = cfg.get("prompt", "cinematic orchestral score")
    duration = max(1, min(int(cfg.get("duration", 10)), 120))

    if atype == "voice":
        api_key  = cfg.get("elevenlabs_api_key", "").strip()
        voice_id = cfg.get("voice_id", "21m00Tcm4TlvDq8ikWAM").strip()
        if not api_key:
            raise ValueError("ElevenLabs API key is required for voice generation. Add it to the Audio node.")

        import httpx
        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.post(
                f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
                headers={"xi-api-key": api_key, "Content-Type": "application/json"},
                json={
                    "text": prompt,
                    "model_id": "eleven_monolingual_v1",
                    "voice_settings": {
                        "stability":        float(cfg.get("stability",  0.5)),
                        "similarity_boost": float(cfg.get("similarity", 0.75)),
                    },
                },
            )
        if resp.status_code != 200:
            raise ValueError(f"ElevenLabs error {resp.status_code}: {resp.text[:200]}")

        filename = f"audio_{uuid.uuid4().hex[:8]}.mp3"
        (_AUDIO_TEMP_DIR / filename).write_bytes(resp.content)
        return {"type": "audio", "audio_type": atype, "prompt": prompt, "filename": filename, "url": f"/api/file/{filename}"}

    else:
        # MusicGen (music) or AudioGen (sfx) via Meta's audiocraft library
        try:
            import torch
            import torchaudio
            from audiocraft.models import AudioGen, MusicGen
        except ImportError:
            print("[audio] audiocraft not installed — skipping audio generation")
            return {
                "type": "audio", "audio_type": atype,
                "prompt": prompt, "skipped": True,
                "skip_reason": "audiocraft not installed — run: pip install audiocraft",
            }

        model_key = cfg.get("model", "facebook/musicgen-small")
        loop = asyncio.get_event_loop()

        def _generate():
            if atype == "sfx":
                m = AudioGen.get_pretrained(model_key if "audiogen" in model_key else "facebook/audiogen-medium")
            else:
                m = MusicGen.get_pretrained(model_key)
            m.set_generation_params(duration=duration)
            return m.generate([prompt]), m.sample_rate

        wav, sample_rate = await loop.run_in_executor(None, _generate)

        filename = f"audio_{uuid.uuid4().hex[:8]}.wav"
        torchaudio.save(str(_AUDIO_TEMP_DIR / filename), wav[0].cpu(), sample_rate)
        return {"type": "audio", "audio_type": atype, "prompt": prompt, "filename": filename, "url": f"/api/file/{filename}"}


# ── Media (audio + optional automatic lip-sync) ──────────────────────────────

async def _execute_media(node: dict, upstream: dict) -> dict:
    """Execute the combined Media node: generate audio, then run lip-sync if applicable."""
    data = node["data"]
    cfg  = data.get("config", {})

    # Auto-derive audio prompt from storyboard if none provided
    script_up = next((v for v in upstream.values() if v and v.get("type") in ("script", "storyboard")), None)
    if script_up and not cfg.get("prompt", "").strip():
        nc     = script_up.get("narrative_context", {})
        mood   = nc.get("mood",         script_up.get("mood",   ""))
        camera = nc.get("camera_style", script_up.get("camera", ""))
        story  = nc.get("script",       script_up.get("story",  ""))
        atype  = cfg.get("audio_type", "music")

        if atype == "voice" and story:
            # Voice TTS: use the script text directly as the spoken content
            data = {**data, "config": {**cfg, "prompt": story}}
        else:
            mood_music = {
                "cinematic": "cinematic orchestral score, sweeping strings, epic",
                "dramatic":  "dramatic tense score, low brass, rising tension",
                "dreamlike": "ethereal ambient, slow reverb pads, dreamy atmosphere",
                "gritty":    "gritty industrial beats, distorted textures, raw",
                "euphoric":  "euphoric uplifting score, bright synths, energetic",
            }
            camera_suffix = {"dolly": "slow building tension", "orbital": "swirling circular motion", "static": "ambient minimal movement"}
            parts = [mood_music.get(mood, "cinematic score")]
            if story: parts.append(story.split(".")[0])
            if camera in camera_suffix: parts.append(camera_suffix[camera])
            data = {**data, "config": {**cfg, "prompt": ", ".join(parts)}}
        cfg = data["config"]

    audio_result = await _execute_audio(node, data)

    # Decide whether to run lip-sync
    lipsync_enabled = cfg.get("lipsync_enabled", "auto")
    img_up = next((v for v in upstream.values() if v and v.get("type") == "image"), None)

    should_lipsync = (
        lipsync_enabled == "yes"
        or (lipsync_enabled == "auto" and img_up is not None)
    )

    if not should_lipsync or img_up is None:
        return audio_result

    # Upload audio to ComfyUI and run lipsync via workflow builder
    try:
        try:
            r = await comfy._http.get(f"{comfy.base}/object_info/VHS_VideoCombine", timeout=3)
            vhs_ok = r.status_code == 200 and "VHS_VideoCombine" in r.json()
        except Exception:
            vhs_ok = False
        audio_filename = await _upload_audio_to_comfy(audio_result)
        lipsync_data = {**data, "audioFile": audio_filename, "vhs_available": vhs_ok}
        lipsync_node = {**node, "type": "lipsync", "data": lipsync_data}
        lipsync_upstream = {**upstream, "_audio": audio_result}
        workflow = builder.build("lipsync", lipsync_data, lipsync_upstream)
        if workflow:
            prompt_id = await comfy.submit(workflow)
            result    = await comfy.wait_for_result(prompt_id)
            if result.get("url", "").startswith(comfy.base + "/view"):
                result = {**result, "url": _PIPELINE_BASE + "/api/comfy" + result["url"][len(comfy.base):]}
            return result
    except Exception as e:
        print(f"[media] lipsync failed (returning audio only): {e}")

    return audio_result


# ── Marketing (social export / poster / placement) ───────────────────────────

_PLATFORM_SIZES = {
    "instagram_post":  (1080, 1080),
    "instagram_story": (1080, 1920),
    "youtube":         (1280, 720),
    "x_twitter":       (1600, 900),
    "linkedin":        (1200, 627),
}

async def _execute_marketing(node: dict, upstream: dict) -> dict:
    data = node["data"]
    cfg  = data.get("config", {})
    mkt_mode = cfg.get("marketing_mode", "social")

    # Use importFile override if provided, else first upstream image
    import_file = data.get("importFile")
    img_up = None
    if import_file:
        img_up = {"type": "image", "filename": import_file,
                  "subfolder": "", "img_type": "input",
                  "url": f"/api/file/{import_file}"}
    else:
        img_up = next((v for v in upstream.values() if v and v.get("type") in ("image", "video")), None)

    if mkt_mode == "social":
        if not img_up:
            raise ValueError("Marketing (social export) requires an upstream image.")
        platform = cfg.get("platform", "instagram_post")
        target_w, target_h = _PLATFORM_SIZES.get(platform, (1080, 1080))

        # Fetch source image
        src_filename = img_up.get("filename", "")
        src_type     = img_up.get("img_type", img_up.get("type", "output"))
        img_type_param = "input" if src_type == "input" else "output"
        r = await comfy._http.get(
            f"{comfy.base}/view",
            params={"filename": src_filename, "subfolder": img_up.get("subfolder", ""), "type": img_type_param},
            timeout=30,
        )
        src_bytes = r.content

        pil_img = PILImage.open(io.BytesIO(src_bytes)).convert("RGB")

        # Smart crop: resize to fill, then center crop — all in memory
        src_w, src_h = pil_img.size
        scale = max(target_w / src_w, target_h / src_h)
        new_w, new_h = int(src_w * scale), int(src_h * scale)
        pil_img = pil_img.resize((new_w, new_h), PILImage.LANCZOS)
        left = (new_w - target_w) // 2
        top  = (new_h - target_h) // 2
        pil_img = pil_img.crop((left, top, left + target_w, top + target_h))

        out = io.BytesIO()
        pil_img.save(out, format="PNG")
        out_name = f"marketing_{platform}_{uuid.uuid4().hex[:8]}.png"
        await comfy.upload_image_bytes(out_name, out.getvalue())
        return {"type": "image", "filename": out_name, "url": f"/api/file/{out_name}",
                "platform": platform, "size": f"{target_w}×{target_h}"}

    if mkt_mode == "trailer":
        # Trailer requires ffmpeg — simplified: return a message for now
        return {"type": "trailer_note", "message": "Trailer export: use your sequence output with ffmpeg -i seq.mp4 -vf 'scale=1920:1080' trailer.mp4"}

    # poster / placement — ComfyUI workflow
    workflow = builder.build("marketing", data, upstream)
    if workflow is None:
        return img_up or {"type": "passthrough"}
    prompt_id = await comfy.submit(workflow)
    result    = await comfy.wait_for_result(prompt_id)
    if result.get("url", "").startswith(comfy.base + "/view"):
        result = {**result, "url": _PIPELINE_BASE + "/api/comfy" + result["url"][len(comfy.base):]}
    return result


# ── Frontend (built by `npm run build`) ──────────────────────────────────────

if STATIC_DIR.exists():
    assets_dir = STATIC_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        file = STATIC_DIR / full_path
        if file.exists() and file.is_file():
            return FileResponse(file)
        index = STATIC_DIR / "index.html"
        if index.exists():
            return FileResponse(index)
        return JSONResponse({"detail": "Not Found"}, status_code=404)


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    uvicorn.run(
        "pipeline_server:app",
        host="0.0.0.0",
        port=8765,
        reload=True,
        log_level="info",
    )
