# 模块职责：排序测试：验证文件名、类型、大小和修改时间的排序结果及边界值。
import unittest

from ftp_explorer.sorting import parse_modified, parse_size, sort_entries, sort_entries_by


class SortingTests(unittest.TestCase):
    # 测试目的：覆盖 mlsd timestamp is parsed 的预期结果。
    def test_mlsd_timestamp_is_parsed(self):
        self.assertIsNotNone(parse_modified("20260102123456"))

    # 测试目的：覆盖 invalid timestamp is unknown 的预期结果。
    def test_invalid_timestamp_is_unknown(self):
        self.assertIsNone(parse_modified("not-a-date"))

    # 测试目的：覆盖 newest first and unknown last 的预期结果。
    def test_newest_first_and_unknown_last(self):
        entries = [
            {"name": "older", "modified": "20240101000000"},
            {"name": "unknown", "modified": ""},
            {"name": "newer", "modified": "20250101000000"},
        ]
        self.assertEqual([x["name"] for x in sort_entries(entries, True)], ["newer", "older", "unknown"])

    # 测试目的：覆盖 oldest first 的预期结果。
    def test_oldest_first(self):
        entries = [
            {"name": "newer", "modified": "20250101000000"},
            {"name": "older", "modified": "20240101000000"},
        ]
        self.assertEqual([x["name"] for x in sort_entries(entries, False)], ["older", "newer"])

    # 测试目的：覆盖 name sort ascending and descending 的预期结果。
    def test_name_sort_ascending_and_descending(self):
        entries = [{"name": "zeta"}, {"name": "Alpha"}, {"name": "beta"}]
        self.assertEqual([x["name"] for x in sort_entries_by(entries, "name")], ["Alpha", "beta", "zeta"])
        self.assertEqual([x["name"] for x in sort_entries_by(entries, "name", False)], ["zeta", "beta", "Alpha"])

    # 测试目的：覆盖 type sort is case insensitive 的预期结果。
    def test_type_sort_is_case_insensitive(self):
        entries = [{"type": "Folder"}, {"type": "File"}, {"type": "folder"}]
        self.assertEqual([x["type"] for x in sort_entries_by(entries, "type")], ["File", "Folder", "folder"])

    # 测试目的：覆盖 size sort numeric and unknown last in both directions 的预期结果。
    def test_size_sort_numeric_and_unknown_last_in_both_directions(self):
        entries = [{"name": "10", "size": "10"}, {"name": "unknown", "size": ""}, {"name": "2", "size": "2"}]
        self.assertEqual([x["name"] for x in sort_entries_by(entries, "size")], ["2", "10", "unknown"])
        self.assertEqual([x["name"] for x in sort_entries_by(entries, "size", False)], ["10", "2", "unknown"])

    # 测试目的：覆盖 size supports human readable units 的预期结果。
    def test_size_supports_human_readable_units(self):
        self.assertEqual(parse_size("1.5 KB"), 1536.0)
        self.assertEqual(parse_size("2,048"), 2048.0)

    # 测试目的：覆盖 unknown dates stay last when descending 的预期结果。
    def test_unknown_dates_stay_last_when_descending(self):
        entries = [{"name": "unknown", "modified": ""}, {"name": "new", "modified": "20260101000000"}]
        self.assertEqual([x["name"] for x in sort_entries_by(entries, "modified", False)], ["new", "unknown"])


if __name__ == "__main__":
    unittest.main()
