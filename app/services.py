"""Service layer shared by the API, the eval runner and tests."""
import time
import uuid

from langgraph.types import Command

from app.agents import meeting
from app.graph import brief_graph, chat_graph, task_graph
from app.models import ApprovalDecision, ChatRequest, User
from app.storage.sqlite_repo import get_repo
from app.tracing import new_trace_id, step

GRAPH_LIMIT = {"recursion_limit": 25}
APPROVER_ROLES = {"brief_batch": {"head_of_trading"}, "meeting_answer": {"head_of_trading", "analyst"},
                  "task": {"head_of_trading", "analyst"}}
RESET = {k: None for k in ("route", "metrics", "drivers", "knowledge", "draft", "verified", "approval", "status")}


def _cfg(thread_id):
    return {"configurable": {"thread_id": thread_id}, **GRAPH_LIMIT}


def ask(user: User, question: str, thread_id: str | None = None, surface: str = "chat") -> dict:
    trace_id = new_trace_id()
    thread_id = thread_id or f"{surface}-{user.user_id}-{uuid.uuid4().hex[:8]}"
    t0 = time.perf_counter()
    with step(trace_id, "request", {"user_id": user.user_id, "surface": surface, "question": question}) as ev:
        req = ChatRequest(question=question, user=user, trace_id=trace_id, thread_id=thread_id, surface=surface)
        out = chat_graph().invoke({"request": req.model_dump(), **RESET}, _cfg(thread_id))
        status = out.get("status") or "answered"
        approval_id = None
        if out.get("__interrupt__"):
            status = "pending_approval"
            approval_id = get_repo().add_approval("meeting_answer", trace_id, thread_id, out["__interrupt__"][0].value)
        v = out.get("verified") or {}
        ev.update(output_summary={"status": status, "intent": out["route"]["intent"]}, verdict=v.get("verdict"))
    return {"trace_id": trace_id, "thread_id": thread_id, "intent": out["route"]["intent"],
            "route": out["route"], "answer": v.get("text", ""), "verdict": v.get("verdict"),
            "unmatched": v.get("unmatched", []), "citations": v.get("citations", []),
            "confidence": (out.get("draft") or {}).get("confidence"), "status": status, "approval_id": approval_id,
            "denied": bool(out.get("metrics") and out["metrics"]["denied"]),
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1)}


def run_briefs(actor: User) -> dict:
    trace_id = new_trace_id()
    batch_id = f"batch-{uuid.uuid4().hex[:8]}"
    out = brief_graph().invoke({"batch_id": batch_id, "trace_id": trace_id}, _cfg(f"brief-{batch_id}"))
    payload = out["__interrupt__"][0].value
    aid = get_repo().add_approval("brief_batch", batch_id, f"brief-{batch_id}", payload)
    get_repo().audit(actor.user_id, "briefs_run", {"batch_id": batch_id, "approval_id": aid})
    return {"batch_id": batch_id, "trace_id": trace_id, "approval_id": aid, **payload}


def resolve(approval_id: int, actor: User, approved: bool, note: str = "") -> dict:
    repo = get_repo()
    a = repo.get_approval(approval_id)
    if not a or a["status"] != "pending":
        raise KeyError(f"no pending approval {approval_id}")
    if actor.role not in APPROVER_ROLES[a["kind"]]:
        repo.audit(actor.user_id, "approval_forbidden", {"approval_id": approval_id, "kind": a["kind"]})
        raise PermissionError(f"role '{actor.role}' cannot approve {a['kind']}")
    graph = {"brief_batch": brief_graph, "meeting_answer": chat_graph, "task": task_graph}[a["kind"]]()
    decision = ApprovalDecision(approved=approved, by=actor.user_id, role=actor.role, note=note).model_dump()
    out = graph.invoke(Command(resume=decision), _cfg(a["thread_id"]))
    repo.resolve_approval(approval_id, "approved" if approved else "rejected", actor.user_id)
    repo.audit(actor.user_id, f"{a['kind']}_{'approved' if approved else 'rejected'}", {"approval_id": approval_id, "ref": a["ref"]})
    return {"approval_id": approval_id, "kind": a["kind"], "approved": approved,
            "result": out.get("result") or out.get("status") or {"task_id": out.get("task_id")}}


# ---------------- Meeting agent ----------------
MEETINGS: dict[str, list] = {}


def meeting_utterance(meeting_id: str, speaker: str, text: str, owner: User) -> dict:
    trace_id = new_trace_id()
    with step(trace_id, "meeting_listener", {"speaker": speaker, "text": text}) as ev:
        c = meeting.classify(text)
        ev.update(output_summary=c)
    event = {"speaker": speaker, "text": text, "kind": c["kind"], "reason": c["reason"], "trace_id": trace_id}
    if c["kind"] == "question":
        event["answer"] = ask(owner, text, thread_id=f"meeting-{meeting_id}-{uuid.uuid4().hex[:6]}", surface="meeting")
    elif c["kind"] == "action":
        tid = f"task-{meeting_id}-{uuid.uuid4().hex[:6]}"
        out = task_graph().invoke({"title": text, "owner": "analyst1", "source": f"meeting:{meeting_id}"}, _cfg(tid))
        event["approval_id"] = get_repo().add_approval("task", tid, tid, out["__interrupt__"][0].value)
    MEETINGS.setdefault(meeting_id, []).append(event)
    return event
