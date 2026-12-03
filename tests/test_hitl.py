import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from app import services
from app.briefs import review_held, send_brief

ROOT = Path(__file__).resolve().parent.parent


def test_only_head_of_trading_approves_and_approval_resumes_graph(users, repo):
    run = services.run_briefs(users["hot"])
    for who in ("mgr_de", "analyst1", "auditor1"):
        with pytest.raises(PermissionError):
            services.resolve(run["approval_id"], users[who], True)
    assert repo.get_approval(run["approval_id"])["status"] == "pending"
    out = services.resolve(run["approval_id"], users["hot"], True)
    assert out["result"]["sent"], "approval must resume the graph and dispatch"
    statuses = {b["manager_id"]: b["status"] for b in repo.list_briefs(batch_id=run["batch_id"])}
    assert statuses["mgr_de"] == "sent" and statuses["mgr_fr"] == "held"


def test_held_brief_cannot_be_sent_without_analyst(users, repo):
    run = services.run_briefs(users["hot"])
    held = run["held"][0]
    with pytest.raises(PermissionError):
        send_brief(held, users["hot"])
    with pytest.raises(PermissionError):
        review_held(held, users["hot"], release=True)
    services.resolve(run["approval_id"], users["hot"], True)
    assert repo.get_brief(held)["status"] == "held"  # batch approval does not release it
    assert review_held(held, users["analyst1"], release=True)["status"] == "sent"


def test_low_confidence_meeting_answer_waits_for_approval(users, repo):
    ev = services.meeting_utterance("m-test", "Priya", "And how are shoes looking?", users["hot"])
    assert ev["answer"]["status"] == "pending_approval"
    out = services.resolve(ev["answer"]["approval_id"], users["analyst1"], True)
    assert out["result"] == "posted"


def test_follow_up_task_needs_approval(users, repo):
    ev = services.meeting_utterance("m-test", "Sam", "Can someone chase the restock for German dresses?", users["hot"])
    before = len(repo.list_tasks())
    assert ev["kind"] == "action" and ev["approval_id"]
    with pytest.raises(PermissionError):
        services.resolve(ev["approval_id"], users["mgr_de"], True)
    assert len(repo.list_tasks()) == before
    services.resolve(ev["approval_id"], users["hot"], True)
    assert len(repo.list_tasks()) == before + 1


def test_paused_approval_survives_restart(tmp_path):
    env = {**os.environ, "APP_MODE": "offline", "DATA_DIR": str(tmp_path), "PYTHONPATH": str(ROOT)}
    start = ("from app import services; from app.storage.sqlite_repo import get_repo;"
             "print(services.run_briefs(get_repo().get_user('hot'))['approval_id'])")
    aid = subprocess.run([sys.executable, "-c", start], env=env, cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip().splitlines()[-1]
    resume = ("from app import services; from app.storage.sqlite_repo import get_repo;"
              f"print(len(services.resolve({aid}, get_repo().get_user('hot'), True)['result']['sent']))")
    sent = subprocess.run([sys.executable, "-c", resume], env=env, cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip().splitlines()[-1]
    assert int(sent) >= 1
