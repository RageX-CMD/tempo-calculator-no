@echo off
REM Run the Naruto Online tempo pack optimizer from the repository root.
REM Usage: run_optimizer.bat            -> Opens interactive GUI
REM        run_optimizer.bat 3 2        -> Runs with 3 Kampfkraft Paket and 2 Kampfkraft Paket 2

setlocal enabledelayedexpansion
cd /d "%~dp0"

if "%1"=="" (
    echo Opening GUI for pack optimization...
    python power_pack_optimizer.py --gui
) else (
    if "%2"=="" (
        set "KRAFT2=0"
    ) else (
        set "KRAFT2=%~2"
    )
    set "KRAFT1=%~1"
    echo Running power_pack_optimizer.py with Kampfkraft Paket=!KRAFT1! and Kampfkraft Paket 2=!KRAFT2!
    python power_pack_optimizer.py --kraft1 !KRAFT1! --kraft2 !KRAFT2!
)

pause
