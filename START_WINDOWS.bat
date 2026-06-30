@echo off
title MailUnsub CLEAN FINAL

echo ==========================================
echo MailUnsub CLEAN FINAL
echo ==========================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo Python n'est pas installe ou n'est pas dans le PATH.
    echo Installe Python depuis https://www.python.org/downloads/
    pause
    exit /b 1
)

if not exist .venv (
    echo Creation de l'environnement Python...
    python -m venv .venv
)

call .venv\Scripts\activate

echo Installation des dependances...
pip install -r requirements.txt

echo.
echo Lancement de l'application...
python run.py

pause
