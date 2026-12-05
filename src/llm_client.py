"""Shared LLM client (Member 3; used by Tasks 2, 3, 5 and 8).

One function, chat(system, user), sends a system message (rules) and a user
message (question plus evidence) at temperature 0 to an OpenAI-compatible chat
endpoint. The same code serves Groq (main model), Gemini or Ollama (Task 3's
second model) and OpenRouter (disclosed backup) by swapping URL and model.

Every reply is cached through cache.py (prompt + model + settings form the key),
so a repeated request is answered from disk and the demo survives an outage.
Plain HTTP only: no agent or retrieval framework, as the assignment requires.
"""

import json
import re
import time

import cache
import config

PROVIDERS = {
    "groq": {"url": "https://api.groq.com/openai/v1/chat/completions",
             "key": "GROQ_API_KEY", "model": config.GROQ_MODEL},
    "gemini": {"url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
               "key": "GEMINI_API_KEY", "model": config.GEMINI_MODEL},
    "ollama": {"url": config.OLLAMA_URL.rstrip("/") + "/v1/chat/completions",
               "key": None, "model": config.OLLAMA_MODEL},
    "openrouter": {"url": "https://openrouter.ai/api/v1/chat/completions",
                   "key": "OPENROUTER_API_KEY", "model": config.OPENROUTER_MODEL},
}


class LLMError(RuntimeError):
    """No usable reply: missing key, service down, or empty answer."""


def _call(provider, system, user, model, temperature, json_mode, max_tokens,
          allow_live, use_cache, timeout):
    p = PROVIDERS[provider]
    key = config.env(p["key"]) if p["key"] else None
    missing_key = bool(p["key"]) and not key   # a cached reply still works without it
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    body = {"model": model or p["model"],
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
            "temperature": temperature}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if max_tokens:
        body["max_tokens"] = max_tokens
    rec = cache.request_json(f"llm_{provider}", p["url"], body=body,
                             headers=headers, allow_live=allow_live and not missing_key,
                             use_cache=use_cache, timeout=timeout)
    if rec is None:
        if missing_key and allow_live:
            raise LLMError(f"{p['key']} is not set. Copy .env.example to .env and add your key.")
        raise LLMError(f"No cached {provider} reply for this prompt and live calls are off.")
    try:
        text = rec["response"]["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError):
        raise LLMError(f"Unexpected {provider} reply shape: {str(rec['response'])[:200]}")
    if not text.strip():
        raise LLMError(f"{provider} returned an empty answer.")
    return {"text": text.strip(), "provider": provider, "model": body["model"],
            "temperature": temperature, "retrieved_utc": rec["retrieved_utc"],
            "source": rec["source"], "usage": rec["response"].get("usage")}


RATE_LIMIT_RETRIES = 3        # waits on HTTP 429 / 5xx before giving up on a provider
MAX_WAIT_S = 30
_WAIT_RE = re.compile(r"try again in (?:(\d+)m)?([\d.]+)s", re.I)


def _retry_wait(err, attempt):
    """Seconds to wait before retrying err, or None if it is not retryable."""
    msg = str(err)
    if "HTTP 429" not in msg and not re.search(r"HTTP 5\d\d", msg):
        return None
    m = _WAIT_RE.search(msg)
    if m:
        secs = int(m[1] or 0) * 60 + float(m[2])
        return min(MAX_WAIT_S, secs + 0.5)
    return min(MAX_WAIT_S, 2 * 2 ** attempt)


def _call_with_retry(provider, *args):
    for attempt in range(RATE_LIMIT_RETRIES + 1):
        try:
            return _call(provider, *args)
        except cache.ApiError as e:
            wait = _retry_wait(e, attempt)
            if wait is None or attempt == RATE_LIMIT_RETRIES:
                raise
            time.sleep(wait)


def chat(system, user, provider="groq", model=None, temperature=config.TEMPERATURE,
         json_mode=False, max_tokens=None, allow_live=True, use_cache=True,
         fallback=True, timeout=90):
    """Return {"text", "provider", "model", "temperature", "retrieved_utc",
    "source" ("live"/"cache"), "usage", "fallback_used"}.

    Rate limits (HTTP 429) and server errors are retried on the same provider,
    waiting as long as the provider asks (capped). Only then, if Groq still
    fails and fallback is True and an OpenRouter key exists, the same prompt
    goes to OpenRouter and fallback_used/fallback_reason say so (disclose it).
    Raises LLMError when no reply is available.
    """
    args = (system, user, model, temperature, json_mode, max_tokens, allow_live,
            use_cache, timeout)
    try:
        out = _call_with_retry(provider, *args)
        out["fallback_used"] = False
        return out
    except (LLMError, cache.ApiError) as first:
        if not (fallback and provider == "groq" and config.env("OPENROUTER_API_KEY")):
            raise LLMError(str(first)) from None
        try:
            out = _call_with_retry("openrouter", system, user, None, temperature, json_mode,
                                   max_tokens, allow_live, use_cache, timeout)
        except (LLMError, cache.ApiError) as second:
            raise LLMError(f"Groq failed ({first}); OpenRouter backup failed ({second})") from None
        out["fallback_used"] = True
        out["fallback_reason"] = str(first)
        return out


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)


def parse_json(text):
    """Parse a JSON object/array from model text, tolerating ```json fences or
    prose around it. Raises ValueError when no valid JSON is found."""
    t = _FENCE.sub("", text.strip())
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    starts = [i for i in (t.find("{"), t.find("[")) if i != -1]
    if starts:
        s = min(starts)
        end_ch = "}" if t[s] == "{" else "]"
        e = t.rfind(end_ch)
        if e > s:
            try:
                return json.loads(t[s:e + 1])
            except json.JSONDecodeError:
                pass
    raise ValueError("Model reply is not valid JSON")
