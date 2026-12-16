"""DeskDive 可选客户端（stdio MCP）：借用它的「观察信封 + 动作围栏 + 停止」思路。

DeskDive（https://github.com/lymvista/DeskDive，v0.1.1）是一个 Rust 桌面控制层，
提供 6 个 MCP 工具：desktop_observe / desktop_act / overlay_annotate /
session_status / session_resume / session_stop。它的几个设计值得直接吸收：
  * 每次 observe 返回 envelope（session_id / generation_id / seq / scene_revision /
    observation_id），动作必须带上这个信封，过期动作会被拒绝（围栏 stale actions）；
  * 动作返回 verdict（verified / uncertain），用 OS 谓词或视觉模型校验动作是否真的生效；
  * 物理鼠标/键盘越过 deadband 立即暂停；双击 Esc 或 Stop 立即停止；
  * 破坏性动作进入 Reviewing，只能由本地桌面上的 Confirm 按钮放行，MCP 调用绕不过去。

实测（2026-12-16，本机）：
  * `deskdive.exe doctor --json`：输入注入、2560x1440 显示器、抓屏、HUD 排除全部 ok；
  * 普通权限运行 `deskdive.exe mcp` 能抓屏（active_window=UnrealWindow 鸣潮），
    但发出的 F2 没有送进以管理员权限运行的游戏（UIPI）——和 ok-ww 普通权限时
    点击被拒是同一个原因。要驱动高权限游戏，DeskDive 进程本身也需要管理员权限。

所以本项目把 DeskDive 当「可选的观察/校验参考」，主输入通道仍是 gacha_agent 自己的
高权限 desk_daemon；同样在 gacha_agent.guard 里实现了信封 + 校验 + 接管检测。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from .config import PROJECT_ROOT


class DeskDiveError(RuntimeError):
    pass


def default_exe() -> Path:
    env = os.environ.get("GACHA_DESKDIVE_EXE")
    if env:
        return Path(env)
    return PROJECT_ROOT / "engines" / "_tools" / "deskdive" / "deskdive.exe"


class DeskDiveClient:
    """按行 JSON-RPC 的 stdio MCP 客户端（只实现本项目用到的几个工具）。"""

    def __init__(self, exe: str | Path | None = None) -> None:
        self.exe = Path(exe) if exe else default_exe()
        self.proc: subprocess.Popen | None = None
        self._id = 0
        self.server_info: dict[str, Any] = {}
        self.envelope: dict[str, Any] | None = None

    # ------------------------------------------------------------------ 生命周期
    def __enter__(self) -> "DeskDiveClient":
        self.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def start(self) -> dict[str, Any]:
        if not self.exe.is_file():
            raise DeskDiveError(f"找不到 deskdive.exe：{self.exe}（从 GitHub Release 下载到该路径，或设置 GACHA_DESKDIVE_EXE）")
        if self.proc is not None:
            return self.server_info
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        self.proc = subprocess.Popen(
            [str(self.exe), "mcp"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", creationflags=creationflags,
        )
        res = self._rpc("initialize", {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "gacha-daily-agent", "version": "0.1.0"},
        })
        self.server_info = (res or {}).get("serverInfo", {})
        self._notify("notifications/initialized", {})
        return self.server_info

    def close(self) -> None:
        if self.proc is not None:
            try:
                self.proc.kill()
            except OSError:
                pass
            self.proc = None

    # ------------------------------------------------------------------ 协议
    def _notify(self, method: str, params: dict[str, Any]) -> None:
        assert self.proc and self.proc.stdin
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method, "params": params}) + "\n")
        self.proc.stdin.flush()

    def _rpc(self, method: str, params: dict[str, Any]) -> Any:
        assert self.proc and self.proc.stdin and self.proc.stdout
        self._id += 1
        rid = self._id
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}) + "\n")
        self.proc.stdin.flush()
        while True:
            line = self.proc.stdout.readline()
            if not line:
                err = self.proc.stderr.read()[:300] if self.proc.stderr else ""
                raise DeskDiveError(f"deskdive mcp 已退出：{err}")
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("id") != rid:
                continue
            if "error" in msg and msg["error"]:
                raise DeskDiveError(f"deskdive 错误 {msg['error'].get('code')}: {msg['error'].get('message')}")
            return msg.get("result")

    def _call(self, tool: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        self.start()
        res = self._rpc("tools/call", {"name": tool, "arguments": arguments or {}})
        res = res or {}
        if res.get("isError"):
            text = "".join(c.get("text", "") for c in res.get("content", []) if isinstance(c, dict))
            raise DeskDiveError(text[:400] or f"{tool} 失败")
        structured = res.get("structuredContent")
        if isinstance(structured, dict):
            return structured
        text = "".join(c.get("text", "") for c in res.get("content", []) if isinstance(c, dict))
        try:
            return json.loads(text)
        except ValueError:
            return {"raw": text}

    # ------------------------------------------------------------------ 工具
    def tools(self) -> list[str]:
        self.start()
        return [t.get("name", "") for t in (self._rpc("tools/list", {}) or {}).get("tools", [])]

    def observe(self, max_size: tuple[int, int] | None = None) -> dict[str, Any]:
        args: dict[str, Any] = {}
        if max_size:
            args["max_size"] = list(max_size)
        obs = self._call("desktop_observe", args)
        self.envelope = obs.get("envelope")
        return obs

    def act(self, action: dict[str, Any], envelope: dict[str, Any] | None = None) -> dict[str, Any]:
        """action 示例：{"key": {"chord": ["F2"]}}、{"click": {"target": {"point": {"x": 0.5, "y": 0.5}}, "button": "left", "count": 1}}。"""
        env = envelope or self.envelope
        if not env:
            raise DeskDiveError("先 observe() 拿 envelope，动作必须带观察信封")
        result = self._call("desktop_act", {"envelope": env, "action": action})
        if result.get("observation_id") is not None:
            # 动作后 DeskDive 会返回新的 observation_id，更新信封里的序号由下一次 observe 刷新
            pass
        return result

    def annotate(self, shapes: list[dict[str, Any]], base_revision: int | None = None) -> dict[str, Any]:
        args: dict[str, Any] = {"shapes": shapes}
        if self.envelope:
            args["envelope"] = self.envelope
        if base_revision is not None:
            args["base_revision"] = base_revision
        return self._call("overlay_annotate", args)

    def status(self) -> dict[str, Any]:
        return self._call("session_status")

    def resume(self) -> dict[str, Any]:
        return self._call("session_resume")

    def stop(self) -> dict[str, Any]:
        return self._call("session_stop")
