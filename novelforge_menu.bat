@echo off
setlocal
cd /d "%~dp0"
if exist "novelforge.local.bat" call "novelforge.local.bat"
if not defined NOVELFORGE_DB_PATH set "NOVELFORGE_DB_PATH=%CD%\data\novelforge.db"
if not defined NOVELFORGE_REGISTRY_PATH set "NOVELFORGE_REGISTRY_PATH=%CD%\novelforge_fields.registry.json"
if not defined NOVELFORGE_CORE_PATH set "NOVELFORGE_CORE_PATH=%CD%\NovelForge_v2.2.4.json"
if not defined KOBOLDCPP_API set "KOBOLDCPP_API=http://127.0.0.1:5001/v1"
if not defined KOBOLDCPP_MODEL set "KOBOLDCPP_MODEL=koboldcpp/Gemma4-26B-A4B-Uncensored-HauhauCS-Balanced-IQ4_XS"
if not defined NOVELFORGE_PROFILES_PATH set "NOVELFORGE_PROFILES_PATH=%CD%\data\runtime_profiles.json"
if not defined NOVELFORGE_PROVIDER set "NOVELFORGE_PROVIDER=koboldcpp"
if not defined NOVELFORGE_PROVIDERS_PATH set "NOVELFORGE_PROVIDERS_PATH=%CD%\data\providers.json"
:menu
cls
echo ==========================================
echo             NOVELFORGE LAUNCHER
echo ==========================================
echo.
echo  1. Start Authoring UI
echo  2. Check selected model provider and local files
echo  3. Initialize a new story branch
echo  4. Create database backup
echo  5. Restore database backup
echo  6. List Runtime profiles
echo  7. Open project folder
echo  8. Edit Runtime settings
echo  9. Edit model providers
echo 10. Local diagnostics and tests
echo  0. Exit
echo.
choice /c 123456789A0 /n /m "Select action: "
if errorlevel 11 goto end
if errorlevel 10 goto localtests
if errorlevel 9 goto providers
if errorlevel 8 goto configure
if errorlevel 7 (start "" "%CD%" & goto menu)
if errorlevel 6 goto profiles
if errorlevel 5 goto restore
if errorlevel 4 goto backup
if errorlevel 3 goto init
if errorlevel 2 goto health
if errorlevel 1 goto serve
:configure
if not exist "novelforge.local.bat" copy "novelforge.local.bat.example" "novelforge.local.bat" >nul
notepad "novelforge.local.bat"
echo Save changes, then restart NovelForge to apply them.
pause
goto menu
:localtests
call "%CD%\local_test_runner.bat"
goto menu
:providers
if not exist "%NOVELFORGE_PROVIDERS_PATH%" (
  if not exist "%CD%\data" mkdir "%CD%\data"
  copy "%CD%\data\providers.example.json" "%NOVELFORGE_PROVIDERS_PATH%" >nul
)
notepad "%NOVELFORGE_PROVIDERS_PATH%"
echo Select NOVELFORGE_PROVIDER in Runtime settings, and set API keys in Windows environment variables.
pause
goto menu
:serve
echo.
echo Starting NovelForge UI...
start "" "http://127.0.0.1:8765"
python -m novelforge_runtime --db "%NOVELFORGE_DB_PATH%" --registry "%NOVELFORGE_REGISTRY_PATH%" --core "%NOVELFORGE_CORE_PATH%" --provider "%NOVELFORGE_PROVIDER%" --providers "%NOVELFORGE_PROVIDERS_PATH%" --profiles "%NOVELFORGE_PROFILES_PATH%" serve
pause
goto menu
:health
python -m novelforge_runtime --db "%NOVELFORGE_DB_PATH%" --registry "%NOVELFORGE_REGISTRY_PATH%" --core "%NOVELFORGE_CORE_PATH%" --provider "%NOVELFORGE_PROVIDER%" --providers "%NOVELFORGE_PROVIDERS_PATH%" --profiles "%NOVELFORGE_PROFILES_PATH%" health
pause
goto menu
:init
set /p BRANCH=Branch ID (e.g. main): 
set /p STORY=Story ID (e.g. my-novel): 
set /p TITLE=Document title: 
if not defined TITLE set "TITLE=Untitled Novel"
python -m novelforge_runtime --db "%NOVELFORGE_DB_PATH%" --registry "%NOVELFORGE_REGISTRY_PATH%" --core "%NOVELFORGE_CORE_PATH%" init --branch "%BRANCH%" --story "%STORY%" --title "%TITLE%"
pause
goto menu
:backup
if not exist "%CD%\backups" mkdir "%CD%\backups"
set "BACKUP=%CD%\backups\novelforge-latest.db"
python -m novelforge_runtime --db "%NOVELFORGE_DB_PATH%" backup --output "%BACKUP%"
pause
goto menu
:restore
echo WARNING: Close all NovelForge windows/processes before restore.
set /p BACKUP=Full path to backup .db file: 
if not exist "%BACKUP%" (echo Backup file not found.& pause & goto menu)
choice /c YN /m "Restore will replace current DB (a .pre-restore copy is preserved). Continue"
if errorlevel 2 goto menu
python -m novelforge_runtime --db "%NOVELFORGE_DB_PATH%" restore --input "%BACKUP%" --confirm-restore
pause
goto menu
:profiles
python -m novelforge_runtime --profiles "%NOVELFORGE_PROFILES_PATH%" profile list
pause
goto menu
:end
endlocal
