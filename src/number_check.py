"""Shared number checker (Member 3; used by Tasks 2, 5 and 8).

Rule: every number an LLM writes must be supported by the evidence it was sent
(result rows + validated request facts). A failed check never reaches the UI.

ROUNDING RULE (one rule for the whole team, also stated in the report):
  A number written with d decimal places is supported by an evidence value v
  when |v - written| <= 0.5 * 10^-d. So 412.67 supports "412.7", "413" and
  "412.67", but not "412.6" or "410". Thousands separators are ignored.
  * Percentages: "12.3%" is checked against evidence values as they are AND
    against value * 100 (so a share stored as 0.123 or as 12.3 both work).
  * Money: "$1,234.50" is checked as 1234.5. The currency sign is not checked.
  * Dates: ISO "2027-03-12" or "March 12, 2027" / "Mar 12" must match a date in
    the evidence or facts (without a year, month and day must match).
  * Derived numbers (differences, "35% higher" from a ratio) are NOT accepted.
    The prompts ask the model to quote numbers exactly as given.

ATTRIBUTION: membership alone does not prove a number is attached to the right
area or hotel. For each sentence, every number is linked to the nearest entity
mentioned before it (a precinct "Precinct 14" or a hotel/area name from the
rows); if that number is not in that entity's own row (or in the shared facts),
it is reported as misattributed and the check fails.

Numbers that are part of names are ignored: precinct ids right after
"Precinct", digits inside words (gpt-oss-120b, T4) and model names.
Spelled-out numbers ("five") are not checked; prompts ask for digits.
"""

import re
from datetime import date

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], 1)}
_MON_RE = (r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|"
           r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)")

ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})(?:[T ][\d:.+\-Z]*)?")
NAMED_DATE = re.compile(r"\b(" + _MON_RE + r")\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(\d{4}))?", re.I)
# A number: optional $, digits with optional thousands commas and decimals,
# optional % / "percent". Not preceded by a letter/digit/dot (skips T4, v1.2),
# not followed by a letter except unit-like suffixes.
NUMBER = re.compile(
    r"(?<![A-Za-z0-9_.])(\$\s?)?(-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?)"
    r"(\s?%|\s?percent\b)?(?:st|nd|rd|th|x|km|°F|°)?(?![A-Za-z0-9])")
PRECINCT = re.compile(r"\b(?:Precinct|Pct\.?)\s*#?\s*(\d{1,3})\b", re.I)
SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z$\d*|])|\n+")


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------
# Models often write non-breaking hyphens (2027‑03‑15), en/em dashes,
# minus signs and narrow no-break spaces; map them to plain ASCII first.
_UNICODE_FIX = str.maketrans({"‐": "-", "‑": "-", "‒": "-", "–": "-",
                              "—": "-", "―": "-", "−": "-",
                              " ": " ", " ": " ", " ": " ", " ": " "})


def normalize_text(text):
    return str(text).translate(_UNICODE_FIX)


def _month_num(name):
    name = name.lower().rstrip(".")
    for full, n in MONTHS.items():
        if full.startswith(name[:3]):
            return n
    return None


def extract_dates(text):
    """[(start, end, (year or None, month, day))] for ISO and named dates."""
    text = normalize_text(text)
    out = []
    for m in ISO_DATE.finditer(text):
        out.append((m.start(), m.end(), (int(m[1]), int(m[2]), int(m[3]))))
    for m in NAMED_DATE.finditer(text):
        if any(s <= m.start() < e for s, e, _ in out):
            continue
        mon, day = _month_num(m[1]), int(m[2])
        if mon and 1 <= day <= 31:
            out.append((m.start(), m.end(), (int(m[3]) if m[3] else None, mon, day)))
    return out


def extract_numbers(text):
    """Numbers in text, skipping dates and precinct ids.

    Returns [{"raw", "value", "decimals", "percent", "money", "start", "end"}].
    """
    text = normalize_text(text)
    skip = [(s, e) for s, e, _ in extract_dates(text)]
    skip += [(m.start(1), m.end(1)) for m in PRECINCT.finditer(text)]
    out = []
    for m in NUMBER.finditer(text):
        if any(s <= m.start(2) < e for s, e in skip):
            continue
        num = m[2].replace(",", "")
        out.append({"raw": m[0].strip(), "value": float(num),
                    "decimals": len(num.split(".")[1]) if "." in num else 0,
                    "percent": bool(m[3]), "money": bool(m[1]),
                    "start": m.start(), "end": m.end()})
    return out


def _walk(obj):
    """Yield every scalar inside nested dicts/lists/tuples (pandas-free)."""
    if isinstance(obj, dict):
        for v in obj.values():
            yield from _walk(v)
    elif isinstance(obj, (list, tuple, set)):
        for v in obj:
            yield from _walk(v)
    elif hasattr(obj, "to_dict"):                 # a pandas DataFrame/Series
        yield from _walk(obj.to_dict("records") if hasattr(obj, "columns") else obj.to_dict())
    else:
        yield obj


def evidence_values(obj):
    """(set of float values, set of (year, month, day) dates) found in obj."""
    nums, dates = set(), set()
    for v in _walk(obj):
        if v is None or isinstance(v, bool):
            continue
        if isinstance(v, (int, float)):
            if v == v:                               # skip NaN
                nums.add(float(v))
        elif isinstance(v, date):
            dates.add((v.year, v.month, v.day))
        elif isinstance(v, str):
            for _, _, d in extract_dates(v):
                dates.add(d)
            for n in extract_numbers(v):
                nums.add(n["value"])
            if re.fullmatch(r"\s*\d{1,3}\s*", v):   # precinct ids such as "14"
                nums.add(float(v))
    return nums, dates


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------
def supported(n, values):
    """True when number dict n is supported by a value under the rounding rule."""
    tol = 0.5 * 10 ** (-n["decimals"]) + 1e-9
    cands = values
    if n["percent"]:
        cands = values | {v * 100 for v in values}
    target = n["value"]
    return any(abs(v - target) <= tol for v in cands)


def _date_ok(d, dates):
    y, m, day = d
    return any((m, day) == (dm, dd) and (y is None or y == dy) for dy, dm, dd in dates)


def _entities(rows, id_key, name_keys):
    """[(label regex, row values)] so sentences can be matched to their entity."""
    ents = []

    def walk(obj):                       # nested rows (e.g. nearby hotels) are entities too
        if isinstance(obj, dict):
            yield obj
            for v in obj.values():
                yield from walk(v)
        elif isinstance(obj, (list, tuple)):
            for v in obj:
                yield from walk(v)

    for r in walk(list(rows or [])):
        vals, _ = evidence_values(r)
        pats = []
        rid = r.get(id_key)
        if rid is not None and str(rid).strip().isdigit():
            pats.append(re.compile(r"\b(?:Precinct|Pct\.?)\s*#?\s*0*" + str(int(str(rid).strip())) + r"\b", re.I))
        for k in name_keys:
            name = r.get(k)
            if isinstance(name, str) and len(name.strip()) >= 4 and not name.strip().isdigit() \
                    and not re.fullmatch(r"(?i)precinct\s*\d+", name.strip()):
                pats.append(re.compile(re.escape(name.strip()), re.I))
        if pats:
            ents.append((pats, vals))
    return ents


def check(text, rows, facts=None, id_key="area_id",
          name_keys=("neighbourhood", "name", "hotel_name"), structural=None):
    """Check LLM text against evidence rows and facts.

    rows        list of dicts (or a DataFrame) the LLM was given
    facts       dict of validated request facts (nights, dates, month, budget,
                years of the data period...) shared by every entity
    structural  extra allowed numbers (e.g. list sizes); ranks 1..len(rows)
                and 1..5 for "top 5" style phrases are always allowed

    Returns {"ok", "unsupported": [raw...], "misattributed": [{"number",
    "entity"}...], "bad_dates": [raw...], "numbers_checked": int}.
    """
    text = normalize_text(text)
    if hasattr(rows, "to_dict") and hasattr(rows, "columns"):
        rows = rows.to_dict("records")
    rows = list(rows or [])
    row_vals, row_dates = evidence_values(rows)
    fact_vals, fact_dates = evidence_values(facts or {})
    allowed_struct = {float(i) for i in range(0, max(len(rows), 10) + 1)}   # counts incl. "0 hotels"
    allowed_struct |= {float(x) for x in (structural or [])}
    all_vals = row_vals | fact_vals
    all_dates = row_dates | fact_dates

    unsupported, misattr, bad_dates = [], [], []
    nums = extract_numbers(text)
    for n in nums:
        is_struct = (n["decimals"] == 0 and not n["percent"] and not n["money"]
                     and n["value"] in allowed_struct)
        if not supported(n, all_vals) and not is_struct:
            unsupported.append(n["raw"])
    for s, e, d in extract_dates(text):
        if not _date_ok(d, all_dates):
            bad_dates.append(text[s:e])

    # Attribution: nearest entity mentioned earlier in the same sentence.
    ents = _entities(rows, id_key, name_keys)
    if ents:
        for sent in SENTENCE.split(text):
            mentions = []
            for pats, vals in ents:
                for p in pats:
                    for m in p.finditer(sent):
                        mentions.append((m.start(), m.group(0), vals))
            if not mentions:
                continue
            # Rows sharing a name (e.g. the same place in two tables) count as
            # one entity: a number may match any of their values.
            merged = {}
            for start, label, vals in mentions:
                key = (start, label.lower())
                merged[key] = merged.get(key, set()) | vals
            mentions = sorted(((k[0], label, merged[k]) for k, label in
                               {(m[0], m[1].lower()): m[1] for m in mentions}.items()),
                              key=lambda t: t[0])
            for n in extract_numbers(sent):
                before = [m for m in mentions if m[0] < n["start"]]
                owner = before[-1] if before else mentions[0]
                if supported(n, owner[2] | fact_vals):
                    continue
                if n["raw"] in unsupported:          # already reported
                    continue
                is_struct = n["decimals"] == 0 and n["value"] in allowed_struct
                if not is_struct:
                    misattr.append({"number": n["raw"], "entity": owner[1]})

    ok = not unsupported and not misattr and not bad_dates
    return {"ok": ok, "unsupported": unsupported, "misattributed": misattr,
            "bad_dates": bad_dates, "numbers_checked": len(nums)}


def explain(result):
    """One line describing a failed check (fed back to the model on retry)."""
    parts = []
    if result["unsupported"]:
        parts.append("numbers not in the data: " + ", ".join(result["unsupported"]))
    if result["misattributed"]:
        parts.append("numbers attached to the wrong item: " + ", ".join(
            f"{m['number']} (next to {m['entity']})" for m in result["misattributed"]))
    if result["bad_dates"]:
        parts.append("dates not in the data: " + ", ".join(result["bad_dates"]))
    return "; ".join(parts) or "all numbers supported"


RETRY_NOTE = ("\n\nYour previous answer failed the number check ({why}). "
              "Rewrite it using ONLY numbers copied exactly from the data above, "
              "each next to the item it belongs to. Do not compute new numbers.")


def checked_generate(generate, rows, facts=None, max_attempts=3, **check_kw):
    """Call generate(feedback) up to max_attempts times until the text passes.

    generate(feedback) must return the LLM text; feedback is "" on the first
    try, then a RETRY_NOTE describing what failed. Returns
    {"ok", "text" (None when every attempt failed), "attempts", "checks"}.
    A failed result must be shown as a clear failure / table only, never as text.
    """
    feedback, checks = "", []
    for attempt in range(1, max_attempts + 1):
        text = generate(feedback)
        res = check(text, rows, facts, **check_kw)
        checks.append({"attempt": attempt, **res})
        if res["ok"]:
            return {"ok": True, "text": text, "attempts": attempt, "checks": checks}
        feedback = RETRY_NOTE.format(why=explain(res))
    return {"ok": False, "text": None, "attempts": max_attempts, "checks": checks}
