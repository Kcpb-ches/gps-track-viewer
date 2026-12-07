"""產生使用說明的截圖（只使用工具內建的範例資料）。

以無頭模式的 Edge／Chrome 開啟檢視器的展示模式（?demo=...），
截圖後轉成 JPG 存到 docs/img/。介面有改動時重新執行即可。

使用方式（在專案資料夾執行，需要網路以載入地圖底圖）：
    python tools/make_help_screenshots.py
需要套件：Pillow（pip install pillow）
"""
import functools
import http.server
import pathlib
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.parse

from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "img"
PAGE = "GPS軌跡檢視器.html"
SHOTS = {  # 檔名: 展示模式
    "overview": "all",
    "import": "import",
    "popup": "popup",
    "timeline": "timeline",
    "skip": "skip",
    "cellmap": "cellmap",
    "cell": "cell",
}
BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
]


def find_browser():
    for p in BROWSERS:
        if pathlib.Path(p).exists():
            return p
    for name in ("msedge", "chrome", "google-chrome", "chromium"):
        if shutil.which(name):
            return shutil.which(name)
    raise SystemExit("找不到 Edge 或 Chrome 瀏覽器")


def main():
    browser = find_browser()
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    handler = functools.partial(QuietHandler, directory=str(ROOT))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}/{urllib.parse.quote(PAGE)}"
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            for name, mode in SHOTS.items():
                png = pathlib.Path(tmp) / f"{name}.png"
                subprocess.run([
                    browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                    "--force-device-scale-factor=1", "--window-size=1280,800",
                    "--virtual-time-budget=25000", f"--user-data-dir={pathlib.Path(tmp) / 'profile'}",
                    f"--screenshot={png}", f"{base}?demo={mode}",
                ], check=True, timeout=120, capture_output=True)
                # Edge 有待套用的更新時，啟動程式會先結束、截圖稍後才寫入，需等候檔案出現
                for _ in range(120):
                    if png.exists() and png.stat().st_size > 0:
                        time.sleep(0.5)
                        break
                    time.sleep(0.5)
                else:
                    raise SystemExit(f"瀏覽器沒有產生截圖：{name}")
                Image.open(png).convert("RGB").save(OUT / f"{name}.jpg", quality=82, optimize=True)
                print(f"已產生 docs/img/{name}.jpg")
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
