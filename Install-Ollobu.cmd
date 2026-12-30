@echo off
setlocal
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -File "%~dp0scripts\windows\agent\Ollobu.ps1" -Action Setup
set "result=%ERRORLEVEL%"
pause
exit /b %result%
