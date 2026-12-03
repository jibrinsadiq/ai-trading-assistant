"""Local demo frontend standing in for Teams/Outlook (production surface is Teams + Outlook)."""
import json
import os
import sys
from pathlib import Path

import httpx
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.meeting_script import TRANSCRIPT  # noqa: E402

API = os.environ.get("API_URL", "http://localhost:8000")
st.set_page_config(page_title="AI Trading Assistant", layout="wide")


def call(method, path, **kw):
    h = {"Authorization": f"Bearer {st.session_state['token']}"} if st.session_state.get("token") else {}
    r = httpx.request(method, API + path, headers=h, timeout=120, **kw)
    if r.status_code >= 400:
        st.error(f"{r.status_code}: {r.json().get('detail', r.text)}")
        return None
    return r.json()


def sources(citations):
    if citations:
        with st.expander(f"Sources ({len(citations)})"):
            for c in citations:
                s = c["source"]
                if c["kind"] == "metric":
                    st.markdown(f"**[{c['ref']}]** {s['label']} · `{s['system']}` `{s['endpoint']}` · [{s['link']}]({s['link']}) · {s['timestamp']}")
                else:
                    st.markdown(f"**[{c['ref']}]** {s['title']} › {s['section']} · v{s['version']} · `{s['chunk_id']}`")


# ---------------- sidebar login ----------------
with st.sidebar:
    st.title("AI Trading Assistant")
    try:
        health = httpx.get(API + "/health", timeout=5).json()
        st.caption(f"API {API} · mode **{health['mode']}**")
        users = httpx.get(API + "/users", timeout=5).json()
    except Exception as e:  # noqa: BLE001
        st.error(f"API not reachable at {API}: {e}")
        st.stop()
    labels = {f"{u['name']} ({u['role']})": u["user_id"] for u in users}
    pick = st.selectbox("Log in as", list(labels))
    if st.button("Log in", use_container_width=True) or "token" not in st.session_state:
        res = httpx.post(API + "/auth/token", json={"user_id": labels[pick]}).json()
        st.session_state.update(token=res["access_token"], user=res["user"], thread=None)
    u = st.session_state["user"]
    st.success(f"{u['name']} · {u['role']}" + (f" · {', '.join(u['markets'])}" if u["markets"] else ""))
    page = st.radio("Page", ["Chat", "Monday brief", "Approvals", "Meeting simulator", "Trace & eval", "Audit log"])
    st.caption("Production surface: Microsoft Teams (cards, bot, meetings) and Outlook.")

# ---------------- pages ----------------
if page == "Chat":
    st.header("Ask a trading question")
    st.caption("Every number comes from a metric tool and is cited. Try: *why did Dresses drop in Germany last week?*")
    st.session_state.setdefault("history", [])
    q = st.chat_input("Ask about sales, conversion, stock, competitors…")
    if q:
        res = call("POST", "/chat", json={"question": q, "thread_id": st.session_state.get("thread")})
        if res:
            st.session_state["thread"] = res["thread_id"]
            st.session_state["history"].append((q, res))
    for q, res in reversed(st.session_state["history"]):
        with st.chat_message("user"):
            st.write(q)
        with st.chat_message("assistant"):
            st.markdown(res["answer"].replace("$", "\\$"))
            st.caption(f"intent `{res['intent']}` · verifier **{res['verdict']}** · trace `{res['trace_id']}` · {res['latency_ms']} ms")
            sources(res["citations"])

elif page == "Monday brief":
    st.header("Monday trading brief")
    if u["role"] == "trading_manager":
        mid = u["user_id"]
    else:
        mgrs = [x["user_id"] for x in users if x["role"] == "trading_manager"]
        mid = st.selectbox("Manager", mgrs)
        if st.button("Run Monday briefs now (POST /briefs/run)"):
            res = call("POST", "/briefs/run")
            if res:
                st.success(f"Batch {res['batch_id']}: {len(res['ready'])} ready, {len(res['held'])} held. Awaiting head of trading approval.")
    res = call("GET", f"/briefs/{mid}")
    if res:
        b = res["brief"]
        colour = {"sent": "green", "pending_approval": "blue", "held": "red", "rejected": "red"}[b["status"]]
        st.markdown(f"**{b['manager_name']}** · week {b['week']} · status :{colour}[{b['status']}] · verifier **{b['verdict']}**")
        if b["unmatched"]:
            st.error(f"Verification failure: unconfirmed figures removed {b['unmatched']}. Held for analyst review.")
        c1, c2 = st.columns(2)
        c1.subheader("Headline"); c1.markdown(b["headline"].replace("$", "\\$"))
        c2.subheader("Top movers"); c2.markdown(b["movers"].replace("$", "\\$"))
        st.subheader("Commentary"); st.markdown(b["commentary"].replace("$", "\\$"))
        sources(b["citations"])
        with st.expander("Adaptive Card JSON (what Power Automate posts to Teams)"):
            st.json(res["card"])
        if u["role"] == "analyst" and b["status"] == "held":
            a, r = st.columns(2)
            if a.button("Release after review"):
                st.write(call("POST", f"/briefs/{b['brief_id']}/review", json={"release": True}))
            if r.button("Reject"):
                st.write(call("POST", f"/briefs/{b['brief_id']}/review", json={"release": False}))

elif page == "Approvals":
    st.header("Approvals (human in the loop)")
    items = call("GET", "/approvals") or []
    if not items:
        st.info("Nothing pending.")
    for a in items:
        with st.container(border=True):
            st.markdown(f"**#{a['id']} · {a['kind']}** · ref `{a['ref']}` · {a['created_at']}")
            st.json(a["payload"], expanded=False)
            c1, c2 = st.columns(2)
            if c1.button("Approve", key=f"a{a['id']}"):
                st.write(call("POST", f"/approvals/{a['id']}", json={"approved": True}))
            if c2.button("Reject", key=f"r{a['id']}"):
                st.write(call("POST", f"/approvals/{a['id']}", json={"approved": False}))
    st.subheader("Held briefs (analyst review)")
    for b in call("GET", "/briefs?status=held") or []:
        st.markdown(f"- `{b['brief_id']}` · {b['manager_name']} · removed figures {b['unmatched']}")
    st.subheader("Tasks")
    st.dataframe(call("GET", "/tasks") or [])

elif page == "Meeting simulator":
    st.header("Meeting agent")
    mid = st.text_input("Meeting id", "trade-meeting-1")
    if st.button("Stream scripted transcript"):
        for speaker, text in TRANSCRIPT:
            call("POST", f"/meeting/{mid}/utterance", json={"speaker": speaker, "text": text})
    for ev in call("GET", f"/meeting/{mid}") or []:
        icon = {"ignore": "💬", "question": "❓", "action": "📝"}[ev["kind"]]
        st.markdown(f"{icon} **{ev['speaker']}**: {ev['text']}  \n<small>{ev['kind']} · {ev['reason']}</small>", unsafe_allow_html=True)
        if ev.get("answer"):
            ans = ev["answer"]
            with st.container(border=True):
                st.markdown(ans["answer"].replace("$", "\\$"))
                st.caption(f"status **{ans['status']}** · confidence {ans['confidence']} · trace `{ans['trace_id']}`")
                sources(ans["citations"])
        if ev.get("approval_id"):
            st.caption(f"Follow-up task proposed · approval #{ev['approval_id']} pending")

elif page == "Trace & eval":
    st.header("Trace")
    tid = st.text_input("trace_id")
    if tid:
        res = call("GET", f"/trace/{tid}")
        if res:
            st.dataframe([{k: (json.dumps(v) if isinstance(v, (list, dict)) else v) for k, v in e.items()} for e in res["events"]])
    st.header("Eval report")
    rep = call("GET", "/eval/report")
    if rep:
        st.json(rep["summary"])

elif page == "Audit log":
    st.header("Audit log")
    st.dataframe([{**r, "detail": json.dumps(r["detail"])} for r in call("GET", "/audit") or []])
