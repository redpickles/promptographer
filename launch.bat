@echo off
setlocal EnableExtensions EnableDelayedExpansion
title promptographer

rem Run from the script's own folder (pushd also copes with UNC paths)
pushd "%~dp0" || (echo [ERROR] Cannot access "%~dp0" & pause & exit /b 1)

rem Folder name to create when no venv exists yet (venv or .venv)
set "DEFAULT_VENV=.venv"

rem ---------- 1. Find an existing venv (venv or .venv) ----------
set "VENV="
if exist "venv\Scripts\python.exe" set "VENV=venv"
if not defined VENV if exist ".venv\Scripts\python.exe" set "VENV=.venv"
if not defined VENV set "VENV=%DEFAULT_VENV%"
set "PY=%VENV%\Scripts\python.exe"

rem ---------- 2. Create it if missing ----------
if not exist "%PY%" (
    echo No virtual environment found - creating "%VENV%"...

    rem A real Python 3 is only needed when creating (MS Store stub fails this probe)
    set "BASE_PY="
    py -3 -c "import sys" >nul 2>nul && set "BASE_PY=py -3"
    if not defined BASE_PY (
        python -c "import sys" >nul 2>nul && set "BASE_PY=python"
    )
    if not defined BASE_PY (
        echo [ERROR] Python 3 was not found on PATH.
        echo         Install it from https://www.python.org/downloads/ and tick
        echo         "Add python.exe to PATH" in the installer.
        pause
        exit /b 1
    )
    !BASE_PY! -m venv --upgrade-deps "%VENV%"
)

if not exist "%PY%" (
    echo [ERROR] Could not create the virtual environment in "%VENV%".
    pause
    exit /b 1
)
echo Using virtual environment: %VENV%

rem ---------- 3. Install deps on first run and whenever requirements.txt changes ----------
if not exist "requirements.txt" (
    echo [ERROR] requirements.txt is missing next to this script.
    pause
    exit /b 1
)

"%PY%" -c "import hashlib,pathlib,sys; h=hashlib.sha256(pathlib.Path('requirements.txt').read_bytes()).hexdigest(); p=pathlib.Path('%VENV%')/'req.sha256'; sys.exit(0 if p.exists() and p.read_text().strip()==h else 1)"
if errorlevel 1 (
    echo Installing dependencies...
    "%PY%" -m pip install --disable-pip-version-check -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Dependency installation failed.
        pause
        exit /b 1
    )
    "%PY%" -c "import hashlib,pathlib; (pathlib.Path('%VENV%')/'req.sha256').write_text(hashlib.sha256(pathlib.Path('requirements.txt').read_bytes()).hexdigest())"
)

rem ---------- 4. Run the app ----------
echo Launching promptographer... Close this window to close the app.
"%PY%" promptographer.py
set "RC=%ERRORLEVEL%"

if not "%RC%"=="0" (
    echo.
    echo App exited with code %RC%.
    pause
)
popd
exit /b %RC%