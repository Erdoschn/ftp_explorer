import unittest

from ftp_explorer.sorting import parse_modified, sort_entries


class SortingTests(unittest.TestCase):
    def test_mlsd_timestamp_is_parsed(self):
        self.assertIsNotNone(parse_modified("20260102123456"))

    def test_invalid_timestamp_is_unknown(self):
        self.assertIsNone(parse_modified("not-a-date"))

    def test_newest_first_and_unknown_last(self):
        entries = [
            {"name": "older", "modified": "20240101000000"},
            {"name": "unknown", "modified": ""},
            {"name": "newer", "modified": "20250101000000"},
        ]
        self.assertEqual([x["name"] for x in sort_entries(entries, True)], ["newer", "older", "unknown"])

    def test_oldest_first(self):
        entries = [
            {"name": "newer", "modified": "20250101000000"},
            {"name": "older", "modified": "20240101000000"},
        ]
        self.assertEqual([x["name"] for x in sort_entries(entries, False)], ["older", "newer"])
