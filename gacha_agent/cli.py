"""命令行入口：gacha-agent <command>。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .config import Config
from .okww import OkWwAdapter
from .planner import build_daily_plan, classify_event_text, extract_event_names, load_knowledge, plan_events
from .runner import Runner
from .state import StateStore, today_str
from .zzz import ZzzAdapter


def _print_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _ensure_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass


# --------------------------------------------------------------------------- 命令实现
def cmd_doctor(args: argparse.Namespace) -> int:
    cfg = Config.load(args.root)
    ok = OkWwAdapter(cfg)
    zz = ZzzAdapter(cfg)
    report = {"config": {"root": str(cfg.project_root), "okww_working_dir": str(cfg.okww_working_dir), "zzz_root": str(cfg.zzz_root)}, "engines": {}}
    report["engines"]["ok-ww"] = ok.status()
    report["engines"]["zzz-od"] = zz.status()
    _print_json(report)
    return 0 if (report["engines"]["ok-ww"].get("alive") or report["engines"]["zzz-od"].get("alive")) else 1


def cmd_status(args: argparse.Namespace) -> int:
    cfg = Config.load(args.root)
    _print_json(Runner(cfg).status())
    return 0


def cmd_start(args: argparse.Namespace) -> int:
    cfg = Config.load(args.root)
    targets = ["ok-ww", "zzz-od"] if args.engine == "all" else [args.engine]
    out: dict[str, Any] = {}
    for t in targets:
        try:
            if t == "ok-ww":
                out[t] = OkWwAdapter(cfg).start_server()
            else:
                out[t] = ZzzAdapter(cfg).start_server()
        except Exception as exc:  # noqa: BLE001
            out[t] = {"started": False, "error": str(exc)}
    _print_json(out)
    return 0 if all(v.get("started") or v.get("reason") == "already-running" for v in out.values()) else 1


def cmd_stop(args: argparse.Namespace) -> int:
    cfg = Config.load(args.root)
    if args.engine in ("ok-ww", "all"):
        _print_json(OkWwAdapter(cfg).stop_server())
    if args.engine in ("zzz-od", "all"):
        try:
            _print_json(ZzzAdapter(cfg).stop_run())
        except Exception as exc:  # noqa: BLE001
            _print_json({"ok": False, "detail": str(exc)})
    return 0


def cmd_plan(args: argparse.Namespace) -> int:
    cfg = Config.load(args.root)
    games = [g for g in (args.games or "wuwa,zzz").split(",") if g]
    include_weekly = args.weekly if args.weekly is not None else None
    plan = build_daily_plan(cfg, games=games, include_weekly=include_weekly)
    _print_json(plan.to_dict())
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    cfg = Config.load(args.root)
    runner = Runner(cfg)
    if args.game == "plan" or args.task in (None, "plan"):
        games = [g for g in (args.games or "wuwa,zzz").split(",") if g]
        plan = build_daily_plan(cfg, games=games)
    else:
        from .planner import Step

        plan = build_daily_plan(cfg, games=[args.game])
        # 允许直接用任务名/任务ID/应用ID 指定单个步骤
        if args.game == "wuwa":
            task = runner.okww.find_task(args.task)
            if not task:
                _print_json({"error": f"ok-ww 未注册任务：{args.task}"})
                return 2
            steps = [
                Step(
                    game="wuwa",
                    kind="manual",
                    engine="ok-ww",
                    key=task["task_id"],
                    title=str(task.get("name", task["task_id"])),
                    timeout=float(args.timeout),
                )
            ]
        elif args.game == "zzz":
            steps = [
                Step(
                    game="zzz",
                    kind="manual",
                    engine="zzz-od",
                    key=args.task,
                    title=args.task,
                    timeout=float(args.timeout),
                )
            ]
        else:
            _print_json({"error": f"未知游戏：{args.game}"})
            return 2
        plan.steps = steps
    if args.dry_run:
        _print_json(plan.to_dict())
        return 0
    result = runner.run_plan(plan, force=args.force, stop_on_fail=args.stop_on_fail)
    _print_json(result)
    return 0 if result["failed"] == 0 else 1


def cmd_tasks(args: argparse.Namespace) -> int:
    cfg = Config.load(args.root)
    if args.game in ("wuwa", "ok-ww"):
        _print_json(OkWwAdapter(cfg).list_tasks())
    else:
        _print_json(ZzzAdapter(cfg).list_apps_compact())
    return 0


def cmd_knowledge(args: argparse.Namespace) -> int:
    cfg = Config.load(args.root)
    if args.game:
        _print_json(load_knowledge(cfg, args.game))
    else:
        _print_json({"wuwa": load_knowledge(cfg, "wuwa"), "zzz": load_knowledge(cfg, "zzz")})
    return 0


def cmd_events(args: argparse.Namespace) -> int:
    cfg = Config.load(args.root)
    if args.file:
        text = Path(args.file).read_text(encoding="utf-8")
    else:
        text = args.text or ""
    if args.raw:
        _print_json({"game": args.game, "names": extract_event_names(args.game, text, cfg), "matches": [m.to_dict() for m in classify_event_text(args.game, text, cfg)]})
    else:
        _print_json(plan_events(args.game, text, cfg))
    return 0


def cmd_history(args: argparse.Namespace) -> int:
    cfg = Config.load(args.root)
    store = StateStore(cfg.state_dir)
    _print_json(store.day_summary(args.date or today_str()))
    return 0


# --------------------------------------------------------------------------- 解析器
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="gacha-agent", description="Agent 驱动的鸣潮/绝区零日常与活动自动化编排层")
    p.add_argument("--root", default=None, help="项目根目录（默认包所在目录）")
    sub = p.add_subparsers(dest="command", required=True)

    d = sub.add_parser("doctor", help="检查两个引擎的连接与任务/应用清单")
    d.set_defaults(func=cmd_doctor)

    s = sub.add_parser("status", help="查看引擎状态与今日执行记录")
    s.set_defaults(func=cmd_status)

    st = sub.add_parser("start", help="启动引擎 MCP 服务（ok-ww / zzz-od / all）")
    st.add_argument("engine", choices=["ok-ww", "zzz-od", "all"], default="all", nargs="?")
    st.set_defaults(func=cmd_start)

    sp = sub.add_parser("stop", help="停止引擎服务/运行")
    sp.add_argument("engine", choices=["ok-ww", "zzz-od", "all"], default="all", nargs="?")
    sp.set_defaults(func=cmd_stop)

    pl = sub.add_parser("plan", help="生成今日日常/周常执行计划（不执行）")
    pl.add_argument("--games", default="wuwa,zzz", help="逗号分隔：wuwa,zzz")
    pl.add_argument("--weekly", action="store_true", default=None, help="强制包含周常")
    pl.add_argument("--no-weekly", dest="weekly", action="store_false", help="强制不包含周常")
    pl.set_defaults(func=cmd_plan)

    r = sub.add_parser("run", help="执行计划或单个任务")
    r.add_argument("game", help="plan | wuwa | zzz")
    r.add_argument("task", nargs="?", default="plan", help="任务名/任务ID/应用ID；省略则跑计划")
    r.add_argument("--games", default="wuwa,zzz", help="game=plan 时的游戏列表")
    r.add_argument("--force", action="store_true", help="忽略今日已完成记录强制重跑")
    r.add_argument("--dry-run", action="store_true", help="只打印计划不执行")
    r.add_argument("--stop-on-fail", action="store_true", help="遇到失败立即停止")
    r.add_argument("--timeout", default=3600, type=float)
    r.set_defaults(func=cmd_run)

    t = sub.add_parser("tasks", help="列出引擎已注册任务/应用")
    t.add_argument("game", choices=["wuwa", "zzz", "ok-ww"])
    t.set_defaults(func=cmd_tasks)

    k = sub.add_parser("knowledge", help="输出活动/机制知识库")
    k.add_argument("game", choices=["wuwa", "zzz"], nargs="?")
    k.set_defaults(func=cmd_knowledge)

    e = sub.add_parser("events", help="根据活动页 OCR 文本识别活动类型并给出执行建议")
    e.add_argument("game", choices=["wuwa", "zzz"])
    e.add_argument("--text", default="")
    e.add_argument("--file", default=None)
    e.add_argument("--raw", action="store_true", help="只输出识别到的活动名与原型匹配")
    e.set_defaults(func=cmd_events)

    h = sub.add_parser("history", help="查看某日执行记录")
    h.add_argument("--date", default=None)
    h.set_defaults(func=cmd_history)
    return p


def main(argv: list[str] | None = None) -> int:
    _ensure_utf8()
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
