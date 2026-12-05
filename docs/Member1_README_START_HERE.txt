GROUP 47 / NEW YORK — MEMBER 1: TASKS 1, 2, 6
START WITH docs/Member1_Handoff.txt. It has exact import examples for Members 2 and 3.
This is NOT the final team submission. It contains Member 1's code/data/report contribution.

Install analysis dependencies in your own environment:
python -m pip install -r requirements-member1.txt
Then import get_outlook from src.outlook and get_best_months from src.best_months.
The saved data/functions can be used without Java or a new incident download.
To rerun Task 1, use Python 3.11, compatible Java, and requirements-lock.txt.

Run these in the extracted root to verify:
python -m scripts.verify_task1
python -m scripts.verify_member1
python -m unittest discover -s tests -p test_member1_analysis.py

All 12 months have cached, checked Task 2 summaries for offline replay. Use
get_outlook(month, allow_api=False) for offline integration; pass include_summary=False
for hotel/attraction joins with no LLM work. Do not display an unverified summary.
Always show the data-quality warning about precinct 116 and boundary comparability.

No actual .env, API keys, virtual environment, raw incident data, or full AI transcript
PDFs are included. Add the student's full transcript and completed AI-use disclosure to
the final team ZIP. The report contribution must be merged into the team's final PDF.
Preserve teammates' files when merging shared config/helpers. Do not overwrite app.py;
the unfinished app skeleton is intentionally not included in this handoff.
