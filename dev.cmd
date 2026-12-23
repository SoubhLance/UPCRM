@echo off
rem Double-click this file to start UPCRM. The policy setting applies to this run only.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0dev.ps1"
if errorlevel 1 pause
