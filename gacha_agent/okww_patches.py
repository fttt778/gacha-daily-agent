"""ok-ww 本地补丁：给已安装引擎的 GalGameTask 打上实测需要的修正。

背景（2026-12-16 实测「第二索拉：未名之梦」）：
ok-ww v3.8.31 的 GalGameTask 在本机（2560x1440、简中）能跑完学期并拿满限时奖励，
但中途有 8 处界面/OCR 细节会让任务停下（属性提升弹窗被「倍速播放」分支吞掉、
学院手册页不认、学生证页不认、地图左下角属性面板被误判成地图事件、
属性检定要点两次才生效、繁体「特別委托」识别不了、日程页右下角按钮文字是活动名等）。

本模块把这 8 处修正做成幂等的文本补丁：重复执行安全，先备份原文件到
`GalGameTask.py.bak`，每个补丁独立校验锚点（锚点命中数必须为 1）。
`python -m gacha_agent.cli patch ok-ww --check` 只检查不写入。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .config import Config

TARGET_FILE = Path("src/task/GalGameTask.py")

# 每个补丁：id / title / old（引擎原文，必须唯一命中）/ new（替换后文本）
PATCHES: list[dict[str, str]] = [
    {
        "id": "student_id_resume",
        "title": "学生证页面也算可恢复状态（_resume_state）",
        "old": '            or self._label(boxes, "课题清单", (0, 0, .2, .12), contains=True)\n'
               '            or self._label(boxes, "档案管理", (0, 0, .2, .12), contains=True)\n',
        "new": '            or self._label(boxes, "课题清单", (0, 0, .2, .12), contains=True)\n'
               '            or self._label(boxes, "学生证", (0, 0, .3, .2), contains=True)\n'
               '            or self._label(boxes, "档案管理", (0, 0, .2, .12), contains=True)\n',
    },
    {
        "id": "commission_traditional",
        "title": "特别委托：兼容 OCR 的繁体「特別委托」",
        "old": '        if self._label(boxes, "特别委托", (.3, .13, .5, .24)):\n'
               '            return self._label(boxes, "接取委托", (.5, .85, .8, .97))\n',
        "new": '        if self._label(boxes, "特别委托", (.3, .13, .5, .24)) or self._label(boxes, "特別委托", (.3, .13, .5, .24)):\n'
               '            return self._label(boxes, "接取委托", (.5, .85, .8, .97))\n',
    },
    {
        "id": "map_marker_skip_stats",
        "title": "地图红点匹配跳过左下角属性面板（人气/知识等）",
        "old": '                if tx / self.width > .71 and ty / self.height < .36:\n'
               '                    continue\n'
               '                if any(word in box.name for word in ("阶段目标", "距离", "还有")):\n',
        "new": '                if tx / self.width > .71 and ty / self.height < .36:\n'
               '                    continue\n'
               '                if tx / self.width < .21 and ty / self.height > .58:\n'
               '                    continue\n'
               '                if any(word in box.name for word in ("阶段目标", "距离", "还有")):\n',
    },
    {
        "id": "attribute_up_popup",
        "title": "属性提升弹窗优先点「确定」（不被倍速播放分支吞掉）",
        "old": '        if self._label(boxes, "本次共获取", (.5, .2, .95, .98), contains=True):\n'
               '            self.click(.954, .068, after_sleep=.7)\n'
               '            return True\n'
               '        if self._label(boxes, "故事结局", (.14, .05, .86, .65), contains=True):\n',
        "new": '        if self._label(boxes, "本次共获取", (.5, .2, .95, .98), contains=True):\n'
               '            self.click(.954, .068, after_sleep=.7)\n'
               '            return True\n'
               '        if self._label(boxes, "属性提升", (.35, .26, .65, .39)) and (\n'
               '                confirm := self._label(boxes, "确定", (.32, .69, .72, .96))):\n'
               '            self.click(confirm, after_sleep=.65)\n'
               '            return True\n'
               '        if self._label(boxes, "故事结局", (.14, .05, .86, .65), contains=True):\n',
    },
    {
        "id": "attribute_check_two_step",
        "title": "属性检定：先点选项看成功率，再点一次确认，最后点「完成」",
        "old": '        if option := self._attribute_check(boxes):\n'
               '            self.click(option, after_sleep=.75)\n'
               '            return True\n',
        "new": '        if option := self._attribute_check(boxes):\n'
               '            self.click(option, after_sleep=.85)\n'
               '            after = self._read()\n'
               '            if self._label(after, "成功率", (0.8, 0.1, 1, 0.2), contains=True):\n'
               '                self.click(option, after_sleep=.85)\n'
               '                after = self._read()\n'
               '            done = self._label(after, "完成", (.4, .8, .6, .9))\n'
               '            if done:\n'
               '                self.click(done, after_sleep=.65)\n'
               '            return True\n',
    },
    {
        "id": "handbook_close",
        "title": "学院手册（含档案存储/退出游戏按钮）也能领奖并关闭",
        "old": '        if self._settings(boxes):\n'
               '            self._collect_rewards(boxes, self._settings)\n'
               '            for _ in range(3):\n'
               '                self.click(.954, .067, after_sleep=.8)\n'
               '                if self.wait_until(lambda: not self._settings(self._read()), time_out=2):\n'
               '                    return True\n'
               '            raise RuntimeError("无法关闭学院手册。")\n',
        "new": '        if self._settings(boxes) or self._label(boxes, "档案存储", (.2, .75, .45, .95)) or self._label(boxes, "退出游戏", (.52, .81, .71, .94)):\n'
               '            parent = lambda b: bool(self._settings(b) or self._label(b, "档案存储", (.2, .75, .45, .95)) or self._label(b, "退出游戏", (.52, .81, .71, .94)))\n'
               '            if self._label(boxes, "限时奖励", (0, .42, .2, .9)) or self._label(boxes, "常驻奖励", (0, .42, .2, .9)):\n'
               '                self._collect_rewards(boxes, parent)\n'
               '            for _ in range(3):\n'
               '                self.click(.954, .067, after_sleep=.8)\n'
               '                if self.wait_until(lambda: not parent(self._read()), time_out=2):\n'
               '                    return True\n'
               '            raise RuntimeError("无法关闭学院手册。")\n',
    },
    {
        "id": "student_id_close",
        "title": "学生证/角色档案页面点右上角关闭",
        "old": '        if self._label(boxes, "角色档案", (0, 0, .2, .12), contains=True):\n'
               '            self.click(.954, .067, after_sleep=.65)\n'
               '            return True\n',
        "new": '        if self._label(boxes, "角色档案", (0, 0, .2, .12), contains=True) or self._label(boxes, "学生证", (0, 0, .3, .2), contains=True):\n'
               '            self.click(.954, .067, after_sleep=.65)\n'
               '            return True\n',
    },
    {
        "id": "outing_event_click",
        "title": "日程页右下角按钮文字是活动名时也要点进去",
        "old": '        if outing:\n'
               '            self.click(.908, .919, after_sleep=.75)\n'
               '            return True\n',
        "new": '        if outing or event:\n'
               '            self.click(.908, .919, after_sleep=.75)\n'
               '            return True\n',
    },
]


def target_path(working_dir: Path | str | None = None) -> Path:
    working = Path(working_dir) if working_dir else Config.load().okww_working_dir
    return Path(working) / TARGET_FILE


def status(working_dir: Path | str | None = None) -> dict[str, Any]:
    """只读检查：每个补丁是已应用 / 待应用 / 锚点不匹配。"""
    path = target_path(working_dir)
    info: dict[str, Any] = {"file": str(path), "exists": path.is_file(), "patches": []}
    if not path.is_file():
        return info
    text = path.read_text(encoding="utf-8")
    for p in PATCHES:
        if p["new"] in text:
            state = "applied"
        elif text.count(p["old"]) == 1:
            state = "pending"
        elif p["old"] in text:
            state = "ambiguous"
        else:
            state = "anchor-missing"
        info["patches"].append({"id": p["id"], "title": p["title"], "state": state})
    info["applied"] = sum(1 for x in info["patches"] if x["state"] == "applied")
    info["total"] = len(PATCHES)
    return info


def apply(working_dir: Path | str | None = None, check_only: bool = False) -> dict[str, Any]:
    """应用补丁（幂等）。返回 {applied, already, failed, backup, ...}。"""
    path = target_path(working_dir)
    report: dict[str, Any] = {
        "file": str(path),
        "check_only": check_only,
        "applied": [],
        "already": [],
        "failed": [],
        "backup": None,
    }
    if not path.is_file():
        report["error"] = "找不到 ok-ww 的 GalGameTask.py，确认 ok-ww 已安装"
        return report

    original = path.read_text(encoding="utf-8")
    text = original
    for p in PATCHES:
        if p["new"] in text:
            report["already"].append(p["id"])
            continue
        count = text.count(p["old"])
        if count != 1:
            report["failed"].append({"id": p["id"], "reason": f"anchor count {count}"})
            continue
        text = text.replace(p["old"], p["new"])
        report["applied"].append(p["id"])

    if report["applied"] and not check_only:
        backup = path.with_name(path.name + ".bak")
        if not backup.exists():
            backup.write_text(original, encoding="utf-8")
        report["backup"] = str(backup)
        path.write_text(text, encoding="utf-8")
    return report


if __name__ == "__main__":  # pragma: no cover - 调试入口
    import json
    import sys

    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(json.dumps(status(), ensure_ascii=False, indent=2))
