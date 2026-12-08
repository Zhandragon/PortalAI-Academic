@echo off
setlocal
rem OpenWebUI is a separate optional utility beside the PortalAI Launchers folder.
set "OW=%~dp0..\OpenWebUI"
set "ENTRY=%OW%\Start_OpenWebUI_QuickShare_TEST_ONLY.bat"
if not exist "%OW%\open_webui_portable.py" goto missing
if not exist "%OW%\portal_manager.py" goto missing
if not exist "%OW%\python\cpython-3.11.16-windows-x86_64-none\python.exe" goto missing
if not exist "%ENTRY%" goto missing
call "%ENTRY%"
exit /b %errorlevel%
:missing
echo OpenWebUI is an optional legacy utility. PortalAI Native Chat does not require it.
echo Restore the portable OpenWebUI utility package into:
echo "%OW%"
echo Then run its "Check Legacy Runtime.cmd" before using this shortcut.
pause
exit /b 1
