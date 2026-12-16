"""独立 OCR 守护进程：用绝区零一条龙 venv 里的 onnxocr（ppocrv6）给任意截图做中文识别。

模型只加载一次（~0.3s），单张 2560x1440 约 0.5s（CPU）。HTTP 127.0.0.1:18766。

    <zzz_venv>\Scripts\python.exe scripts/ocr_daemon.py

POST /ocr   {"path": "C:/.../shot.png"}            -> {"ok": true, "blocks": [{text,x,y,w,h,cx,cy,score}], "elapsed": 0.5}
POST /ocr   {"path": "...", "region": [x,y,w,h]}   -> 只识别区域（坐标仍是全图坐标）
GET  /health
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ZZZ_ROOT = Path(os.environ.get("GACHA_ZZZ_ROOT") or (ROOT / "engines" / "zzz-od" / "ZenlessZoneZero-OneDragon-v2.6.2-Full"))
PORT = int(os.environ.get("GACHA_OCR_PORT", "18766"))

sys.path.insert(0, str(ZZZ_ROOT / "src"))
os.chdir(str(ZZZ_ROOT))

_LOCK = threading.Lock()
_MATCHER = None


def _matcher():
    global _MATCHER
    if _MATCHER is None:
        from one_dragon.base.matcher.ocr.onnx_ocr_matcher import OnnxOcrMatcher

        _MATCHER = OnnxOcrMatcher()
    return _MATCHER


def ocr_image(path: str, region: list[int] | None = None) -> dict:
    import cv2

    img = cv2.imread(path)
    if img is None:
        raise FileNotFoundError(path)
    ox, oy = 0, 0
    if region and len(region) == 4:
        ox, oy, rw, rh = [int(v) for v in region]
        img = img[oy : oy + rh, ox : ox + rw]
    t0 = time.time()
    with _LOCK:
        result = _matcher().run_ocr(img)
    blocks = []
    for text, results in (result or {}).items():
        if not results:
            continue
        r = results[0] if not hasattr(results, "max") else results.max
        blocks.append(
            {
                "text": str(text),
                "x": int(r.x) + ox, "y": int(r.y) + oy, "w": int(r.w), "h": int(r.h),
                "cx": int(r.x) + int(r.w) // 2 + ox, "cy": int(r.y) + int(r.h) // 2 + oy,
                "score": round(float(r.confidence), 3),
            }
        )
    return {"ok": True, "blocks": blocks, "elapsed": round(time.time() - t0, 3)}


class Handler(BaseHTTPRequestHandler):
    server_version = "GachaOcr/1.0"

    def log_message(self, fmt, *args):  # noqa: A003
        return

    def _send(self, code: int, data: dict) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        if self.path.startswith("/health"):
            self._send(200, {"ok": True, "pid": os.getpid(), "port": PORT})
        else:
            self._send(404, {"ok": False})

    def do_POST(self):  # noqa: N802
        if not self.path.startswith("/ocr"):
            self._send(404, {"ok": False})
            return
        length = int(self.headers.get("Content-Length") or 0)
        try:
            params = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            self._send(200, ocr_image(params["path"], params.get("region")))
        except Exception as exc:  # noqa: BLE001
            self._send(500, {"ok": False, "error": f"{type(exc).__name__}: {exc}"})


def main() -> int:
    _matcher()  # 预热模型
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    (ROOT / "logs" / "desk").mkdir(parents=True, exist_ok=True)
    (ROOT / "logs" / "desk" / "ocr.pid").write_text(str(os.getpid()), encoding="utf-8")
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
