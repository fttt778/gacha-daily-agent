"""联机集成测试：需要两个引擎的 MCP 服务已在本机运行（gacha-agent start all）。

引擎不在线时自动跳过。只做只读调用，不会操作游戏。
"""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from gacha_agent.config import Config
from gacha_agent.okww import OkWwAdapter
from gacha_agent.zzz import ZzzAdapter

ROOT = Path(__file__).resolve().parent.parent


class LiveEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = Config.load(ROOT)
        cls.okww = OkWwAdapter(cls.cfg)
        cls.zzz = ZzzAdapter(cls.cfg)

    def test_okww_alive_and_registers_tasks(self):
        if not self.okww.is_alive():
            self.skipTest("ok-ww MCP 服务未运行")
        tools = self.okww.tools()
        for expected in ("list_tasks", "run_code", "get_run_status", "screenshot"):
            self.assertIn(expected, tools)
        tasks = self.okww.list_tasks()
        ids = {t["task_id"] for t in tasks}
        self.assertIn("src.task.DailyTask.DailyTask", ids)
        self.assertGreaterEqual(len(tasks), 10)

    def test_okww_zh_cn_activity_tasks_registered(self):
        if not self.okww.is_alive():
            self.skipTest("ok-ww MCP 服务未运行")
        ids = {t["task_id"] for t in self.okww.list_tasks()}
        # 用 zh_CN 包装配置启动时才会注册的简中任务
        self.assertIn("src.task.GalGameTask.GalGameTask", ids)
        self.assertIn("src.task.RahaiBlocksTask.RahaiBlocksTask", ids)

    def test_zzz_alive_and_lists_apps(self):
        if not self.zzz.is_alive():
            self.skipTest("zzz-od 后端未运行")
        tools = self.zzz.tools()
        for expected in ("list_applications", "run_standalone_app", "get_run_status", "analyze_screen"):
            self.assertIn(expected, tools)
        apps = self.zzz.list_apps_compact()
        ids = {a["app_id"] for a in apps}
        self.assertTrue({"coffee", "charge_plan", "notorious_hunt", "lost_void"} <= ids)

    def test_zzz_offline_ocr_roundtrip(self):
        if not self.zzz.is_alive():
            self.skipTest("zzz-od 后端未运行")
        fixture = self.cfg.project_root / "tests" / "fixtures" / "event_ocr.png"
        if not fixture.is_file():
            self.skipTest("缺少 OCR 样例图")
        data = self.zzz.analyze_screen(screenshot=str(fixture))
        self.assertTrue(data.get("success"), data)
        texts = " ".join(item.get("text", "") for item in data.get("ocr_texts", []))
        self.assertIn("限时活动", texts)

    def test_cli_doctor_exit_zero(self):
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT)
        env["PYTHONIOENCODING"] = "utf-8"
        proc = subprocess.run(
            [sys.executable, "-m", "gacha_agent.cli", "doctor"],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        if not (self.okww.is_alive() or self.zzz.is_alive()):
            self.skipTest("两个引擎都不在线")
        self.assertEqual(proc.returncode, 0, proc.stderr[-500:])
        report = json.loads(proc.stdout)
        self.assertTrue(report["engines"]["ok-ww"]["alive"] or report["engines"]["zzz-od"]["alive"])


if __name__ == "__main__":
    unittest.main()
