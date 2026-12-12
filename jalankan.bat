@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title SIGAP Desa
echo ================================================
echo   SIGAP Desa - menyiapkan dan menjalankan server
echo ================================================
echo Folder: %CD%
echo.

rem --- Cari Python 3.10+: py launcher dulu, lalu python ---
set "PY="
where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY set "PY=python"
%PY% -c "import sys; print('Python', sys.version.split()[0])"
if errorlevel 1 goto tanpa_python
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"
if errorlevel 1 goto python_lama

rem --- Lingkungan Python khusus proyek ---
if exist ".venv\Scripts\python.exe" goto pasang
echo Membuat lingkungan Python, sekali saja...
%PY% -m venv .venv
if errorlevel 1 goto gagal_venv

:pasang
echo Memasang atau memeriksa dependensi. Pertama kali butuh internet, sekitar 1-3 menit...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto gagal_pip

".venv\Scripts\python.exe" scripts\siapkan_env.py
if errorlevel 1 goto gagal_env

echo.
echo SIGAP Desa berjalan di http://localhost:8000/admin/login
echo Biarkan jendela ini terbuka. Tutup jendela ini untuk menghentikan server.
echo.
start "" cmd /c "timeout /t 5 /nobreak >nul & start http://localhost:8000/admin/login"
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
echo.
echo Server berhenti. Kalau ada pesan galat di atas, salin dan kirimkan.
pause
exit /b 0

:tanpa_python
echo.
echo [!] Python belum terpasang atau belum ada di PATH.
echo     1. Unduh Python 3.12 dari https://www.python.org/downloads/
echo     2. Saat memasang, centang "Add python.exe to PATH".
echo     3. Tutup jendela ini lalu klik dua kali jalankan.bat lagi.
echo     Catatan: kalau Microsoft Store terbuka saat mengetik python, matikan
echo     "App execution aliases" untuk python di Settings - Apps - Advanced app settings.
pause
exit /b 1

:python_lama
echo.
echo [!] Versi Python terlalu lama. Butuh Python 3.10 atau lebih baru.
echo     Pasang Python 3.12 dari https://www.python.org/downloads/
pause
exit /b 1

:gagal_venv
echo.
echo [!] Gagal membuat lingkungan Python di folder .venv
echo     Coba hapus folder .venv lalu jalankan lagi.
pause
exit /b 1

:gagal_pip
echo.
echo [!] Gagal memasang dependensi. Baca baris ERROR di atas untuk penyebabnya.
echo     Biasanya karena koneksi internet terputus. Sambungkan lagi, lalu jalankan ulang.
echo     Kalau masih gagal, hapus folder .venv lalu coba sekali lagi.
pause
exit /b 1

:gagal_env
echo.
echo [!] Gagal membuat file .env. Salin pesan galat di atas dan kirimkan.
pause
exit /b 1
