@echo off
rem 兼容入口：Windows 包装，内部调用跨平台的 run_ue.py。
rem 用法：run_ue.bat <项目.uproject> <规格.json> [资产路径]
setlocal
where python >nul 2>nul
if errorlevel 1 (
  echo 找不到 python；请安装 Python 3 并加入 PATH。 1>&2
  exit /b 2
)
python "%~dp0run_ue.py" %*
exit /b %errorlevel%
