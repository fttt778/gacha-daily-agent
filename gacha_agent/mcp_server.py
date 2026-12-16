"""gacha-agent 的 MCP stdio 服务：把编排层暴露给任意支持 MCP 的 agent（如 DSH / Claude / Cursor）。

协议：换行分隔的 JSON-RPC 2.0（MCP stdio 传输）。只依赖标准库。

启动：
    python -m gacha_agent.mcp_server
"""

from __future__ import annotations

import json
import sys
from typing import Any

from . import __version__
from .config import Config
from .okww import OkWwAdapter
from .planner import build_daily_plan, load_knowledge, plan_events
from .runner import Runner
from .state import StateStore
from .zzz import ZzzAdapter

PROTOCOL_VERSION = "2025-03-26"


def _tool_specs() -> list[dict[str, Any]]:
    return [
        {
            "name": "gacha_status",
            "description": "查看两个引擎（ok-ww 鸣潮 / 绝区零一条龙）的连接状态、已注册任务/应用与今日执行记录。只读。",
            "inputSchema": {"type": "object", "properties": {}},
        },
        {
            "name": "gacha_plan",
            "description": "生成今日日常/周常执行计划（不执行）。周一自动包含周常；破坏性操作默认跳过。",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "games": {"type": "string", "description": "逗号分隔：wuwa,zzz（默认两者）"},
                    "weekly": {"type": "boolean", "description": "是否包含周常；省略则仅周一包含"},
                },
            },
        },
        {
            "name": "gacha_run_plan",
            "description": "执行今日计划：依次运行引擎里的日常/周常任务，记录到本地状态并幂等跳过当日已完成项。会操作游戏。",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "games": {"type": "string", "description": "逗号分隔：wuwa,zzz"},
                    "force": {"type": "boolean", "description": "忽略今日已完成记录强制重跑"},
                    "dry_run": {"type": "boolean", "description": "只返回计划不执行"},
                    "weekly": {"type": "boolean"},
                },
            },
        },
        {
            "name": "gacha_run_task",
            "description": "运行单个任务：game=wuwa 时 task 可为 ok-ww 任务 ID/类名/名称（如 DailyTask、GalGameTask）；game=zzz 时为应用 ID（如 coffee、charge_plan、notorious_hunt）。会操作游戏。",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "game": {"type": "string", "enum": ["wuwa", "zzz"]},
                    "task": {"type": "string"},
                    "timeout": {"type": "number", "description": "秒，默认 1800"},
                },
                "required": ["game", "task"],
            },
        },
        {
            "name": "gacha_tasks",
            "description": "列出引擎已注册的任务/应用。",
            "inputSchema": {
                "type": "object",
                "properties": {"game": {"type": "string", "enum": ["wuwa", "zzz"]}},
                "required": ["game"],
            },
        },
        {
            "name": "gacha_knowledge",
            "description": "输出活动/机制知识库：任务说明、配置项、活动原型（机制、引擎映射、fallback）。",
            "inputSchema": {
                "type": "object",
                "properties": {"game": {"type": "string", "enum": ["wuwa", "zzz"]}},
            },
        },
        {
            "name": "gacha_events",
            "description": "活动识别：输入活动页 OCR 文本（或传 screenshot 由 ZZZ 后端离线 OCR），识别活动名与活动原型，给出引擎任务映射或 agent 交互方案。",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "game": {"type": "string", "enum": ["wuwa", "zzz"]},
                    "text": {"type": "string", "description": "活动页 OCR 文本"},
                    "screenshot": {"type": "string", "description": "截图路径（仅 zzz：调用后端 analyze_screen 离线 OCR）"},
                },
                "required": ["game"],
            },
        },
        {
            "name": "gacha_start_engine",
            "description": "启动引擎的本地 MCP 服务：ok-ww / zzz-od / all。",
            "inputSchema": {
                "type": "object",
                "properties": {"engine": {"type": "string", "enum": ["ok-ww", "zzz-od", "all"]}},
                "required": ["engine"],
            },
        },
        {
            "name": "gacha_stop",
            "description": "请求停止：ok-ww 退出服务进程；zzz-od 发出停止运行信号。",
            "inputSchema": {
                "type": "object",
                "properties": {"engine": {"type": "string", "enum": ["ok-ww", "zzz-od", "all"]}},
                "required": ["engine"],
            },
        },
        {
            "name": "gacha_history",
            "description": "查看某日执行记录（默认今天）。",
            "inputSchema": {
                "type": "object",
                "properties": {"date": {"type": "string", "description": "YYYY-MM-DD"}},
            },
        },
        {
            "name": "gacha_see",
            "description": "看：截取桌面（高权限）并用独立 OCR 识别中文文字与坐标。返回 observation_id（观察信封），后续动作必须带它。可选 focus 先聚焦标题含该词的窗口（如 鸣潮）。",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "focus": {"type": "string", "description": "窗口标题关键词"},
                    "region": {"type": "array", "items": {"type": "integer"}, "description": "[x,y,w,h] 只识别该区域"},
                },
            },
        },
        {
            "name": "gacha_do",
            "description": "做：基于最近一次 gacha_see 的 observation_id 执行一个真实键鼠动作（click/key/type/drag/scroll），动作后返回画面差分 verdict（changed/unchanged/uncertain）。信封过期会被拒绝；带破坏性关键词的动作需要 confirm=true；检测到用户移动鼠标接管会暂停。",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "observation_id": {"type": "integer"},
                    "action": {"type": "string", "enum": ["click", "key", "type", "drag", "scroll", "move"]},
                    "x": {"type": "integer"},
                    "y": {"type": "integer"},
                    "keys": {"type": "string", "description": "key 动作的键名，如 esc / f2 / ctrl+a"},
                    "text": {"type": "string", "description": "type 动作的文本"},
                    "x2": {"type": "integer"},
                    "y2": {"type": "integer"},
                    "notches": {"type": "integer"},
                    "label": {"type": "string", "description": "动作语义标签（用于破坏性判断，如 购买）"},
                    "confirm": {"type": "boolean", "description": "破坏性动作的显式确认"},
                    "after": {"type": "number", "description": "动作后等待秒数，默认 0.6"},
                },
                "required": ["observation_id", "action"],
            },
        },
        {
            "name": "gacha_wuwa_daily",
            "description": "鸣潮日常（自研 Eyes 管线，不依赖 ok-ww）：从当前画面回到大世界 → 打开索拉指南活跃行迹 → 解析任务行与活跃度 → 领取可领奖励与宝箱 → 返回大世界，返回结构化报告。",
            "inputSchema": {"type": "object", "properties": {}},
        },
        {
            "name": "gacha_guard",
            "description": "动作守卫状态：running/paused/stopped、最近动作的 verdict 记录；action=resume 恢复、action=stop 停止。",
            "inputSchema": {
                "type": "object",
                "properties": {"action": {"type": "string", "enum": ["status", "resume", "stop"]}},
            },
        },
    ]


class GachaMcpServer:
    def __init__(self, cfg: Config | None = None) -> None:
        self.cfg = cfg or Config.load()
        self._eyes = None
        self._guard = None

    def _eyes_guard(self):
        from .guard import ActionGuard
        from .see import Eyes

        if self._eyes is None:
            self._eyes = Eyes(self.cfg).ready()
        if self._guard is None:
            self._guard = ActionGuard(self._eyes)
        return self._eyes, self._guard

    # ------------------------------------------------------------------ 工具实现
    def call(self, name: str, args: dict[str, Any]) -> Any:
        cfg = self.cfg
        if name == "gacha_status":
            return Runner(cfg).status()
        if name == "gacha_plan":
            games = [g for g in str(args.get("games", "wuwa,zzz")).split(",") if g]
            weekly = args.get("weekly")
            return build_daily_plan(cfg, games=games, include_weekly=weekly).to_dict()
        if name == "gacha_run_plan":
            games = [g for g in str(args.get("games", "wuwa,zzz")).split(",") if g]
            weekly = args.get("weekly")
            plan = build_daily_plan(cfg, games=games, include_weekly=weekly)
            if args.get("dry_run"):
                return plan.to_dict()
            logs: list[str] = []
            runner = Runner(cfg, on_event=logs.append)
            result = runner.run_plan(plan, force=bool(args.get("force")))
            result["log"] = logs
            return result
        if name == "gacha_run_task":
            game = args.get("game")
            task = args.get("task")
            timeout = float(args.get("timeout", 1800))
            if game == "wuwa":
                runner = Runner(cfg)
                found = runner.okww.find_task(task)
                if not found:
                    return {"status": "failed", "error": f"ok-ww 未注册任务：{task}"}
                from .planner import Step

                step = Step("wuwa", "manual", "ok-ww", found["task_id"], str(found.get("name")), timeout=timeout)
            elif game == "zzz":
                from .planner import Step

                step = Step("zzz", "manual", "zzz-od", task, task, timeout=timeout)
            else:
                return {"status": "failed", "error": f"未知游戏：{game}"}
            logs: list[str] = []
            runner = Runner(cfg, on_event=logs.append)
            result = runner.run_step(step, force=True)
            result["log"] = logs
            return result
        if name == "gacha_tasks":
            if args.get("game") == "wuwa":
                return OkWwAdapter(cfg).list_tasks()
            return ZzzAdapter(cfg).list_apps_compact()
        if name == "gacha_knowledge":
            game = args.get("game")
            if game in ("wuwa", "zzz"):
                return load_knowledge(cfg, game)
            return {"wuwa": load_knowledge(cfg, "wuwa"), "zzz": load_knowledge(cfg, "zzz")}
        if name == "gacha_events":
            game = args.get("game", "wuwa")
            text = args.get("text", "") or ""
            if args.get("screenshot") and game == "zzz":
                ocr = ZzzAdapter(cfg).analyze_screen(screenshot=args["screenshot"])
                texts = [item.get("text", "") for item in ocr.get("ocr_texts", []) if isinstance(item, dict)]
                text = "\n".join(texts)
            result = plan_events(game, text, cfg)
            result["ocr_text"] = text
            return result
        if name == "gacha_start_engine":
            engine = args.get("engine", "all")
            out: dict[str, Any] = {}
            if engine in ("ok-ww", "all"):
                out["ok-ww"] = OkWwAdapter(cfg).start_server()
            if engine in ("zzz-od", "all"):
                out["zzz-od"] = ZzzAdapter(cfg).start_server()
            return out
        if name == "gacha_stop":
            engine = args.get("engine", "all")
            out = {}
            if engine in ("ok-ww", "all"):
                out["ok-ww"] = OkWwAdapter(cfg).stop_server()
            if engine in ("zzz-od", "all"):
                try:
                    out["zzz-od"] = ZzzAdapter(cfg).stop_run()
                except Exception as exc:  # noqa: BLE001
                    out["zzz-od"] = {"ok": False, "detail": str(exc)}
            return out
        if name == "gacha_history":
            return StateStore(cfg.state_dir).day_summary(args.get("date"))
        if name == "gacha_see":
            eyes, guard = self._eyes_guard()
            if args.get("focus"):
                eyes.focus_game(args["focus"])
            region = args.get("region")
            if region:
                view = eyes.see(region)
                return {"path": view["path"], "blocks": view["blocks"]}
            obs = guard.observe()
            return {"observation_id": obs["observation_id"], "path": obs["path"],
                    "width": obs["width"], "height": obs["height"], "blocks": obs["blocks"]}
        if name == "gacha_do":
            eyes, guard = self._eyes_guard()
            action = args.get("action")
            env = args.get("observation_id")
            confirm = bool(args.get("confirm"))
            label = str(args.get("label", ""))
            after = float(args.get("after", 0.6))
            if action == "click":
                return guard.click(int(args["x"]), int(args["y"]), env, confirm=confirm, label=label, after=after)
            if action == "key":
                return guard.key(str(args["keys"]), env, confirm=confirm, label=label, after=after)
            if action == "move":
                guard._require(env)
                eyes.desk.move(int(args["x"]), int(args["y"]))
                return guard._verify(env, label or "move")
            if action == "drag":
                guard._require(env)
                eyes.desk.drag(int(args["x"]), int(args["y"]), int(args["x2"]), int(args["y2"]))
                return guard._verify(env, label or "drag")
            if action == "scroll":
                guard._require(env)
                eyes.desk.scroll(int(args["x"]), int(args["y"]), int(args.get("notches", 3)))
                return guard._verify(env, label or "scroll")
            if action == "type":
                guard._require(env)
                eyes.desk.type_text(str(args.get("text", "")))
                return guard._verify(env, label or "type")
            raise ValueError(f"未知动作：{action}")
        if name == "gacha_wuwa_daily":
            from .wuwa_daily import WuwaDaily

            eyes, _guard = self._eyes_guard()
            eyes.focus_game("鸣潮")
            return WuwaDaily(eyes).run_daily()
        if name == "gacha_guard":
            eyes, guard = self._eyes_guard()
            act = args.get("action", "status")
            if act == "resume":
                guard.resume()
            elif act == "stop":
                guard.stop()
            return guard.status()
        raise KeyError(name)

    # ------------------------------------------------------------------ JSON-RPC
    def handle(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        method = msg.get("method")
        msg_id = msg.get("id")
        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "gacha-daily-agent", "version": __version__},
                    "instructions": (
                        "鸣潮/绝区零日常与活动编排层。先 gacha_status 看引擎是否在线，"
                        "gacha_plan 生成今日计划，gacha_run_plan 执行；活动页文本用 gacha_events 识别活动类型与执行方案。"
                    ),
                },
            }
        if method == "notifications/initialized" or msg_id is None:
            return None
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": _tool_specs()}}
        if method == "ping":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
        if method == "tools/call":
            params = msg.get("params") or {}
            name = params.get("name", "")
            args = params.get("arguments") or {}
            try:
                result = self.call(name, args)
                text = json.dumps(result, ensure_ascii=False, indent=2)
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {"content": [{"type": "text", "text": text}], "isError": False},
                }
            except KeyError:
                return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": f"未知工具：{name}"}}
            except Exception as exc:  # noqa: BLE001
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}],
                        "isError": True,
                    },
                }
        return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": f"未知方法：{method}"}}

    def serve(self, stdin=None, stdout=None) -> int:
        stdin = stdin or sys.stdin
        stdout = stdout or sys.stdout
        try:
            stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
        for line in stdin:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            resp = self.handle(msg)
            if resp is not None:
                stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
                stdout.flush()
        return 0


def main() -> int:
    return GachaMcpServer().serve()


if __name__ == "__main__":
    raise SystemExit(main())
