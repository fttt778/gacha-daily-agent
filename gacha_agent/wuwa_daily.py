"""鸣潮日常的完整自研流程（Eyes 驱动：截图 → OCR → 决策 → 真实键鼠）。

流程（来自对 ok-ww DailyTask 的理解，但由本项目的状态机自己完成）：
  1. 整理弹窗，回到大世界（ESC 逐层退，直到 classify == world）
  2. 打开索拉指南「活跃行迹」页
  3. 解析任务行：每行的 标题/进度/奖励分/「前往」或「领取」按钮
  4. 领取所有可领取项（「领取」按钮 + 底部活跃度宝箱）
  5. 执行能自动完成的日常项（按 ok-ww 的映射）：
       - 完成1次日常任务   -> 需要走日常流程（留给引擎/跳过）
       - 累计消耗180点结晶波片 -> 无音区（TacetTask 的流程：终端 F2 → 残象探寻 → 无音区 → 挑战）
       - 通关1次梦魇聚落或残象聚落 -> 梦魇聚落
       - 完成1个纪闻任务 -> 需要任务指引（跳过）
       - 击败1次怒涛级敌人 -> 需要具体 Boss（跳过）
  6. 每完成一项，回到活跃度页复查进度并领取宝箱

这一版先实现「读取 + 领取 + 状态回报」；刷本/战斗部分由 ok-ww 的成熟流程或后续补充的
自研战斗循环完成（AutoCombat 触发任务负责实际战斗）。
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any

from .see import Eyes, find, find_all, norm
from .wuwa_guide import WuwaGuide, classify


@dataclass
class TaskRow:
    title: str
    progress: str = ""
    points: str = ""
    button: str = ""
    y: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {"title": self.title, "progress": self.progress, "points": self.points, "button": self.button, "y": self.y}


class WuwaDaily(WuwaGuide):
    def __init__(self, eyes: Eyes) -> None:
        super().__init__(eyes)

    # ------------------------------------------------------------------ 解析
    def parse_rows(self, blocks: list[dict[str, Any]]) -> list[TaskRow]:
        """把活跃度页的 OCR 文本块按 y 聚成任务行。"""
        # 只取中部列表区域（顶部标签之下、底部宝箱之上）
        rows_raw: list[dict[str, Any]] = [b for b in blocks if 220 <= b["cy"] <= 1220]
        rows_raw.sort(key=lambda b: b["cy"])
        # 按 y 聚类（同一行内 y 相差 < 45）
        clusters: list[list[dict[str, Any]]] = []
        for b in rows_raw:
            # 同一任务行内标题/进度/奖励分的 y 相差约 30~40，按钮与标题相差约 30；用 75 聚类
            if clusters and abs(b["cy"] - clusters[-1][0]["cy"]) <= 75:
                clusters[-1].append(b)
            else:
                clusters.append([b])
        rows: list[TaskRow] = []
        for cl in clusters:
            cl.sort(key=lambda b: b["cx"])
            texts = [b["text"] for b in cl]
            joined = " ".join(texts)
            # 标题：包含中文、且不是纯数字/奖励分
            title = ""
            for t in texts:
                tt = t.strip()
                if re.search(r"[\u4e00-\u9fff]", tt) and not re.fullmatch(r"\+?\d+", tt):
                    if len(tt) >= 3:
                        title += tt
            progress = ""
            m = re.search(r"(\d+)\s*/\s*(\d+)", joined)
            if m:
                progress = f"{m.group(1)}/{m.group(2)}"
            points = ""
            m2 = re.search(r"\+(\d+)", joined)
            if m2:
                points = f"+{m2.group(1)}"
            button = ""
            if "前往" in joined:
                button = "前往"
            elif "领取" in joined:
                button = "领取"
            if title or progress or button:
                rows.append(TaskRow(title=title.strip(), progress=progress, points=points, button=button, y=cl[0]["cy"]))
        return rows

    def read_points(self, blocks: list[dict[str, Any]] | None = None) -> int | None:
        """底部左侧的大号活跃度数字（全图 OCR 容易漏掉它，单独对小区域再 OCR 一次）。"""
        if blocks:
            for b in blocks:
                t = norm(b.get("text", ""))
                if re.fullmatch(r"\d{1,3}", t) and 1100 < b["cy"] < 1290 and b["cx"] < 700:
                    return int(t)
        # 实测：当前活跃度数字在 (约 535, 1237)，单独裁剪左下角识别更稳
        view = self.e.see(region=[300, 1150, 500, 200])
        for b in view["blocks"]:
            t = norm(b.get("text", ""))
            if re.fullmatch(r"\d{1,3}", t):
                return int(t)
        return None

    def read_claim_buttons(self, blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return find_all(blocks, "领取")

    # ------------------------------------------------------------------ 动作
    def dismiss_popups(self, max_rounds: int = 4) -> str:
        """关闭「获得/点击空白处继续」等弹窗，回到稳定界面。"""
        for _ in range(max_rounds):
            state, blocks, _ = self.look()
            if state == "reward_popup" or find(blocks, "点击空白处继续"):
                self.e.click(1280, 900, after=1.2)
                continue
            break
        return self.look()[0]

    def claim_all(self, max_rounds: int = 8) -> int:
        """在活跃度页领取所有可领的「领取」按钮。"""
        count = 0
        for _ in range(max_rounds):
            state, blocks, _ = self.look()
            if state not in ("guidebook_daily", "guidebook_weekly"):
                if state == "reward_popup" or find(blocks, "点击空白处继续"):
                    self.e.click(1280, 900, after=1.2)
                    continue
                break
            buttons = self.read_claim_buttons(blocks)
            if not buttons:
                break
            btn = buttons[0]
            self._say(f"领取 ({btn['cx']},{btn['cy']})")
            self.e.click(btn["cx"], btn["cy"], after=1.5)
            count += 1
            self.dismiss_popups(2)
        return count

    def claim_chests(self, points: int | None = None) -> int:
        """点击已达成的活跃度宝箱（20/40/60/80/100）。"""
        if points is None:
            state, blocks, _ = self.look()
            points = self.read_points(blocks) or 0
        thresholds = [20, 40, 60, 80, 100]
        # 宝箱位置：由里程碑数字推算（实测 20 分档宝箱中心约在 x=993, y=1280）
        xs = {20: 993, 40: 1352, 60: 1695, 80: 2036, 100: 2370}
        claimed = 0
        for t in thresholds:
            if points >= t:
                self.e.click(xs[t], 1280, after=1.2)
                state, blocks, _ = self.look()
                if state == "reward_popup" or find(blocks, "点击空白处继续"):
                    claimed += 1
                    self.e.click(1280, 900, after=1.0)
        return claimed

    # ------------------------------------------------------------------ 主流程
    def run_daily(self) -> dict[str, Any]:
        report: dict[str, Any] = {"log": self.log}
        state = self.dismiss_popups()
        report["start_state"] = state
        blocks = self.open_guidebook()
        if blocks is None:
            report["error"] = "无法打开索拉指南（F2）"
            report["state"] = self.look()[0]
            return report
        state, blocks, view = self.look()
        report["state_before"] = state
        rows = self.parse_rows(blocks)
        points = self.read_points(blocks)
        report["rows"] = [r.to_dict() for r in rows]
        report["points_before"] = points
        report["claim_buttons"] = [(b["cx"], b["cy"]) for b in self.read_claim_buttons(blocks)]

        # 1) 领取已有奖励
        report["claimed"] = self.claim_all()

        # 2) 宝箱
        state, blocks, _ = self.look()
        points_now = self.read_points(blocks) or 0
        report["chests_claimed"] = self.claim_chests(points_now)

        # 3) 返回大世界
        report["back_to_world"] = self.ensure_world()
        report["state_after"] = self.look()[0]
        return report
