@echo off
rem Cek koneksi ke API MAGMA memakai kunci di .env. Kunci dan token tidak ditampilkan.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto belum
".venv\Scripts\python.exe" scripts\cek_magma.py %*
echo.
pause
exit /b
:belum
echo [!] Jalankan jalankan.bat sekali dulu untuk memasang aplikasi.
pause
