"""Fetch NYC attractions from OpenStreetMap (Overpass) once, cache, and summarise.

Usage (from the SafeStay folder):
    python3 scripts/fetch_overpass.py

Makes at most ONE Overpass call (none if data/cache/overpass/attractions_nyc.json
already exists), then writes data/processed/attractions.csv and prints counts.
"""
import json, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import places

print("Asking Overpass for NYC attractions (can take 30-90 s)...", flush=True)
rows, stats, meta = places.load_attractions(allow_live=True)
if meta is None:
    sys.exit(stats["error"])
print(f"Reply from {meta['cache_status']}, retrieved {meta['retrieved_utc']}")
print(json.dumps(places.summary(rows, stats), indent=2))
print("Saved", places.save_csv(rows))
print("Now upload data/cache/overpass/attractions_nyc.json to the project.")
