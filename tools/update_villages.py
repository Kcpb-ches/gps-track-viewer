"""更新村里中心點資料。

依內政部國土測繪中心「村里界圖(TWD97經緯度)」（政府資料開放平臺 dataset 7438），
計算每個村里與鄉鎮市區的中心點，產生 data/tw-villages.js，
供 GPS 軌跡檢視器把基地台地址離線換算成大概位置（村里級精度）。

使用方式（在專案資料夾執行）：
    python tools/update_villages.py                  # 線上下載最新資料
    python tools/update_villages.py 村里界.zip        # 使用已手動下載的 zip 檔

若線上下載失敗，請到 https://data.gov.tw/dataset/7438 手動下載 SHP（zip），再用第二種方式執行。
"""
import datetime
import io
import json
import pathlib
import struct
import sys
import urllib.request
import zipfile

DATASET_API = "https://data.gov.tw/api/v2/rest/dataset/7438"
ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "tw-villages.js"


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return r.read()


def dataset_meta():
    try:
        return json.loads(fetch(DATASET_API))["result"]
    except Exception as e:  # 取不到描述資料時，仍可用本機 zip 產生
        print(f"（無法取得資料集描述：{e}）")
        return {}


def read_dbf(b, encoding):
    n, hl, rl = struct.unpack("<IHH", b[4:12])
    fields, p = [], 32
    while b[p] != 0x0D:
        fields.append((b[p:p + 11].split(b"\0")[0].decode(), b[p + 16]))
        p += 32
    rows = []
    for i in range(n):
        rec, o, row = b[hl + i * rl + 1:hl + (i + 1) * rl], 0, {}
        for name, ln in fields:
            row[name] = rec[o:o + ln].decode(encoding, "replace").strip()
            o += ln
        rows.append(row)
    return rows


def read_polygons(b):
    """回傳每筆紀錄的 (面積, 中心經度, 中心緯度)；以各環有號面積加權，內環（洞）自動扣除。"""
    out, p = [], 100
    while p < len(b):
        _, length = struct.unpack(">ii", b[p:p + 8])
        rec = b[p + 8:p + 8 + length * 2]
        p += 8 + length * 2
        if struct.unpack("<i", rec[:4])[0] != 5:  # 只處理 Polygon
            out.append((0.0, 0.0, 0.0))
            continue
        nparts, npts = struct.unpack("<ii", rec[36:44])
        parts = list(struct.unpack(f"<{nparts}i", rec[44:44 + 4 * nparts])) + [npts]
        pts = struct.unpack(f"<{npts * 2}d", rec[44 + 4 * nparts:44 + 4 * nparts + 16 * npts])
        A = cx = cy = 0.0
        for k in range(nparts):
            ring = [(pts[2 * i], pts[2 * i + 1]) for i in range(parts[k], parts[k + 1])]
            for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
                c = x0 * y1 - x1 * y0
                A += c
                cx += (x0 + x1) * c
                cy += (y0 + y1) * c
        A /= 2
        out.append((abs(A), cx / (6 * A), cy / (6 * A)) if A else (0.0, 0.0, 0.0))
    return out


def main():
    meta = dataset_meta()
    if len(sys.argv) > 1:
        raw = pathlib.Path(sys.argv[1]).read_bytes()
    else:
        try:
            dist = next(d for d in meta["distribution"] if d.get("resourceFormat") == "SHP")
            raw = fetch(dist["resourceDownloadUrl"])
        except Exception as e:
            sys.exit(
                f"線上下載失敗：{e}\n"
                "請到 https://data.gov.tw/dataset/7438 手動下載 SHP 壓縮檔，再執行：\n"
                "    python tools/update_villages.py 下載的檔案.zip"
            )

    z = zipfile.ZipFile(io.BytesIO(raw))
    shp = max((n for n in z.namelist() if n.lower().endswith(".shp")), key=lambda n: z.getinfo(n).file_size)
    base = shp[:-4]
    cpg = next((n for n in z.namelist() if n.lower() == (base + ".cpg").lower()), None)
    encoding = z.read(cpg).decode().strip() if cpg else "utf-8"
    rows = read_dbf(z.read(base + ".dbf"), encoding)
    polys = read_polygons(z.read(shp))
    if len(rows) != len(polys) or "VILLNAME" not in rows[0]:
        sys.exit("村里界資料格式與預期不符")

    villages, towns = [], {}
    for r, (area, x, y) in zip(rows, polys):
        if not area:
            continue
        key = (r["COUNTYNAME"], r["TOWNNAME"])
        t = towns.setdefault(key, [0.0, 0.0, 0.0])
        t[0] += area
        t[1] += x * area
        t[2] += y * area
        if r["VILLNAME"]:
            villages.append([r["COUNTYNAME"], r["TOWNNAME"], r["VILLNAME"], round(y, 5), round(x, 5)])
    town_list = [[c, t, round(v[2] / v[0], 5), round(v[1] / v[0], 5)] for (c, t), v in towns.items()]

    payload = {
        "source": "內政部國土測繪中心「村里界圖(TWD97經緯度)」",
        "license": "政府資料開放授權條款第1版",
        "updated": str(meta.get("modifiedDate", ""))[:10] or "未知",
        "fetched": datetime.date.today().isoformat(),
        "villages": villages,
        "towns": town_list,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        "// 本檔由 tools/update_villages.py 自動產生，請勿手動修改。\n"
        f"// 資料來源：{payload['source']}（{payload['license']}）\n"
        "window.TW_VILLAGES="
        + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        + ";\n",
        encoding="utf-8",
    )
    print(f"已更新 {OUT.relative_to(ROOT)}：{len(villages)} 個村里、{len(town_list)} 個鄉鎮市區（資料版本 {payload['updated']}）")


if __name__ == "__main__":
    main()
