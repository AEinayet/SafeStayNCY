"""Direct Groq HTTP calls with timestamped disk cache and no framework."""
import hashlib
import json
import os
import threading
import time
from datetime import datetime, timezone
import requests
from src.config import ROOT, MAIN_MODEL

_lock = threading.Lock()
_last_call = 0.0


def chat_json(system, user, allow_api=True):
    global _last_call
    body = {"model": MAIN_MODEL, "temperature": 0, "max_completion_tokens": 2200,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    folder = ROOT / "cache/member1_llm"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{digest}.json"
    if target.exists():
        record = json.loads(target.read_text(encoding="utf-8"))
        return record["response"], {"cached": True, "retrieved_at": record["retrieved_at"], "cache_file": target.name, "api_calls": 0}
    if not allow_api:
        raise RuntimeError("No matching cached LLM response; offline mode shows tables only.")
    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key:
        raise RuntimeError("GROQ_API_KEY is missing from the local environment.")
    calls = 0
    for attempt in range(4):
        with _lock:
            time.sleep(max(0, 1.1 - (time.monotonic() - _last_call)))
            _last_call = time.monotonic()
        calls += 1
        try:
            reply = requests.post("https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {key}"}, json=body, timeout=90)
        except requests.RequestException as exc:
            raise RuntimeError(f"Groq request failed ({type(exc).__name__}); no answer shown.") from None
        raw = reply.text.replace(key, "[REDACTED]")
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = {"non_json_response": raw}
        stamp = datetime.now(timezone.utc).isoformat()
        record = {"url": "https://api.groq.com/openai/v1/chat/completions", "request": body,
                  "retrieved_at": stamp, "status": reply.status_code, "response": payload}
        if reply.ok:
            target.write_text(json.dumps(record, indent=2), encoding="utf-8")
            return payload, {"cached": False, "retrieved_at": stamp, "cache_file": target.name, "api_calls": calls}
        (folder / f"{digest}.attempt{attempt}.{time.time_ns()}.error.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
        if reply.status_code in (429, 500, 502, 503, 504) and attempt < 3:
            try:
                delay = min(60, max(2, float(reply.headers.get("Retry-After", 10 * (attempt + 1)))))
            except ValueError:
                delay = 10 * (attempt + 1)
            time.sleep(delay)
            continue
        raise RuntimeError(f"Groq HTTP {reply.status_code}; response cached, no unverified answer shown.")
