@echo off
REM Run the Naruto Online tempo pack optimizer from the repository root.
REM Primary CLI inventory form: --pack "Pack Name=N" (repeatable). Legacy: --kraft1 / --kraft2.
REM Usage:
REM   run_optimizer.bat                          -> interactive GUI
REM   run_optimizer.bat 3 2                      -> legacy: 3 Kampfkraft Paket, 2 Kampfkraft Paket 2
REM   run_optimizer.bat --no-gui --pack "Kampfkraft Paket=400"

setlocal enabledelayedexpansion
cd /d "%~dp0"

set "PY="
where py >nul 2>&1 && (
    py -3.13 -c "import sys" >nul 2>&1 && set "PY=py -3.13"
)
if not defined PY (
    where python >nul 2>&1 && set "PY=python"
)
if not defined PY (
    where python3 >nul 2>&1 && set "PY=python3"
)
if not defined PY (
    echo Could not find Python. Install 3.13+ or add py/python to PATH.
    pause
    exit /b 1
)

if "%1"=="" (
    echo Opening GUI for pack optimization...
    %PY% power_pack_optimizer.py --gui
) else if /I "%1"=="--no-gui" (
    shift
    %PY% power_pack_optimizer.py --no-gui %*
) else (
    if "%2"=="" (
        set "KRAFT2=0"
    ) else (
        set "KRAFT2=%~2"
    )
    set "KRAFT1=%~1"
    echo Running with legacy Kampfkraft Paket=!KRAFT1! and Kampfkraft Paket 2=!KRAFT2! ^(prefer --pack "Name=N"^)
    %PY% power_pack_optimizer.py --kraft1 !KRAFT1! --kraft2 !KRAFT2!
)

pause