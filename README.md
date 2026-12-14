# GPS 軌跡檢視器

把車辨、國道 ETC、手機連線紀錄（基地台）等點位紀錄匯入地圖，可以「全部顯示」或「依時間軸播放」來看移動軌跡。
這份 README 是給**維護者**看的；使用者的操作說明都在網頁裡（右上角「使用說明」）。

## 資料安全（請先讀）

- 匯入的資料只在使用者自己的瀏覽器中處理，不會上傳到任何伺服器。
- **真實案件資料絕對不可以放進這個 repo。** `.gitignore` 已排除專案根目錄的資料檔
  （`*.xlsx`、`*.csv`、`*.txt`、`*.gpx`、`*.kml`、`*.json` 等），但只限根目錄；
  請不要把資料檔放進子資料夾，commit 前用 `git status` 確認沒有資料檔。
- 說明文件的截圖只能用工具內建的範例資料（車牌 AAA-0001、BBB-0002、範例手機A 與範例門牌都是虛構的）。
- **基地台座標對照表**（使用者校正的基地台座標）只存在各自的瀏覽器，匯出的 CSV 放單位內部共用資料夾，**不可放進這個 repo**。

## 檔案結構

| 檔案 | 說明 |
| --- | --- |
| `GPS軌跡檢視器.html` | 工具本體（單一 HTML 檔，含介面、程式與網頁內說明） |
| `index.html` | 轉址到工具本體，讓網址可以只到 repository 名稱為止 |
| `data/etc-gantries.js` | 國道計費門架座標，用來補 ETC 紀錄缺少的座標（自動產生，勿手改） |
| `data/tw-villages.js` | 村里與鄉鎮市區中心點，用來把基地台地址換算成約略位置（自動產生，勿手改） |
| `docs/img/*.jpg` | 網頁內使用說明的截圖（自動產生） |
| `tools/update_etc_gantries.py` | 更新門架座標資料 |
| `tools/update_villages.py` | 更新村里中心點資料 |
| `tools/make_address_list.py` | 把連線紀錄的基地台地址清洗成標準門牌（TGOS 批次比對上傳格式＋id 對照檔） |
| `tools/google_geocode.py` | 用 Google Geocoding API 定位門牌，產生可匯入的基地台座標對照表 |
| `tools/locate_cell_records.py`、`tools/基地台Google定位.bat` | 拖放連線紀錄檔即可清洗、Google 定位，另存成加了座標欄的新檔（原檔不動） |
| `tools/build_exe.ps1`、`tools/exe使用說明.txt` | 把上面的工具打包成 exe，連同使用說明給同事 |
| `tools/make_help_screenshots.py` | 重新產生說明截圖 |
| `功能規劃.md` | 已完成與待辦的功能、日後擴充的構想 |

外部函式庫由 CDN 載入（Leaflet 1.9.4、PapaParse 5.4.1、SheetJS xlsx 0.18.5），
地圖底圖使用 OpenStreetMap，所以使用時需要連網。

## 在本機執行

`data/etc-gantries.js` 與說明截圖要用相對路徑載入，請用本機伺服器開啟，不要直接雙擊 HTML：

```powershell
python -m http.server 8765 --bind 127.0.0.1
```

再用瀏覽器開啟 <http://localhost:8765/GPS軌跡檢視器.html>。

展示模式（截圖用，會自動載入範例資料）：在網址後面加 `?demo=all`，
可用的值有 `all`、`import`、`popup`、`timeline`、`skip`、`cellmap`、`cell`、`quickstart`。

「快速入門」視窗勾選「不再顯示」後會記在瀏覽器的 localStorage
（`gpsTrackViewer.hideQuickStart`），要重新看到它請清除這個值，或在網頁中按「使用說明」。
基地台座標對照表記在 `gpsTrackViewer.cellSites`。

## 更新門架座標資料

資料來源：交通部高速公路局「國道計費門架座標及里程牌價表」
（政府資料開放平臺 <https://data.gov.tw/dataset/21165>），高公局新增或調整門架時再更新即可。

```powershell
python tools/update_etc_gantries.py
```

若線上下載失敗（例如 Python 3.13 會因高公局網站憑證缺少 Subject Key Identifier 而拒絕連線），
請用瀏覽器到上面的資料集頁面手動下載 CSV，再指定檔名執行：

```powershell
python tools/update_etc_gantries.py 下載的檔案.csv
```

執行後會改寫 `data/etc-gantries.js`，網頁頁尾與說明中的「門架資料版本」也會跟著更新。
手動下載的 CSV 用完即可刪除；暫放時請放在專案根目錄（`*.csv` 已被排除），放在子資料夾可能會被誤 commit。

## 更新村里中心點資料

資料來源：內政部國土測繪中心「村里界圖(TWD97經緯度)」（<https://data.gov.tw/dataset/7438>）。
村里有調整（合併、改名）時再更新即可。腳本會讀取 SHP 並計算每個村里與鄉鎮市區的中心點。

```powershell
python tools/update_villages.py
```

線上下載失敗時，到上面的資料集頁面手動下載 SHP 壓縮檔，再指定檔名執行：

```powershell
python tools/update_villages.py 下載的檔案.zip
```

基地台地址的換算順序：對照表座標 → 地址中的村里中心 → 鄉鎮市區中心；地址比對會忽略空白、「台／臺」，
並接受改制前的「村／里」「鄉鎮市／區」與舊縣名。全部在瀏覽器內完成，不呼叫任何外部服務。

## 用門牌比對提高基地台定位精度（維護者）

村里中心只是約略位置。維護者可以把基地台地址送門牌比對，再把座標匯入檢視器的「基地台定位」。

1. 清洗地址：保留到「號」為止，刪除樓層、附註與路街前的村里鄰；地號與沒有門牌號的地址不列入。

   ```powershell
   python tools/make_address_list.py 連線紀錄.xlsx
   ```

   產生 `連線紀錄_上傳.csv`（TGOS 批次比對格式）與 `連線紀錄_對照.csv`（id 對應原始地址）。

2. 用 Google Geocoding API 定位（需自行申請金鑰，並在 Google Cloud Console 設定每日配額上限）：

   ```powershell
   $env:GOOGLE_MAPS_API_KEY = '你的金鑰'
   python tools/google_geocode.py 連線紀錄_對照.csv
   ```

   沒設環境變數時程式會請你輸入金鑰（不顯示）。**金鑰不可寫進程式、網頁或 commit。**
   產生 `連線紀錄_Google對照表.csv`，拖進檢視器即可匯入；可重複執行，30 天內查過的不重查。

3. **Google 條款：查到的經緯度最多保存 30 天。** 對照表「備註」欄寫有到期日，
   到期前請在檢視器「基地台定位」清除，或改用 TGOS、國土測繪、手動校正的座標。

以上產生的 CSV 都含案件地址，只能放在專案根目錄（已被 `.gitignore` 排除）或單位內部共用資料夾。

### 一鍵定位：拖放連線紀錄檔

1. 建立 `%USERPROFILE%\.gps-viewer\google_key.txt`，內容只放一行 Google API 金鑰（**不要放在專案資料夾**）。
2. 把連線紀錄檔（xlsx／csv，可一次多個）拖到 `tools/基地台Google定位.bat` 上。第一次會自動安裝 `openpyxl`。
   視窗會列出所有工作表的欄位與範例值，`*` 是程式建議的地址欄（按 Enter 採用，或輸入編號改選；
   選到內容不像地址的欄位會再確認一次）；接著顯示要向 Google 查詢的筆數，確認後才送出。
3. 在原檔旁另存 `原檔名_Google定位_YYYYMMDD到期.xlsx`，最後加上「緯度、經度、定位方式、比對用門牌」四欄；
   原有內容一個位元組都不改，原檔也不動。定位不到的列座標留空，檢視器會改用地址換算村里中心（空心點）。
4. 查詢快取存在 `%USERPROFILE%\.gps-viewer\google_cache.csv`，30 天內查過的門牌不重查，超過 30 天自動刪除；
   每次最多送出 400 筆查詢，超過的下次再拖一次即可。
5. 依 Google 條款，請在檔名的到期日前刪除輸出檔，需要時再拖一次原檔重新產生。

### 打包成 exe 給同事

同事不需要安裝 Python，各自用自己申請的金鑰：

```powershell
python -m pip install pyinstaller openpyxl
powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1
```

產生 `dist\基地台Google定位\`（`基地台Google定位.exe` 與 `使用說明.txt`，說明內容來自 `tools/exe使用說明.txt`），
把整個資料夾交給同事即可。金鑰檔固定放在各人的 `%USERPROFILE%\.gps-viewer\google_key.txt`，
第一次執行時程式會自動建立並用記事本開啟；**不要把金鑰放進 exe 的資料夾**，資料夾轉給別人時才不會外流。
`dist/`、`build/` 已被 `.gitignore` 排除，exe 不進 repo。

檢視器的判斷規則：地址欄名含「基地台」「CELL」「站址」「台址」且另有「緯度」「經度」欄時，以地址為主，
有座標的列用座標（優先順序：對照表 → 檔案座標 → 村里中心 → 鄉鎮市區中心），「定位方式」欄當作位置依據。

## 重新產生說明截圖

介面有改動時執行（需要 Edge 或 Chrome，以及 Pillow：`pip install pillow`，並需連網載入底圖）：

```powershell
python tools/make_help_screenshots.py
```

腳本會啟動暫時的本機伺服器，以無頭瀏覽器開啟各個展示模式並截圖，存成 `docs/img/*.jpg`。
產生後請打開圖片確認地圖底圖有載入完整。

## 發布到 GitHub Pages

1. 建立 GitHub repository，push 前先 `git status` 確認沒有任何案件資料檔。
2. repository 的 Settings → Pages → Source 選 `Deploy from a branch`，分支選 `main`、資料夾選 `/ (root)`。
3. 網址會是 `https://<帳號>.github.io/gps-track-viewer/`，
   根目錄的 `index.html` 會自動轉到 `GPS軌跡檢視器.html`（網址參數會一併帶過去）。
4. 建議 repository 設為公開前再確認一次：commit 紀錄中也不能出現過案件資料
   （一旦 push 過，即使之後刪除，歷史紀錄裡仍查得到）。

## 授權與資料來源

- 門架座標：交通部高速公路局，依「政府資料開放授權條款第1版」使用，網頁頁尾已標示出處。
- 村里界：內政部國土測繪中心，依「政府資料開放授權條款第1版」使用，網頁頁尾已標示出處。
- 地圖底圖：© OpenStreetMap contributors。
