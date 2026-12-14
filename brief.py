from collections import Counter
from datetime import date
from math import isfinite
from statistics import median, quantiles
from typing import Literal

from pydantic import BaseModel, Field

from sources import Job


ADZUNA_HOME = "https://www.adzuna.co.uk/"
ADZUNA_LABEL = (
    f'<a href="{ADZUNA_HOME}" target="_blank" rel="noopener noreferrer" '
    'style="display:inline-block;min-width:116px;min-height:23px;font-size:32px;'
    'font-weight:700;line-height:40px;text-decoration:underline">Adzuna</a>'
)


class Evidence(Job):
    adzuna_source: Literal["https://www.adzuna.co.uk/"] | None = Field(
        default=None, exclude_if=lambda value: value is None)
    skills: list[str]
    annual_midpoint: float | None
    method: str


class Insight(BaseModel):
    finding: str
    confidence: Literal["High", "Medium", "Low"]
    postings: int


class Recommendations(BaseModel):
    title: str
    salary_band: str
    skills: list[str]


class Brief(BaseModel):
    summary: str
    insights: list[Insight]
    recommendations: Recommendations
    outlook: Literal["Favourable", "Competitive", "Hard to fill"]
    reason: str
    run_notes: list[str]
    evidence: list[Evidence]


def annual(j, currency):
    factor = {"annual": 1, "year": 1, "yearly": 1, "hour": 2080, "hourly": 2080,
              "month": 12, "monthly": 12, "weekly": 52}.get(j["period"].lower())
    a, b = j["low"], j["high"]
    if (j["predicted"] or j["currency"] != currency or not factor or
            not a or not b or not 0 < a <= b or not isfinite(a + b)):
        return None
    value = (a + b) * factor / 2
    return round(value, 2) if isfinite(value) else None


def compile_brief(s):
    rows = sorted((j for j in s["results"] if j["relevant"]), key=lambda j: j["url"])
    currency = s["currency"]
    city = s["mode"] == "Adzuna" or (
        s["mode"] == "Live" and s["location"].strip().casefold() != "remote")
    evidence = []
    for row in rows:
        job = dict(row)
        if city:
            job["adzuna_source"] = ADZUNA_HOME
            if job.get("predicted"):
                job.update(low=None, high=None)
        evidence.append(Evidence(**job, annual_midpoint=annual(job, currency)))
    n = len(rows)
    recent = sum(0 <= (date.fromisoformat(s["asof"]) - j.date).days < 7 for j in evidence)
    firms = Counter(j.company for j in evidence if j.company != "Unknown")
    skills = Counter(k for j in evidence for k in j.skills)
    pay = [j.annual_midpoint for j in evidence if j.annual_midpoint is not None]
    disclosed = sum(bool(not j.predicted and j.low and j.high and 0 < j.low <= j.high)
                    for j in evidence)
    m = len(pay)
    share = m / n if n else 0
    thin = n < s["target"]
    notes = [f'{s["mode"]} · observed {s["asof"]} · target {s["target"]} · {n} analysed',
             *s["history"], *s["log"],
             "Sample only. Remote includes geographic restrictions. Dates use the source posting date.",
             "Pay uses complete, non-predicted structured ranges in the selected currency. "
             "Annual midpoint assumed unless labelled. Hourly × 2,080. No FX or text-only pay.",
             "Outlook estimates competition from observed ads. Talent supply is unknown."]
    if city:
        notes.append(f"Vacancy and salary data from The Adzuna API ({ADZUNA_HOME}). "
                     "Scout calculates the statistics. Predicted pay is omitted.")
    if s["mode"] == "Replay":
        notes.append("Selected Remote OK facts and manually indexed skills. No model or network calls.")
    if thin:
        notes.append("Below target after two expansions. Validate before making a hiring decision.")
    if any(j["method"] == "fallback" for j in s["results"]):
        notes.append("Analysis fallback used literal title and keywords. Optional constraints may be missed.")
    limited = thin or s["mode"] != "Live" or any("fallback" in x or "Error" in x for x in notes)
    def insight(text, count, coverage=1):
        level = "Low" if count < 10 or coverage < .3 else (
            "High" if count >= 40 and coverage >= .7 and not limited else "Medium")
        return Insight(finding=text, confidence=level, postings=count)

    leaders = ", ".join(f"{k} ({v})" for k, v in firms.most_common(5)) or "unavailable"
    findings = [insight(f"{n} relevant ads, {recent} posted in the last 7 days.", n),
                insight(f"Leading employers — {leaders}.", sum(firms.values()))]
    band = "Collect more comparable salaries before setting a band"
    if n:
        findings.append(insight(f"{disclosed}/{n} ads disclose a complete structured range "
                                f"({disclosed/n:.0%}) before currency and period checks.", n))
    disclosure = f"{m}/{n} usable pay disclosures ({share:.0%})" if n else "No pay denominator"
    if m == 1:
        disclosure += f". Median {currency} {pay[0]:,.0f}. Too few observations for a useful interval"
    if m >= 2:
        q1, _, q3 = quantiles(pay, method="inclusive")
        interval = f"{currency} {q1:,.0f}–{q3:,.0f} per year"
        disclosure += f". Median {currency} {median(pay):,.0f}. Middle 50% — {interval}"
        band = interval + (" (provisional)" if m < 10 or share < .3 else "")
    findings.append(insight(disclosure + ".", m, share))
    for skill, count in skills.most_common(5):
        findings.append(insight(f"{skill} appears in {count} of {n} ads.", count))
    if not skills:
        findings.append(insight("No verified skill mentions.", 0))
    outlook, reason = "Competitive", "Insufficient evidence to infer ease of hiring. Use a cautious planning default."
    if n >= 10 and len(firms) >= 3 and not limited:
        if recent >= 20 and len(firms) >= 10:
            outlook, reason = "Hard to fill", f"{recent} fresh ads and {len(firms)} sampled employers indicate pressure."
        elif recent / n < .1 and len(firms) <= 5:
            outlook, reason = "Favourable", f"Only {recent} recent ads across a sample of {len(firms)} employers."
        else:
            reason = f"{len(firms)} employers in the sample compete for similar profiles."
    return Brief(summary=f'{s["role"]} in {s["location"]} returned {n} relevant postings across '
                 f'{len(firms)} identified employers. ' +
                 (f"Comparable pay appears in {m} of these ads." if n else "No market estimate is supported."),
                 insights=findings, recommendations=Recommendations(
                     title=s["role"], salary_band=band, skills=[k for k, _ in skills.most_common(5)]),
                 outlook=outlook, reason=reason, run_notes=notes, evidence=evidence)


def markdown(b):
    def safe(x):
        import re
        return re.sub(r"([\\*_<>#\[\]\x60|!])", r"\\\1", " ".join(x.split()))
    r = b.recommendations
    credit = [f"Vacancy and salary data from [The Adzuna API]({ADZUNA_HOME}).", ""] if any(j.adzuna_source for j in b.evidence) else []
    return "\n".join(["# Talent market brief", "", *credit, safe(b.summary), "", "## Insights", "",
        *[f"- **{i.confidence} · n={i.postings}** — {safe(i.finding)}" for i in b.insights],
        "", "## Recommendations", "", f"- Title — {safe(r.title)}",
        f"- Pay — {safe(r.salary_band)}", "- Lead skills — " + (safe(", ".join(r.skills)) or "Insufficient data"),
        "", "## Hiring outlook", "", f"**{b.outlook}** — {safe(b.reason)}",
        "", "## Run notes", "", *["- " + safe(x) for x in b.run_notes],
        "", "## Evidence", "", *[
            ("- " + ADZUNA_LABEL + " · " if j.adzuna_source else "- ") +
            f"[{safe(j.title)} · {safe(j.company)}]({str(j.url).replace(')', '%29')}) "
            f"— {j.date} · {safe(j.location)} · {safe(', '.join(j.skills))} · "
            f"{j.currency} {j.annual_midpoint or 'unavailable'} annual midpoint"
            for j in b.evidence], ""])

