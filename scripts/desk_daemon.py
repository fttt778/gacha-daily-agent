"""桌面输入守护进程（高权限）：给 agent 提供键鼠、窗口、截图能力。

必须以管理员权限运行（游戏是高权限窗口，普通权限的合成输入会被 UIPI 丢弃）。
默认监听 127.0.0.1:18765，纯标准库 http.server。

启动：
    # 由 gacha_agent.desk.ensure_daemon() 自动以管理员身份拉起，也可手动：
    Start-Process python -ArgumentList "scripts\\desk_daemon.py" -Verb RunAs -WindowStyle Hidden

接口（POST JSON）：
    /health
    /shot        {path?}                       -> 截图到 logs/desk/shot-*.png
    /windows     {}                            -> 可见窗口列表
    /foreground  {}                            -> 前台窗口
    /focus       {hwnd}  /minimize {hwnd}  /maximize {hwnd}
    /move        {x, y}
    /move_rel    {dx, dy, steps?, delay?}      -> 相对移动（游戏转视角）
    /mouse       {button?, action: down|up}    -> 按住/松开鼠标键
    /key_down    {keys}  /key_up {keys}        -> 按住/松开按键
    /click       {x, y, button?, clicks?, hold?}
    /drag        {x1, y1, x2, y2, duration?, button?}
    /scroll      {x, y, notches}
    /key         {keys: "esc"}  {hold?: 秒}    -> 支持 "ctrl+a" 组合
    /key_hold    {keys: "w", duration: 1.5}
    /keys        {sequence: ["esc","f2"], interval?}
    /type        {text}
    /batch       {actions: [{op: "click", ...}, ...]}
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gacha_agent import winput  # noqa: E402

PORT = int(os.environ.get("GACHA_DESK_PORT", "18765"))
LOG_DIR = ROOT / "logs" / "desk"
LOG_DIR.mkdir(parents=True, exist_ok=True)
_LOCK = threading.Lock()


def _log(action: str, payload: dict) -> None:
    try:
        with open(LOG_DIR / "actions.log", "a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {action} {json.dumps(payload, ensure_ascii=False)}\n")
    except OSError:
        pass


def _shot(params: dict) -> dict:
    path = params.get("path")
    if not path:
        path = str(LOG_DIR / f"shot-{time.strftime('%Y%m%d-%H%M%S')}-{int(time.time()*1000) % 1000:03d}.png")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    return winput.screenshot(path)


def _dispatch(op: str, params: dict) -> dict:
    with _LOCK:
        if op == "health":
            return {"ok": True, "pid": os.getpid(), "admin": winput.is_admin(), "port": PORT}
        if op == "shot":
            return {"ok": True, **_shot(params)}
        if op == "windows":
            return {"ok": True, "windows": winput.windows()}
        if op == "foreground":
            return {"ok": True, "window": winput.foreground_window(), "cursor": winput.cursor_pos()}
        if op == "focus":
            return {"ok": winput.focus(int(params["hwnd"]))}
        if op == "minimize":
            winput.minimize(int(params["hwnd"]))
            return {"ok": True}
        if op == "maximize":
            winput.maximize(int(params["hwnd"]))
            return {"ok": True}
        if op == "move":
            winput.move(int(params["x"]), int(params["y"]))
            return {"ok": True, "cursor": winput.cursor_pos()}
        if op == "move_rel":
            winput.move_rel(
                int(params.get("dx", 0)), int(params.get("dy", 0)),
                steps=int(params.get("steps", 1)),
                step_delay=float(params.get("delay", 0.01)),
            )
            return {"ok": True, "cursor": winput.cursor_pos()}
        if op == "mouse":
            btn = params.get("button", "left")
            if params.get("action") == "down":
                winput.mouse_down(btn)
            else:
                winput.mouse_up(btn)
            return {"ok": True}
        if op == "key_down":
            winput.key_down(str(params["keys"]))
            return {"ok": True}
        if op == "key_up":
            winput.key_up(str(params["keys"]))
            return {"ok": True}
        if op == "click":
            winput.click(
                int(params["x"]), int(params["y"]),
                button=params.get("button", "left"),
                clicks=int(params.get("clicks", 1)),
                hold=float(params.get("hold", 0.05)),
            )
            return {"ok": True, "cursor": winput.cursor_pos()}
        if op == "drag":
            winput.drag(
                int(params["x1"]), int(params["y1"]), int(params["x2"]), int(params["y2"]),
                duration=float(params.get("duration", 0.4)),
                button=params.get("button", "left"),
            )
            return {"ok": True}
        if op == "scroll":
            winput.scroll(int(params["x"]), int(params["y"]), int(params["notches"]))
            return {"ok": True}
        if op == "key":
            winput.key(str(params["keys"]), hold=float(params.get("hold", 0.03)))
            return {"ok": True}
        if op == "key_hold":
            winput.key_hold(str(params["keys"]), float(params["duration"]))
            return {"ok": True}
        if op == "keys":
            winput.keys(list(params["sequence"]), interval=float(params.get("interval", 0.15)))
            return {"ok": True}
        if op == "type":
            winput.type_text(str(params["text"]))
            return {"ok": True}
        if op == "batch":
            results = []
            for action in params.get("actions", []):
                a = dict(action)
                sub = a.pop("op", None)
                results.append(_dispatch(sub, a))
                delay = float(action.get("after", 0))
                if delay > 0:
                    time.sleep(delay)
            return {"ok": True, "results": results}
        return {"ok": False, "error": f"unknown op: {op}"}


class Handler(BaseHTTPRequestHandler):
    server_version = "GachaDesk/1.0"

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
        if self.path.split("?")[0] in ("/health", "/"):
            self._send(200, _dispatch("health", {}))
        else:
            self._send(404, {"ok": False, "error": "not found"})

    def do_POST(self):  # noqa: N802
        op = self.path.strip("/").split("?")[0]
        length = int(self.headers.get("Content-Length") or 0)
        try:
            params = json.loads(self.rfile.read(length).decode("utf-8") or "{}") if length else {}
        except ValueError:
            self._send(400, {"ok": False, "error": "invalid json"})
            return
        _log(op, params)
        try:
            result = _dispatch(op, params)
            self._send(200, result)
        except Exception as exc:  # noqa: BLE001
            _log("ERROR", {"op": op, "error": str(exc), "trace": traceback.format_exc()[-800:]})
            self._send(500, {"ok": False, "error": f"{type(exc).__name__}: {exc}"})


def main() -> int:
    if not winput.is_admin():
        print("desk_daemon must run elevated (administrator)", file=sys.stderr)
        return 2
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    (LOG_DIR / "daemon.pid").write_text(str(os.getpid()), encoding="utf-8")
    _log("START", {"pid": os.getpid(), "port": PORT})
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
