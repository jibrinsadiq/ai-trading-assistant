"""Typed handoffs between agents. Every handoff is a pydantic model."""
from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field

Role = Literal["trading_manager", "head_of_trading", "analyst", "auditor"]
Intent = Literal["metric_lookup", "comparison", "why", "brief", "meeting_question", "out_of_scope", "unanswerable"]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class User(BaseModel):
    user_id: str
    name: str
    role: Role
    markets: list[str] = []
    categories: list[str] = []


class SourceRecord(BaseModel):
    system: str            # trading_warehouse | analytics | competitor_feed | knowledge
    endpoint: str
    params: dict
    timestamp: str = Field(default_factory=now_iso)
    link: str


class MetricResult(BaseModel):
    id: str                # m1, m2 ... placeholder key
    metric: str
    label: str
    value: float
    unit: Literal["gbp", "pct", "pp", "ratio", "weeks", "count", "index"]
    display: str           # canonical rendering; the ONLY way numbers reach text
    source: SourceRecord


class ChatRequest(BaseModel):
    question: str
    user: User
    trace_id: str
    thread_id: str
    surface: Literal["chat", "meeting", "brief"] = "chat"


class RouteDecision(BaseModel):
    intent: Intent
    markets: list[str] = []
    categories: list[str] = []
    metric: Optional[str] = None
    week: str
    prior_week: str
    confidence: float = 1.0
    method: Literal["rules", "llm"] = "rules"
    reason: str = ""


class MetricBundle(BaseModel):
    results: list[MetricResult] = []
    denied: list[str] = []          # scopes refused by RBAC
    unavailable: list[str] = []     # things the data can't answer
    tool_calls: int = 0


class Cause(BaseModel):
    driver: str                     # traffic | conversion | order_value | stock | price_promo | competitor | calendar
    summary_template: str           # text with {{m#}} placeholders only
    metric_ids: list[str] = []
    weight: float = 0.0


class DriverFindings(BaseModel):
    target: str = ""
    causes: list[Cause] = []
    rounds: int = 0


class Snippet(BaseModel):
    chunk_id: str
    doc_id: str
    title: str
    section: str
    version: str
    text: str
    score: float


class KnowledgeBundle(BaseModel):
    snippets: list[Snippet] = []


class Draft(BaseModel):
    template: str                   # contains {{m#}} placeholders, never raw numbers
    confidence: float = 1.0
    attempt: int = 1


class Citation(BaseModel):
    ref: str                        # S1, S2 ... or K1 for knowledge
    kind: Literal["metric", "knowledge"]
    source: dict


class VerifiedAnswer(BaseModel):
    text: str
    verdict: Literal["pass", "fail"]
    unmatched: list[str] = []
    uncited: list[str] = []
    citations: list[Citation] = []
    numbers_checked: int = 0


class ApprovalDecision(BaseModel):
    approved: bool
    by: str
    role: Role
    note: str = ""
