@echo off
setlocal
chcp 65001 >nul
set "ROOT=D:\ue-verify-agent"
echo ============================================================
echo  UE 验收代理安装（只在 %ROOT% 内活动，不碰其他任何文件）
echo ============================================================
echo.

echo [1/5] 创建代理目录...
mkdir "%ROOT%" 2>nul

echo [2/5] 检查 git...
where git >nul 2>nul && goto havegit
echo 未安装 git，正在通过 winget 安装（需要几分钟）...
winget install --id Git.Git -e --accept-source-agreements --accept-package-agreements
if errorlevel 1 (
  echo 安装失败，请手动安装 Git 后重新运行本脚本。
  pause
  exit /b 1
)
:havegit

echo [3/5] 检查 python...
where python >nul 2>nul && goto havepy
winget install --id Python.Python.3.11 -e --accept-source-agreements --accept-package-agreements
if errorlevel 1 (
  echo 安装失败，请手动安装 Python 3.11（勾选 Add to PATH）后重新运行。
  pause
  exit /b 1
)
:havepy

echo [4/5] 生成"仅限本仓库"的访问密钥...
if not exist "%ROOT%\.ssh\id_ed25519" (
  mkdir "%ROOT%\.ssh" 2>nul
  ssh-keygen -t ed25519 -N "" -f "%ROOT%\.ssh\id_ed25519" -C "ue-verify-agent" -q
)

echo [5/5] 克隆仓库...
if not exist "%ROOT%\repo" (
  git clone https://github.com/autorlesshan-cmyk/Game_engineering_skill.git "%ROOT%\repo"
) else (
  git -C "%ROOT%\repo" pull --ff-only
)

echo.
echo ============================================================
echo  请复制下面这一整行公钥，去网页上添加：
echo  https://github.com/autorlesshan-cmyk/Game_engineering_skill/settings/keys
echo  （Settings - Deploy keys - Add deploy key - 勾选 Allow write access）
echo.
type "%ROOT%\.ssh\id_ed25519.pub"
echo.
echo ============================================================
echo  添加完成后回到这里，按任意键继续创建自动任务。
pause

schtasks /Create /TN "ue-verify-agent" /TR "powershell -NoProfile -ExecutionPolicy Bypass -File \"%ROOT%\agent.ps1\"" /SC MINUTE /MO 15 /F
echo.
echo 安装完成。代理每 15 分钟自动检查一次，有新版本就自动跑验收并回传结果。
echo 你可以把本窗口关掉，以后什么都不用做。
pause
