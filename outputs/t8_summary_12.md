# Task 8: places to visit and precincts to stay, December (month 12)

## Request
- Month for reported incidents: December
- Hotel prices: check-in 2027-03-15, 3 nights, 2 guests, budget $250 a night (USD, before taxes and fees)
- Note: hotel columns use the saved prices for check-in 2027-03-15, not December dates. Only the incident numbers change with the month.

## Data and sources
- Attractions: OpenStreetMap via the Overpass API (data (c) OpenStreetMap contributors, ODbL)
- Hotels and prices: Xotelo API (data.xotelo.com), saved replies for the searched dates
- Reported incidents: NYPD Complaint Data (qgea-i56i) 2022-2024, via Member 1's get_outlook
- Precinct boundaries: NYC Open Data, Police Precincts (y76i-bdw7)
- Attractions retrieved (UTC): 2026-12-04T04:51:11.904182+00:00
- Hotel prices: saved Xotelo prices (cache), retrieved 2026-12-03T23:01:09.773449+00:00 to 2026-12-04T01:32:12.800882+00:00 (oldest cache age 2 d 0 h)
- 2498 attractions in NYC precincts (1326 with a Wikipedia/Wikidata tag); 1001 hotels in NYC precincts, 447 priced for the dates, 137 within budget; 44 of 78 precincts have no hotel within budget.

## Scoring rules
- Attraction score = 1/3 Wikipedia/Wikidata tag (1 or 0) + 1/3 hotels within 1 km (divided by the largest count) + 1/3 cheapest nearby nightly price (cheapest = 1, most expensive = 0, none within 1 km = 0). Ties: more hotels, wiki tag, name, OSM id.
- Precinct score = 40% attractions (divided by the largest count) + 30% hotels within budget (divided by the largest count) + 30% fewer reported incidents (fewest = 1, most = 0). Median price is shown, not scored. Ties: fewer incidents, then precinct number.

## Top 10 attractions
| Rank | Attraction | Type | Precinct | Wiki | Hotels within 1 km | Within budget | Cheapest nearby hotel | Nightly USD | Avg reported incidents | Score |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Le Carrousel | attraction | 14 | True | 276 | 33 | Americana Inn | 139.0 | 1262.7 | 0.9807 |
| 2 | Diamond District | attraction | 18 | True | 273 | 27 | Americana Inn | 139.0 | 879.7 | 0.9771 |
| 3 | Stephen A. Schwarzman Building | attraction | 14 | True | 272 | 27 | Americana Inn | 139.0 | 1262.7 | 0.9759 |
| 4 | Bryant Park | attraction | 14 | True | 270 | 31 | Americana Inn | 139.0 | 1262.7 | 0.9735 |
| 5 | Times Square | attraction | 14 | True | 265 | 32 | Americana Inn | 139.0 | 1262.7 | 0.9675 |
| 6 | Times Square Ball | attraction | 14 | True | 260 | 30 | Americana Inn | 139.0 | 1262.7 | 0.9615 |
| 7 | Herald Square | park | 14 | True | 251 | 32 | Lamartine Chelsea | 123.0 | 1262.7 | 0.9558 |
| 8 | Madame Tussauds New York | museum | 14 | True | 243 | 30 | Americana Inn | 139.0 | 1262.7 | 0.941 |
| 9 | Channel Gardens | park | 18 | True | 242 | 21 | Americana Inn | 139.0 | 879.7 | 0.9398 |
| 10 | Top of the Rock | viewpoint | 18 | True | 240 | 21 | Americana Inn | 139.0 | 879.7 | 0.9374 |

## Top 5 precincts
| Rank | Precinct | Attractions | Avg reported incidents | Hotels within budget | Median nightly USD | Score | Note |
|---|---|---|---|---|---|---|---|
| 1 | Precinct 5 | 75 | 401.3 | 22 | 186.0 | 0.7466 |  |
| 2 | Precinct 1 | 128 | 720.3 | 12 | 227.0 | 0.7035 |  |
| 3 | Precinct 10 | 125 | 320.0 | 5 | 204.0 | 0.6895 |  |
| 4 | Precinct 18 | 38 | 879.7 | 18 | 214.0 | 0.4679 |  |
| 5 | Precinct 7 | 45 | 408.7 | 7 | 207.0 | 0.4466 |  |

## Summary (LLM, number-checked)
Le Carrousel 1, located in area 14, is a must‑see cultural spot and its cheapest nearby hotel, Americana Inn, costs 139.0 USD per night; the area averages 1262.7 reported incidents. Diamond District 2 in area 18 also offers a vibrant shopping experience, with the same 139.0 USD nightly rate and an average of 879.7 reported incidents. Times Square 5, another iconic venue in area 14, shares the 139.0 USD price point and 1262.7 reported incidents, while Top of the Rock 10 in area 18 provides stunning city views, a nightly cost of 139.0 USD and 879.7 reported incidents.  

Precinct 5 1 boasts 22 hotels within your 250.0 USD budget and a median nightly price of 186.0 USD; Precinct 1 2 offers 12 budget‑friendly hotels with a median of 227.0 USD; Precinct 10 3 has 5 such hotels at 204.0 USD median; Precinct 18 4 provides 18 budget options at 214.0 USD median; and Precinct 7 5 includes 7 budget hotels with a median of 207.0 USD.  

These precincts also host dozens of attractions, each with its own reported incidents. Reported incident counts do not measure personal risk.

_Verified by the shared number checker after 1 attempt(s); model openai/gpt-oss-120b, temperature 0._

## Data notes
- Precinct 116 opened on 2024-12-18. Its low historical counts and large seasonal ratio are not evidence of safety or a recurring seasonal pattern. Boundary changes also affect precincts 105 and 113. Display this warning with the rankings.

## Responsible use
Rankings use reported incidents, which do not measure personal risk, and they can stigmatise the people who live in a precinct. Treat them as one input among many.

Map and attraction data (c) OpenStreetMap contributors, ODbL.
