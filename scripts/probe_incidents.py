"""Inspect public schema and aggregated coverage before a bulk download."""
import json
from src.config import ROOT, INCIDENT_URL
from src.data_api import DataAPI

api = DataAPI()
meta = api.get("https://data.cityofnewyork.us/api/views/qgea-i56i.json")
allowed = {"cmplnt_num", "cmplnt_fr_dt", "addr_pct_cd", "ofns_desc", "ky_cd", "pd_desc", "latitude", "longitude", "boro_nm"}
print("Dataset:", meta.get("name"))
print("Selected fields:", [(c["fieldName"], c["dataTypeName"]) for c in meta.get("columns", []) if c.get("fieldName") in allowed])
where = "cmplnt_fr_dt between '2022-01-01T00:00:00' and '2024-12-31T23:59:59'"
print("Rows:", api.get(INCIDENT_URL, {"$select": "count(*) as count", "$where": where}))
sample = api.get(INCIDENT_URL, {"$select": "cmplnt_fr_dt,addr_pct_cd,ofns_desc", "$where": where, "$limit": 5})
print("Five-record schema sample:", json.dumps(sample))
boundaries = api.get("https://data.cityofnewyork.us/resource/y76i-bdw7.geojson", {"$limit": 500})
print("Boundary features:", len(boundaries.get("features", [])))
print("Boundary first properties:", boundaries["features"][0]["properties"])
(ROOT / "data/boundaries/nyc_precincts.geojson").write_text(json.dumps(boundaries), encoding="utf-8")
