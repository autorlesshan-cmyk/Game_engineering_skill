@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

rem 优先用随包 Python（无需安装）
set "PY=%~dp0runtime-win\python.exe"
if exist "%PY%" (
    echo 使用随包 Python：%PY%
    goto run
)

rem 回退：系统已安装的 python
where python >nul 2>nul && (set "PY=python" & goto run)
where py >nul 2>nul && (set "PY=py -3" & goto run)

echo.
echo 没有找到 Python。本工具包内应带 runtime-win\python.exe，
echo 如果缺失，请重新解压完整的 skill-verify-kit。
echo.
pause
exit /b 2

:run
"%PY%" verify_all.py %*
echo.
echo 完成。请把生成的「验证报告-*.md」发回。
pause
