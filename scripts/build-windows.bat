@echo off
setlocal
cd /d "%~dp0"
set "LOG=%~dp0build-mojika.log"
echo Mojika Windows build > "%LOG%"
echo Started: %DATE% %TIME% >> "%LOG%"

set "PYCMD="
py -3.13 --version >nul 2>&1 && set "PYCMD=py -3.13"
if not defined PYCMD py -3.12 --version >nul 2>&1 && set "PYCMD=py -3.12"
if not defined PYCMD py -3 --version >nul 2>&1 && set "PYCMD=py -3"
if not defined PYCMD python --version >nul 2>&1 && set "PYCMD=python"
if not defined PYCMD (
  echo Python was not found. Install Python 3.12 or 3.13 from python.org, then run this file again.
  pause
  exit /b 1
)
echo Using Python: %PYCMD% >> "%LOG%"
%PYCMD% --version >> "%LOG%" 2>&1

if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  %PYCMD% -m venv .venv >> "%LOG%" 2>&1
  if errorlevel 1 (
    echo Virtual environment creation failed. See build-mojika.log
    pause
    exit /b 1
  )
)
set "VPY=.venv\Scripts\python.exe"
set "VHF=.venv\Scripts\hf.exe"
set "VPI=.venv\Scripts\pyinstaller.exe"

echo Installing dependencies. This can take several minutes...
"%VPY%" -m pip install --upgrade pip >> "%LOG%" 2>&1
"%VPY%" -m pip install -r requirements-dev.txt >> "%LOG%" 2>&1
if errorlevel 1 (
  echo Dependency installation failed. See build-mojika.log
  pause
  exit /b 1
)

if not exist "models\faster-whisper-small\model.bin" (
  echo Downloading the transcription model, about 460 MB. This can take a while...
  "%VHF%" download Systran/faster-whisper-small --local-dir models\faster-whisper-small >> "%LOG%" 2>&1
  if errorlevel 1 (
    echo Model download failed. Check the network connection, then run this file again. See build-mojika.log
    pause
    exit /b 1
  )
)
if exist "models\faster-whisper-small\.cache" rmdir /s /q "models\faster-whisper-small\.cache"

if not exist "bin\ffmpeg.exe" (
  echo bin\ffmpeg.exe is missing. This build pack is incomplete.
  pause
  exit /b 1
)

echo Building Mojika. This can take several minutes...
"%VPI%" --noconfirm --clean --onedir --windowed --name Mojika --collect-all customtkinter --collect-all tkinterdnd2 --collect-all faster_whisper --add-data "models/faster-whisper-small;models/faster-whisper-small" --add-data "moji_config.json;." --add-binary "bin/ffmpeg.exe;bin" --add-binary "bin/ffprobe.exe;bin" run_moji.py >> "%LOG%" 2>&1
if errorlevel 1 (
  echo Build failed. See build-mojika.log
  pause
  exit /b 1
)
copy /y "bin\*.dll" "dist\Mojika\bin\" >> "%LOG%" 2>&1
copy /y "bin\LICENSE.txt" "dist\Mojika\bin\" >> "%LOG%" 2>&1

if not exist "dist\Mojika\Mojika.exe" (
  echo Mojika.exe was not produced. See build-mojika.log
  pause
  exit /b 1
)

echo Creating Mojika-Windows.zip ...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Compress-Archive -Path 'dist\Mojika' -DestinationPath 'Mojika-Windows.zip' -Force" >> "%LOG%" 2>&1
if errorlevel 1 (
  echo Zip creation failed. The built folder dist\Mojika is still available. See build-mojika.log
  pause
  exit /b 1
)

echo.
echo SUCCESS: Mojika-Windows.zip was created in this folder.
echo For a first check, run dist\Mojika\Mojika.exe and transcribe a short file.
echo Details are in build-mojika.log
pause
