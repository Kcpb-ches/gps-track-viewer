"""把連線紀錄裡的基地台地址整理成「送門牌比對」用的清單。

讀取只有基地台地址的連線紀錄（xlsx 或 csv），把地址清洗成標準門牌
（縣市＋鄉鎮市區＋路街段巷弄＋號；沒有路街的鄉下門牌保留村里），產生兩個檔：
  <名稱>_上傳.csv   TGOS 批次比對格式：id,Address,Response_Address,Response_X,Response_Y
  <名稱>_對照.csv   每個 id 對應的原始基地台地址（匯入比對結果、Google 查詢都靠它）

使用方式（在專案資料夾執行）：
    python tools/make_address_list.py 連線紀錄.xlsx
輸出檔放在專案根目錄（*.csv 已被 .gitignore 排除）。案件資料不可放進子資料夾或 commit。

清洗規則：保留到「號」為止（樓層、樓頂、括號附註都刪除）；路街前的村里、鄰刪除；
多個門牌只取第一個；地號與沒有門牌號的地址不列入上傳，記在對照檔最後面。
"""
import collections
import csv
import io
import json
import pathlib
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent.parent
# 打包成 exe 時，村里資料放在 PyInstaller 的暫存資料夾
DATA = pathlib.Path(getattr(sys, "_MEIPASS", ROOT)) / "data"
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
ADDR_HEADER = re.compile(r"ADDRESS|地址|位址|位置|台址|站址", re.I)
PREFER = re.compile(r"END|結束|最終|最後", re.I)  # 基地台位置是結束連線時的地點
ADDR_HINT = "找不到基地台地址欄位：欄名需含「地址」「位址」「位置」或 ADDRESS，而且欄位內容要是「縣市＋鄉鎮市區…」開頭的地址"


def _col_index(letters):
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def read_xlsx(path):
    """回傳各工作表的列（list of list），依活頁簿中的順序。"""
    z = zipfile.ZipFile(path)
    ss = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(NS + "si"):
            ss.append("".join(t.text or "" for t in si.iter(NS + "t")))
    names = sorted((n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n)),
                   key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)))
    sheets = []
    for n in names:
        rows = []
        for r in ET.fromstring(z.read(n)).iter(NS + "row"):
            row = []
            for c in r.iter(NS + "c"):
                i = _col_index(re.match(r"[A-Z]+", c.get("r")).group())
                v = c.find(NS + "v")
                if c.get("t") == "s" and v is not None:
                    val = ss[int(v.text)]
                elif c.get("t") == "inlineStr":
                    val = "".join(t.text or "" for t in c.iter(NS + "t"))
                else:
                    val = v.text if v is not None else ""
                row += [""] * (i + 1 - len(row))
                row[i] = val
            rows.append(row)
        sheets.append(rows)
    return sheets


def read_csv(path):
    raw = pathlib.Path(path).read_bytes()
    for enc in ("utf-8-sig", "cp950"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    return list(csv.reader(io.StringIO(text)))


def looks_like_address(v):
    s = str(v).translate(FW).replace("台", "臺").replace(" ", "").replace("　", "")
    return bool(re.match(rf"(?:{COUNTY}|臺北縣|桃園縣|臺中縣|臺南縣|高雄縣)", s))


def pick_address_column(rows):
    """找出基地台地址欄：欄名像地址，而且下面的資料過半是「縣市＋…」開頭的地址。
    同一表頭列有多欄符合時，優先「最終／結束／END」的欄位。回傳 (表頭列索引, 欄索引) 或 (None, None)。"""
    for i, row in enumerate(rows[:30]):
        best = None
        for j, name in enumerate(row):
            n = str(name or "").strip()
            if not n or len(n) > 30 or not ADDR_HEADER.search(n):  # 太長的是標題列，不是欄名
                continue
            vals = [str(r[j]).strip() for r in rows[i + 1:i + 301] if j < len(r) and str(r[j] or "").strip()]
            if not vals or sum(map(looks_like_address, vals)) / len(vals) < 0.5:
                continue
            score = (bool(PREFER.search(n)), len(vals))
            if best is None or score > best[0]:
                best = (score, j)
        if best:
            return i, best[1]
    return None, None


def address_counts(path):
    sheets = read_xlsx(path) if str(path).lower().endswith((".xlsx", ".xlsm")) else [read_csv(path)]
    for rows in sheets:
        h, col = pick_address_column(rows)
        if h is not None:
            return collections.Counter(str(r[col]).strip() for r in rows[h + 1:] if col < len(r) and str(r[col] or "").strip())
    sys.exit(ADDR_HINT)


# 正式行政區與村里名稱（data/tw-villages.js）
_js = (DATA / "tw-villages.js").read_text(encoding="utf-8")
_tv = json.loads(_js[_js.index("{"):_js.rindex("}") + 1])
TOWNS, VILL = collections.defaultdict(set), collections.defaultdict(set)
for _c, _t, *_ in _tv["towns"]:
    TOWNS[_c].add(_t)
for _c, _t, _v, *_ in _tv["villages"]:
    VILL[_c + _t].add(_v)
    VILL[_c + _t].add(_v[:-1] + ("里" if _v.endswith("村") else "村"))  # 改制前後村／里互換

FW = {ord(c): ord(c) - 0xFEE0 for c in "０１２３４５６７８９（）－，"}
COUNTY = r"(?:臺北市|新北市|桃園市|臺中市|臺南市|高雄市|基隆市|新竹市|嘉義市|新竹縣|苗栗縣|彰化縣|南投縣|雲林縣|嘉義縣|屏東縣|宜蘭縣|花蓮縣|臺東縣|澎湖縣|金門縣|連江縣)"
ROAD = r"[^\W\d]{1,8}?(?:路|街|大道)(?:[一二三四五六七八九十]段)?"


def clean(raw):
    """回傳清洗後的門牌地址；地號或沒有門牌號的回傳 None。"""
    if "地號" in raw:
        return None
    s = raw.translate(FW).replace("台", "臺").replace(" ", "").replace("　", "")
    s = re.sub(r"[(（](?:[2-5]G|LTE)[)）]$", "", s)
    s = re.sub(r"[(（][^()（）]*[)）]", "", s)          # 括號附註
    s = re.sub(r"[~～-][^\d號]*$", "", s)                # ~附註
    m = list(re.finditer(COUNTY, s))
    if len(m) > 1:                                       # 縣市區重複寫兩次，取後面那次
        s = s[m[-1].start():]
    m = re.match(rf"({COUNTY})(.*)$", s)
    if not m:
        return None
    cty, rest = m.groups()
    # 用正式行政區名稱比對（「平鎮區」「新市區」名稱本身含鎮、市，不能用規則切）
    town = max((t for t in TOWNS.get(cty, ()) if rest.startswith(t)), key=len, default=None)
    if not town:
        return None
    rest = re.sub(r"\d+鄰", "", rest[len(town):])
    vills = sorted(VILL.get(cty + town, ()), key=len, reverse=True)
    vill = ""
    while True:                                          # 村里名可能重複寫兩次
        v = next((v for v in vills if rest.startswith(v)), None)
        if not v:
            break
        vill, rest = v, rest[len(v):]
    if not vill:                                         # 舊村里名（不在正式名單）：路街前的「○○里／○○村」
        m3 = re.match(rf"\S{{1,4}}?[村里](?={ROAD})", rest)
        if m3:
            vill, rest = m3.group(), rest[m3.end():]
    if not re.match(ROAD, rest):                         # 沒有路街：鄉下門牌要保留村里
        rest = vill + rest
    rest = re.sub(r"(\d+)號之(\d+)", r"\1之\2號", rest)   # 6號之8 → 6之8號
    rest = re.sub(r"^([^\d]*\d+(?:[-之]\d+)?)$", r"\1號", rest)  # 漏寫「號」
    # 多個門牌（189,189-1~5號、20-1,20-3號）只取第一個
    m2 = re.match(r"(.*?\d+(?:[-之]\d+)?)(?:[~～]\d+)?(?:[,，、.及]\d+(?:[-之]\d+)?(?:[~～]\d+)?)*號", rest)
    if not m2:
        return None
    c = cty + town + m2.group(1) + "號"
    return None if re.search(r"[,，\"]", c) else c       # TGOS 不認得 CSV 引號


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    src = pathlib.Path(sys.argv[1])
    cnt = address_counts(src)
    groups, skipped = collections.OrderedDict(), []
    for raw, n in sorted(cnt.items(), key=lambda kv: -kv[1]):
        c = clean(raw)
        if c:
            groups.setdefault(c, []).append(raw)
        else:
            skipped.append((raw, "地號" if "地號" in raw else "沒有門牌號"))

    out = ROOT / f"{src.stem}_上傳.csv"
    mapf = ROOT / f"{src.stem}_對照.csv"
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, lineterminator="\r\n")
        w.writerow(["id", "Address", "Response_Address", "Response_X", "Response_Y"])
        for i, c in enumerate(groups, 1):
            w.writerow([i, c, "", "", ""])
    with open(mapf, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, lineterminator="\r\n")
        w.writerow(["id", "清洗後地址", "原始基地台地址", "連線紀錄筆數"])
        for i, (c, raws) in enumerate(groups.items(), 1):
            for r in raws:
                w.writerow([i, c, r, cnt[r]])
        for r, why in skipped:
            w.writerow(["", why, r, cnt[r]])
    print(f"原始地址 {len(cnt)} 個 → 門牌 {len(groups)} 筆；未列入 {len(skipped)} 個"
          f"（{', '.join(f'{k} {v}' for k, v in collections.Counter(w for _, w in skipped).items())}）")
    print(f"已產生 {out.name}、{mapf.name}")


if __name__ == "__main__":
    main()
