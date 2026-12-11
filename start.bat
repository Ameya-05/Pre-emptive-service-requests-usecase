@echo off
setlocal
title NovaBank Proactive Service AI - launcher
cd /d "%~dp0"

echo.
echo  ==== NovaBank Proactive Service AI demo ====
echo.

where python >nul 2>nul || (echo [ERROR] Python 3.11+ is required: https://www.python.org/downloads/ & pause & exit /b 1)
where npm >nul 2>nul || (echo [ERROR] Node.js 18+ is required: https://nodejs.org/ & pause & exit /b 1)

if not exist "backend\.venv\Scripts\python.exe" (
  echo [1/4] Creating Python virtual environment...
  python -m venv "backend\.venv" || (echo [ERROR] Could not create venv & pause & exit /b 1)
)

echo [2/4] Installing backend packages (first run takes a minute)...
"backend\.venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r "backend\requirements.txt" || (echo [ERROR] pip install failed & pause & exit /b 1)

if not exist "backend\.env" (
  copy "backend\.env.example" "backend\.env" >nul
  echo.
  echo  [!] Created backend\.env - open it and paste your GROQ_API_KEY, then run start.bat again.
  echo      ^(The demo also works without a key, using rule-based reasoning.^)
  echo.
)

if not exist "frontend\node_modules" (
  echo [3/4] Installing frontend packages...
  pushd frontend
  call npm install --no-audit --no-fund || (popd & echo [ERROR] npm install failed & pause & exit /b 1)
  popd
)

echo [4/4] Starting servers...
start "NovaBank backend (port 8000)" /D "%~dp0backend" cmd /k ".venv\Scripts\python.exe -m uvicorn app.main:app --port 8000"
start "NovaBank frontend (port 5173)" /D "%~dp0frontend" cmd /k "npm run dev"

timeout /t 6 /nobreak >nul
start "" http://localhost:5173

echo.
echo  Demo running at http://localhost:5173
echo  Presenter controls: click "Presenter" (top right) or press Ctrl+Shift+P
echo  To stop: close the two server windows.
echo.
pause
