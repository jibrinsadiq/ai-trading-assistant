# AI Trading Assistant (MVP)

This MVP gives each trading manager:
- a Monday trading brief in minutes
- chat answers in seconds
- a meeting agent that answers trading questions as they come up

**Every number comes from a metric tool and carries a citation.** The model never writes numbers. A code verifier removes any number it can't match to a tool result.

- It runs **fully offline** (no keys, no internet).
- Set `APP_MODE=live` and fill the Azure values in `.env` to switch to Azure. Same code, same tests.
- **Streamlit is the local demo frontend.** The production surface is **Microsoft Teams** (Adaptive Cards, bot, meetings) and **Outlook**.

See `ARCHITECTURE.md` for the design and `PLAN.md` for the plan and acceptance criteria.

## Quick start (offline)
```bash
py -m pip install -r requirements.txt   # already installed on this machine
py scripts/check_env.py                 # shows which variables are set (never values)
py scripts/run.py                       # starts API + UI on the first free ports and prints both URLs
```
If `.env` says `APP_MODE=live` but the Azure values are empty, the API refuses to start and names the missing variables. For an offline demo, override it without editing `.env`:
```bash
APP_MODE=offline py scripts/run.py      # Git Bash
$env:APP_MODE="offline"; py scripts/run.py   # PowerShell
```

## Demo script (offline, end to end)
1. **Head of Trading → Monday brief page → "Run Monday briefs now"** (this is the `POST /briefs/run` that Power Automate calls). Then **log in as Germany Trading Manager → Monday brief.** You'll see headline metrics, top movers (Germany Dresses −18.0%), commentary and sources.
2. **Chat:** *"why did Dresses drop in Germany last week?"* The answer gives stock cover collapsing to 1.1 weeks as the cause, with conversion down and the DC replenishment delay as context. Every figure is cited `[S#]` and the calendar note is cited `[K#]`.
3. **Chat:** *"how did Denim do in France last week?"* The request is refused and logged. Log in as the Auditor to see it on the Audit log page.
4. **Head of Trading → Approvals → approve the brief batch.** DE, UK and NL/SE briefs are sent. The **France brief is held**: its commentary quoted a competitor's "40%" claim that no tool produced, so the verifier replaced it. **Analyst → Monday brief → mgr_fr → Release / Reject.**
5. **Head of Trading → Meeting simulator → Stream scripted transcript** (or `py scripts/simulate_meeting.py --api <API URL>`).
   - Small talk is ignored.
   - DE Dresses, FR Denim and UK Knitwear are answered with sources.
   - The vague "how are shoes looking?" waits for approval as a low-confidence answer.
   - "Chase the restock" becomes a task proposal that needs approval.
6. **Trace & eval page:** paste any `trace_id` to see `GET /trace/{trace_id}`. The eval report shows a hallucinated-number rate of **0**.

Planted stories in the synthetic data (5 markets × 6 categories × 8 weeks × 2 channels):
- **DE Dresses −18.0% WoW:** conversion fell and stock cover collapsed.
- **FR Denim −15.0% WoW:** a competitor ran a 30% promotion and our price index rose to 118.
- **UK Knitwear +38.6% WoW:** a cold week plus a full-price campaign; margin up.

## Tests and eval
```bash
py -m pytest                 # 21 tests, offline
py eval/build_golden.py      # rebuilds eval/golden.json from raw seed rows (independent of the metric code)
py eval/run_eval.py          # offline; writes eval/report.json
py eval/run_eval.py --live   # same golden set against Azure
```
The eval reports:
- route accuracy
- numeric exactness
- hallucinated-number rate (target 0)
- citation accuracy
- driver accuracy
- retrieval hit@4 and MRR
- correct "I don't know" rate
- average and maximum latency

The golden set has 19 questions:
- the 3 planted stories
- 3 questions the data can't answer
- 2 questions outside the user's permissions
- 2 out-of-scope questions
- 9 lookups, comparisons and briefs

There is also a separate RAG golden set of 10 queries.

## API
| Method | Path | Who |
|---|---|---|
| POST | `/auth/token` `{user_id}` | demo login (Entra ID in production) |
| POST | `/chat` `{question, thread_id?}` | manager, head of trading, analyst |
| POST | `/briefs/run` | head of trading, analyst (Power Automate) |
| GET | `/briefs/{manager_id}` | Adaptive Card JSON; managers can read only their own |
| POST | `/briefs/{brief_id}/review` `{release}` | analyst |
| GET / POST | `/approvals`, `/approvals/{id}` `{approved}` | head of trading (briefs); head of trading or analyst (meeting answers, tasks) |
| POST / GET | `/meeting/{id}/utterance`, `/meeting/{id}` | head of trading, analyst |
| GET | `/trace/{trace_id}`, `/audit`, `/tasks`, `/eval/report`, `/health` | per role |

Interactive docs are at `{API}/docs`.

## Docker
```bash
docker compose up --build    # api :8000, ui :8501; volumes for SQLite and Chroma; env_file: .env
```
The first build downloads the Python base image and installs the packages, which takes a few minutes. Set `API_PORT` and `UI_PORT` if those ports are taken.

## Going live
1. Fill the Azure variables in `.env` (names are in `.env.example`) and set `APP_MODE=live`.
2. Run `py scripts/check_env.py`. It test-calls Azure chat, embeddings and search.
3. Run `py eval/run_eval.py --live` and confirm the hallucinated-number rate is still 0.

## Layout
```
app/
  config.py      settings (absolute .env path; real env vars override; live fails naming missing vars)
  models.py      pydantic handoffs
  graph.py       LangGraph: chat, brief batch, task graphs, SQLite checkpointer, interrupt()
  agents/        router, metrics_agent, drivers, knowledge, writer, verifier, meeting
  data/          seed (synthetic + planted stories), sources (DataSource mocks), metrics (tools + RBAC)
  rag/           chunker, embedder (hash | Azure), store (Chroma | Azure AI Search), docs/*.md
  storage/       Repository interface + SQLite implementation
  briefs.py  cards.py  services.py  security.py  tracing.py  api.py
ui/streamlit_app.py
scripts/         run.py, check_env.py, simulate_meeting.py
eval/            golden.json, rag_golden.json, build_golden.py, run_eval.py
tests/           pytest suite
powerautomate/README.md
```
