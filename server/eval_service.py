"""
eval_service.py — Post-generation image evaluator (optional / removable).

After each concept-stage image is generated, this module:
  1. Downloads the image bytes
  2. Runs BLIP VQA (local, free, Salesforce/blip-vqa-base — ~1.5 GB one-time download)
     to ask targeted questions about what's actually in the image
  3. Compares answers against what the prompt expected
  4. Returns a structured { caption, checks, score } report

To disable: delete this file and remove the eval block in pipeline_server.py.

Model cache: ~/.cache/huggingface/hub/  (downloaded once, reused forever)
"""

from __future__ import annotations
import asyncio
import io
import re
from concurrent.futures import ThreadPoolExecutor

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="eval")

# ── Lazy model loader ─────────────────────────────────────────────────────────

_vqa_model     = None
_vqa_processor = None
_cap_model     = None
_cap_processor = None
_model_device  = None
_models_loaded = False
_load_lock     = asyncio.Lock()


def _load_models_sync():
    global _vqa_model, _vqa_processor, _cap_model, _cap_processor, _model_device, _models_loaded
    if _models_loaded:
        return

    import torch
    from transformers import BlipProcessor, BlipForQuestionAnswering, BlipForConditionalGeneration

    device = (
        "mps"  if torch.backends.mps.is_available() else
        "cuda" if torch.cuda.is_available()         else
        "cpu"
    )
    _model_device = device
    print(f"[eval] loading BLIP models on {device}…")

    _vqa_processor = BlipProcessor.from_pretrained("Salesforce/blip-vqa-base")
    _vqa_model     = BlipForQuestionAnswering.from_pretrained("Salesforce/blip-vqa-base").to(device)
    _vqa_model.eval()

    _cap_processor = BlipProcessor.from_pretrained("Salesforce/blip-image-captioning-base")
    _cap_model     = BlipForConditionalGeneration.from_pretrained("Salesforce/blip-image-captioning-base").to(device)
    _cap_model.eval()

    _models_loaded = True
    print("[eval] BLIP models ready")


async def _ensure_models():
    async with _load_lock:
        if not _models_loaded:
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(_executor, _load_models_sync)


# ── Inference helpers (run in thread pool) ────────────────────────────────────

def _caption_sync(image_bytes: bytes) -> str:
    from PIL import Image
    import torch

    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    inputs = _cap_processor(img, return_tensors="pt").to(_model_device)
    with torch.no_grad():
        out = _cap_model.generate(**inputs, max_new_tokens=80)
    return _cap_processor.decode(out[0], skip_special_tokens=True)


def _ask_sync(image_bytes: bytes, question: str) -> str:
    from PIL import Image
    import torch

    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    inputs = _vqa_processor(img, question, return_tensors="pt").to(_model_device)
    with torch.no_grad():
        out = _vqa_model.generate(**inputs, max_new_tokens=20)
    return _vqa_processor.decode(out[0], skip_special_tokens=True).strip().lower()


# ── Public API ────────────────────────────────────────────────────────────────

async def evaluate(image_bytes: bytes, positive_prompt: str, meta: dict) -> dict:
    """
    Evaluate a generated image against what the prompt asked for.

    meta keys (all optional):
      n_figures     int   — expected number of people
      arrangement   str   — "circle", "grid", "row", etc.
      is_pov        bool  — first-person camera perspective expected
      has_circ_room bool  — circular/round room expected (not circular frame)

    Returns:
      {
        caption: str,
        checks: [{ label, question, answer, pass: bool, detail: str }, ...],
        score: float,   # 0.0–1.0
      }
    """
    await _ensure_models()
    loop = asyncio.get_event_loop()

    # Caption
    caption = await loop.run_in_executor(_executor, _caption_sync, image_bytes)

    n_figures    = int(meta.get("n_figures", 0) or 0)
    arrangement  = str(meta.get("arrangement", "") or "")
    is_pov       = bool(meta.get("is_pov", False))
    has_circ_room = bool(meta.get("has_circ_room", False))

    checks = []

    # ── Check: people count ───────────────────────────────────────────────────
    if n_figures >= 2:
        q   = "How many people are in the image?"
        ans = await loop.run_in_executor(_executor, _ask_sync, image_bytes, q)
        expected_words = {
            2: {"two", "2"}, 3: {"three", "3"}, 4: {"four", "4"},
            5: {"five", "5"}, 6: {"six", "6"}, 7: {"seven", "7"},
            8: {"eight", "8"}, 9: {"nine", "9"}, 10: {"ten", "10"},
        }
        nums_in_ans = set(re.findall(r'\b(?:one|two|three|four|five|six|seven|eight|nine|ten|\d+)\b', ans))
        want = expected_words.get(n_figures, {str(n_figures)})
        passed = bool(nums_in_ans & want)
        detail = f"Expected {n_figures}, model says: \"{ans}\""
        checks.append({"label": f"{n_figures} figures visible", "question": q, "answer": ans, "pass": passed, "detail": detail})

    # ── Check: circular arrangement ───────────────────────────────────────────
    if arrangement == "circle" and n_figures >= 2:
        q   = "Are the people arranged in a circle or ring?"
        ans = await loop.run_in_executor(_executor, _ask_sync, image_bytes, q)
        passed = any(w in ans for w in ("yes", "circle", "ring", "circular"))
        checks.append({"label": "Circular arrangement", "question": q, "answer": ans, "pass": passed, "detail": ans})

    # ── Check: POV / eye-level ────────────────────────────────────────────────
    if is_pov:
        q   = "Is this image shown from a first-person point of view?"
        ans = await loop.run_in_executor(_executor, _ask_sync, image_bytes, q)
        passed = any(w in ans for w in ("yes", "first", "person", "pov"))
        checks.append({"label": "First-person POV camera", "question": q, "answer": ans, "pass": passed, "detail": ans})

    # ── Check: circular room (not fisheye frame) ──────────────────────────────
    if has_circ_room:
        # Positive: room should look round
        q1   = "Is the room or space in the image circular or round?"
        ans1 = await loop.run_in_executor(_executor, _ask_sync, image_bytes, q1)
        room_round = any(w in ans1 for w in ("yes", "circular", "round", "oval"))

        # Negative: no fisheye / circular border frame
        q2   = "Is there a circular border, fisheye lens distortion, or circular crop around the image?"
        ans2 = await loop.run_in_executor(_executor, _ask_sync, image_bytes, q2)
        no_fisheye = not any(w in ans2 for w in ("yes", "circular", "fisheye", "round border", "border"))

        passed = room_round and no_fisheye
        detail = f"Round room: {ans1} | Fisheye frame: {ans2}"
        checks.append({"label": "Circular room (no fisheye frame)", "question": f"{q1} / {q2}", "answer": detail, "pass": passed, "detail": detail})

    # ── Check: no tunnel/portal (when POV + circular room) ───────────────────
    if is_pov and has_circ_room:
        q   = "Does the image look like a tunnel or portal view?"
        ans = await loop.run_in_executor(_executor, _ask_sync, image_bytes, q)
        passed = not any(w in ans for w in ("yes", "tunnel", "portal"))
        checks.append({"label": "No tunnel/portal distortion", "question": q, "answer": ans, "pass": passed, "detail": ans})

    score = (sum(1 for c in checks if c["pass"]) / len(checks)) if checks else None

    return {"caption": caption, "checks": checks, "score": round(score, 2)}


def extract_meta_from_prompt(positive_prompt: str, stage_data: dict) -> dict:
    """Pull evaluation metadata from the stage data dict and/or positive prompt."""
    prompt_lower = positive_prompt.lower()

    # n_figures: prefer explicit stage data, fall back to regex scan of prompt
    n = int(stage_data.get("scene_group_size") or 0)
    if not n:
        m = re.search(r'\b(\d+)\s+(?:people|persons?|figures?|characters?|individuals?)\b', prompt_lower)
        if m:
            n = int(m.group(1))

    # arrangement
    arr = stage_data.get("scene_arrangement", "")
    if not arr and "circle" in prompt_lower:
        arr = "circle"

    # POV
    is_pov = bool(stage_data.get("scene_is_pov")) or any(
        kw in prompt_lower for kw in ("point of view", "pov", "eye level", "eye-level", "protagonist's standing")
    )

    # Circular room
    has_circ_room = any(kw in prompt_lower for kw in (
        "circular room", "round room", "round building", "curved wall", "walls curving"
    ))

    return {
        "n_figures":    n,
        "arrangement":  arr,
        "is_pov":       is_pov,
        "has_circ_room": has_circ_room,
    }


# ── Patch generation — maps failures to concrete parameter adjustments ────────

_COUNT_WORDS = {
    2: "two", 3: "three", 4: "four", 5: "five",
    6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten",
}

def generate_patch(checks: list[dict], meta: dict, prev_patch: dict | None = None) -> dict:
    """
    Given a list of eval checks (from evaluate()), return a patch dict that the
    pipeline server merges into the next run's parameters to fix what failed.

    Patches accumulate across retries — each call starts from prev_patch and
    escalates adjustments for checks that are still failing.

    Patch keys:
      positive_suffix  str   — extra tokens appended to positive prompt
      negative_suffix  str   — extra tokens appended to negative prompt
      cn_strength_boost float — added to the layout ControlNet strength
      retry_count      int   — how many auto-retries have happened so far
    """
    prev         = prev_patch or {}
    retry_count  = int(prev.get("retry_count", 0)) + 1

    pos_parts = []
    neg_parts = []
    cn_boost  = float(prev.get("cn_strength_boost", 0.0))

    failed = {c["label"] for c in checks if not c["pass"]}

    n = int(meta.get("n_figures", 0) or 0)

    # ── Count mismatch — escalate attention weight each retry ─────────────────
    count_labels = {c["label"] for c in checks if "figure" in c["label"].lower() or "people" in c["label"].lower()}
    if count_labels & failed and n >= 2:
        word  = _COUNT_WORDS.get(n, str(n))
        # 1.5 → 1.7 → 1.9 across retries
        weight = min(1.5 + (retry_count - 1) * 0.2, 2.0)
        pos_parts.append(f"({word} people:{weight:.1f}), ({n} distinct standing figures:{weight:.1f})")
        neg_parts.append(f"solo figure, single person, alone, one person, {n - 1} people")

    # ── Circular arrangement fail — bump ControlNet strength ──────────────────
    if "Circular arrangement" in failed:
        cn_boost = min(cn_boost + 0.15, 0.45)  # caps at +0.45 over baseline
        pos_parts.append("figures forming a perfect ring, evenly spaced circle formation, circular arrangement of people")

    # ── Fisheye / circular frame appeared — harder negatives ─────────────────
    if "Circular room (no fisheye frame)" in failed:
        neg_parts.append(
            "circular frame, circular border, fisheye lens, fisheye distortion, "
            "porthole, circular window, circular aperture, circular crop, vignette circle, "
            "tunnel perspective, round frame, oval frame"
        )
        pos_parts.append("rectangular image frame, flat wide interior view, no circular border")

    # ── Tunnel / portal appeared ──────────────────────────────────────────────
    if "No tunnel/portal distortion" in failed:
        neg_parts.append("tunnel, pipe perspective, portal, vortex, circular opening, concentric circles")
        pos_parts.append("flat horizontal interior view, eye-level shot across the room")

    # ── POV check failed — reinforce eye-level vocabulary ────────────────────
    if "First-person POV camera" in failed:
        pos_parts.append("standing eye level, protagonist point of view, camera at person height, looking straight ahead")
        neg_parts.append("bird's eye view, overhead shot, third person, character seen from behind")

    return {
        "positive_suffix":   ", ".join(pos_parts) if pos_parts else "",
        "negative_suffix":   ", ".join(neg_parts) if neg_parts else "",
        "cn_strength_boost": round(cn_boost, 2),
        "retry_count":       retry_count,
        "failed_checks":     sorted(failed),
    }
