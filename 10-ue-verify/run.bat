@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

rem Known machine paths preset (shipped with the bundle)
if exist "%~dp0paths-preset.bat" call "%~dp0paths-preset.bat"

rem Persistent path config (survives re-extracting the bundle)
if exist "%USERPROFILE%\.ue-verify\paths.bat" call "%USERPROFILE%\.ue-verify\paths.bat"

echo ============================================================
echo  UE verify kit - four skill lines
echo ============================================================
echo.

rem 0) Quick environment preflight with the bundled Python (if present)
if exist "%~dp0runtime-win\python.exe" goto haspy
echo [WARN] bundled python missing, will try system python
goto run

:haspy
echo [1/3] Environment preflight (5 seconds)...
if defined UE_ENGINE_ROOT echo [INFO] UE_ENGINE_ROOT = %UE_ENGINE_ROOT%
"%~dp0runtime-win\python.exe" -u verify_all_ue.py --preflight-only
if errorlevel 1 (
    echo.
    echo [STOP] Environment check failed. See messages above.
    echo        Fix the issue, then double-click run.bat again.
    echo.
    pause
    exit /b 3
)

:run
echo.
echo [2/3] Running full verification (10-40 minutes, do not close this window)...
if exist "%~dp0runtime-win\python.exe" (
    "%~dp0runtime-win\python.exe" -u verify_all_ue.py %*
) else (
    python -u verify_all_ue.py %*
)
set "rc=%errorlevel%"
echo.
echo [3/3] Exit code: %rc%
echo.
echo [INFO] Cleaning up leftover UE processes...
if exist "%~dp0scripts\cleanup_ue_leftovers.py" (
    "%~dp0runtime-win\python.exe" "%~dp0scripts\cleanup_ue_leftovers.py" 2>nul
)
echo.
if "%rc%"=="0" (
    echo [DONE] All four lines passed. Report file is in this folder.
) else (
    echo [DONE] Failed. Last 60 lines of verify-run.log:
    echo ================ BEGIN LOG TAIL ================
    powershell -NoProfile -Command "if (Test-Path verify-run.log) { Get-Content verify-run.log -Tail 60 }"
    echo ================= END LOG TAIL ==================
)
echo.
echo [TIP] Copy the lines above and paste them into the chat.
pause
exit /b %rc%
