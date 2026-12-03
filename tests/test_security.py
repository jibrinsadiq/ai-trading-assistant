import pytest
from fastapi.testclient import TestClient

from app.data.metrics import AccessDenied, MetricTools
from app.data.seed import LATEST
from app.services import ask


def test_manager_cannot_see_other_markets(users, repo):
    t = MetricTools(users["mgr_de"])
    t.lookup("net_sales", ["DE"], ["Dresses"], LATEST)  # own market ok
    with pytest.raises(AccessDenied):
        t.lookup("net_sales", ["FR"], ["Denim"], LATEST)
    r = ask(users["mgr_de"], "how did Denim do in France last week?")
    assert r["denied"] and "don't have access" in r["answer"]
    assert not any(ch.isdigit() for ch in r["answer"])
    assert any(a["action"] == "access_denied" and a["actor"] == "mgr_de" for a in repo.list_audit())


def test_default_scope_is_own_markets_only(users):
    t = MetricTools(users["mgr_de"])
    r = t.lookup("net_sales", None, None, LATEST)
    assert r.source.params["markets"] == "DE"


def test_auditor_and_unknown_roles_denied_by_default(users):
    with pytest.raises(AccessDenied):
        MetricTools(users["auditor1"]).lookup("net_sales", ["UK"], None, LATEST)


def test_api_rbac():
    from app.api import app
    with TestClient(app) as c:
        tok = lambda u: {"Authorization": "Bearer " + c.post("/auth/token", json={"user_id": u}).json()["access_token"]}
        assert c.get("/briefs/mgr_fr", headers=tok("mgr_de")).status_code == 403
        assert c.post("/chat", json={"question": "sales in DE"}, headers=tok("auditor1")).status_code == 403
        assert c.post("/briefs/run", headers=tok("mgr_de")).status_code == 403
        assert c.get("/audit", headers=tok("auditor1")).status_code == 200
        assert c.get("/me", headers={"Authorization": "Bearer forged.token.value"}).status_code == 401
