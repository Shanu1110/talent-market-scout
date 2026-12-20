# Talent Market Scout

Compare hiring demand and disclosed pay across job ads. The agent asks for clarification when a job title is ambiguous and flags thin evidence before suggesting a salary range.

**[Launch Streamlit](https://shanu-talent-scout.streamlit.app/)** · **[Interactive walkthrough](https://shanu1110.github.io/Portfolio-Shanu/demos/#scout)** · [Engineering decisions](#engineering-decisions) · [Test evidence](#test-evidence) · [![CI](https://github.com/Shanu1110/talent-market-scout/actions/workflows/check.yml/badge.svg)](https://github.com/Shanu1110/talent-market-scout/actions/workflows/check.yml)

[![Talent Market Scout portfolio walkthrough](https://raw.githubusercontent.com/Shanu1110/Shanu1110/565ebdc1edb3c3e1246a00e0241858684d1cdcb6/previews/scout.png)](https://shanu1110.github.io/Portfolio-Shanu/demos/#scout)

## Engineering decisions

- **Pause before fetching.** A reviewer can refine an ambiguous search before it consumes job API requests. A browser reload can lose an in-memory pause.
- **Separate calculation from narration.** Inspect the [saved salary brief](samples/clear/brief.md) alongside its [structured evidence](samples/clear/brief.json). Two comparable postings are useful for checking the calculation and too few to establish a market rate.
- **Replay first.** Saved data makes the workflow repeatable. Live job availability and provider latency vary.


## Test evidence

[GitHub Actions run](https://github.com/Shanu1110/talent-market-scout/actions/runs/50651558589) · **30 tests passed** · 95% statement coverage of `agent.py`. The run includes a downloadable JUnit report. Coverage applies only to the named code.

Run `python -m pytest -q` after [local setup](#start-locally). CI also regenerates the sample reports and checks for changes. The [integration suite](test_integration.py) simulates provider responses. It does not measure live model accuracy or cost.

[Design write-up](WRITEUP.md) · [Workflow diagram](#graph)

## Review in two minutes

1. **Check the numbers.** Select **See a salary brief**. The saved Financial Analyst example has two comparable ads and a median annual midpoint of USD 91,500. Open **Evidence** and choose **Comparable salaries** to check both inputs.
2. **Test the pause.** Choose **New search → Try clarification**. For *Engineer, Texas*, answer **Software Engineer** and **Remote** to change the scope to the saved dataset. Review the plan and approve it. The [saved run](samples/ambiguous/brief.md) keeps the original title choice after clarification. Adding **Backend Engineer** during review expands the result to four ads.
3. **Run a custom request.** Choose **New search → Live** and try **Software Engineer / Remote** or **Data Analyst / Bangalore / IN / INR**. Check **Decision log** for tool selection, expansion and fallback. Download the brief as Markdown or JSON.

The first two checks use saved data and spend no API quota. Live searches share limited server quotas. Results change with the feed. If a provider is unavailable, use **Replay** for the complete saved workflow. Enter public job criteria only.

### Sample runs

| Request | Clarification | Brief | Structured evidence |
| --- | --- | --- | --- |
| Financial Analyst · Remote | [No questions](samples/clear/questions.md) | [Read brief](samples/clear/brief.md) | [JSON](samples/clear/brief.json) |
| Engineer · Texas | [Two questions and answers](samples/ambiguous/questions.md) | [Read brief](samples/ambiguous/brief.md) | [JSON](samples/ambiguous/brief.json) |

### Code guide

| Component | What to inspect |
| --- | --- |
| [LangGraph workflow](agent.py) | Typed state, clarification, plan review, validated tool calls and bounded retries |
| [Data sources](sources.py) | Remote OK and Adzuna, response validation and request budgets |
| [Brief](brief.py) | Pay normalization, confidence rules, evidence and export formats |
| [Streamlit](app.py) · [Access](access.py) | Session isolation, caching and evidence filters |
| [Integration tests](test_integration.py) · [UI tests](test_ui.py) | Model tool parsing, checkpoint resume and reviewer workflows |

### Data sources

Remote listings come from [Remote OK](https://remoteok.com/). City vacancy and salary data come from [The Adzuna API](https://www.adzuna.co.uk/). Each city listing links to its original advert. Scout calculates the statistics and excludes predicted pay. Review the [Adzuna terms](https://developer.adzuna.com/docs/terms_of_service) before redistributing data or using the app commercially.

## Start locally

Use Python 3.13. From the repository root in PowerShell run

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

On macOS or Linux use .venv/bin/python in place of the Windows executable. Open http://localhost:8501. Replay requires no API keys.

| Mode | Try | Expected behaviour |
| --- | --- | --- |
| Replay | Financial Analyst, Remote, USD | No clarification. Two records and a USD 91,500 median. |
| Replay | Engineer, Texas | Two questions. Change scope explicitly to Software Engineer and Remote. Enable plan review and add Backend Engineer to expand from two to four ads. |
| Live | Software Engineer, Remote, USD | Groq by default on the hosted app and the public Remote OK feed. Remote ads can have country restrictions. |
| Live | Data Analyst, Bangalore, IN, INR | Groq on the hosted app and Adzuna. Select country and currency explicitly. |

### Live setup

Edit only the private .env next to app.py. Leave the published .env.example blank. Restart the local app after changes. On Streamlit Cloud, local files do not sync. Use app settings → Secrets, with quoted TOML values and owner access configured. Do not set SCOUT_LOCAL_ONLY to 1 on a server. Users never need to enter provider keys. Public city searches require explicit server opt-in.

Copy .env.example to .env. For private localhost testing only set SCOUT_LOCAL_ONLY=1 and bind Streamlit to 127.0.0.1. For the Streamlit Live mode, GROQ_API_KEY takes precedence when present. GROQ_MODEL can override the default. The standalone live_check.py requires Groq and Adzuna. For OpenAI, leave GROQ_API_KEY blank. Set OPENAI_API_KEY and optionally OPENAI_MODEL for a model supporting tool calls and structured responses. Add ADZUNA_APP_ID and ADZUNA_APP_KEY from [Adzuna](https://developer.adzuna.com/) for location searches. Restart Streamlit. Never commit .env. Requests and job excerpts go to the model provider and can incur costs. Keep personal and confidential information out of requests.

With the environment activated, run `python live_check.py` only after checking your Groq and Adzuna quotas. This calls external services. It exercises Data Analyst in Bangalore and Engineer in Texas with a clarification that moves the search to Software Engineer, Remote. Both must produce model-selected calls and validated evidence without fallback. It saves private JSON, Markdown, clarification records and safe tool parameters in a fresh ignored directory under private_runs. Review provider terms before publishing live data. The checked-in examples are offline replays.

## Verification

```shell
python -m pytest -q
python samples.py
```

Tests include thread isolation, vague answers, cancellations, edited plans, empty results, duplicate ads, 221 unique postings, compensation filters, model failures, provider mocks and Streamlit navigation. CI checks sample reproducibility.

## Graph

```mermaid
flowchart TD
    A[Assess request] -->|Unclear| B[Clarify]
    B -->|Resume| A
    A -->|Unresolved after three rounds| X[Stop]
    A -->|Clear| P[Plan]
    P -->|Optional| H[Review]
    H -->|Cancel| X
    H -->|Approve| F[Fetch and deduplicate]
    P -->|Automatic| F
    F -->|New rows| L[Parallel analysis]
    F -->|Empty| E[Evaluate]
    L --> E
    E -->|Below target and retries left| R[Broaden]
    R --> F
    E -->|Enough or exhausted| W[Validate brief]
```

| Typed state fields in agent.py | Purpose |
| --- | --- |
| role, location, country, details, currency | Current hiring scope and pay filter |
| mode, asof, target, review | Source, date anchor, target and plan approval |
| questions, rounds, history, stopped | Pending questions, limit, answers and exit reason |
| variants, days, attempt | Approved titles, lookback and expansion index |
| feed, seen, pending | Source records, deduplication keys and unseen ads |
| results | Append-only reducer for workers |
| selected_calls, log, brief | Decisions and validated report |

A random thread ID keeps each search separate. LangGraph interrupt and Command resume the same checkpoint. InMemoryStore retains currency across searches. An identified owner also restores currency from SQLite on the same host. Browser reloads or restarts can lose pauses and preferences.

The model selects approved title and page combinations through a bound LangChain tool. The graph fixes geography and date limits. Default lookbacks are 14, 30 and 90 days. The target controls stopping, not truncation. Adzuna returns one page of up to 20 ads per new search. Date expansion reuses the same 90-day source page. Remote OK reuses one feed capped at 500 rows. Send distributes batches of 20 with four concurrent workers. Invalid structured results get a second attempt before a logged deterministic fallback. Check the decision log for failures.

## Interpreting the evidence

The sample folders include questions, Markdown and JSON. Replay uses six selected [Remote OK](https://remoteok.com) records from its [public API](https://remoteok.com/api) observed on 14 December 2026. snapshot.json stores posting facts and manually indexed skill terms. Replay uses literal title matching and limited vocabulary. It cannot measure the entire market.

- Match duplicates by URL or normalized employer, title and location. Recency covers the observation day and six prior days. Employers use source names.
- Separate complete, non-predicted structured pay disclosure from comparable pay. Use annual midpoints in one currency with no FX conversion. Assume annual when unspecified and USD for Remote OK or local currency for Adzuna. Multiply hourly by 2,080, weekly by 52 and monthly by 12. Exclude text-only, incomplete or predicted ranges. Report median and inclusive quartiles. Withhold the band below two usable observations.
- Count each normalized skill once per posting. Postgres and PostgreSQL merge. Mention does not guarantee proficiency.
- Low confidence means fewer than ten supporting ads or below 30% applicable coverage. High requires at least 40 supports, at least 70% applicable coverage and no known degradation. Other cases are Medium. These thresholds flag unstable samples and are uncalibrated.
- Competitive is the cautious default when evidence is limited. With a clean sample meeting the target, ten ads and three named employers, at least 20 recent ads and ten firms signal Hard to fill. Under 10% recent and at most five firms signals Favourable. Actual talent supply and time to hire are unknown.

## Deployment

```shell
docker build -t talent-scout .
docker run --rm -p 127.0.0.1:8501:8501 talent-scout
```

For private live testing add --env-file .env before the image name. Health endpoint is /_stcore/health. Verify the image separately. For a public demo keep credentials out and use replay. A live multi-user rollout requires authentication, quotas, spend limits, durable tenant-specific checkpoints, data retention controls, provider licensing review and monitoring.

### Trace a finding

Open Evidence and choose an employer, skill, recent posting window or pay subset. Compare the source range, period, inclusion reason and normalized midpoint. Filtering does not change the downloaded brief. By default Live requires owner access. For limited recruiter evaluation see below. Remote feed uses literal matching, so verify listed skills and titles against the original ad.

### Access and quotas

Set SCOUT_OWNER_EMAIL in server secrets to the signed-in workspace owner's email and leave SCOUT_LOCAL_ONLY unset. By default visitors see Replay and Remote feed. To allow anyone with the link to use the server Groq and Adzuna quotas for evaluation, explicitly set SCOUT_PUBLIC_REVIEW="1" with a dedicated Groq key. Remove the flag to disable public AI. The shared app limits model requests to 10 per minute and 100 per rolling day on this host. No OpenAI fallback is enabled for visitors. Never deploy with local-only mode enabled. Use dedicated free accounts with provider-side limits. Store no secrets in source or browser fields.

SQLite stores request counters, model request timestamps and optional owner currency with a hashed identifier. Anonymous preferences and graph checkpoints are session-scoped. Managed hosting may discard local data on redeploy. Use durable storage before a production rollout.

### What the tests prove

The HTTP integration test runs the actual LangChain ChatOpenAI tool parser, LangGraph interrupts and report serializer against simulated provider responses. It checks both routes, an invented skill, audit files and rejection of fallback runs. This test cannot establish production model accuracy. Use live_check.py separately. The selected_calls state records the effective title, source, page, location, lookback, selector and response size, without credentials.

### Adzuna evaluation budget

Adzuna and Live share a city search cache for one hour. Each uncached city query consumes at most one attempt. SCOUT_CITY_LIMIT defaults to two and is capped at 24. Set this no higher than the verified remaining free allowance. Failures count and Adzuna HTTP retries are disabled. The counter is per host filesystem, not the provider account. It cannot track other deployments or survive storage replacement. Check the provider dashboard before redeploying. Remote OK is independent.
