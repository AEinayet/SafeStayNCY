"""Number membership check, plus row-specific checks for Task 2 summaries.

Separate name avoids overwriting Member 3's number_check.py. They may reuse this helper.
This check does not establish that every qualitative statement is true.
"""
import re
from decimal import Decimal, InvalidOperation

NUMBER = re.compile(r"(?<![\w.])[-+−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?!\w)")
NUMBER_WORDS = {word: str(i) for i, word in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
UNSUPPORTED_WORDS = re.compile(r"\b(?:thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|billion|twice|thrice)\b", re.I)


def canonical(value):
    try:
        return Decimal(str(value).replace(",", "").replace("−", "-"))
    except InvalidOperation:
        return None


def numbers(text):
    found = [match.group() for match in NUMBER.finditer(text)]
    found += [NUMBER_WORDS[word.lower()] for word in re.findall(r"\b[a-zA-Z]+\b", text) if word.lower() in NUMBER_WORDS]
    return found


def check_numbers(text, rows):
    allowed = set()
    for row in rows:
        for value in row.values():
            if isinstance(value, bool) or value is None:
                continue
            if isinstance(value, (int, float)) or (isinstance(value, str) and re.fullmatch(r"\d+", value)):
                parsed = canonical(value)
                if parsed is not None and parsed.is_finite():
                    allowed.add(parsed)
    unsupported = [token for token in numbers(text) if canonical(token) not in allowed]
    unsupported += UNSUPPORTED_WORDS.findall(text)
    unsupported += re.findall(r"\b\d+(?:\.\d+)?[eE][-+]?\d+\b", text)
    return {"passed": not unsupported, "unsupported_numbers": unsupported, "checked_numbers": numbers(text)}
