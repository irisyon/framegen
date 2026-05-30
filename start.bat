@echo off
echo Starting AI Pipeline...
echo Open http://localhost:8765 in your browser.
echo.
echo ComfyUI must be running at http://127.0.0.1:8188
echo Press Ctrl+C to stop.
echo.
cd /d "%~dp0server"
python pipeline_server.py
pause
