@echo off
REM Build a Windows folder with TempoCalculator.exe. Recipients do not need Python.
REM You still need Python once, on this machine, to run this script.

cd /d "%~dp0"

python -m pip install -q pyinstaller
if errorlevel 1 (
    echo Could not install PyInstaller. Is Python on PATH?
    pause
    exit /b 1
)

python -m PyInstaller --noconfirm --clean --windowed --onedir --name TempoCalculator ^
    --add-data "dbtempo.sql;." ^
    --add-data "regions.json;." ^
    --add-data "Tempo Systeme;Tempo Systeme" ^
    power_pack_optimizer.py

if errorlevel 1 (
    echo Build failed.
    pause
    exit /b 1
)

echo.
echo Fertig. Ordner zum Weitergeben:
echo   %~dp0dist\TempoCalculator\
echo Darin TempoCalculator.exe starten. Python ist bei den anderen nicht noetig.
pause
