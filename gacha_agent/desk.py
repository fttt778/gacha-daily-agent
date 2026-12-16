"""桌面输入客户端：连接高权限的 desk_daemon（127.0.0.1:18765），按需自动拉起它。

agent 想「像人一样」操作游戏（截图 → OCR → 点击/按键）时走这里。
守护进程必须以管理员权限运行（游戏是高权限窗口），ensure_daemon() 用
Start-Process -Verb RunAs 拉起，不需要交互式 UAC（当前会话策略允许）。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .config import PROJECT_ROOT

DEFAULT_PORT = 18765


class DeskError(RuntimeError):
    pass


class DeskClient:
    def __init__(self, port: int | None = None, timeout: float = 30.0) -> None:
        self.port = int(port or os.environ.get("GACHA_DESK_PORT") or DEFAULT_PORT)
        self.timeout = timeout
        self.base = f"http://127.0.0.1:{self.port}"

    # ------------------------------------------------------------------ HTTP
    def request(self, op: str, params: dict[str, Any] | None = None, timeout: float | None = None) -> dict[str, Any]:
        url = f"{self.base}/{op}"
        data = json.dumps(params or {}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            raise DeskError(f"desk daemon {op} HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise DeskError(f"desk daemon 不可达（{self.base}）：{exc}") from exc

    def health(self) -> dict[str, Any] | None:
        try:
            req = urllib.request.Request(f"{self.base}/health", method="GET")
            with urllib.request.urlopen(req, timeout=3) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception:  # noqa: BLE001
            return None

    # ------------------------------------------------------------------ 生命周期
    def ensure_daemon(self, wait_seconds: float = 20.0) -> dict[str, Any]:
        health = self.health()
        if health and health.get("ok"):
            if not health.get("admin"):
                raise DeskError("desk daemon 正在运行但不是管理员权限，请结束它后重新 ensure")
            return health
        daemon = PROJECT_ROOT / "scripts" / "desk_daemon.py"
        if not daemon.is_file():
            raise DeskError(f"找不到守护脚本：{daemon}")
        python = sys.executable
        # 通过 PowerShell 的 Start-Process -Verb RunAs 拉起高权限进程（隐藏窗口）
        ps = (
            f"Start-Process -FilePath '{python}' "
            f"-ArgumentList '\"{daemon}\"' -Verb RunAs -WindowStyle Hidden"
        )
        env = dict(os.environ)
        env["GACHA_DESK_PORT"] = str(self.port)
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            env=env,
            creationflags=creationflags,
            timeout=15,
            check=False,
        )
        deadline = time.time() + wait_seconds
        while time.time() < deadline:
            time.sleep(0.5)
            health = self.health()
            if health and health.get("ok"):
                return health
        raise DeskError("等待 desk daemon 启动超时")

    def stop(self) -> None:
        pid_file = PROJECT_ROOT / "logs" / "desk" / "daemon.pid"
        try:
            pid = int(pid_file.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            return
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, check=False)

    # ------------------------------------------------------------------ 便捷方法
    def shot(self, path: str | None = None) -> dict[str, Any]:
        return self.request("shot", {"path": path} if path else {})

    def windows(self) -> list[dict[str, Any]]:
        return self.request("windows").get("windows", [])

    def foreground(self) -> dict[str, Any]:
        return self.request("foreground")

    def focus(self, hwnd: int) -> bool:
        return bool(self.request("focus", {"hwnd": int(hwnd)}).get("ok"))

    def click(self, x: int, y: int, **kw: Any) -> dict[str, Any]:
        return self.request("click", {"x": int(x), "y": int(y), **kw})

    def move(self, x: int, y: int) -> dict[str, Any]:
        return self.request("move", {"x": int(x), "y": int(y)})

    def move_rel(self, dx: int, dy: int, steps: int = 1, delay: float = 0.01) -> dict[str, Any]:
        return self.request("move_rel", {"dx": int(dx), "dy": int(dy), "steps": int(steps), "delay": float(delay)})

    def mouse_down(self, button: str = "left") -> dict[str, Any]:
        return self.request("mouse", {"button": button, "action": "down"})

    def mouse_up(self, button: str = "left") -> dict[str, Any]:
        return self.request("mouse", {"button": button, "action": "up"})

    def key_down(self, keys: str) -> dict[str, Any]:
        return self.request("key_down", {"keys": keys})

    def key_up(self, keys: str) -> dict[str, Any]:
        return self.request("key_up", {"keys": keys})

    def drag(self, x1: int, y1: int, x2: int, y2: int, **kw: Any) -> dict[str, Any]:
        return self.request("drag", {"x1": int(x1), "y1": int(y1), "x2": int(x2), "y2": int(y2), **kw})

    def scroll(self, x: int, y: int, notches: int) -> dict[str, Any]:
        return self.request("scroll", {"x": int(x), "y": int(y), "notches": int(notches)})

    def key(self, keys: str, hold: float = 0.03) -> dict[str, Any]:
        return self.request("key", {"keys": keys, "hold": hold})

    def key_hold(self, keys: str, duration: float) -> dict[str, Any]:
        return self.request("key_hold", {"keys": keys, "duration": duration})

    def keys(self, sequence: list[str], interval: float = 0.15) -> dict[str, Any]:
        return self.request("keys", {"sequence": sequence, "interval": interval})

    def type_text(self, text: str) -> dict[str, Any]:
        return self.request("type", {"text": text})

    def batch(self, actions: list[dict[str, Any]]) -> dict[str, Any]:
        return self.request("batch", {"actions": actions})

    def find_window(self, title_keyword: str) -> dict[str, Any] | None:
        for w in self.windows():
            if title_keyword in str(w.get("title", "")):
                return w
        return None
