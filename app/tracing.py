"""One JSON event per agent step: trace_id, agent, input summary, tool calls, output summary,
verifier verdict, duration, tokens. Stored via the repository and logged to stdout."""
import json
import logging
import time
import uuid
from contextlib import contextmanager

from app.models import now_iso

log = logging.getLogger("trace")
if not log.handlers:
    h = logging.StreamHandler()
    h.setFormatter(logging.Formatter("%(message)s"))
    log.addHandler(h)
    log.setLevel(logging.INFO)


def new_trace_id() -> str:
    return uuid.uuid4().hex[:16]


def _short(x, n=300) -> str:
    s = x if isinstance(x, str) else json.dumps(x, default=str)
    return s if len(s) <= n else s[: n - 3] + "..."


@contextmanager
def step(trace_id: str, agent: str, input_summary):
    from app.storage.sqlite_repo import get_repo
    ev = {"trace_id": trace_id, "agent": agent, "ts": now_iso(), "input_summary": _short(input_summary),
          "tool_calls": [], "output_summary": "", "verdict": None, "tokens": 0, "duration_ms": 0}
    t0 = time.perf_counter()
    try:
        yield ev
    except Exception as e:
        ev["output_summary"] = f"ERROR {type(e).__name__}: {e}"
        raise
    finally:
        ev["duration_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        ev["output_summary"] = _short(ev["output_summary"])
        get_repo().add_trace_event(ev)
        log.info(json.dumps(ev, default=str))
