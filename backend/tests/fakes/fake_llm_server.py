"""TEST-ONLY OpenAI-compatible server for browser end-to-end tests (CI). Never deploy it.

    python -m tests.fakes.fake_llm_server --port 9100

Behaves like a tiny deterministic model: routes with the keyword router, has each specialist call one
real tool (with job ids taken from earlier real tool results), and writes a short answer that cites S1
when the prompt contains sources. Everything the assistant shows is still produced by the real backend:
tools, scores, cards, citations checks, approvals, memory.
"""

from __future__ import annotations

import argparse
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app.agents.orchestrator import keyword_route
from tests.fakes.openai_fake import render, system_text

UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")

FIRST_TOOL = {
    "Resume Agent": lambda task, ids: {"name": "analyze_resume", "args": {}},
    "Job Discovery Agent": lambda task, ids: {"name": "search_jobs", "args": {"query": task, "limit": 5}},
    "Matching Agent": lambda task, ids: {"name": "rank_job_opportunities", "args": {"limit": 3}},
    "Skill Gap Agent": lambda task, ids: (
        {"name": "compare_candidate_skills", "args": {"job_id": ids[0]}}
        if ids
        else {"name": "generate_learning_roadmap", "args": {"weekly_hours": 8}}
        if re.search(r"\b(roadmap|plan)\b", task, re.I)
        else {"name": "analyze_skill_gaps", "args": {}}
    ),
    "Career Coach Agent": lambda task, ids: {"name": "get_candidate_profile", "args": {}},
    "Interview Agent": lambda task, ids: (
        {"name": "generate_mock_interview", "args": {"count": 4}}
        if re.search(r"\b(practi[cs]e|mock)\b", task, re.I)
        else {"name": "get_candidate_profile", "args": {}}
    ),
    "Application Agent": lambda task, ids: (
        {"name": "save_job", "args": {"job_id": ids[0], "status": "saved"}}
        if ids and re.search(r"\bsave\b", task, re.I)
        else {"name": "get_application_history", "args": {}}
    ),
}


def respond(body: dict) -> dict:
    sys = system_text(body)
    msgs = body["messages"]
    if "You route requests" in sys:
        convo = msgs[-1]["content"]
        latest = [ln for ln in convo.splitlines() if ln.startswith("User: ")][-1][6:]
        agents = [] if latest.strip().lower().rstrip("!.") in {"hi", "hello", "thanks"} else keyword_route(latest)
        if re.search(r"\bprefer\b", latest, re.I) and not re.search(r"\b(find|search|save)\b", latest, re.I):
            agents = []
        return {"content": json.dumps({"query": latest, "agents": agents, "needs_documents": True})}
    if "You extract durable career facts" in sys:
        text = msgs[-1]["content"]
        m = re.search(r"I prefer remote[^.\n]*", text)
        mem = (
            [
                {
                    "category": "job_preference",
                    "key": "work_modes",
                    "value": "Remote",
                    "items": ["remote"],
                    "confidence": 0.9,
                    "evidence": m.group(0),
                }
            ]
            if m
            else []
        )
        return {"content": json.dumps({"memories": mem})}
    if "You write learning roadmaps" in sys:
        ids = re.findall(r"id (\d+): skills \[([^\]]+)\]", msgs[-1]["content"])
        return {
            "content": json.dumps(
                {
                    "title": "Your learning roadmap",
                    "milestones": [
                        {
                            "id": int(i),
                            "title": f"Practise {skills}",
                            "objective": f"Use {skills} in a small, working project.",
                            "topics": ["Core concepts", "A worked example"],
                            "project": f"Build a small project that uses {skills} and write down what you learned.",
                        }
                        for i, skills in ids
                    ],
                }
            )
        }
    if "You write career documents" in sys:
        prompt = msgs[-1]["content"]
        role = re.search(r"Target role: (.+?)\.\n", prompt)
        company = re.search(r"Company: (.+?)\.\n", prompt)
        m = re.search(r"<<<RESUME\n(.*?)\nRESUME>>>", prompt, re.S)
        line = next((ln.strip() for ln in (m.group(1) if m else "").splitlines() if len(ln.split()) > 4), "")
        target = (role.group(1) if role else "this") + " role" + (f" at {company.group(1)}" if company else "")
        body = f"Dear Hiring Manager,\n\nI'm writing about the {target}. From my resume: {line}\n\nBest regards"
        return {"content": json.dumps({"title": f"Draft for the {target}", "content": body})}
    if "You write interview questions" in sys:
        return {"content": json.dumps({"questions": []})}  # the backend falls back to its grounded templates
    if "interview coach" in sys:
        m = re.search(r"<<<CANDIDATE ANSWER\n(.*?)\nCANDIDATE ANSWER>>>", msgs[-1]["content"], re.S)
        answer = (m.group(1) if m else "").strip()
        first = re.split(r"(?<=[.!?])\s", answer)[0]

        def c(score):
            return {"score": score, "reason": "Scored by the scripted test model."}

        return {
            "content": json.dumps(
                {
                    "technical_correctness": c(3),
                    "conceptual_understanding": c(3),
                    "clarity": c(4),
                    "relevance": c(4),
                    "depth": c(3),
                    "communication": c(4),
                    "strengths": ["Gives a concrete example"],
                    "improvements": ["Add how you checked the result"],
                    "feedback": "Clear and relevant; add more depth on how you verified the outcome.",
                    "improved_answer": first,
                }
            )
        }
    if "You are CareerPilot, a careers assistant" in sys:
        prompt = msgs[-1]["content"]
        has_sources = "[S1]" in prompt
        lines = ["Here's what I found for your request."]
        if has_sources:
            lines.append("Your resume shows relevant experience [S1].")
        lines += ["", "## Suggestions", "- Open the cards below for details."]
        return {"content": "\n".join(lines)}
    for label, first in FIRST_TOOL.items():
        if f"{label}:" in sys:
            human = next(m["content"] for m in msgs if m["role"] == "user")
            tool_msgs = [m["content"] or "" for m in msgs if m["role"] == "tool"]
            if not tool_msgs:
                return {"tool_calls": [first(human, UUID.findall(human))]}
            found = UUID.findall("\n".join(tool_msgs))
            top = f" Top job id: {found[0]}." if found else ""
            return {"content": f"{label} finished.{top}"}
    return {"content": "OK."}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))))
        resp = render(body, respond(body))
        self.send_response(resp.status_code)
        for k, v in resp.headers.items():
            if k.lower() not in {"content-length", "transfer-encoding"}:
                self.send_header(k, v)
        self.send_header("content-length", str(len(resp.content)))
        self.end_headers()
        self.wfile.write(resp.content)

    def log_message(self, *_args) -> None:  # quiet
        return


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9100)
    port = ap.parse_args().port
    print(f"fake LLM listening on :{port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
