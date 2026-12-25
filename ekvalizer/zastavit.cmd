@echo off
rem Zastavi ekvalizer a vrati displej na oblicej. Po dalsim prihlaseni nabehne zase.
echo stop > "%~dp0eq.stop"
ping -n 6 127.0.0.1 >nul
del /q "%~dp0eq.stop" 2>nul
schtasks /end /tn "Liduska ekvalizer" >nul 2>&1
echo Ekvalizer zastaven.
