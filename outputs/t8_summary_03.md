# Task 8: places to visit and precincts to stay, March (month 03)

## Request
- Month for reported incidents: March
- Hotel prices: check-in 2027-03-15, 3 nights, 2 guests, budget $250 a night (USD, before taxes and fees)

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
| 1 | Le Carrousel | attraction | 14 | True | 276 | 33 | Americana Inn | 139.0 | 1177.0 | 0.9807 |
| 2 | Diamond District | attraction | 18 | True | 273 | 27 | Americana Inn | 139.0 | 717.3 | 0.9771 |
| 3 | Stephen A. Schwarzman Building | attraction | 14 | True | 272 | 27 | Americana Inn | 139.0 | 1177.0 | 0.9759 |
| 4 | Bryant Park | attraction | 14 | True | 270 | 31 | Americana Inn | 139.0 | 1177.0 | 0.9735 |
| 5 | Times Square | attraction | 14 | True | 265 | 32 | Americana Inn | 139.0 | 1177.0 | 0.9675 |
| 6 | Times Square Ball | attraction | 14 | True | 260 | 30 | Americana Inn | 139.0 | 1177.0 | 0.9615 |
| 7 | Herald Square | park | 14 | True | 251 | 32 | Lamartine Chelsea | 123.0 | 1177.0 | 0.9558 |
| 8 | Madame Tussauds New York | museum | 14 | True | 243 | 30 | Americana Inn | 139.0 | 1177.0 | 0.941 |
| 9 | Channel Gardens | park | 18 | True | 242 | 21 | Americana Inn | 139.0 | 717.3 | 0.9398 |
| 10 | Top of the Rock | viewpoint | 18 | True | 240 | 21 | Americana Inn | 139.0 | 717.3 | 0.9374 |

## Top 5 precincts
| Rank | Precinct | Attractions | Avg reported incidents | Hotels within budget | Median nightly USD | Score | Note |
|---|---|---|---|---|---|---|---|
| 1 | Precinct 5 | 75 | 394.7 | 22 | 186.0 | 0.753 |  |
| 2 | Precinct 1 | 128 | 704.7 | 12 | 227.0 | 0.718 |  |
| 3 | Precinct 10 | 125 | 352.3 | 5 | 204.0 | 0.6862 |  |
| 4 | Precinct 18 | 38 | 717.3 | 18 | 214.0 | 0.5159 |  |
| 5 | Precinct 7 | 45 | 492.3 | 7 | 207.0 | 0.4344 |  |

## Summary (LLM, number-checked)
Le Carrousel (area 14) 139.0 1177.0, Diamond District (area 18) 139.0 717.3, Stephen A. Schwarzman Building (area 14) 139.0 1177.0, Bryant Park (area 14) 139.0 1177.0 and Times Square (area 14) 139.0 1177.0 are all within walking distance of many lodging options. The nearby Times Square Ball (area 14) 139.0 1177.0 and Herald Square (area 14) 123.0 1177.0 add extra buzz, while Madame Tussauds New York (area 14) 139.0 1177.0 offers a museum experience. Across the river, Channel Gardens (area 18) 139.0 717.3 and Top of the Rock (area 18) 139.0 717.3 provide scenic views. For stays that fit the $250 budget, Precinct 5 22 186.0 394.7, Precinct 1 12 227.0 704.7, Precinct 10 5 204.0 352.3, Precinct 18 18 214.0 717.3 and Precinct 7 7 207.0 492.3 each host a selection of affordable hotels and easy access to the attractions listed. Reported incidents are shown for each area, but reported incident counts do not measure personal risk.

_Verified by the shared number checker after 2 attempt(s); model openai/gpt-oss-120b, temperature 0._

## Data notes
- Precinct 116 opened on 2024-12-18. Its low historical counts and large seasonal ratio are not evidence of safety or a recurring seasonal pattern. Boundary changes also affect precincts 105 and 113. Display this warning with the rankings.

## Responsible use
Rankings use reported incidents, which do not measure personal risk, and they can stigmatise the people who live in a precinct. Treat them as one input among many.

Map and attraction data (c) OpenStreetMap contributors, ODbL.
