@echo off
cd /d "%~dp0"
if not exist .venv (
  py -3 -m venv .venv
)
call .venv\Scripts\activate.bat
python -m pip install -q -r requirements.txt
echo Quan ly: http://127.0.0.1:8787/admin
echo Lan dau mo trang quan ly de tao tai khoan admin va them key API.
python -m uvicorn app:app --host 127.0.0.1 --port 8787
