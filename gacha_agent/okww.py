"""ok-ww（鸣潮）适配器：连接/启动 ok-ww 的本地 MCP 服务，封装任务、探测与生命周期。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from .config import Config
from .mcp_client import McpError, McpHttpClient, ToolResult


class OkWwError(RuntimeError):
    pass


def discover_connection(working_dir: Path) -> dict[str, Any] | None:
    """读取 ok-ww 写出的 MCP 连接文件，返回 {url, token, pid, ...}。"""
    base = Path(working_dir) / "logs" / "mcp"
    candidates: list[Path] = []
    conn_dir = base / "connections"
    if conn_dir.is_dir():
        candidates.extend(sorted(conn_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True))
    legacy = base / "connection.json"
    if legacy.is_file():
        candidates.append(legacy)
    for path in candidates:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if data.get("url") and data.get("token"):
            return data
    return None


def _pid_alive(pid: int) -> bool:
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    import ctypes

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == 259  # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


class OkWwAdapter:
    """驱动 ok-ww 的 MCP 服务。"""

    name = "ok-ww"
    game = "wuwa"

    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self._client: McpHttpClient | None = None
        self._connection: dict[str, Any] | None = None

    # ------------------------------------------------------------ 连接管理
    def _discover(self) -> dict[str, Any]:
        if self.cfg.okww_url and self.cfg.okww_token:
            return {"url": self.cfg.okww_url, "token": self.cfg.okww_token}
        conn = discover_connection(self.cfg.okww_working_dir)
        if not conn:
            raise OkWwError(
                f"未找到 ok-ww MCP 连接文件（{self.cfg.okww_working_dir}/logs/mcp/connections）。"
                "请先启动 ok-ww：gacha-agent start ok-ww"
            )
        return conn

    @property
    def client(self) -> McpHttpClient:
        if self._client is None:
            conn = self._discover()
            self._connection = conn
            self._client = McpHttpClient(conn["url"], conn.get("token"), timeout=self.cfg.timeout)
            self._client.connect()
        return self._client

    def reset(self) -> None:
        self._client = None
        self._connection = None

    def is_alive(self) -> bool:
        try:
            conn = self._discover()
            pid = conn.get("pid")
            if pid and not _pid_alive(int(pid)):
                return False
            self.client.list_tools()
            return True
        except Exception:
            return False

    def start_server(self, wait_seconds: float = 25.0) -> dict[str, Any]:
        """以后台进程启动 ok-ww 的无界面 MCP 服务，等待连接文件出现。"""
        if self.is_alive():
            return {"started": False, "reason": "already-running", **self._discover()}
        py = Path(self.cfg.okww_python)
        working = Path(self.cfg.okww_working_dir)
        if not py.is_file() or not working.is_dir():
            raise OkWwError(f"ok-ww 引擎目录不完整：python={py} working={working}")
        # 用 gacha_agent.okww_config 包装 ok-ww 的 config，把 locale 固定为 zh_CN，
        # 否则无界面模式下只支持简中的活动任务（GalGameTask / RahaiBlocksTask 等）不会注册。
        bootstrap = (
            "import sys; sys.argv=['ok','mcp','-c','gacha_agent.okww_config:config']; "
            "from ok.cli import main; main()"
        )
        log_dir = self.cfg.state_dir / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        out = open(log_dir / "ok-ww-mcp.out.log", "ab")
        creationflags = 0
        if os.name == "nt":
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
                subprocess, "CREATE_NEW_PROCESS_GROUP", 0
            )
        env = dict(os.environ)
        existing = env.get("PYTHONPATH", "")
        root = str(Path(self.cfg.project_root))
        env["PYTHONPATH"] = root if not existing else root + os.pathsep + existing
        proc = subprocess.Popen(
            [str(py), "-c", bootstrap],
            cwd=str(working),
            env=env,
            stdout=out,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            creationflags=creationflags,
        )
        deadline = time.time() + wait_seconds
        while time.time() < deadline:
            if proc.poll() is not None:
                raise OkWwError(f"ok-ww MCP 进程提前退出，exit={proc.returncode}，见 {log_dir/'ok-ww-mcp.out.log'}")
            conn = discover_connection(working)
            if conn and conn.get("pid") == proc.pid:
                self.reset()
                return {"started": True, "pid": proc.pid, "url": conn.get("url")}
            time.sleep(0.5)
        raise OkWwError("等待 ok-ww MCP 连接文件超时")

    def stop_server(self) -> dict[str, Any]:
        """通过 MCP exit_process 优雅退出 ok-ww 服务。"""
        try:
            res = self.client.call_tool("exit_process", {"reason": "gacha-agent stop"})
            return {"ok": not res.is_error, "detail": res.text[:300]}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "detail": str(exc)[:300]}

    # ------------------------------------------------------------ 查询
    def tools(self) -> list[str]:
        return [t.get("name", "") for t in self.client.list_tools()]

    def list_tasks(self) -> list[dict[str, Any]]:
        res = self.client.call_tool("list_tasks", {})
        data = res.json()
        if isinstance(data, list):
            return [t for t in data if isinstance(t, dict)]
        return []

    def find_task(self, key: str) -> dict[str, Any] | None:
        """按 task_id、类名、名称或关键词模糊匹配已注册任务。"""
        tasks = self.list_tasks()
        k = key.strip().lower()
        for t in tasks:
            if str(t.get("task_id", "")).lower() == k:
                return t
        for t in tasks:
            tid = str(t.get("task_id", "")).lower()
            name = str(t.get("name", "")).lower()
            if k and (k in tid or k in name):
                return t
        return None

    def task_config(self, task_key: str) -> dict[str, Any]:
        """在引擎内读取某任务的当前配置（通过 run_code 探测，只读）。"""
        task = self.find_task(task_key)
        if not task:
            raise OkWwError(f"未找到任务：{task_key}")
        tid = task["task_id"]
        source = (
            "task = get_task(%r)\n"
            "out = {'task_id': %r, 'name': str(task.name), 'enabled': bool(task.enabled),"
            " 'config': {k: (v if isinstance(v, (int, float, bool, str, list, dict)) else str(v))"
            " for k, v in task.config.items()}}\n"
            "out\n" % (tid, tid)
        )
        res = self.run_code(source, wait=True)
        return res

    # ------------------------------------------------------------ 运行
    def _wait_run(self, run_id: str, timeout: float = 1800.0, poll: float | None = None) -> dict[str, Any]:
        poll = poll or self.cfg.okww_poll_interval
        deadline = time.time() + timeout
        last: dict[str, Any] = {}
        while time.time() < deadline:
            res = self.client.call_tool("get_run_status", {"run_id": run_id})
            data = res.json()
            if isinstance(data, dict):
                last = data
                if data.get("state") in ("succeeded", "failed", "cancelled"):
                    return data
            time.sleep(poll)
        last = dict(last)
        last.setdefault("state", "timeout")
        return last

    def run_code(self, source: str, wait: bool = True, timeout: float = 1800.0) -> dict[str, Any]:
        """在 ok-ww 运行时里执行一段探测/控制代码（self 为 BaseTask）。"""
        res = self.client.call_tool("run_code", {"source": source})
        data = res.json()
        if not isinstance(data, dict):
            return {"state": "failed", "error": res.text[:500]}
        run_id = data.get("run_id")
        if not wait or not run_id:
            return data
        return self._wait_run(run_id, timeout=timeout)

    def run_task_file(self, file_path: str | Path, wait: bool = True, timeout: float = 1800.0) -> dict[str, Any]:
        res = self.client.call_tool("run_task", {"file_path": str(Path(file_path).resolve())})
        data = res.json()
        if not isinstance(data, dict):
            return {"state": "failed", "error": res.text[:500]}
        run_id = data.get("run_id")
        if not wait or not run_id:
            return data
        return self._wait_run(run_id, timeout=timeout)

    def screenshot(self) -> dict[str, Any]:
        res = self.client.call_tool("screenshot", {})
        if res.is_error:
            raise OkWwError(res.text[:400] or "ok-ww screenshot 失败")
        return res.json() or {}

    def reload_tasks(self, task_ids: list[str] | None = None) -> dict[str, Any]:
        res = self.client.call_tool("reload_tasks", {"task_ids": task_ids})
        data = res.json()
        if isinstance(data, dict) and data.get("run_id"):
            return self._wait_run(data["run_id"], timeout=120.0)
        return data if isinstance(data, dict) else {"raw": res.text[:400]}

    def run_registered_task(self, task_key: str, timeout: float = 3600.0) -> dict[str, Any]:
        """按注册任务 ID 运行一个一次性任务。

        ok-ww 的 MCP 没有「直接运行已注册任务」的工具，这里通过 run_code 拿到注册的
        task 实例，调用 executor.submit 在独占所有权的作业里同步执行其 run()，
        等价于 GUI 里点「开始」——任务仍走它自己的配置与流程。
        """
        task = self.find_task(task_key)
        if not task:
            raise OkWwError(f"未找到任务：{task_key}")
        if task.get("kind") == "trigger":
            raise OkWwError(
                f"{task['task_id']} 是触发型任务（如自动战斗），随游戏运行自动生效，不需要单独运行"
            )
        tid = task["task_id"]
        # 注意：run_code 本身就是独占作业，在作业里不能再 submit；直接调用 run()。
        source = (
            "task = get_task(%r)\n"
            "self.log_info('gacha-agent: running registered task ' + %r)\n"
            "task.run()\n"
            "self.log_info('gacha-agent: finished ' + %r)\n"
            "'done: ' + %r\n" % (tid, tid, tid, tid)
        )
        return self.run_code(source, wait=True, timeout=timeout)

    def probe_ocr(self, source_text: str) -> str:
        """在 ok-ww 里探测：截取当前帧并做 OCR，返回识别文本（只读）。"""
        source = (
            "frame = self.frame()\n"
            "rows = self.ocr(frame=frame, match=%r, log=False)\n"
            "texts = []\n"
            "for r in (rows or []):\n"
            "    try: texts.append(r.name if hasattr(r, 'name') else str(r))\n"
            "    except Exception: texts.append(str(r))\n"
            "texts\n" % source_text
        )
        result = self.run_code(source, wait=True, timeout=120.0)
        return str(result.get("result", "")) if result.get("state") == "succeeded" else str(result.get("error", ""))

    # ------------------------------------------------------------ 综合状态
    def status(self) -> dict[str, Any]:
        info: dict[str, Any] = {"engine": self.name, "game": self.game, "alive": False}
        try:
            conn = self._discover()
            info.update({"url": conn.get("url"), "pid": conn.get("pid")})
            tools = self.tools()
            info["alive"] = True
            info["tools"] = tools
            tasks = self.list_tasks()
            info["tasks"] = len(tasks)
            info["onetime_tasks"] = [
                {"task_id": t.get("task_id"), "name": t.get("name")} for t in tasks if t.get("kind") == "onetime"
            ]
            info["trigger_tasks"] = [
                {"task_id": t.get("task_id"), "name": t.get("name"), "enabled": t.get("enabled")}
                for t in tasks
                if t.get("kind") == "trigger"
            ]
        except Exception as exc:  # noqa: BLE001
            info["error"] = str(exc)[:300]
        return info
