@echo off
rem AI Maskot - konsol penceresi OLMADAN baslatir (gunluk kullanim icin).
rem Sorun yasarsaniz maskot_baslat.bat ile acip hata satirlarini gorebilirsiniz.
cd /d C:\maskot
start "" "venv\Scripts\pythonw.exe" ai_maskot.py
