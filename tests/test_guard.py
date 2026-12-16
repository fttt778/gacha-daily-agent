"""动作守卫单元测试（不触碰真实桌面：用假的 Eyes/Desk）。"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from gacha_agent.guard import ActionGuard, GuardError


class FakeDesk:
    def __init__(self):
        self.cursor = (100, 100)
        self.clicks = []
        self.keys = []
        self.change_on_action = False

    def foreground(self):
        return {"cursor": self.cursor, "window": {"title": "fake"}}

    def _bump(self):
        if self.change_on_action:
            self.n = getattr(self, "n", 0) + 1
            self.change_on_action = False

    def click(self, x, y, **kw):
        self.clicks.append((x, y))
        self._bump()
        return {"ok": True}

    def key(self, keys, hold=0.03):
        self.keys.append(keys)
        self._bump()
        return {"ok": True}

    def shot(self, path=None):
        n = getattr(self, "n", 0)
        img = Image.new("RGB", (64, 36), (n * 90 % 255, 0, 0))
        img.save(self.path)
        return {"path": str(self.path), "width": 64, "height": 36}


class FakeEyes:
    def __init__(self, tmp):
        self.desk = FakeDesk()
        self.desk.path = Path(tmp) / "shot.png"

    def see(self):
        s = self.desk.shot()
        return {"path": s["path"], "width": 64, "height": 36, "blocks": []}

    def shot(self, path=None):
        return self.desk.shot()

    def click(self, x, y, **kw):
        return self.desk.click(x, y, **kw)

    def key(self, keys, after=0.0, hold=0.03):
        return self.desk.key(keys, hold=hold)


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.eyes = FakeEyes(self.tmp.name)
        self.guard = ActionGuard(self.eyes, deadband_px=20)

    def tearDown(self):
        self.tmp.cleanup()

    def test_stale_envelope_rejected(self):
        self.guard.observe()
        with self.assertRaises(GuardError):
            self.guard.click(10, 10, envelope=999)

    def test_envelope_is_single_use(self):
        obs = self.guard.observe()
        self.guard.click(10, 10, envelope=obs["observation_id"])
        with self.assertRaises(GuardError):
            self.guard.click(10, 10, envelope=obs["observation_id"])

    def test_destructive_requires_confirm(self):
        obs = self.guard.observe()
        with self.assertRaises(GuardError):
            self.guard.click(10, 10, envelope=obs["observation_id"], label="购买")
        r = self.guard.click(10, 10, envelope=obs["observation_id"], label="购买", confirm=True)
        self.assertIn(r["verdict"], ("changed", "unchanged", "uncertain"))

    def test_takeover_pauses(self):
        self.guard.observe()
        self.eyes.desk.cursor = (500, 500)  # 真人移动了鼠标
        with self.assertRaises(GuardError):
            self.guard.click(10, 10, envelope=1)
        self.assertEqual(self.guard.state, "paused")
        self.guard.resume()
        self.assertEqual(self.guard.state, "running")

    def test_verdict_changed_between_frames(self):
        obs = self.guard.observe()
        self.eyes.desk.change_on_action = True  # 模拟动作真的改变了画面
        r = self.guard.click(10, 10, envelope=obs["observation_id"])
        self.assertEqual(r["verdict"], "changed")

    def test_verdict_unchanged_when_nothing_moves(self):
        obs = self.guard.observe()
        r = self.guard.click(10, 10, envelope=obs["observation_id"])
        self.assertEqual(r["verdict"], "unchanged")

    def test_stop_blocks_actions(self):
        self.guard.observe()
        self.guard.stop()
        with self.assertRaises(GuardError):
            self.guard.key("f2", envelope=1)


if __name__ == "__main__":
    unittest.main()
