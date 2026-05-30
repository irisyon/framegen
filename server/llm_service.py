"""
llm_service.py — Local LLM integration via Ollama (Gemma 3).

Provides two capabilities:
  1. enrich_concept_prompt()  — turns a scene description into properly separated
                                text_g / text_l / negative for SDXL dual encoders
  2. parse_scene()            — extracts structured metadata from script/scene text

Requires: Ollama running at localhost:11434 with gemma3 pulled.
  brew install ollama
  ollama serve
  ollama pull gemma3

Falls back gracefully (returns None) when Ollama is unavailable or times out.
To disable: delete this file and remove the llm block in pipeline_server.py.
"""

from __future__ import annotations
import asyncio
import json
import logging
import re
import time

import httpx

_OLLAMA_BASE  = "http://localhost:11434"
_DEFAULT_MODEL = "gemma3"
_TIMEOUT       = 45.0   # seconds — Gemma 3 on CPU can be slow first call

log = logging.getLogger(__name__)

# ── Availability check (TTL-cached: re-checks every 5 min so Ollama restart is detected) ──

_available: bool | None = None
_available_checked_at: float = 0.0
_AVAIL_TTL = 300.0  # seconds


async def _is_available() -> bool:
    global _available, _available_checked_at
    now = time.monotonic()
    if _available is not None and (now - _available_checked_at) < _AVAIL_TTL:
        return _available
    try:
        async with httpx.AsyncClient(timeout=3.0) as c:
            r = await c.get(f"{_OLLAMA_BASE}/api/tags")
            models = [m["name"].split(":")[0] for m in r.json().get("models", [])]
            _available = _DEFAULT_MODEL in models or any("gemma" in m for m in models)
    except Exception:
        _available = False
    _available_checked_at = now
    if _available:
        log.info("[llm] Ollama available — using %s", _DEFAULT_MODEL)
    else:
        log.info("[llm] Ollama not available — LLM enrichment disabled")
    return _available


def _resolve_model(models_json: list) -> str:
    names = [m["name"] for m in models_json]
    # Prefer smallest gemma3 that's present
    for preferred in ("gemma3:4b", "gemma3", "gemma3:9b", "gemma3:27b"):
        if any(n.startswith(preferred.split(":")[0]) for n in names):
            for n in names:
                if n.startswith(preferred.split(":")[0]):
                    return n
    return _DEFAULT_MODEL


async def _generate(prompt: str) -> str | None:
    """Call Ollama /api/generate. Returns the response text or None on failure."""
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as c:
            r = await c.get(f"{_OLLAMA_BASE}/api/tags")
            model = _resolve_model(r.json().get("models", []))
            resp = await c.post(
                f"{_OLLAMA_BASE}/api/generate",
                json={"model": model, "prompt": prompt, "stream": False},
                timeout=_TIMEOUT,
            )
            return resp.json().get("response", "").strip()
    except Exception as e:
        log.warning("[llm] generate failed: %s", e)
        return None


def _extract_json(text: str) -> dict | None:
    """Pull the first JSON object out of a model response."""
    if not text:
        return None
    # Try direct parse first
    try:
        return json.loads(text)
    except Exception:
        pass
    # Extract from markdown code block or raw braces
    m = re.search(r"\{[\s\S]+\}", text)
    if m:
        try:
            return json.loads(m.group())
        except Exception:
            pass
    return None


# ── Public API ────────────────────────────────────────────────────────────────

async def enrich_concept_prompt(description: str, style: str = "", mood: str = "") -> dict | None:
    """
    Expand a scene description into SDXL dual-encoder prompt components.

    Returns:
      {
        "text_g":   str,   # characters + scene visual — goes to OpenCLIP-ViT-G
        "text_l":   str,   # style + mood + camera — goes to CLIP-L
        "negative": str,   # what should NOT appear
      }
    or None if Ollama is unavailable.

    SDXL channel rules:
      text_g — visual identity only: characters, clothing, specific objects, setting details.
               NO style words, NO mood adjectives, NO named IPs.
      text_l — aesthetic category only: art style, lighting type, camera description.
               NO character names, NO scene content words.
    """
    if not await _is_available():
        return None

    style_hint = f"\nRequested style: {style}" if style else ""
    mood_hint  = f"\nRequested mood: {mood}"   if mood  else ""

    prompt = f"""You are a Stable Diffusion XL prompt engineer. Your task is to split a scene description into two separate text encoder inputs.

RULES:
- text_g = visual content ONLY: characters (appearance, clothing, pose), specific objects, environment details. NO style words like "cinematic", "anime", "oil painting". NO mood adjectives. MAX 55 tokens.
- text_l = aesthetic/style ONLY: art style, lighting type, mood atmosphere, camera type. NO character names, NO scene content. MAX 35 tokens.
- negative = things that should NOT appear. MAX 25 tokens.
- If a named style (e.g. "spiderverse", "pixar", "watercolor") appears in the description, it goes ONLY in text_l.
- Keep text_g grounded in physical/visual facts, not vibes.{style_hint}{mood_hint}

Scene description: "{description}"

Respond with ONLY a JSON object, no explanation:
{{"text_g": "...", "text_l": "...", "negative": "..."}}"""

    raw = await _generate(prompt)
    result = _extract_json(raw)
    if not result or not result.get("text_g"):
        log.warning("[llm] enrich_concept_prompt: bad response: %r", raw)
        return None
    return {
        "text_g":   str(result.get("text_g",   "")),
        "text_l":   str(result.get("text_l",   "")),
        "negative": str(result.get("negative", "")),
    }


async def parse_scene(text: str) -> dict | None:
    """
    Extract structured scene metadata from a script or scene description.

    Returns:
      {
        "n_characters":  int,   # number of people/characters in scene
        "arrangement":   str,   # "circle", "row", "grid", "scattered", or ""
        "is_pov":        bool,  # first-person camera perspective
        "has_circ_room": bool,  # circular/round room setting
        "setting":       str,   # brief environment description
        "mood":          str,   # emotional tone / lighting mood
        "action":        str,   # what is happening in the scene
      }
    or None if Ollama is unavailable.
    """
    if not await _is_available():
        return None

    prompt = f"""Extract scene metadata from the following script or description. Be precise and literal.

Text: "{text}"

Respond with ONLY a JSON object:
{{
  "n_characters": <integer, 0 if unknown>,
  "arrangement": "<circle|row|grid|scattered|pov|none>",
  "is_pov": <true if first-person camera viewpoint, else false>,
  "has_circ_room": <true if the room/space is circular or round, else false>,
  "setting": "<one phrase describing the physical environment>",
  "mood": "<one phrase: emotional tone or lighting atmosphere>",
  "action": "<one phrase: what is actively happening>"
}}"""

    raw = await _generate(prompt)
    result = _extract_json(raw)
    if not result:
        log.warning("[llm] parse_scene: bad response: %r", raw)
        return None
    return {
        "n_characters":  int(result.get("n_characters", 0) or 0),
        "arrangement":   str(result.get("arrangement",  "") or ""),
        "is_pov":        bool(result.get("is_pov",        False)),
        "has_circ_room": bool(result.get("has_circ_room", False)),
        "setting":       str(result.get("setting",      "") or ""),
        "mood":          str(result.get("mood",         "") or ""),
        "action":        str(result.get("action",       "") or ""),
    }
