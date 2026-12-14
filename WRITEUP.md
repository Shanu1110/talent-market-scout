# Talent Market Scout | Design decisions

**Goal.** A customer success manager needs a defensible starting point for a hiring conversation. Each brief includes the ads used, annual salary midpoints and per-ad skills so a reviewer can check the conclusions.

### Graph and state

A typed LangGraph StateGraph separates scope, human input, planning, collection, analysis and reporting. The first decision checks whether a search would be meaningful. The second counts relevant results after analysis. That ordering prevents a page of unrelated ads from ending the search prematurely.

The model chooses from approved searches through a bound LangChain tool. Code fixes geography, validates arguments and limits each round. The graph widens dates and eligible titles at most twice. A shared remote feed can be filtered again without another download. URL and employer/title/location keys reduce duplicates.

LangGraph Send distributes up to 20 excerpts per task with four concurrent workers. The model returns validated labels for every index. Code verifies skill mentions, normalizes aliases and merges per-posting records before computing statistics. This avoids averaging batch medians or giving a repeated skill extra weight. The final Pydantic brief and Markdown share one source of truth.

### Human control

An ambiguous request triggers one or two targeted questions via interrupt(). The UI retains the thread ID, resumes through Command and reassesses the updated request. Three unresolved rounds stop safely. Optional review allows title alternatives and date edits or cancellation before fetching. Interrupt nodes perform no external writes before pausing because LangGraph re-enters them on resume.

### Failure modes

The feed is a sample. Employer ad volume cannot establish candidate supply. Competitive is a cautious default for inadequate evidence. Identical titles may hide separate vacancies. Truncated descriptions can omit requirements, while literal fallback can miss intent or count incidental skills. Pay statistics exclude predicted, unmatched and incomplete ranges. Annualization can misrepresent part-time contracts. A provider outage appears in run notes and must never be read as proof of zero demand.

### Next steps

The hosted review app shares a limited API budget. A restart can reset its counters. Before scaling, move quotas to durable storage, label a benchmark for relevance and skill precision, calibrate outlook against hiring outcomes and review source redistribution terms. Add tenant authentication, encrypted checkpoints with deletion controls and monitoring. Keep credentials server-side. Owner currency survives new sessions through a local SQLite backing file. Redeployment can erase it. Pauses remain session-scoped.
