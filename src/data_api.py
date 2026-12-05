"""Small disk-cached GET client. Never stores authentication headers."""
import hashlib
import json
import os
import time
import threading
from datetime import datetime, timezone

import requests
from src.config import ROOT


class DataAPI:
    def __init__(self, cache_dir=None):
        self.cache_dir = cache_dir or ROOT / "cache/task1"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "SafeStay-Group47-CS4371/1.0"})
        token = os.getenv("SOCRATA_APP_TOKEN", "").strip()
        if token:
            self.session.headers["X-App-Token"] = token
        self.last_call = 0.0
        self.call_lock = threading.Lock()

    def get(self, url, params=None, refresh=False):
        spec = {"url": url, "params": params or {}}
        digest = hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()
        target = self.cache_dir / (digest + ".json")
        if target.exists() and not refresh:
            record = json.loads(target.read_text(encoding="utf-8"))
            return record["response"]
        for attempt in range(5):
            with self.call_lock:
                time.sleep(max(0, 1.1 - (time.monotonic() - self.last_call)))
                self.last_call = time.monotonic()
            try:
                response = self.session.get(url, params=params, timeout=180)
            except requests.RequestException as exc:
                failure = self.cache_dir / f"{digest}.network{attempt}.{time.time_ns()}.json"
                failure.write_text(json.dumps({**spec, "retrieved_at": datetime.now(timezone.utc).isoformat(),
                                                "error_type": type(exc).__name__}), encoding="utf-8")
                if attempt < 4:
                    time.sleep(min(30, 2 ** (attempt + 1)))
                    continue
                raise RuntimeError("Data API could not be reached after retries; cached pages are retained.") from None
            try:
                body = response.json()
            except ValueError:
                body = {"text": response.text}
            # Do not preserve any credential a service might unexpectedly echo.
            raw = json.dumps(body)
            token = os.getenv("SOCRATA_APP_TOKEN", "")
            if token:
                body = json.loads(raw.replace(token, "[REDACTED]"))
            record = {**spec, "retrieved_at": datetime.now(timezone.utc).isoformat(),
                      "status": response.status_code, "response": body}
            if response.ok:
                tmp = target.with_suffix(".tmp")
                tmp.write_text(json.dumps(record), encoding="utf-8")
                tmp.replace(target)
                return body
            failure = target.with_name(f"{digest}.attempt{attempt}.{time.time_ns()}.error.json")
            failure.write_text(json.dumps(record), encoding="utf-8")
            if response.status_code in (429, 500, 502, 503, 504) and attempt < 4:
                time.sleep(min(30, 2 ** (attempt + 1)))
                continue
            raise RuntimeError(f"Public data API returned HTTP {response.status_code}; see cached error response.")

