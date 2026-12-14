from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from langgraph.types import Command

import sources
from agent import Batch, Label, Scope, build, mentions, request
from brief import annual, Brief, markdown

CFG = {"configurable": {"thread_id": "a"}, "max_concurrency": 4}


def test_pause_twice_then_approve():
    g = build()
    out = g.invoke(request("Engineer", "Texas", review=True), CFG)
    assert len(out["__interrupt__"][0].value["questions"]) == 2
    out = g.invoke(Command(resume={"role": "any", "location": "Remote"}), CFG)
    assert list(out["__interrupt__"][0].value["questions"]) == ["role"]
    out = g.invoke(Command(resume={"role": "Software Engineer"}), CFG)
    assert out["__interrupt__"][0].value["kind"] == "plan"
    assert not g.get_state({"configurable": {"thread_id": "b"}}).values
    out = g.invoke(Command(resume={"approve": True, "extra": ["Backend Engineer"], "days": 7}), CFG)
    assert len(out["brief"]["evidence"]) == 4
    assert out["attempt"] == 2


def test_cancel():
    g = build()
    g.invoke(request("Financial Analyst", "Remote", review=True), CFG)
    assert g.invoke(Command(resume={"approve": False}), CFG)["stopped"]


def test_clear():
    o = build().invoke(request("Financial Analyst", "Remote", target=2), CFG)
    assert not o["history"] and o["attempt"] == 0
    b = Brief.model_validate(o["brief"])
    assert "91,500" in markdown(b)
    assert "Excel" in b.recommendations.skills


def test_empty():
    o = build().invoke(request("Ice sculptor", "Remote"), CFG)
    assert not o["brief"]["evidence"] and o["attempt"] == 2
    assert "No pay denominator" in markdown(Brief.model_validate(o["brief"]))


def test_pay():
    row = dict(low=10, high=20, currency="USD", period="hourly", predicted=False)
    assert annual(row, "USD") == 31200
    assert annual(row, "EUR") is None
    for changes in [dict(predicted=True), dict(low=None), dict(period="fortnight"), dict(high=1)]:
        assert annual(row | changes, "USD") is None


def test_aliases():
    assert mentions("Postgres PostgreSQL", ["Postgres", "PostgreSQL", "SQL"]) == ["PostgreSQL"]


def test_large_live_contract():
    import json
    m, api = Mock(), Mock()
    api.name = "search_jobs"
    m.bind_tools.return_value.invoke.return_value = SimpleNamespace(
        tool_calls=[dict(name="search_jobs", args={"title": "Software Engineer"})])
    sizes = []
    def answer(messages):
        data = json.loads(messages[1][1])
        if "ads" not in data:
            return Scope(role_question="", location_question="", variants=[])
        sizes.append(len(data["ads"]))
        return Batch(labels=[Label(index=a["index"], relevant=True, skills=["Python", "Invented"])
                             for a in data["ads"]])
    m.with_structured_output.return_value.invoke.side_effect = answer
    rows = [sources.snapshot()[0] | dict(company=str(i), url=f"https://example.org/{i}")
            for i in range(221)]
    api.invoke.return_value = dict(jobs=rows + rows, error="")
    o = build(m, api).invoke(request("Software Engineer", "Remote", "Live", target=240)
                             | {"asof": "2026-12-14"}, CFG)
    assert len(o["brief"]["evidence"]) == 221
    assert sum(sizes) == 221 and max(sizes) == 20
    assert o["brief"]["evidence"][0]["skills"] == ["Python"]
    assert api.invoke.call_count == 1


def test_malformed():
    m, api = Mock(), Mock()
    m.with_structured_output.return_value.invoke.side_effect = ValueError()
    m.bind_tools.return_value.invoke.side_effect = ValueError()
    api.invoke.return_value = dict(jobs=sources.snapshot(), error="")
    o = build(m, api).invoke(request("Financial Analyst", "Remote", "Live")
                             | {"asof": "2026-12-14"}, CFG)
    assert o["brief"]["evidence"][0]["method"] == "fallback"


@pytest.mark.parametrize("code", [429, 503, 401, 0])
def test_errors(monkeypatch, code):
    monkeypatch.setattr(sources.time, "sleep", lambda _: None)
    mock = Mock(return_value=httpx.Response(code, request=httpx.Request("GET", "https://example.org")))
    if not code:
        mock.side_effect = httpx.ReadTimeout("timeout")
    monkeypatch.setattr(httpx, "get", mock)
    result = sources.search_jobs.invoke(dict(title="Analyst", location="Remote", country="us", days=7))
    assert result["error"] and not result["jobs"]
    assert mock.call_count == (1 if code == 401 else 3)


def test_current_feed_without_model():
    api = Mock()
    api.invoke.return_value = dict(jobs=sources.snapshot(), error="")
    result = build(provider=api).invoke(request("Software Engineer", "Remote", "Remote feed")
                                       | {"asof": "2026-12-14"}, CFG)
    assert api.invoke.call_count == 1
    assert len(result["brief"]["evidence"]) == 2
    assert result["brief"]["evidence"][0]["method"] == "keywords"
