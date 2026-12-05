@echo off
setlocal
title BISA - Bengkel Integrated Service Application
cd /d "%~dp0"

where python >nul 2>nul
if not errorlevel 1 (
  set "PYTHON=python"
) else (
  where py >nul 2>nul
  if errorlevel 1 (
    echo.
    echo Python tidak ditemukan di PATH.
    echo Install Python 3.12 lalu jalankan ulang file ini.
    echo.
    pause
    exit /b 1
  )
  set "PYTHON=py"
)

echo ============================================================
echo   BISA - Bengkel Integrated Service Application
echo ============================================================
echo.
echo   Menjalankan server di http://127.0.0.1:5000
echo   Browser akan terbuka otomatis dalam beberapa detik.
echo.
echo   JANGAN tutup jendela ini selama aplikasi dipakai.
echo   Tekan CTRL+C untuk menghentikan server.
echo.
echo ============================================================
echo.

start "" cmd /c "timeout /t 4 >nul & start "" http://127.0.0.1:5000"
%PYTHON% run.py

echo.
echo Server sudah berhenti.
pause
endlocal
