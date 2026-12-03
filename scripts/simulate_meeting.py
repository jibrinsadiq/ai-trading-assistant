"""Stream the scripted trade-meeting transcript to the backend, one utterance at a time.

Usage: py scripts/simulate_meeting.py [--api http://127.0.0.1:8000] [--user hot] [--meeting trade-meeting-1] [--delay 0.5]
"""
import argparse
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.meeting_script import TRANSCRIPT  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    ap.add_argument("--user", default="hot")
    ap.add_argument("--meeting", default="trade-meeting-1")
    ap.add_argument("--delay", type=float, default=0.5)
    a = ap.parse_args()
    tok = httpx.post(f"{a.api}/auth/token", json={"user_id": a.user}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    for speaker, text in TRANSCRIPT:
        ev = httpx.post(f"{a.api}/meeting/{a.meeting}/utterance", headers=h, json={"speaker": speaker, "text": text},
                        timeout=120).json()
        print(f"[{ev['kind']:8s}] {speaker}: {text}")
        if ev.get("answer"):
            ans = ev["answer"]
            print(f"   -> ({ans['status']}, trace {ans['trace_id']}) {ans['answer']}".encode("ascii", "replace").decode())
        if ev.get("approval_id"):
            print(f"   -> follow-up task proposed, approval #{ev['approval_id']} pending")
        time.sleep(a.delay)


if __name__ == "__main__":
    main()
