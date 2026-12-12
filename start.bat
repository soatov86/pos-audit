@echo off
setlocal EnableExtensions
rem ============================================================
rem  POS savdo terminali - ishga tushirish skripti
rem
rem  Ishlatish:
rem    start.bat            server ishga tushadi, brauzer ochiladi
rem    start.bat debug      debug rejimi (kod o'zgarsa avtomatik qayta yuklanadi)
rem    start.bat lan        tarmoqqa chiqaradi (0.0.0.0) - boshqa kompyuterlar ham kiradi
rem    start.bat seed       bazani BUTUNLAY qayta yaratadi (DIQQAT: tarix ochadi)
rem
rem  Brauzer ochilmasin desa:  set NOBROWSER=1  &&  start.bat
rem ============================================================

cd /d "%~dp0"
set "PYTHON=%~dp0.venv\Scripts\python.exe"
set "PYTHONPATH=%~dp0"

if not exist "%PYTHON%" (
  echo [XATO] virtual muhit topilmadi: %PYTHON%
  echo.
  echo  Bir marta yaratib oling:
  echo    python -m venv .venv
  echo    .venv\Scripts\python.exe -m pip install flask
  echo.
  pause
  exit /b 1
)

if /i "%~1"=="seed" (
  echo [..] baza qayta yaratilmoqda...
  "%PYTHON%" -m pos.seed
  echo.
  pause
  exit /b %errorlevel%
)

if not exist "data\pos.db" (
  echo [..] baza yo'q - demo ma'lumot bilan yaratilmoqda...
  "%PYTHON%" -m pos.seed
  echo.
)

rem Sukut: faqat shu kompyuter uchun (127.0.0.1). Tarmoq kerak bo'lsa: start.bat lan
set "POS_HOST=127.0.0.1"
if /i "%~1"=="lan" set "POS_HOST=0.0.0.0"
set "POS_PORT=8080"
set "POS_DEBUG="
if /i "%~1"=="debug" set "POS_DEBUG=1"

echo ============================================================
echo   Manzil : http://%POS_HOST%:%POS_PORT%/terminal
echo   Panel  : http://%POS_HOST%:%POS_PORT%/admin/dashboard
echo   Kirish : admin / admin123    (yoki PIN 1111)
echo   Boshqar: manager / manager123, sotuvchi / seller123, omborchi / wh12345
if defined POS_DEBUG echo   DEBUG  : yoqilgan (o'zgarishlar avtomatik qayta yuklanadi)
if "%POS_HOST%"=="0.0.0.0" echo   DIQQAT : server tarmoqdan ham ochiq
echo   To'xtatish: Ctrl+C
echo ============================================================
echo.

if not defined NOBROWSER start "" /b cmd /c "timeout /t 2 /nobreak >nul & start http://%POS_HOST%:%POS_PORT%/terminal"

"%PYTHON%" -m pos.app

echo.
echo Server to'xtadi.
pause
