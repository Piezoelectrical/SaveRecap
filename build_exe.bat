@echo off
rem Builds "Save Recap.exe" from this folder. Double-click to run.
setlocal
cd /d "%~dp0"

set "PY="
where py >nul 2>nul && set "PY=py"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python was not found. Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
  goto :fail
)

echo [1/3] Installing the build tool (PyInstaller)...
%PY% -m pip install --upgrade pyinstaller || goto :fail

echo [2/3] Building Save Recap.exe (takes a minute)...
%PY% -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name "Save Recap" --icon "icon.ico" --add-data "icon.ico;." ^
  --paths . --hidden-import games.cyberpunk --hidden-import games.clair_obscur --hidden-import games.stardew --hidden-import games.gta5 --hidden-import games.bg3 --hidden-import games.dave --hidden-import davedata --hidden-import unityfs --hidden-import lspk --hidden-import lsf --hidden-import zstd_py --hidden-import bg3data --hidden-import loca --hidden-import xgp --hidden-import platform_paths ^
  "Save Recap.pyw" || goto :fail

echo [3/3] Cleaning up...
rmdir /s /q build 2>nul
del /q "Save Recap.spec" 2>nul

echo.
echo Done! Your app is in the "dist" folder: dist\Save Recap.exe
echo You can move it anywhere, e.g. your Desktop.
explorer dist
pause
goto :eof

:fail
echo.
echo The build did not finish. Copy the messages above and send them to Claude.
pause
exit /b 1
