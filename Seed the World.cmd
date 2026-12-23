@echo off
rem Seed the World launcher: opens the dashboard in your browser and shows the live
rem connection log in this window. Add options after the name, for example:
rem   "Seed the World.cmd" --demo
rem   "Seed the World.cmd" --home "52.37,4.90,Amsterdam NL"
title SEED THE WORLD // live wire
cd /d "%~dp0"
python seedtheworld.py %*
if errorlevel 1 pause
