import unittest
from src.precinct_geometry import contains, prepare_ring, prepare_precincts, locate_precinct


class GeometryTests(unittest.TestCase):
    def test_concave_polygon(self):
        shape = [prepare_ring([(0, 0), (4, 0), (4, 1), (1, 1), (1, 4), (0, 4), (0, 0)])]
        self.assertTrue(contains(.5, 3, shape))
        self.assertFalse(contains(3, 3, shape))
        self.assertTrue(contains(1, 2, shape))

    def test_hole(self):
        shape = [prepare_ring([(0, 0), (4, 0), (4, 4), (0, 4), (0, 0)]),
                 prepare_ring([(1, 1), (3, 1), (3, 3), (1, 3), (1, 1)])]
        self.assertFalse(contains(2, 2, shape))
        self.assertTrue(contains(.5, .5, shape))
        self.assertTrue(contains(1, 2, shape))

    def test_multi_polygon_and_wrong_reported_area(self):
        polygons = [[[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]],
                    [[[3, 3], [4, 3], [4, 4], [3, 4], [3, 3]]]]
        data = {"features": [{"properties": {"precinct": "1"},
                               "geometry": {"type": "MultiPolygon", "coordinates": polygons}}]}
        prepared = prepare_precincts(data)
        self.assertEqual(locate_precinct(3.5, 3.5, "99", prepared), "1")
        self.assertIsNone(locate_precinct(2, 2, "1", prepared))


if __name__ == "__main__":
    unittest.main()
