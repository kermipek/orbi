@echo off
rem AI Maskot - kurulum denetimi: eksik paket, API anahtari, mikrofon, ses ve baglanti sorunlarini tek raporda gosterir.
rem --canli: ana ve yedek Gemini modellerine kucuk bir deneme istegi atar (cok az token harcar) ve hangisinin yanit verdigini olcer.
cd /d C:\maskot
set PY=venv\Scripts\python.exe
if not exist "%PY%" (
    echo [UYARI] C:\maskot\venv bulunamadi, sistemdeki Python ile denetleniyor...
    set PY=python
)
"%PY%" ai_maskot.py --kontrol --canli
echo.
echo Bu raporu kopyalayip gonderebilirsiniz. Ayrica su dosyaya da kaydedildi: %USERPROFILE%\.ai_maskot\kontrol.txt
pause
