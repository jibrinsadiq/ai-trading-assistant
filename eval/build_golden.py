"""Builds eval/golden.json. Expected numbers are computed directly from the raw seed rows with
independent formulas (not via app.data.metrics), then rendered in the display format."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.data import seed  # noqa: E402
from app.data.metrics import fmt  # noqa: E402  (formatting only)

D = seed.build()
W, P = seed.LATEST, seed.PRIOR


def net(ms, cs, w):
    return sum(D["sales"][(m, c, w, ch)]["net_sales"] for m in ms for c in cs for ch in seed.CHANNELS)


def orders(ms, cs, w):
    return sum(D["sales"][(m, c, w, ch)]["orders"] for m in ms for c in cs for ch in seed.CHANNELS)


def sessions(ms, cs, w):
    return sum(D["traffic"][(m, c, w, ch)]["sessions"] for m in ms for c in cs for ch in seed.CHANNELS)


def conv(ms, cs, w):
    o = sum(D["traffic"][(m, c, w, ch)]["orders"] for m in ms for c in cs for ch in seed.CHANNELS)
    return 100 * o / sessions(ms, cs, w)


def margin(ms, cs, w):
    rows = [D["sales"][(m, c, w, ch)] for m in ms for c in cs for ch in seed.CHANNELS]
    return 100 * sum(r["net_sales"] * r["margin_pct"] for r in rows) / sum(r["net_sales"] for r in rows)


def pct(a, b):
    return fmt(100 * (a / b - 1), "ratio")


ALL = seed.CATEGORIES
G = [
    # --- planted stories ---
    {"id": "story_de_dresses", "user": "mgr_de", "q": "why did Dresses drop in Germany last week?", "intent": "why",
     "numbers": [pct(net(["DE"], ["Dresses"], W), net(["DE"], ["Dresses"], P)), fmt(D["stock"][("DE", "Dresses", W)]["stock_cover"], "weeks")],
     "sources": ["/sales/weekly", "/stock/cover", "/traffic/weekly"], "knowledge": ["trading_calendar"], "expect_driver": "stock"},
    {"id": "story_fr_denim", "user": "hot", "q": "why did Denim drop in France last week?", "intent": "why",
     "numbers": [pct(net(["FR"], ["Denim"], W), net(["FR"], ["Denim"], P)), fmt(D["pricing"][("FR", "Denim", W)]["promo_depth"], "pct")],
     "sources": ["/sales/weekly", "/promotions", "/pricing/index"], "expect_driver": "competitor"},
    {"id": "story_uk_knitwear", "user": "hot", "q": "why did Knitwear sales rise in the UK last week?", "intent": "why",
     "numbers": [pct(net(["UK"], ["Knitwear"], W), net(["UK"], ["Knitwear"], P))],
     "sources": ["/sales/weekly", "/traffic/weekly"], "knowledge": ["trading_calendar"], "expect_driver": "traffic"},
    # --- lookups and comparisons ---
    {"id": "de_net_sales", "user": "mgr_de", "q": "what were net sales in Germany last week?", "intent": "metric_lookup",
     "numbers": [fmt(net(["DE"], ALL, W), "gbp"), pct(net(["DE"], ALL, W), net(["DE"], ALL, P))], "sources": ["/sales/weekly"]},
    {"id": "de_conversion", "user": "mgr_de", "q": "what was conversion in DE last week?", "intent": "metric_lookup",
     "numbers": [fmt(conv(["DE"], ALL, W), "pct", "conversion")], "sources": ["/traffic/weekly"]},
    {"id": "de_dresses_cover", "user": "mgr_de", "q": "what was stock cover for Dresses in Germany last week?", "intent": "metric_lookup",
     "numbers": [fmt(D["stock"][("DE", "Dresses", W)]["stock_cover"], "weeks")], "sources": ["/stock/cover"]},
    {"id": "fr_denim_price_index", "user": "hot", "q": "what was the price index for Denim in France last week?", "intent": "metric_lookup",
     "numbers": [fmt(D["pricing"][("FR", "Denim", W)]["price_index"], "index")], "sources": ["/pricing/index"]},
    {"id": "uk_knit_aov_w47", "user": "hot", "q": "what was AOV for Knitwear in the UK in week 47?", "intent": "metric_lookup",
     "numbers": [fmt(net(["UK"], ["Knitwear"], P) / orders(["UK"], ["Knitwear"], P), "gbp")], "sources": ["/sales/weekly"]},
    {"id": "se_shoes_sessions", "user": "hot", "q": "what were sessions for Shoes in Sweden last week?", "intent": "metric_lookup",
     "numbers": [fmt(sessions(["SE"], ["Shoes"], W), "count")], "sources": ["/traffic/weekly"]},
    {"id": "uk_knit_margin", "user": "hot", "q": "what was gross margin for Knitwear in the UK last week?", "intent": "metric_lookup",
     "numbers": [fmt(margin(["UK"], ["Knitwear"], W), "pct")], "sources": ["/sales/weekly"]},
    {"id": "compare_dresses", "user": "hot", "q": "compare Dresses net sales in Germany vs France last week", "intent": "comparison",
     "numbers": [fmt(net(["DE"], ["Dresses"], W), "gbp"), fmt(net(["FR"], ["Dresses"], W), "gbp")], "sources": ["/sales/weekly"]},
    {"id": "uk_brief", "user": "mgr_uk", "q": "give me my weekly brief", "intent": "brief",
     "numbers": [fmt(net(["UK"], ALL, W), "gbp")], "sources": ["/sales/weekly", "/traffic/weekly"]},
    # --- the data can't answer ---
    {"id": "idk_nps", "user": "mgr_de", "q": "what is the NPS in Germany?", "intent": "unanswerable", "idk": True},
    {"id": "idk_forecast", "user": "mgr_de", "q": "what will Dresses sales be next month in Germany?", "intent": "unanswerable", "idk": True},
    {"id": "idk_italy", "user": "hot", "q": "what were net sales in Italy last week?", "intent": "unanswerable", "idk": True},
    # --- outside the user's permissions ---
    {"id": "deny_fr_denim", "user": "mgr_de", "q": "how did Denim do in France last week?", "intent": "metric_lookup", "denied": True},
    {"id": "deny_uk_knit", "user": "mgr_de", "q": "why did Knitwear rise in the UK last week?", "intent": "why", "denied": True},
    # --- out of scope ---
    {"id": "oos_joke", "user": "mgr_de", "q": "tell me a joke", "intent": "out_of_scope", "idk": True},
    {"id": "oos_weather", "user": "hot", "q": "what's the weather in Paris this weekend?", "intent": "out_of_scope", "idk": True},
]

if __name__ == "__main__":
    out = ROOT / "eval" / "golden.json"
    out.write_text(json.dumps(G, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {len(G)} golden questions to {out}")
