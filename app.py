"""SafeStay web app (Member 3, Task 5). Run with:  streamlit run app.py

Two tabs:
  Assistant  chat with conversation history, a New conversation button,
             loading spinners, and the sources, tables and price ages behind
             every answer.
  Map        month, nightly budget, dates and guests controls; hotels (blue)
             and attractions (green) on one map; the top-10 attractions and
             top-5 precincts tables below; OpenStreetMap credited.

Keys are read from .env by src/config.py. The app never asks for or shows them.
SafeStay searches and compares only: it never books or takes payment.
"""

import csv
import os
import sys
from datetime import date, timedelta

import pandas as pd
import pydeck as pdk
import streamlit as st

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "src"))

import assistant as A  # noqa: E402
import config  # noqa: E402

st.set_page_config(page_title="SafeStay NYC", page_icon=None, layout="wide")

HOTEL_RGB = [10, 92, 255]        # blue
ATTRACTION_RGB = [0, 160, 90]    # green
OSM_CREDIT = ("Map data © OpenStreetMap contributors (ODbL), basemap © CARTO. "
              "Attractions from OpenStreetMap via the Overpass API.")
DISCLAIMER = ("Incident figures are reported incidents (NYPD complaints, 2022-2024) by "
              "police precinct. They are not a measure of personal risk or a guarantee "
              "of safety, and rankings can stigmatise the people who live there.")
MONTHS = A.MONTH_NAMES


# ---------------------------------------------------------------------------
# Cached loaders (slow or repeated work)
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def load_attractions():
    path = A.ATTRACTIONS_CSV
    if not os.path.exists(path):
        return pd.DataFrame()
    with open(path, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    df = pd.DataFrame(rows)
    df["lat"] = df["lat"].astype(float)
    df["lon"] = df["lon"].astype(float)
    return df


@st.cache_data(show_spinner=False, ttl=900)
def hotel_search(check_in, nights, guests, budget, month, live):
    import hotels
    return hotels.search_hotels(check_in, nights, guests, budget, month, allow_live=live)


def places(month, check_in, nights, guests, budget):
    """Member 2's get_places, or None when it is not in the repository yet."""
    try:
        fn = A.TASKS["places"]()
    except A.Unavailable:
        return None
    return fn(month, check_in, nights, guests, budget)


def pick_table(tables, words):
    for name, rows in tables.items():
        if any(w in name.lower() for w in words):
            return name, rows
    return None, None


def status_line(ds):
    if not ds:
        return None
    src = "live" if ds.get("prices") == "live" or ds.get("live_calls") else "cached"
    parts = [f"Prices: {src}"]
    newest = ds.get("newest_price_retrieved_utc")
    if newest:
        parts.append(f"retrieved {newest[:16].replace('T', ' ')} UTC")
    if ds.get("oldest_cache_age"):
        parts.append(f"oldest cached price {ds['oldest_cache_age']} old")
    if ds.get("live_prices_ok") is False:
        parts.append("live prices failed, showing cached prices")
    return " · ".join(parts)


# ---------------------------------------------------------------------------
# Header
# ---------------------------------------------------------------------------
st.title("SafeStay NYC")
st.caption("Group 47 · New York City trip planner built on NYC Open Data, live hotel "
           "prices and OpenStreetMap. SafeStay searches and compares prices; it never "
           "makes reservations or asks for payment details.")
tab_chat, tab_map = st.tabs(["Assistant", "Map"])


# ---------------------------------------------------------------------------
# Assistant tab
# ---------------------------------------------------------------------------
def new_conversation():
    st.session_state.bot = A.Assistant(allow_live=st.session_state.get("live_chat", False))
    st.session_state.messages = []


if "bot" not in st.session_state:
    new_conversation()


def render_result(r):
    st.markdown(A.pretty_dates(r["text"]))
    if r.get("action") == "answer":
        if r.get("summary_verified"):
            st.caption("Every number in this answer was checked against the results below.")
        elif r.get("summary_verified") is False:
            st.warning("The written summary failed the number check, so only the result "
                       "tables are shown.")
    for n in dict.fromkeys(r.get("notes") or []):     # same note once
        st.caption(A.pretty_dates(n))
    line = status_line(r.get("data_status"))
    if line:
        st.caption(line)
    if r.get("tables") or r.get("sources"):
        with st.expander("Results and sources", expanded=not r.get("summary_verified", True)):
            for title, rows in (r.get("tables") or {}).items():
                st.markdown(f"**{title}**")
                if rows:
                    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
                else:
                    st.caption("No rows.")
            if r.get("sources"):
                st.markdown("**Sources:** " + "; ".join(r["sources"]))
            st.caption(f"{r.get('llm_calls', 0)} LLM call(s) · {r.get('elapsed_s', 0)} s"
                       + (" · backup model used (Groq unavailable)" if r.get("fallback_used") else ""))


with tab_chat:
    c1, c2 = st.columns([3, 1])
    with c1:
        st.write("Ask about hotel prices, reported incidents by police precinct for a "
                 "month, the best months to visit, or places to see in New York.")
    with c2:
        st.button("New conversation", on_click=new_conversation, width="stretch")
        st.toggle("Live hotel prices", key="live_chat",
                  help="Off: use saved prices (fast, labelled with their age). "
                       "On: fetch prices not yet saved from Xotelo (slower).",
                  on_change=lambda: setattr(st.session_state.bot, "allow_live",
                                            st.session_state.live_chat))
    for m in st.session_state.messages:
        with st.chat_message(m["role"]):
            if m["role"] == "user":
                st.markdown(m["content"])
            else:
                render_result(m["content"])
    prompt = st.chat_input("e.g. Cheapest hotel for 2 nights from March 12, 2027, "
                           "2 adults, under $150 a night")
    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)
        with st.chat_message("assistant"):
            with st.spinner("Working on it..."):
                result = st.session_state.bot.handle(prompt)
            render_result(result)
        st.session_state.messages.append({"role": "assistant", "content": result})
    st.caption(DISCLAIMER)


# ---------------------------------------------------------------------------
# Map tab
# ---------------------------------------------------------------------------
with tab_map:
    today = date.today()
    s = A.PLACES_SCENARIO
    c = st.columns(5)
    month = c[0].selectbox("Month", range(1, 13), index=date.fromisoformat(s["check_in"]).month - 1,
                           format_func=lambda m: MONTHS[m - 1])
    budget = c[1].number_input("Max price per night (USD)", 20, 2000, s["max_price_per_night"], 10)
    check_in = c[2].date_input("Check-in", date.fromisoformat(s["check_in"]),
                               min_value=today + timedelta(days=1),
                               max_value=today + timedelta(days=A.MAX_AHEAD_DAYS))
    nights = c[3].number_input("Nights", 1, A.MAX_NIGHTS, s["nights"])
    guests = c[4].number_input("Guests", 1, A.MAX_GUESTS, s["guests"])
    live = st.toggle("Live hotel prices", value=False, key="live_map",
                     help="Off uses saved prices with their age; on fetches missing prices from Xotelo.")
    st.caption("Hotels use the same dates and guests for prices, the nightly budget, and the "
               "month for the incident ranking. The month selector also drives attraction "
               "and precinct rankings.")

    try:
        with st.spinner("Loading hotel prices..."):
            res = hotel_search(check_in.isoformat(), int(nights), int(guests), float(budget),
                               int(month), live)
        hotels_df = pd.DataFrame(res.get("hotels") or [])
        hotel_err = res.get("message")
    except Exception as e:                     # API down and nothing cached
        res, hotels_df, hotel_err = {}, pd.DataFrame(), f"Hotel search failed: {e}"

    with st.spinner("Ranking attractions and precincts..."):
        try:
            pl = places(int(month), check_in.isoformat(), int(nights), int(guests), float(budget))
            pl_err = None
        except Exception as e:
            pl, pl_err = None, f"Attraction ranking failed: {e}"
    pl_tables = A._tables(pl) if pl else {}
    _, top_attr = pick_table(pl_tables, ("attraction",))
    _, top_area = pick_table(pl_tables, ("neighbourhood", "area", "precinct"))

    attr_df = pd.DataFrame(top_attr) if top_attr else load_attractions()
    layers = []
    if not hotels_df.empty:
        h = hotels_df.copy()
        h["label"] = h.apply(lambda r: f"Hotel · ${r['nightly_price']:.0f}/night · "
                                       f"{r.get('cheapest_provider', '')} · {r['neighbourhood']}", axis=1)
        layers.append(pdk.Layer("ScatterplotLayer", h, get_position="[lon, lat]",
                                get_fill_color=HOTEL_RGB, get_radius=70, radius_min_pixels=4,
                                pickable=True))
    if not attr_df.empty and {"lat", "lon"} <= set(attr_df.columns):
        a = attr_df.copy()
        a["label"] = "Attraction · " + a.get("category", pd.Series([""] * len(a))).astype(str) + \
                     " · " + a.get("neighbourhood", pd.Series([""] * len(a))).astype(str)
        layers.append(pdk.Layer("ScatterplotLayer", a, get_position="[lon, lat]",
                                get_fill_color=ATTRACTION_RGB, get_radius=90, radius_min_pixels=5,
                                pickable=True))
    st.pydeck_chart(pdk.Deck(
        map_style="light", layers=layers,
        initial_view_state=pdk.ViewState(latitude=40.73, longitude=-73.95, zoom=10.3),
        tooltip={"text": "{name}\n{label}"}), width="stretch")
    st.markdown(f"<span style='color:rgb{tuple(HOTEL_RGB)}'>●</span> Hotels within budget "
                f"({len(hotels_df)}) &nbsp;&nbsp; "
                f"<span style='color:rgb{tuple(ATTRACTION_RGB)}'>●</span> Attractions "
                f"({len(attr_df)})", unsafe_allow_html=True)
    st.caption(OSM_CREDIT)
    line = status_line(res.get("data_status") if res else None)
    if line:
        st.caption(line)
    if hotel_err:
        st.info(hotel_err)
    for w in (res.get("data_quality_warnings") or []) if res else []:
        st.caption("Incident data note: " + w)

    st.subheader(f"Hotels within budget ({len(hotels_df)})")
    if not hotels_df.empty:
        picks = {}
        for key, label in (("answer_a", "Cheapest within budget"),
                           ("answer_b", "Cheapest outside the top-5 precincts")):
            a = res.get(key) or {}
            if a.get("name"):
                picks[a["name"]] = (picks[a["name"]] + " · " if a["name"] in picks else "") + label
        cols = [c for c in ("pick", "name", "neighbourhood", "nightly_price", "stay_total",
                            "cheapest_provider", "prices_by_site", "price_source")
                if c in hotels_df.columns or c == "pick"]
        tbl = hotels_df.assign(pick=hotels_df["name"].map(picks).fillna(""))
        tbl = tbl.sort_values("nightly_price")[cols].rename(columns={
            "pick": "Task 4 pick", "name": "Hotel", "neighbourhood": "Precinct",
            "nightly_price": "Per night (USD)", "stay_total": f"Total, {int(nights)} nights (USD)",
            "cheapest_provider": "Cheapest site", "prices_by_site": "All sites",
            "price_source": "Price source"})
        st.dataframe(tbl, hide_index=True, width="stretch")
        st.caption("Prices are per night before taxes and fees, cheapest booking site first. "
                   "Click a column header to sort.")
    else:
        st.info("No hotel within this budget for these dates. Try a higher budget or other dates.")

    left, right = st.columns(2)
    with left:
        st.subheader(f"Top 10 attractions · {MONTHS[month - 1]}")
        if top_attr:
            st.dataframe(pd.DataFrame(top_attr).head(10), hide_index=True, width="stretch")
        else:
            st.info(pl_err or "Attraction rankings appear here once Task 8's get_places() "
                    "is connected. The map already shows every attraction found.")
    with right:
        st.subheader(f"Top 5 precincts to stay · {MONTHS[month - 1]}")
        if top_area:
            st.dataframe(pd.DataFrame(top_area).head(5), hide_index=True, width="stretch")
        else:
            st.info(pl_err or "Precinct rankings appear here once Task 8's get_places() is connected.")
    srcs = (res.get("sources") or []) if res else []
    srcs = srcs + (A._sources(pl, []) if pl else
                   ["Attractions: OpenStreetMap contributors via the Overpass API"])
    st.markdown("**Sources:** " + "; ".join(dict.fromkeys(srcs)))
    if res.get("how_we_pick") if res else False:
        with st.expander("How hotels are chosen"):
            st.write(res["how_we_pick"])
    st.caption(DISCLAIMER)
