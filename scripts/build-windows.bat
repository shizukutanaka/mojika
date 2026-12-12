@echo off
setlocal
cd /d "%~dp0"
set "LOG=%~dp0build-mojika.log"
echo Mojika Windows build > "%LOG%"
echo Started: %DATE% %TIME% >> "%LOG%"

rem Python must be 64-bit 3.12 or 3.13. A 32-bit or newer Python cannot
rem install the pinned dependencies, so verify version and bitness
rem instead of trusting the first interpreter that answers.
set "PYCMD="
call :try_py "py -3.13"
if not defined PYCMD call :try_py "py -3.12"
if not defined PYCMD call :try_py "py -3"
if not defined PYCMD call :try_py "python"
if not defined PYCMD (
  echo 64-bit Python 3.12 or 3.13 was not found.
  echo Install 64-bit Python 3.12 or 3.13 from python.org, then run this file again.
  echo A 32-bit Python or Python 3.14+ cannot build Mojika.
  pause
  exit /b 1
)
echo Using Python: %PYCMD% >> "%LOG%"
%PYCMD% -c "import sys,struct; print(sys.version); print(struct.calcsize('P')*8, 'bit')" >> "%LOG%" 2>&1

if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "import sys,struct; sys.exit(0 if sys.version_info[:2] in ((3,12),(3,13)) and struct.calcsize('P')*8==64 else 1)" >nul 2>&1
  if errorlevel 1 (
    echo Existing .venv uses an unsupported Python. Recreating it...
    rmdir /s /q ".venv"
  )
)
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

rem The model ships as its own download (Mojika-Model.zip) so that app
rem updates do not force a full re-download. Convert the downloaded
rem float16 weights to the smaller int8 storage form first; the runtime
rem configuration and tokenizer files carry over unchanged.
echo Converting the model to its smaller int8 form...
"%VPY%" scripts\quantize_model.py models\faster-whisper-small models\faster-whisper-small-int8 >> "%LOG%" 2>&1
if errorlevel 1 (
  echo Model conversion failed. See build-mojika.log
  pause
  exit /b 1
)

if not exist "bin\ffmpeg.exe" (
  echo bin\ffmpeg.exe is missing. This build pack is incomplete.
  pause
  exit /b 1
)

echo Building Mojika. This can take several minutes...
"%VPI%" --noconfirm --clean --onedir --windowed --name Mojika --collect-all customtkinter --collect-all tkinterdnd2 --collect-all faster_whisper --add-data "moji_config.json;." --add-binary "bin/ffmpeg.exe;bin" --add-binary "bin/ffprobe.exe;bin" run_moji.py >> "%LOG%" 2>&1
if errorlevel 1 (
  echo Build failed. See build-mojika.log
  pause
  exit /b 1
)
if not exist "dist\Mojika\bin" mkdir "dist\Mojika\bin"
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

echo Creating Mojika-Model.zip ...
if exist "modelpkg" rmdir /s /q "modelpkg"
mkdir "modelpkg\models\faster-whisper-small"
copy /y "models\faster-whisper-small-int8\*" "modelpkg\models\faster-whisper-small\" >> "%LOG%" 2>&1
powershell -NoProfile -ExecutionPolicy Bypass -Command "Compress-Archive -Path 'modelpkg\models' -DestinationPath 'Mojika-Model.zip' -Force" >> "%LOG%" 2>&1
if errorlevel 1 (
  echo Model zip creation failed. The staged folder modelpkg is still available. See build-mojika.log
  pause
  exit /b 1
)

echo.
echo SUCCESS: Mojika-Windows.zip and Mojika-Model.zip were created in this folder.
echo Users unzip Mojika-Windows.zip, then unzip Mojika-Model.zip into the
echo same Mojika folder so that "models" sits next to Mojika.exe.
echo For a first check, copy modelpkg\models into dist\Mojika, run
echo dist\Mojika\Mojika.exe and transcribe a short file.
echo Details are in build-mojika.log
pause
exit /b 0

:try_py
%~1 -c "import sys,struct; sys.exit(0 if sys.version_info[:2] in ((3,12),(3,13)) and struct.calcsize('P')*8==64 else 1)" >nul 2>&1
if not errorlevel 1 set "PYCMD=%~1"
goto :eof
