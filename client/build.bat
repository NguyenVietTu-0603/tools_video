@echo off
setlocal EnableExtensions
cd /d "%~dp0"

where py >nul 2>nul
if errorlevel 1 (
  echo Can Python 3.10+. Cai tu https://www.python.org/downloads/ ^(tick Add to PATH^).
  exit /b 1
)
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
python -m pip install -q --upgrade pip
python -m pip install -q -r requirements.txt pyinstaller

echo.
echo [1/2] Dong goi ung dung...
pyinstaller --noconfirm --clean studio.spec
if errorlevel 1 exit /b 1

set "ISCC="
if exist "%LocalAppData%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LocalAppData%\Programs\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"

if not defined ISCC (
  echo.
  echo [2/2] Chua co Inno Setup. Dang thu cai bang winget...
  winget install --id JRSoftware.InnoSetup -e --accept-package-agreements --accept-source-agreements
  if exist "%LocalAppData%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LocalAppData%\Programs\Inno Setup 6\ISCC.exe"
  if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
)

if not defined ISCC (
  echo Khong bien duoc bo cai. Ban co the gui thu muc dist\StudioChuoiShot
  echo hoac cai Inno Setup 6 roi chay lai build.bat
  echo Ung dung da dong goi: dist\StudioChuoiShot\StudioChuoiShot.exe
  exit /b 0
)

echo.
echo [2/2] Tao file cai dat...
"%ISCC%" installer\studio.iss
if errorlevel 1 exit /b 1

echo.
echo Xong. Gui cho khach file:
echo   dist\StudioChuoiShot-Setup.exe
echo Khach chay Setup, xong mo "Studio chuoi shot" tu Start Menu hoac Desktop.
endlocal
