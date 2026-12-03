"""LangGraph orchestration.

Typed shared state; each field is owned by exactly one agent (enforced). Every handoff is a pydantic model
(stored in state as its dict dump so the SQLite checkpointer can persist it across restarts).
Retries and tool calls are capped so nothing loops. Human-in-the-loop via interrupt()/Command(resume=...).
"""
import sqlite3
from functools import lru_cache
from typing import Optional, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.agents import drivers, knowledge, metrics_agent, router, verifier, writer
from app.config import get_settings
from app.data.metrics import AccessDenied, DataUnavailable, MetricTools
from app.models import (ApprovalDecision, ChatRequest, DriverFindings, Draft, KnowledgeBundle, MetricBundle,
                        RouteDecision, VerifiedAnswer)
from app.tracing import step

MAX_WRITER_ATTEMPTS = 2
LOW_CONFIDENCE = 0.7


class ChatState(TypedDict, total=False):
    request: dict      # ChatRequest      owner: api (input)
    route: dict        # RouteDecision    owner: router
    metrics: dict      # MetricBundle     owner: metrics
    drivers: dict      # DriverFindings   owner: drivers
    knowledge: dict    # KnowledgeBundle  owner: knowledge
    draft: dict        # Draft            owner: writer
    verified: dict     # VerifiedAnswer   owner: verifier
    approval: dict     # ApprovalDecision owner: human_gate
    status: str        #                  owner: human_gate (answered | pending | posted | rejected)


OWNERS = {"router": {"route"}, "metrics": {"metrics"}, "drivers": {"drivers"}, "knowledge": {"knowledge"},
          "writer": {"draft"}, "verifier": {"verified"}, "human_gate": {"approval", "status"}}


def owned(name):
    def deco(fn):
        def wrapper(state):
            out = fn(state)
            bad = set(out) - OWNERS[name]
            if bad:
                raise RuntimeError(f"agent '{name}' tried to write fields it does not own: {bad}")
            return out
        wrapper.__name__ = name
        return wrapper
    return deco


def _req(s) -> ChatRequest:
    return ChatRequest(**s["request"])


@owned("router")
def router_node(s):
    req = _req(s)
    with step(req.trace_id, "router", req.question) as ev:
        rd, tok = router.route(req)
        ev.update(output_summary=rd.model_dump(), tokens=tok)
    return {"route": rd.model_dump()}


@owned("metrics")
def metrics_node(s):
    req, rd = _req(s), RouteDecision(**s["route"])
    with step(req.trace_id, "metrics", {"intent": rd.intent, "markets": rd.markets, "categories": rd.categories}) as ev:
        tools = MetricTools(req.user)
        mb = metrics_agent.run(req.user, rd, tools, req.trace_id)
        ev.update(tool_calls=[{"metric": r.metric, "endpoint": r.source.endpoint, "params": r.source.params}
                              for r in mb.results],
                  output_summary={"results": len(mb.results), "denied": mb.denied, "unavailable": mb.unavailable})
    return {"metrics": mb.model_dump()}


@owned("drivers")
def drivers_node(s):
    req, rd = _req(s), RouteDecision(**s["route"])
    with step(req.trace_id, "drivers", f"why {rd.markets} {rd.categories}") as ev:
        mb = MetricBundle(**s["metrics"])
        tools = MetricTools(req.user, start_id=len(mb.results) + 1)
        try:
            df = drivers.run(rd, tools)
        except (AccessDenied, DataUnavailable) as e:
            df = DriverFindings(target=str(e))
        ev.update(tool_calls=[{"metric": r.metric, "endpoint": r.source.endpoint} for r in tools.results],
                  output_summary={"rounds": df.rounds, "causes": [c.driver for c in df.causes]})
        # driver metric results are appended to the metrics bundle by the writer step via the findings
        df_dump = df.model_dump()
        df_dump["results"] = [r.model_dump() for r in tools.results]
    return {"drivers": df_dump}


@owned("knowledge")
def knowledge_node(s):
    req, rd = _req(s), RouteDecision(**s["route"])
    with step(req.trace_id, "knowledge", req.question) as ev:
        kb = knowledge.run(req.question, rd)
        ev.update(tool_calls=[{"tool": "vector_search", "top_k": len(kb.snippets)}],
                  output_summary=[f"{x.doc_id}/{x.section} v{x.version}" for x in kb.snippets])
    return {"knowledge": kb.model_dump()}


def _all_results(s):
    res = MetricBundle(**s["metrics"]).results if s.get("metrics") else []
    if s.get("drivers"):
        from app.models import MetricResult
        res = res + [MetricResult(**r) for r in s["drivers"].get("results", [])]
    return res


@owned("writer")
def writer_node(s):
    req, rd = _req(s), RouteDecision(**s["route"])
    attempt = Draft(**s["draft"]).attempt + 1 if s.get("draft") else 1
    with step(req.trace_id, "writer", {"intent": rd.intent, "attempt": attempt}) as ev:
        mb = MetricBundle(**s["metrics"]) if s.get("metrics") else None
        if mb is not None:
            mb.results = _all_results(s)
        df = DriverFindings(**{k: v for k, v in s["drivers"].items() if k != "results"}) if s.get("drivers") else None
        kb = KnowledgeBundle(**s["knowledge"]) if s.get("knowledge") else None
        d, tok = writer.run(req.question, rd, mb, df, kb, attempt)
        ev.update(output_summary=d.template, tokens=tok)
    return {"draft": d.model_dump()}


@owned("verifier")
def verifier_node(s):
    req = _req(s)
    with step(req.trace_id, "verifier", "numeric + citation check") as ev:
        kb = KnowledgeBundle(**s["knowledge"]) if s.get("knowledge") else None
        va = verifier.verify(Draft(**s["draft"]).template, _all_results(s), kb)
        ev.update(output_summary=va.text, verdict=va.verdict)
    return {"verified": va.model_dump()}


@owned("human_gate")
def human_gate_node(s):
    req = _req(s)
    va = VerifiedAnswer(**s["verified"])
    decision = interrupt({"kind": "meeting_answer", "question": req.question, "answer": va.text,
                          "confidence": Draft(**s["draft"]).confidence, "verdict": va.verdict})
    d = ApprovalDecision(**decision)
    with step(req.trace_id, "human_gate", {"approved": d.approved, "by": d.by}) as ev:
        ev.update(output_summary="posted" if d.approved else "rejected")
    return {"approval": d.model_dump(), "status": "posted" if d.approved else "rejected"}


def after_router(s):
    return "writer" if s["route"]["intent"] in ("out_of_scope", "unanswerable") else "metrics"


def after_metrics(s):
    mb = s["metrics"]
    if mb["denied"] or mb["unavailable"]:
        return "writer"
    return "drivers" if s["route"]["intent"] == "why" else "knowledge"


def after_verifier(s):
    va, d = s["verified"], s["draft"]
    if va["verdict"] == "fail" and d["attempt"] < MAX_WRITER_ATTEMPTS and get_settings().live:
        return "writer"
    if _req(s).surface == "meeting" and (d["confidence"] < LOW_CONFIDENCE or va["verdict"] == "fail"):
        return "human_gate"
    return END


@lru_cache
def checkpointer() -> SqliteSaver:
    return SqliteSaver(sqlite3.connect(str(get_settings().path("checkpoints.db")), check_same_thread=False))


@lru_cache
def chat_graph():
    g = StateGraph(ChatState)
    for name, fn in [("router", router_node), ("metrics", metrics_node), ("drivers", drivers_node),
                     ("knowledge", knowledge_node), ("writer", writer_node), ("verifier", verifier_node),
                     ("human_gate", human_gate_node)]:
        g.add_node(name, fn)
    g.add_edge(START, "router")
    g.add_conditional_edges("router", after_router, ["writer", "metrics"])
    g.add_conditional_edges("metrics", after_metrics, ["writer", "drivers", "knowledge"])
    g.add_edge("drivers", "knowledge")
    g.add_edge("knowledge", "writer")
    g.add_edge("writer", "verifier")
    g.add_conditional_edges("verifier", after_verifier, ["writer", "human_gate", END])
    g.add_edge("human_gate", END)
    return g.compile(checkpointer=checkpointer())


# ---------------- Brief batch graph: build -> head_of_trading approval -> dispatch ----------------
class BriefBatchState(TypedDict, total=False):
    batch_id: str
    trace_id: str
    brief_ids: list
    decision: dict
    result: dict


def build_node(s):
    from app.briefs import build_all
    return {"brief_ids": build_all(s["batch_id"], s["trace_id"])}


def approve_node(s):
    from app.storage.sqlite_repo import get_repo
    briefs = [get_repo().get_brief(b) for b in s["brief_ids"]]
    decision = interrupt({"kind": "brief_batch", "batch_id": s["batch_id"],
                          "ready": [b["brief_id"] for b in briefs if b["status"] == "pending_approval"],
                          "held": [b["brief_id"] for b in briefs if b["status"] == "held"]})
    return {"decision": ApprovalDecision(**decision).model_dump()}


def dispatch_node(s):
    from app.briefs import dispatch
    return {"result": dispatch(s["batch_id"], ApprovalDecision(**s["decision"]), s["trace_id"])}


@lru_cache
def brief_graph():
    g = StateGraph(BriefBatchState)
    g.add_node("build", build_node)
    g.add_node("approve", approve_node)
    g.add_node("dispatch", dispatch_node)
    g.add_edge(START, "build")
    g.add_edge("build", "approve")
    g.add_edge("approve", "dispatch")
    g.add_edge("dispatch", END)
    return g.compile(checkpointer=checkpointer())


# ---------------- Follow-up task graph: propose -> approval -> create ----------------
class TaskState(TypedDict, total=False):
    title: str
    owner: str
    source: str
    decision: dict
    task_id: Optional[int]


def task_gate(s):
    decision = interrupt({"kind": "task", "title": s["title"], "owner": s["owner"], "source": s["source"]})
    return {"decision": ApprovalDecision(**decision).model_dump()}


def task_create(s):
    from app.storage.sqlite_repo import get_repo
    d = ApprovalDecision(**s["decision"])
    if not d.approved:
        return {"task_id": None}
    tid = get_repo().add_task(s["title"], s["owner"], s["source"], d.by)
    get_repo().audit(d.by, "task_created", {"task_id": tid, "title": s["title"]})
    return {"task_id": tid}


@lru_cache
def task_graph():
    g = StateGraph(TaskState)
    g.add_node("gate", task_gate)
    g.add_node("create", task_create)
    g.add_edge(START, "gate")
    g.add_edge("gate", "create")
    g.add_edge("create", END)
    return g.compile(checkpointer=checkpointer())
