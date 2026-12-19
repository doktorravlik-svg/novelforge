@echo off
setlocal
cd /d "%~dp0"
echo NovelForge first-time setup
echo.
where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3.10+ and enable "Add Python to PATH".
  pause
  exit /b 1
)
python --version
if not exist "data" mkdir "data"
if not exist "backups" mkdir "backups"
if not exist "novelforge.local.bat" (
  copy "novelforge.local.bat.example" "novelforge.local.bat" >nul
  echo Created novelforge.local.bat. Edit it to set paths and KoboldCPP endpoint.
) else (
  echo novelforge.local.bat already exists; leaving it unchanged.
)
python -m py_compile novelforge_runtime\cli.py novelforge_runtime\runtime.py novelforge_runtime\koboldcpp_client.py
if errorlevel 1 (
  echo Python source check failed.
  pause
  exit /b 1
)
echo.
echo Setup complete. Edit novelforge.local.bat, then run novelforge_menu.bat.
pause
endlocal
