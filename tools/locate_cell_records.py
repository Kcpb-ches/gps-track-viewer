"""把只有基地台地址的連線紀錄，用 Google Geocoding API 定位後另存新檔（原檔不動）。

用法：把連線紀錄檔（xlsx 或 csv）拖到「基地台Google定位.bat」上；或在命令列執行
    python tools/locate_cell_records.py 連線紀錄.xlsx [其他檔案…]

流程：列出所有欄位讓使用者選地址欄（* 為程式建議，按 Enter 採用）→ 確認查詢筆數
→ 清洗地址（保留到「號」）→ 查本機快取（30 天內查過的不重查）→ 其餘送 Google → 判讀是否採用
→ 另存成「原檔名_Google定位_YYYYMMDD到期.xlsx」，在最後面加上四欄：
    緯度、經度     Google 定位採用的座標；定位不到的留空（檢視器會改用地址換算村里中心）
    定位方式       例如「Google 門牌位置（2027-01-09 到期）」或沒有採用的原因
    比對用門牌     清洗後送去比對的門牌

API 金鑰放在 %USERPROFILE%\\.gps-viewer\\google_key.txt（只有一行金鑰），不要放在專案資料夾。
查詢快取放在同一個資料夾的 google_cache.csv，超過 30 天的自動刪除。

Google 條款：查到的座標最多保存 30 天。輸出檔名與「定位方式」欄都寫有到期日，到期後請刪除輸出檔
（原始連線紀錄照常保存），需要時再拖一次重新產生。
"""
import csv
import datetime
import io
import os
import pathlib
import re
import sys
import time
import zipfile
from xml.sax.saxutils import escape

TOOLS = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
from make_address_list import clean, pick_address_column, looks_like_address  # noqa: E402
from google_geocode import google_fetch, judge, judge_fields, STOP, KEEP_DAYS  # noqa: E402

CONF = pathlib.Path(os.environ.get("USERPROFILE") or pathlib.Path.home()) / ".gps-viewer"
KEY_FILE = CONF / "google_key.txt"
CACHE = CONF / "google_cache.csv"
CACHE_COLS = ["清洗後地址", "結果", "說明", "緯度", "經度", "Google地址", "精度", "部分比對", "查詢日"]
NEW_COLS = ["緯度", "經度", "定位方式", "比對用門牌"]
MAX_QUERY = 400  # 每次執行最多送出的查詢數（另請在 Google Cloud Console 設定每日配額）


KEY_TEMPLATE = ("# 請在下一行貼上您自己申請的 Google Maps API 金鑰（只貼金鑰本身），存檔後關閉記事本，\n"
                "# 再把連線紀錄檔拖到程式上一次。以 # 開頭的說明行會被忽略。\n"
                "# 這個檔案只存在您的電腦，請勿把金鑰傳給別人或寫進其他檔案。\n")


def load_key():
    if KEY_FILE.exists():
        for line in KEY_FILE.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                return line
    k = os.environ.get("GOOGLE_MAPS_API_KEY", "").strip()
    if k:
        return k
    CONF.mkdir(parents=True, exist_ok=True)
    if not KEY_FILE.exists():
        KEY_FILE.write_text(KEY_TEMPLATE, encoding="utf-8")
    print(f"\n還沒有設定 Google API 金鑰。\n已建立金鑰檔：{KEY_FILE}\n"
          "請在開啟的記事本中貼上金鑰、存檔，然後再拖一次檔案。")
    try:
        os.startfile(str(KEY_FILE))  # 用預設程式（記事本）開啟
    except Exception:
        pass
    raise SystemExit(1)


def load_cache(today):
    cache = {}
    if CACHE.exists():
        with open(CACHE, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                try:
                    d = datetime.date.fromisoformat(r["查詢日"])
                except ValueError:
                    continue
                if (today - d).days >= KEEP_DAYS or r["結果"] == "錯誤":
                    continue  # 超過 30 天依條款刪除；錯誤的下次重查
                if r.get("精度") and r.get("緯度"):  # 用目前的規則重新判讀
                    r["結果"], r["說明"] = judge_fields(r["清洗後地址"], r["Google地址"], r["精度"],
                                                    r.get("部分比對") == "是", r["緯度"], r["經度"])
                cache[r["清洗後地址"]] = r
    return cache


def save_cache(cache):
    CONF.mkdir(parents=True, exist_ok=True)
    with open(CACHE, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, CACHE_COLS, lineterminator="\r\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(cache.values())


def query(addrs, cache, today):
    todo = [a for a in dict.fromkeys(addrs) if a not in cache]
    if not todo:
        return
    key = load_key()
    for i, addr in enumerate(todo[:MAX_QUERY], 1):
        try:
            resp = google_fetch(addr, key)
        except Exception as e:
            resp = {"status": "錯誤", "error_message": type(e).__name__}
        if resp.get("status") in STOP:
            print(f"\nGoogle 拒絕查詢（{resp['status']}）：{resp.get('error_message', '')}")
            print("可能是每日配額用完，或金鑰沒有啟用 Geocoding API。已查到的結果會照常使用。")
            break
        st, why, lat, lon, fa, lt, partial = judge(addr, resp)
        if resp.get("status") == "錯誤":
            st, why = "錯誤", resp["error_message"]
        cache[addr] = {"清洗後地址": addr, "結果": st, "說明": why, "緯度": lat, "經度": lon,
                       "Google地址": fa, "精度": lt, "部分比對": partial, "查詢日": today.isoformat()}
        print(f"\r查詢 Google：{i}/{min(len(todo), MAX_QUERY)}", end="", flush=True)
        time.sleep(0.05)
    print()
    save_cache(cache)


def locate(raw, cache):
    """回傳 (緯度, 經度, 定位方式, 比對用門牌, 到期日或 None)。"""
    if not raw:
        return "", "", "", "", None
    c = clean(raw)
    if not c:
        why = "地號" if "地號" in raw else "沒有門牌號"
        return "", "", f"{why}，未送 Google（檢視器改用地址換算約略位置）", "", None
    r = cache.get(c)
    if not r:
        return "", "", "尚未查詢 Google（下次再執行）", c, None
    if r["結果"] != "採用":
        return "", "", f"Google {r['結果']}：{r['說明']}（檢視器改用地址換算約略位置）", c, None
    exp = datetime.date.fromisoformat(r["查詢日"]) + datetime.timedelta(days=KEEP_DAYS)
    return round(float(r["緯度"]), 6), round(float(r["經度"]), 6), f"Google {r['說明']}（{exp} 到期）", c, exp


class Skip(Exception):
    """略過目前這個檔案（使用者取消或沒有輸入）。"""


def ask(prompt):
    try:
        return input(prompt).strip()
    except EOFError:
        raise Skip("沒有輸入，略過這個檔案")


def text(v):
    return "" if v is None else str(v).strip()


def guess_header(rows):
    """找不到地址欄時用來列欄位：前 30 列中非空白短儲存格最多的那一列當表頭。"""
    best, h = 0, None
    for i, row in enumerate(rows[:30]):
        n = sum(1 for v in row if text(v) and len(text(v)) <= 30)
        if n > best:
            best, h = n, i
    return h


def shorten(s, width):
    out, w = "", 0
    for ch in s:
        cw = 2 if ord(ch) > 0x2E80 else 1  # 中文字在命令列佔兩格
        if w + cw > width:
            return out + "…"
        out, w = out + ch, w + cw
    return out + " " * (width - w)


def choose_column(sheets):
    """sheets：[(工作表名稱, 前幾百列的值)]。列出所有欄位讓使用者選地址欄，
    回傳 (工作表索引, 表頭列索引, 欄索引, 欄名)。"""
    options, suggest = [], None
    for si, (name, rows) in enumerate(sheets):
        h, col = pick_address_column(rows)
        if h is None:
            h = guess_header(rows)
        if h is None:
            continue
        head = rows[h]
        if {"定位方式", "比對用門牌"} <= {text(v) for v in head}:
            raise Skip("這個檔案已經是定位過的輸出檔，請改拖原始的連線紀錄檔。")
        body = rows[h + 1:h + 301]
        width = max([len(head)] + [len(r) for r in body])
        for j in range(width):
            vals = [text(r[j]) for r in body if j < len(r) and text(r[j])]
            label = text(head[j]) if j < len(head) else ""
            if not label and not vals:
                continue
            addr = bool(vals) and sum(map(looks_like_address, vals)) / len(vals) >= 0.5
            options.append((si, h, j, label or f"第 {j + 1} 欄（沒有欄名）", vals, addr))
            if col == j and suggest is None:
                suggest = len(options)
    if not options:
        raise Skip("檔案裡沒有任何欄位，略過")
    if suggest is None:  # 欄名都不像地址時，改建議第一個內容像地址的欄位
        suggest = next((n for n, o in enumerate(options, 1) if o[5]), None)
    for n, (si, h, j, label, vals, addr) in enumerate(options, 1):
        if n == 1 or si != options[n - 2][0]:
            print(f"工作表「{sheets[si][0]}」" if sheets[si][0] else "欄位：")
        samples = "、".join(list(dict.fromkeys(vals))[:2]) if vals else "（空白）"
        mark = "*" if suggest == n else " "
        tag = "【像地址】" if addr else ""
        print(f"  {mark}{n:>3}. {shorten(label, 24)} {tag}例：{shorten(samples, 40).rstrip()}")
    hint = f"直接按 Enter 採用 * 建議的 {suggest}；" if suggest else "程式找不到像基地台地址的欄位，請自己選；"
    while True:
        s = ask(f"\n請輸入地址欄的編號（{hint}輸入 0 略過這個檔案）：")
        if not s and suggest:
            n = suggest
        elif s.isdigit() and 0 <= int(s) <= len(options):
            n = int(s)
        else:
            print(f"請輸入 0～{len(options)} 的數字。")
            continue
        if n == 0:
            raise Skip("已略過這個檔案")
        si, h, j, label, vals, addr = options[n - 1]
        if not addr:
            sample = vals[0] if vals else "（空白）"
            print(f"「{label}」的內容大多不像「縣市＋鄉鎮市區…」開頭的地址（例：{sample}）。")
            if ask("確定要用這一欄嗎？(y/N) ").lower() != "y":
                continue
        print(f"使用地址欄：{label}")
        return si, h, j, label


def col_letter(n):  # 1 → A
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def process_xlsx(src, today, cache_ready):
    """只在工作表 XML 的每一列後面附加新儲存格，其餘內容（含原始數值的寫法）一個位元組都不改。
    回傳 (輸出用的檔案內容 dict, 原始地址清單, 到期日清單)。"""
    import openpyxl
    wb = openpyxl.load_workbook(src, read_only=True)
    sheets = [(ws.title, [list(r) for r in ws.iter_rows(min_row=1, max_row=330, values_only=True)])
              for ws in wb.worksheets]
    try:
        idx, h, col, label = choose_column(sheets)
    except BaseException:
        wb.close()
        raise
    ws = wb.worksheets[idx]
    values = {i + 1: list(r) for i, r in enumerate(ws.iter_rows(values_only=True))}
    ncol = max((len(r) for r in values.values()), default=0)
    wb.close()

    z = zipfile.ZipFile(src)
    files = {n: z.read(n) for n in z.namelist()}
    # 找出第 idx 個工作表對應的 XML 檔
    wbx = files["xl/workbook.xml"].decode("utf-8")
    rid = re.findall(r'<sheet\b[^>]*?r:id="([^"]+)"', wbx)[idx]
    rels = files["xl/_rels/workbook.xml.rels"].decode("utf-8")
    target = re.search(rf'<Relationship\b[^>]*Id="{rid}"[^>]*Target="([^"]+)"', rels) or \
        re.search(rf'<Relationship\b[^>]*Target="([^"]+)"[^>]*Id="{rid}"', rels)
    path = target.group(1).lstrip("/")
    path = path if path.startswith("xl/") else "xl/" + path
    xml = files[path].decode("utf-8")

    raws = [str((values.get(r) or [])[col] or "").strip() if len(values.get(r) or []) > col else ""
            for r in range(h + 2, max(values) + 1)]
    cache = cache_ready(raws, label)
    letters = [col_letter(ncol + k + 1) for k in range(len(NEW_COLS))]
    add, exps = {h + 1: list(NEW_COLS)}, []
    for r, raw in zip(range(h + 2, max(values) + 1), raws):
        lat, lon, how, c, exp = locate(raw, cache)
        if exp:
            exps.append(exp)
        add[r] = [lat, lon, how, c]

    def cells(r):
        out = []
        for L, v in zip(letters, add.get(r, ())):
            if v == "" or v is None:
                continue
            if isinstance(v, (int, float)):
                out.append(f'<c r="{L}{r}" t="n"><v>{v!r}</v></c>')
            else:
                out.append(f'<c r="{L}{r}" t="inlineStr"><is><t>{escape(str(v))}</t></is></c>')
        return "".join(out)

    def fix_row(m):
        attrs, body, r = m.group(1), m.group(2), int(re.search(r'\br="(\d+)"', m.group(1)).group(1))
        extra = cells(r)
        if not extra:
            return m.group(0)
        attrs = re.sub(r'spans="(\d+):(\d+)"', lambda s: f'spans="{s.group(1)}:{max(int(s.group(2)), ncol + len(NEW_COLS))}"', attrs)
        return f"<row{attrs}>{body or ''}{extra}</row>"

    xml = re.sub(r"<row\b([^>]*?)(?:/>|>(.*?)</row>)", fix_row, xml, flags=re.S)
    xml = re.sub(r'(<dimension ref="[A-Z]+\d+:)[A-Z]+(\d+)"', lambda m: f'{m.group(1)}{letters[-1]}{m.group(2)}"', xml)
    files[path] = xml.encode("utf-8")
    return (z, files), raws, exps


def process_csv(src, today, cache_ready):
    raw_bytes = src.read_bytes()
    for enc in ("utf-8-sig", "cp950"):
        try:
            content = raw_bytes.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    rows = list(csv.reader(io.StringIO(content)))
    _, h, col, label = choose_column([("", rows[:330])])
    raws = [(r[col].strip() if len(r) > col else "") for r in rows[h + 1:]]
    cache = cache_ready(raws, label)
    width = max(len(r) for r in rows)
    rows[h] = rows[h] + [""] * (width - len(rows[h])) + NEW_COLS
    exps = []
    for i, raw in enumerate(raws, h + 1):
        lat, lon, how, c, exp = locate(raw, cache)
        if exp:
            exps.append(exp)
        rows[i] = rows[i] + [""] * (width - len(rows[i])) + [lat, lon, how, c]
    return rows, raws, exps


def main():
    files = [pathlib.Path(a) for a in sys.argv[1:]]
    if not files:
        print(USAGE if FROZEN else __doc__)
        return
    today = datetime.date.today()
    cache = load_cache(today)
    for src in files:
        print(f"\n=== {src.name}")
        if not src.exists():
            print("找不到檔案，略過"); continue
        ext = src.suffix.lower()
        if ext not in (".xlsx", ".xlsm", ".csv"):
            print("只支援 .xlsx 與 .csv（舊版 .xls 請先用 Excel 另存為 .xlsx）"); continue

        def cache_ready(raws, label):
            distinct = {r for r in raws if r}
            addrs = {c for c in map(clean, distinct) if c}
            todo = [a for a in addrs if a not in cache]
            print(f"「{label}」欄：不同地址 {len(distinct)} 個，其中 {len(addrs)} 個有門牌可比對"
                  f"（快取已有 {len(addrs) - len(todo)} 個）。")
            if todo:
                more = (f"（超過每次上限，這次先查 {MAX_QUERY} 個，其餘下次再拖一次檔案）"
                        if len(todo) > MAX_QUERY else "")
                if ask(f"需要向 Google 查詢 {len(todo)} 個{more}，繼續嗎？(Y/n) ").lower() not in ("", "y"):
                    raise Skip("已取消：沒有查詢 Google，也沒有產生輸出檔")
                query(sorted(addrs), cache, today)
            return cache

        try:
            if ext == ".csv":
                out_data, raws, exps = process_csv(src, today, cache_ready)
            else:
                out_data, raws, exps = process_xlsx(src, today, cache_ready)
        except Skip as e:
            print(e)
            continue
        if not exps:
            print("沒有任何基地台用 Google 定位成功，未產生輸出檔"); continue
        exp = min(exps)
        out = src.with_name(f"{src.stem}_Google定位_{exp:%Y%m%d}到期{ext}")
        if ext == ".csv":
            with open(out, "w", encoding="utf-8-sig", newline="") as f:
                csv.writer(f, lineterminator="\r\n").writerows(out_data)
        else:
            z, data = out_data
            with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zo:
                for info in z.infolist():
                    zo.writestr(info, data[info.filename])
        addrs = {r for r in raws if r}
        ok = {r for r in addrs if locate(r, cache)[4]}
        n_rec = sum(1 for r in raws if r in ok)
        print(f"基地台地址 {len(addrs)} 個，Google 定位 {len(ok)} 個；連線紀錄 {len([r for r in raws if r])} 筆中 {n_rec} 筆有門牌座標")
        print(f"已另存：{out.name}（原檔未修改）")
        print(f"依 Google 條款，請在 {exp} 前刪除這個輸出檔；需要時再拖一次原檔重新產生。")


FROZEN = getattr(sys, "frozen", False)  # 以 exe 執行
USAGE = f"""基地台 Google 定位工具

使用方式：把只有基地台地址的連線紀錄檔（.xlsx 或 .csv）拖到這個程式的圖示上。
程式會列出檔案裡的欄位，選好地址欄、確認查詢筆數後，在原檔旁另存「原檔名_Google定位_YYYYMMDD到期.xlsx」，原檔不會被修改。

Google API 金鑰檔：{KEY_FILE}
（第一次使用時程式會自動建立並開啟這個檔案，貼上您自己的金鑰後存檔即可）
"""

if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):  # 命令列是 Big5 時，罕用字改印成 ? 而不是整個當掉
        try:
            stream.reconfigure(errors="replace")
        except Exception:
            pass
    try:
        main()
    except SystemExit as e:  # 讓錯誤訊息留在畫面上，不要一閃而過
        if isinstance(e.code, str):
            print(e.code)
    except Exception as e:
        print(f"\n發生錯誤：{type(e).__name__}：{e}")
    finally:
        if FROZEN:
            input("\n按 Enter 鍵關閉視窗…")
