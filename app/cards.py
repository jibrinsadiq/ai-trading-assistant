"""Adaptive Card JSON for a brief (posted to Teams by Power Automate)."""
import re


def _facts(block: str) -> list[dict]:
    facts = []
    for line in block.splitlines():
        line = line.lstrip("- ").strip()
        if ":" in line:
            k, v = line.split(":", 1)
            facts.append({"title": k.strip(), "value": v.strip()})
    return facts


def brief_card(b: dict) -> dict:
    status_colour = {"sent": "Good", "pending_approval": "Accent", "held": "Attention", "rejected": "Attention"}
    sources = [f"[{c['ref']}] {c['source'].get('label') or c['source'].get('title', '')} "
               f"({c['source']['system']}{' ' + c['source']['endpoint'] if c['source'].get('endpoint') else ''}"
               f"{' v' + c['source']['version'] if c['source'].get('version') else ''})" for c in b.get("citations", [])]
    body = [
        {"type": "TextBlock", "size": "Large", "weight": "Bolder", "text": f"Monday trading brief · {b['week']}"},
        {"type": "TextBlock", "isSubtle": True, "spacing": "None",
         "text": f"{b['manager_name']} · {', '.join(b.get('markets') or [])}"},
        {"type": "TextBlock", "color": status_colour.get(b["status"], "Default"), "weight": "Bolder",
         "text": f"Status: {b['status'].replace('_', ' ')} · verifier: {b['verdict']}"},
        {"type": "TextBlock", "weight": "Bolder", "text": "Headline", "spacing": "Medium"},
        {"type": "FactSet", "facts": _facts(b["headline"])},
        {"type": "TextBlock", "weight": "Bolder", "text": "Top movers", "spacing": "Medium"},
        {"type": "FactSet", "facts": _facts(b["movers"])},
        {"type": "TextBlock", "weight": "Bolder", "text": "Commentary", "spacing": "Medium"},
        {"type": "TextBlock", "wrap": True, "text": b["commentary"]},
        {"type": "TextBlock", "weight": "Bolder", "text": "Sources", "spacing": "Medium"},
        *[{"type": "TextBlock", "wrap": True, "isSubtle": True, "size": "Small", "spacing": "None", "text": s} for s in sources],
    ]
    if b.get("unmatched"):
        body.insert(3, {"type": "TextBlock", "color": "Attention", "wrap": True,
                        "text": f"Held: verifier removed unconfirmed figures {b['unmatched']}. Awaiting analyst review."})
    return {"$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "type": "AdaptiveCard", "version": "1.5",
            "body": body, "metadata": {"brief_id": b["brief_id"], "status": b["status"], "trace_id": b.get("trace_id")}}
