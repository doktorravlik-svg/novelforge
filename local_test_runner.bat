@echo off
setlocal
cd /d "%~dp0"
title NovelForge Local Test Runner

:menu
cls
echo ==============================================
echo       NOVELFORGE LOCAL TEST RUNNER
echo ==============================================
echo.
echo 1. Quick automated checks (no model generation)
echo 2. Full automated regression + diagnostics
echo 3. Full checks + LIVE streaming generation in temporary DB
echo 4. Full checks + guided manual checklist
echo 5. Full + LIVE generation + guided manual checklist
echo 0. Exit
echo.
choice /c 123450 /n /m "Select test mode: "
if errorlevel 6 goto end
if errorlevel 5 goto liveguided
if errorlevel 4 goto guided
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
echo WARNING: This sends one short streaming prompt to the configured model.
echo The test uses a temporary SQLite database and does not touch your story database.
echo Generated text is not included in the diagnostic report.
choice /c YN /n /m "Continue with live provider test? "
if errorlevel 2 goto menu
python tools\local_test_runner.py --suite full --live-generation
goto result

:guided
python tools\local_test_runner.py --suite full --interactive-manual
goto result

:liveguided
echo.
echo WARNING: This sends one short streaming prompt to the configured model.
echo The test uses a temporary SQLite database and does not touch your story database.
echo Generated text is not included in the diagnostic report.
choice /c YN /n /m "Continue with live provider test and guided checks? "
if errorlevel 2 goto menu
python tools\local_test_runner.py --suite full --live-generation --interactive-manual
goto result

:result
echo.
echo Test runner finished. Review report.json and the ZIP bundle path printed above.
pause
goto menu

:end
endlocal
