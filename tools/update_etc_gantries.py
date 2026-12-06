"""更新 ETC 門架座標資料。

依交通部高速公路局「國道計費門架座標及里程牌價表」（政府資料開放平臺 dataset 21165），
產生 data/etc-gantries.js，供 GPS 軌跡檢視器補齊 ETC 紀錄缺少的座標。

使用方式（在專案資料夾執行）：
    python tools/update_etc_gantries.py                 # 線上下載最新資料
    python tools/update_etc_gantries.py 門架資料.csv    # 使用已手動下載的 CSV 檔

若線上下載失敗，請到 https://data.gov.tw/dataset/21165 手動下載 CSV，再用第二種方式執行。
"""
import csv
import datetime
import io
import json
import pathlib
import sys
import urllib.request

DATASET_API = "https://data.gov.tw/api/v2/rest/dataset/21165"
ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "etc-gantries.js"


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def decode(raw):
    for enc in ("utf-8-sig", "cp950"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    raise ValueError("無法判斷門架資料的文字編碼")


def dataset_meta():
    try:
        return json.loads(fetch(DATASET_API))["result"]
    except Exception as e:  # 取不到描述資料時，仍可用本機 CSV 產生
        print(f"（無法取得資料集描述：{e}）")
        return {}


def main():
    meta = dataset_meta()
    if len(sys.argv) > 1:
        raw = pathlib.Path(sys.argv[1]).read_bytes()
    else:
        try:
            raw = fetch(meta["distribution"][0]["resourceDownloadUrl"])
        except Exception as e:
            sys.exit(
                f"線上下載失敗：{e}\n"
                "請到 https://data.gov.tw/dataset/21165 手動下載 CSV，再執行：\n"
                "    python tools/update_etc_gantries.py 下載的檔案.csv"
            )

    rows = list(csv.DictReader(io.StringIO(decode(raw))))
    need = {"國道別", "編號", "起點交流道", "迄點交流道", "緯度", "經度"}
    if not rows or not need.issubset(rows[0].keys()):
        sys.exit(f"門架資料欄位與預期不符：{list(rows[0].keys()) if rows else '無資料'}")

    items = []
    for r in rows:
        try:
            lat, lon = float(r["緯度"]), float(r["經度"])
        except ValueError:
            continue
        items.append([r["編號"].strip(), lat, lon, r["起點交流道"].strip(), r["迄點交流道"].strip()])

    payload = {
        "source": "交通部高速公路局「國道計費門架座標及里程牌價表」",
        "license": "政府資料開放授權條款第1版",
        "updated": str(meta.get("modifiedDate", ""))[:10] or "未知",
        "fetched": datetime.date.today().isoformat(),
        "list": items,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        "// 本檔由 tools/update_etc_gantries.py 自動產生，請勿手動修改。\n"
        f"// 資料來源：{payload['source']}（{payload['license']}）\n"
        "window.ETC_GANTRIES="
        + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        + ";\n",
        encoding="utf-8",
    )
    print(f"已更新 {OUT.relative_to(ROOT)}：{len(items)} 座門架（資料版本 {payload['updated']}）")


if __name__ == "__main__":
    main()
