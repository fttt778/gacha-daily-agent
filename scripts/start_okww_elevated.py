"""以高权限启动 ok-ww 的 MCP 服务（无界面模式）。

背景：游戏由 WeGame/启动器以管理员权限拉起，普通权限的 ok-ww 进程调用 PostMessage
会被 UIPI 拒绝（日志里是 92 次 `PostMessage error ... (5, 'PostMessage', '拒绝访问。')`），
表现为任务在跑但游戏画面纹丝不动。所以 ok-ww 服务必须和游戏同权限。

用法（需要已通过 Start-Process -Verb RunAs 或管理员终端执行）：
    python scripts/start_okww_elevated.py [--port 8765]
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OKWW_PY = ROOT / "engines" / "ok-ww" / "ok-ww" / "data" / "apps" / "ok-ww" / "python" / "python.exe"
OKWW_WORKING = ROOT / "engines" / "ok-ww" / "ok-ww" / "data" / "apps" / "ok-ww" / "working"


def main() -> int:
    log_dir = ROOT / "state" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    bootstrap = (
        "import sys; sys.argv=['ok','mcp','-c','gacha_agent.okww_config:config']; "
        "from ok.cli import main; main()"
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT)
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    out = open(log_dir / "ok-ww-mcp-elevated.out.log", "ab")
    proc = subprocess.Popen(
        [str(OKWW_PY), "-c", bootstrap],
        cwd=str(OKWW_WORKING),
        env=env,
        stdout=out,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        creationflags=creationflags,
    )
    (log_dir / "ok-ww-mcp.pid").write_text(str(proc.pid), encoding="utf-8")
    # 等连接文件出现
    conn_dir = OKWW_WORKING / "logs" / "mcp" / "connections"
    deadline = time.time() + 30
    while time.time() < deadline:
        if proc.poll() is not None:
            print(f"exited early: {proc.returncode}")
            return 1
        if conn_dir.is_dir() and any(conn_dir.glob(f"{proc.pid}-*.json")):
            print(f"started pid={proc.pid}")
            return 0
        time.sleep(0.5)
    print("timeout waiting for connection file")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
