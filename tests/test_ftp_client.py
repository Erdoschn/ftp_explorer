# 模块职责：FTP 客户端测试：通过模拟服务器和数据通道覆盖连接、目录解析、下载完整性、取消及文件提交行为。
import os
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from ftp_explorer.ftp_client import (DownloadCancelled, DownloadFinalReplyError, DownloadIntegrityError,
                                     FTPClient, FTPSettings, FTPSUnavailable, parse_ftp_url, parse_list_line)


class FTPClientParsingTests(unittest.TestCase):
    # 职责说明：回归测试：验证 parse url and percent encoded credentials 场景下的预期行为。
    def test_parse_url_and_percent_encoded_credentials(self):
        settings = parse_ftp_url("ftp://alice:p%40ss@example.com:2121/folder")
        self.assertEqual(settings.host, "example.com")
        self.assertEqual(settings.port, 2121)
        self.assertEqual(settings.username, "alice")
        self.assertEqual(settings.password, "p@ss")
        self.assertEqual(settings.initial_path, "/folder")

    # 职责说明：回归测试：验证 accept ftps scheme 场景下的预期行为。
    def test_accept_ftps_scheme(self):
        self.assertEqual(parse_ftp_url("ftps://example.com").host, "example.com")

    # 职责说明：回归测试：验证 url scheme selects transport security 场景下的预期行为。
    def test_url_scheme_selects_transport_security(self):
        self.assertFalse(parse_ftp_url("ftp://example.com").secure)
        self.assertTrue(parse_ftp_url("ftps://example.com").secure)

    @patch("ftp_explorer.ftp_client.ftplib.FTP_TLS")
    def test_auth_tls_unsupported_raises_downgrade_signal(self, ftp_tls):
        import ftplib
        instance = ftp_tls.return_value
        instance.connect.return_value = "220 ready"
        instance.auth.side_effect = ftplib.error_perm("500 AUTH TLS unsupported")
        client = FTPClient(FTPSettings("example.com", 21), secure=True)
        with self.assertRaises(FTPSUnavailable):
            client.connect()
        instance.login.assert_not_called()

    @patch("ftp_explorer.ftp_client.ftplib.FTP_TLS")
    def test_certificate_error_does_not_trigger_downgrade(self, ftp_tls):
        import ssl
        instance = ftp_tls.return_value
        instance.connect.return_value = "220 ready"
        instance.auth.side_effect = ssl.SSLCertVerificationError("bad certificate")
        client = FTPClient(FTPSettings("example.com", 21), secure=True)
        with self.assertRaises(ssl.SSLCertVerificationError):
            client.connect()

    # 职责说明：回归测试：验证 reject non ftp scheme 场景下的预期行为。
    def test_reject_non_ftp_scheme(self):
        with self.assertRaises(ValueError):
            parse_ftp_url("https://example.com")

    # 职责说明：回归测试：验证 reject control characters in credentials 场景下的预期行为。
    def test_reject_control_characters_in_credentials(self):
        with self.assertRaises(ValueError):
            parse_ftp_url("ftp://alice%0D%0APWD:secret@example.com/")

    # 职责说明：回归测试：验证 parse unix list row 场景下的预期行为。
    def test_parse_unix_list_row(self):
        item = parse_list_line("-rw-r--r-- 1 ftp ftp 123 Jan 02 2025 report.txt")
        self.assertEqual(item["name"], "report.txt")
        self.assertEqual(item["type"], "File")
        self.assertEqual(item["size"], "123")

    # 职责说明：回归测试：验证 parse windows list row 场景下的预期行为。
    def test_parse_windows_list_row(self):
        item = parse_list_line("01-02-2025  03:04PM <DIR> Reports")
        self.assertEqual(item["name"], "Reports")
        self.assertEqual(item["type"], "Folder")

    # 职责说明：回归测试：验证 unknown list format is ignored 场景下的预期行为。
    def test_unknown_list_format_is_ignored(self):
        self.assertIsNone(parse_list_line("server-specific listing row"))


    @patch("ftp_explorer.ftp_client.ftplib.FTP_TLS")
    def test_secure_connect_progress_is_one_monotonic_range(self, ftp_tls):
        instance = ftp_tls.return_value
        progress = []
        client = FTPClient(FTPSettings("example.com", 21), secure=True)
        client.connect(progress_callback=progress.append)
        self.assertEqual(progress, sorted(progress))
        self.assertEqual(progress[0], 0.0)
        self.assertEqual(progress[-1], 0.99)
        self.assertTrue(all(0.0 <= value < 1.0 for value in progress))
        instance.connect.assert_called_once()
        instance.auth.assert_called_once()
        instance.login.assert_called_once()
        instance.prot_p.assert_called_once()
        instance.set_pasv.assert_called_once()

    @patch("ftp_explorer.ftp_client.ftplib.FTP_TLS")
    @patch("ftp_explorer.ftp_client.ftplib.FTP")
    def test_explicit_plain_ftp_never_constructs_tls_client(self, ftp_plain, ftp_tls):
        client = FTPClient(FTPSettings("example.com", 21), secure=False)
        client.connect()
        ftp_plain.assert_called_once()
        ftp_tls.assert_not_called()
        ftp_plain.return_value.connect.assert_called_once_with("example.com", 21)
        ftp_plain.return_value.login.assert_called_once()
        ftp_plain.return_value.set_pasv.assert_called_once()

    @patch("ftp_explorer.ftp_client.ftplib.FTP")
    def test_plain_ftp_connect_progress_is_one_monotonic_range(self, ftp_plain):
        progress = []
        client = FTPClient(FTPSettings("example.com", 21), secure=False)
        client.connect(progress_callback=progress.append)
        self.assertEqual(progress, sorted(progress))
        self.assertEqual(progress[0], 0.0)
        self.assertEqual(progress[-1], 0.99)
        self.assertTrue(all(0.0 <= value < 1.0 for value in progress))

    # 职责说明：回归测试：验证 directory listing progress does not reset on list fallback 场景下的预期行为。
    def test_directory_listing_progress_does_not_reset_on_list_fallback(self):
        import ftplib
        client = FTPClient(FTPSettings("example.com", 21))
        ftp = Mock()
        ftp.mlsd.side_effect = ftplib.error_perm("500 MLSD unsupported")
        ftp.retrlines.side_effect = lambda command, callback: callback(
            "-rw-r--r-- 1 ftp ftp 12 Jan 02 2025 report.txt"
        )
        client.ftp = ftp
        progress = []
        entries = client.list_directory("/", progress_callback=progress.append)
        self.assertEqual([entry["name"] for entry in entries], ["report.txt"])
        self.assertEqual(progress, sorted(progress))
        self.assertEqual(progress[0], 0.0)
        self.assertEqual(progress[-1], 0.99)

    # 职责说明：回归测试：验证 mlsd unsupported is cached for the session 场景下的预期行为。
    def test_mlsd_unsupported_is_cached_for_the_session(self):
        import ftplib
        client = FTPClient(FTPSettings("example.com", 21))
        ftp = Mock()
        ftp.mlsd.side_effect = ftplib.error_perm("500 MLSD not understood")
        ftp.retrlines.side_effect = lambda command, callback: callback(
            "-rw-r--r-- 1 ftp ftp 12 Jan 02 2025 report.txt"
        )
        client.ftp = ftp

        client.list_directory("/")
        client.list_directory("/again")

        ftp.mlsd.assert_called_once()
        self.assertEqual(ftp.retrlines.call_count, 2)
        self.assertTrue(client._mlsd_unsupported)

    # 职责说明：回归测试：验证 mlsd transient error is not cached 场景下的预期行为。
    def test_mlsd_transient_error_is_not_cached(self):
        import ftplib
        client = FTPClient(FTPSettings("example.com", 21))
        ftp = Mock()
        ftp.mlsd.side_effect = ftplib.error_temp("421 temporarily unavailable")
        ftp.retrlines.side_effect = lambda command, callback: callback(
            "-rw-r--r-- 1 ftp ftp 12 Jan 02 2025 report.txt"
        )
        client.ftp = ftp

        client.list_directory("/")
        client.list_directory("/again")

        self.assertEqual(ftp.mlsd.call_count, 2)
        self.assertFalse(client._mlsd_unsupported)

    # 职责说明：回归测试：验证 download cancellation is polled while data socket is idle 场景下的预期行为。
    def test_download_cancellation_is_polled_while_data_socket_is_idle(self):
        client = FTPClient(FTPSettings("example.com", 21))
        ftp = Mock()
        ftp.size.return_value = None
        data_socket = Mock()
        cancel = threading.Event()
        # 职责说明：内部辅助函数：封装 interrupt receive 相关处理，供本模块其他流程调用。
        def interrupt_receive(_size):
            cancel.set()
            raise __import__("socket").timeout()
        data_socket.recv.side_effect = interrupt_receive
        ftp.transfercmd.return_value = data_socket
        ftp.voidresp.return_value = "226 Transfer complete"
        client.ftp = ftp
        diagnostics = []
        client.diagnostic_callback = diagnostics.append
        with tempfile.TemporaryDirectory() as folder:
            destination = os.path.join(folder, "download.bin")
            # The mocked receive sets cancellation while simulating an idle socket.
            with self.assertRaises(DownloadCancelled):
                client.download_file("/", "download.bin", destination, cancel_event=cancel)
        self.assertTrue(any("RETR FAILED" in line for line in diagnostics))
        self.assertFalse(os.path.exists(destination))

    # 职责说明：回归测试：验证 cancel during final server reply removes temp before commit 场景下的预期行为。
    def test_cancel_during_final_server_reply_removes_temp_before_commit(self):
        client = FTPClient(FTPSettings("example.com", 21))
        ftp = Mock()
        ftp.size.return_value = 4
        data_socket = Mock()
        data_socket.recv.side_effect = [b"data", b""]
        ftp.transfercmd.return_value = data_socket
        cancel = threading.Event()

        # 职责说明：内部辅助函数：封装 cancel at final reply 相关处理，供本模块其他流程调用。
        def cancel_at_final_reply():
            cancel.set()
            return "226 Transfer complete"

        ftp.voidresp.side_effect = cancel_at_final_reply
        client.ftp = ftp
        with tempfile.TemporaryDirectory() as folder:
            destination = os.path.join(folder, "download.bin")
            with self.assertRaises(DownloadCancelled):
                client.download_file("/", "download.bin", destination, cancel_event=cancel)
            self.assertFalse(os.path.exists(destination))
            self.assertEqual(os.listdir(folder), [])

    # 职责说明：回归测试：验证 cancel before temp creation does not leave any file 场景下的预期行为。
    def test_cancel_before_temp_creation_does_not_leave_any_file(self):
        client = FTPClient(FTPSettings("example.com", 21))
        ftp = Mock()
        ftp.size.return_value = 10
        client.ftp = ftp
        cancel = threading.Event()
        cancel.set()
        with tempfile.TemporaryDirectory() as folder:
            destination = os.path.join(folder, "download.bin")
            with self.assertRaises(DownloadCancelled):
                client.download_file("/", "download.bin", destination, cancel_event=cancel)
            self.assertEqual(os.listdir(folder), [])

    # 职责说明：回归测试：验证 download data inactivity becomes timeout 场景下的预期行为。
    def test_download_data_inactivity_becomes_timeout(self):
        import socket
        client = FTPClient(FTPSettings("example.com", 21))
        client.timeout = 0.01
        ftp = Mock()
        ftp.size.return_value = None
        data_socket = Mock()
        data_socket.recv.side_effect = socket.timeout()
        ftp.transfercmd.return_value = data_socket
        client.ftp = ftp
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(TimeoutError):
                client.download_file("/", "download.bin", os.path.join(folder, "download.bin"))

    # 验证数据通道正常结束、控制通道最终响应超时时，临时文件已落盘且不会覆盖目标文件。
    def test_final_reply_timeout_preserves_durable_part_and_invalidates_control_connection(self):
        import socket

        client = FTPClient(FTPSettings("example.com", 21), timeout=0.01)
        ftp = Mock()
        ftp.size.return_value = 4
        data_socket = Mock()
        data_socket.recv.side_effect = [b"data", b""]
        ftp.transfercmd.return_value = data_socket
        ftp.voidresp.side_effect = socket.timeout("timed out")
        client.ftp = ftp
        diagnostics = []

        client.diagnostic_callback = diagnostics.append
        with tempfile.TemporaryDirectory() as folder:
            destination = os.path.join(folder, "download.bin")
            with open(destination, "wb") as existing:
                existing.write(b"old-valid-file")

            with self.assertRaises(DownloadFinalReplyError) as caught:
                client.download_file("/", "download.bin", destination)

            self.assertIn("temporary file is preserved", str(caught.exception))
            with open(destination, "rb") as existing:
                self.assertEqual(existing.read(), b"old-valid-file")
            partials = [name for name in os.listdir(folder) if name.endswith(".part")]
            self.assertEqual(len(partials), 1)
            partial_path = os.path.join(folder, partials[0])
            with open(partial_path, "rb") as partial:
                self.assertEqual(partial.read(), b"data")
            self.assertEqual(os.path.getsize(partial_path), 4)

        ftp.close.assert_called_once_with()
        self.assertIsNone(client.ftp)
        self.assertTrue(any("Data channel EOF" in line for line in diagnostics))
        self.assertTrue(any("Data payload flushed to disk before final reply" in line for line in diagnostics))
        self.assertTrue(any("Final FTP response FAILED" in line for line in diagnostics))

    # 最终响应等待使用独立的 300 秒控制 socket timeout，成功后恢复普通命令的原始 timeout。
    def test_final_reply_uses_300_second_timeout_then_restores_control_socket_timeout(self):
        from unittest.mock import call

        client = FTPClient(FTPSettings("example.com", 21), timeout=20)
        ftp = Mock()
        ftp.size.return_value = 4
        control_socket = Mock()
        control_socket.gettimeout.return_value = 20
        ftp.sock = control_socket
        data_socket = Mock()
        data_socket.recv.side_effect = [b"data", b""]
        ftp.transfercmd.return_value = data_socket
        ftp.voidresp.return_value = "226 Transfer complete"
        client.ftp = ftp
        diagnostics = []
        client.diagnostic_callback = diagnostics.append

        with tempfile.TemporaryDirectory() as folder:
            destination = os.path.join(folder, "download.bin")
            client.download_file("/", "download.bin", destination)

        self.assertEqual(
            control_socket.settimeout.call_args_list,
            [call(300), call(20)],
        )
        self.assertTrue(any("control socket timeout=300s" in line for line in diagnostics))
        self.assertEqual(client.ftp, ftp)

    # 最终响应正常时，确认新增阶段日志不会改变原有成功提交行为。
    def test_final_reply_success_is_logged_separately_from_data_eof(self):
        client = FTPClient(FTPSettings("example.com", 21))
        ftp = Mock()
        ftp.size.return_value = 4
        data_socket = Mock()
        data_socket.recv.side_effect = [b"data", b""]
        ftp.transfercmd.return_value = data_socket
        ftp.voidresp.return_value = "226 Transfer complete"
        client.ftp = ftp
        diagnostics = []
        client.diagnostic_callback = diagnostics.append

        with tempfile.TemporaryDirectory() as folder:
            destination = os.path.join(folder, "download.bin")
            self.assertEqual(client.download_file("/", "download.bin", destination), destination)
            with open(destination, "rb") as downloaded:
                self.assertEqual(downloaded.read(), b"data")

        eof_index = next(i for i, line in enumerate(diagnostics) if "Data channel EOF" in line)
        reply_index = next(i for i, line in enumerate(diagnostics) if "Final FTP response received" in line)
        commit_index = next(i for i, line in enumerate(diagnostics) if "COMMIT completed" in line)
        self.assertLess(eof_index, reply_index)
        self.assertLess(reply_index, commit_index)

    # 职责说明：回归测试：验证 download preserves part file when commit fails 场景下的预期行为。
    def test_download_preserves_part_file_when_commit_fails(self):
        client = FTPClient(FTPSettings("example.com", 21))
        ftp = Mock()
        ftp.size.return_value = 4
        data_socket = Mock()
        data_socket.recv.side_effect = [b"data", b""]
        ftp.transfercmd.return_value = data_socket
        ftp.voidresp.return_value = "226 Transfer complete"
        client.ftp = ftp
        diagnostics = []
        client.diagnostic_callback = diagnostics.append
        with tempfile.TemporaryDirectory() as folder:
            destination = os.path.join(folder, "download.bin")
            with patch("ftp_explorer.ftp_client.os.replace", side_effect=PermissionError("blocked by antivirus")):
                with self.assertRaises(PermissionError):
                    client.download_file("/", "download.bin", destination)
            partials = [name for name in os.listdir(folder) if name.endswith(".part")]
            self.assertEqual(len(partials), 1)
            with open(os.path.join(folder, partials[0]), "rb") as saved:
                self.assertEqual(saved.read(), b"data")
            self.assertTrue(any("COMMIT FAILED" in line for line in diagnostics))
            self.assertTrue(any("partial file preserved" in line for line in diagnostics))

    # 职责说明：回归测试：验证 download reports byte progress 场景下的预期行为。
    def test_download_reports_byte_progress(self):
        client = FTPClient(FTPSettings("example.com", 21))
        ftp = Mock()
        ftp.size.return_value = 10
        data_socket = Mock()
        data_socket.recv.side_effect = [b"1234", b"567890", b""]
        ftp.transfercmd.return_value = data_socket
        ftp.voidresp.return_value = "226 Transfer complete"
        client.ftp = ftp
        progress = []
        with tempfile.TemporaryDirectory() as folder:
            destination = os.path.join(folder, "download.bin")
            result = client.download_file(
                "/", "download.bin", destination,
                progress_callback=lambda transferred, total: progress.append((transferred, total)),
            )
            self.assertEqual(result, destination)
            with open(destination, "rb") as downloaded:
                self.assertEqual(downloaded.read(), b"1234567890")
        self.assertEqual(progress, [(4, 10), (10, 10), (10, 10)])

    # 职责说明：回归测试：验证 cancelled download removes partial file and preserves destination 场景下的预期行为。
    def test_cancelled_download_removes_partial_file_and_preserves_destination(self):
        client = FTPClient(FTPSettings("example.com", 21))
        ftp = Mock()
        ftp.size.return_value = 10
        data_socket = Mock()
        data_socket.recv.side_effect = [b"partial"]
        ftp.transfercmd.return_value = data_socket
        client.ftp = ftp
        cancel = threading.Event()
        cancel.set()
        with tempfile.TemporaryDirectory() as folder:
            destination = os.path.join(folder, "download.bin")
            with self.assertRaises(DownloadCancelled):
                client.download_file("/", "download.bin", destination, cancel_event=cancel)
            self.assertFalse(os.path.exists(destination))
            self.assertEqual(os.listdir(folder), [])


    # 职责说明：回归测试：验证 download uses binary mode before size and retr 场景下的预期行为。
    def test_download_uses_binary_mode_before_size_and_retr(self):
        client = FTPClient(FTPSettings("example.com", 21))
        ftp = Mock()
        payload = bytes(range(256)) * 32
        ftp.size.return_value = len(payload)
        data_socket = Mock()
        data_socket.recv.side_effect = [payload, b""]
        ftp.transfercmd.return_value = data_socket
        ftp.voidresp.return_value = "226 Transfer complete"
        client.ftp = ftp

        with tempfile.TemporaryDirectory() as folder:
            destination = os.path.join(folder, "binary.dat")
            client.download_file("/", "binary.dat", destination)
            with open(destination, "rb") as downloaded:
                self.assertEqual(downloaded.read(), payload)

        ftp.voidcmd.assert_called_once_with("TYPE I")
        calls = [call[0] for call in ftp.method_calls]
        self.assertLess(calls.index("voidcmd"), calls.index("size"))
        self.assertLess(calls.index("size"), calls.index("transfercmd"))

    # 职责说明：回归测试：验证 download size mismatch preserves part and never replaces destination 场景下的预期行为。
    def test_download_size_mismatch_preserves_part_and_never_replaces_destination(self):
        client = FTPClient(FTPSettings("example.com", 21))
        ftp = Mock()
        ftp.size.return_value = 10
        data_socket = Mock()
        data_socket.recv.side_effect = [b"short", b""]
        ftp.transfercmd.return_value = data_socket
        ftp.voidresp.return_value = "226 Transfer complete"
        client.ftp = ftp

        with tempfile.TemporaryDirectory() as folder:
            destination = os.path.join(folder, "download.bin")
            with open(destination, "wb") as existing:
                existing.write(b"old-valid-file")

            with self.assertRaises(DownloadIntegrityError):
                client.download_file("/", "download.bin", destination)

            with open(destination, "rb") as existing:
                self.assertEqual(existing.read(), b"old-valid-file")
            partials = [name for name in os.listdir(folder) if name.endswith(".part")]
            self.assertEqual(len(partials), 1)
            with open(os.path.join(folder, partials[0]), "rb") as partial:
                self.assertEqual(partial.read(), b"short")

    # 职责说明：回归测试：验证 download aborts if binary mode cannot be enabled 场景下的预期行为。
    def test_download_aborts_if_binary_mode_cannot_be_enabled(self):
        import ftplib
        client = FTPClient(FTPSettings("example.com", 21))
        ftp = Mock()
        ftp.voidcmd.side_effect = ftplib.error_perm("500 TYPE I unsupported")
        client.ftp = ftp

        with tempfile.TemporaryDirectory() as folder:
            destination = os.path.join(folder, "download.bin")
            with self.assertRaises(ftplib.error_perm):
                client.download_file("/", "download.bin", destination)
            self.assertFalse(os.path.exists(destination))
            self.assertEqual(os.listdir(folder), [])
            ftp.size.assert_not_called()
            ftp.transfercmd.assert_not_called()


    # 职责说明：回归测试：验证 large download survives transient idle reads and preserves exact bytes 场景下的预期行为。
    def test_large_download_survives_transient_idle_reads_and_preserves_exact_bytes(self):
        """Exercise many data blocks and brief socket stalls like a large transfer."""

        import hashlib
        import socket

        client = FTPClient(FTPSettings("example.com", 21), timeout=10)
        ftp = Mock()
        chunk = bytes(range(256)) * 256  # 64 KiB per FTP data block.
        block_count = 256                # 16 MiB total; far beyond a single recv.
        expected_size = len(chunk) * block_count
        ftp.size.return_value = expected_size

        # 职责说明：内部辅助函数：封装 receive blocks 相关处理，供本模块其他流程调用。
        def receive_blocks():
            for index in range(block_count):
                if index and index % 17 == 0:
                    # A short idle interval must not be mistaken for a dead transfer.
                    yield socket.timeout()
                yield chunk
            yield b""

        data_socket = Mock()
        data_socket.recv.side_effect = receive_blocks()
        ftp.transfercmd.return_value = data_socket
        ftp.voidresp.return_value = "226 Transfer complete"
        client.ftp = ftp
        progress = []

        with tempfile.TemporaryDirectory() as folder:
            destination = os.path.join(folder, "large-download.bin")
            client.download_file(
                "/", "large-download.bin", destination,
                progress_callback=lambda transferred, total: progress.append((transferred, total)),
            )

            self.assertEqual(os.path.getsize(destination), expected_size)
            with open(destination, "rb") as downloaded:
                actual_digest = hashlib.file_digest(downloaded, "sha256").hexdigest()

        expected_digest = hashlib.sha256(chunk * block_count).hexdigest()
        self.assertEqual(actual_digest, expected_digest)
        self.assertEqual(progress[-1], (expected_size, expected_size))
        self.assertTrue(all(progress[i][0] <= progress[i + 1][0]
                            for i in range(len(progress) - 1)))
        self.assertEqual(data_socket.recv.call_count, block_count + (block_count // 17) + 1)

    # 职责说明：回归测试：验证 large download rejects truncation without replacing existing file 场景下的预期行为。
    def test_large_download_rejects_truncation_without_replacing_existing_file(self):
        """A large transfer ending early must never overwrite a valid destination."""
        client = FTPClient(FTPSettings("example.com", 21), timeout=10)
        ftp = Mock()
        expected_size = 16 * 1024 * 1024
        ftp.size.return_value = expected_size
        data_socket = Mock()
        data_socket.recv.side_effect = [b"x" * (64 * 1024) for _ in range(32)] + [b""]
        ftp.transfercmd.return_value = data_socket
        ftp.voidresp.return_value = "226 Transfer complete"
        client.ftp = ftp

        with tempfile.TemporaryDirectory() as folder:
            destination = os.path.join(folder, "large-download.bin")
            with open(destination, "wb") as existing:
                existing.write(b"previous-complete-file")

            with self.assertRaises(DownloadIntegrityError):
                client.download_file("/", "large-download.bin", destination)

            with open(destination, "rb") as existing:
                self.assertEqual(existing.read(), b"previous-complete-file")
            partials = [name for name in os.listdir(folder) if name.endswith(".part")]
            self.assertEqual(len(partials), 1)
            self.assertEqual(os.path.getsize(os.path.join(folder, partials[0])), 2 * 1024 * 1024)

    
    # 职责说明：回归测试：验证 commit retries transient windows file lock 场景下的预期行为。
    def test_commit_retries_transient_windows_file_lock(self):
        client = FTPClient(FTPSettings("example.com", 21))
        ftp = Mock()
        ftp.size.return_value = 4
        data_socket = Mock()
        data_socket.recv.side_effect = [b"data", b""]
        ftp.transfercmd.return_value = data_socket
        ftp.voidresp.return_value = "226 Transfer complete"
        client.ftp = ftp
        diagnostics = []
        client.diagnostic_callback = diagnostics.append
        permission_error = PermissionError("file is temporarily locked")
        permission_error.winerror = 32

        with tempfile.TemporaryDirectory() as folder:
            destination = os.path.join(folder, "download.bin")
            with open(destination, "wb") as existing:
                existing.write(b"old")
            real_replace = os.replace
            attempts = {"count": 0}

            # 职责说明：内部辅助函数：封装 replace after transient lock 相关处理，供本模块其他流程调用。
            def replace_after_transient_lock(source, target):
                if attempts["count"] == 0:
                    attempts["count"] += 1
                    raise permission_error
                return real_replace(source, target)

            with patch("ftp_explorer.ftp_client.os.replace",
                       side_effect=replace_after_transient_lock) as replace:
                result = client.download_file("/", "download.bin", destination)

            self.assertEqual(result, destination)
            self.assertEqual(replace.call_count, 2)
            with open(destination, "rb") as downloaded:
                self.assertEqual(downloaded.read(), b"data")
            self.assertFalse(any(name.endswith(".part") for name in os.listdir(folder)))
        self.assertTrue(any("retry 1/5" in line for line in diagnostics))

    # 职责说明：回归测试：验证 commit failure preserves old destination and complete temp file 场景下的预期行为。
    def test_commit_failure_preserves_old_destination_and_complete_temp_file(self):
        client = FTPClient(FTPSettings("example.com", 21))
        ftp = Mock()
        ftp.size.return_value = 4
        data_socket = Mock()
        data_socket.recv.side_effect = [b"data", b""]
        ftp.transfercmd.return_value = data_socket
        ftp.voidresp.return_value = "226 Transfer complete"
        client.ftp = ftp
        permission_error = PermissionError("file remains locked")
        permission_error.winerror = 32

        with tempfile.TemporaryDirectory() as folder:
            destination = os.path.join(folder, "download.bin")
            with open(destination, "wb") as existing:
                existing.write(b"old-valid-file")
            with patch("ftp_explorer.ftp_client.os.replace", side_effect=permission_error):
                with patch("ftp_explorer.ftp_client.time.sleep"):
                    with self.assertRaises(PermissionError):
                        client.download_file("/", "download.bin", destination)

            with open(destination, "rb") as existing:
                self.assertEqual(existing.read(), b"old-valid-file")
            partials = [name for name in os.listdir(folder) if name.endswith(".part")]
            self.assertEqual(len(partials), 1)
            with open(os.path.join(folder, partials[0]), "rb") as partial:
                self.assertEqual(partial.read(), b"data")

    # 职责说明：回归测试：验证 cancel during commit retry removes temp without touching destination 场景下的预期行为。
    def test_cancel_during_commit_retry_removes_temp_without_touching_destination(self):
        client = FTPClient(FTPSettings("example.com", 21))
        ftp = Mock()
        ftp.size.return_value = 4
        data_socket = Mock()
        data_socket.recv.side_effect = [b"data", b""]
        ftp.transfercmd.return_value = data_socket
        ftp.voidresp.return_value = "226 Transfer complete"
        client.ftp = ftp
        cancel = threading.Event()
        permission_error = PermissionError("file is temporarily locked")
        permission_error.winerror = 32

        # 职责说明：内部辅助函数：封装 block commit 相关处理，供本模块其他流程调用。
        def block_commit(_source, _destination):
            cancel.set()
            raise permission_error

        with tempfile.TemporaryDirectory() as folder:
            destination = os.path.join(folder, "download.bin")
            with open(destination, "wb") as existing:
                existing.write(b"old-valid-file")
            with patch("ftp_explorer.ftp_client.os.replace", side_effect=block_commit):
                with self.assertRaises(DownloadCancelled):
                    client.download_file("/", "download.bin", destination, cancel_event=cancel)

            with open(destination, "rb") as existing:
                self.assertEqual(existing.read(), b"old-valid-file")
            self.assertEqual(os.listdir(folder), ["download.bin"])

    # 职责说明：回归测试：验证 post commit progress callback failure does not fail download 场景下的预期行为。
    def test_post_commit_progress_callback_failure_does_not_fail_download(self):
        client = FTPClient(FTPSettings("example.com", 21))
        ftp = Mock()
        ftp.size.return_value = 4
        data_socket = Mock()
        data_socket.recv.side_effect = [b"data", b""]
        ftp.transfercmd.return_value = data_socket
        ftp.voidresp.return_value = "226 Transfer complete"
        client.ftp = ftp
        calls = []
        diagnostics = []
        client.diagnostic_callback = diagnostics.append

        # 职责说明：内部辅助函数：封装 report progress 相关处理，供本模块其他流程调用。
        def report_progress(transferred, total):
            calls.append((transferred, total))
            if len(calls) == 2:
                raise RuntimeError("UI event queue unavailable")

        with tempfile.TemporaryDirectory() as folder:
            destination = os.path.join(folder, "download.bin")
            result = client.download_file(
                "/", "download.bin", destination, progress_callback=report_progress,
            )
            self.assertEqual(result, destination)
            with open(destination, "rb") as downloaded:
                self.assertEqual(downloaded.read(), b"data")
        self.assertTrue(any("remains committed" in line for line in diagnostics))
