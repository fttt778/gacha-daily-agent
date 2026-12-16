"""动作守卫：吸收 DeskDive 的四个设计，让 agent 的每次操作都可验证、可中止、可接管。

1. 观察信封（envelope）：每次 observe() 生成 observation_id；act() 必须带上它，
   动作执行后信封作废，过期信封会被拒绝（防止基于旧画面的误点）。
2. 动作后校验（verdict）：动作前后各截一帧、对 ROI 做像素差分，给出
   changed / unchanged / uncertain（对应 DeskDive 的 verified / uncertain）。
3. 用户接管检测（deadband）：每次动作前检查鼠标是否被真人移动过（偏离我们上次
   停下的位置超过 deadband），若检测到接管立即进入 paused，后续动作被拒绝。
4. 破坏性操作闸门（destructive gate）：不可逆动作（花货币、购买、分解、强化消耗）
   必须带 confirm=True，且只能由操作者显式确认后传入；守卫自身不会自动放行。

它只依赖 Eyes（高权限截图 + 独立 OCR + 真实键鼠）。
"""

from __future__ import annotations

import time
from typing import Any, Callable

from .see import Eyes

# 会改动物品/货币的关键词：命中时动作被视为破坏性，需要显式 confirm
DESTRUCTIVE_KEYWORDS = ("购买", "确认购买", "兑换", "分解", "拆解", "强化", "合成", "出售", "消耗", "充值")


class GuardError(RuntimeError):
    pass


class ActionGuard:
    def __init__(self, eyes: Eyes, deadband_px: int = 60) -> None:
        self.e = eyes
        self.deadband_px = deadband_px
        self.state = "running"  # running | paused | stopped
        self._obs_id = 0
        self._active_obs: int | None = None
        self._before: bytes | None = None
        self._before_path: str | None = None
        self._last_cursor: tuple[int, int] | None = None
        self.log: list[dict[str, Any]] = []

    # ------------------------------------------------------------------ 观察
    def observe(self) -> dict[str, Any]:
        view = self.e.see()
        self._obs_id += 1
        self._active_obs = self._obs_id
        self._before = self._fingerprint(view["path"])
        self._before_path = view["path"]
        self._last_cursor = tuple(self.e.desk.foreground().get("cursor", (0, 0)))
        return {
            "observation_id": self._obs_id,
            "path": view["path"],
            "width": view["width"],
            "height": view["height"],
            "blocks": view["blocks"],
        }

    def _fingerprint(self, path: str) -> bytes:
        """把截图缩成 64x36 灰度字节，作为画面指纹（用于动作前后差分）。"""
        from PIL import Image

        img = Image.open(path).convert("L").resize((64, 36))
        return img.tobytes()

    # ------------------------------------------------------------------ 接管检测
    def check_takeover(self) -> bool:
        """如果鼠标被真人移走（偏离上次位置超过 deadband），暂停并返回 True。"""
        if self.state != "running" or self._last_cursor is None:
            return self.state == "paused"
        cur = tuple(self.e.desk.foreground().get("cursor", (0, 0)))
        dx = cur[0] - self._last_cursor[0]
        dy = cur[1] - self._last_cursor[1]
        if dx * dx + dy * dy > self.deadband_px * self.deadband_px:
            self.state = "paused"
            self.log.append({"event": "takeover", "cursor": cur, "expected": self._last_cursor})
            return True
        return False

    def resume(self) -> None:
        self.state = "running"
        self._last_cursor = None

    def stop(self) -> None:
        self.state = "stopped"

    # ------------------------------------------------------------------ 动作
    def _require(self, envelope: int | None) -> None:
        if self.state != "running":
            raise GuardError(f"会话状态为 {self.state}，动作被拒绝（先 resume 或重新开始）")
        if envelope is None or envelope != self._active_obs:
            raise GuardError(f"观察信封已过期：需要 {self._active_obs}，收到 {envelope}（请重新 observe）")
        if self.check_takeover():
            raise GuardError("检测到用户接管（鼠标移动超过 deadband），已暂停")

    def click(self, x: int, y: int, envelope: int | None, *, confirm: bool = False,
              label: str = "", **kw: Any) -> dict[str, Any]:
        self._require(envelope)
        if label and any(k in label for k in DESTRUCTIVE_KEYWORDS) and not confirm:
            raise GuardError(f"「{label}」是破坏性操作，需要操作者显式 confirm=True 才会执行")
        self.e.click(x, y, **kw)
        return self._verify(envelope, label or f"click({x},{y})")

    def key(self, keys: str, envelope: int | None, *, confirm: bool = False,
            label: str = "", after: float = 0.6, hold: float = 0.04) -> dict[str, Any]:
        self._require(envelope)
        if label and any(k in label for k in DESTRUCTIVE_KEYWORDS) and not confirm:
            raise GuardError(f"「{label}」是破坏性操作，需要操作者显式 confirm=True 才会执行")
        self.e.key(keys, after=after, hold=hold)
        return self._verify(envelope, label or f"key({keys})")

    # ------------------------------------------------------------------ 校验
    def _verify(self, envelope: int, label: str) -> dict[str, Any]:
        view = self.e.shot()
        after = self._fingerprint(view["path"])
        changed_ratio = 0.0
        if self._before is not None and len(self._before) == len(after):
            diff = sum(1 for a, b in zip(self._before, after) if abs(a - b) > 12)
            changed_ratio = diff / len(after)
        if changed_ratio >= 0.02:
            verdict = "changed"
        elif changed_ratio == 0.0:
            verdict = "unchanged"
        else:
            verdict = "uncertain"
        self._active_obs = None  # 信封一次性使用
        self._before = after
        self._last_cursor = tuple(self.e.desk.foreground().get("cursor", (0, 0)))
        record = {
            "envelope": envelope,
            "label": label,
            "verdict": verdict,
            "changed_ratio": round(changed_ratio, 4),
            "shot": view["path"],
            "time": time.strftime("%H:%M:%S"),
        }
        self.log.append(record)
        return record

    def status(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "active_observation": self._active_obs,
            "observations": self._obs_id,
            "actions": [x for x in self.log if "verdict" in x][-10:],
        }
