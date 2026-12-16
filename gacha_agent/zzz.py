"""绝区零一条龙（ZenlessZoneZero-OneDragon）适配器：连接其内置 MCP 后端（默认 127.0.0.1:23001）。"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from .config import Config
from .mcp_client import McpError, McpHttpClient, ToolResult


class ZzzError(RuntimeError):
    pass


class ZzzAdapter:
    name = "zzz-od"
    game = "zzz"

    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self._client: McpHttpClient | None = None

    # ------------------------------------------------------------ 连接管理
    @property
    def client(self) -> McpHttpClient:
        if self._client is None:
            self._client = McpHttpClient(self.cfg.zzz_url, timeout=self.cfg.timeout)
            self._client.connect()
        return self._client

    def reset(self) -> None:
        self._client = None

    def is_alive(self) -> bool:
        try:
            self.client.list_tools()
            return True
        except Exception:
            return False

    def start_server(self, wait_seconds: float = 40.0, port: int = 23001) -> dict[str, Any]:
        """启动 zzz_od.backend.entry.server（需要已执行 uv sync 建好 .venv）。"""
        if self.is_alive():
            return {"started": False, "reason": "already-running", "url": self.cfg.zzz_url}
        root = Path(self.cfg.zzz_root)
        py = root / ".venv" / "Scripts" / "python.exe"
        if not py.is_file():
            raise ZzzError(f"ZZZ 一条龙环境未初始化：{py} 不存在（先在引擎目录执行 uv sync --group dev）")
        log_dir = self.cfg.state_dir / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ)
        env["PYTHONPATH"] = str(root / "src")
        out = open(log_dir / "zzz-backend.out.log", "ab")
        creationflags = 0
        if os.name == "nt":
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
                subprocess, "CREATE_NEW_PROCESS_GROUP", 0
            )
        proc = subprocess.Popen(
            [str(py), "-m", "zzz_od.backend.entry.server", "--host", "127.0.0.1", "--port", str(port)],
            cwd=str(root),
            env=env,
            stdout=out,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            creationflags=creationflags,
        )
        deadline = time.time() + wait_seconds
        while time.time() < deadline:
            if proc.poll() is not None:
                raise ZzzError(f"ZZZ 后端进程提前退出，exit={proc.returncode}，见 {log_dir/'zzz-backend.out.log'}")
            self.reset()
            if self.is_alive():
                return {"started": True, "pid": proc.pid, "url": self.cfg.zzz_url}
            time.sleep(0.8)
        raise ZzzError("等待 ZZZ 后端就绪超时")

    # ------------------------------------------------------------ 查询
    def tools(self) -> list[str]:
        return [t.get("name", "") for t in self.client.list_tools()]

    def _call_json(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        res = self.client.call_tool(name, arguments or {})
        data = res.json()
        if res.is_error:
            raise ZzzError(f"{name} 失败：{res.text[:400]}")
        return data

    def applications(self) -> list[dict[str, Any]]:
        data = self._call_json("list_applications")
        if isinstance(data, dict):
            return list(data.get("applications", []))
        return []

    def list_apps_compact(self) -> list[dict[str, Any]]:
        return [
            {
                "app_id": a.get("app_id"),
                "app_name": a.get("app_name"),
                "enabled_in_one_dragon": a.get("enabled_in_one_dragon"),
                "in_standalone_list": a.get("in_standalone_list"),
            }
            for a in self.applications()
        ]

    def window_status(self) -> dict[str, Any]:
        data = self._call_json("check_game_window")
        return data if isinstance(data, dict) else {}

    def run_status(self) -> dict[str, Any]:
        data = self._call_json("get_run_status")
        return data if isinstance(data, dict) else {}

    def config(self, app_id: str) -> Any:
        return self._call_json("get_config", {"app_id": app_id})

    def describe_config(self, app_id: str) -> Any:
        return self._call_json("describe_config", {"app_id": app_id})

    def set_config(self, app_id: str, key: str, value: Any) -> Any:
        return self._call_json("set_config", {"app_id": app_id, "key": key, "value": value})

    def usage_guides(self) -> Any:
        return self._call_json("list_mcp_usage_guides")

    def usage_guide(self, name: str, app_id: str | None = None) -> Any:
        args: dict[str, Any] = {"name": name}
        if app_id:
            args["app_id"] = app_id
        return self._call_json("get_mcp_usage_guide", args)

    # ------------------------------------------------------------ 运行
    def _wait_run(self, timeout: float = 1800.0, poll: float | None = None) -> dict[str, Any]:
        poll = poll or self.cfg.zzz_poll_interval
        deadline = time.time() + timeout
        last: dict[str, Any] = {}
        while time.time() < deadline:
            try:
                st = self.run_status()
            except Exception as exc:  # noqa: BLE001
                last = {"state": "unknown", "error": str(exc)[:200]}
                time.sleep(poll)
                continue
            last = st
            state = str(st.get("state", ""))
            if state in ("success", "failed", "stopped", "idle"):
                return st
            time.sleep(poll)
        last = dict(last)
        last["state"] = last.get("state") or "timeout"
        return last

    def run_standalone(self, app_id: str, wait: bool = True, timeout: float = 1800.0) -> dict[str, Any]:
        res = self._call_json("run_standalone_app", {"app_id": app_id, "block": False})
        if not wait:
            return res if isinstance(res, dict) else {"raw": res}
        if isinstance(res, dict) and res.get("started") is False:
            return {"state": "busy", **res}
        return self._wait_run(timeout=timeout)

    def run_one_dragon(self, wait: bool = True, timeout: float = 3600.0) -> dict[str, Any]:
        res = self._call_json("run_one_dragon", {"block": False})
        if not wait:
            return res if isinstance(res, dict) else {"raw": res}
        if isinstance(res, dict) and res.get("started") is False:
            return {"state": "busy", **res}
        return self._wait_run(timeout=timeout)

    def open_game(self, enter: bool = True, wait: bool = True, timeout: float = 600.0) -> dict[str, Any]:
        res = self._call_json("open_game", {"enter": enter, "block": False})
        if not wait:
            return res if isinstance(res, dict) else {"raw": res}
        if isinstance(res, dict) and res.get("started") is False:
            return {"state": "busy", **res}
        return self._wait_run(timeout=timeout)

    def stop_run(self) -> Any:
        return self._call_json("stop_run")

    def capture(self) -> Any:
        return self._call_json("capture_game_screen")

    def analyze_screen(self, screenshot: str | None = None, save_image: bool = False) -> dict[str, Any]:
        args: dict[str, Any] = {"save_image": save_image}
        if screenshot:
            args["screenshot"] = screenshot
        data = self._call_json("analyze_screen", args)
        return data if isinstance(data, dict) else {"raw": data}

    # ------------------------------------------------------------ 综合状态
    def status(self) -> dict[str, Any]:
        info: dict[str, Any] = {"engine": self.name, "game": self.game, "alive": False, "url": self.cfg.zzz_url}
        try:
            info["tools"] = self.tools()
            info["alive"] = True
            apps = self.applications()
            info["applications"] = len(apps)
            info["enabled_apps"] = [a.get("app_id") for a in apps if a.get("enabled_in_one_dragon")]
            info["window"] = self.window_status()
            info["run"] = self.run_status()
        except Exception as exc:  # noqa: BLE001
            info["error"] = str(exc)[:300]
        return info
