import unittest
import pandas as pd
from src.outlook import calculate_outlook, display_evidence, validate_summary
from src.best_months import calculate_best_months
from src.member1_number_check import check_numbers


def fixture():
    rows = []
    for area in ("1", "2"):
        for year in (2022, 2023, 2024):
            for month in range(1, 13):
                total = 20 if area == "1" and month == 7 else 10
                rows.append(dict(area_id=area, neighbourhood=f"Precinct {area}", year=year, month=month,
                                 total_incidents=total, persons_incidents=6, property_incidents=total-6, other_incidents=0))
    return pd.DataFrame(rows)


class AnalysisTests(unittest.TestCase):
    def test_monthly_denominators(self):
        table, lists = calculate_outlook(fixture(), 7)
        area = table.set_index("area_id").loc["1"]
        self.assertAlmostEqual(area.avg_incidents, 20)
        self.assertAlmostEqual(area.baseline_avg_incidents, 130/12)
        self.assertAlmostEqual(area.seasonal_ratio, 24/13)
        self.assertAlmostEqual(area.city_share_pct, 200/3)
        self.assertAlmostEqual(table.city_share_pct.sum(), 100)
        self.assertEqual(lists["most_incidents"][0]["area_id"], "1")
        self.assertEqual(lists["fewest_incidents"][0]["area_id"], "2")

    def test_zero_baseline_and_month_validation(self):
        data = fixture()
        fields = ["total_incidents", "persons_incidents", "property_incidents", "other_incidents"]
        data.loc[data.area_id == "2", fields] = 0
        table, lists = calculate_outlook(data, 7)
        self.assertTrue(pd.isna(table.set_index("area_id").loc["2"].seasonal_ratio))
        self.assertIsNone(lists["fewest_incidents"][0]["seasonal_ratio"])
        for month in (0, 13, True, "July"):
            with self.assertRaises(ValueError):
                calculate_outlook(data, month)

    def test_temperature_period_and_constant_component(self):
        data = fixture()
        temperatures = pd.DataFrame([dict(City="New York", Year=y, Month=m, Day=1, AvgTemperature=70)
                                     for y in range(2020, 2025) for m in range(1, 13)] +
                                    [dict(City="Albany", Year=2020, Month=1, Day=1, AvgTemperature=-99)])
        result, audit = calculate_best_months(data, temperatures)
        self.assertEqual(audit["nyc_daily_rows"], 60)
        self.assertTrue(result.temperature_penalty.eq(0).all())
        self.assertEqual(result.iloc[0].month, 1)
        self.assertEqual(result.iloc[-1].month, 7)
        self.assertAlmostEqual(result.iloc[-1].avg_incidents, 30)
        self.assertAlmostEqual(result.iloc[-1].combined_score, .5)

    def test_number_check_rejects_unsupported_values(self):
        row = {"area_id": "14", "avg_incidents": 1234.5, "city_share_pct": 5.0}
        self.assertTrue(check_numbers("Precinct 14 averages 1,234.5 incidents, a 5% share.", [row])["passed"])
        self.assertFalse(check_numbers("The average is 999.", [row])["passed"])
        self.assertFalse(check_numbers("There are 1e6 incidents.", [row])["passed"])
        self.assertFalse(check_numbers("There are fifty incidents.", [row])["passed"])
        self.assertFalse(check_numbers("The average is -1234.5.", [row])["passed"])

    def test_row_binding_rejects_wrong_precinct_or_metric(self):
        _, lists = calculate_outlook(fixture(), 7)
        evidence = display_evidence(lists)
        observations = []
        for row in evidence:
            if row["rank"] == 1:
                observations.append({key: row[key] for key in ["list_key", "area_id", "avg_incidents", "city_share_pct", "seasonal_ratio"]} |
                    {"text": f"Precinct {row['area_id']} averages {row['avg_incidents']} reported incidents, a {row['city_share_pct']}% share, with ratio {row['seasonal_ratio']}."})
        payload = {"observations": observations, "caution": "Reported incidents do not measure personal risk."}
        self.assertTrue(validate_summary(payload, evidence)["passed"])
        payload["observations"][0]["text"] = payload["observations"][0]["text"].replace("Precinct 1", "Precinct 2")
        self.assertFalse(validate_summary(payload, evidence)["passed"])


if __name__ == "__main__":
    unittest.main()
