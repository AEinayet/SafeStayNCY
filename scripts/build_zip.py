"""Build the submission archive Group47-NewYork-GP2.zip (Member 3).

    python scripts/build_zip.py            # build (refuses if a key is found)
    python scripts/build_zip.py --check    # only report what would be packed

Included: code, README files, requirements, .env.example, tests, outputs,
report PDF, ai_transcripts/, processed data and the API cache (if < 200 MB).
Excluded: .env and any other secrets file, virtual environments, git data,
caches of Python/pytest, the full raw incident data (any file or folder whose
name mentions incidents/complaints/qgea/socrata under data/), and single files
over 25 MB (reported).

Safety: every packed text file is searched for the actual values in .env and
for key-shaped strings (gsk_, AIza, sk-or-, sk-). Any hit aborts the build and
names the file (never the key).
"""

import argparse
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ZIP_NAME = "Group47-NewYork-GP2.zip"
TOP = "Group47-NewYork-GP2"
MAX_FILE_MB = 25
MAX_CACHE_MB = 200

INCLUDE = ["app.py", "README.md", "MEMBER2_README.md", "requirements.txt", ".env.example",
           ".gitignore", "report.pdf", "src", "scripts", "tests", "outputs", "data",
           "ai_transcripts"]
SKIP_DIRS = {".venv", "venv", "env", ".git", "__pycache__", ".pytest_cache", ".ipynb_checkpoints",
             ".vscode", ".idea", ".streamlit"}
SKIP_FILES = re.compile(r"(^\.env$|^\.env\.(?!example$)|\.key$|^secrets|\.pyc$|\.tmp$|^"
                        + re.escape(ZIP_NAME) + "$)", re.I)
RAW_INCIDENTS = re.compile(r"incident|complaint|qgea|socrata|nypd", re.I)
KEY_SHAPES = re.compile(r"(gsk_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_\-]{30,}|sk-or-[A-Za-z0-9\-]{20,}"
                        r"|sk-[A-Za-z0-9]{32,})")
TEXT_EXT = {".py", ".md", ".txt", ".json", ".csv", ".toml", ".cfg", ".ini", ".yml", ".yaml",
            ".html", ".geojson", ".example", ""}

REQUIRED_OUTPUTS = [
    "neighbourhood_month.parquet", "t1_summary.txt", "t3_llm_answers.json", "t3_comparison.csv",
    "t3_metrics.txt", "t4_hotels.csv", "t4_nearby.csv", "t5_transcripts.md",
    "t6_best_months.csv", "t7_evaluation.csv"]
REQUIRED_PATTERNS = [("t2_outlook_", ".csv"), ("t2_summary_", ".md"), ("t8_attractions_", ".csv"),
                     ("t8_neighbourhoods_", ".csv"), ("t8_summary_", ".md")]


def env_values():
    p = os.path.join(ROOT, ".env")
    vals = []
    if os.path.exists(p):
        for line in open(p, encoding="utf-8", errors="replace"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                v = line.split("=", 1)[1].strip().strip('"').strip("'")
                if len(v) >= 12:
                    vals.append(v)
    return vals


def collect():
    files, skipped = [], []
    for item in INCLUDE:
        path = os.path.join(ROOT, item)
        if not os.path.exists(path):
            continue
        if os.path.isfile(path):
            files.append(item)
            continue
        for dirpath, dirnames, filenames in os.walk(path):
            rel_dir = os.path.relpath(dirpath, ROOT).replace("\\", "/")
            keep = []
            for d in dirnames:
                rd = f"{rel_dir}/{d}"
                if d in SKIP_DIRS:
                    continue
                if rd.startswith("data/") and RAW_INCIDENTS.search(d):
                    skipped.append((rd + "/", "raw incident data"))
                    continue
                keep.append(d)
            dirnames[:] = keep
            for f in filenames:
                rel = f"{rel_dir}/{f}"
                full = os.path.join(dirpath, f)
                if SKIP_FILES.search(f):
                    skipped.append((rel, "secret/temporary file"))
                elif rel.startswith("data/") and RAW_INCIDENTS.search(f):
                    skipped.append((rel, "raw incident data"))
                elif os.path.getsize(full) > MAX_FILE_MB * 1024 * 1024:
                    skipped.append((rel, f"larger than {MAX_FILE_MB} MB"))
                else:
                    files.append(rel)
    return sorted(files), skipped


def scan_for_keys(files):
    secrets = env_values()
    hits = []
    for rel in files:
        if os.path.splitext(rel)[1].lower() not in TEXT_EXT:
            continue
        try:
            text = open(os.path.join(ROOT, rel), encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        if any(s in text for s in secrets):
            hits.append((rel, "contains a value from .env"))
        elif KEY_SHAPES.search(text):
            hits.append((rel, "contains a key-shaped string"))
    return hits


def missing_outputs():
    out = os.path.join(ROOT, "outputs")
    have = set(os.listdir(out)) if os.path.isdir(out) else set()
    miss = [f for f in REQUIRED_OUTPUTS if f not in have]
    for pre, ext in REQUIRED_PATTERNS:
        n = len([f for f in have if f.startswith(pre) and f.endswith(ext)])
        if n < 2:
            miss.append(f"{pre}MM{ext} (have {n}, need 2 months)")
    for extra in ("report.pdf", "ai_transcripts", "tests/evaluation_requests.json"):
        p = os.path.join(ROOT, extra)
        if not os.path.exists(p) or (os.path.isdir(p) and not os.listdir(p)):
            miss.append(extra)
    return miss


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    files, skipped = collect()
    size = sum(os.path.getsize(os.path.join(ROOT, f)) for f in files)
    cache = sum(os.path.getsize(os.path.join(ROOT, f)) for f in files if f.startswith("data/cache/"))
    print(f"{len(files)} files, {size / 1e6:.1f} MB (API cache {cache / 1e6:.1f} MB)")
    for rel, why in skipped:
        print(f"  excluded: {rel} ({why})")
    problems = False
    if cache > MAX_CACHE_MB * 1e6:
        print(f"STOP: API cache is over {MAX_CACHE_MB} MB; share a cache link instead.")
        problems = True
    hits = scan_for_keys(files)
    for rel, why in hits:
        print(f"STOP: {rel} {why}. Remove it before submitting.")
    problems |= bool(hits)
    miss = missing_outputs()
    if miss:
        print("Missing required items (the ZIP can be built, but the submission is incomplete):")
        for m in miss:
            print("  -", m)
    if problems:
        sys.exit(1)
    if args.check:
        print("Check only: no ZIP written.")
        return
    path = os.path.join(ROOT, ZIP_NAME)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in files:
            z.write(os.path.join(ROOT, rel), f"{TOP}/{rel}")
    print(f"wrote {path} ({os.path.getsize(path) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
