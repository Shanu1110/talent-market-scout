from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock
import httpx
import sources
from agent import build, request


def test_two_attempts_even_if_timeout(tmp_path, monkeypatch):
    monkeypatch.setattr(sources, "LEDGER", tmp_path / "budget.db")
    get = Mock(side_effect=httpx.ReadTimeout("offline"))
    monkeypatch.setattr(httpx, "get", get)
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(lambda _: sources.read_api("https://api.adzuna.com/test", {}), range(12)))
    assert get.call_count == 2
    assert sources.adzuna_remaining() == 0


def test_city_window_reuse():
    api = Mock()
    api.invoke.return_value = {"jobs": [], "error": ""}
    out = build(provider=api).invoke(request("Data Analyst", "Bangalore", "Adzuna", country="in",
                                           currency="INR"), {"configurable": {"thread_id": "city"}})
    assert api.invoke.call_count == 1
    assert out["attempt"] == 2 and not out["brief"]["evidence"]
