@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "CHROME="
if exist "%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe" set "CHROME=%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"
if exist "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" set "CHROME=%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"
if exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" set "CHROME=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
if not defined CHROME (
  echo Google Chrome est introuvable dans les emplacements habituels.
  echo Ouvrez Chrome et saisissez https://github.com/smokersklubs-dot/voix-ollobu/settings
  pause
  exit /b 1
)
echo Verifiez le compte smokersklubs-dot et le depot voix-ollobu dans Chrome.
echo Si le depot est public, ouvrez Danger Zone puis Change repository visibility.
echo Choisissez Make private puis validez personnellement les confirmations GitHub.
echo Quand la mention Private apparait, fermez cette fenetre et lancez 02-importer.cmd.
start "" "%CHROME%" --new-window "https://github.com/smokersklubs-dot/voix-ollobu/settings"
if errorlevel 1 (
  echo L'ouverture de Chrome a echoue.
  pause
  exit /b 1
)
pause
exit /b 0
