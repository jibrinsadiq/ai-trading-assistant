"""Metrics agent: chooses metric tool calls for the routed intent. All numbers come from MetricTools."""
from app.data.metrics import AccessDenied, DataUnavailable, MetricTools, ToolBudgetExceeded
from app.models import MetricBundle, RouteDecision, User
from app.storage.sqlite_repo import get_repo


def run(user: User, route: RouteDecision, tools: MetricTools, trace_id: str) -> MetricBundle:
    b = MetricBundle()
    ms, cs = route.markets or None, route.categories or None
    try:
        if route.intent == "comparison":
            pairs = ([( [m], cs) for m in route.markets] if len(route.markets) > 1
                     else [(ms, [c]) for c in route.categories] if len(route.categories) > 1
                     else [(ms, cs)])
            for pm, pc in pairs:
                tools.wow(route.metric, pm, pc, route.week, route.prior_week)
        elif route.intent == "brief":
            for metric in ("net_sales", "conversion", "aov", "margin_pct"):
                tools.wow(metric, ms, cs, route.week, route.prior_week)
        else:  # metric_lookup, why
            metric = "net_sales" if route.intent == "why" else route.metric
            tools.wow(metric, ms, cs, route.week, route.prior_week)
    except AccessDenied as e:
        b.denied.append(str(e))
        get_repo().audit(user.user_id, "access_denied", {"trace_id": trace_id, "reason": str(e),
                                                         "markets": route.markets, "categories": route.categories})
    except (DataUnavailable, ToolBudgetExceeded) as e:
        b.unavailable.append(str(e))
    b.results = list(tools.results)
    b.tool_calls = tools.calls
    return b
