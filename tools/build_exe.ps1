# 把「基地台 Google 定位」打包成單一 exe，輸出到 dist\基地台Google定位\（可整個資料夾給同事）
# 用法（在專案資料夾執行）：powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1
# 需要：python -m pip install pyinstaller openpyxl
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$name = '基地台Google定位'
$out = Join-Path $root "dist\$name"
python -m PyInstaller --onefile --console --clean --noconfirm `
  --name $name `
  --add-data "$root\data\tw-villages.js;data" `
  --paths "$root\tools" `
  --distpath $out --workpath "$root\build" --specpath "$root\build" `
  "$root\tools\locate_cell_records.py"
Copy-Item "$root\tools\exe使用說明.txt" (Join-Path $out '使用說明.txt') -Force
Write-Host "已產生：$out"
