@echo off
pushd "%~dp0"
start "" "%~dp0.venv\Scripts\pythonw.exe" -m goldbot.launcher %*
popd
exit /b 0
