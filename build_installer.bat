@echo off
setlocal enabledelayedexpansion

echo ============================================================
echo   Zandeck Studio - Windows Installer Builder
echo ============================================================
echo.

cd /d "%~dp0"

set "BUILD_FW=0"
set "NO_PAUSE=0"
set "QUICK_BUILD=0"
for %%A in (%*) do (
    if /i "%%~A"=="--with-firmware" set "BUILD_FW=1"
    if /i "%%~A"=="--ci" set "NO_PAUSE=1"
    if /i "%%~A"=="--no-pause" set "NO_PAUSE=1"
    if /i "%%~A"=="--quick" set "QUICK_BUILD=1"
)

:: 1. Pick Python (prefer local .venv or venv if present)
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if exist "venv\Scripts\python.exe" set "PY=venv\Scripts\python.exe"

echo [1/5] Using Python: %PY%
"%PY%" --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python was not found. Activate your venv or install Python 3.10+.
    if "%NO_PAUSE%"=="0" pause
    exit /b 1
)

:: 2. Ensure PyInstaller is installed
"%PY%" -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo Installing PyInstaller...
    "%PY%" -m pip install --upgrade pyinstaller
    if errorlevel 1 (
        echo ERROR: Failed to install PyInstaller.
        if "%NO_PAUSE%"=="0" pause
        exit /b 1
    )
)

:: 3. Generate icon (and optionally pre-compile all 5 ESP32 merged .bin files)
if "%BUILD_FW%"=="1" (
    echo [2/5] Pre-compiling ESP32-S3, ESP32-S2, and ESP32-WROOM firmware binaries...
    "%PY%" build_tools\prepare_build.py --prebuilt-firmware
) else if not exist "static\zandeck.ico" (
    echo [2/5] Preparing app icon and build assets...
    "%PY%" build_tools\prepare_build.py
) else (
    echo [2/5] App icon already exists ^(skipping prepare_build.py^).
)
if errorlevel 1 (
    echo ERROR: prepare_build.py failed.
    if "%NO_PAUSE%"=="0" pause
    exit /b 1
)

:: 4. Bundle Zandeck.exe with PyInstaller (--onedir) - or fast-sync assets in --quick mode
if exist "dist\Zandeck-Setup.exe" del /f /q "dist\Zandeck-Setup.exe"
set "DO_QUICK=0"
if "%QUICK_BUILD%"=="1" if exist "dist\Zandeck\Zandeck.exe" set "DO_QUICK=1"
if "%DO_QUICK%"=="1" (
    echo [3/5] --quick mode: syncing static\, addons\, and firmware\ into existing dist\Zandeck\_internal\...
    xcopy /E /I /Y /Q "static" "dist\Zandeck\_internal\static" >nul
    if not exist "dist\Zandeck\_internal\addons" mkdir "dist\Zandeck\_internal\addons"
    xcopy /Y /Q "addons\*.py" "dist\Zandeck\_internal\addons\" >nul
    if exist "firmware\src" xcopy /E /I /Y /Q "firmware\src" "dist\Zandeck\_internal\firmware\src" >nul
    if exist "firmware\platformio.ini" copy /Y "firmware\platformio.ini" "dist\Zandeck\_internal\firmware\platformio.ini" >nul
) else (
    echo [3/5] Building dist\Zandeck\Zandeck.exe with PyInstaller...
    "%PY%" -m PyInstaller --noconfirm zandeck.spec
    if errorlevel 1 (
        echo ERROR: PyInstaller build failed.
        if "%NO_PAUSE%"=="0" pause
        exit /b 1
    )
)

:: 5. Clean stale installer outputs and build intermediate core Inno Setup package
if not exist "installer_out" mkdir "installer_out"
if not exist "build\core_installer" mkdir "build\core_installer"
if exist "installer_out\Zandeck-Setup.exe" del /f /q "installer_out\Zandeck-Setup.exe"
if exist "installer_out\Zandeck-Core-Setup.exe" del /f /q "installer_out\Zandeck-Core-Setup.exe"
if exist "build\core_installer\Zandeck-Core-Setup.exe" del /f /q "build\core_installer\Zandeck-Core-Setup.exe"

echo [4/5] Building internal payload build\core_installer\Zandeck-Core-Setup.exe...
set "ISCC="
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 7\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 7\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 7\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 7\ISCC.exe"
if not defined ISCC if exist "%LOCALAPPDATA%\Programs\Inno Setup 7\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 7\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"

if not defined ISCC (
    for /f "delims=" %%I in ('where iscc 2^>nul') do (
        if not defined ISCC set "ISCC=%%I"
    )
)

if not defined ISCC (
    echo.
    echo WARNING: Inno Setup was not found ^(checked Inno Setup 7 and 6^).
    echo Your portable app folder is ready at: dist\Zandeck\Zandeck.exe
    echo To create Zandeck-Setup.exe, install Inno Setup from:
    echo   https://jrsoftware.org/isinfo.php
    echo and re-run build_installer.bat.
    if "%NO_PAUSE%"=="0" pause
    exit /b 0
)

echo       Using Inno Setup compiler: %ISCC%

"%ISCC%" zandeck_installer.iss
if errorlevel 1 (
    echo ERROR: Inno Setup compilation failed.
    if "%NO_PAUSE%"=="0" pause
    exit /b 1
)
if not exist "build\core_installer\Zandeck-Core-Setup.exe" (
    echo ERROR: build\core_installer\Zandeck-Core-Setup.exe was not created.
    if "%NO_PAUSE%"=="0" pause
    exit /b 1
)

:: 6. Wrap core installer into the single custom themed PyQt6 installer (Zandeck-Setup.exe)
echo [5/5] Building custom themed installer_out\Zandeck-Setup.exe...
"%PY%" -m PyInstaller --noconfirm --distpath installer_out zandeck_setup.spec
if errorlevel 1 (
    echo ERROR: Custom themed installer build failed! Check the PyInstaller output above.
    if "%NO_PAUSE%"=="0" pause
    exit /b 1
)
if not exist "installer_out\Zandeck-Setup.exe" (
    echo ERROR: installer_out\Zandeck-Setup.exe was not created.
    if "%NO_PAUSE%"=="0" pause
    exit /b 1
)

:: Clean intermediate payload so only the single final installer_out\Zandeck-Setup.exe remains
if exist "build\core_installer\Zandeck-Core-Setup.exe" del /f /q "build\core_installer\Zandeck-Core-Setup.exe"

echo.
echo ============================================================
echo   SUCCESS! Custom Themed Installer ready at:
echo   %CD%\installer_out\Zandeck-Setup.exe
echo ============================================================
if "%NO_PAUSE%"=="0" pause
