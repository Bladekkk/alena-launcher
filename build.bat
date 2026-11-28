@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    py -m venv .venv
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name "alena-launcher" --icon "icon.ico" --collect-all customtkinter launcher.py
echo.
echo Готово: dist\alena-launcher.exe
pause
