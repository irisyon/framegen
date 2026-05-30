# FrameGen

A node-based filmmaking pipeline that **dissects generative AI into discrete, iterable stages** —
storyboard, layout, concept, render, refine, lighting, texture, composite, sequence, and more.

Today's genAI is 0→1: text in, finished image out, every intermediate step collapsed into one
opaque roll of the dice. Dislike one thing and you regenerate the whole image and gamble again.
A real production pipeline is the opposite — many expert-owned stages, each producing a real
artifact you can inspect, lock, and iterate **independently**. FrameGen gives one person that
entire pipeline: plug into any stage, build forward, lock what you like, and **progress compounds
instead of resetting to zero.**

Runs entirely on **your own machine** — ComfyUI + Ollama. No cloud APIs, no API keys, no per-image cost.

---

## How hosting works (bring your own backend)

FrameGen is split into a static UI and a local engine:

```
  Hosted UI (free, on GitHub Pages)          Your machine (the engine — you run this)
  ┌─────────────────────────────┐            ┌──────────────────────────────────────┐
  │  React + ReactFlow canvas    │  REST/WS   │  FastAPI server (port 8765)          │
  │  github.io/framegen          │ ─────────► │     ↕                                │
  │  (just the interface)        │            │  ComfyUI (8000)  +  Ollama (11434)   │
  └─────────────────────────────┘            └──────────────────────────────────────┘
```

The **UI is hosted for free** and never does any generation itself. To actually create anything you
run the **backend on your own hardware** and point the UI at it. This keeps FrameGen free for
everyone — the compute is yours, so there's no bill for a host to pay and nothing to rate-limit.

### Use it in one command

Open the hosted UI at `https://<your-github-username>.github.io/framegen/`. It shows
**"No engine connected"** with this command — paste it into a terminal and the engine starts
on your machine (the UI only needs Python; it doesn't build anything):

```bash
curl -fsSL https://raw.githubusercontent.com/<your-username>/framegen/main/install.sh | bash
```

The hosted UI auto-connects to `http://localhost:8765`. From there, the in-app **⚙ Setup** panel
installs/launches ComfyUI, pulls the Ollama model, and checks your hardware — so the *only* manual
step is that one line. (To point the UI at a backend on another machine, use **Settings → Server URL**.)

You can also **run everything locally** — the backend serves the UI itself at `http://localhost:8765`.

> Browsers allow an `https://…github.io` page to talk to `http://localhost` (localhost is exempt
> from mixed-content blocking), so the hosted UI drives your local backend with no extra setup.
> To reach a backend on another machine, expose it over HTTPS (e.g. a Cloudflare/ngrok tunnel).

---

## Quick start (run it all locally)

### Prerequisites

- **[ComfyUI](https://github.com/comfyanonymous/ComfyUI)** running at `http://127.0.0.1:8000`
- **[Ollama](https://ollama.com)** running with `gemma3` pulled (`ollama pull gemma3`) — used for prompt enrichment
- **Python** 3.11+ and **Node.js** 18+

### Setup

```bash
./setup.sh     # installs Python deps + builds the frontend
./start.sh     # launches the server → http://localhost:8765
```

Then open `http://localhost:8765`. The green dot in the toolbar confirms ComfyUI is connected.

Using a ComfyUI on a different address:

```bash
COMFY_URL=http://127.0.0.1:8001 ./start.sh
```

### Frontend dev (hot reload)

```bash
cd frontend
npm install
npm run dev    # → http://localhost:5174, proxies /api and /ws to :8765
```

---

## Node modes

Each pipeline node has three modes:

| Mode | Behaviour |
|------|-----------|
| **Generate** | AI generates output via ComfyUI (drop a direction/reference to steer it) |
| **Import** | Bypass AI — plug in a real file (GLB, OBJ, PSD, HDRI…) and pass it downstream |
| **Refine** | Drop a base file + direction reference; AI iterates toward the reference |

Because each stage's output can be **locked**, changing one stage recomputes only what's downstream
— you never re-roll the whole image to tweak a single department.

## Connecting nodes

- Drag from an output handle (right side) to an input handle (left side)
- Port types are color-coded and type-checked:
  - **Blue** — IMAGE   **Green** — MESH   **Amber** — VIDEO   **Purple** — HDRI   **Pink** — LAYERS

---

## Deploy your own hosted UI

The included GitHub Actions workflow (`.github/workflows/deploy.yml`) builds the frontend and
publishes it to GitHub Pages on every push to `main`:

1. Push this repo to GitHub.
2. In **Settings → Pages**, set **Source: GitHub Actions**.
3. Push to `main` (or run the workflow manually). The UI goes live at
   `https://<your-username>.github.io/<repo>/`.

The workflow auto-sets the asset base path to `/<repo>/`. For a custom domain at the root, set
`VITE_BASE: "/"` in the workflow and add a `CNAME` file.

---

## Architecture

```
Hosted UI (React + ReactFlow)         ← static, free on GitHub Pages
    ↕  REST + WebSocket
FastAPI server (server/pipeline_server.py)   ← you run this
    ↕  ComfyUI REST API + Ollama
ComfyUI + Ollama (your local install)
```

- `server/pipeline_server.py` — run engine: topological sort, stage locking/skip, per-stage error
  resilience (a failed stage cascade-skips only its dependents; completed work is preserved).
- `server/workflow_builder.py` — builds every ComfyUI workflow (SDXL + IPAdapter + ControlNet
  concept stage, Wan2.1 image-to-video sequence stage, and more).
- `server/llm_service.py` — Gemma 3 (via Ollama) prompt enrichment.
- `frontend/src/App.jsx` — the canvas and all UI.
</content>
</invoke>
