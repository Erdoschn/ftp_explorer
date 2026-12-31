# 模块职责：设置模块测试：验证默认值、持久化和不同设置项合并保存时互不覆盖。
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ftp_explorer import preferences


class PreferenceTests(unittest.TestCase):
    # 职责说明：回归测试：验证 passive mode defaults to enabled 场景下的预期行为。
    def test_passive_mode_defaults_to_enabled(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with patch.object(preferences, "ROOT", root), patch.object(preferences, "SETTINGS", root / "settings.json"):
                self.assertTrue(preferences.passive_mode_enabled())

    # 职责说明：回归测试：验证 developer mode defaults to disabled 场景下的预期行为。
    def test_developer_mode_defaults_to_disabled(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with patch.object(preferences, "ROOT", root), patch.object(preferences, "SETTINGS", root / "settings.json"):
                self.assertFalse(preferences.developer_mode_enabled())

    # 职责说明：回归测试：验证 transfer mode persists without overwriting other preferences 场景下的预期行为。
    def test_transfer_mode_persists_without_overwriting_other_preferences(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            settings = root / "settings.json"
            with patch.object(preferences, "ROOT", root), patch.object(preferences, "SETTINGS", settings):
                preferences.save_preferences({"developer_mode": True})
                preferences.save_passive_mode(False)
                self.assertFalse(preferences.passive_mode_enabled())
                data = json.loads(settings.read_text(encoding="utf-8"))
                self.assertTrue(data["developer_mode"])
                preferences.save_passive_mode(True)
                self.assertTrue(preferences.passive_mode_enabled())


if __name__ == "__main__":
    unittest.main()
