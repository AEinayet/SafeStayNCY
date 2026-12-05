"""Package Member 1's validated work, with an explicit allowlist and secret scan."""
import json
import os
import zipfile
from src.config import ROOT

status = json.loads((ROOT / "outputs/verification_status.json").read_text(encoding="utf-8"))
assert status["passed"] and len(status["task2_months"]) == 12
files = [ROOT / name for name in (".env.example", ".gitignore", "requirements-lock.txt",
         "requirements-member1.txt", "run.cmd", "data/city_temperature.csv",
         "data/boundaries/nyc_precincts.geojson")]
for subfolder, pattern in [("src", "*.py"), ("scripts", "*.py"), ("tests", "*.py"),
                           ("libs", "*"), ("cache/member1_llm", "*.json"), ("cache/task1", "*.json")]:
    files.extend(p for p in (ROOT / subfolder).glob(pattern) if p.is_file())
files.extend(p for p in (ROOT / "outputs").rglob("*") if p.is_file() and p.name != ".gitkeep")
files.extend(ROOT / "docs" / name for name in ("Member1_Handoff.txt", "Member1_Report_Contribution.txt",
             "Member1_Demo_Notes.txt", "Member1_AI_Disclosure.txt", "Task1_Walkthrough.txt"))
readme = '''GROUP 47 / NEW YORK — MEMBER 1: TASKS 1, 2, 6
START WITH docs/Member1_Handoff.txt. It has exact import examples for Members 2 and 3.
This is NOT the final team submission. It contains Member 1's code/data/report contribution.

Install analysis dependencies in your own environment:
python -m pip install -r requirements-member1.txt
Then import get_outlook from src.outlook and get_best_months from src.best_months.
The saved data/functions can be used without Java or a new incident download.
To rerun Task 1, use Python 3.11, compatible Java, and requirements-lock.txt.

Run these in the extracted root to verify:
python -m scripts.verify_task1
python -m scripts.verify_member1
python -m unittest discover -s tests -p test_member1_analysis.py

All 12 months have cached, checked Task 2 summaries for offline replay. Use
get_outlook(month, allow_api=False) for offline integration; pass include_summary=False
for hotel/attraction joins with no LLM work. Do not display an unverified summary.
Always show the data-quality warning about precinct 116 and boundary comparability.

No actual .env, API keys, virtual environment, raw incident data, or full AI transcript
PDFs are included. Add the student's full transcript and completed AI-use disclosure to
the final team ZIP. The report contribution must be merged into the team's final PDF.
Preserve teammates' files when merging shared config/helpers. Do not overwrite app.py;
the unfinished app skeleton is intentionally not included in this handoff.
'''
secrets = [os.environ.get(key, "").encode() for key in ("SOCRATA_APP_TOKEN", "GROQ_API_KEY", "GEMINI_API_KEY") if os.environ.get(key)]
target = ROOT.parent / "Group47_NewYork_Member1_Complete_Handoff.zip"
with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
    archive.writestr("README_START_HERE.txt", readme)
    for path in sorted(set(files)):
        relative = path.relative_to(ROOT).as_posix()
        assert not relative.startswith(("data/raw/", ".venv/", ".runtime/", ".git/", "work/"))
        assert relative != ".env"
        content = path.read_bytes()
        assert not any(key in content for key in secrets), f"Credential detected in {relative}"
        archive.writestr(relative, content)
with zipfile.ZipFile(target) as archive:
    assert archive.testzip() is None
    count = len(archive.namelist())
print(f"Created {target.name}: {count} files; {target.stat().st_size:,} bytes; no credentials or raw incident data.")
