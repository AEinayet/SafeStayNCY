import json
from src.config import ROOT
from src.data_api import DataAPI
from src.precinct_geometry import prepare_precincts

data = DataAPI().get("https://data.cityofnewyork.us/resource/y76i-bdw7.geojson", {"$limit": 500})
areas = prepare_precincts(data)
(ROOT / "data/boundaries/nyc_precincts.geojson").write_text(json.dumps(data), encoding="utf-8")
print(f"Saved {len(areas)} NYC precinct boundaries.", flush=True)
