@echo off
rem bin\cb-init.cmd - Windows launcher for setup, the same as bin/cb-init on Mac/Linux.
rem Works from PowerShell or Command Prompt: bin\cb-init.cmd [flags]
rem A .cmd file, not .ps1, so PowerShell's script policy can't block it.
rem Setup runs through uv, so on a new computer this installs uv first, with
rem Astral's official installer (into your user folder, no admin) (#687).
setlocal
set "UV=uv"
where uv >nul 2>nul && goto run
set "UV=%USERPROFILE%\.local\bin\uv.exe"
if exist "%UV%" goto run
set "UV=%USERPROFILE%\.cargo\bin\uv.exe"
if exist "%UV%" goto run
echo uv (the tool setup runs on) isn't installed yet; installing it with Astral's official installer...
powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"
if errorlevel 1 exit /b 1
set "UV=%USERPROFILE%\.local\bin\uv.exe"
if exist "%UV%" goto run
set "UV=%USERPROFILE%\.cargo\bin\uv.exe"
if exist "%UV%" goto run
echo uv installed but not found; start a new terminal and run setup again. 1>&2
exit /b 1
:run
rem Setup's own steps call uv too: put a just-installed uv on their PATH.
if not "%UV%"=="uv" for %%i in ("%UV%") do set "PATH=%%~dpi;%PATH%"
"%UV%" run --project "%~dp0.." python "%~dp0..\lib\tools\cb_init.py" %*
exit /b %errorlevel%
