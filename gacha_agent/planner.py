"""日常与活动编排：把「今天要做什么」变成有序的执行计划。

设计要点：
* 日常按 每日 → 每周(周一) → 可选 分层，只读不破坏（不自动做声骸强化、拆盘、兑换等消耗/不可逆操作）。
* 活动识别走知识库：从活动页 OCR 文本里提取「活动名」，按关键词匹配活动原型（archetype），
  再映射到引擎里已适配的任务（如 ok-ww 的 GalGameTask / RahaiBlocksTask），
  未适配的活动给出 fallback 交互方案而不是硬跑。
"""

from __future__ import annotations

import datetime as _dt
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import Config


def _load_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def load_knowledge(cfg: Config, game: str) -> dict[str, Any]:
    return _load_json(Path(cfg.knowledge_dir) / f"{game}.json")


# --------------------------------------------------------------------------- 计划结构
@dataclass
class Step:
    game: str
    kind: str  # daily | weekly | activity | optional
    engine: str  # ok-ww | zzz-od | agent
    key: str  # 引擎里的任务/应用 key
    title: str
    timeout: float = 1800.0
    requires: list[str] = field(default_factory=list)
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "game": self.game,
            "kind": self.kind,
            "engine": self.engine,
            "key": self.key,
            "title": self.title,
            "timeout": self.timeout,
            "requires": self.requires,
            "note": self.note,
        }


@dataclass
class Plan:
    date: str
    weekday: int
    steps: list[Step]
    skipped: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "date": self.date,
            "weekday": self.weekday,
            "steps": [s.to_dict() for s in self.steps],
            "skipped": self.skipped,
            "notes": self.notes,
        }


# --------------------------------------------------------------------------- 默认日常
def build_daily_plan(
    cfg: Config,
    games: list[str] | None = None,
    now: _dt.datetime | None = None,
    include_weekly: bool | None = None,
) -> Plan:
    now = now or _dt.datetime.now()
    games = games or ["wuwa", "zzz"]
    is_monday = now.weekday() == 0
    if include_weekly is None:
        include_weekly = is_monday
    steps: list[Step] = []
    skipped: list[dict[str, Any]] = []
    notes: list[str] = []

    if "wuwa" in games:
        kw = load_knowledge(cfg, "wuwa")
        daily = kw.get("tasks", {}).get("DailyTask", {})
        steps.append(
            Step(
                game="wuwa",
                kind="daily",
                engine="ok-ww",
                key=daily.get("task_id", "src.task.DailyTask.DailyTask"),
                title=daily.get("title", "每日任务"),
                requires=["游戏已登录", "简体中文界面（培养目标需要）"],
                note="按 ok-ww 配置的刷取目标清结晶波片并领日常奖励；不自动强化/合成声骸。",
            )
        )
        if include_weekly:
            garden = kw.get("tasks", {}).get("GardenTask", {})
            if garden:
                steps.append(
                    Step(
                        game="wuwa",
                        kind="weekly",
                        engine="ok-ww",
                        key=garden.get("task_id", "src.task.GardenTask.GardenTask"),
                        title=garden.get("title", "自动周常乐园"),
                        note="周常乐园，周一执行。",
                    )
                )
        skipped.append(
            {
                "game": "wuwa",
                "key": "MergeEchoTask / EnhanceEchoTask / ChangeEchoTask",
                "reason": "会消耗或改动物品，默认不自动执行；需要时用 `gacha-agent run wuwa <task>` 手动触发。",
            }
        )

    if "zzz" in games:
        kw = load_knowledge(cfg, "zzz")
        apps = kw.get("applications", {})
        for app_id in kw.get("daily_plan", []):
            meta = apps.get(app_id, {})
            steps.append(
                Step(
                    game="zzz",
                    kind="daily",
                    engine="zzz-od",
                    key=app_id,
                    title=meta.get("title", app_id),
                    note=meta.get("summary", ""),
                )
            )
        if include_weekly:
            for app_id in kw.get("weekly_plan", []):
                meta = apps.get(app_id, {})
                steps.append(
                    Step(
                        game="zzz",
                        kind="weekly",
                        engine="zzz-od",
                        key=app_id,
                        title=meta.get("title", app_id),
                        note=meta.get("summary", ""),
                    )
                )
        skipped.append(
            {
                "game": "zzz",
                "key": "drive_disc_dismantle / world_patrol / life_on_line",
                "reason": "销毁道具或耗时过长，默认不自动执行。",
            }
        )

    notes.append("日常/周常重置时间按服务器 04:00 计算；引擎运行需要游戏处于可操作画面。")
    return Plan(date=now.strftime("%Y-%m-%d"), weekday=now.weekday(), steps=steps, skipped=skipped, notes=notes)


# --------------------------------------------------------------------------- 活动识别
@dataclass
class EventMatch:
    game: str
    archetype_id: str
    label: str
    matched_keywords: list[str]
    engine_task: str | None
    automation: str
    mechanism: str
    fallback: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "game": self.game,
            "archetype_id": self.archetype_id,
            "label": self.label,
            "matched_keywords": self.matched_keywords,
            "engine_task": self.engine_task,
            "automation": self.automation,
            "mechanism": self.mechanism,
            "fallback": self.fallback,
        }


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", "", text or "").lower()


def classify_event_text(game: str, text: str, cfg: Config | None = None) -> list[EventMatch]:
    """根据活动页 OCR 文本，匹配知识库里的活动原型。"""
    cfg = cfg or Config.load()
    kw = load_knowledge(cfg, game)
    haystack = normalize_text(text)
    matches: list[EventMatch] = []
    for arch in kw.get("archetypes", []):
        hits = [m for m in arch.get("match", []) if normalize_text(m) and normalize_text(m) in haystack]
        if not hits:
            continue
        matches.append(
            EventMatch(
                game=game,
                archetype_id=arch.get("id", ""),
                label=arch.get("label", ""),
                matched_keywords=hits,
                engine_task=arch.get("engine_task"),
                automation=arch.get("automation", ""),
                mechanism=arch.get("mechanism", ""),
                fallback=arch.get("fallback", ""),
            )
        )
    return matches


def extract_event_names(game: str, text: str, cfg: Config | None = None) -> list[str]:
    """从 OCR 文本里提取活动标题。

    ok-ww 任务描述与版本公告里的活动名都带「」或【】括号；活动页 OCR 往往直接是活动名行。
    这里做保守提取：优先括号内的名字，其次按已知活动名关键词所在行。
    """
    cfg = cfg or Config.load()
    kw = load_knowledge(cfg, game)
    known: list[str] = []
    for arch in kw.get("archetypes", []):
        for k in arch.get("match", []):
            if len(k) >= 2 and k not in ("活动", "挑战", "任务", "战斗", "关卡", "登录", "奖励", "兑换", "商店", "收集", "探索"):
                known.append(k)
    names: list[str] = []
    for m in re.finditer(r"[「【《]([^」】》]{2,20})[」】》]", text or ""):
        name = m.group(1).strip()
        if name and name not in names:
            names.append(name)
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        for k in known:
            if k in line and len(line) <= 24:
                if line not in names:
                    names.append(line)
                break
    return names


def plan_events(game: str, ocr_text: str, cfg: Config | None = None) -> dict[str, Any]:
    """把活动页 OCR 文本变成活动执行建议。"""
    cfg = cfg or Config.load()
    kw = load_knowledge(cfg, game)
    matches = classify_event_text(game, ocr_text, cfg)
    known_task_ids = {t.get("task_id", "").split(".")[-1] for t in kw.get("tasks", {}).values()}
    steps: list[Step] = []
    manual: list[dict[str, Any]] = []
    seen: set[str] = set()
    for m in matches:
        if m.archetype_id in seen:
            continue
        seen.add(m.archetype_id)
        task = m.engine_task
        if task and task in known_task_ids and game == "wuwa":
            meta = kw.get("tasks", {}).get(task, {})
            steps.append(
                Step(
                    game=game,
                    kind="activity",
                    engine="ok-ww",
                    key=meta.get("task_id", f"src.task.{task}.{task}"),
                    title=meta.get("title", task),
                    requires=meta.get("requires", []),
                    note=m.automation,
                )
            )
        elif task and game == "zzz":
            meta = kw.get("applications", {}).get(task, {})
            steps.append(
                Step(game=game, kind="activity", engine="zzz-od", key=task, title=meta.get("title", task), note=m.automation)
            )
        else:
            manual.append({**m.to_dict(), "reason": "引擎无内置任务，需 agent 按 fallback 交互或人工处理"})
    return {
        "game": game,
        "events": extract_event_names(game, ocr_text, cfg),
        "matches": [m.to_dict() for m in matches],
        "steps": [s.to_dict() for s in steps],
        "manual": manual,
    }
