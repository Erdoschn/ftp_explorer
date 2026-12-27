import unittest

from ftp_explorer.ftp_client import parse_ftp_url, parse_list_line


class FTPClientParsingTests(unittest.TestCase):
    def test_parse_url_and_percent_encoded_credentials(self):
        settings = parse_ftp_url("ftp://alice:p%40ss@example.com:2121/folder")
        self.assertEqual(settings.host, "example.com")
        self.assertEqual(settings.port, 2121)
        self.assertEqual(settings.username, "alice")
        self.assertEqual(settings.password, "p@ss")
        self.assertEqual(settings.initial_path, "/folder")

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
