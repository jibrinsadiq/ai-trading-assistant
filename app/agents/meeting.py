"""Meeting listener: reads transcript utterances, detects trading questions and follow-up actions,
ignores small talk. Rules first; LLM only for ambiguous utterances in live mode."""
import re

from app.agents.router import CATEGORY_RX, MARKET_RX, METRIC_RX
from app.llm.client import get_llm

QUESTION_RX = r"\?\s*$|^(why|what|how|which|where|when|did|do|does|is|are|can|could)\b"
ACTION_RX = r"\b(can (someone|you|we)|could (someone|you)|let's|please|action|chase|follow[- ]up|raise a task)\b.*\b(restock|replenish|chase|check|review|follow[- ]up|look into|raise)\b"
SMALL_TALK_RX = r"\b(weekend|coffee|lunch|holiday|football|kids|traffic on the way|how are you|morning all|can you hear me|on mute)\b"


def _trading_signal(t: str) -> bool:
    rx = list(MARKET_RX.values()) + list(CATEGORY_RX.values()) + [r for _, r in METRIC_RX]
    return any(re.search(r, t) for r in rx)


def classify(text: str) -> dict:
    """Returns {'kind': 'question'|'action'|'ignore', 'reason': str}."""
    t = text.lower().strip()
    if re.search(SMALL_TALK_RX, t) and not _trading_signal(t):
        return {"kind": "ignore", "reason": "small talk"}
    if re.search(ACTION_RX, t) and _trading_signal(t):
        return {"kind": "action", "reason": "follow-up action requested"}
    if re.search(QUESTION_RX, t) and _trading_signal(t):
        return {"kind": "question", "reason": "trading question"}
    llm = get_llm()
    if llm and re.search(QUESTION_RX, t):
        out, _ = llm.complete_json("Is this meeting utterance a retail trading question? Return JSON "
                                   "{\"trading_question\": bool}.", text)
        if out.get("trading_question"):
            return {"kind": "question", "reason": "llm: trading question"}
    return {"kind": "ignore", "reason": "no trading question"}
