@echo off
rem bin\cb-init.cmd - starts setup on Windows, the same as bin/cb-init on Mac/Linux.
rem Works from PowerShell, Command Prompt or Git Bash: ./bin/cb-init.cmd [flags]
rem A .cmd file, not .ps1, so PowerShell's script policy can't block it.
rem Setup runs through uv, so on a new computer this installs uv first, with
rem Astral's official installer (into your user folder, no admin) (#687).
setlocal
rem Where Astral's installer puts uv; a just-installed uv isn't on this
rem window's PATH yet, and setup's own steps call uv too.
set "PATH=%USERPROFILE%\.local\bin;%USERPROFILE%\.cargo\bin;%PATH%"
where uv >nul 2>nul && goto run
echo uv (the tool setup runs on) isn't installed yet; installing it with Astral's official installer...
powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"
if errorlevel 1 goto install_failed
where uv >nul 2>nul && goto run
echo AGENT: uv installed but not found. Start setup again yourself in a new shell; don't ask the instructor to open a terminal. 1>&2
exit /b 1
:install_failed
echo AGENT: the uv installer didn't finish (it needs an internet connection). Fix that and start setup again yourself; never hand the instructor a command. 1>&2
exit /b 1
:run
uv run --project "%~dp0.." python "%~dp0..\lib\tools\cb_init.py" %*
exit /b %errorlevel%
