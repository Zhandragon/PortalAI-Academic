@echo off
"%~dp0..\Runtime\BootstrapPython\python.exe" "%~dp0manage_streaming_update.py" --rollback
pause
