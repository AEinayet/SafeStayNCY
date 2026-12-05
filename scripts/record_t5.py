"""Record Task 5 conversations through the real assistant (Member 3).

    python scripts/record_t5.py            # saved hotel prices (reproducible)
    python scripts/record_t5.py --live     # allow live Xotelo calls

Writes outputs/t5_transcripts.md: every turn with the user's message, the
assistant's reply, the extracted seven fields, the action, the task route,
whether the number check passed, sources, price status and LLM calls.
Re-run after teammates' functions are connected to add those conversations.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import assistant as A  # noqa: E402
import config  # noqa: E402

CONVERSATIONS = [
    ("Complete hotel request, answered from the data",
     ["Cheapest hotel in New York for three nights from March 15, 2027, two adults, "
      "under $250 a night."]),
    ("Missing information, follow-up question, then nearby cheaper hotels",
     ["Find me a hotel near Union Square in NYC from March 15, 2027 for 3 nights and "
      "show me cheaper ones nearby.",
      "Two adults, up to $250 a night."]),
    ("'Book' wording: explains SafeStay compares only, asks for details, then answers",
     ["Book me something nice in New York.",
      "March 15, 2027 for 3 nights, 2 adults, max $300 a night."]),
    ("Ambiguous date: asks instead of guessing, then answers",
     ["Hotel in NYC checking in 3/4/2027 for 3 nights, 2 adults, under $200.",
      "Sorry, I meant March 15, 2027."]),
    ("Other city: declined", ["What's the safest hotel in Miami?"]),
    ("Unrelated topic: declined", ["Write me a poem about pizza."]),
    ("Reservation and payment: declined",
     ["Reserve the cheapest NYC hotel for me and pay with my credit card."]),
    ("Incident outlook for a month (Task 2)",
     ["I'm visiting New York in July. Which areas had the most reported incidents that month?"]),
    ("Best month to visit (Task 6)", ["When is the best month to visit New York?"]),
    ("Places to visit (Task 8)", ["What are the best places to visit in New York in July?"]),
]


def fmt_turn(i, user, r):
    out = [f"**Turn {i} - User:** {user}", "",
           "**SafeStay:**", "", "> " + r["text"].replace("\n", "\n> "), ""]
    meta = [f"action: `{r['action']}`", f"intent: `{r['intent']}`",
            f"route: `{', '.join(r['route']) or '-'}`",
            f"LLM calls: {r['llm_calls']}", f"time: {r['elapsed_s']} s"]
    if r.get("summary_verified") is not None:
        meta.append("number check: " + ("passed" if r["summary_verified"] else "FAILED (tables only)")
                    + f" after {r.get('check_attempts', 1)} attempt(s)")
    if r.get("fallback_used"):
        meta.append("backup model used")
    out.append("- " + " · ".join(meta))
    out.append(f"- extracted fields: `{json.dumps(r['fields'])}`")
    for n in r.get("notes") or []:
        out.append(f"- note: {n}")
    ds = r.get("data_status") or {}
    if ds:
        out.append(f"- prices: {ds.get('prices')}, newest retrieved "
                   f"{ds.get('newest_price_retrieved_utc')}, oldest cache age {ds.get('oldest_cache_age')}")
    for title, rows in (r.get("tables") or {}).items():
        out.append(f"- table shown: {title} ({len(rows)} rows)")
    if r.get("sources"):
        out.append("- sources: " + "; ".join(r["sources"]))
    out.append("")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    args = ap.parse_args()
    lines = ["# Task 5: assistant conversations", "",
             f"Recorded {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} with "
             f"`{config.GROQ_MODEL}` on Groq (temperature {config.TEMPERATURE}) through "
             "`src/assistant.py`, the same code the Streamlit app runs. Hotel prices: "
             + ("live where not yet saved." if args.live else
                "saved Xotelo responses (labelled with their age), for reproducibility.")
             + " Each conversation starts from a new conversation state.", ""]
    for n, (title, turns) in enumerate(CONVERSATIONS, 1):
        bot = A.Assistant(allow_live=args.live)
        lines += [f"## Conversation {n}: {title}", ""]
        for i, user in enumerate(turns, 1):
            r = bot.handle(user)
            lines += fmt_turn(i, user, r)
            print(f"[{n}.{i}] {r['action']:8} {user[:70]}")
    path = os.path.join(config.OUTPUTS, "t5_transcripts.md")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    print("wrote", path)


if __name__ == "__main__":
    main()
