@echo off
cd /d "%~dp0"
.venv\Scripts\python.exe -B tests\run_offline.py
if errorlevel 1 exit /b 1
.venv\Scripts\python.exe -B -m PyInstaller --noconfirm --clean --windowed --onefile --name PbModbusStudio-Monitor-dev --version-file "%~dp0version_info.txt" --distpath local\monitor-v1.2.0-dev\dist --workpath local\monitor-v1.2.0-dev\build --specpath local\monitor-v1.2.0-dev main.py
exit /b %errorlevel%
