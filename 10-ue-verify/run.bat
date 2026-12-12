@echo off
setlocal
cd /d "%~dp0"

set "PY="
where python >nul 2>nul && (set "PY=python" & goto run)
where py >nul 2>nul && (set "PY=py -3" & goto run)

echo.
echo [ERROR] Python not found. Please install Python 3.9+ from:
echo         https://www.python.org/downloads/
echo         (Check "Add python.exe to PATH"), then run this file again.
echo.
pause
exit /b 2

:run
echo [INFO] Using interpreter: %PY%
echo.
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"
%PY% -u verify_all_ue.py %*
set "rc=%errorlevel%"
echo.
if "%rc%"=="0" (
    echo [DONE] All checks passed. Please send back "verify-report-Windows-*.md".
) else (
    echo [DONE] Some checks failed. Please send back the report file;
    echo        it contains the full output and the failing API locations.
)
echo.
pause
exit /b %rc%
