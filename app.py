import os
import sqlite3
import uuid
from collections import Counter
from statistics import median, quantiles
from datetime import date

import streamlit as st
from dotenv import load_dotenv
from langgraph.store.memory import InMemoryStore
from langgraph.types import Command

from access import owner_profile, preference
from agent import build, request
from sources import search_jobs, adzuna_remaining, limit_model_request, city_limit
import httpx
from langchain_core.tools import tool


@st.cache_data(ttl=900, show_spinner=False, max_entries=1)
def public_feed():
    return search_jobs.func(title="Remote", location="Remote", country="us", days=90)


@tool
def feed_only(title: str, location: str, country: str, days: int, page: int = 1) -> dict:
    """Read a cached public feed for remote-only keyword searches."""
    return public_feed()

@st.cache_data(ttl=3600, max_entries=24, show_spinner=False)
def city_page(title, location, country):
    return search_jobs.func(title=title, location=location, country=country, days=90, page=1)


@tool("search_jobs")
def shared_search(title: str, location: str, country: str, days: int, page: int = 1) -> dict:
    """Search for a job title in the requested location. Use page 1 and the supplied lookback."""
    if location.strip().lower() == "remote":
        return public_feed()
    return city_page(" ".join(title.casefold().split()), " ".join(location.casefold().split()), country)


from brief import ADZUNA_HOME, ADZUNA_LABEL, Brief, markdown
from sources import CURRENCIES

load_dotenv()
st.set_page_config(page_title="Scout · Talent markets", page_icon="◉", layout="centered")
st.markdown("""<style>
.block-container{max-width:990px;padding-top:3.5rem}
h1,h2,h3{letter-spacing:-.035em}
[data-testid="stMetric"]{border:1px solid #85999255;border-radius:14px;padding:14px 20px}
.eyebrow{font-size:.78rem;letter-spacing:.16em;font-weight:750;color:#108572}
</style><div class="eyebrow">◉ &nbsp; SCOUT &nbsp; / &nbsp; TALENT INTELLIGENCE</div>""",
            unsafe_allow_html=True)
ss = st.session_state
owner = owner_profile(st.user.get("email"))
shared = os.getenv("SCOUT_PUBLIC_REVIEW") == "1" and bool(os.getenv("GROQ_API_KEY"))
can_search = owner or shared
if ss.get("principal") != owner:
    for key in ("out", "graph", "cfg", "pause", "prefs", "action"):
        ss.pop(key, None)
    ss.principal = owner
if "prefs" not in ss:
    ss.prefs = InMemoryStore()
    ss.profile = str(uuid.uuid4())
space = ("preferences", owner or ss.profile)
if owner and not ss.prefs.get(space, "currency"):
    try:
        saved_code = preference(owner)
        if saved_code:
            ss.prefs.put(space, "currency", {"code": saved_code})
    except (OSError, sqlite3.Error):
        st.caption("Preference storage unavailable. Using this session only.")


def run(value):
    if not can_search and (ss.get("mode") in ("Live", "Adzuna") or ss.get("out", {}).get("mode") in ("Live", "Adzuna")):
        st.error("Restricted search. Sign in as the configured owner.")
        return
    try:
        with st.status("Reviewing your request…", expanded=True) as status:
            for update in ss.graph.stream(value, ss.cfg, stream_mode="updates"):
                for node, changes in update.items():
                    if node == "fetch":
                        st.write(changes["log"][-1])
                    if node == "evaluate":
                        st.write(changes["log"][-1])
                    if node == "write":
                        st.write("Checked the brief against its evidence.")
            status.update(label="Step completed", state="complete")
        ss.out = ss.graph.get_state(ss.cfg).values
        tasks = ss.graph.get_state(ss.cfg).tasks
        ss.pause = next((i.value for t in tasks for i in t.interrupts), None)
    except Exception as exc:
        import traceback
        frames = traceback.extract_tb(exc.__traceback__)
        point = next((f for f in reversed(frames) if os.path.basename(f.filename) in
                      {"agent.py", "sources.py", "brief.py", "app.py"}), frames[-1])
        st.error(f"Run interrupted ({type(exc).__name__} at {os.path.basename(point.filename)} line {point.lineno}). Check provider configuration and retry.")
        return


def reset():
    for k in ("out", "graph", "cfg", "pause"):
        ss.pop(k, None)


def queue(action):
    ss.action = action


def example(role, location, mode, review):
    reset()
    ss.update(role=role, location=location, mode=mode, review=review,
              country="us", details="", currency="USD", target=20, action="start")


def examples():
    st.subheader("Try a guided search")
    a, b, c = st.columns(3)
    for column, label, role, place, source, review, hint in [
        (a, "See a salary brief", "Financial Analyst", "Remote", "Replay", False,
         "Financial Analyst · saved ads"),
        (b, "Try clarification", "Engineer", "Texas", "Replay", True,
         "Answer questions and review the plan"),
        (c, "Search current ads", "Software Engineer", "Remote", "Remote feed", False,
         "Software Engineer · Remote OK")]:
        column.button(label, on_click=example, args=(role, place, source, review), width="stretch")
        column.caption(hint)


action = ss.pop("action", None)
if action == "start":
    role, location, country, details, currency, target, review, mode = (
        ss[k] for k in ("role","location","country","details","currency","target","review","mode"))
    model = None
    if mode == "Remote feed":
        location, details = "Remote", ""
    if mode == "Adzuna" and not can_search:
        st.error("Private quota unavailable.")
        st.stop()
    if mode == "Live":
        if not can_search:
            st.error("AI access unavailable.")
            st.stop()
        groq = os.getenv("GROQ_API_KEY")
        if not groq and not os.getenv("OPENAI_API_KEY"):
            st.error("AI searches need a configured model. Choose Remote feed for current jobs without a key.")
            st.stop()
        from langchain_openai import ChatOpenAI
        if location.lower().strip() != "remote" and not all(os.getenv(k) for k in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY")):
            st.error("City searches require Adzuna credentials. Use Remote for the public feed.")
            st.stop()
        options = (dict(api_key=groq, base_url="https://api.groq.com/openai/v1",
                        model=os.getenv("GROQ_MODEL") or "openai/gpt-oss-20b")
                   if groq else dict(model=os.getenv("OPENAI_MODEL") or "gpt-4o-mini"))
        if shared:
            ss.provider_codes = []
            def track_response(response, codes=ss.provider_codes):
                codes.append(response.status_code)

            options["http_client"] = httpx.Client(event_hooks={
                "request": [limit_model_request], "response": [track_response]}, timeout=25)
        model = ChatOpenAI(**options, temperature=0,
                           timeout=25, max_retries=0)
    ss.prefs.put(space, "currency", {"code": currency})
    if owner:
        try:
            preference(owner, currency)
        except (OSError, sqlite3.Error):
            st.caption("Preference saved in this session only.")
    ss.cfg = {"configurable": {"thread_id": str(uuid.uuid4())}, "max_concurrency": 4}
    ss.graph = build(model, provider=feed_only if mode == "Remote feed" else shared_search, store=ss.prefs)
    run(request(role, location, mode, country, details, currency, target, review))
elif action == "continue":
    run(Command(resume={k: ss["answer_"+k] for k in ss.pause["questions"]}))
elif action in ("approve", "cancel"):
    run(Command(resume=dict(approve=action=="approve", days=ss.days, extra=ss.extra.split(","))))


page = st.empty()
with page.container():
    if "out" not in ss:
        st.title("Explore a hiring market")
        st.write("Compare employer demand, disclosed pay and skills across matching job ads.")
        ai_ready = can_search and bool(os.getenv("GROQ_API_KEY") or os.getenv("OPENAI_API_KEY"))
        modes = ["Replay", "Remote feed"] + (["Live"] if ai_ready else [])
        if can_search and os.getenv("ADZUNA_APP_ID") and os.getenv("ADZUNA_APP_KEY"):
            modes.append("Adzuna")
            st.caption(f"City searches · {adzuna_remaining()} of {city_limit()} new lookups left on this server. Remote searches use a separate feed.")
        mode = st.radio("Data source", modes, index=modes.index("Live") if shared else 0, horizontal=True, key="mode")
        if not ai_ready:
            st.caption("Public demo · No sign-in needed. City searches and model-driven analysis are private.")
        if owner:
            st.caption("Private owner session · Currency saved on this server.")
        if mode == "Replay":
            st.info("Six saved Remote OK ads · 14 Dec 2026. Use Financial Analyst or Software Engineer with Remote. "
                    "Use Engineer in Texas to test clarification, then change the scope to Software Engineer in Remote.")
        elif mode == "Adzuna":
            st.info("City job listings · one lookup per new search. Choose the country and pay currency. Results use keyword matching.")
        elif mode == "Remote feed":
            st.info("Recent Remote OK ads · refreshed every 15 minutes on demand. Keyword matching only. Try Software Engineer or Product Manager.")
        else:
            st.info("Live AI · Try Software Engineer in Remote, or Data Analyst in Bangalore with IN and INR. "
                    "Groq receives the request and job excerpts. Job sources receive search terms. Use public job criteria only.")
        with st.form("intake"):
            a, b = st.columns(2)
            role = a.text_input("Job title", "Data Analyst" if mode == "Adzuna" else "Software Engineer" if mode == "Live" else "Financial Analyst", max_chars=100, key="role")
            if mode == "Remote feed":
                ss.location = "Remote"
            location = b.text_input("City, region or Remote", "Bangalore" if mode == "Adzuna" else "Remote", max_chars=100, key="location", disabled=mode == "Remote feed")
            a, b, c = st.columns(3)
            country = a.selectbox("Country for city searches", list(CURRENCIES), format_func=str.upper, key="country")
            saved = ss.prefs.get(space, "currency")
            currencies = ["USD", "INR", "EUR", "GBP", "AUD", "CAD"]
            currency = b.selectbox("Pay currency", currencies,
                                   index=currencies.index(saved.value["code"]) if saved else 0, key="currency")
            target = c.number_input("Target ads", 1, 300, 20, key="target")
            details = st.text_input("Optional requirements", placeholder="Seniority, hybrid schedule, specialty",
                                    max_chars=300, disabled=mode != "Live", key="details")
            review = st.checkbox("Review titles and date range before fetching", key="review")
            st.form_submit_button("Build market brief →", type="primary", on_click=queue, args=("start",))
        examples()
    else:
        s = ss.out
        st.button("← New search", on_click=reset)
        st.caption(f'{s["mode"]}   /   {s["asof"]}   /   Thread {ss.cfg["configurable"]["thread_id"][:8]}')
        if ss.pause:
            p = ss.pause
            if p["kind"] == "clarify":
                st.title("Narrow the search")
                st.write("Current request", s["role"], "·", s["location"])
                if s["mode"] == "Replay":
                    st.info("For the saved example, change the request to Software Engineer and Remote. The sample contains no Texas-specific listings.")
                with st.form("clarify" + str(len(s["history"]))):
                    for k,q in p["questions"].items():
                        st.text_input(q, max_chars=100, key="answer_"+k)
                    st.form_submit_button("Continue →", type="primary", on_click=queue, args=("continue",))
            else:
                st.title("Review search plan")
                st.write(s["role"], "·", p["location"], "·", p["target"], "target ads")
                if s["mode"] == "Replay" and s["role"] == "Software Engineer":
                    st.caption("Try adding Backend Engineer below to include two more saved ads on the second pass.")
                with st.form("review"):
                    extra = st.text_input("Alternative titles (up to two, comma-separated)", ", ".join(p["titles"][1:]), key="extra")
                    days = st.slider("Initial lookback in days", 1, 30, p["days"], key="days")
                    st.caption("If evidence is thin, the search expands twice, up to 90 days.")
                    st.form_submit_button("Approve and search", type="primary", on_click=queue, args=("approve",))
                    st.form_submit_button("Cancel", on_click=queue, args=("cancel",))
        elif s.get("stopped"):
            st.warning(s["stopped"])
        elif "brief" in s:
            b = Brief.model_validate(s["brief"])
            st.title(s["role"] + " · " + s["location"])
            city_report = any(j.adzuna_source for j in b.evidence)
            if city_report:
                st.markdown(f"Vacancy and salary data from [The Adzuna API]({ADZUNA_HOME}). "
                            "Scout calculates pay bands from disclosed ranges only.")
            st.write(b.summary)
            if s["mode"] == "Live":
                if shared:
                    codes = ss.get("provider_codes", [])
                    errors = sorted({code for code in codes if code >= 400})
                    if errors:
                        st.warning("Groq HTTP " + ", ".join(map(str, errors)) +
                                   (". Rate limit reached. Try later or choose keyword search." if 429 in errors else
                                    ". AI may be incomplete. Try keyword search or Replay."))
                    elif not codes:
                        st.caption("No model response. Try again later or use keyword search.")
                    else:
                        st.caption(f"Groq responded to {len(codes)} requests.")
                for call in s.get("selected_calls", []):
                    st.caption(f'{call["source"]} · tool selected by {call["selected_by"]} · {call["records"]} source records')
                if s["location"].lower() == "remote" and not s["details"]:
                    st.caption("Remote OK results include exact multi-word title matches. Check each ad for residency restrictions.")
                model_rows = sum(j.method == "model" for j in b.evidence)
                st.caption(f"Model extraction · {model_rows} of {len(b.evidence)} matching ads. See Decision log for tool selection and fallbacks.")
            if not b.evidence:
                if any(x.startswith("Error") for x in s["log"]):
                    st.error("Source unavailable or incomplete. No reliable demand estimate. Retry later.")
                else:
                    st.info("No matches in this sample. Try a shorter title or add an alternative during plan review.")
                if s["mode"] == "Replay":
                    st.caption("These six saved ads cover remote roles only. An empty sample says nothing about demand in your city.")
                examples()
                st.stop()
            n = len(b.evidence)
            a, c, d = st.columns(3)
            a.metric("Relevant ads", n)
            c.metric("With comparable pay", sum(j.annual_midpoint is not None for j in b.evidence))
            d.metric("Search passes", s["attempt"] + 1)
            if n < s["target"] or s["mode"] != "Live":
                st.warning("Limited sample. Validate these signals before quoting a salary.")
            for note in b.run_notes:
                if "Error" in note or "fallback" in note:
                    st.warning(note)
            overview, evidence, audit = st.tabs(["Market brief", "Evidence", "Decision log"])
            amounts = sorted(j.annual_midpoint for j in b.evidence if j.annual_midpoint is not None)
            cut = date.fromisoformat(s["asof"])
            def fresh(j):
                return 0 <= (cut - j.date).days < 7
            def pay_status(j):
                if j.predicted:
                    return "Estimated by source"
                if not j.low or not j.high or not 0 < j.low <= j.high:
                    return "Missing or incomplete"
                if j.currency != s["currency"]:
                    return "Different currency"
                return "Included" if j.annual_midpoint is not None else "Unsupported period"
            with overview:
                if amounts:
                    st.subheader("Annual pay · " + s["currency"])
                    st.caption(f"Based on {len(amounts)} annualized range midpoints. No currency conversion.")
                    if len(amounts) > 1:
                        for col, label, value in zip(st.columns(3), ["25th percentile", "Median", "75th percentile"],
                                                     quantiles(amounts, method="inclusive")):
                            col.metric(label, f"{value:,.0f}")
                    else:
                        st.write(f"Only one midpoint ({median(amounts):,.0f}). No band recommended.")
                if n:
                    employers = Counter(j.company for j in b.evidence if j.company != "Unknown")
                    st.caption(f"{sum(map(fresh, b.evidence))} posted in the last week · {len(employers)} identified employers")
                st.subheader("Hiring outlook · " + b.outlook)
                st.write(b.reason)
                st.write("**Suggested title**", b.recommendations.title)
                st.write("**Pay band**", b.recommendations.salary_band)
                counts = Counter(k for j in b.evidence for k in j.skills)
                if counts:
                    st.subheader("Skills by posting")
                    for skill, count in counts.most_common(5):
                        st.progress(count / n, text=f"{skill}   ·   {count}/{n}")
                for i in b.insights:
                    st.write(f"**{i.confidence} · n={i.postings}**", i.finding)
            with evidence:
                st.caption("Source links retain the geographic restrictions of each listing.")
                if n:
                    st.subheader("Trace a finding")
                    choice = st.selectbox("Show postings behind", ["All ads", "Comparable salaries",
                        "Excluded salaries", "Last 7 days"] + ["Skill · " + k for k in sorted(counts)] +
                        ["Employer · " + k for k in sorted(employers)])
                    rows = [j for j in b.evidence if choice == "All ads" or
                            (choice == "Comparable salaries" and j.annual_midpoint is not None) or
                            (choice == "Excluded salaries" and j.annual_midpoint is None) or
                            (choice == "Last 7 days" and fresh(j)) or
                            choice == "Employer · " + j.company or
                            any(choice == "Skill · " + k for k in j.skills)]
                    st.caption(f"{len(rows)} of {n} ads · Filters affect only this table. Downloads include all evidence.")
                    if city_report:
                        for j in rows:
                            with st.container(border=True):
                                left, right = st.columns([3, 2])
                                left.text(f"{j.title} · {j.company}")
                                left.caption(f"{j.location} · {j.date} · {j.method}")
                                left.text("Skills: " + (", ".join(j.skills) or "None identified"))
                                right.html(ADZUNA_LABEL)
                                right.link_button("View original listing ↗", str(j.url))
                                st.text("Pay: " + pay_status(j))
                                if j.low is not None and j.high is not None:
                                    st.text(f"{j.currency} {j.low:,.0f}–{j.high:,.0f} ({j.period})")
                                if j.annual_midpoint is not None:
                                    st.text(f"Annual midpoint: {j.currency} {j.annual_midpoint:,.0f}")
                        if not rows:
                            st.info("No listings match this filter. Choose All ads to reset.")
                    else:
                        st.dataframe([dict(Title=j.title, Employer=j.company, Region=j.location, Posted=j.date,
                                       Source=str(j.url), Pay=pay_status(j), Low=j.low, High=j.high, Currency=j.currency, Period=j.period, Annual=j.annual_midpoint, Skills=", ".join(j.skills), Method=j.method)
                                  for j in rows], hide_index=True,
                                 column_config={"Source": st.column_config.LinkColumn(display_text="Open ad")})
            with audit:
                st.caption("Confidence is Low below 10 supporting ads or 30% applicable coverage. High requires 40 or more, at least 70% coverage and a clean AI run. Other signals are Medium.")
                if s.get("selected_calls"):
                    st.subheader("Executed searches")
                    st.dataframe(s["selected_calls"], hide_index=True)
                for line in b.run_notes:
                    st.text(line)
            a, c = st.columns(2)
            a.download_button("Download Markdown", markdown(b), "brief.md", "text/markdown")
            c.download_button("Download JSON", b.model_dump_json(indent=2), "brief.json", "application/json")
    st.divider()
    st.caption("Remote listings via [Remote OK](https://remoteok.com) · Local listings via [The Adzuna API](https://www.adzuna.co.uk/) · Currency remembered for this session.")
