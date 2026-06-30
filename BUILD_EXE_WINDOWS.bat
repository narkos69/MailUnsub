@echo off
title Build MailUnsub EXE

if not exist .venv (
    python -m venv .venv
)

call .venv\Scripts\activate
pip install -r requirements.txt
pip install pyinstaller
pyinstaller --noconsole --onefile --name MailUnsubGUI run.py

echo.
echo EXE genere dans dist\MailUnsubGUI.exe
pause
