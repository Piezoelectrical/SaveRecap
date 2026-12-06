#!/bin/sh
# Start Save Recap on Linux (or run it with options for the text version).
cd "$(dirname "$0")"
if [ $# -eq 0 ] && ! python3 -c "import tkinter" 2>/dev/null; then
  echo "Save Recap needs Python's window toolkit (tkinter). Install it with one of:"
  echo "  Debian/Ubuntu/Mint:  sudo apt install python3-tk"
  echo "  Fedora:              sudo dnf install python3-tkinter"
  echo "  Arch:                sudo pacman -S tk"
  echo "Or use the ready-made Linux build (save-recap), which has it built in."
  exit 1
fi
exec python3 save_recap.py "$@"
