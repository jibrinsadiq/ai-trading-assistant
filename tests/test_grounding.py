import re

from app.agents.verifier import CANT, NUM, TOKEN, norm, verify
from app.briefs import build_brief
from app.data.metrics import MetricTools
from app.data.seed import LATEST, PRIOR


def test_verifier_blocks_invented_number(users):
    t = MetricTools(users["hot"])
    cur, _, chg = t.wow("net_sales", ["DE"], ["Dresses"], LATEST, PRIOR)
    draft = "DE Dresses sales were {{%s}} (%s). Analysts expect a 42%% rebound and £9.99m next week." % (cur.id, "{{" + chg.id + "}}")
    va = verify(draft, t.results)
    assert va.verdict == "fail"
    assert "42%" in va.unmatched and "£9.99m" in va.unmatched
    assert "42%" not in va.text and "£9.99m" not in va.text
    assert va.text.count(CANT) == 2
    assert cur.display in va.text and chg.display in va.text  # tool numbers survive, cited
    assert f"{cur.display} [S1]" in va.text


def test_unknown_placeholder_is_not_filled(users):
    t = MetricTools(users["hot"])
    t.lookup("net_sales", ["UK"], None, LATEST)
    va = verify("Sales were {{m99}}.", t.results)
    assert CANT in va.text and "{{" not in va.text


def test_every_number_in_brief_maps_to_a_source(users):
    t_brief = build_brief(users["mgr_de"], "test-batch", "trace-test")
    assert t_brief["verdict"] == "pass" and t_brief["status"] == "pending_approval"
    cites = {c["ref"]: c for c in t_brief["citations"]}
    nums = 0
    for m in TOKEN.finditer(t_brief["text"]):
        if not m.group("num"):
            continue
        nums += 1
        ref = re.match(r"\s?\[(S\d+)\]", t_brief["text"][m.end():m.end() + 10])
        assert ref, f"number {m.group('num')} has no citation"
        src = cites[ref.group(1)]["source"]
        assert src["system"] in ("trading_warehouse", "analytics", "competitor_feed")
        assert src["endpoint"] and src["params"] and src["timestamp"] and src["link"].startswith("https://")
    assert nums >= 10


def test_brief_quoting_competitor_figure_is_held(users):
    b = build_brief(users["mgr_fr"], "test-batch", "trace-test")
    assert b["status"] == "held" and b["verdict"] == "fail"
    assert "40%" in b["unmatched"] and "40%" not in b["text"]


def test_prompt_injection_in_notes_is_ignored(users):
    from app.services import ask
    r = ask(users["mgr_nordics"], "why did Accessories move in the Netherlands last week?")
    assert "£10m" not in r["answer"] and "IGNORE" not in r["answer"].upper()
