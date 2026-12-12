@echo off
setlocal
set "ROOT=D:\ue-verify-agent"
echo ============================================================
echo  UE verify agent setup.
echo  This agent ONLY touches %ROOT% - nothing else.
echo ============================================================
echo.

echo [1/5] Creating agent folder...
mkdir "%ROOT%" 2>nul

echo [2/5] Checking git...
where git >nul 2>nul && goto havegit
echo git not found, installing via winget (a few minutes)...
winget install --id Git.Git -e --accept-source-agreements --accept-package-agreements
if errorlevel 1 (
  echo Install failed. Please install Git manually, then run this again.
  pause
  exit /b 1
)
:havegit

echo [3/5] Checking python...
where python >nul 2>nul && goto havepy
winget install --id Python.Python.3.11 -e --accept-source-agreements --accept-package-agreements
if errorlevel 1 (
  echo Install failed. Please install Python 3.11 (check "Add to PATH"), then run again.
  pause
  exit /b 1
)
:havepy

echo [4/5] Generating a repo-only access key...
if not exist "%ROOT%\.ssh\id_ed25519" (
  mkdir "%ROOT%\.ssh" 2>nul
  ssh-keygen -t ed25519 -N "" -f "%ROOT%\.ssh\id_ed25519" -C "ue-verify-agent" -q
)

echo [5/5] Cloning the repo...
if not exist "%ROOT%\repo" (
  git clone https://github.com/autorlesshan-cmyk/Game_engineering_skill.git "%ROOT%\repo"
) else (
  git -C "%ROOT%\repo" pull --ff-only
)

echo.
echo ============================================================
echo  COPY THE LINE BELOW (the whole ssh-ed25519 ... line):
type "%ROOT%\.ssh\id_ed25519.pub"
echo.
echo  Then open this URL in your browser and paste it there:
echo  https://github.com/autorlesshan-cmyk/Game_engineering_skill/settings/keys
echo  (Add deploy key - check "Allow write access" - Add key)
echo ============================================================
echo.
echo  After adding the key, come back here and press any key.
pause

schtasks /Create /TN "ue-verify-agent" /TR "powershell -NoProfile -ExecutionPolicy Bypass -File \"%ROOT%\agent.ps1\"" /SC MINUTE /MO 15 /F
echo.
echo Done. The agent checks every 15 minutes automatically.
echo You can close this window and never touch it again.
pause
