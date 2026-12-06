#!/bin/bash
# Double-click to open Save Recap on a Mac.
cd "$(dirname "$0")"
PY=$(command -v python3)
if [ -z "$PY" ]; then
  osascript -e 'display dialog "Save Recap needs Python 3. Install it from python.org, then try again." buttons {"OK"}'
  exit 1
fi
if ! "$PY" -c "import tkinter" 2>/dev/null; then
  osascript -e 'display dialog "Your Python is missing its window toolkit (tkinter). The python.org installer includes it." buttons {"OK"}'
  exit 1
fi
exec "$PY" save_recap.py "$@"
