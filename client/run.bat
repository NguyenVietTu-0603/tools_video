@echo off
cd /d "%~dp0"
where npm >nul 2>nul
if errorlevel 1 (
  echo Can cai Node.js 20+ de build giao dien React.
  exit /b 1
)
pushd ui
if not exist node_modules (
  call npm install
  if errorlevel 1 (
    popd
    exit /b 1
  )
)
call npm run build
if errorlevel 1 (
  popd
  exit /b 1
)
popd
if not exist .venv (
  py -3 -m venv .venv
)
call .venv\Scripts\activate.bat
python -m pip install -q -r requirements.txt
python main.py
