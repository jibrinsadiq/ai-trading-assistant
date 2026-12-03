"""Router: rules first; LLM only when the rules are unsure (live mode)."""
import re

from app.data import seed
from app.llm.client import get_llm
from app.models import ChatRequest, RouteDecision

MARKET_RX = {
    "DE": r"\b(germany|german|de)\b", "UK": r"\b(uk|united kingdom|britain|british|england)\b",
    "FR": r"\b(france|french|fr)\b", "NL": r"\b(netherlands|dutch|nl|holland)\b", "SE": r"\b(sweden|swedish|se)\b",
}
UNKNOWN_MARKET_RX = r"\b(italy|spain|usa|us market|america|poland|japan|china|australia|canada|ireland|denmark|norway)\b"
CATEGORY_RX = {
    "Dresses": r"\bdress(es)?\b", "Denim": r"\b(denim|jeans)\b", "Knitwear": r"\b(knitwear|knits?|jumpers?|sweaters?)\b",
    "Tops": r"\btops\b", "Shoes": r"\b(shoes|footwear|trainers)\b", "Accessories": r"\baccessor(y|ies)\b",
}
METRIC_RX = [
    ("stock_cover", r"\bstock( cover)?\b|\bcover\b|\binventory\b"),
    ("conversion", r"\bconversion\b|\bcvr\b|\bconvert"),
    ("aov", r"\baov\b|order value|basket"),
    ("margin_pct", r"\bmargin\b"),
    ("returns_rate", r"\breturns?( rate)?\b"),
    ("sessions", r"\bsessions\b|\btraffic\b|\bvisits\b"),
    ("price_index", r"price index|\bpricing\b|\bprices?\b"),
    ("promo_depth", r"\bpromo(tion)?s?\b|\bdiscount"),
    ("units", r"\bunits\b"),
    ("net_sales", r"\bsales\b|\brevenue\b|\bturnover\b|\btrad(e|ing|ed)\b|\bperform"),
]
UNAVAILABLE_RX = (r"\b(nps|net promoter|customer satisfaction|forecast|predict|next (week|month|year)|"
                  r"tomorrow|budget for next|headcount|share price|ebitda|profit after tax)\b")
WHY_RX = r"\bwhy\b|what('s| is) (going on|driving|behind|happening)|\bexplain\b|\bcause|\bdrove\b|\bdriv(er|ing)"
COMPARE_RX = r"\b(vs\.?|versus|compare[ds]?|comparison)\b"
BRIEF_RX = r"\bbrief\b|monday (summary|update)|weekly summary"
LOOKUP_RX = r"\bhow (did|was|were|is|are)\b|\bwhat (was|were|is|are)\b|\bshow\b|\bgive me\b|\btell me\b"


def parse(q: str) -> dict:
    ql = q.lower()
    markets = [m for m, rx in MARKET_RX.items() if re.search(rx, ql)]
    cats = [c for c, rx in CATEGORY_RX.items() if re.search(rx, ql)]
    metric = next((m for m, rx in METRIC_RX if re.search(rx, ql)), None)
    wk = re.search(r"\b(?:week|wk|w)\s?(\d{1,2})\b", ql)
    week = f"2026-W{int(wk.group(1)):02d}" if wk else seed.LATEST
    return {"markets": markets, "categories": cats, "metric": metric, "week": week,
            "unknown_market": bool(re.search(UNKNOWN_MARKET_RX, ql)), "unavailable": bool(re.search(UNAVAILABLE_RX, ql))}


def route(req: ChatRequest) -> tuple[RouteDecision, int]:
    q, ql = req.question, req.question.lower()
    p = parse(q)
    week = p["week"]
    prior = seed.WEEKS[seed.WEEKS.index(week) - 1] if week in seed.WEEKS and seed.WEEKS.index(week) > 0 else week
    has_signal = bool(p["markets"] or p["categories"] or p["metric"] or p["unknown_market"])
    conf, reason = 1.0, "rules"
    if p["unavailable"] or p["unknown_market"] or week not in seed.WEEKS or week == seed.WEEKS[0]:
        intent, reason = "unanswerable", "data cannot answer (metric, market or period not in the sources)"
    elif re.search(BRIEF_RX, ql):
        intent = "brief"
    elif not has_signal:
        intent, conf, reason = "out_of_scope", 0.6, "no trading entity or metric found"
    elif re.search(WHY_RX, ql):
        intent = "why"
    elif re.search(COMPARE_RX, ql) or len(p["markets"]) > 1 or len(p["categories"]) > 1:
        intent = "comparison"
    elif re.search(LOOKUP_RX, ql) or p["metric"] or p["categories"]:
        intent = "metric_lookup"
    else:
        intent, conf = "metric_lookup", 0.5
    # Scope ambiguity lowers confidence: the user named no market and could mean several.
    if intent in ("why", "metric_lookup", "comparison") and not p["markets"] and len(req.user.markets) != 1:
        conf = min(conf, 0.5)
        reason = "no market named; defaulting to the user's full scope"

    tokens = 0
    llm = get_llm()
    if llm and conf < 0.7:
        out, tokens = llm.complete_json(
            "Classify a retail trading question. Return JSON with keys intent (one of metric_lookup, comparison, why, "
            "brief, out_of_scope, unanswerable), markets (codes from UK, DE, FR, NL, SE), categories (from Dresses, "
            "Denim, Knitwear, Tops, Shoes, Accessories), metric (one of net_sales, units, aov, margin_pct, "
            "returns_rate, stock_cover, sessions, conversion, price_index, promo_depth or null), confidence (0-1).", q)
        if out.get("intent") in ("metric_lookup", "comparison", "why", "brief", "out_of_scope", "unanswerable"):
            intent = out["intent"]
            p["markets"] = [m for m in out.get("markets") or [] if m in seed.MARKETS] or p["markets"]
            p["categories"] = [c for c in out.get("categories") or [] if c in seed.CATEGORIES] or p["categories"]
            p["metric"] = out.get("metric") or p["metric"]
            conf = float(out.get("confidence", conf))
            reason = "llm fallback"

    return RouteDecision(intent=intent, markets=p["markets"], categories=p["categories"],
                         metric=p["metric"] or "net_sales", week=week, prior_week=prior, confidence=conf,
                         method="llm" if reason == "llm fallback" else "rules", reason=reason), tokens
