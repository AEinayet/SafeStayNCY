"""Assemble an editable text contribution from measured results, not invented examples."""
import json
import pandas as pd
from src.config import ROOT
from src.best_months import get_best_months
from src.outlook import get_outlook

folder = ROOT / "outputs"
audit = json.loads((folder / "t1_audit.json").read_text(encoding="utf-8"))
best = get_best_months()
outlooks = {m: get_outlook(m, include_summary=False) for m in (7, 12)}
sensitivity = []
for weight in (.25, .5, .75):
    result = get_best_months(temperature_weight=weight)
    sensitivity.append({"temperature_weight": weight, "incident_weight": 1-weight,
                        "first": result["top_three"][0]["month_name"], "second": result["top_three"][1]["month_name"], "third": result["top_three"][2]["month_name"]})
pd.DataFrame(sensitivity).to_csv(folder / "t6_weight_sensitivity.csv", index=False)
cleaning = "\n".join(f"{r['stage']}: {r['removed']:,} removed; {r['after']:,} remaining." for r in audit["cleaning"])
rank_text = []
for month, result in outlooks.items():
    rank_text.append(result["month_name"] + ":")
    for key, title in [("most_incidents", "Most incidents"), ("largest_seasonal_increase", "Largest seasonal increase"), ("fewest_incidents", "Fewest incidents")]:
        row = result["lists"][key][0]
        rank_text.append(f"  {title}: {row['neighbourhood']}; average {row['avg_incidents']:.1f}, city share {row['city_share_pct']:.2f}%, seasonal ratio {row['seasonal_ratio']:.3f}.")
months = "\n".join(f"{r['rank']:>2}. {r['month_name']:<10} {r['avg_temperature_f']:6.2f} F | {r['avg_incidents']:9.1f} incidents | score {r['combined_score']:.4f}" for r in best["rows"])
weights = "\n".join(f"Temperature {r['temperature_weight']:.0%}, incidents {r['incident_weight']:.0%}: {r['first']}, {r['second']}, {r['third']}" for r in sensitivity)
text = f'''GROUP 47 — NEW YORK — MEMBER 1 REPORT CONTRIBUTION
Tasks 1, 2, and 6. Merge this editable text into the team's final 10–15-page report PDF.
Add actual member names and the other members' results. This is not a standalone final report.

1. ROLE AND SYSTEM ARCHITECTURE
Member 1 supplies the incident-data foundation, monthly precinct outlook, and best-month
recommendations. The team app should call get_outlook(month) and get_best_months() or load
their saved JSON results. Task 4 uses the highest-total-incidents precinct IDs to exclude
those areas from its alternative hotel search; Task 8 joins monthly incident context by
precinct ID. Task 3 compares model estimates with the Task 1 table. Member 3 supplies the
final chat routing and whole-system evaluation, which are not measured by this contribution.

Suggested architecture labels for the team's diagram:
NYC incident API -> cached selected-field responses -> raw Parquet -> Spark cleaning and
classification -> precinct/year/month table -> Task 2 rankings and Task 6 monthly scoring.
Instructor temperature CSV -> NYC 2020–2024 monthly temperatures -> Task 6 scoring.
Task 2's 15 evidence rows -> Groq -> JSON/number/precinct checks -> verified prose or tables.
Tasks 2/4/6/8 -> Member 3's assistant and Streamlit chat/map interface.

2. DATA SOURCES AND INGESTION
We used NYPD Complaint Data Historic, dataset qgea-i56i, with cmplnt_fr_dt identifying the
incident date and addr_pct_cd identifying the police precinct. The requested period is
2022-01-01 through 2024-12-31. Selected fields are complaint identifier, source row ID,
date, precinct, offence code/description, police description, coordinates, and borough.
We do not request or analyze suspect/victim demographic fields. Raw inputs stay locally
under data/raw and are excluded from the final ZIP, as required by the assignment.

The API initially timed out when sorting the full three-year request. We therefore split
the date range into 36 non-overlapping monthly windows and paginated each with $limit=50000
and $offset until an empty page. The shared API client spaces request starts by at least
1.1 seconds, bounds concurrent monthly requests to three, saves timestamps/responses to
disk, and reuses its cache. Stable source-row ordering, unique downloaded row IDs, a
before/after source update timestamp, and the total source count provide completeness checks.
The completed download contained {audit['download']['downloaded_rows']:,} rows in {len(audit['download']['pages'])} nonempty pages.
Recorded completion: {audit['download']['finished_at']}.

NYC Police Precincts boundaries come from y76i-bdw7, retrieved
{audit['boundary_retrieved_at']}. We use all 78 current precinct geometries.
The instructor-provided city_temperature.csv contains 1,827 NYC daily observations from
2020–2024, with 366/365/365/365/366 rows by year. We filter City == "New York"; filtering
only State would also include Albany. The measured temperature range is 11.2–86.8 F.
There are no missing NYC calendar days after the temperature validation used here.

3. SPARK CLEANING AND CLASSIFICATION
All incident cleaning and aggregation use Spark. Complaint number is the duplicate key;
missing identifiers use a fingerprint of selected fields. We retain the lowest source
row ID deterministically, rather than asserting that it represents the newest version.
Cleaning losses are sequential, so the same record is not counted in multiple removal steps:

{cleaning}

The final {audit['clean_rows']:,} records span {audit['date_min']} through {audit['date_max']}.
The source query already filters dates, so zero missing-date removals describe the
retrieved scope only; they do not imply all records in the entire historic dataset have dates.

Coordinates must be numeric, globally valid, nonzero, and inside the union of NYC precinct
polygons. Our own ray-casting implementation handles Polygon/MultiPolygon geometries,
interior holes, and boundary points. A latitude-bucket index reduces edge scans while
preserving original geometry. We retain the reported precinct for aggregation. There are
{audit['coordinate_precinct_disagrees_with_reported']:,} records whose coordinate-derived precinct differs from the report's precinct.
These discrepancies are not silently reassigned. Current boundaries, geocoding, and
historical reporting can differ; the mismatch is a limitation of joining current hotel
locations to historical incident counts, not evidence that all these reports are incorrect.

Spark when() maps offence descriptions to crimes against persons, crimes against property,
or other. Assault, homicide, kidnapping, harassment, sexual offences, specified child-related
offences, and robbery are persons. Robbery is placed there because it involves force/threat.
Theft, damage, burglary, fraud, forgery, trespass, burglary tools, and jostling are property.
Remaining descriptions, including mixed public-order/drug/weapon offences and unknowns,
are other. This is our documented project taxonomy, not an official NYPD legal classification.
The complete observed mapping and counts are supplied in t1_offence_mapping.csv.
Retained category totals: persons {audit['category_totals']['crimes against persons']:,}; property
{audit['category_totals']['crimes against property']:,}; other {audit['category_totals']['other']:,}.

Spark groupBy produces totals per precinct/year/month. An offence-frequency window
selects the three most common offence types, breaking count ties alphabetically. We join
a complete precinct/month calendar so every precinct has 36 rows. The result contains
2,808 rows, with unique keys and category totals that reconcile to the clean-record total.
Zero denotes no retained record for that combination, not proof of consistent reporting.

4. TASK 2: MONTHLY OUTLOOK AND GROUNDED SUMMARY
For precinct p and calendar month m, A(p,m) is the sum of its counts for m in 2022, 2023,
and 2024 divided by 3. The city share is 100*A(p,m)/sum_p A(p,m). The usual-month baseline
B(p) is its total over the full period divided by 36. The seasonal ratio is A(p,m)/B(p).
A ratio above 1 means the chosen month exceeds that precinct's own average. Zero baselines
produce a null ratio, not infinity. All ranking ties use numeric precinct ID ascending.

The three lists contain the five highest averages, five highest seasonal ratios, and five
lowest averages. Each includes the persons/property/other split. The same precinct can
appear in different lists, preserving 15 evidence rows. Task 4 receives only the first
list's area IDs. Full-precision computed values remain in the CSV; LLM evidence rounds
averages to one decimal, city percentages to two, and ratios to three.

{chr(10).join(rank_text)}

Groq's openai/gpt-oss-120b receives a system prompt and a JSON user message containing
those 15 rows, with temperature 0. It returns three structured observations and a caution.
Each observation names its ranking list and precinct, copies its average/share/ratio,
and supplies traveler-friendly prose. The full prompt is in src/outlook.py; exact requests,
responses and retrieval times are in cache/member1_llm. The checker validates the JSON,
requires the correct rank-leading precinct and exact metric values, then checks numeric
membership within that precinct's row and across the full evidence. It rejects incorrect
or unsupported numbers and retries with a bounded limit. If validation cannot pass, the
app must show the computed tables alone. Numeric membership does not establish every
qualitative statement or causal interpretation, so we also review wording and expose limitations.
Monthly functions support all 12 months; July and December satisfy the two-month minimum.

5. TASK 6: TEMPERATURE AND INCIDENT SCORE
For each month, we average the supplied daily temperatures over 2020–2024 and calculate
absolute distance from 70 F. We separately average the city incident total across 2022–2024.
Each component is min-max scaled over the 12 months. A constant component has penalty zero.
The default score is 0.5*temperature_penalty + 0.5*incident_penalty, with lower scores better.
Equal weights give the two factors equal influence after scaling. They express a chosen
planning preference, not an estimated risk model or a statistically learned optimum.

Rank / month / temperature / average monthly incidents / score:
{months}

September, June, and February are the top three under this rule. February's low incident
count offsets its cold temperature; its score is only slightly below April's. This should
be explained rather than hidden. Raw counts also reflect month length: February has fewer
days, and the assignment's requested monthly totals are not incident-per-day rates.
Sensitivity to alternative weights is documented in t6_weight_sensitivity.csv:
{weights}

6. VALIDATION, RESPONSIBLE USE, AND INTEGRATION LIMITS
Tests cover ray casting with concavity, polygon holes and multiple parts; a synthetic
Spark cleaning pipeline with known removal counts; hand-calculated monthly denominators;
zero baselines; constant score components; invalid months; and incorrect generated
numbers/precinct references. Independent artifact checks reconcile the saved CSV/Parquet,
category totals, full calendar, scoring arithmetic and offline cached summary replay.
These checks are not Task 7's required test set; Member 3 must evaluate the integrated assistant.

Reported incident counts are not individual risk, and they are not adjusted for population,
visitor footfall, reporting behavior, area size, or exposure. Ranking areas may stigmatize
residents. We use neutral wording and make limitations visible rather than labeling places
safe/dangerous. NYC states that the new 116th Precinct opened on December 18, 2024, taking
areas previously served by precincts 105 and 113 [3]. Consequently, its tiny historical
averages and unusually high December seasonal ratio should not be interpreted as stable
safety or seasonal patterns. We retain the required arithmetic ranking and explicitly flag
the comparability problem. Historical dates appearing under precinct 116 in the downloaded
extract do not prove that the precinct was operating throughout those earlier years.

We cache calls, throttle them, use free services, keep keys in local environment variables,
and exclude credentials/raw incidents from the handoff. The final team responsible-use
section must also discuss terms for all services used by Members 2 and 3 and incorporate
Task 3's measured LLM comparison. Member 1's AI-use draft is separate; the student must
honestly record personal review and supply the full unedited development-chat transcript.

SOURCES
[1] NYPD Complaint Data Historic: https://data.cityofnewyork.us/resource/qgea-i56i.json
[2] NYC Police Precincts: https://data.cityofnewyork.us/resource/y76i-bdw7.geojson
[3] NYC Mayor's Office, December 18, 2024, new 116th Precinct opening:
https://www.nyc.gov/mayors-office/news/2024/12/mayor-adams-nypd-commissioner-tisch-ddc-commissioner-foley-open-new-116th-precinct-station-house
[4] Instructor-provided Group_Project_2_Dataset-1.zip, city_temperature.csv.
[5] Assignment: Group Project 2_CS4371.pdf, Tasks 1, 2, 6 and responsible-use requirements.
'''
(ROOT / "docs/Member1_Report_Contribution.txt").write_text(text, encoding="utf-8")
print("Saved report contribution and weight sensitivity table.")
