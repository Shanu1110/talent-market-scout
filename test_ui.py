from streamlit.testing.v1 import AppTest


def test_ui():
    app = AppTest.from_file("app.py", default_timeout=60).run()
    assert not app.exception
    app.button[0].click().run()
    assert not app.exception and app.metric[0].value == "2"
    app.button[0].click().run()
    app.text_input[0].set_value("Engineer")
    app.text_input[1].set_value("Texas")
    app.checkbox[0].check()
    app.button[0].click().run()
    assert app.title[0].value == "Narrow the search"
    app.text_input[0].set_value("Software Engineer")
    app.text_input[1].set_value("Remote")
    app.button[1].click().run()
    assert app.title[0].value == "Review search plan"
    app.button[1].click().run()
    assert not app.exception and app.metric[0].value == "2"


def test_evidence_filter():
    app = AppTest.from_file("app.py", default_timeout=60).run()
    app.button[0].click().run()
    assert not app.exception and app.metric[4].value == "91,500"
    app.selectbox[0].select("Employer · EVERSANA").run()
    assert len(app.dataframe[0].value) == 1
    assert app.dataframe[0].value.iloc[0]["Pay"] == "Included"
    app.selectbox[0].select("Excluded salaries").run()
    assert not app.exception and len(app.dataframe[0].value) == 0


def test_reviewer_shortcuts_and_empty_recovery(monkeypatch):
    import httpx
    def offline(*args, **kwargs):
        raise AssertionError("Replay must never spend API quota")
    monkeypatch.setattr(httpx, "get", offline)
    app = AppTest.from_file("app.py", default_timeout=60).run()
    def click(label):
        next(b for b in app.button if b.label == label).click().run()
        assert not app.exception
    app.text_input[0].set_value("Data Analyst")
    app.text_input[1].set_value("Bangalore")
    click("Build market brief →")
    assert not app.metric
    click("See a salary brief")
    assert app.metric[4].value == "91,500"
    click("← New search")
    click("Try clarification")
    assert app.title[0].value == "Narrow the search"
    app.text_input[0].set_value("Software Engineer")
    app.text_input[1].set_value("Remote")
    click("Continue →")
    app.text_input[0].set_value("Backend Engineer")
    click("Approve and search")
    assert app.metric[0].value == "4"


def test_city_listing_credit(monkeypatch, tmp_path):
    import sources
    from datetime import date
    from brief import ADZUNA_LABEL
    monkeypatch.setattr(sources, "LEDGER", tmp_path / "usage.db")
    monkeypatch.setenv("SCOUT_PUBLIC_REVIEW", "1")
    for key in ("GROQ_API_KEY", "ADZUNA_APP_ID", "ADZUNA_APP_KEY"):
        monkeypatch.setenv(key, "fixture")
    row = dict(title="Data Analyst", created=date.today().isoformat(),
               location={"display_name": "Bangalore"}, company={"display_name": "Example"},
               description="SQL", salary_min=400000, salary_max=800000,
               redirect_url="https://example.org/job")
    monkeypatch.setattr(sources, "read_api", lambda *args: ({"results": [row]}, ""))
    app = AppTest.from_file("app.py", default_timeout=60).run()
    app.radio[0].set_value("Adzuna").run()
    app.text_input[0].set_value("Data Analyst")
    app.text_input[1].set_value("Bangalore")
    app.selectbox[0].select("in")
    app.selectbox[1].select("INR")
    next(b for b in app.button if b.label.startswith("Build market")).click().run()
    assert not app.exception
    assert any("The Adzuna API" in m.value for m in app.markdown)
    assert any("Adzuna" in h.proto.body for h in app.get("html"))
    assert "min-width:116px" in ADZUNA_LABEL
