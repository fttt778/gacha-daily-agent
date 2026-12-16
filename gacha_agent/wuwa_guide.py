"""鸣潮「索拉指南」日常的屏幕理解与执行（自研实现，不调用 ok-ww 任务）。

知识来源：ok-ww DailyTask 的界面结构与坐标规律（终端 → 索拉指南 → 活跃行迹），
执行完全走我们自己的 Eyes（高权限截图 + 独立 OCR + 真实键鼠）。

屏幕判据（来自 OCR 文本，不依赖固定分辨率）：
* 终端主菜单：出现「终端」+ 九宫格「活动/商城/共鸣者/索拉指南」
* 大世界：有坐标串/特征码/血量，没有「终端」
* 索拉指南-活跃度：出现「活跃行迹」或「活跃度」「周度游历」
* 活动页：出现「推荐活动」
"""

from __future__ import annotations

import re
import time
from typing import Any

from .see import Eyes, find, find_all, fmt, norm


# --------------------------------------------------------------------------- 屏幕状态
def classify(blocks: list[dict[str, Any]]) -> str:
    texts = [norm(b.get("text", "")) for b in blocks]
    joined = "|".join(texts)
    if "点击空白处继续" in joined or "获得" in texts:
        return "reward_popup"
    if "推荐活动" in joined:
        return "activity"
    if "终端" in texts or ("活动" in texts and "索拉指南" in joined and "商城" in joined):
        return "main_menu"
    if "活跃行迹" in joined or ("活跃度" in joined and "周度游历" in joined):
        return "guidebook_daily"
    if "周度游历" in joined and "活跃度" not in joined:
        return "guidebook_weekly"
    if "索拉指南" in joined and "活跃度" in joined:
        return "guidebook_daily"
    if "特征码" in joined or re.search(r"\d+/\d+", joined):
        return "world"
    return "unknown"


class WuwaGuide:
    def __init__(self, eyes: Eyes) -> None:
        self.e = eyes
        self.log: list[str] = []

    def _say(self, msg: str) -> None:
        self.log.append(msg)
        print(f"[wuwa] {msg}", flush=True)

    # ------------------------------------------------------------------ 观察
    def look(self) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
        view = self.e.see()
        blocks = view["blocks"]
        return classify(blocks), blocks, view

    # ------------------------------------------------------------------ 导航
    def ensure_world(self, timeout: float = 20.0) -> bool:
        """回到大世界：面板/终端逐层 ESC 退回。"""
        deadline = time.time() + timeout
        while time.time() < deadline:
            state, blocks, _ = self.look()
            if state == "world":
                return True
            self._say(f"当前 {state}，按 ESC 返回")
            self.e.key("esc", after=1.6)
        return self.look()[0] == "world"

    def open_guidebook(self, timeout: float = 12.0) -> list[dict[str, Any]] | None:
        """大世界按 F2 打开索拉指南（活跃行迹）。"""
        self.ensure_world()
        self.e.key("f2", after=2.5)
        deadline = time.time() + timeout
        while time.time() < deadline:
            state, blocks, _ = self.look()
            if state in ("guidebook_daily", "guidebook_weekly"):
                if state == "guidebook_weekly":
                    tab = find(blocks, "活跃度")
                    if tab:
                        self.e.click(tab["cx"], tab["cy"], after=1.2)
                return blocks
            time.sleep(0.8)
        return None

    # ------------------------------------------------------------------ 日常
    def read_daily(self, blocks: list[dict[str, Any]]) -> dict[str, Any]:
        """解析活跃度页：任务行、可领取项、进度数字。"""
        texts = [b.get("text", "") for b in blocks]
        joined = "\n".join(texts)
        claim_buttons = find_all(blocks, "领取")
        progress = None
        m = re.search(r"(\d+)\s*/\s*180", joined)
        if m:
            progress = int(m.group(1))
        return {
            "claim_buttons": claim_buttons,
            "stamina_progress": progress,
        }

    def open_mail(self) -> bool:
        """领取邮件：大世界底部信封 → 一键领取。"""
        self.ensure_world()
        self.e.click(1638, 1368, after=1.5)  # 大世界右下信封图标附近（ok-ww: 0.64, 0.95）
        state, blocks, _ = self.look()
        hit = find(blocks, "一键领取") or find(blocks, "全部领取") or find(blocks, "领取")
        if hit:
            self.e.click(hit["cx"], hit["cy"], after=1.5)
            return True
        return False


def describe(blocks: list[dict[str, Any]], limit: int = 30) -> str:
    return "\n".join(fmt(blocks).splitlines()[:limit])
