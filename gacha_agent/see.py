"""看（截图 + 独立 OCR）与做（高权限键鼠）的统一入口。

不再依赖 ok-ww 的 OCR：截图走 desk_daemon（管理员权限，ImageGrab），识别走
ocr_daemon（绝区零一条龙 venv 里的 onnxocr ppocrv6，独立进程）。两个守护进程都由
本模块按需自动拉起。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

from .config import PROJECT_ROOT, Config
from .desk import DeskClient, DeskError

OCR_PORT = int(os.environ.get("GACHA_OCR_PORT", "18766"))


class SeeError(RuntimeError):
    pass


class OcrClient:
    def __init__(self, port: int = OCR_PORT) -> None:
        self.port = port
        self.base = f"http://127.0.0.1:{port}"

    def health(self) -> bool:
        try:
            with urllib.request.urlopen(f"{self.base}/health", timeout=2) as resp:
                return bool(json.loads(resp.read().decode()).get("ok"))
        except Exception:  # noqa: BLE001
            return False

    def ensure_daemon(self, cfg: Config, wait_seconds: float = 40.0) -> None:
        if self.health():
            return
        zzz_root = Path(cfg.zzz_root)
        python = zzz_root / ".venv" / "Scripts" / "python.exe"
        if not python.is_file():
            raise SeeError(f"OCR 需要一条龙的 venv：{python} 不存在")
        daemon = PROJECT_ROOT / "scripts" / "ocr_daemon.py"
        env = dict(os.environ)
        env["GACHA_ZZZ_ROOT"] = str(zzz_root)
        env["GACHA_OCR_PORT"] = str(self.port)
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        log_dir = PROJECT_ROOT / "logs" / "desk"
        log_dir.mkdir(parents=True, exist_ok=True)
        out = open(log_dir / "ocr_daemon.out.log", "ab")
        subprocess.Popen(
            [str(python), str(daemon)],
            cwd=str(zzz_root),
            env=env,
            stdout=out,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            creationflags=creationflags,
        )
        deadline = time.time() + wait_seconds
        while time.time() < deadline:
            time.sleep(0.5)
            if self.health():
                return
        raise SeeError("等待 ocr_daemon 启动超时，见 logs/desk/ocr_daemon.out.log")

    def ocr(self, path: str, region: list[int] | None = None) -> list[dict[str, Any]]:
        payload: dict[str, Any] = {"path": str(path)}
        if region:
            payload["region"] = region
        req = urllib.request.Request(
            f"{self.base}/ocr", data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if not data.get("ok"):
            raise SeeError(data.get("error", "ocr failed"))
        return data.get("blocks", [])


def norm(text: str) -> str:
    return str(text or "").replace(" ", "").replace("\u3000", "").lower()


def find(blocks: list[dict[str, Any]], keyword: str, exact: bool = False) -> dict[str, Any] | None:
    key = norm(keyword)
    for b in blocks:
        t = norm(b.get("text", ""))
        if (t == key) if exact else (key in t):
            return b
    return None


def find_all(blocks: list[dict[str, Any]], keyword: str) -> list[dict[str, Any]]:
    key = norm(keyword)
    return [b for b in blocks if key in norm(b.get("text", ""))]


def fmt(blocks: list[dict[str, Any]]) -> str:
    return "\n".join(f"{b['cx']:5d},{b['cy']:5d}  {b['text']}" for b in blocks)


class Eyes:
    """看 + 做 的门面。所有坐标为物理像素（2560x1440）。"""

    def __init__(self, cfg: Config | None = None) -> None:
        self.cfg = cfg or Config.load()
        self.desk = DeskClient()
        self.ocr = OcrClient()
        self._ready = False

    def ready(self) -> "Eyes":
        if not self._ready:
            self.desk.ensure_daemon()
            self.ocr.ensure_daemon(self.cfg)
            self._ready = True
        return self

    # ------------------------------------------------------------------ 看
    def see(self, region: list[int] | None = None, path: str | None = None) -> dict[str, Any]:
        """截图 + OCR。返回 {path, width, height, blocks}。"""
        self.ready()
        shot = self.desk.shot(path)
        blocks = self.ocr.ocr(shot["path"], region)
        return {"path": shot["path"], "width": shot["width"], "height": shot["height"], "blocks": blocks}

    def shot(self, path: str | None = None) -> dict[str, Any]:
        self.ready()
        return self.desk.shot(path)

    def ocr_file(self, path: str, region: list[int] | None = None) -> list[dict[str, Any]]:
        self.ready()
        return self.ocr.ocr(path, region)

    # ------------------------------------------------------------------ 做
    def click(self, x: int, y: int, **kw: Any) -> dict[str, Any]:
        self.ready()
        after = float(kw.pop("after", 0.0) or 0.0)
        result = self.desk.click(x, y, **kw)
        if after:
            time.sleep(after)
        return result

    def click_text(self, keyword: str, exact: bool = False, blocks: list[dict[str, Any]] | None = None,
                   wait: float = 0.0, after: float = 0.8) -> dict[str, Any] | None:
        """在当前画面找文字并点击其中心；找不到时若 wait>0 则重试等待。"""
        deadline = time.time() + max(0.0, wait)
        while True:
            blocks = blocks if blocks is not None else self.see()["blocks"]
            hit = find(blocks, keyword, exact=exact)
            if hit:
                self.click(hit["cx"], hit["cy"])
                if after:
                    time.sleep(after)
                return hit
            if time.time() >= deadline:
                return None
            blocks = None
            time.sleep(0.5)

    def key(self, keys: str, after: float = 0.6, hold: float = 0.04) -> None:
        self.ready()
        self.desk.key(keys, hold=hold)
        if after:
            time.sleep(after)

    def hold(self, keys: str, duration: float) -> None:
        self.ready()
        self.desk.key_hold(keys, duration)

    def focus_game(self, title_keyword: str) -> dict[str, Any] | None:
        self.ready()
        w = self.desk.find_window(title_keyword)
        if w:
            self.desk.focus(w["hwnd"])
            time.sleep(0.3)
        return w

    def wait_text(self, keyword: str, timeout: float = 10.0, exact: bool = False) -> dict[str, Any] | None:
        deadline = time.time() + timeout
        while True:
            blocks = self.see()["blocks"]
            hit = find(blocks, keyword, exact=exact)
            if hit:
                return hit
            if time.time() >= deadline:
                return None
            time.sleep(0.5)
