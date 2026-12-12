@echo off
cd /d "%~dp0"
set "MINIBOT_PY=C:\Users\mkirp\.venv\Scripts\python.exe"
if exist "%MINIBOT_PY%" goto found
echo Existing Windows Python environment not found.
echo Install Python and pyserial, then run: python control_app.py
pause
exit /b 1
:found
"%MINIBOT_PY%" -c "import serial, sounddevice" 2>nul
if errorlevel 1 (
 echo Missing audio/serial dependencies. Run: "%MINIBOT_PY%" -m pip install pyserial==3.5 sounddevice==0.5.3
 pause
 exit /b 1
)
"%MINIBOT_PY%" -u control_app.py
pause
