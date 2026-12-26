@echo off
cd /d "%~dp0"
net session >nul 2>&1 || (echo Right-click this file and choose "Run as administrator". & pause & exit /b)
python -m pip install pyinstaller || goto fail
python -m PyInstaller --onefile --noconsole --noconfirm --name NiquOffice run.py || goto fail
taskkill /f /im NiquOffice.exe >nul 2>&1
copy /y dist\NiquOffice.exe NiquOffice.exe || goto fail
netsh advfirewall firewall delete rule name="NiquOffice" >nul 2>&1
netsh advfirewall firewall add rule name="NiquOffice" dir=in action=allow protocol=TCP localport=8080 profile=private
schtasks /create /f /tn OfficeApp /sc onlogon /tr "\"%~dp0NiquOffice.exe\""
schtasks /run /tn OfficeApp
echo DONE. NiquOffice is running.
pause
exit /b
:fail
echo BUILD FAILED. Send a screenshot of this window.
pause
