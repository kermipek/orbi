@echo off
rem AI Maskot - sesli konusma icin gerekli paketleri kurar (mikrofon + cevrimdisi ses tanima).
cd /d C:\maskot
if not exist "venv\Scripts\python.exe" (
    echo [HATA] C:\maskot\venv bulunamadi.
    pause
    exit /b 1
)
echo Kuruluyor: sounddevice ve faster-whisper (yaklasik 200-300 MB indirir, birkac dakika surebilir)...
"venv\Scripts\python.exe" -m pip install sounddevice faster-whisper
if errorlevel 1 (
    echo.
    echo [HATA] Kurulum basarisiz oldu. Yukaridaki satirlari kopyalayin.
    echo Ipucu: Ayarlar ^> Ses bolumunden Gemini'yi secerek faster-whisper olmadan da kullanabilirsiniz.
) else (
    echo.
    echo Tamam. Maskotu yeniden baslatin ve mikrofon dugmesine tiklayin.
    echo Ilk kullanimda Whisper modeli (yaklasik 465 MB) bir kez indirilir.
)
pause
