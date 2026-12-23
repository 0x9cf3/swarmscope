@echo off
rem Builds dist\SeedTheWorld.exe. First run sets up a private build environment (.buildenv).
cd /d "%~dp0"
if not exist .buildenv\Scripts\python.exe (
  py -3.12 -m venv .buildenv || python -m venv .buildenv
  .buildenv\Scripts\python.exe -m pip install --upgrade pip pyinstaller pystray pillow
)
.buildenv\Scripts\python.exe tools\make_icon.py
.buildenv\Scripts\pyinstaller.exe --noconfirm --clean --onefile --windowed --name SeedTheWorld ^
  --icon seedtheworld.ico --version-file tools\version_info.txt ^
  --add-data "web;web" --hidden-import pystray._win32 ^
  seedtheworld.py
echo.
echo Built: %~dp0dist\SeedTheWorld.exe
