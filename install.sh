#!/usr/bin/env bash
# FrameGen backend bootstrap — the one-command "bring your own compute" launcher.
#
# The FrameGen UI is hosted for free on GitHub Pages; this starts the *engine* on your
# own machine so the UI has something to talk to. It only needs Python — the frontend is
# already hosted, so nothing here builds or serves JS.
#
# Run it either way:
#   curl -fsSL https://raw.githubusercontent.com/<your-username>/framegen/main/install.sh | bash
#   ./install.sh        # from inside a cloned repo
#
# Override defaults with env vars:
#   FRAMEGEN_REPO=https://github.com/you/framegen.git  FRAMEGEN_DIR=~/framegen  ./install.sh
set -euo pipefail

REPO="${FRAMEGEN_REPO:-https://github.com/<your-username>/framegen.git}"
DIR="${FRAMEGEN_DIR:-$HOME/framegen}"

# If we're already inside the repo (./install.sh), use it in place; otherwise clone/update.
if [ -f "$(dirname "$0")/server/pipeline_server.py" ]; then
  DIR="$(cd "$(dirname "$0")" && pwd)"
  echo "→ Using existing checkout at $DIR"
elif [ -d "$DIR/.git" ]; then
  echo "→ Updating $DIR"
  git -C "$DIR" pull --ff-only
else
  echo "→ Cloning into $DIR"
  git clone "$REPO" "$DIR"
fi

command -v python3 >/dev/null || { echo "✗ Python 3.11+ is required. Install it and re-run."; exit 1; }

cd "$DIR/server"
if [ ! -d .venv ]; then
  echo "→ Creating virtual environment"
  python3 -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate

echo "→ Installing Python dependencies"
pip install -q --upgrade pip
pip install -q -r requirements.txt

echo ""
echo "✓ Backend ready. Starting FrameGen on http://localhost:8765"
echo "  Open the hosted UI and it will connect automatically."
echo "  ComfyUI + Ollama are configured from the UI's ⚙ Setup panel once this is running."
echo "  (Press Ctrl+C to stop.)"
echo ""
exec python pipeline_server.py
