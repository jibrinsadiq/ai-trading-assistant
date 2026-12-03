"""Monday brief: deterministic layout + metric tools + drivers + knowledge + writer, then the verifier.
Briefs that fail verification are HELD for analyst review; the rest wait for head_of_trading batch approval."""
import re

from app.agents import drivers, knowledge, verifier, writer
from app.data import seed
from app.data.metrics import MetricTools
from app.models import ApprovalDecision, KnowledgeBundle, MetricBundle, RouteDecision, User
from app.storage.sqlite_repo import get_repo
from app.tracing import step

HEADLINE = [("net_sales", "Net sales"), ("conversion", "Conversion"), ("aov", "Average order value"), ("margin_pct", "Gross margin")]


def ph(mid):
    return "{{" + mid + "}}"


def _market_colour(kb: KnowledgeBundle, market: str) -> str:
    """Offline writer behaviour: quotes the competitor note for the market verbatim. Quoted notes can carry
    figures that no tool produced; the verifier is what stops them reaching a manager."""
    name = seed.MARKET_NAMES[market].lower()
    for i, s in enumerate(kb.snippets, 1):
        if s.doc_id == "competitor_notes" and s.section.lower().startswith(name):
            first = re.split(r"(?<=[.!?])\s+", s.text)[0]
            return f'Market colour: "{first}" [K{i}]'
    return ""


def build_brief(user: User, batch_id: str, trace_id: str) -> dict:
    w, p = seed.LATEST, seed.PRIOR
    with step(trace_id, "brief_builder", {"manager": user.user_id, "week": w}) as ev:
        tools = MetricTools(user)
        head = []
        for metric, label in HEADLINE:
            cur, _, chg = tools.wow(metric, None, None, w, p)
            head.append(f"- {label}: {ph(cur.id)} ({ph(chg.id)} WoW)")
        movers = tools.movers(None, None, w, p, n=3)
        mover_lines, top = [], None
        for m, c, _ in movers:
            cur, _, chg = tools.wow("net_sales", [m], [c], w, p)
            mover_lines.append(f"- {seed.MARKET_NAMES[m]} {c}: {ph(cur.id)} ({ph(chg.id)} WoW)")
            top = top or (m, c, chg)
        m, c, chg = top
        rd = RouteDecision(intent="why", markets=[m], categories=[c], week=w, prior_week=p)
        df = drivers.run(rd, tools)
        kb = KnowledgeBundle(snippets=[])
        for mk in user.markets or seed.MARKETS[:1]:
            kb.snippets += knowledge.run(f"{seed.MARKET_NAMES[mk]} competitor notes {c} trading calendar events", k=4).snippets
        net_chg = tools.results[2]
        commentary = writer.run(
            f"Write Monday brief commentary for {user.name}", rd,
            MetricBundle(results=tools.results), df, kb)[0].template if writer.get_llm() else None
        if not commentary:
            commentary = f"Net sales moved {ph(net_chg.id)} week on week. The biggest mover was {seed.MARKET_NAMES[m]} {c} ({ph(chg.id)})"
            commentary += f": {df.causes[0].summary_template[0].lower()}{df.causes[0].summary_template[1:]}." if df.causes else "."
            if len(df.causes) > 1:
                commentary += " Also: " + "; ".join(x.summary_template for x in df.causes[1:3]) + "."
            ctx = writer.context_sentence(kb, [m], "trading_calendar")
            if ctx:
                commentary += f" Context: {ctx}"
            colour = _market_colour(kb, (user.markets or [m])[0])
            if colour:
                commentary += f" {colour}"
        template = "## Headline\n" + "\n".join(head) + "\n## Top movers\n" + "\n".join(mover_lines) + "\n## Commentary\n" + commentary
        va = verifier.verify(template, tools.results, kb)
        sections = dict(re.findall(r"## ([^\n]+)\n(.*?)(?=\n## |\Z)", va.text, flags=re.S))
        status = "pending_approval" if va.verdict == "pass" else "held"
        brief = {"brief_id": f"{batch_id}-{user.user_id}", "batch_id": batch_id, "manager_id": user.user_id,
                 "manager_name": user.name, "markets": user.markets, "week": w, "status": status,
                 "verdict": va.verdict, "unmatched": va.unmatched, "uncited": va.uncited,
                 "headline": sections.get("Headline", ""), "movers": sections.get("Top movers", ""),
                 "commentary": sections.get("Commentary", ""), "text": va.text,
                 "citations": [x.model_dump() for x in va.citations], "trace_id": trace_id}
        get_repo().save_brief(brief)
        ev.update(tool_calls=[{"metric": r.metric, "params": r.source.params} for r in tools.results][:40],
                  output_summary={"brief_id": brief["brief_id"], "status": status, "unmatched": va.unmatched},
                  verdict=va.verdict)
    return brief


def build_all(batch_id: str, trace_id: str) -> list[str]:
    ids = [build_brief(u, batch_id, trace_id)["brief_id"] for u in get_repo().list_users("trading_manager")]
    get_repo().audit("system", "briefs_built", {"batch_id": batch_id, "count": len(ids)})
    return ids


def dispatch(batch_id: str, d: ApprovalDecision, trace_id: str) -> dict:
    repo = get_repo()
    with step(trace_id, "dispatch", {"batch_id": batch_id, "approved": d.approved, "by": d.by}) as ev:
        if d.role != "head_of_trading":
            raise PermissionError("only head_of_trading can approve a brief batch")
        sent, held, rejected = [], [], []
        for b in repo.list_briefs(batch_id=batch_id):
            if b["status"] == "pending_approval":
                repo.set_brief_status(b["brief_id"], "sent" if d.approved else "rejected", d.by)
                (sent if d.approved else rejected).append(b["brief_id"])
            elif b["status"] == "held":
                held.append(b["brief_id"])  # stays held until an analyst reviews it
        repo.audit(d.by, "brief_batch_" + ("approved" if d.approved else "rejected"),
                   {"batch_id": batch_id, "sent": sent, "rejected": rejected, "held_for_analyst": held})
        ev.update(output_summary={"sent": sent, "held": held, "rejected": rejected})
    return {"sent": sent, "held": held, "rejected": rejected}


def review_held(brief_id: str, actor: User, release: bool) -> dict:
    """Only an analyst can release or reject a held brief. Release still needs the batch approved."""
    repo = get_repo()
    b = repo.get_brief(brief_id)
    if not b:
        raise KeyError(brief_id)
    if actor.role != "analyst":
        raise PermissionError("only an analyst can review a held brief")
    if b["status"] != "held":
        raise ValueError(f"brief is {b['status']}, not held")
    batch_ok = any(a["ref"] == b["batch_id"] and a["status"] == "approved" for a in repo.list_approvals(status=None))
    new = ("sent" if batch_ok else "pending_approval") if release else "rejected"
    repo.set_brief_status(brief_id, new, actor.user_id)
    repo.audit(actor.user_id, "held_brief_" + ("released" if release else "rejected"), {"brief_id": brief_id, "status": new})
    return {"brief_id": brief_id, "status": new}


def send_brief(brief_id: str, actor: User) -> None:
    """Guard used by every send path: held briefs never go out without an analyst."""
    b = get_repo().get_brief(brief_id)
    if b["status"] == "held":
        raise PermissionError("held brief cannot be sent without analyst review")
    if b["status"] != "pending_approval" or actor.role != "head_of_trading":
        raise PermissionError("only head_of_trading can send an approved brief")
    get_repo().set_brief_status(brief_id, "sent", actor.user_id)
