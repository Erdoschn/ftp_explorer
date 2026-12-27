"""Regression tests for asynchronous UI event ownership."""
import queue
import unittest
from unittest.mock import Mock, patch

from ftp_explorer.app import FTPExplorerApp


class AppEventOwnershipTests(unittest.TestCase):
    """Update-service events must not unlock an active FTP operation."""

    def make_app(self, event):
        app = FTPExplorerApp.__new__(FTPExplorerApp)
        app.events = queue.Queue()
        app.events.put(event)
        app.busy = True
        app.root = Mock()
        app._update_status = Mock()
        app.tr = lambda key, *args: key
        return app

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


if __name__ == "__main__":
    unittest.main()
