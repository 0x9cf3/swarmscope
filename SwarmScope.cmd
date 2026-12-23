@echo off
rem SwarmScope launcher: opens the dashboard in your browser and shows the live
rem connection log in this window. Add options after the name, for example:
rem   SwarmScope.cmd --demo
rem   SwarmScope.cmd --home "52.37,4.90,Amsterdam NL"
title SWARMSCOPE // live wire
cd /d "%~dp0"
python swarmscope.py %*
if errorlevel 1 pause
