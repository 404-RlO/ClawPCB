"""Exact boundary coverage in the coarse keepout approximation."""

import math
import unittest
from unittest.mock import patch

import shapely as sh

from scripts.pcb_zone_tiles import tiles


class ZoneTileTests(unittest.TestCase):
    def test_notch_remains_available(self):
        vertices = [(0, 0), (8, 0), (8, 9), (6, 9), (6, 2), (2, 2), (2, 9), (0, 9)]
        result = tiles(vertices)
        self.assertEqual(result, [[0, 0, 8, 2], [0, 2, 2, 9], [6, 2, 8, 9]])
        self.assertEqual(result, tiles(reversed(vertices)))
        self.assertEqual(result, tiles(vertices[3:] + vertices[:3] + vertices[3:4]))
        cover = sh.union_all([sh.box(*row) for row in result])
        self.assertTrue(cover.equals(sh.Polygon(vertices)))
        self.assertFalse(cover.intersects(sh.Point(4, 6)))

    def test_angled_rotated_and_translated_polygons(self):
        source = [(0, 0), (7, 0), (8, 1), (8, 3), (3, 4), (3, 12), (0, 12)]
        for angle in (0, 32, 90, 154, 270):
            phi = math.radians(angle)
            u, v = math.cos(phi), math.sin(phi)
            points = [(x * u - y * v - 8.4, x * v + y * u + 3.5) for x, y in source]
            original = sh.Polygon(points)
            result = sh.union_all([sh.box(*row) for row in tiles(points)])
            self.assertTrue(result.covers(original))
            self.assertTrue(original.envelope.covers(result))

    def test_incomplete_clipping_falls_back_to_full_box(self):
        vertices = [(0, 0), (4, 0), (4, 5), (0, 2)]
        with patch("scripts.pcb_zone_tiles.sh.clip_by_rect", return_value=sh.box(0, 0, 2, 2)):
            self.assertEqual(tiles(vertices), [[0, 0, 4, 5]])

    def test_invalid_zone_stops_planning(self):
        for points in [
            [],
            [(0, 0), (1, 0), (2, 0)],
            [(0, 0), (1, 0), (math.nan, 1)],
            [(0, 0), (2, 2), (0, 2), (2, 0)],
        ]:
            with self.assertRaises(ValueError):
                tiles(points)


if __name__ == "__main__":
    unittest.main()
