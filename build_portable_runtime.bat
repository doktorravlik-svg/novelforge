@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"
rem ============================================================
rem  NovelForge portable runtime builder (Phase 6 slice 16, p. 306)
rem  Builds runtime_py\ from the official Python 3.14 Embeddable
rem  package (amd64) and installs the CORE dependencies only:
rem  requests, jsonschema, json-repair, mistune (see pyproject.toml).
rem  dev extras (transformers/sentencepiece/protobuf/pytest) and the
rem  optional docx group are intentionally NOT installed.
rem  Re-running is idempotent: an existing runtime_py\python.exe
rem  short-circuits straight to the dependency/smoke steps.
rem ============================================================

set "PYVER=3.14.11"
set "EMBED_URL=https://www.python.org/ftp/python/%PYVER%/python-%PYVER%-embed-amd64.zip"
set "EMBED_ZIP=%TEMP%\python-%PYVER%-embed-amd64.zip"
set "RUNTIME_DIR=%CD%\runtime_py"
set "PYEXE=%RUNTIME_DIR%\python.exe"

where python >nul 2>nul
if errorlevel 1 (
  echo [build] System python not found - needed only to download/extract.
  echo [build] Install Python 3.11+ ^(with pip^) or place python-%PYVER%-embed-amd64.zip in %%TEMP%%.
  pause
  exit /b 1
)

if not exist "%PYEXE%" (
  if not exist "%EMBED_ZIP%" (
    echo [build] Downloading Python %PYVER% embeddable package...
    powershell -NoProfile -Command "Invoke-WebRequest -Uri '%EMBED_URL%' -OutFile '%EMBED_ZIP%' -UseBasicParsing"
    if errorlevel 1 (
      echo [build] Download failed: %EMBED_URL%
      pause
      exit /b 1
    )
  )
  if not exist "%RUNTIME_DIR%" mkdir "%RUNTIME_DIR%"
  echo [build] Extracting embeddable package into runtime_py\ ...
  powershell -NoProfile -Command "Expand-Archive -LiteralPath '%EMBED_ZIP%' -DestinationPath '%RUNTIME_DIR%' -Force"
  if errorlevel 1 (
    echo [build] Extraction failed.
    pause
    exit /b 1
  )
) else (
  echo [build] runtime_py\python.exe already present - reusing it.
)

if not exist "%PYEXE%" (
  echo [build] ERROR: %PYEXE% missing after extraction.
  pause
  exit /b 1
)

rem --- sqlite3 must be usable inside the embeddable build --------------
if not exist "%RUNTIME_DIR%\sqlite3.dll" (
  echo [build] WARNING: sqlite3.dll not found in runtime_py\ - checking import anyway...
)
"%PYEXE%" -c "import sqlite3; print('[build] sqlite3 OK', sqlite3.sqlite_version)"
if errorlevel 1 (
  echo [build] ERROR: sqlite3 import failed in the portable runtime.
  pause
  exit /b 1
)

rem --- Patch python314._pth: enable site + project root on sys.path ----
rem  Without "import site" the Lib\site-packages deps never load; without
rem  ".." the novelforge_runtime package in the repo root is invisible.
set "PTH=%RUNTIME_DIR%\python314._pth"
if not exist "%PTH%" set "PTH=%RUNTIME_DIR%\python311._pth"
if not exist "%PTH%" (
  echo [build] ERROR: ._pth file not found in runtime_py\.
  pause
  exit /b 1
)
findstr /B /C:"import site" "%PTH%" >nul
if errorlevel 1 (
  echo.>>"%PTH%"
  echo import site>>"%PTH%"
  echo [build] Patched %PTH%: appended "import site".
)
findstr /B /C:".." "%PTH%" >nul
if errorlevel 1 (
  echo ..>>"%PTH%"
  echo [build] Patched %PTH%: appended ".." ^(repo root on sys.path^).
)

rem --- Core dependencies into the portable site-packages ---------------
if not exist "%RUNTIME_DIR%\Lib\site-packages" mkdir "%RUNTIME_DIR%\Lib\site-packages"
echo [build] Installing core dependencies into runtime_py\Lib\site-packages ...
"%PYEXE%" -m pip --version >nul 2>nul
if errorlevel 1 (
  echo [build] Bootstrapping pip via get-pip.py ...
  powershell -NoProfile -Command "Invoke-WebRequest -Uri 'https://bootstrap.pypa.io/get-pip.py' -OutFile '%TEMP%\get-pip.py' -UseBasicParsing"
  if errorlevel 1 (
    echo [build] pip bootstrap download failed.
    pause
    exit /b 1
  )
  "%PYEXE%" "%TEMP%\get-pip.py" --quiet
  if errorlevel 1 (
    echo [build] pip bootstrap failed.
    pause
    exit /b 1
  )
)
"%PYEXE%" -m pip install --upgrade --no-warn-script-location ^
  "requests>=2.34.0" "jsonschema>=4.23.0" "json-repair>=0.64.10" "mistune>=3.1.0" ^
  --target "%RUNTIME_DIR%\Lib\site-packages"
if errorlevel 1 (
  echo [build] Dependency install failed.
  pause
  exit /b 1
)

rem --- Smoke test: imports, CLI entry, temp DB open ---------------------
echo [build] Smoke test...
"%PYEXE%" -c "import sys; assert any('site-packages' in p for p in sys.path), 'site-packages missing from sys.path'; import mistune, requests, jsonschema; print('[smoke] core deps import OK')"
if errorlevel 1 (
  echo [build] ERROR: core dependency import failed.
  pause
  exit /b 1
)
"%PYEXE%" -m novelforge_runtime --help >nul
if errorlevel 1 (
  echo [build] ERROR: python -m novelforge_runtime failed.
  pause
  exit /b 1
)
echo [smoke] CLI entry OK
"%PYEXE%" -c "import tempfile, os; from novelforge_adapter import Adapter; fd, p = tempfile.mkstemp(suffix='.db'); os.close(fd); a = Adapter(p, {'default_scope_policy': 'quarantine', 'dynamic_path_rules': [], 'fields': {}}); a.ensure_branch('smoke', 'story', 'chat'); a.close(); os.unlink(p); print('[smoke] temp DB open OK')"
if errorlevel 1 (
  echo [build] ERROR: temp DB open failed.
  pause
  exit /b 1
)

echo.
echo [build] Portable runtime ready: %RUNTIME_DIR%
echo [build] novelforge_menu.bat auto-detects runtime_py\python.exe when present.
pause
endlocal
