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
