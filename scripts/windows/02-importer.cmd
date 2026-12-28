@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "GITROOT="
set "GHROOT="
for %%D in ("%LOCALAPPDATA%\Programs\Git" "%ProgramFiles(x86)%\Git" "%ProgramFiles%\Git") do if exist "%%~D\bin\bash.exe" if exist "%%~D\cmd\git.exe" set "GITROOT=%%~D"
for %%D in ("%LOCALAPPDATA%\Programs\GitHub CLI" "%ProgramFiles(x86)%\GitHub CLI" "%ProgramFiles%\GitHub CLI") do if exist "%%~D\gh.exe" set "GHROOT=%%~D"
if not defined GITROOT (
  echo Git pour Windows est introuvable. Aucun envoi.
  pause
  exit /b 1
)
if not defined GHROOT (
  echo GitHub CLI est introuvable. Aucun envoi.
  pause
  exit /b 1
)
set "PATH=%GITROOT%\cmd;%GITROOT%\bin;%GHROOT%;%SystemRoot%\System32;%SystemRoot%"
set "BASH_ENV="
set "ENV="
set "CDPATH="
cd /d "%SystemRoot%\System32" || exit /b 1
"%GITROOT%\bin\bash.exe" --noprofile --norc -p "%~dp0importer.sh"
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" echo Le controle ou l'import n'a pas abouti. Consultez le message ci-dessus.
pause
exit /b %RESULT%
