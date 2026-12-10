@echo off
rem Drag one or more cell-site connection record files (xlsx/csv) onto this file.
rem It writes a located copy next to each file; the original file is not modified.
rem Google API key: %USERPROFILE%\.gps-viewer\google_key.txt (one line, never put it in the project folder)
chcp 65001 >nul
python -c "import openpyxl" 2>nul || python -m pip install --user --quiet openpyxl
python -X utf8 "%~dp0locate_cell_records.py" %*
echo.
pause
