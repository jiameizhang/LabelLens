@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
title LabelLens
set "mode="
if /i "%~1"=="--no-browser" set "mode=--no-browser"
pushd "%~dp0" || goto missing
if not exist "launcher.py" goto missing
if not exist "app.py" goto missing
echo 正在检查本机 Python 环境，请稍候...
set "runtime="
if defined LABELLENS_PYTHON call :probe "%LABELLENS_PYTHON%"
call :probe "%~dp0.venv\Scripts\python.exe"
for /d %%D in ("%USERPROFILE%\AppData\Local\Programs\Python\Python3*") do call :probe "%%~fD\python.exe"
for /d %%D in ("%LocalAppData%\Programs\Python\Python3*" "%ProgramFiles%\Python3*") do call :probe "%%~fD\python.exe"
if not defined runtime for /f "delims=" %%F in ('where.exe py.exe 2^>nul ^| findstr.exe /i /v /c:"WindowsApps"') do call :probe "%%F" -3
if not defined runtime for /f "delims=" %%F in ('where.exe python.exe 2^>nul ^| findstr.exe /i /v /c:"WindowsApps"') do call :probe "%%F"
for %%D in ("%USERPROFILE%\anaconda3" "%USERPROFILE%\miniconda3" "%ProgramData%\anaconda3" "D:\Anaconda3") do call :probe "%%~fD\python.exe"
if not defined runtime goto nopython
echo Python: "%runtime%" %pyver%
"%runtime%" %pyver% -E -s -X utf8 launcher.py %mode%
set "rc=%errorlevel%"
popd
if not "%rc%"=="0" if not defined mode pause
exit /b %rc%

:probe
if defined runtime exit /b 0
if not exist "%~1" exit /b 0
"%~1" %2 -I -c "import sys, sqlite3, webbrowser, ssl; sys.exit(sys.version_info[:2] < (3,10))" >nul 2>&1
if errorlevel 1 exit /b 0
set "runtime=%~1"
set "pyver=%2"
exit /b 0

:nopython
echo 未找到可运行的 Python 3.10 或更高版本。请检查安装，或参照 START.md 设置 LABELLENS_PYTHON。
goto fail
:missing
echo 未能找到启动文件。请先完整解压项目到有写入权限的目录，再双击 start.cmd。
:fail
if not defined mode pause
exit /b 1
