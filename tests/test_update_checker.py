# 模块职责：更新服务测试：模拟 GitHub 响应与下载过程，验证版本判断和更新文件校验。
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ftp_explorer import update_checker


class UpdateCheckerSecurityTests(unittest.TestCase):
    # 测试目的：覆盖 update helper resets pyinstaller environment for fresh processes 的预期结果。
    def test_update_helper_resets_pyinstaller_environment_for_fresh_processes(self):
        script = update_checker._update_helper_script()
        reset = "$env:PYINSTALLER_RESET_ENVIRONMENT = '1'"
        self.assertIn(reset, script)
        self.assertLess(script.index(reset), script.index("Start-Process -FilePath $DownloadedExe"))
        self.assertLess(script.index(reset), script.index("Start-Process -FilePath $InstalledExe"))
        self.assertIn("WaitForExit(60000)", script)
        self.assertIn("[System.IO.File]::Replace($staged, $InstalledExe, $backup, $true)", script)
        self.assertIn("Get-Sha256 $InstalledExe", script)
        self.assertIn("12 attempts", script)
        self.assertIn("Previous executable restored from rollback copy.", script)

    # 测试目的：覆盖 developer mode preference is persisted without overwriting other settings 的预期结果。
    def test_developer_mode_preference_is_persisted_without_overwriting_other_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with patch.object(update_checker, "ROOT", root), patch.object(update_checker, "SETTINGS", root / "settings.json"):
                update_checker.save_update_snooze()
                update_checker.save_developer_mode(True)
                self.assertTrue(update_checker.developer_mode_enabled())
                data = json.loads((root / "settings.json").read_text(encoding="utf-8"))
                self.assertIn("update_snoozed_until", data)
                update_checker.save_developer_mode(False)
                self.assertFalse(update_checker.developer_mode_enabled())

    # 测试目的：覆盖 version parser rejects path like tags 的预期结果。
    def test_version_parser_rejects_path_like_tags(self):
        self.assertEqual(update_checker._version("0.3.0"), (0, 3, 0))
        self.assertEqual(update_checker._version("../../evil"), (0,))

    @patch("ftp_explorer.update_checker._settings", return_value={"update_snoozed_until": 9999999999})
    @patch("ftp_explorer.update_checker.urllib.request.urlopen")
    def test_manual_check_ignores_snooze(self, urlopen, _settings):
        response = unittest.mock.MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({"tag_name": "v0.3.0"}).encode()
        urlopen.return_value = response
        with patch.object(update_checker, "__version__", "0.2.0"):
            release = update_checker.check_latest_release(force=True)
        self.assertEqual(release["version"], "0.3.0")

    @patch("ftp_explorer.update_checker._settings", return_value={})
    @patch("ftp_explorer.update_checker.urllib.request.urlopen")
    def test_release_without_sha256_digest_is_not_auto_installed(self, urlopen, _settings):
        payload = {
            "tag_name": "v9.9.9",
            "html_url": "https://github.com/Erdoschn/ftp_explorer/releases/tag/v9.9.9",
            "assets": [{
                "name": "FTPExplorer.exe",
                "browser_download_url": "https://github.com/Erdoschn/ftp_explorer/releases/download/v9.9.9/FTPExplorer.exe",
                "digest": None,
            }],
        }
        response = unittest.mock.MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
        urlopen.return_value = response
        release = update_checker.check_latest_release()
        self.assertIsNone(release["asset_url"])
        self.assertIsNone(release["digest"])

    @patch("ftp_explorer.update_checker.sys")
    def test_download_rejects_missing_digest_before_network(self, mock_sys):
        mock_sys.frozen = True
        with patch("ftp_explorer.update_checker.urllib.request.urlopen") as urlopen:
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                update_checker.download_and_launch({
                    "version": "0.3.0",
                    "asset_url": "https://github.com/Erdoschn/ftp_explorer/releases/download/v0.3.0/FTPExplorer.exe",
                })
            urlopen.assert_not_called()

    @patch("ftp_explorer.update_checker.sys")
    def test_download_rejects_unsafe_version(self, mock_sys):
        mock_sys.frozen = True
        with self.assertRaisesRegex(ValueError, "version"):
            update_checker.download_and_launch({
                "version": "../outside",
                "asset_url": "https://github.com/Erdoschn/ftp_explorer/releases/download/v0.3.0/FTPExplorer.exe",
                "digest": "sha256:" + ("0" * 64),
            })


if __name__ == "__main__":
    unittest.main()
