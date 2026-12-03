import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def test_settings_load_env_from_another_folder(tmp_path):
    """Run from a different cwd: settings must point at <root>/.env by absolute path, ignore a .env in cwd,
    and still load values from an env file; real env vars override the file."""
    (tmp_path / ".env").write_text("JWT_SECRET=from-wrong-folder\n")
    other = tmp_path / "proj"
    other.mkdir()
    (other / ".env").write_text("APP_MODE=offline # offline | live\nAZURE_SEARCH_INDEX=from-file\nJWT_SECRET=file-secret\n")
    code = (
        "from app.config import Settings, ENV_FILE, ROOT;"
        "import pathlib;"
        f"assert ENV_FILE.is_absolute() and ENV_FILE == ROOT / '.env' and ROOT == pathlib.Path(r'{ROOT}');"
        "assert Settings().JWT_SECRET != 'from-wrong-folder';"
        f"s = Settings(_env_file=r'{other / '.env'}');"
        "assert s.APP_MODE == 'offline' and s.AZURE_SEARCH_INDEX == 'from-file';"
        "assert s.JWT_SECRET == 'env-wins';"
        "print('ok')"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AZURE_", "APP_MODE"))}
    env.update(PYTHONPATH=str(ROOT), JWT_SECRET="env-wins")
    out = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "ok"


def test_live_mode_fails_naming_missing_vars(tmp_path):
    from app.config import Settings
    s = Settings(_env_file=None, APP_MODE="live", AZURE_OPENAI_ENDPOINT="https://x", AZURE_OPENAI_API_KEY="",
                 AZURE_OPENAI_API_VERSION="", AZURE_OPENAI_CHAT_DEPLOYMENT="", AZURE_OPENAI_EMBED_DEPLOYMENT="",
                 AZURE_SEARCH_ENDPOINT="", AZURE_SEARCH_API_KEY="", JWT_SECRET="")
    with pytest.raises(RuntimeError) as e:
        s.validate_for_startup()
    assert "AZURE_OPENAI_API_KEY" in str(e.value) and "JWT_SECRET" in str(e.value)
    assert "AZURE_OPENAI_ENDPOINT" not in str(e.value)


def test_offline_needs_nothing():
    from app.config import Settings
    s = Settings(_env_file=None, APP_MODE="offline")
    s.validate_for_startup()
    assert s.jwt_secret
