import json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import llm_comparison as C

IDS = ["1", "5", "14", "75"]


def reply(items):
    return json.dumps({"ratings": items})


def test_validate_catches_coverage_problems():
    text = reply([{"area_id": "1", "rating": 3, "estimated_monthly_incidents": 100},
                  {"area_id": 14, "rating": 5, "estimated_monthly_incidents": 900},
                  {"area_id": "14", "rating": 4, "estimated_monthly_incidents": 800},
                  {"area_id": "999", "rating": 2, "estimated_monthly_incidents": 50},
                  {"area_id": "75", "rating": 7, "estimated_monthly_incidents": -1}])
    parsed, rep = C.validate(text, IDS)
    assert rep["valid_json"] and set(parsed) == {"1", "14"}
    assert rep["missing"] == ["5"] and rep["invented"] == ["999"]
    assert rep["duplicates"] == ["14"] and rep["bad_rating"] == ["75"] and rep["bad_estimate"] == ["75"]
    assert not C.report_ok(rep)
    assert C.validate("not json", IDS)[1]["valid_json"] is False


def test_spearman_ties_and_perfect():
    assert C.ranks([10, 20, 20, 30]) == [1.0, 2.5, 2.5, 4.0]
    assert abs(C.spearman([1, 2, 3, 4], [10, 20, 30, 40]) - 1) < 1e-9
    assert abs(C.spearman([4, 3, 2, 1], [10, 20, 30, 40]) + 1) < 1e-9
    assert C.spearman([3, 3, 3], [1, 2, 3]) is None


def test_metrics_top5_error_and_zero_truth():
    truth = {"1": 100.0, "5": 0.0, "14": 900.0, "75": 400.0}
    rec = {"answers": {"1": {"rating": 2, "estimated_monthly_incidents": 150},
                       "5": {"rating": 1, "estimated_monthly_incidents": 10},
                       "14": {"rating": 5, "estimated_monthly_incidents": 900}},
           "attempts": [{"validation": {"invented": [], "duplicates": []}}],
           "retries": 0, "final_ok": False}
    m = C.metrics(rec, truth, IDS)
    assert m["skipped"] == 1 and m["true_zero_excluded"] == 1
    assert m["median_pct_error"] == 25.0          # errors 50% and 0%
    assert m["true_top5"][0] == "14" and m["model_top5"][0] == "14"
    assert m["spearman_rating_vs_true"] == 1.0
