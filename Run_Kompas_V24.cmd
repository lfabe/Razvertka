@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "CHECK=import sys, pythoncom, win32com.client; sys.exit(sys.version_info[:2] < (3, 8))"
if "%~1"=="" set "CHECK=import tkinter.ttk; %CHECK%"
for %%P in ("%USERPROFILE%\Miniconda3\python.exe" "python.exe" "%ProgramData%\ASCON\KOMPAS-3D\24\Python 3\App\python.exe") do (
  "%%~P" -c "%CHECK%" >nul 2>nul && (
    set "PYTHON_EXE=%%~P"
    goto run
  )
)
py -3 -c "%CHECK%" >nul 2>nul || (
  echo Python 3.8+ with pywin32 is required.
  pause
  exit /b 1
)
py -3 "%~dp0ruled_lap_v24.py" %*
goto done
:run
"%PYTHON_EXE%" "%~dp0ruled_lap_v24.py" %*
:done
set "RC=%ERRORLEVEL%"
if "%~1"=="" if "%RC%"=="0" exit /b 0
echo(
echo Exit code: %RC%
pause
exit /b %RC%
