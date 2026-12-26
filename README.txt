SETUP (Windows 10/11)
1. Install Python 3 from python.org. Tick "Add python.exe to PATH" and install for all users.
2. Unzip so that app.py is at C:\OfficeApp\app.py
3. If your backup drive is not D:, edit BACKUP_DIR at the top of app.py.
4. Double-click start.bat. If Windows Firewall asks, allow Private networks only.
   (Your office network must be set to "Private" in Windows.)
5. On the server PC open http://localhost:8080 and create your admin account.
6. Run ipconfig to find the IPv4 address. Staff open http://THAT-ADDRESS:8080
   Reserve this address in your router.
7. Auto-start: open Command Prompt as administrator and run
   schtasks /create /tn OfficeApp /sc onlogon /tr C:\OfficeApp\start.bat
   It starts when you sign in to Windows on the server. Restart the PC, and close any start.bat window you opened by hand.

FILES
Each project gets \\Niqu-server\niqu project\Projects\project-1, project-2, ...
You can rename to "project-1 Bridge design" (keep the first part and the space).

RESTORE A BACKUP
Stop the app, copy the newest office-DATE.db to C:\OfficeApp\office.db.
