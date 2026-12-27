import unittest

from ftp_explorer.presentation.themes.minimal.theme import MAX_CORNER_RADIUS, _corner_radius


class CornerRadiusTests(unittest.TestCase):
    def test_radius_is_one_eighth_of_short_side_below_cap(self):
        self.assertEqual(_corner_radius(40, 80), 5.0)
        self.assertEqual(_corner_radius(24, 100), 3.0)

    def test_radius_is_capped_for_large_components(self):
        self.assertEqual(_corner_radius(200, 120), MAX_CORNER_RADIUS)

    def test_radius_handles_tiny_and_zero_sized_components(self):
        self.assertEqual(_corner_radius(8, 16), 1.0)
        self.assertEqual(_corner_radius(0, 100), 0.0)


if __name__ == "__main__":
    unittest.main()
