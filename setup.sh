#!/bin/bash
set -e

echo "=== FrameGen Setup ==="
echo ""

echo "1/2  Installing Python dependencies..."
cd server
pip install -r requirements.txt
cd ..

echo ""
echo "2/2  Building frontend..."
cd frontend
npm install
npm run build
cd ..

echo ""
echo "=== Done ==="
echo ""
echo "Run ./start.sh to launch, then open http://localhost:8765"
echo ""
echo "ComfyUI must be running at http://127.0.0.1:8000"
echo "To use a different ComfyUI address:  COMFY_URL=http://127.0.0.1:8001 ./start.sh"
