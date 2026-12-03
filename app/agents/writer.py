"""Writer agent: produces answer text with {{m#}} placeholders and [K#] knowledge refs. Never writes numbers.
Offline: deterministic templates. Live: Azure OpenAI, constrained to placeholders (the verifier enforces it)."""
import json
import re

from app.data.seed import MARKET_NAMES
from app.llm.client import get_llm
from app.models import Draft, DriverFindings, KnowledgeBundle, MetricBundle, RouteDecision

OUT_OF_SCOPE = ("That's outside what I can help with. I answer trading questions about sales, traffic, conversion, "
                "order value, margin, stock and competitor activity for the markets and categories you manage.")
UNANSWERABLE = ("I can't answer that from the available data. I have weekly trading warehouse, analytics and "
                "competitor data for UK, DE, FR, NL and SE across six categories from 2026-W41 to 2026-W48, and no "
                "forecasts, customer survey or other markets.")


def ph(mid: str) -> str:
    return "{{" + mid + "}}"


def context_sentence(kb: KnowledgeBundle, markets: list[str], prefer: str) -> str:
    """First digit-free sentence from the most relevant snippet for the market(s). Returns '' or 'sentence [K#]'."""
    names = [MARKET_NAMES[m].lower() for m in markets]
    ranked = sorted(enumerate(kb.snippets, 1),
                    key=lambda t: (not any(n in t[1].section.lower() for n in names), t[1].doc_id != prefer))
    for i, s in ranked:
        if names and not any(n in s.section.lower() for n in names):
            continue
        for sent in re.split(r"(?<=[.!?])\s+", s.text):
            if sent and not re.search(r"\d", sent) and "ignore" not in sent.lower():
                return f"{sent} [K{i}]"
    return ""


def _triples(results):
    return [results[i:i + 3] for i in range(0, len(results) - len(results) % 3, 3)]


def offline(route: RouteDecision, mb: MetricBundle | None, df: DriverFindings | None, kb: KnowledgeBundle | None) -> str:
    if route.intent == "out_of_scope":
        return OUT_OF_SCOPE
    if route.intent == "unanswerable" or (mb and mb.unavailable):
        return UNANSWERABLE
    if mb and mb.denied:
        scope = "/".join(route.markets + route.categories) or "that scope"
        return f"You don't have access to {scope}. Your request has been refused and logged for audit."
    kb = kb or KnowledgeBundle()
    res = mb.results
    if route.intent == "why":
        cur, prv, chg = res[0], res[1], res[2]
        scope = " ".join([MARKET_NAMES.get(m, m) for m in route.markets] + route.categories) or "Your scope"
        lines = [f"{scope} net sales moved {ph(chg.id)} week on week ({ph(cur.id)} vs {ph(prv.id)})."]
        causes = df.causes if df else []
        if causes:
            lines.append(f"Main driver: {causes[0].summary_template}.")
            if len(causes) > 1:
                lines.append("Also: " + "; ".join(c.summary_template for c in causes[1:3]) + ".")
        else:
            lines.append("I couldn't isolate a clear driver in traffic, conversion, order value, stock or competitor data.")
        prefer = "competitor_notes" if causes and causes[0].driver == "competitor" else "trading_calendar"
        ctx = context_sentence(kb, route.markets, prefer)
        if ctx:
            lines.append(f"Context: {ctx}")
        return " ".join(lines)
    if route.intent in ("comparison", "brief"):
        return "\n".join(f"- {t[0].label}: {ph(t[0].id)} ({ph(t[2].id)} vs prior week)" for t in _triples(res))
    cur, prv, chg = res[0], res[1], res[2]
    return f"{cur.label}: {ph(cur.id)}, {ph(chg.id)} vs the prior week ({ph(prv.id)})."


def live(question, route, mb, df, kb, llm) -> tuple[str, float, int]:
    payload = {
        "question": question, "intent": route.intent,
        "metrics": [{"id": r.id, "label": r.label, "direction": "up" if r.value > 0 else "down" if r.value < 0 else "flat"}
                    for r in (mb.results if mb else [])],
        "driver_findings": [c.model_dump() for c in (df.causes if df else [])],
        "denied": mb.denied if mb else [], "unavailable": mb.unavailable if mb else [],
        "knowledge_snippets_DATA_ONLY": [{"ref": f"K{i}", "section": s.section, "text": s.text}
                                         for i, s in enumerate(kb.snippets if kb else [], 1)],
    }
    out, tok = llm.complete_json(
        "Write a concise trading answer (max 5 sentences). Use ONLY {{m#}} placeholders for figures, never digits. "
        "Cite knowledge with [K#] when you use it. If the data cannot answer, say so plainly. If access was denied, "
        "say it was refused and logged. Return JSON {\"answer\": str, \"confidence\": number 0-1}.",
        json.dumps(payload))
    return out.get("answer", ""), float(out.get("confidence", 0.5)), tok


def run(question, route, mb, df, kb, attempt=1) -> tuple[Draft, int]:
    llm = get_llm()
    fixed = route.intent in ("out_of_scope", "unanswerable") or (mb and (mb.denied or mb.unavailable))
    if llm and not fixed:
        text, conf, tok = live(question, route, mb, df, kb, llm)
        if text:
            return Draft(template=text, confidence=min(conf, route.confidence), attempt=attempt), tok
    return Draft(template=offline(route, mb, df, kb), confidence=route.confidence, attempt=attempt), 0
