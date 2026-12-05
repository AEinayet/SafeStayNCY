"""Verify credentials with small official API requests; never print credentials."""
import json
import os
from datetime import datetime, timezone

import requests

from src.config import ROOT, INCIDENT_URL, MAIN_MODEL


def main():
    missing = [name for name in ("SOCRATA_APP_TOKEN", "GROQ_API_KEY")
               if not os.getenv(name, "").strip()]
    if missing:
        print("Missing values in .env: " + ", ".join(missing))
        return 1

    folder = ROOT / "cache" / "credential_checks"
    folder.mkdir(parents=True, exist_ok=True)
    tests = [
        ("NYC Open Data", "nyc", "GET", INCIDENT_URL,
         {"X-App-Token": os.environ["SOCRATA_APP_TOKEN"]},
         {"params": {"$select": "cmplnt_fr_dt,addr_pct_cd", "$limit": 1,
                     "$where": "cmplnt_fr_dt between '2022-01-01T00:00:00' and '2024-12-31T23:59:59'"}}),
        ("Groq", "groq", "POST", "https://api.groq.com/openai/v1/chat/completions",
         {"Authorization": "Bearer " + os.environ["GROQ_API_KEY"]},
         {"json": {"model": MAIN_MODEL, "temperature": 0, "max_completion_tokens": 256,
                   "messages": [{"role": "system", "content": "This is a connection test. Reply only OK."},
                                {"role": "user", "content": "Reply OK."}]}}),
    ]
    passed = True
    for label, name, method, url, headers, args in tests:
        timestamp = datetime.now(timezone.utc)
        try:
            response = requests.request(method, url, headers=headers, timeout=90, **args)
            body = response.text
            # Guard against any service unexpectedly echoing a credential.
            for key in ("SOCRATA_APP_TOKEN", "GROQ_API_KEY"):
                body = body.replace(os.environ[key], "[REDACTED]")
            try:
                payload = json.loads(body)
            except ValueError:
                payload = {"non_json_response": body}
            record = {"retrieved_at": timestamp.isoformat(), "service": label,
                      "url": url, "request": args, "http_status": response.status_code,
                      "response": payload}
            (folder / f"{name}_{timestamp.strftime('%Y%m%dT%H%M%S%fZ')}.json").write_text(
                json.dumps(record, indent=2), encoding="utf-8")
            if response.ok:
                if name == "nyc":
                    valid = isinstance(payload, list) and len(payload) == 1
                else:
                    valid = bool(payload.get("choices", [{}])[0].get("message", {}).get("content", "").strip())
                passed = passed and valid
                print(f"{'OK' if valid else 'CHECK'}: {label} HTTP {response.status_code}; "
                      + ("one incident date/precinct sample returned" if name == "nyc" and valid
                         else "model returned a text response" if valid else "unexpected response structure"))
            else:
                passed = False
                print(f"FAILED: {label} HTTP {response.status_code}.")
                print("Check credential/permissions for 401 or 403; free-tier quota for 429; service/model availability for other errors.")
        except requests.RequestException as exc:
            passed = False
            print(f"FAILED: {label}: {type(exc).__name__}. No credentials displayed.")
    print("Responses saved under cache/credential_checks; this does not download the full dataset.")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
