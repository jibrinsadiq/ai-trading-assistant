from app.agents import drivers
from app.agents.meeting import classify
from app.agents.router import route
from app.data.metrics import MetricTools
from app.data.seed import LATEST, PRIOR
from app.meeting_script import TRANSCRIPT
from app.models import ChatRequest, RouteDecision
from app.services import ask


def test_drivers_agent_finds_de_stock_cause(users):
    rd = RouteDecision(intent="why", markets=["DE"], categories=["Dresses"], week=LATEST, prior_week=PRIOR)
    f = drivers.run(rd, MetricTools(users["mgr_de"]))
    assert f.rounds <= drivers.MAX_ROUNDS
    assert f.causes[0].driver == "stock"
    r = ask(users["mgr_de"], "why did Dresses drop in Germany last week?")
    assert "Stock cover collapsed" in r["answer"] and "-18.0%" in r["answer"] and r["verdict"] == "pass"
    assert any(c["source"].get("endpoint") == "/stock/cover" for c in r["citations"])


def test_drivers_agent_finds_fr_competitor_cause(users):
    rd = RouteDecision(intent="why", markets=["FR"], categories=["Denim"], week=LATEST, prior_week=PRIOR)
    assert drivers.run(rd, MetricTools(users["hot"])).causes[0].driver == "competitor"


def test_meeting_listener_ignores_small_talk():
    kinds = [classify(t)["kind"] for _, t in TRANSCRIPT]
    small_talk = [0, 1, 2, 8]
    assert all(kinds[i] == "ignore" for i in small_talk)
    assert kinds.count("question") == 4 and kinds.count("action") == 1
    for t in ["How was your weekend?", "Anyone want a coffee?", "Sorry, I was on mute", "Did you watch the football?"]:
        assert classify(t)["kind"] == "ignore"


def test_router_rules(users):
    def r(q, u="hot"):
        return route(ChatRequest(question=q, user=users[u], trace_id="t", thread_id="t"))[0]
    assert r("why did Dresses drop in Germany last week?").intent == "why"
    assert r("compare Dresses in Germany vs France").intent == "comparison"
    assert r("what is the NPS in Germany?").intent == "unanswerable"
    assert r("tell me a joke").intent == "out_of_scope"
    assert r("what was AOV for Knitwear in the UK in week 47?").week == "2026-W47"
