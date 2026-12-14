from pathlib import Path
from langgraph.types import Command
from agent import build, request
from brief import Brief, markdown


def generate():
    graph = build()
    for name, role, location in [("clear", "Financial Analyst", "Remote"),
                                 ("ambiguous", "Engineer", "Texas")]:
        cfg = {"configurable": {"thread_id": name}}
        out = graph.invoke(request(role, location), cfg)
        if name == "ambiguous":
            assert out["__interrupt__"][0].value["kind"] == "clarify"
            out = graph.invoke(Command(resume={"role": "Software Engineer", "location": "Remote"}), cfg)
        b = Brief.model_validate(out["brief"])
        folder = Path("samples", name)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "brief.json").write_text(b.model_dump_json(indent=2), encoding="utf8")
        (folder / "brief.md").write_text(markdown(b), encoding="utf8")
        (folder / "questions.md").write_text(
            f"# {role}, {location}\n\n" + ("\n\n".join(out["history"]) or "No questions asked."), encoding="utf8")


if __name__ == "__main__":
    generate()
