"""Use real ChatOpenAI parsing over simulated HTTP. No outside calls or credentials."""
import json
from datetime import date
import httpx
import pytest
from langchain_openai import ChatOpenAI
from langchain_core.tools import tool

from live_check import run_cases, save_reports, verify_run
from sources import snapshot


def test_two_cases_over_mock_http(tmp_path):
    events = []

    def respond(req):
        payload = json.loads(req.content)
        fn = payload["tools"][0]["function"]["name"]
        events.append(fn)
        body = json.loads(payload["messages"][-1]["content"])
        if fn == "Scope":
            args = {"role_question": "Which specialty?", "location_question": "", "variants": []}
        elif fn == "search_jobs":
            args = dict(title=body["titles"][0], country=body["country"],
                        location=body["location"], days=body["days"], page=1)
        else:
            assert fn == "Batch"
            args = dict(labels=[dict(index=ad["index"], relevant=True, skills=["SQL", "Fabricated"])
                                for ad in body["ads"]])
        call = dict(id="call_1", type="function", function=dict(name=fn, arguments=json.dumps(args)))
        message = dict(role="assistant", content=None, tool_calls=[call])
        return httpx.Response(200, json=dict(id="test", object="chat.completion", created=1,
            model="fixture", choices=[dict(index=0, finish_reason="tool_calls", message=message)]))

    @tool
    def search_jobs(title: str, country: str, location: str, days: int, page: int = 1) -> dict:
        """Return controlled fixtures for a search."""
        return dict(jobs=[snapshot()[0] | dict(company=f"Company {i}", title=title,
            location=location, date=date.today().isoformat(), excerpt="Required SQL",
            url=f"https://example.org/{i}") for i in range(2)], error="")

    with httpx.Client(transport=httpx.MockTransport(respond)) as http:
        model = ChatOpenAI(api_key="fixture", http_client=http, max_retries=0)
        completed = run_cases(model, search_jobs)
    assert events == ["Scope", "search_jobs", "Batch", "Scope", "Scope", "search_jobs", "Batch"]
    assert len(completed["ambiguous"][3]) == 2 and not completed["clear"][3]
    save_reports(completed, tmp_path)
    for case in completed:
        b, calls, _, _ = completed[case]
        assert b.recommendations.skills == ["SQL"]
        assert len(list((tmp_path / case).iterdir())) == 4
        with pytest.raises(ValueError):
            verify_run({"brief": b.model_dump(), "selected_calls": [calls[0] | {"selected_by": "fallback"}]})


def test_remote_title_scope():
    from agent import remote_title_match
    search = dict(role="Software Engineer", location="Remote", details="")
    assert remote_title_match(search, "Senior Software Engineer (US only)")
    assert not remote_title_match(search, "Software Engineering")
    assert not remote_title_match(search | dict(details="Junior"), "Senior Software Engineer")
    assert not remote_title_match(search | dict(location="Denver"), "Software Engineer")
