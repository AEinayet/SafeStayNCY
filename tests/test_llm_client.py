import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import llm_client as L


def test_retry_wait_rules():
    assert L._retry_wait("HTTP 429 from api.groq.com: Please try again in 7.66s.", 0) == 8.16
    assert L._retry_wait("HTTP 429 ... try again in 1m2.5s", 0) == L.MAX_WAIT_S
    assert L._retry_wait("HTTP 503 from api.groq.com", 1) == 4
    assert L._retry_wait("HTTP 400 from api.groq.com: bad request", 0) is None


def test_parse_json_tolerates_fences():
    assert L.parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert L.parse_json('Sure: {"a": [1, 2]} done') == {"a": [1, 2]}
