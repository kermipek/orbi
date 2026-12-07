@echo off
rem AI Maskot baslatici - cift tiklayin. Konsol penceresi acik kalir, hata/log satirlari burada gorunur.
cd /d C:\maskot
if not exist "venv\Scripts\python.exe" (
    echo [HATA] C:\maskot\venv bulunamadi. Once sanal ortami kurun:
    echo     cd C:\maskot
    echo     python -m venv venv
    echo     venv\Scripts\python.exe -m pip install -r requirements.txt
    pause
    exit /b 1
)
"venv\Scripts\python.exe" ai_maskot.py
if errorlevel 1 (
    echo.
    echo [HATA] Maskot beklenmedik sekilde kapandi. Yukaridaki satirlari kopyalayin.
    pause
)
