@echo off
cd /d "%~dp0"
echo === EcoCollect setup ===
set "PY="
where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
  where python >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo Python 3.10 or newer is required. Install it from https://www.python.org and tick "Add python.exe to PATH".
  pause
  exit /b 1
)
if not exist .venv\Scripts\activate.bat (
  %PY% -m venv .venv
  if errorlevel 1 (
    echo Could not create the virtual environment.
    pause
    exit /b 1
  )
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
if errorlevel 1 (
  echo Package installation failed. Check your internet connection and run setup_windows.bat again.
  pause
  exit /b 1
)
if not exist .streamlit\secrets.toml copy .streamlit\secrets.toml.example .streamlit\secrets.toml >nul
echo.
echo Setup done. API keys are OPTIONAL - the website and chatbot work without them.
echo Start the website by double-clicking run_windows.bat (or type: run_windows.bat)
pause
