# SafeStay NYC: an LLM-assisted trip planner built on open city data

CS4371 Group Project 2 · **Group 47 · New York City**

SafeStay answers trip questions about New York in plain English. It finds and compares hotel
prices, reports incidents by police precinct for a month, recommends the best months to visit,
and ranks places to see and areas to stay. Every number it shows comes from processed data or
an API response, never from the language model's memory. SafeStay **searches and compares
only**: it never makes reservations or asks for payment details.

Areas are **NYPD police precincts** (`area_id` = precinct number as a string, e.g. `"14"`,
shown as "Precinct 14").

## 1. Setup (Windows, macOS or Linux)

Requires **Python 3.10+** (tested on 3.12). Task 1 also needs **Java 17** for PySpark.

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
source .venv/bin/activate

pip install -r requirements.txt
```

### API keys

Copy `.env.example` to `.env` and fill in your own keys. All services are free and need no
payment details. `.env` is ignored by git and is **never** included in the submission.

| Variable | Used for | Get one at |
|---|---|---|
| `GROQ_API_KEY` | main model `openai/gpt-oss-120b` (Tasks 2, 3, 5, 8) | https://console.groq.com/keys |
| `GEMINI_API_KEY` | Task 3 second model `gemini-3.5-flash` | https://aistudio.google.com/apikey |
| `OPENROUTER_API_KEY` | optional backup if Groq is down (free model, disclosed when used) | https://openrouter.ai/settings/keys |
| `SOCRATA_APP_TOKEN` | Task 1 incident download | https://data.cityofnewyork.us/profile/edit/developer_settings |

Without keys, everything already in `data/cache/` still works: every API reply is cached
with its request and retrieval time, and cached replies are reused.

## 2. Run the app

```bash
streamlit run app.py
```

Opens at http://localhost:8501 (local only; not deployed).

- **Assistant tab**: chat. Ask e.g. *"Cheapest hotel in New York for three nights from March 15,
  2027, two adults, under $250 a night."* Each answer shows its sources, result tables, and
  price retrieval time, live/cached status and cache age. **New conversation** clears the chat.
  **Live hotel prices** is off by default (saved prices, labelled with their age).
- **Map tab**: month, nightly budget, dates and guests. Hotels in blue, attractions in green,
  with the top-10 attractions and top-5 precincts tables below.

## 3. Run each task

Run from the project folder with the virtual environment active.

| Task | Owner | Command | Outputs (`outputs/`) |
|---|---|---|---|
| 1 Incidents (Spark) | Member 1 | *see Member 1 section below* | `neighbourhood_month.parquet`, `t1_summary.txt` |
| 2 Monthly outlook | Member 1 | *see Member 1 section below* | `t2_outlook_MM.csv`, `t2_summary_MM.md` |
| 3 LLMs vs data | Member 3 | `python src/llm_comparison.py` | `t3_llm_answers.json`, `t3_comparison.csv`, `t3_metrics.txt` |
| 4 Hotels | Member 2 | `python scripts/run_t4.py --check-in 2027-03-15 --nights 3 --guests 2 --budget 250 --month 3` | `t4_hotels.csv`, `t4_nearby.csv`, `t4_search_summary.json` |
| 5 Assistant + app | Member 3 | `streamlit run app.py`; transcripts: `python scripts/record_t5.py` | `t5_transcripts.md` |
| 6 Best months | Member 1 | *see Member 1 section below* | `t6_best_months.csv` |
| 7 Evaluation | Member 3 | `python tests/run_evaluation.py` | `t7_evaluation.csv`, `t7_summary.txt` |
| 8 Places + areas | Member 2 | `python scripts/fetch_overpass.py`, `python scripts/run_t8_hotels.py --check-in 2027-03-15 --nights 3 --guests 2 --budget 250` | `t8_attractions_MM.csv`, `t8_neighbourhoods_MM.csv`, `t8_summary_MM.md` |

Notes:
- `python src/llm_comparison.py --only no_data` runs Task 3's no-data condition alone. The
  with-data condition and the metrics run when `outputs/neighbourhood_month.parquet` exists.
- `python tests/run_evaluation.py --live` lets the evaluation fetch hotel prices that are not
  saved yet. Without `--live` it uses saved responses only, so scores are reproducible.
- Member 2's details: see `MEMBER2_README.md`.

### Member 1 (Tasks 1, 2, 6)

*To be completed by Member 1: commands for the incident download and Spark cleaning, Task 2
months and Task 6.*

### Tests

```bash
pytest tests -q
```

The tests use fake APIs and never call the internet.

## 4. Function interfaces

All areas join on `area_id` (string precinct number). Months are integers 1-12, dates are
`YYYY-MM-DD`, money is USD.

| Function | Module | Returns |
|---|---|---|
| `get_outlook(month)` | `src/outlook.py` (Member 1) | precinct table (total/persons/property/other averages, city share, seasonal ratio), three top-5 lists, top-5 ids by total, verified summary, sources |
| `get_best_months()` | `src/best_months.py` (Member 1) | 12 rows: 2020-2024 temperature average, 2022-2024 incident average, component scores, score, rank; top three |
| `search_hotels(check_in, nights, guests, budget, month)` | `src/hotels.py` (Member 2) | `hotels` within budget cheapest first, `answer_a` cheapest, `answer_b` cheapest outside the month's top-5 precincts, `message`, `sources`, `data_status` (live/cached, retrieval times, cache age) |
| `nearby_hotels(hotel_id, check_in, nights, guests, budget=None)` | `src/hotels.py` (Member 2) | `selected`, other `hotels` within 2 km cheapest first with `distance_km`, `message`, `sources` |
| `get_places(month, check_in, nights, guests, budget)` | `src/places.py` (Member 2) | attraction and precinct rankings, map points, top-10 / top-5 evidence, verified summary, sources |
| `Assistant().handle(message)` | `src/assistant.py` (Member 3) | `action` (answer/ask/decline/error), `text`, the seven `fields`, `route`, `tables`, `sources`, `data_status`, `check`, `llm_calls`, `api_calls`, `elapsed_s` |
| `check(text, rows, facts)` | `src/number_check.py` (Member 3) | `ok`, `unsupported`, `misattributed`, `bad_dates` |

Price convention (Task 4): nightly rate per room in USD for the stated adults, **before taxes
and fees** (Xotelo does not report them); stay total = nightly rate × nights; a hotel's price
is its cheapest booking site. The assistant maps the extracted field `max_price_per_night` to
the `budget` argument.

**Number check rounding rule:** a number written with *d* decimals is supported when it is
within 0.5 × 10^-d of a value in the evidence (812.67 supports "812.7" and "813", not "812.6").
Percentages are compared to values and values × 100; dates must match exactly; numbers placed
next to the wrong precinct or hotel fail.

## 5. Project structure

```
app.py                  Streamlit app (Member 3)
src/
  config.py             city, paths, model ids; reads .env (Member 3)
  cache.py              shared request + cache helper, >= 1 s between calls (Member 3)
  llm_client.py         one chat() for Groq / Gemini / Ollama / OpenRouter, temperature 0 (Member 3)
  number_check.py       numbers in LLM text must match the evidence (Member 3, used by all)
  assistant.py          Task 5: extract -> validate -> route -> checked answer (Member 3)
  llm_comparison.py     Task 3 (Member 3)
  geo.py, hotels.py, places.py              Tasks 4 and 8 (Member 2)
  incidents.py, outlook.py, best_months.py  Tasks 1, 2 and 6 (Member 1)
scripts/                task runners (record_t5.py, run_t4.py, fetch_*.py, run_t8_hotels.py)
tests/                  pytest tests, evaluation_requests.json, run_evaluation.py
data/raw, data/processed, data/cache    source files and every cached API reply
outputs/                required Task 1-8 results
ai_transcripts/         full AI chat PDFs (<Member>-<Tool>-<Number>.pdf)
```

## 6. Data sources and responsible use

- NYPD Complaint Data (NYC Open Data `qgea-i56i`), 2022-2024. Demographic fields are never
  requested or used.
- NYC Police Precincts boundaries (NYC Open Data `y76i-bdw7`).
- Daily temperatures `city_temperature.csv` (course dataset), New York, 2020-2024.
- Hotel prices: Xotelo API (`data.xotelo.com`), location `g60763`.
- Attractions: © OpenStreetMap contributors (ODbL), via the Overpass API. Basemap © CARTO.
- Language models: Groq (`openai/gpt-oss-120b`), Google Gemini (`gemini-3.5-flash`),
  OpenRouter free backup (disclosed when used).

Incident figures are **reported incidents**, not a measure of personal risk or a guarantee of
safety, and ranking areas by them can stigmatise the people who live there. SafeStay calls each
service within its free tier, caches every reply, and waits at least one second between calls
to the same service.

## 7. Submission

```bash
python scripts/build_zip.py
```

Builds `Group47-NewYork-GP2.zip` with the code, README, outputs, report, AI transcripts and API
cache. It excludes `.env`, the virtual environment and the full raw incident data, and refuses
to build if anything that looks like an API key is found.
