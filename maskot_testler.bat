@echo off
rem AI Maskot testlerini calistirir (gercek kullanici verilerine dokunmaz, gecici klasor kullanir).
cd /d C:\maskot
if not exist "venv\Scripts\python.exe" (
    echo [HATA] C:\maskot\venv bulunamadi.
    pause
    exit /b 1
)
"venv\Scripts\python.exe" -m unittest discover -s tests -t . -v
echo.
echo Bitti. Son satirda OK yaziyorsa tum testler gecti.
pause
