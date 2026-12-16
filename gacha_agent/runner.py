"""计划执行器：把 Plan 里的步骤依次交给对应引擎执行，并记录到 StateStore。"""

from __future__ import annotations

import time
from typing import Any, Callable

from .config import Config
from .okww import OkWwAdapter, OkWwError
from .planner import Plan, Step
from .state import StateStore, today_str
from .zzz import ZzzAdapter, ZzzError


class Runner:
    def __init__(self, cfg: Config, on_event: Callable[[str], None] | None = None) -> None:
        self.cfg = cfg
        self.okww = OkWwAdapter(cfg)
        self.zzz = ZzzAdapter(cfg)
        self.state = StateStore(cfg.state_dir)
        self.on_event = on_event or (lambda msg: print(msg, flush=True))

    # ------------------------------------------------------------------ 单个步骤
    def run_step(self, step: Step, force: bool = False) -> dict[str, Any]:
        date = today_str()
        if not force and step.kind in ("daily", "weekly") and self.state.is_done(step.game, step.key, date):
            self.on_event(f"[skip] {step.game} {step.title} 今日已完成")
            return {"status": "skipped", "key": step.key, "reason": "already-done-today"}

        self.on_event(f"[run ] {step.game} / {step.engine} / {step.title} ({step.key})")
        started = time.time()
        status, detail = "failed", ""
        try:
            if step.engine == "ok-ww":
                res = self.okww.run_registered_task(step.key, timeout=step.timeout)
                state = res.get("state")
                status = "success" if state == "succeeded" else "failed"
                detail = str(res.get("error") or res.get("result") or "")[:800]
            elif step.engine == "zzz-od":
                res = self.zzz.run_standalone(step.key, wait=True, timeout=step.timeout)
                state = str(res.get("state", ""))
                status = "success" if state == "success" else "failed"
                detail = str(res.get("last_status") or res.get("error") or state)[:800]
            else:
                status = "manual"
                detail = step.note or "需 agent 交互"
        except (OkWwError, ZzzError) as exc:
            detail = str(exc)[:800]
        except Exception as exc:  # noqa: BLE001
            detail = f"{type(exc).__name__}: {exc}"[:800]
        elapsed = round(time.time() - started, 1)
        self.state.record(step.game, step.key, status, detail)
        self.on_event(f"[{status}] {step.title} 用时 {elapsed}s {detail}")
        return {"status": status, "key": step.key, "detail": detail, "elapsed": elapsed}

    # ------------------------------------------------------------------ 整份计划
    def run_plan(self, plan: Plan, force: bool = False, stop_on_fail: bool = False) -> dict[str, Any]:
        results: list[dict[str, Any]] = []
        for step in plan.steps:
            r = self.run_step(step, force=force)
            results.append({"title": step.title, **r})
            if stop_on_fail and r["status"] == "failed":
                break
        return {
            "date": plan.date,
            "results": results,
            "ok": sum(1 for r in results if r["status"] in ("success", "skipped")),
            "failed": sum(1 for r in results if r["status"] == "failed"),
        }

    # ------------------------------------------------------------------ 状态
    def status(self) -> dict[str, Any]:
        return {
            "ok-ww": self.okww.status(),
            "zzz-od": self.zzz.status(),
            "today": self.state.day_summary(),
        }
