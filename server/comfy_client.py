"""
Thin async wrapper around ComfyUI's REST API.

Key operations
--------------
ping()               — check if ComfyUI is reachable
upload_image(path)   — PUT image into ComfyUI's input directory
submit(workflow)     — POST /prompt, returns prompt_id
wait_for_result(id)  — poll /history until done, return parsed output dict
"""

import asyncio
import os
import uuid
from pathlib import Path

import httpx

COMFY_BASE = os.environ.get("COMFY_URL", "http://127.0.0.1:8000")
_CLIENT_ID  = str(uuid.uuid4())

# Canonical widget-input ordering for common ComfyUI node types.
# Only primitive (non-link) inputs are listed; anything not here falls back
# to dict-insertion order.  This is needed because UI-format workflows store
# widget values as a positional array, so order must match INPUT_TYPES().
_WIDGET_ORDER: dict[str, list[str]] = {
    "CheckpointLoaderSimple":   ["ckpt_name"],
    "CLIPTextEncode":           ["text"],
    "EmptyLatentImage":         ["width", "height", "batch_size"],
    "KSampler": [
        "seed", "control_after_generate", "steps", "cfg",
        "sampler_name", "scheduler", "denoise",
    ],
    "KSamplerAdvanced": [
        "noise_seed", "control_after_generate", "add_noise", "steps", "cfg",
        "sampler_name", "scheduler", "start_at_step", "end_at_step",
        "return_with_leftover_noise",
    ],
    "SaveImage":                ["filename_prefix"],
    "LoadImage":                ["image", "upload"],
    "UpscaleModelLoader":       ["model_name"],
    "ImageBlend":               ["blend_factor", "blend_mode"],
    "ImageBlur":                ["blur_radius", "sigma"],
    "ImageScale":               ["upscale_method", "width", "height", "crop"],
    "ControlNetLoader":         ["control_net_name"],
    "ControlNetApplyAdvanced":  ["strength", "start_percent", "end_percent"],
}


class ComfyClient:
    def __init__(self, base_url: str = COMFY_BASE):
        self.base   = base_url.rstrip("/")
        self._http  = httpx.AsyncClient(timeout=1800.0)

    # ── Connectivity ──────────────────────────────────────────────────────────

    async def ping(self) -> bool:
        try:
            r = await self._http.get(f"{self.base}/system_stats")
            return r.status_code == 200
        except Exception:
            return False

    # ── Image upload ──────────────────────────────────────────────────────────

    async def upload_image(self, path: Path, name: str | None = None) -> str:
        """Upload an image file to ComfyUI's input directory. Returns the stored filename."""
        name = name or path.name
        with open(path, "rb") as fh:
            r = await self._http.post(
                f"{self.base}/upload/image",
                files={"image": (name, fh, _mime(path))},
                data={"overwrite": "true"},
            )
        r.raise_for_status()
        return r.json().get("name", name)

    async def upload_image_bytes(self, name: str, data: bytes, content_type: str = "image/png") -> str:
        """Upload raw image bytes to ComfyUI's input directory without touching disk."""
        r = await self._http.post(
            f"{self.base}/upload/image",
            files={"image": (name, data, content_type)},
            data={"overwrite": "true"},
        )
        r.raise_for_status()
        return r.json().get("name", name)

    # ── Workflow submission ───────────────────────────────────────────────────

    async def submit(self, workflow: dict) -> str:
        """Submit a workflow graph to ComfyUI's queue. Returns the prompt_id."""
        payload = {
            "prompt": workflow,
            "client_id": _CLIENT_ID,
            # extra_pnginfo["workflow"] must be UI-format (nodes/links graph), not
            # API format.  ComfyUI's "Open as workflow" and "Export workflow" buttons
            # in the queue/history panel read this field and pass it to loadGraphData(),
            # which expects the visual graph representation.
            "extra_data": {
                "extra_pnginfo": {"workflow": _api_to_ui_workflow(workflow)}
            },
        }
        r = await self._http.post(f"{self.base}/prompt", json=payload)

        if r.status_code != 200:
            try:
                body = r.json()
                node_errors = body.get("node_errors", {})
                details     = body.get("error", {})
                msg_parts   = []
                if details:
                    msg_parts.append(details.get("message", str(details)))
                for nid, nerr in node_errors.items():
                    ct = nerr.get("class_type", nid)
                    for e in nerr.get("errors", []):
                        msg_parts.append(f"  node {nid} ({ct}): {e.get('message', e)}")
                raise RuntimeError("\n".join(msg_parts) if msg_parts else f"ComfyUI {r.status_code}")
            except RuntimeError:
                raise
            except Exception:
                raise RuntimeError(f"ComfyUI {r.status_code}: {r.text[:400]}")

        data = r.json()
        if "error" in data:
            raise RuntimeError(f"ComfyUI rejected workflow: {data['error']}")
        return data["prompt_id"]

    # ── Result polling ────────────────────────────────────────────────────────

    async def wait_for_result(
        self,
        prompt_id: str,
        poll_interval: float = 0.75,
        timeout: float       = 600.0,
    ) -> dict:
        """
        Poll /history/{prompt_id} until the job is finished.
        Returns a normalized output dict:
          {"type": "image", "url": "...", "filename": "..."}
          {"type": "mesh",  "filename": "..."}
          {"type": "video", "url": "..."}
        """
        elapsed = 0.0
        while elapsed < timeout:
            await asyncio.sleep(poll_interval)
            elapsed += poll_interval

            r = await self._http.get(f"{self.base}/history/{prompt_id}")
            if r.status_code != 200:
                continue

            history = r.json()
            if prompt_id not in history:
                continue

            entry   = history[prompt_id]
            status  = entry.get("status", {})
            if status.get("status_str") == "error":
                messages = status.get("messages", [])
                raise RuntimeError(f"ComfyUI execution error: {messages}")

            outputs = entry.get("outputs", {})
            if not outputs:
                # Job is in history but hasn't produced output yet
                continue

            return self._parse_outputs(outputs)

        raise TimeoutError(f"ComfyUI job {prompt_id} did not complete within {timeout}s")

    # ── Output parsing ────────────────────────────────────────────────────────

    def _parse_outputs(self, outputs: dict) -> dict:
        """
        Scan ComfyUI node outputs and return the first meaningful result.
        Priority: images > meshes/GLTFs > videos > audio
        """
        for _node_id, out in outputs.items():
            # Image outputs (or animated WEBP from SaveAnimatedWEBP)
            if "images" in out and out["images"]:
                img = out["images"][0]
                url = (
                    f"{self.base}/view"
                    f"?filename={img['filename']}"
                    f"&subfolder={img.get('subfolder', '')}"
                    f"&type={img.get('type', 'output')}"
                )
                return {
                    "type":      "image",
                    "url":       url,
                    "filename":  img["filename"],
                    "subfolder": img.get("subfolder", ""),
                    "img_type":  img.get("type", "output"),
                }

            # 3D mesh outputs (ComfyUI-3D-Pack)
            for key in ("gltf", "mesh", "glb", "model3d"):
                if key in out and out[key]:
                    m = out[key][0] if isinstance(out[key], list) else out[key]
                    fname = m.get("filename", f"output.{key}")
                    url = (
                        f"{self.base}/view"
                        f"?filename={fname}"
                        f"&subfolder={m.get('subfolder', '')}"
                        f"&type={m.get('type', 'output')}"
                    )
                    return {"type": "mesh", "filename": fname, "url": url}

            # Video / animated outputs
            if "gifs" in out and out["gifs"]:
                v = out["gifs"][0]
                url = (
                    f"{self.base}/view"
                    f"?filename={v['filename']}"
                    f"&subfolder={v.get('subfolder', '')}"
                    f"&type={v.get('type', 'output')}"
                )
                return {"type": "video", "url": url, "filename": v["filename"]}

        return {"type": "unknown", "raw": outputs}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _mime(path: Path) -> str:
    ext = path.suffix.lower()
    return {
        ".png":  "image/png",
        ".jpg":  "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".tif":  "image/tiff",
        ".tiff": "image/tiff",
        ".wav":  "audio/wav",
        ".mp3":  "audio/mpeg",
        ".ogg":  "audio/ogg",
        ".flac": "audio/flac",
        ".aac":  "audio/aac",
        ".m4a":  "audio/mp4",
    }.get(ext, "application/octet-stream")


def _api_to_ui_workflow(prompt: dict) -> dict:
    """Convert an API-format ComfyUI prompt dict to UI (graph) format.

    ComfyUI's "Open as workflow in new tab" and "Export workflow" features read
    extra_pnginfo["workflow"] and pass it to app.loadGraphData(), which expects
    the visual graph format: {nodes, links, version, ...}.

    The conversion is best-effort: node positions are laid out in a grid, and
    widget-value ordering uses _WIDGET_ORDER for known node types.
    """
    sorted_ids = sorted(prompt.keys(), key=lambda k: int(k) if k.isdigit() else 0)

    ui_nodes:  list[dict]      = []
    ui_links:  list[list]      = []
    link_ctr:  int             = 0
    # {node_id: {out_slot: [link_id, ...]}}
    out_map:   dict[int, dict[int, list[int]]] = {}

    for idx, nid_str in enumerate(sorted_ids):
        nd         = prompt[nid_str]
        class_type = nd.get("class_type", "")
        raw_in     = nd.get("inputs", {})
        node_id    = int(nid_str) if nid_str.isdigit() else idx + 1

        link_inputs:  list[dict] = []
        widget_vals:  list       = []
        is_link_key:  set[str]   = set()

        # ── Link inputs (values that are [node_id, slot] refs) ──────────────
        for k, v in raw_in.items():
            if isinstance(v, list) and len(v) == 2 and isinstance(v[0], (str, int)):
                src_id   = int(v[0])
                src_slot = int(v[1])
                t_slot   = len(link_inputs)
                lid      = link_ctr; link_ctr += 1
                ui_links.append([lid, src_id, src_slot, node_id, t_slot, "*"])
                out_map.setdefault(src_id, {}).setdefault(src_slot, []).append(lid)
                link_inputs.append({"name": k, "type": "*", "link": lid})
                is_link_key.add(k)

        # ── Widget values: canonical order first, then remaining keys ────────
        canonical = _WIDGET_ORDER.get(class_type, [])
        ordered   = [k for k in canonical if k in raw_in and k not in is_link_key]
        remaining = [k for k in raw_in      if k not in is_link_key and k not in canonical]
        for k in ordered + remaining:
            widget_vals.append(raw_in[k])

        # Grid layout: 4 nodes per row, 380px × 320px cells
        col = idx % 4
        row = idx // 4
        ui_nodes.append({
            "id":             node_id,
            "type":           class_type,
            "pos":            [col * 380, row * 320],
            "size":           {"0": 355, "1": max(130, 55 + len(widget_vals) * 28)},
            "flags":          {},
            "order":          idx,
            "mode":           0,
            "inputs":         link_inputs,
            "outputs":        [],   # filled below
            "properties":     {"Node name for S&R": class_type},
            "widgets_values": widget_vals,
        })

    # Populate output slots for every node that has outgoing links
    node_by_id = {n["id"]: n for n in ui_nodes}
    for nid, slots in out_map.items():
        n = node_by_id.get(nid)
        if n is None:
            continue
        for slot_idx in sorted(slots):
            n["outputs"].append({
                "name":       f"output_{slot_idx}",
                "type":       "*",
                "links":      slots[slot_idx],
                "slot_index": slot_idx,
            })

    max_id = max((int(k) for k in sorted_ids if k.isdigit()), default=0)
    return {
        "last_node_id": max_id,
        "last_link_id": link_ctr,
        "nodes":        ui_nodes,
        "links":        ui_links,
        "groups":       [],
        "config":       {},
        "extra":        {},
        "version":      0.4,
    }
