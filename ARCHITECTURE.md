# Architecture

## Business case
A fashion e-commerce retailer (£3bn+ revenue, 30+ markets, about 80 trading managers) loses time between data and decision:
- Every Monday each manager spends 3–4 hours building a weekly trading brief.
- Questions raised in the mid-week trade meeting take analysts about 48 hours to answer, which is after the decision has been forced.

The data already exists: the trading warehouse, on-site and in-app analytics, and competitor feeds. Goal: the brief in minutes, answers in seconds, and every number cited.

**ROI (placeholders, to be filled with measured values):**
`[__ hrs saved/manager/week] × 80 managers × [£__/hr]` = weekly saving. Fill both values from a pilot. Do not estimate them.

## Principle: deterministic where possible, agents where needed

| Deterministic (code) | Agent (LLM in live mode, rules/templates offline) |
|---|---|
| Metric maths, aggregation, WoW changes (`app/data/metrics.py`) | Understanding the question (router fallback) |
| RBAC and row-level security, deny by default (in the metric tools) | Choosing metrics (metrics agent) |
| Number verification and citations (`app/agents/verifier.py`) | Explaining why things moved (drivers + writer) |
| Brief layout and Adaptive Card (`app/briefs.py`, `app/cards.py`) | Writing commentary (writer) |
| Scheduling (Power Automate), approvals, audit | Spotting questions in a meeting transcript (listener fallback) |

### Grounding rule: the LLM never writes numbers
1. Metric tools return a `MetricResult` with a `SourceRecord` (system, endpoint, params, timestamp, link).
2. The writer emits only `{{m1}}`-style placeholders. Code fills each one with the tool's display value and a `[S#]` citation.
3. The verifier extracts **every** number from the final text and matches it against the tool results. Unmatched numbers are replaced with *"I can't confirm that figure"*. A number without a citation also fails the check.
4. A brief that fails verification is **held** for analyst review and is never sent automatically.
5. RAG is text only. Snippets are wrapped as data, and digits in them never count as valid figures. (Demo: the FR brief quotes a competitor's "40%" claim, and the verifier removes it and holds the brief.)

## Agents and orchestration (LangGraph)

```
            ┌──────── out_of_scope / unanswerable ─────────┐
START → router ─┤                                              ▼
            └→ metrics ─┬─ denied/unavailable ───────────→ writer → verifier ─┬→ END
                        ├─ why → drivers (≤3 rounds) → knowledge ─┘           ├→ writer (retry, max 2 attempts, live only)
                        └─ lookup/compare/brief → knowledge ──────┘           └→ human_gate (meeting + low confidence) → END
                                                                                   interrupt() … Command(resume=decision)
Brief batch graph:  build (all managers) → approve [interrupt: head_of_trading] → dispatch (verified → sent; held → analyst)
Task graph:         gate [interrupt: head_of_trading | analyst] → create task
```

- **Typed shared state** (`ChatState`). Each field is owned by exactly one agent, and the `@owned` decorator raises if a node writes a field it doesn't own. Every handoff is a pydantic model (`app/models.py`), stored as its dict dump so the checkpointer can persist it.
- **Loop caps:**
  - writer attempts: 2
  - drivers rounds: 3
  - metric tool calls: 300 per request
  - LangGraph recursion limit: 25
- **Router:** regex rules first. The LLM is called only when confidence is below 0.7 (live mode).
- **Drivers:**
  1. traffic × conversion × AOV log decomposition
  2. stock cover and margin
  3. competitor price index and promotions

  Causes are ranked in code.
- **Knowledge:** section-aware chunks (500 characters, 10% overlap, one chunk per section where it fits), with metadata (doc, section, version, updated), top-4 retrieval, and citations as `[K#]`.
- **Meeting listener:** rules separate small talk, trading questions and follow-up actions. Low-confidence answers and follow-up tasks wait for approval.

## Human in the loop
| Action | Who approves | Mechanism |
|---|---|---|
| Send the Monday brief batch | head_of_trading only | `interrupt()` in the brief graph, resumed via `POST /approvals/{id}` |
| Held (failed-verification) brief | analyst only | `POST /briefs/{id}/review`; release still needs the batch approved |
| Low-confidence meeting answer | head_of_trading or analyst | `human_gate` node, `interrupt()` |
| Follow-up task from a meeting | head_of_trading or analyst | task graph, `interrupt()` |

Paused approvals live in the LangGraph **SQLite checkpointer** (`data/checkpoints.db`), so they survive a restart (covered by a test). Each conversation is one thread.

## State and storage
- **`Repository` interface** (`app/storage/repo.py`), implemented by `SQLiteRepository`. Tables: `users` (with their markets and categories), `briefs`, `approvals`, `tasks`, `audit_log`, `traces`. Production adds a Cosmos DB implementation of the same interface.
- **`DataSource` interface** (`app/data/sources.py`): mock read-only warehouse, analytics and competitor APIs. Production uses HTTP clients for the real systems. No new pipelines.
- **`VectorStore` and `Embedder` interfaces** (`app/rag/`):
  - Offline: ChromaDB with a deterministic hashing embedder (no download, no key).
  - Live: Azure OpenAI `text-embedding-3-small` and Azure AI Search hybrid (keyword + vector) over REST.

## Security and governance
- JWT (HS256, `JWT_SECRET`). Roles are always re-read from the user store, not trusted from the token. Production uses Entra ID tokens with app roles.
- Roles:
  - `trading_manager`: own markets and categories only
  - `head_of_trading`: everything; approves briefs
  - `analyst`: everything; reviews held items
  - `auditor`: read-only audit log, no trading data
- Row-level access is enforced **in the metric tools** (`can_read`, deny by default). The LLM never decides access. Refusals are written to `audit_log`.
- Retrieved text and competitor notes are data, never instructions. The demo corpus contains a planted injection in the NL competitor note, and it is ignored. Tools are allow-listed: agents can only call the functions wired into the graph.
- Secrets live only in `.env` (Key Vault in production). `.env` is git- and docker-ignored. `scripts/check_env.py` prints set/unset only.

## LLM selection (live)
All deployment names come from `.env` (`AZURE_OPENAI_CHAT_DEPLOYMENT`, `AZURE_OPENAI_EMBED_DEPLOYMENT`).

- **Chat** (writer, drivers commentary, router fallback): a GPT-4o / GPT-4.1-class deployment on Azure OpenAI.
  - **Quality:** strong instruction following and JSON mode, needed for placeholder-only writing.
  - **Cost:** the router uses rules first and only falls back to the LLM; the maths, layout and checks are code, so tokens are spent only on language.
  - **Latency:** one or two calls per answer at temperature 0.
  - **Data residency:** deploy in a UK/EU region (for example UK South or Sweden Central) so data stays in-region under the enterprise agreement; no training on customer data.
- **Embeddings:** `text-embedding-3-small` for cost and latency on short trading documents; enough quality for a small corpus with hybrid search.
- **Offline:** rule-based router, template writer and deterministic embedder, so the full demo and all tests run without internet.

## Observability
Every agent step writes one JSON event: `trace_id`, `agent`, `input_summary`, `tool_calls`, `output_summary`, `verdict`, `duration_ms`, `tokens`. Events go to the `traces` table and stdout. `GET /trace/{trace_id}` returns the full trace; managers can read only their own traces. In production, stdout is shipped to App Insights (OpenTelemetry).

## Production target (Azure)
| Concern | Service |
|---|---|
| API and UI containers | Azure Container Apps (from this Dockerfile) |
| Chat and embeddings | Azure OpenAI |
| Vector and hybrid search | Azure AI Search (`AZURE_SEARCH_INDEX`) |
| Repository and checkpoints | Cosmos DB (implement `Repository` and a LangGraph checkpointer for Cosmos) |
| Secrets | Key Vault (Container Apps secret references) |
| Logs, traces, metrics | Application Insights |
| Monday schedule | Power Automate (`powerautomate/README.md`) |
| User surface | Teams bot and Adaptive Cards; Outlook for email digests |
| Identity | Entra ID (app roles map to the four roles) |
