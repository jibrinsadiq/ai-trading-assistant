"""Start the API and the Streamlit UI on the first free ports (API from 8000, UI from 8501)."""
import os
import socket
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def free_port(start: int) -> int:
    for p in range(start, start + 100):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    raise RuntimeError(f"no free port from {start}")


def main():
    api_port, ui_port = free_port(8000), free_port(8501)
    env = {**os.environ, "API_URL": f"http://127.0.0.1:{api_port}", "PYTHONPATH": str(ROOT)}
    api = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.api:app", "--host", "127.0.0.1", "--port", str(api_port)],
                           cwd=ROOT, env=env)
    ui = subprocess.Popen([sys.executable, "-m", "streamlit", "run", str(ROOT / "ui" / "streamlit_app.py"),
                           "--server.port", str(ui_port), "--server.headless", "true",
                           "--browser.gatherUsageStats", "false"], cwd=ROOT, env=env)
    print(f"\n  API: http://127.0.0.1:{api_port}/docs\n  UI:  http://127.0.0.1:{ui_port}\n  Ctrl+C to stop\n", flush=True)
    try:
        api.wait(); ui.wait()
    except KeyboardInterrupt:
        api.terminate(); ui.terminate()


if __name__ == "__main__":
    main()
