# AI Trading Assistant MVP: Architecture, Plan, Acceptance Criteria

Status: **approved and built**. All acceptance criteria below were verified offline.

## 1. Architecture

```
            Streamlit UI (stand-in for Teams/Outlook)          Power Automate (documented only)
   chat | Monday brief card | approvals | meeting sim             Mon 06:00 -> POST /briefs/run
                     |  JWT (role, markets, categories)                -> GET /briefs/{id} -> Teams card
                     v
  FastAPI  /auth/token /chat /briefs/run /briefs/{manager_id} /approvals/* /meeting/* /trace/{id} /eval
                     |
  LangGraph (typed AgentState; one owner per field; Pydantic handoffs; SqliteSaver checkpointer)
   router -> metrics -> drivers(<=3 rounds) -> knowledge(RAG) -> writer({{m1}} placeholders)
          -> verifier(code) -> [interrupt(): approval / low-confidence / task] -> END
   meeting_listener: transcript chunks -> detects trading questions -> same graph
                     |
  Interfaces (swap offline <-> live from APP_MODE, same code and tests):
   DataSource   : MockWarehouse / MockAnalytics / MockCompetitor (seeded) | real APIs later
   LLM          : RuleLLM (rules + templates)                             | AzureOpenAI chat
   Embedder     : HashEmbedder (deterministic, no download)               | Azure text-embedding-3-small
   VectorStore  : Chroma (local, persisted)                               | Azure AI Search (hybrid, REST)
   Repository   : SQLite (users, briefs, approvals, tasks, audit_log)     | Cosmos DB
```

**Deterministic in code:** metric maths, RBAC and row-level filtering (deny by default, inside the tools), number checking, brief layout, citations, scheduling.
**Agents (LLM in live mode, rules/templates offline):** routing fallback, metric choice, driver explanation, commentary, question detection.

**Grounding rule:** every metric tool returns `MetricResult{id, value, unit, source{system, endpoint, params, timestamp, link}}`. The writer only emits `{{m1}}` placeholders. Code fills in the values. The verifier extracts every number from the final text and matches it against tool results (with rounding tolerance). Any number it can't match is replaced with "I can't confirm that figure", and the run is flagged. Retrieved text is never a source of numbers.

**Security:** HS256 JWT signed with JWT_SECRET (offline falls back to a dev secret). Roles: trading_manager, head_of_trading, analyst, auditor. Refusals are written to the audit log. Retrieved and competitor text is wrapped as data, and tools are on an allow-list.

**Observability:** every agent step emits a JSON event `{trace_id, agent, input_summary, tool_calls, output_summary, verdict, duration_ms, tokens}` to SQLite and stdout. `GET /trace/{id}` returns the full trace.

## 2. Repo layout

```
app/  config.py  models.py  security.py  storage/ (repo.py, sqlite_repo.py)
      data/ (seed.py, sources.py, metrics.py)   rag/ (chunker.py, embedder.py, store.py, docs/*.md)
      llm/ (base.py, offline.py, azure.py)      agents/ (router, metrics, drivers, knowledge, writer, verifier, meeting)
      graph.py  briefs.py  cards.py  tracing.py  api.py
ui/streamlit_app.py   scripts/ (check_env.py, simulate_meeting.py, seed.py)
eval/ (golden.json, rag_golden.json, run_eval.py)   tests/   powerautomate/README.md
Dockerfile  docker-compose.yml  .env.example  .gitignore  README.md  ARCHITECTURE.md
```

## 3. Implementation plan (about 30 min of build)

1. Config and settings: absolute root path, real env vars override, live mode fails listing missing vars, `.env.example`, `.gitignore`. **`.env` is never read by me.**
2. Seeded data: 5 markets × 6 categories × 8 weeks × 2 channels, with the 3 planted stories. Mock sources and metric tools with RBAC enforced inside them.
3. RAG: section-aware chunking (500 chars / 10% overlap), metadata and version, deterministic embedder, Chroma, top-4 with citations, plus a RAG golden set.
4. Agents and LangGraph: SqliteSaver, interrupt()/resume, capped retries and tool calls.
5. Briefs, Adaptive Card JSON, approvals (head_of_trading batch, held briefs go to analyst), tasks, audit.
6. FastAPI, Streamlit, meeting simulator script, tracing.
7. Eval runner, pytest suite, Docker, docs (README, ARCHITECTURE, Power Automate).
8. Test, review, fix, retest. Then run the 6-step demo offline end to end.

## 4. Acceptance criteria

- [x] `pytest` is all green offline. Covers: verifier blocks an invented number; every brief number maps to a source; manager can't see other markets; held brief can't be sent without an analyst; only head_of_trading approves, and approval resumes the graph; drivers agent finds the DE stock cause; listener ignores small talk; settings load from .env when run from another folder.
- [x] `py eval/run_eval.py` writes `eval/report.json`. Hallucinated-number rate = 0. Golden set has ≥15 questions (3 stories, 3 unanswerable, 2 out of scope).
- [x] Demo steps 1–6 work offline with no keys and no internet.
- [x] `APP_MODE=live` with missing vars fails at startup, naming them. `scripts/check_env.py` prints set/unset only, never values.
- [x] API and UI find free ports automatically.
- [x] ROI is shown only as a placeholder formula. No invented business numbers.

## 5. Notes, risks and long-running steps

- **Python:** `python` isn't on PATH, but `py` (3.14.6) works. I'll use `py`.
- **Installed already:** langgraph, langgraph-checkpoint-sqlite, chromadb, fastapi, uvicorn, streamlit, pydantic(-settings), pytest, PyJWT, httpx, openai. **No downloads needed for offline.**
- **Not installed:** `azure-search-documents`. Suggestion: call Azure AI Search over REST with httpx, so no extra dependency.
- **Chroma on first use** can try to download an ONNX embedding model. I avoid that by always passing our own embedder.
- **Docker build is the slow step.** It pulls the python base image and runs pip install, which can take several minutes. Suggestion: I write the Dockerfile and compose but **don't build** them during the 30 minutes. You run `docker compose up --build` when you're ready.
- **`.env` isn't in the project folder** (the runbook says it exists). That's fine for offline. I'll create `.env.example` only and won't touch `.env`.
