import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import geo

PRECINCTS = geo.load_precincts(os.path.join(ROOT, "data/processed/precincts.geojson"))


def test_square_and_hole():
    sq = {"type": "Polygon", "coordinates": [[(0, 0), (10, 0), (10, 10), (0, 10)],
                                              [(4, 4), (6, 4), (6, 6), (4, 6)]]}
    assert geo.point_in_multipolygon(2, 2, sq)
    assert not geo.point_in_multipolygon(5, 5, sq)   # in hole
    assert not geo.point_in_multipolygon(20, 5, sq)  # outside


def test_normalize():
    for v in ["1", " 1", 1, 1.0, "1.0"]:
        assert geo.normalize_area_id(v) == "1"
    assert geo.normalize_area_id(None) is None


def test_precinct_count():
    ids = [a for a, _ in PRECINCTS]
    assert len(ids) == 78 and len(set(ids)) == 78


def test_known_inside():
    # Times Square (~W 46th St) sits just north of the 14/18 line (W 45th)
    assert geo.find_area(40.7580, -73.9855, PRECINCTS) == "18"   # Midtown North
    assert geo.find_area(40.7506, -73.9935, PRECINCTS) == "14"   # Penn Station
    assert geo.find_area(40.7812, -73.9665, PRECINCTS) == "22"   # Central Park


def test_known_outside():
    assert geo.find_area(40.7440, -74.0324, PRECINCTS) is None  # Hoboken, NJ
    assert geo.find_area(40.40, -73.60, PRECINCTS) is None       # Atlantic Ocean
    assert geo.find_area(None, -73.9, PRECINCTS) is None         # missing coords


def test_no_double_match():
    pts = [(40.7580, -73.9855), (40.6782, -73.9442), (40.7282, -73.7949),
           (40.8448, -73.8648), (40.5795, -74.1502)]
    for lat, lon in pts:
        hits = [a for a, g in PRECINCTS if geo.point_in_multipolygon(lat, lon, g)]
        assert len(hits) == 1, (lat, lon, hits)


def test_haversine():
    assert geo.haversine_km(40.758, -73.9855, 40.758, -73.9855) == 0.0
    assert abs(geo.haversine_km(40.7580, -73.9855, 40.7484, -73.9857) - 1.07) < 0.02
    assert abs(geo.haversine_km(40.6413, -73.7781, 51.4700, -0.4543) - 5540) < 15
