@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo ============================================================
echo  Game Skills verification - Unity 6 checks + UE 4 checks
echo  This window must stay open. Total time: 10-40 minutes.
echo ============================================================
echo.

set "PY_UNITY=%~dp0skill-verify-kit\runtime-win\python.exe"
set "PY_UE=%~dp0ue-verify-kit\runtime-win\python.exe"
if not exist "%PY_UNITY%" set "PY_UNITY=python"
if not exist "%PY_UE%" set "PY_UE=python"

set "RC_U=0"
set "RC_E=0"

echo [PART 1/2] Unity checks (behavior / art / migration / whitebox / UE-detect / dist)
echo ------------------------------------------------------------
cd /d "%~dp0skill-verify-kit"
"%PY_UNITY%" verify_all.py
set "RC_U=!errorlevel!"
echo.
echo [Unity part exit code: !RC_U!]
echo.

echo [PART 2/2] UE checks (toolkit / migration / art / whitebox)
echo ------------------------------------------------------------
cd /d "%~dp0ue-verify-kit"
"%PY_UE%" verify_all_ue.py
set "RC_E=!errorlevel!"
echo.
echo [UE part exit code: !RC_E!]
echo.

cd /d "%~dp0"
echo ============================================================
echo  SUMMARY
echo   Unity part : exit !RC_U!
echo   UE part    : exit !RC_E!
echo.
echo   Reports are in each kit folder:
echo     skill-verify-kit\验证报告-*.md
echo     ue-verify-kit\验证报告-*.md
echo.
echo   If you see failures, copy the LAST 60 LINES of this window.
echo ============================================================
echo.
pause
