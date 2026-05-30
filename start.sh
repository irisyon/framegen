#!/bin/bash
echo "Starting FrameGen..."
echo "Open http://localhost:8765 in your browser."
echo ""
echo "ComfyUI must be running at ${COMFY_URL:-http://127.0.0.1:8000}"
echo "Press Ctrl+C to stop."
echo ""
cd "$(dirname "$0")/server"
python pipeline_server.py
