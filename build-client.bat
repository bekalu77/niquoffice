@echo off
cd /d "%~dp0"
py -3.13 -m pip install pywebview pyinstaller || goto fail
py -3.13 -m PyInstaller --onefile --noconsole --noconfirm --name "Niqu Office" desktop.py || goto fail
echo DONE. Your app is in the dist folder.
pause
exit /b
:fail
echo BUILD FAILED. Install Python 3.13, then send a screenshot if it still fails.
pause
