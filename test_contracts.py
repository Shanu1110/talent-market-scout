from unittest.mock import Mock

from langgraph.types import Command

import sources
from agent import build, request
from brief import annual

CFG = {"configurable": {"thread_id": "test"}}


def test_adzuna(monkeypatch):
    for key in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY"):
        monkeypatch.setenv(key, "fixture")
    row = dict(title="Data Analyst", created="2026-12-12T00:00:00Z",
               location={"display_name": "Bangalore"}, company={"display_name": "Example"},
               description="<p>SQL</p>", salary_min=400000, salary_max=800000,
               salary_is_predicted="1", redirect_url="https://example.org/job")
    client = Mock(return_value=({"results": [row, {}]}, ""))
    monkeypatch.setattr(sources, "read_api", client)
    result = sources.search_jobs.invoke(dict(title="Data Analyst", location="Bangalore",
                                             country="in", days=14))
    assert client.call_args.args[0].endswith("/in/search/1")
    assert len(result["jobs"]) == 1 and result["error"]
    job = result["jobs"][0]
    assert job["excerpt"] == "SQL" and job["currency"] == "INR"
    assert annual(job, "INR") is None


def test_no_infinite_clarification():
    graph = build()
    graph.invoke(request("Analyst", "Remote"), CFG)
    for _ in range(3):
        out = graph.invoke(Command(resume={"role": "not sure"}), CFG)
    assert out["stopped"] and "brief" not in out


def test_currency_is_not_conversion():
    out = build().invoke(request("Financial Analyst", "Remote", currency="INR"), CFG)
    b = out["brief"]
    assert "2/2" in b["insights"][2]["finding"]
    assert "0/2" in b["insights"][3]["finding"]
    assert all(j["annual_midpoint"] is None for j in b["evidence"])


def test_adzuna_credit_and_predicted_pay_privacy():
    from brief import ADZUNA_HOME, ADZUNA_LABEL, Brief, compile_brief, markdown
    from datetime import date
    row = dict(sources.snapshot()[0], relevant=True, skills=[], method="model",
               period="annual", currency="INR", predicted=True, low=123456, high=234567, date=date.today().isoformat())
    for mode in ("Adzuna", "Live"):
        state = request("Data Analyst", "Bangalore", mode, country="in", currency="INR")
        state["results"] = [row, dict(row, url="https://example.org/second", predicted=False)]
        brief = Brief.model_validate_json(compile_brief(state).model_dump_json())
        assert all(j.adzuna_source == ADZUNA_HOME for j in brief.evidence)
        assert all(j.low is None and j.high is None for j in brief.evidence if j.predicted)
        assert markdown(brief).count(ADZUNA_LABEL) == 2
        assert "[The Adzuna API]" in markdown(brief)
    remote = build().invoke(request("Financial Analyst", "Remote"), CFG)
    assert "adzuna_source" not in remote["brief"]["evidence"][0]
