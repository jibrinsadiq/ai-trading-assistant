"""FastAPI backend. Endpoints for the UI, Power Automate and Teams."""
import json
import re
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel

from app import services
from app.briefs import review_held
from app.cards import brief_card
from app.config import ROOT, get_settings
from app.models import User
from app.rag.store import get_store
from app.security import create_token, current_user, require
from app.storage.sqlite_repo import get_repo


@asynccontextmanager
async def lifespan(_):
    get_settings()   # live mode fails here naming any missing variable
    get_repo()
    get_store()      # builds / refreshes the knowledge index
    yield


app = FastAPI(title="AI Trading Assistant", version="0.1.0", lifespan=lifespan)


class LoginIn(BaseModel):
    user_id: str


class ChatIn(BaseModel):
    question: str
    thread_id: str | None = None


class DecisionIn(BaseModel):
    approved: bool
    note: str = ""


class ReviewIn(BaseModel):
    release: bool


class UtteranceIn(BaseModel):
    speaker: str
    text: str


@app.get("/health")
def health():
    return {"status": "ok", "mode": get_settings().APP_MODE}


@app.post("/auth/token")
def login(body: LoginIn):
    """Demo login by user id. Production: Entra ID (Azure AD) issues the token; roles come from app roles."""
    user = get_repo().get_user(body.user_id)
    if not user:
        raise HTTPException(404, "unknown user")
    get_repo().audit(user.user_id, "login", {})
    return {"access_token": create_token(user), "token_type": "bearer", "user": user.model_dump()}


@app.get("/users")
def users():
    return [u.model_dump() for u in get_repo().list_users()]


@app.get("/me")
def me(user: User = Depends(current_user)):
    return user.model_dump()


@app.post("/chat")
def chat(body: ChatIn, user: User = Depends(require("trading_manager", "head_of_trading", "analyst"))):
    return services.ask(user, body.question, body.thread_id)


@app.post("/briefs/run")
def briefs_run(user: User = Depends(require("head_of_trading", "analyst"))):
    return services.run_briefs(user)


@app.get("/briefs")
def briefs_list(batch_id: str | None = None, status: str | None = None,
                user: User = Depends(require("head_of_trading", "analyst"))):
    return get_repo().list_briefs(batch_id, status)


@app.get("/briefs/{manager_id}")
def brief_get(manager_id: str, user: User = Depends(require("trading_manager", "head_of_trading", "analyst"))):
    """Adaptive Card JSON for the manager's latest brief. Managers can only read their own."""
    if user.role == "trading_manager" and user.user_id != manager_id:
        get_repo().audit(user.user_id, "access_denied", {"brief_of": manager_id})
        raise HTTPException(403, "managers can only read their own brief")
    b = get_repo().latest_brief(manager_id)
    if not b:
        raise HTTPException(404, "no brief yet")
    return {"status": b["status"], "brief": b, "card": brief_card(b)}


@app.post("/briefs/{brief_id}/review")
def brief_review(brief_id: str, body: ReviewIn, user: User = Depends(require("analyst"))):
    try:
        return review_held(brief_id, user, body.release)
    except (ValueError, KeyError) as e:
        raise HTTPException(400, str(e))


@app.get("/approvals")
def approvals(status: str | None = "pending", user: User = Depends(require("head_of_trading", "analyst", "auditor"))):
    return get_repo().list_approvals(status)


@app.post("/approvals/{approval_id}")
def approve(approval_id: int, body: DecisionIn, user: User = Depends(require("head_of_trading", "analyst"))):
    try:
        return services.resolve(approval_id, user, body.approved, body.note)
    except PermissionError as e:
        raise HTTPException(403, str(e))
    except KeyError as e:
        raise HTTPException(404, str(e))


@app.post("/meeting/{meeting_id}/utterance")
def utterance(meeting_id: str, body: UtteranceIn, user: User = Depends(require("head_of_trading", "analyst"))):
    return services.meeting_utterance(meeting_id, body.speaker, body.text, user)


@app.get("/meeting/{meeting_id}")
def meeting_get(meeting_id: str, user: User = Depends(require("head_of_trading", "analyst"))):
    return services.MEETINGS.get(meeting_id, [])


@app.get("/tasks")
def tasks(user: User = Depends(current_user)):
    return get_repo().list_tasks()


@app.get("/audit")
def audit(limit: int = 200, user: User = Depends(require("auditor", "head_of_trading"))):
    return get_repo().list_audit(limit)


@app.get("/trace/{trace_id}")
def trace(trace_id: str, user: User = Depends(current_user)):
    events = get_repo().get_trace(trace_id)
    if not events:
        raise HTTPException(404, "trace not found")
    owner = next((m.group(1) for e in events if e["agent"] == "request"
                  for m in [re.search(r'"user_id": "([^"]+)"', e["input_summary"])] if m), None)
    if user.role == "trading_manager" and owner != user.user_id:
        raise HTTPException(403, "managers can only read their own traces")
    return {"trace_id": trace_id, "events": events}


@app.get("/eval/report")
def eval_report(user: User = Depends(current_user)):
    p = ROOT / "eval" / "report.json"
    if not p.exists():
        raise HTTPException(404, "run `py eval/run_eval.py` first")
    return json.loads(p.read_text(encoding="utf-8"))
