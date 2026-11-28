@echo off
REM Build a Windows folder with TempoCalculator.exe. Recipients do not need Python.
REM Default: --onedir (faster start). For a single-file build, use --onefile below and
REM document SmartScreen: unsigned one-file exes often need "More info" -> "Run anyway".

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

%PY% -m pip install -q "pyinstaller>=6.11.0,<7"
if errorlevel 1 (
    echo Could not install PyInstaller. Is Python on PATH?
    pause
    exit /b 1
)

if not exist "assets\icon.ico" (
    echo Missing assets\icon.ico — commit the converted icon from assets\icon.png.
    pause
    exit /b 1
)

%PY% -m PyInstaller --noconfirm --clean TempoCalculator.spec

if errorlevel 1 (
    echo Build failed.
    pause
    exit /b 1
)

echo.
echo Done. Folder to distribute:
echo   %~dp0dist\TempoCalculator\
echo Start TempoCalculator.exe inside it. Recipients do not need Python.
echo Optional one-file: add --onefile ^(slower cold start; SmartScreen may warn^).
pause