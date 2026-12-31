@echo off
setlocal
cd /d "%~dp0"
set "VOXSCENE_DATA=%~dp0runtime\Bandori"
set "UV_CACHE_DIR=%~dp0runtime\uv-cache"
set "UV_PYTHON_INSTALL_DIR=%~dp0runtime\python"
set "HF_HOME=%~dp0runtime\hub"
set "py=%VOXSCENE_DATA%\env\Scripts\python.exe"
set "asr=%~dp0runtime\project\.venv\Scripts\python.exe"
set "uv=%~dp0runtime\uv.exe"
if not exist runtime mkdir runtime
if not exist "%uv%" (
 powershell.exe -NoProfile -Command "$ErrorActionPreference='Stop';$m=Invoke-RestMethod 'https://pypi.org/pypi/uv/0.8.22/json';$w=$m.urls|Where-Object filename -like '*win_amd64.whl'|Select-Object -First 1;Invoke-WebRequest -UseBasicParsing $w.url -OutFile runtime\uv.zip;if((Get-FileHash runtime\uv.zip).Hash -ne $w.digests.sha256){throw 'Checksum mismatch'};Expand-Archive runtime\uv.zip runtime\tools -Force;Get-ChildItem runtime\tools -Filter uv.exe -Recurse|Select-Object -First 1|Copy-Item -Destination runtime\uv.exe" || goto fail
)
if exist runtime\ready.txt if exist "%py%" if exist "%asr%" (
 findstr /x /l /c:"%CD%" runtime\ready.txt >nul && goto launch
)
echo Preparing local voices and transcription. First launch downloads several GB.
"%uv%" venv --relocatable --clear --python 3.11 "%VOXSCENE_DATA%\env" || goto fail
"%uv%" venv --relocatable --clear --python 3.11 "runtime\project\.venv" || goto fail
"%uv%" pip install --python "%py%" --index https://download.pytorch.org/whl/cpu --index-strategy unsafe-best-match -r requirements.txt PyQt5 imageio-ffmpeg || goto fail
"%uv%" pip install --python "%asr%" faster-whisper soundfile || goto fail
"%py%" -X utf8 setup_runtime.py || goto fail
>runtime\ready.txt echo %CD%
:launch
"%py%" -X utf8 studio.py
if errorlevel 1 goto fail
exit /b
:fail
echo Setup or startup failed. Check your connection and studio.log, then run Start.cmd again.
pause
