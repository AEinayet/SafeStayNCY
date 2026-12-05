"""Shared SafeStay configuration (Member 3 coordinates; everyone imports it).

One place for the assigned city, paths and model IDs, as the team checklist asks.
Keys are read from environment variables or a local .env file that git ignores.
Never print or return a key.
"""

import os
from pathlib import Path

GROUP = 47
CITY = "New York"
CITY_ALIASES = ("new york", "new york city", "nyc", "manhattan", "brooklyn",
                "queens", "the bronx", "bronx", "staten island")
AREA_KIND = "police precinct"          # area_id = addr_pct_cd as a string, e.g. "14"
CURRENCY = "USD"
INCIDENT_YEARS = (2022, 2024)          # Task 1 period, inclusive
TEMPERATURE_YEARS = (2020, 2024)       # Task 6 temperature period, inclusive
ZIP_NAME = "Group47-NewYork-GP2.zip"

ROOT = Path(__file__).resolve().parents[1]
DATA = os.path.join(ROOT, "data")
CACHE_ROOT = os.path.join(DATA, "cache")
OUTPUTS = os.path.join(ROOT, "outputs")
TESTS = os.path.join(ROOT, "tests")


def load_env(path=None):
    """Read KEY=VALUE lines from .env into os.environ (existing values win).

    A tiny parser so we need no extra package. Lines starting with # are skipped.
    """
    path = path or os.path.join(ROOT, ".env")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and v and k not in os.environ:
                os.environ[k] = v


def env(name, default=None):
    load_env()
    v = os.environ.get(name, "").strip()
    return v or default


# Models (the assignment: main model openai/gpt-oss-120b on Groq, temperature 0).
MAIN_PROVIDER = "groq"
GROQ_MODEL = env("GROQ_MODEL", "openai/gpt-oss-120b")
# Task 3's second model: Gemini Flash or a local Ollama model.
SECOND_PROVIDER = env("SECOND_PROVIDER", "gemini")
# gemini-2.5-flash is closed to new API users (HTTP 404, checked 2026-12-04);
# pinned to a fixed version (not "-latest") so Task 3 results are reproducible.
GEMINI_MODEL = env("GEMINI_MODEL", "gemini-3.5-flash")
OLLAMA_URL = env("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = env("OLLAMA_MODEL", "llama3.1:8b")
# Disclosed backup if Groq is unavailable (free model, no payment details).
# gpt-oss-120b is no longer free on OpenRouter (HTTP 404, checked 2026-12-04),
# so the backup is a free model; any use of it is disclosed as fallback_used.
OPENROUTER_MODEL = env("OPENROUTER_MODEL", "nvidia/nemotron-3-ultra-550b-a55b:free")
TEMPERATURE = 0

# Member 1 (Tasks 1, 2, 6) settings
INCIDENT_URL = "https://data.cityofnewyork.us/resource/qgea-i56i.json"
INCIDENT_DATE_FIELD = "cmplnt_fr_dt"
AREA_FIELD = "addr_pct_cd"
BOUNDARY_DATASET = "y76i-bdw7"
XOTELO_LOCATION_KEY = "g60763"
MAIN_MODEL = GROQ_MODEL
load_env()
