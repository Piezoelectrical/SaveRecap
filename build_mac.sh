#!/bin/bash
# Builds "Save Recap.app" on a Mac. Run from Terminal:  ./build_mac.sh
set -e
cd "$(dirname "$0")"
# A private Python environment, so newer systems that block "pip install" still work.
python3 -m venv .build-venv
.build-venv/bin/python -m pip install --upgrade pip pyinstaller
.build-venv/bin/python -m PyInstaller --noconfirm --clean --windowed --name "Save Recap" --icon icon.icns \
  --add-data "icon.png:." --paths . \
  --hidden-import games.cyberpunk --hidden-import games.clair_obscur --hidden-import games.stardew \
  --hidden-import games.gta5 --hidden-import games.bg3 --hidden-import games.dave --hidden-import davedata --hidden-import unityfs --hidden-import xgp --hidden-import platform_paths \
  --hidden-import lspk --hidden-import lsf --hidden-import zstd_py --hidden-import bg3data --hidden-import loca \
  "Save Recap.pyw"
rm -rf build "Save Recap.spec" .build-venv
echo
echo "Done: dist/Save Recap.app  (drag it into Applications)"
open dist
