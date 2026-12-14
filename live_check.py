"""Real-provider verification. Writes private reports only after both cases pass."""
import json
import os
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langgraph.types import Command

from agent import build, request
from brief import Brief, markdown


def verify_run(out):
    if not out.get("brief"):
        raise ValueError("No final brief. Review the request and clarification.")
    b = Brief.model_validate(out["brief"])
    calls = out.get("selected_calls", [])
    if not calls or any(c["selected_by"] != "model" for c in calls):
        raise ValueError("No verified model-selected searches.")
    if not b.evidence or any(j.method != "model" for j in b.evidence):
        raise ValueError("Evidence missing or extracted without a model.")
    if any("fallback" in n.lower() or "Error" in n for n in b.run_notes):
        raise ValueError("Provider failure or fallback. Check configuration and quota.")
    if len({str(j.url) for j in b.evidence}) != len(b.evidence):
        raise ValueError("Repeated evidence URL.")
    return b


def run_cases(model, provider=None):
    completed = {}
    for case, role, place in [("clear", "Data Analyst", "Bangalore"),
                              ("ambiguous", "Engineer", "Texas")]:
        graph = build(model, **({"provider": provider} if provider else {}))
        cfg = {"configurable": {"thread_id": str(uuid4())}, "max_concurrency": 1}
        args = dict(country="in", currency="INR") if case == "clear" else {}
        result = graph.invoke(request(role, place, "Live", target=2, **args), cfg)
        if case == "ambiguous":
            pauses = result.get("__interrupt__", [])
            if not pauses or pauses[0].value["kind"] != "clarify":
                raise ValueError("Missing clarification.")
            result = graph.invoke(Command(resume={"role": "Software Engineer", "location": "Remote"}), cfg)
        elif result.get("__interrupt__"):
            raise ValueError("Unexpected pause for a clear request.")
        brief = verify_run(result)
        completed[case] = (brief, result["selected_calls"], f"{role}, {place}", result["history"])
    return completed


def save_reports(completed, root):
    for name, (brief, calls, original, history) in completed.items():
        folder = root / name
        folder.mkdir(parents=True, exist_ok=False)
        for filename, body in {
            "brief.json": brief.model_dump_json(indent=2),
            "brief.md": markdown(brief),
            "questions.md": "# " + original + "\n\n" + ("\n\n".join(history) or "No questions asked."),
            "tool_calls.json": json.dumps(calls, indent=2)
        }.items():
            (folder / filename).write_text(body, encoding="utf8")


if __name__ == "__main__":
    load_dotenv()
    if not all(os.getenv(k) for k in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY", "GROQ_API_KEY")):
        raise SystemExit("Missing Adzuna or Groq configuration. No requests sent.")
    client = ChatOpenAI(model=os.getenv("GROQ_MODEL") or "openai/gpt-oss-20b",
                        api_key=os.environ["GROQ_API_KEY"], base_url="https://api.groq.com/openai/v1",
                        temperature=0, timeout=30, max_retries=0)
    target = Path("private_runs") / uuid4().hex[:10]
    try:
        save_reports(run_cases(client), target)
    except Exception as error:
        raise SystemExit(f"Verification failed ({type(error).__name__}). Check quota and provider access.") from None
    print("Verified both searches. Private reports:", target)
