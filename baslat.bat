@echo off
rem Reachsmith arayuzunu acar. Cift tiklaman yeterli. Kapatmak icin bu pencereyi kapat (ya da Ctrl+C).
cd /d "%~dp0"
if not exist "venv\Scripts\python.exe" (
  echo [HATA] venv bulunamadi. Once kurulum: python -m venv venv  ve  .\venv\Scripts\pip install -r requirements.txt
  pause
  exit /b 1
)
echo Reachsmith arayuzu aciliyor... Tarayici kendiliginden acilacak: http://127.0.0.1:5000
echo Kapatmak icin bu pencereyi kapat.
"venv\Scripts\python.exe" web.py
pause
