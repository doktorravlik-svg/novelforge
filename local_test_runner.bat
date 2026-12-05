@echo off
setlocal
cd /d "%~dp0"
title NovelForge Local Test Runner

echo ==============================================
echo       NOVELFORGE LOCAL TEST RUNNER
echo ==============================================
echo.
echo 1. Quick checks (no model generation)
echo 2. Full automated regression + diagnostics
echo 3. Full checks + LIVE provider generation in a temporary database
echo 0. Exit
echo.
choice /c 1230 /n /m "Select test mode: "
if errorlevel 4 goto end
if errorlevel 3 goto live
if errorlevel 2 goto full
if errorlevel 1 goto quick

:quick
python tools\local_test_runner.py --suite quick
goto result

:full
python tools\local_test_runner.py --suite full
goto result

:live
echo.
echo WARNING: This sends one short test prompt to the configured model.
echo The test uses a temporary SQLite database and does not touch your story database.
echo The generated text is not included in the diagnostic report.
choice /c YN /n /m "Continue with live provider test? "
if errorlevel 2 goto menu
python tools\local_test_runner.py --suite full --live-generation
goto result

:result
echo.
echo Test runner finished. Open the printed report and ZIP bundle paths.
pause
goto menu

:menu
cls
echo ==============================================
echo       NOVELFORGE LOCAL TEST RUNNER
echo ==============================================
echo.
echo 1. Quick checks (no model generation)
echo 2. Full automated regression + diagnostics
echo 3. Full checks + LIVE provider generation in a temporary database
echo 0. Exit
echo.
choice /c 1230 /n /m "Select test mode: "
if errorlevel 4 goto end
if errorlevel 3 goto live
if errorlevel 2 goto full
if errorlevel 1 goto quick

:end
endlocal
