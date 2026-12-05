"""Create a narrowly scoped Task 1 handoff, never a full project submission."""
import json
import os
import zipfile
from src.config import ROOT

audit = json.loads((ROOT / "outputs/t1_audit.json").read_text(encoding="utf-8"))
assert audit["download"]["complete"], "Refuse to package incomplete data"
files = [".env.example", ".gitignore", "requirements-lock.txt", "run.cmd",
         "src/__init__.py", "src/config.py", "src/data_api.py", "src/spark_session.py",
         "src/precinct_geometry.py", "src/incidents.py", "scripts/__init__.py",
         "scripts/download_incidents.py", "scripts/download_boundaries.py",
         "docs/Task1_Walkthrough.txt", "data/boundaries/nyc_precincts.geojson",
         "libs/README.md", "libs/hadoop-bare-naked-local-fs-0.1.0.jar",
         "outputs/t1_summary.txt", "outputs/t1_audit.json", "outputs/t1_offence_mapping.csv",
         "outputs/neighbourhood_month.csv", "tests/test_incident_pipeline.py",
         "tests/test_precinct_geometry.py"]
files += [str(p.relative_to(ROOT)) for p in (ROOT / "outputs/neighbourhood_month.parquet").rglob("*") if p.is_file()]
readme = '''GROUP 47 - NEW YORK - TASK 1 HANDOFF ONLY
This is not the final project submission ZIP. Tasks 2-8, report, and AI transcripts
are not supplied by this handoff. The team's confirmed live demo is 10 minutes.

The complete outputs/neighbourhood_month.parquet DIRECTORY is the shared data input.
The optional CSV contains the same 14 columns. Join on area_id as a string; month is 1-12.
Read outputs/t1_summary.txt and docs/Task1_Walkthrough.txt before using the numbers.
Use all 36 monthly records per precinct for three-year averages. Current precinct
boundaries may differ historically; zero counts do not establish precinct activity.

Members 2 and 3: merge the source files with your project rather than blindly replacing
existing config/spark helpers. Raw incident data, API-response payloads, actual credentials,
and local Python environments are intentionally excluded. The downloader can recreate
the raw inputs; a fresh download needs a Socrata token and time for all 36 months.

To recreate the Windows environment, install Python 3.11 and compatible Java 8/11/17:
python -m venv .venv
.\\.venv\\Scripts\\python.exe -m pip install -r requirements-lock.txt
Copy .env.example to .env locally and fill your own token if rerunning ingestion.
Keep the libs/ adapter for Windows local Parquet I/O. See its README for provenance.
See docs/Task1_Walkthrough.txt for the three execution commands and all limitations.
'''
target = ROOT.parent / "Group47_NewYork_Task1_Handoff.zip"
secrets = [os.environ.get(name, "").encode() for name in ("SOCRATA_APP_TOKEN", "GROQ_API_KEY") if os.environ.get(name)]
with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
    archive.writestr("README_Task1.txt", readme)
    for name in files:
        path = ROOT / name
        content = path.read_bytes()
        assert not any(value in content for value in secrets), "Credential found in selected handoff file"
        archive.writestr(path.relative_to(ROOT).as_posix(), content)
with zipfile.ZipFile(target) as archive:
    assert archive.testzip() is None
    assert not any(n.endswith("/.env") or n == ".env" or n.startswith("data/raw/") for n in archive.namelist())
print(f"Created Task 1 handoff: {target.name} ({target.stat().st_size:,} bytes)")
