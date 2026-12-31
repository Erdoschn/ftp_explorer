"""Regression tests for asynchronous UI event ownership."""

# 模块职责：主界面事件测试：验证后台事件与 UI 状态之间的协调规则，避免非 FTP 事件误改 FTP 忙碌状态。
import queue
import unittest
from unittest.mock import Mock, patch

from ftp_explorer.app import FTPExplorerApp


class AppEventOwnershipTests(unittest.TestCase):
    """Update-service events must not unlock an active FTP operation."""

    # 职责说明：内部辅助函数：封装 make app 相关处理，供本模块其他流程调用。
    def make_app(self, event):
        app = FTPExplorerApp.__new__(FTPExplorerApp)
        app.events = queue.Queue()
        app.events.put(event)
        app.busy = True
        app._connecting = False
        app._queue_active_task = None
        app.root = Mock()
        app._update_status = Mock()
        app.tr = lambda key, *args: key
        return app

    # 职责说明：回归测试：验证 download cancel error is handled as cancellation 场景下的预期行为。
    def test_download_cancel_error_is_handled_as_cancellation(self):
        from ftp_explorer.ftp_client import DownloadCancelled
        app = self.make_app(("error", DownloadCancelled("cancelled"), None))
        app._queue_active_task = {"status": "canceling"}
        app._hide_download_progress = Mock()
        app._refresh_download_manager = Mock()
        app._start_next_download = Mock()
        app.log = Mock()
        app.status_error = True
        app._update_status = Mock()

        app._process_events()

        self.assertIsNone(app._queue_active_task)
        app.log.assert_called_once()
        app._start_next_download.assert_called_once()
        self.assertFalse(app.status_error)

    @patch("ftp_explorer.app.messagebox.showinfo")
    def test_manual_no_update_result_preserves_ftp_busy_state(self, _showinfo):
        app = self.make_app(("update_check_none", None, None))

        app._process_events()

        self.assertTrue(app.busy)
        app._update_status.assert_not_called()
        app.root.after.assert_called_once()

    @patch("ftp_explorer.app.messagebox.showerror")
    def test_update_download_error_preserves_ftp_busy_state(self, _showerror):
        app = self.make_app(("update_error", RuntimeError("network unavailable"), None))

        app._process_events()

        self.assertTrue(app.busy)
        app._update_status.assert_not_called()
        _showerror.assert_called_once()

class ModifiedColumnInitialSortTests(unittest.TestCase):
    """The first click on Modified sorts newest-first."""

    # 职责说明：回归测试：验证 first modified click uses descending timestamp order 场景下的预期行为。
    def test_first_modified_click_uses_descending_timestamp_order(self):
        app = FTPExplorerApp.__new__(FTPExplorerApp)
        app.sort_column = None
        app.sort_ascending = True
        app.entries = [
            {"name": "older.txt", "modified": "20240101000000"},
            {"name": "newer.txt", "modified": "20250101000000"},
        ]
        app.tree = Mock()
        app._render_entries = Mock()
        app._update_sort_headings = Mock()
        app.tr = lambda key, *args: key
        app.log = Mock()

        app.sort_by_column("modified")

        self.assertFalse(app.sort_ascending)
        self.assertEqual(
            [item["name"] for item in app._render_entries.call_args.args[0]],
            ["newer.txt", "older.txt"],
        )


class DeveloperLogVisibilityTests(unittest.TestCase):
    # 职责说明：回归测试：验证 log panel is reserved at bottom 场景下的预期行为。
    def test_log_panel_is_reserved_at_bottom(self):
        app = FTPExplorerApp.__new__(FTPExplorerApp)
        app.developer_mode = True
        app.log_frame = Mock()
        app.log_frame.winfo_manager.return_value = ""

        app._set_log_visibility()

        app.log_frame.pack.assert_called_once_with(
            side="bottom", fill="x", pady=(12, 0),
        )


class ConnectionErrorVisibilityTests(unittest.TestCase):
    """A failed connection must expose the underlying server/network error."""

    # 职责说明：回归测试：验证 connection error is logged and shown inline 场景下的预期行为。
    def test_connection_error_is_logged_and_shown_inline(self):
        app = AppEventOwnershipTests().make_app(
            ("error", RuntimeError("530 Login incorrect"), None)
        )
        app._connecting = True
        app.log = Mock()
        app._operation_progress = 43.0

        app._process_events()

        app.log.assert_called_once()
        self.assertTrue(app.status_error)
        self.assertEqual(app.status_error_key, "connection_failed")
        self.assertGreaterEqual(app._update_status.call_count, 1)
        self.assertFalse(app.busy)


class StatusPresentationTests(unittest.TestCase):
    """The plain-FTP status exposes its security warning as a separate segment."""

    # 职责说明：回归测试：验证 unencrypted status uses amber warning segment 场景下的预期行为。
    def test_unencrypted_status_uses_amber_warning_segment(self):
        app = FTPExplorerApp.__new__(FTPExplorerApp)
        app.busy = False
        app.status_error = False
        app.connected = True
        app.secure = False
        app.theme = Mock()
        app.theme.palette = {"success": "#23865B", "warning": "#B7791F"}
        app.status_spinner = Mock()
        app.status_progress_label = Mock()
        app.status_indicator = Mock()
        app._set_indicator = Mock()
        app._connecting = False
        app._indicator_after_id = None
        app.root = Mock()
        app.status = Mock()
        app.status_warning = Mock()
        labels = {
            "connected_plain_lead": "已连接",
            "unencrypted": "（未加密）",
        }
        app.tr = lambda key, *args: labels[key]

        app._update_status()

        app.status.config.assert_called_once_with(foreground="#23865B", text="已连接")
        app.status_warning.config.assert_called_once_with(
            foreground="#B7791F", text="（未加密）",
        )


class ResponsiveFileColumnTests(unittest.TestCase):
    """The filename column must absorb available width on window resize."""

    # 职责说明：回归测试：验证 name column is stretchable and metadata columns are fixed 场景下的预期行为。
    def test_name_column_is_stretchable_and_metadata_columns_are_fixed(self):
        app = FTPExplorerApp.__new__(FTPExplorerApp)
        app.tree = Mock()

        app._configure_file_columns()

        app.tree.column.assert_any_call(
            "name", width=280, minwidth=130, anchor="w", stretch=True,
        )
        app.tree.column.assert_any_call(
            "modified", width=220, minwidth=150, anchor="w", stretch=False,
        )


class FileColumnSizingTests(unittest.TestCase):
    """Old saved preferences must not restore the oversized filename column."""

    @patch("ftp_explorer.app.load_preferences", return_value={"column_widths": {"name": 400}})
    def test_restore_clamps_legacy_name_column_width(self, _load_preferences):
        app = FTPExplorerApp.__new__(FTPExplorerApp)
        app.tree = Mock()
        app.tree.column.side_effect = lambda name, *args, **kwargs: 300 if args else None

        app._restore_column_widths()

        app.tree.column.assert_any_call("name", width=320)


class ReleaseVersionMetadataTests(unittest.TestCase):
    """The runtime package, build metadata, and installer must agree on version."""

    # 职责说明：回归测试：验证 project version values are synchronized 场景下的预期行为。
    def test_project_version_values_are_synchronized(self):
        import re
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        runtime = (root / "src/ftp_explorer/__init__.py").read_text(encoding="utf-8")
        metadata = (root / "pyproject.toml").read_text(encoding="utf-8")
        installer = (root / "installer/FTPExplorer.iss").read_text(encoding="utf-8")
        runtime_version = re.search(r'__version__ = "([^"]+)"', runtime).group(1)
        metadata_version = re.search(r'^version = "([^"]+)"', metadata, re.MULTILINE).group(1)
        installer_version = re.search(r'#define AppVersion "([^"]+)"', installer).group(1)

        self.assertEqual(runtime_version, metadata_version)
        self.assertEqual(runtime_version, installer_version)


if __name__ == "__main__":
    unittest.main()

class SolidStatusLampTests(unittest.TestCase):
    # 职责说明：回归测试：验证 indicator is drawn as one solid circle 场景下的预期行为。
    def test_indicator_is_drawn_as_one_solid_circle(self):
        app = FTPExplorerApp.__new__(FTPExplorerApp)
        app.status_indicator = Mock()

        app._set_indicator("#23865B")

        app.status_indicator.create_oval.assert_called_once_with(
            2, 2, 14, 14, fill="#23865B", outline="#23865B",
        )


class CompactStatusTextTests(unittest.TestCase):
    # 职责说明：回归测试：验证 chinese status labels are at most five characters 场景下的预期行为。
    def test_chinese_status_labels_are_at_most_five_characters(self):
        from ftp_explorer.i18n import TEXT

        for key in (
            "disconnected", "connected", "working", "connecting_status",
            "opening_folder", "refreshing_directory", "downloading_file",
            "operation_failed", "download_paused", "canceling_download",
        ):
            value = TEXT[key][1]
            self.assertLessEqual(len(value), 5, f"{key} is too long: {value}")

class DownloadQueueManagementTests(unittest.TestCase):
    """Queue actions only remove waiting or finished items, never the active transfer."""

    # 职责说明：回归测试：验证 remove waiting preserves active and finished items 场景下的预期行为。
    def test_remove_waiting_preserves_active_and_finished_items(self):
        app = FTPExplorerApp.__new__(FTPExplorerApp)
        app.download_queue = [
            {"id": 1, "status": "queued"},
            {"id": 2, "status": "downloading"},
            {"id": 3, "status": "completed"},
        ]
        app._download_tree = Mock()
        app._download_tree.selection.return_value = ("1", "2", "3")
        app._refresh_download_manager = Mock()

        app._remove_queued_downloads()

        self.assertEqual([item["id"] for item in app.download_queue], [2, 3])
        app._refresh_download_manager.assert_called_once()

    # 职责说明：回归测试：验证 clear finished preserves waiting and active items 场景下的预期行为。
    def test_clear_finished_preserves_waiting_and_active_items(self):
        app = FTPExplorerApp.__new__(FTPExplorerApp)
        app.download_queue = [
            {"id": 1, "status": "queued"},
            {"id": 2, "status": "downloading"},
            {"id": 3, "status": "completed"},
            {"id": 4, "status": "failed"},
            {"id": 5, "status": "cancelled"},
        ]
        app._refresh_download_manager = Mock()

        app._clear_finished_downloads()

        self.assertEqual([item["id"] for item in app.download_queue], [1, 2])
        app._refresh_download_manager.assert_called_once()


class DownloadQueueAdmissionTests(unittest.TestCase):
    """An active download must not block adding another file to the queue."""

    # 职责说明：回归测试：验证 active transfer allows adding more downloads 场景下的预期行为。
    def test_active_transfer_allows_adding_more_downloads(self):
        app = FTPExplorerApp.__new__(FTPExplorerApp)
        app.connected = True
        app.busy = True
        app._queue_active_task = {"id": 1, "status": "downloading"}

        self.assertTrue(app._can_enqueue_downloads())

    # 职责说明：回归测试：验证 other busy ftp operation does not allow queue addition 场景下的预期行为。
    def test_other_busy_ftp_operation_does_not_allow_queue_addition(self):
        app = FTPExplorerApp.__new__(FTPExplorerApp)
        app.connected = True
        app.busy = True
        app._queue_active_task = None

        self.assertFalse(app._can_enqueue_downloads())

    # 职责说明：回归测试：验证 disconnected app does not allow queue addition 场景下的预期行为。
    def test_disconnected_app_does_not_allow_queue_addition(self):
        app = FTPExplorerApp.__new__(FTPExplorerApp)
        app.connected = False
        app.busy = False
        app._queue_active_task = None

        self.assertFalse(app._can_enqueue_downloads())


class SmoothStatusAndQueueActionTests(unittest.TestCase):
    """Status animation and row-level actions must be deterministic."""

    # 职责说明：回归测试：验证 indicator color interpolation reaches midpoint 场景下的预期行为。
    def test_indicator_color_interpolation_reaches_midpoint(self):
        self.assertEqual(FTPExplorerApp._blend_hex("#000000", "#FFFFFF", 0.5), "#808080")

    # 职责说明：回归测试：验证 queued row cancel does not touch active download 场景下的预期行为。
    def test_queued_row_cancel_does_not_touch_active_download(self):
        app = FTPExplorerApp.__new__(FTPExplorerApp)
        active = {"id": 2, "status": "downloading"}
        waiting = {"id": 1, "status": "queued"}
        app.download_queue = [waiting, active]
        app._queue_active_task = active
        app._download_tree = Mock()
        app._refresh_download_manager = Mock()
        app._act_on_download_task(1)

        self.assertEqual(waiting["status"], "cancelled")
        self.assertEqual(active["status"], "downloading")
        app._refresh_download_manager.assert_called_once()

    # 职责说明：回归测试：验证 active row cancel sets only its cancel events 场景下的预期行为。
    def test_active_row_cancel_sets_only_its_cancel_events(self):
        app = FTPExplorerApp.__new__(FTPExplorerApp)
        cancel_event = Mock()
        pause_event = Mock()
        active = {
            "id": 7, "status": "downloading",
            "cancel_event": cancel_event, "pause_event": pause_event,
        }
        app.download_queue = [active]
        app._queue_active_task = active
        app._download_tree = Mock()
        app._download_tree.column.return_value = 150
        app._refresh_download_manager = Mock()

        app._act_on_download_task(7, 120)

        self.assertEqual(active["status"], "canceling")
        cancel_event.set.assert_called_once()
        pause_event.set.assert_called_once()

    # 职责说明：回归测试：验证 pause state is reflected in queue task 场景下的预期行为。
    def test_pause_state_is_reflected_in_queue_task(self):
        app = FTPExplorerApp.__new__(FTPExplorerApp)
        pause_event = Mock()
        active = {"id": 3, "status": "downloading"}
        app._queue_active_task = active
        app._download_pause_event = pause_event
        app._download_cancel_event = Mock()
        app._download_paused = False
        app._refresh_download_manager = Mock()
        app._update_status = Mock()

        app._toggle_download_pause()

        self.assertEqual(active["status"], "paused")
        self.assertTrue(app._download_paused)
        pause_event.clear.assert_called_once()


class DownloadErrorStatusTests(unittest.TestCase):
    """Transfer failures should map to concise, meaningful queue labels."""

    def test_download_errors_map_to_specific_statuses(self):
        from ftp_explorer.ftp_client import (
            DownloadFinalReplyError, DownloadIntegrityError,
        )

        classify = FTPExplorerApp._download_error_status_key
        self.assertEqual(classify(TimeoutError("timed out")), "queue_error_timeout")
        self.assertEqual(
            classify(DownloadFinalReplyError("final reply failed: TimeoutError: timed out")),
            "queue_error_reply_timeout",
        )
        self.assertEqual(
            classify(DownloadFinalReplyError("final reply rejected")),
            "queue_error_reply",
        )
        self.assertEqual(
            classify(DownloadIntegrityError("size mismatch")),
            "queue_error_integrity",
        )
        self.assertEqual(classify(ConnectionError("connection reset")), "queue_error_connection")
        self.assertEqual(classify(PermissionError("access denied")), "queue_error_save")
        self.assertEqual(classify(RuntimeError("unexpected transfer error")), "queue_error_generic")

    def test_chinese_download_error_labels_are_short_and_descriptive(self):
        from ftp_explorer.i18n import TEXT

        expected = {
            "queue_error_timeout": "下载超时",
            "queue_error_reply_timeout": "响应超时",
            "queue_error_reply": "响应失败",
            "queue_error_integrity": "校验失败",
            "queue_error_connection": "连接中断",
            "queue_error_save": "保存失败",
            "queue_error_server": "服务器拒绝",
            "queue_error_invalid": "文件无效",
            "queue_error_generic": "下载失败",
        }
        for key, label in expected.items():
            self.assertEqual(TEXT[key][1], label)
            self.assertLessEqual(len(label), 5)
