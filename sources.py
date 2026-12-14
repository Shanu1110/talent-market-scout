"""Bounded public job clients. Never return exception strings containing credentials."""
import sqlite3
from contextlib import closing
import html
import json
import os
import re
import time
from datetime import date
from pathlib import Path

import httpx
from langchain_core.tools import tool
from pydantic import BaseModel, Field, HttpUrl, ValidationError

CURRENCIES = {"us": "USD", "in": "INR", "gb": "GBP", "ca": "CAD", "au": "AUD", "de": "EUR", "fr": "EUR"}


class Job(BaseModel):
    model_config = {"allow_inf_nan": False}
    title: str = Field(min_length=1, max_length=300)
    company: str
    location: str
    date: date
    url: HttpUrl
    excerpt: str
    low: float | None = None
    high: float | None = None
    currency: str = "USD"
    period: str = "annual"
    predicted: bool = False


LEDGER = Path.home() / ".scout-adzuna.db"


def city_limit():
    try:
        return max(0, min(24, int(os.getenv("SCOUT_CITY_LIMIT", "2"))))
    except ValueError:
        return 0


def limit_model_request(request):
    """Bound shared Groq usage before transport, including malformed response retries."""
    now = int(time.time())
    with closing(sqlite3.connect(LEDGER, timeout=3)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS groq_calls (stamp INTEGER)")
        db.execute("DELETE FROM groq_calls WHERE stamp <= ?", (now - 86400,))
        daily, minute = db.execute(
            "SELECT count(*), count(CASE WHEN stamp > ? THEN 1 END) FROM groq_calls",
            (now - 60,)).fetchone()
        if daily >= 100 or minute >= 10:
            raise RuntimeError("Shared model limit reached")
        db.execute("INSERT INTO groq_calls VALUES (?)", (now,))


def adzuna_remaining(reserve=False):
    """Count failed attempts too. Atomic across workers sharing this file."""
    try:
        with closing(sqlite3.connect(LEDGER, timeout=3)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS attempts (id INTEGER PRIMARY KEY)")
            left = city_limit() - db.execute("SELECT count(*) FROM attempts").fetchone()[0]
            if reserve and left > 0:
                db.execute("INSERT INTO attempts DEFAULT VALUES")
            return max(0, left)
    except sqlite3.Error:
        return 0


def read_api(url, params):
    city = url.startswith("https://api.adzuna.com/")
    if city and not adzuna_remaining(reserve=True):
        return None, "Adzuna limit reached or ledger unavailable. No request sent."
    attempts = 1 if city else 3
    for attempt in range(attempts):
        try:
            response = httpx.get(url, params=params, timeout=10,
                                 headers={"User-Agent": "TalentScout/1.0"})
            if response.status_code == 429 or response.status_code >= 500:
                delay = int(response.headers.get("Retry-After", "0"))
                if attempt == attempts - 1 or delay > 6:
                    return None, f"Provider HTTP {response.status_code}. Try later."
                time.sleep(max(delay, 2 ** attempt))
                continue
            response.raise_for_status()
            return response.json(), ""
        except httpx.TransportError:
            if attempt == attempts - 1:
                return None, "Provider unavailable or timed out."
            time.sleep(2 ** attempt)
        except (httpx.HTTPError, ValueError):
            return None, "Provider rejected request or returned invalid data."
    return None, "Provider unavailable."


def clean(value):
    return " ".join(html.unescape(re.sub("<[^>]*>", " ", str(value))).split())


@tool
def search_jobs(title: str, location: str, country: str, days: int, page: int = 1) -> dict:
    """Search Adzuna for one title and location, or Remote OK for location Remote.
    Use the supplied country code, lookback in days and a 1-based results page.
    """
    remote = location.lower() == "remote"
    if remote:
        raw, error = read_api("https://remoteok.com/api", {})
    else:
        if country not in CURRENCIES or not all(os.getenv(k) for k in
                                               ("ADZUNA_APP_ID", "ADZUNA_APP_KEY")):
            return {"jobs": [], "error": "Configure Adzuna and a supported country."}
        raw, error = read_api(
            f"https://api.adzuna.com/v1/api/jobs/{country}/search/{page}",
            dict(app_id=os.environ["ADZUNA_APP_ID"], app_key=os.environ["ADZUNA_APP_KEY"],
                 what=title, where=location, max_days_old=days, results_per_page=20))
    if error:
        return {"jobs": [], "error": error}
    rows = raw if remote else raw.get("results") if isinstance(raw, dict) else None
    if not isinstance(rows, list):
        return {"jobs": [], "error": "Unexpected provider response."}
    jobs, skipped = [], 0
    for r in rows[:500]:
        try:
            if remote and "legal" in r:
                continue
            desc = clean(r.get("description", ""))
            job = Job(
                title=r["position" if remote else "title"],
                company=(r.get("company") if remote else
                         (r.get("company") or {}).get("display_name")) or "Unknown",
                location=(r.get("location") if remote else
                          (r.get("location") or {}).get("display_name")) or "Unknown",
                date=r["date" if remote else "created"][:10],
                url=r["url" if remote else "redirect_url"],
                low=r.get("salary_min"), high=r.get("salary_max"),
                currency="USD" if remote else CURRENCIES[country],
                period=r.get("salary_period") or "annual",
                predicted=str(r.get("salary_is_predicted")).lower() in ("1", "true"),
                excerpt=desc[:1800] + (" … " + desc[-500:] if len(desc) > 1800 else ""))
            jobs.append(job.model_dump(mode="json"))
        except (KeyError, TypeError, AttributeError, ValidationError):
            skipped += 1
    return {"jobs": jobs, "error": f"Skipped {skipped} invalid rows." if skipped else ""}


def snapshot():
    return json.loads(Path(__file__).with_name("snapshot.json").read_text(encoding="utf8"))
