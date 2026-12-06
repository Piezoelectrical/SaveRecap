@echo off
rem Makes BG3_sample.zip (a few KB) from your Baldur's Gate 3 saves.
cd /d "%~dp0"
where py >/dev/null 2>/dev/null && (py bg3_sample.py & goto :eof)
python bg3_sample.py
