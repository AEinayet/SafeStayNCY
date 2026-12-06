# Group 47, New York: Member 3 report contribution (Mamoudou)

Tasks 3, 5 and 7, the Streamlit app, and the shared helpers (cache, LLM client, number checker).
This text is meant to be merged into the team's 10 to 15 page report. All numbers come from files in `outputs/`.

## 1. Role and system architecture

Member 3 built the parts that turn the team's modules into one system:

- **Shared helpers**, used by every member: `src/cache.py`, `src/llm_client.py` and `src/number_check.py`.
- **The assistant** (`src/assistant.py`) and **the web app** (`app.py`, Task 5).
- **The LLM comparison** (`src/llm_comparison.py`, Task 3).
- **The evaluation** (`tests/evaluation_requests.json` and `tests/run_evaluation.py`, Task 7).

Labels for the team's architecture diagram:

```
User message -> app.py (Streamlit chat) -> Assistant.handle()
  -> LLM call 1 (gpt-oss-120b, Groq): extract 7 fields + intent as JSON
  -> Python validation: dates, nights, guests, budget, city
  -> ask a follow-up question | decline | route
  -> adapters: get_outlook (T2) | get_best_months (T6) | search_hotels + nearby_hotels (T4) | get_places (T8)
  -> LLM call 2: answer from the returned rows only
  -> number_check: every number, date and attribution verified (up to 3 attempts)
  -> verified text, or the tables alone if no attempt passes
Map tab: search_hotels + get_places -> pydeck map (hotels blue, attractions green) + top-10 / top-5 tables
Every API and LLM call -> cache.py (disk cache, retrieval time, at least 1 s between calls)
```

The assistant reaches teammates' code only through the agreed functions. One adapter maps the extracted
`max_price_per_night` field to `budget`. If a function is missing or fails, the assistant says that part
is unavailable rather than inventing an answer.

## 2. Shared helpers

**Cache.** `cache.request_json()` reads from the cache first. It saves each response under
`data/cache/<service>/` with the request parameters and the retrieval time (UTC), and waits at least
1 second between live calls to the same service. Keys are sent only in request headers and are never
written to the cache. A check in the ZIP script scans every packed file for `.env` values and
key-shaped strings, and it found none. Price answers show the cache age, so a reused price is never
presented as live.

**LLM client.** One function, `chat(system, user, provider, ...)`, sends a system message (the rules)
and a user message (the request plus evidence) at temperature 0. It uses plain HTTPS through `urllib`,
with no agent framework, and the same code serves several providers:

- **Main model:** `openai/gpt-oss-120b` on Groq.
- **Task 3's second model:** `gemini-3.5-flash`, through Google's OpenAI-compatible endpoint. We first
  tried `gemini-2.5-flash`, but on 2026-12-04 it returned HTTP 404 because it is closed to new API
  users, so we pinned the next fixed version.
- **Disclosed backup:** `nvidia/nemotron-3-ultra-550b-a55b:free` on OpenRouter, because the free
  `gpt-oss-120b` route on OpenRouter had been removed (HTTP 404).

When Groq returns HTTP 429 or 5xx, the client waits as long as the "try again in Xs" message says
(at most 30 s), up to 3 times, before switching to the backup. Every backup use is recorded as
`fallback_used`, with the reason, in the app and in the evaluation CSV.

**Number checker** (`number_check.py`). This is the only gate between LLM text and the screen, used for
Tasks 2, 5 and 8:

- **Numbers:** a number written with *d* decimals is supported if it lies within 0.5 × 10^-d of a value
  in the evidence rows. So "$207" matches 207.0, and "1289.7" matches 1289.73.
- **Percentages** are compared against both *v* and *v* × 100.
- **Dates** must equal a date in the evidence or in the request.
- **Attribution:** each number is linked to the nearest entity (precinct, hotel or attraction) mentioned
  before it in the same sentence, and must belong to that entity's row. This catches correct numbers
  attached to the wrong place.
- **Normalisation:** Unicode hyphens and spaces are converted first, because gpt-oss writes dates such
  as 2027‑03‑15 with U+2011.
- **Small counts:** small whole numbers up to the number of rows (for example "top 5" or "0 cheaper
  hotels") are accepted as counts.
- **On failure:** the model gets the list of offending numbers and up to 2 more attempts. If none
  passes, the app shows the result tables with "I couldn't write a summary whose numbers all match the
  data". It fails closed. Nine unit tests cover the checker.

## 3. Task 5: assistant and web app

**LLM call 1 (extraction).** The system prompt asks for one JSON object with:

- the seven required fields: `city`, `check_in`, `nights`, `guests`, `max_price_per_night`, `month` and
  `preferences`;
- routing hints: `intent` (hotels, outlook, best_months, places, off_topic, payment or unclear), whether
  the user wants nearby hotels, a landmark, which outlook list, a precinct, and whether they want an area
  to stay in.

The user message contains the previous conversation state, the new message, and date hints (today,
next weekend's Friday, next Friday, next month), so "next weekend" is resolved in code and never guessed.
Key rules in the prompt:

- Copy any named city exactly ("Miami" stays "Miami", so it can be declined).
- Never infer the city from a landmark.
- Set an ambiguous numeric date such as 3/4/2027 to null.
- Keep invalid numbers as stated (0 nights, a $0 budget), so Python can reject them.
- Treat "book me ..." as a price comparison, not a booking.

If the JSON does not parse, the call is retried once.

**Validation in Python** (not the LLM):

- The check-in date must be in the future and at most 335 days ahead (Xotelo's price window).
- Nights must be between 1 and 30, guests between 1 and 8, and the budget above $0.
- The city must be one of the New York names.
- A regular-expression check also catches ambiguous dates the model may have filled in, and payment
  wording.

The assistant then:

- **declines** other cities, off-topic requests and any request to reserve or pay;
- **asks** only for the fields the chosen task needs: hotels need dates, nights, guests and budget; the
  outlook needs only a month;
- otherwise **routes** the request.

The conversation state carries over between turns, so a follow-up such as "Two adults, up to $250 a
night" completes an earlier request.

**LLM call 2 (answer).** The prompt gives the request, the notes and an EVIDENCE JSON holding only the
rows the task functions returned. The rules:

- copy every number exactly, next to its item;
- never compute new numbers;
- say "reported incidents", never "dangerous" or "safe";
- prices are USD per night before taxes and fees;
- SafeStay never books;
- at most 120 words.

The reply then goes through the number checker. For "near Union Square", the landmark's coordinates come
from Member 2's attraction file, the hotel list is sorted by distance, and `nearby_hotels` adds cheaper
hotels within 2 km.

**App** (`streamlit run app.py`).

- **Assistant tab:**
  - the chat is kept in `st.session_state`, with a New conversation button and a live-price switch;
  - each answer shows whether it passed the number check, any notes, the price retrieval time and cache
    age, and a "Results and sources" panel with the tables and the number of LLM calls.
- **Map tab:**
  - month, budget, dates and guests controls;
  - hotels within budget in blue and attractions in green, with an OpenStreetMap credit;
  - Member 2's top-10 attractions and top-5 precincts, the sources, and the disclaimer that incident
    counts are not a measure of personal risk.
- Keys are never displayed.

`outputs/t5_transcripts.md` records 10 conversations with 13 turns:

- complete requests;
- a missing-field follow-up, and a three-turn exchange;
- an ambiguous date;
- declines for Miami, a poem and a card payment;
- an outlook, a best-month and a places request.

## 4. Task 3: two LLMs compared with the data

**Method.** The target is each precinct's average reported incidents per month over 2022 to 2024: the
sum of Task 1's `total_incidents` divided by 36, for all 78 precincts. The true values range from 9.0
to 1,439.67. Each model received:

- the same system prompt (reply with one JSON object listing every precinct exactly once);
- the same task: rate every precinct from 1 (fewest reported incidents) to 5 (most), relative to the
  listed precincts, and estimate its average monthly incidents.

This was asked under two conditions:

- **no_data:** the model answers from its own knowledge;
- **with_data:** the true averages are added as CSV.

All calls ran at temperature 0, and every prompt, raw reply and attempt is saved in
`outputs/t3_llm_answers.json`.

**Validation in code.** Each reply is parsed and checked for:

- precincts that are missing, invented or duplicated;
- ratings outside 1 to 5, and estimates that are not numbers.

A retry asks only for the precincts still missing and merges the valid answers. If Groq's strict JSON
mode rejects a reply (`json_validate_failed`), the retry runs without JSON mode, and the reply is still
validated. After an empty reply, the retry allows more output tokens: gpt-oss had spent its default
budget on reasoning tokens (3,070 of 3,072). First-attempt results are reported separately:

- **Gemini, both conditions:** 78 of 78 valid on the first attempt.
- **Groq no_data:** the first attempt returned 64 of 78 and skipped Queens precincts 107 to 123. One
  retry filled them in.
- **Groq with_data:** the first attempt failed (`json_validate_failed`) and the second was empty. The
  third attempt returned all 78.

No model invented or duplicated a precinct.

**Metrics** (from `outputs/t3_metrics.txt`):

- **Spearman:** correlation between the 1-to-5 rating and the true average, with average ranks for ties.
- **Top-5 overlap:** compared with the true top 5 (75, 14, 40, 44, 43).
- **Median % error:** the median absolute percentage error of the estimate.

| Run | Spearman | Top-5 overlap | Median % error |
|---|---|---|---|
| Groq gpt-oss-120b, no data | 0.125 | 0 of 5 | 102.0% |
| Gemini 3.5 Flash, no data | 0.92 | 4 of 5 | 16.6% |
| Groq gpt-oss-120b, with data | 0.952 | 5 of 5 | 0.0% |
| Gemini 3.5 Flash, with data | 0.978 | 5 of 5 | 0.0% |

**Findings.**

- **Groq without data** guessed close to randomly. Its estimates were typically about twice the real
  value; for example, it estimated 2,100 a month for Precinct 1 against a true 733.97. Its top 5 (109,
  107, 108, 110, 111) shares nothing with the real top 5.
- **Gemini without data** ranked well (0.92, 4 of the top 5) but was still off by a median 16.6% per
  precinct. That is too far off to quote as a fact, and it gives no source a user could check.
- **With data**, both models copied the given averages, so the error was 0.0%. Their ratings follow the
  data closely but not perfectly: a 1-to-5 scale groups ranks into ties.

The conclusion for the system design is that SafeStay must answer from data and must check that the
model's numbers match it. This is why every summary passes through the number checker and LLM memory
is never a source.

**Limitation found in our own method.** The prompt asks for ratings "relative to the other precincts
listed". The Groq no_data retry listed only the 14 skipped Queens precincts, so their ratings are
relative to each other: 107 got a 5 and 123 got a 1, close to list order. That is why Queens precincts
fill Groq's no-data top 5. Groq's no_data Spearman and top-5 overlap are therefore partly caused by the
retry, not only by the model's knowledge. A fairer retry would resend the full list and keep only the
missing answers. We report the result as measured and record the first attempt (64 of 78) separately.

## 5. Task 7: evaluation of the integrated assistant

**Design.**

- **Requests:** 25 requests with 30 scored turns, in `tests/evaluation_requests.json`:
  - all ten Appendix B requests, adapted to New York (the Miami request is kept, to be declined);
  - 15 of our own, covering past and too-far-ahead dates, a $0 budget, 0 nights, an ambiguous date, a
    no-matches case, an off-topic request, a payment request, a relative date, a single precinct, a
    comparison of two months, a places request with a month only, and multi-turn follow-ups.
- **Labels:** every turn was labelled by hand **before the first run**, with the seven expected fields,
  the expected action (answer, ask or decline), the expected task route and the fields to ask for.
- **Reference date:** 2026-12-04, so relative dates are reproducible.
- **Runner:** `tests/run_evaluation.py` runs each request through the same `Assistant` class the app
  uses, from a fresh conversation.

**Scoring rules.**

- **City:** compared ignoring case.
- **Dates, integers and budgets:** must match exactly.
- **Preferences:** must contain at least half of the expected keywords, because wording varies.
- **Action and route:** must equal the label. A "service unavailable" reply never counts as correct.
- **Key number:** for hotel answers, the cheapest in-budget nightly price is computed directly from
  Task 4's `search_hotels` (no LLM) and must appear in the reply or its tables.

The first run used live hotel prices and saved them. Later runs use only those saved responses, so
prices cannot change between runs.

**Results.**

| Measure | Run 1 (2026-12-04) | Final run (2026-12-05) |
|---|---|---|
| Turns fully correct (action, route, all 7 fields) | 15/30 (50%) | 25/30 (83%) |
| Field accuracy | 198/210 (94%) | 205/210 (98%) |
| city / preferences | 28/30 / 20/30 | 30/30 / 25/30 |
| check_in, nights, guests, budget, month | 30/30 each | 30/30 each |
| Correct asks / declines / answers | 11/11 / 4/4 / 6/15 | 11/11 / 4/4 / 15/15 |
| Route accuracy (answer turns) | 6/6 | 15/15 |
| Number checks passed | 6/6 | 15/15 |
| Key number shown correctly | 1/6 | 6/6 |
| Mean / max time per turn | 25.3 s / 136.0 s | 2.3 s / 20.3 s |
| LLM calls (answered from cache) | 36 (8) | 48 (44) |
| Other API calls, live / cached | 180 / 0 | 0 / 360 |
| Backup model used | 1 turn | 0 turns |

**What changed between the runs.** The test labels were never changed.

1. **Teammates delivered their functions.** In run 1, the outlook, best-month and places functions did
   not exist yet, which explains 9 of the 15 failed turns. Member 1 delivered on 2026-12-05 and
   Member 2 later that day.
2. **The extraction prompt changed after run 1.** It no longer infers the city from a landmark: B03
   took "New York" from "Union Square", while the label expects null. The preference examples were also
   rewritten. We deliberately used example phrases that are *not* in the test set, so the score is not
   raised by teaching to the test. The prompt change was still informed by run 1's failures, so the
   final figures are not a fully blind test.
3. **The Groq retry was added.** An intermediate run (not saved) used the backup model on 14 turns
   because of Groq rate limits. The client now waits and retries Groq before falling back.
4. **Four number-check false alarms were fixed.** Each one blocked a correct answer:
   - Unicode hyphens in dates;
   - two evidence rows with the same name (the places map points repeated the top-10 rows, which are
     now left out of the evidence);
   - "0 cheaper hotels" rejected as a misattributed number;
   - hotels nested inside a row (the cheaper hotels within 2 km) were not recognised as entities. A
     live test near Times Square showed this.

   The answer prompt also changed: evidence numbers are rounded to 2 decimals (27.666666666667 became
   27.67), and the model is told to write plain words instead of field names such as "nightly_price".
   Dates are shown as "December 18, 2024" after the check. When no saved prices exist and live
   prices are off, the assistant now says so instead of "no hotels match".
5. **The key-number result in run 1 (1 of 6) was a measurement artifact.** The independent check ran
   after the assistant and fetched more live prices, so the cheapest hotel changed in between. With
   saved prices it is 6 of 6.

**Timing and the backup model.** 44 of 48 LLM replies in the final run came from the cache, so its
times are short. In the run just before it, after the answer prompt changed and many answers were
regenerated live, B10.2 took 88.6 s: Groq's tokens-per-minute limit was reached, the client waited and
retried 3 times, then used the disclosed backup model. That answer still passed the number check. Run 1, which was all live,
averaged 25.3 s per turn. In a live test, a hotel search with no saved prices took about 110 s, because
prices are fetched hotel by hotel with at least 1 s between calls.

**Remaining failures.** All 5 are preference wording; the answer itself was correct in each case:

- B04 and O16 return no preference for "best month";
- B08 writes "most incidents rise" instead of "largest increase";
- B10.1 and B10.2 keep "under $200 a night" instead of "area to stay".

Earlier, B03.2 also failed closed once (it showed tables, not text), because Groq's reply varies between
runs even at temperature 0. That was the "0 cheaper hotels" false alarm described above.

## 6. Limitations

- **Precincts are not neighbourhoods**, and reported incidents are not a measure of personal risk.
  Under-reporting varies by area, and the counts include incidents against residents and businesses,
  not only visitors.
- **Groq's replies vary** between runs even at temperature 0. The evaluation measures one run, using
  cached replies where available, and Groq's free-tier rate limit can force the backup model.
- **The number checker checks numbers, not meaning.** A correct number with a misleading word ("only")
  would pass. Unknown precincts and hotel names inside free text are not checked.
- **The evaluation is small** (30 turns), was labelled by one person, and its prompt was revised once
  after seeing failures (section 5).
- **Prices come from one free source (Xotelo)**, before taxes and fees, for the dates searched. Saved
  prices go out of date; the app shows their age.

## 7. Responsible use (Member 3's part)

- **Wording:** the assistant never says "safe" or "dangerous"; answers say "reported incidents" and
  show the disclaimer. No demographic field is requested or shown anywhere.
- **No booking:** SafeStay never books or takes payment, and it declines any request to reserve or pay.
- **Verified numbers only:** no LLM-written number reaches the screen without the number check. When
  every attempt fails, the user sees the data tables instead.
- **Task 3** shows why this matters: without data, the main model's rankings were close to random and
  its estimates about twice the real values.
- **Keys:** only an empty `.env.example` is committed. The ZIP script refuses to build if it finds a key.
- **Attribution and limits:** OpenStreetMap data is credited, and each API's caching and rate limits are
  respected (at least 1 s between calls, cache first).

## 8. AI use disclosure (Member 3)

**Tool:** Claude Code (Anthropic), in VS Code, from 2026-12-04 to 2026-12-05.

**What it was used for:**

- setting up the environment and diagnosing API key and model errors;
- writing and debugging `assistant.py`, `app.py`, `llm_comparison.py`, `number_check.py`, the evaluation
  runner, the tests, the README and the ZIP script;
- running the evaluations;
- drafting this contribution.

Member 3 directed the work, reviewed the changes, and decided what was committed. The chat is saved as
`ai_transcripts/Mamoudou-ClaudeCode-1.pdf`. It is a condensed 10-page version: every user message and every Claude
reply in order, with messages over 600 characters shortened (each cut marked). The 246 tool calls Claude made (file
reads, edits and commands) and their outputs, the four pasted team-rules documents and the automatic summary are left
out.
