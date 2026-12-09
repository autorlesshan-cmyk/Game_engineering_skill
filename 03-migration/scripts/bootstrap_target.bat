@echo off
rem 兼容入口（Windows）：内部调用跨平台的 bootstrap_target.py。
setlocal
where python >nul 2>nul
if errorlevel 1 ( echo 找不到 python；请安装 Python 3 并加入 PATH。 1>&2 & exit /b 2 )
python "%~dp0bootstrap_target.py" %*
exit /b %errorlevel%
