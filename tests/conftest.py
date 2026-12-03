"""Tests always run offline in an isolated data dir. Real env vars override .env, so this is safe
even when .env says APP_MODE=live."""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["APP_MODE"] = "offline"
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="trading-test-")

import pytest  # noqa: E402

from app.storage.sqlite_repo import get_repo  # noqa: E402


@pytest.fixture
def repo():
    return get_repo()


@pytest.fixture
def users(repo):
    return {u.user_id: u for u in repo.list_users()}
