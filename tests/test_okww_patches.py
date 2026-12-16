"""ok-ww GalGameTask 本地补丁模块的单元测试（临时目录，不触碰真实引擎）。"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from gacha_agent import okww_patches


def _synthetic_file() -> str:
    """把 8 个补丁的锚点拼成一个假源码文件：每个 old 恰好出现一次。"""
    return "\n# ---\n".join(p["old"] for p in okww_patches.PATCHES)


class OkwwPatchesTest(unittest.TestCase):
    def test_status_pending_on_original(self):
        with TemporaryDirectory() as tmp:
            path = okww_patches.target_path(tmp)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(_synthetic_file(), encoding="utf-8")
            st = okww_patches.status(tmp)
            self.assertEqual(st["applied"], 0)
            self.assertEqual(st["total"], len(okww_patches.PATCHES))
            self.assertTrue(all(p["state"] == "pending" for p in st["patches"]))

    def test_apply_is_idempotent_and_backs_up(self):
        with TemporaryDirectory() as tmp:
            path = okww_patches.target_path(tmp)
            path.parent.mkdir(parents=True, exist_ok=True)
            original = _synthetic_file()
            path.write_text(original, encoding="utf-8")

            first = okww_patches.apply(tmp)
            self.assertEqual(len(first["applied"]), len(okww_patches.PATCHES))
            self.assertEqual(first["failed"], [])
            self.assertTrue(Path(first["backup"]).is_file())
            self.assertEqual(Path(first["backup"]).read_text(encoding="utf-8"), original)
            self.assertEqual(okww_patches.status(tmp)["applied"], len(okww_patches.PATCHES))

            second = okww_patches.apply(tmp)
            self.assertEqual(second["applied"], [])
            self.assertEqual(len(second["already"]), len(okww_patches.PATCHES))
            # 备份不被第二次应用覆盖
            self.assertEqual(Path(second["backup"] or first["backup"]).read_text(encoding="utf-8"), original)

    def test_check_only_does_not_write(self):
        with TemporaryDirectory() as tmp:
            path = okww_patches.target_path(tmp)
            path.parent.mkdir(parents=True, exist_ok=True)
            original = _synthetic_file()
            path.write_text(original, encoding="utf-8")
            report = okww_patches.apply(tmp, check_only=True)
            self.assertEqual(len(report["applied"]), len(okww_patches.PATCHES))
            self.assertEqual(path.read_text(encoding="utf-8"), original)

    def test_missing_file_reports_error(self):
        with TemporaryDirectory() as tmp:
            report = okww_patches.apply(tmp)
            self.assertIn("error", report)
            self.assertFalse(okww_patches.status(tmp)["exists"])


if __name__ == "__main__":
    unittest.main()
