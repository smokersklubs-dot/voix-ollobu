@echo off
setlocal DisableDelayedExpansion
if not exist "%~dp0scripts\windows\agent\Ollobu.ps1" goto missing
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -File "%~dp0scripts\windows\agent\Ollobu.ps1" -Action Report -ShowReport
set "result=%ERRORLEVEL%"
pause
exit /b %result%
:missing
echo Extrayez tout le ZIP Ollobu avant de lancer ce diagnostic.
pause
exit /b 1
