from access import owner_profile, preference
from langgraph.store.memory import InMemoryStore


def test_restrict_owner():
    env = {"SCOUT_OWNER_EMAIL": "owner@sample.invalid"}
    for value in (None, "", "anonymous", "other@sample.invalid", "owner@sample.invalid.evil"):
        assert owner_profile(value, env) is None
    assert owner_profile("OWNER@sample.invalid", env)
    assert owner_profile(None, {}) is None
    assert owner_profile("other@sample.invalid", dict(env, SCOUT_LOCAL_ONLY="1")) is None


def test_currency_across_stores(tmp_path):
    db = tmp_path / "prefs.db"
    preference("one", "INR", db)
    assert preference("two", path=db) is None
    assert preference(None, "GBP", db) is None
    restored = InMemoryStore()
    restored.put(("preferences", "one"), "currency", {"code": preference("one", path=db)})
    assert restored.get(("preferences", "one"), "currency").value == {"code": "INR"}


def test_anonymous_user_cannot_select_live(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.delenv("SCOUT_PUBLIC_REVIEW", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "fixture")
    monkeypatch.setenv("SCOUT_OWNER_EMAIL", "owner@sample.invalid")
    app = AppTest.from_file("app.py", default_timeout=60).run()
    assert not app.exception
    assert app.radio[0].options == ["Replay", "Remote feed"]


def test_explicit_reviewer_access(monkeypatch, tmp_path):
    import sources
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(sources, "LEDGER", tmp_path / "usage.db")
    monkeypatch.setenv("SCOUT_PUBLIC_REVIEW", "1")
    monkeypatch.setenv("GROQ_API_KEY", "fixture")
    for key in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY"):
        monkeypatch.setenv(key, "fixture")
    monkeypatch.setenv("SCOUT_CITY_LIMIT", "24")
    app = AppTest.from_file("app.py", default_timeout=60).run()
    assert not app.exception and app.radio[0].value == "Live"
    assert "Adzuna" in app.radio[0].options
    assert sources.adzuna_remaining() == 24


def test_limited_model(monkeypatch, tmp_path):
    import sources
    import pytest
    monkeypatch.setattr(sources, "LEDGER", tmp_path / "usage.db")
    for _ in range(10):
        sources.limit_model_request(None)
    with pytest.raises(RuntimeError):
        sources.limit_model_request(None)
