import datetime as dt
import json
import unittest
from pathlib import Path

from gacha_agent.config import Config
from gacha_agent.planner import (
    build_daily_plan,
    classify_event_text,
    extract_event_names,
    plan_events,
)
from gacha_agent.state import StateStore, today_str


def make_cfg(tmp: Path) -> Config:
    cfg = Config.load()
    cfg.state_dir = tmp / "state"
    return cfg


class DailyPlanTests(unittest.TestCase):
    def test_tuesday_has_no_weekly(self):
        cfg = make_cfg(Path(__file__).parent)
        plan = build_daily_plan(cfg, now=dt.datetime(2026, 12, 16, 12, 0))
        self.assertEqual(plan.weekday, 2)
        kinds = {s.kind for s in plan.steps}
        self.assertEqual(kinds, {"daily"})
        keys = {s.key for s in plan.steps}
        self.assertIn("src.task.DailyTask.DailyTask", keys)
        self.assertIn("coffee", keys)
        self.assertIn("charge_plan", keys)
        # 破坏性操作默认跳过
        self.assertFalse(any(s.key in ("drive_disc_dismantle", "MergeEchoTask") for s in plan.steps))
        self.assertTrue(any("drive_disc_dismantle" in s["key"] for s in plan.skipped))

    def test_monday_includes_weekly(self):
        cfg = make_cfg(Path(__file__).parent)
        plan = build_daily_plan(cfg, now=dt.datetime(2026, 12, 14, 12, 0))
        self.assertEqual(plan.weekday, 0)
        weekly = {s.key for s in plan.steps if s.kind == "weekly"}
        self.assertIn("src.task.GardenTask.GardenTask", weekly)
        self.assertIn("notorious_hunt", weekly)
        self.assertIn("lost_void", weekly)

    def test_single_game_filter(self):
        cfg = make_cfg(Path(__file__).parent)
        plan = build_daily_plan(cfg, games=["wuwa"], now=dt.datetime(2026, 12, 16))
        self.assertTrue(all(s.game == "wuwa" for s in plan.steps))


class EventClassificationTests(unittest.TestCase):
    def setUp(self):
        self.cfg = make_cfg(Path(__file__).parent)

    def test_wuwa_galgame_maps_to_engine_task(self):
        text = "限时活动 「第二索拉：未名之梦」 模拟养成 校园生活 限时奖励 0/14"
        matches = classify_event_text("wuwa", text, self.cfg)
        ids = [m.archetype_id for m in matches]
        self.assertIn("simulation_raising", ids)
        sim = [m for m in matches if m.archetype_id == "simulation_raising"][0]
        self.assertEqual(sim.engine_task, "GalGameTask")

    def test_wuwa_puzzle_maps_to_engine_task(self):
        text = "拉海洛方块·逆转 休闲活动 进行中 2/5"
        result = plan_events("wuwa", text, self.cfg)
        self.assertEqual(result["steps"][0]["key"], "src.task.RahaiBlocksTask.RahaiBlocksTask")

    def test_wuwa_combat_event_goes_manual(self):
        text = "梦野寻奇 战斗活动 探索荒寂梦野"
        result = plan_events("wuwa", text, self.cfg)
        self.assertEqual(result["steps"], [])
        self.assertTrue(any(m["archetype_id"] == "combat_challenge" for m in result["manual"]))

    def test_zzz_referral_is_classified(self):
        text = "回归丽都 梦现新生 邀请好友回归"
        matches = classify_event_text("zzz", text, self.cfg)
        self.assertIn("referral_promo", [m.archetype_id for m in matches])

    def test_extract_event_names_from_brackets(self):
        names = extract_event_names("wuwa", "【版本活动】：[第二索拉：未名之梦] 与 「梦野寻奇」", self.cfg)
        self.assertIn("梦野寻奇", names)

    def test_extract_event_names_from_bare_lines(self):
        names = extract_event_names("wuwa", "限时活动\n梦野寻奇\n剩余 5 天", self.cfg)
        self.assertIn("梦野寻奇", names)


class StateStoreTests(unittest.TestCase):
    def test_record_and_idempotency(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            store = StateStore(tmp)
            self.assertFalse(store.is_done("wuwa", "src.task.DailyTask.DailyTask"))
            store.record("wuwa", "src.task.DailyTask.DailyTask", "success", "ok")
            self.assertTrue(store.is_done("wuwa", "src.task.DailyTask.DailyTask"))
            # 重新加载仍能读到
            store2 = StateStore(tmp)
            self.assertTrue(store2.is_done("wuwa", "src.task.DailyTask.DailyTask", today_str()))
            summary = store2.day_summary()
            self.assertEqual(summary["wuwa"]["src.task.DailyTask.DailyTask"]["status"], "success")


if __name__ == "__main__":
    unittest.main()
