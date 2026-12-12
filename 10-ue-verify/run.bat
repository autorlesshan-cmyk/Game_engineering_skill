@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

rem 优先找系统 python，其次 py 启动器
set "PY="
where python >nul 2>nul && (set "PY=python" & goto run)
where py >nul 2>nul && (set "PY=py -3" & goto run)

echo.
echo 没有找到 Python。请安装 Python 3.9 或更高版本：
echo   https://www.python.org/downloads/
echo 安装时勾选 "Add python.exe to PATH"，装好后重新双击本文件。
echo.
pause
exit /b 2

:run
echo 使用解释器：%PY%
echo.
%PY% -u verify_all_ue.py %*
set "rc=%errorlevel%"
echo.
if "%rc%"=="0" (
    echo 验收通过。请把生成的「验证报告-*.md」发回。
) else (
    echo 有失败项。请把「验证报告-*.md」发回，报告里有失败包的完整输出与 API 定位。
)
echo.
pause
exit /b %rc%
