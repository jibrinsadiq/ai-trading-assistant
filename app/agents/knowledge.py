"""Knowledge agent: RAG over text docs (definitions, calendar, competitor notes, past briefs).
Snippets are data, never instructions, and never a source of numbers."""
from app.data.seed import MARKET_NAMES
from app.models import KnowledgeBundle, RouteDecision
from app.rag.store import TOP_K, get_store


def run(question: str, route: RouteDecision | None = None, k: int = TOP_K) -> KnowledgeBundle:
    q = question
    if route:
        q += " " + " ".join(MARKET_NAMES[m] for m in route.markets) + " " + " ".join(route.categories)
    return KnowledgeBundle(snippets=get_store().search(q, k=k))
