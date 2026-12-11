#!/bin/sh
# Builds a single "save-recap" program on Linux. Run:  ./build_linux.sh
set -e
cd "$(dirname "$0")"
# A private Python environment, so newer systems that block "pip install" still work.
python3 -m venv .build-venv
.build-venv/bin/python -m pip install --upgrade pip pyinstaller
.build-venv/bin/python -m PyInstaller --noconfirm --clean --onefile --windowed --name save-recap \
  --add-data "icon.png:." --paths . \
  --hidden-import games.cyberpunk --hidden-import games.clair_obscur --hidden-import games.stardew \
  --hidden-import games.gta5 --hidden-import games.bg3 --hidden-import games.dave --hidden-import davedata --hidden-import unityfs --hidden-import xgp --hidden-import platform_paths \
  --hidden-import lspk --hidden-import lsf --hidden-import zstd_py --hidden-import bg3data --hidden-import loca \
  "Save Recap.pyw"
rm -rf build save-recap.spec .build-venv
cp icon.png install_linux_shortcut.sh dist/
echo
echo "Done: dist/save-recap  (run ./dist/install_linux_shortcut.sh to add it to your app menu)"
