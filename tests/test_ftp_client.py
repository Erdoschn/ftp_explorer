import os
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from ftp_explorer.ftp_client import (DownloadCancelled, FTPClient, FTPSettings, FTPSUnavailable,
                                     parse_ftp_url, parse_list_line)


class FTPClientParsingTests(unittest.TestCase):
    def test_parse_url_and_percent_encoded_credentials(self):
        settings = parse_ftp_url("ftp://alice:p%40ss@example.com:2121/folder")
        self.assertEqual(settings.host, "example.com")
        self.assertEqual(settings.port, 2121)
        self.assertEqual(settings.username, "alice")
        self.assertEqual(settings.password, "p@ss")
        self.assertEqual(settings.initial_path, "/folder")

    def test_accept_ftps_scheme(self):
        self.assertEqual(parse_ftp_url("ftps://example.com").host, "example.com")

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

    def test_reject_non_ftp_scheme(self):
        with self.assertRaises(ValueError):
            parse_ftp_url("https://example.com")

    def test_reject_control_characters_in_credentials(self):
        with self.assertRaises(ValueError):
            parse_ftp_url("ftp://alice%0D%0APWD:secret@example.com/")

    def test_parse_unix_list_row(self):
        item = parse_list_line("-rw-r--r-- 1 ftp ftp 123 Jan 02 2025 report.txt")
        self.assertEqual(item["name"], "report.txt")
        self.assertEqual(item["type"], "File")
        self.assertEqual(item["size"], "123")

    def test_parse_windows_list_row(self):
        item = parse_list_line("01-02-2025  03:04PM <DIR> Reports")
        self.assertEqual(item["name"], "Reports")
        self.assertEqual(item["type"], "Folder")

    def test_unknown_list_format_is_ignored(self):
        self.assertIsNone(parse_list_line("server-specific listing row"))

    def test_download_reports_byte_progress(self):
        client = FTPClient(FTPSettings("example.com", 21))
        ftp = Mock()
        ftp.size.return_value = 10
        ftp.retrbinary.side_effect = lambda command, callback: (
            callback(b"1234"), callback(b"567890")
        )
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

    def test_cancelled_download_removes_partial_file_and_preserves_destination(self):
        client = FTPClient(FTPSettings("example.com", 21))
        ftp = Mock()
        ftp.size.return_value = 10
        ftp.retrbinary.side_effect = lambda command, callback: callback(b"partial")
        client.ftp = ftp
        cancel = threading.Event()
        cancel.set()
        with tempfile.TemporaryDirectory() as folder:
            destination = os.path.join(folder, "download.bin")
            with self.assertRaises(DownloadCancelled):
                client.download_file("/", "download.bin", destination, cancel_event=cancel)
            self.assertFalse(os.path.exists(destination))
            self.assertEqual(os.listdir(folder), [])
