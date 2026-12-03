"""Drivers agent: explains why net sales moved. Max 3 tool rounds:
  1. traffic x conversion x order value decomposition
  2. stock cover and margin (availability, full-price vs markdown)
  3. competitor price index and promotions
Causes are ranked deterministically; text uses {{m#}} placeholders only."""
import math

from app.data.metrics import MetricTools
from app.models import Cause, DriverFindings, RouteDecision

MAX_ROUNDS = 3


def run(route: RouteDecision, tools: MetricTools, markets=None, categories=None) -> DriverFindings:
    ms = markets if markets is not None else (route.markets or None)
    cs = categories if categories is not None else (route.categories or None)
    w, p = route.week, route.prior_week
    f = DriverFindings(target=f"{'/'.join(ms or ['scope'])} {'/'.join(cs or ['all'])}")
    causes: list[Cause] = []

    # Round 1: decomposition. net sales = sessions x conversion x AOV
    f.rounds = 1
    s = tools.wow("sessions", ms, cs, w, p)
    c = tools.wow("conversion", ms, cs, w, p)
    a = tools.wow("aov", ms, cs, w, p)
    parts = {"traffic": math.log(s[0].value / s[1].value), "conversion": math.log(c[0].value / c[1].value),
             "order_value": math.log(a[0].value / a[1].value)}
    tmpl = {"traffic": f"traffic {{{{{s[2].id}}}}}", "conversion": f"conversion {{{{{c[2].id}}}}}",
            "order_value": f"average order value {{{{{a[2].id}}}}}"}
    ids = {"traffic": [s[2].id], "conversion": [c[2].id], "order_value": [a[2].id]}
    for k, v in sorted(parts.items(), key=lambda kv: -abs(kv[1])):
        if abs(v) >= 0.02:
            causes.append(Cause(driver=k, summary_template=f"{'Higher' if v > 0 else 'Lower'} {tmpl[k]}",
                                metric_ids=ids[k], weight=round(abs(v), 4)))

    # Round 2: availability and price position
    f.rounds = 2
    st = tools.wow("stock_cover", ms, cs, w, p)
    mg = tools.wow("margin_pct", ms, cs, w, p)
    if st[0].value < 2.0 and st[2].value < -40:
        causes.append(Cause(driver="stock", weight=0.9, metric_ids=[st[0].id, st[2].id, c[2].id],
                            summary_template=(f"Stock cover collapsed to {{{{{st[0].id}}}}} ({{{{{st[2].id}}}}} WoW), "
                                              f"breaking size curves, which drove conversion down {{{{{c[2].id}}}}}")))
    if mg[2].value >= 2.0:
        causes.append(Cause(driver="price_promo", weight=0.1, metric_ids=[mg[2].id],
                            summary_template=f"Full-price selling lifted gross margin {{{{{mg[2].id}}}}}"))

    # Round 3: competitor activity
    f.rounds = 3
    pi = tools.wow("price_index", ms, cs, w, p)
    pr = tools.lookup("promo_depth", ms, cs, w)
    if pr.value >= 20:
        causes.append(Cause(driver="competitor", weight=0.85, metric_ids=[pr.id, pi[0].id],
                            summary_template=(f"A competitor ran a {{{{{pr.id}}}}} promotion, pushing our price index "
                                              f"to {{{{{pi[0].id}}}}}, so we looked expensive")))
    assert f.rounds <= MAX_ROUNDS
    if any(x.driver == "stock" for x in causes):  # stock cause already explains the conversion move
        causes = [x for x in causes if x.driver != "conversion"]
    f.causes = sorted(causes, key=lambda x: -x.weight)
    return f
