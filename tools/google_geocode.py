"""用 Google Geocoding API 把清洗後的基地台門牌轉成經緯度，產生可匯入檢視器的「基地台座標對照表」。

先用 tools/make_address_list.py 產生 <名稱>_對照.csv，再執行（在專案資料夾）：
    python tools/google_geocode.py 連線紀錄_對照.csv

API 金鑰：先在 PowerShell 設定環境變數 GOOGLE_MAPS_API_KEY；沒有設定時程式會請你輸入（輸入時不顯示）。
金鑰只用在這次執行，不會寫進任何檔案。請勿把金鑰寫進程式、網頁或 commit。

產生兩個檔（專案根目錄，*.csv 已被 .gitignore 排除）：
  <名稱>_Google結果.csv    每筆門牌的查詢結果（含比對不到、不採用的原因），可重複執行續查
  <名稱>_Google對照表.csv  採用的座標，格式同檢視器「基地台定位」的匯出檔，直接拖進檢視器即可匯入

注意（Google Maps Platform 服務條款）：
  - Geocoding API 查到的經緯度最多只能保存 30 天，之後必須刪除。對照表的「備註」欄會寫明到期日，
    請在到期前刪除或改用其他來源（TGOS、國土測繪、手動校正）的座標。
  - 每月免費額度有限，請在 Google Cloud Console 設定每日配額上限；本程式每次最多查 --max 筆（預設 400）。
"""
import argparse
import csv
import datetime
import getpass
import json
import math
import os
import pathlib
import re
import sys
import time
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from make_address_list import TOWNS  # noqa: E402  正式行政區名稱，用來核對 Google 回傳的位置

API ="https://maps.googleapis.com/maps/api/geocode/json"
KEEP_DAYS = 30
ACCEPT = {  # Google 的 location_type → 對照表備註用的說明
    "ROOFTOP": "門牌位置",
    "RANGE_INTERPOLATED": "門牌內插位置",
    "GEOMETRIC_CENTER": "建物或路段中心",
}
STOP = {"OVER_DAILY_LIMIT", "OVER_QUERY_LIMIT", "REQUEST_DENIED"}


# Google 有時回傳簡體字（芦洲区、彰化县埤头乡），比對前先轉成繁體
SIMP = str.maketrans("区县乡镇头芦号丰盐东湾", "區縣鄉鎮頭蘆號豐鹽東灣")
COUNTIES = ("臺北市 新北市 桃園市 臺中市 臺南市 高雄市 基隆市 新竹市 嘉義市 新竹縣 苗栗縣 彰化縣 南投縣 "
            "雲林縣 嘉義縣 屏東縣 宜蘭縣 花蓮縣 臺東縣 澎湖縣 金門縣 連江縣").split()
_js = (ROOT / "data" / "tw-villages.js").read_text(encoding="utf-8")
TOWN_LL = {c + t: (la, lo) for c, t, la, lo in json.loads(_js[_js.index("{"):_js.rindex("}") + 1])["towns"]}
MAX_KM = 15  # 離該鄉鎮市區中心超過這個距離就不採用（防同名行政區或路名對錯）


def norm(s):
    return s.translate(SIMP).replace("台", "臺").replace(" ", "")


def km(a, b):
    return math.hypot((a[0] - b[0]) * 111.0, (a[1] - b[1]) * 111.0 * math.cos(math.radians(a[0])))


def google_fetch(address, key):
    q = urllib.parse.urlencode({"address": address, "key": key, "language": "zh-TW", "region": "tw"})
    with urllib.request.urlopen(f"{API}?{q}", timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def judge_fields(address, fa, lt, partial, lat, lon):
    """依 Google 回傳的地址、精度與座標判斷是否採用，回傳 (結果, 說明)。結果檔重新判讀時也用這個。"""
    f = norm(fa)
    cty = address[:3]
    town = max((t for t in TOWNS.get(cty, ()) if address[3:].startswith(t)), key=len, default="")
    if lt not in ACCEPT:
        return "不採用", f"只到 {lt} 精度（太粗略）"
    num = re.search(r"(\d+(?:[-之]\d+)?)號$", address)
    if lt == "GEOMETRIC_CENTER" and num and num.group(1).replace("-", "之") + "號" not in f.replace("-", "之"):
        return "不採用", "只定位到地名或路段，沒有門牌號"
    # 縣市：Google 有時省略縣市（只寫「北區」「臺灣省永康區」），省略時不算不符
    if (cty not in f and any(c in f for c in COUNTIES)) or (town and town not in f):
        return "不採用", "Google 回傳的縣市或鄉鎮市區與地址不同"
    c = TOWN_LL.get(cty + town)
    if c and km((float(lat), float(lon)), c) > MAX_KM:
        return "不採用", f"位置離{cty + town}中心超過 {MAX_KM} 公里"
    return "採用", ACCEPT[lt] + ("，部分比對" if partial else "")


def judge(address, resp):
    """依 Google 回應判斷是否採用，回傳 (結果, 說明, lat, lon, Google 地址, location_type, 部分比對)。"""
    st = resp.get("status")
    if st != "OK" or not resp.get("results"):
        return "比對不到", st or "無回應", "", "", "", "", ""
    r = resp["results"][0]
    loc, lt = r["geometry"]["location"], r["geometry"].get("location_type", "")
    fa, partial = r.get("formatted_address", ""), bool(r.get("partial_match"))
    res, why = judge_fields(address, fa, lt, partial, loc["lat"], loc["lng"])
    return res, why, loc["lat"], loc["lng"], fa, lt, "是" if partial else ""


def main(argv=None, fetch=google_fetch, today=None):
    ap = argparse.ArgumentParser(description="用 Google Geocoding API 定位基地台門牌")
    ap.add_argument("mapping", help="make_address_list.py 產生的 <名稱>_對照.csv")
    ap.add_argument("--max", type=int, default=400, help="這次最多送出幾筆查詢（預設 400）")
    a = ap.parse_args(argv)
    today = today or datetime.date.today()
    mapf = pathlib.Path(a.mapping)
    stem = mapf.stem[:-3] if mapf.stem.endswith("_對照") else mapf.stem
    res_f, imp_f = mapf.with_name(f"{stem}_Google結果.csv"), mapf.with_name(f"{stem}_Google對照表.csv")

    with open(mapf, encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r.get("id")]
    if not rows:
        sys.exit("對照檔沒有可查詢的門牌（請先執行 tools/make_address_list.py）")
    addrs = list(dict.fromkeys(r["清洗後地址"] for r in rows))

    done = {}  # 上次的結果：30 天內查過的不重查
    if res_f.exists():
        with open(res_f, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                d = datetime.date.fromisoformat(r["查詢日"])
                if (today - d).days < KEEP_DAYS and r["結果"] != "錯誤":
                    if r.get("精度") and r.get("緯度"):  # 用目前的規則重新判讀，不必再查 Google
                        partial = r.get("部分比對") == "是" or "部分比對" in r.get("說明", "")
                        r["部分比對"] = "是" if partial else ""
                        r["結果"], r["說明"] = judge_fields(r["清洗後地址"], r["Google地址"], r["精度"],
                                                        partial, r["緯度"], r["經度"])
                    done[r["清洗後地址"]] = r
    todo = [x for x in addrs if x not in done]
    print(f"門牌 {len(addrs)} 筆：30 天內已查過 {len(addrs) - len(todo)} 筆，這次要查 {min(len(todo), a.max)} 筆")

    if todo and a.max > 0:
        key = os.environ.get("GOOGLE_MAPS_API_KEY") or getpass.getpass("請輸入 Google Maps API 金鑰（輸入時不顯示）：")
        if not key.strip():
            sys.exit("沒有金鑰，已停止")
        for i, addr in enumerate(todo[:a.max], 1):
            try:
                resp = fetch(addr, key.strip())
            except Exception as e:  # 網路錯誤：記下來，下次再查
                resp = {"status": "錯誤", "error_message": type(e).__name__}
            if resp.get("status") in STOP:
                print(f"\nGoogle 拒絕查詢（{resp['status']}）：{resp.get('error_message', '')}")
                print("請檢查金鑰是否啟用 Geocoding API、帳單帳戶與每日配額。已查到的結果會先存檔。")
                break
            st, why, lat, lon, fa, lt, partial = judge(addr, resp)
            if resp.get("status") == "錯誤":
                st, why = "錯誤", resp["error_message"]
            done[addr] = {"清洗後地址": addr, "結果": st, "說明": why, "緯度": lat, "經度": lon,
                          "Google地址": fa, "精度": lt, "部分比對": partial, "查詢日": today.isoformat()}
            print(f"\r已查 {i}/{min(len(todo), a.max)}", end="", flush=True)
            time.sleep(0.05)
        print()

    with open(res_f, "w", encoding="utf-8-sig", newline="") as f:
        cols = ["清洗後地址", "結果", "說明", "緯度", "經度", "Google地址", "精度", "部分比對", "查詢日"]
        w = csv.DictWriter(f, cols, lineterminator="\r\n", extrasaction="ignore")
        w.writeheader()
        for x in addrs:
            if x in done:
                w.writerow(done[x])

    n_imp = 0
    with open(imp_f, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, lineterminator="\r\n")
        w.writerow(["基地台地址", "緯度", "經度", "備註", "更新日期"])
        for r in rows:  # 同一個門牌可能對應多個原始基地台地址
            d = done.get(r["清洗後地址"])
            if not d or d["結果"] != "採用":
                continue
            q = datetime.date.fromisoformat(d["查詢日"])
            note = f"Google {d['說明']}；查詢日 {q}；依 Google 條款須於 {q + datetime.timedelta(days=KEEP_DAYS)} 前刪除"
            w.writerow([r["原始基地台地址"], f"{float(d['緯度']):.6f}", f"{float(d['經度']):.6f}", note, q.isoformat()])
            n_imp += 1

    from collections import Counter
    c = Counter(done[x]["結果"] for x in addrs if x in done)
    print("結果：" + "、".join(f"{k} {v} 筆" for k, v in c.items()) + f"（尚未查詢 {len(addrs) - sum(c.values())} 筆）")
    print(f"已產生 {res_f.name}（逐筆結果）、{imp_f.name}（{n_imp} 個基地台，可拖進檢視器匯入）")


if __name__ == "__main__":
    main()
