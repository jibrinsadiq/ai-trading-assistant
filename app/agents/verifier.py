"""Code-based verifier. Fills {{m#}} placeholders from tool results, then checks EVERY number in the final
text against tool results. Unmatched numbers are replaced with "I can't confirm that figure".
Every number must carry a metric citation; every citation must resolve to a source."""
import re

from app.models import Citation, KnowledgeBundle, MetricResult, VerifiedAnswer

CANT = "I can't confirm that figure"
NUM = r"[-+]?£?\d[\d,]*(?:\.\d+)?(?:m\b|k\b|%|pp\b| wks\b)?"
TOKEN = re.compile(r"(?P<cite>\[[SK]\d+\])|(?P<week>\b\d{4}-W\d{2}\b|\bW\d{2}\b)|(?P<num>" + NUM + ")")


def norm(tok: str) -> str:
    return tok.replace(",", "").lstrip("+").strip()


def fill(template: str, results: list[MetricResult]) -> tuple[str, dict[str, str]]:
    """Replace {{m#}} with the tool's display value + [S#] citation. Returns text and {metric_id: S-ref}."""
    by_id = {r.id: r for r in results}
    refs: dict[str, str] = {}

    def sub(m):
        mid = m.group(1)
        if mid not in by_id:
            return CANT
        refs.setdefault(mid, f"S{len(refs) + 1}")
        return f"{by_id[mid].display} [{refs[mid]}]"

    return re.sub(r"\{\{\s*(m\d+)\s*\}\}", sub, template), refs


def verify(template: str, results: list[MetricResult], knowledge: KnowledgeBundle | None = None) -> VerifiedAnswer:
    text, refs = fill(template, results)
    allowed = {norm(t) for r in results for t in re.findall(NUM, r.display)}
    unmatched, uncited, checked = [], [], 0

    def check(m):
        nonlocal checked
        if not m.group("num"):
            return m.group(0)
        checked += 1
        tok = m.group("num")
        if norm(tok) not in allowed:
            unmatched.append(tok)
            return CANT
        tail = text[m.end(): m.end() + 10]
        if not re.match(r"\s?\[S\d+\]", tail):
            uncited.append(tok)
        return tok

    text = TOKEN.sub(check, text)
    by_id = {r.id: r for r in results}
    cits = [Citation(ref=ref, kind="metric", source={"metric_id": mid, "label": by_id[mid].label,
                                                    **by_id[mid].source.model_dump()}) for mid, ref in refs.items()]
    snippets = knowledge.snippets if knowledge else []
    for kref in sorted(set(re.findall(r"\[K(\d+)\]", text))):
        i = int(kref) - 1
        if 0 <= i < len(snippets):
            s = snippets[i]
            cits.append(Citation(ref=f"K{kref}", kind="knowledge", source={
                "system": "knowledge", "doc_id": s.doc_id, "title": s.title, "section": s.section,
                "version": s.version, "chunk_id": s.chunk_id, "link": f"kb://{s.doc_id}#{s.section}"}))
        else:
            uncited.append(f"[K{kref}]")
    verdict = "pass" if not unmatched and not uncited else "fail"
    return VerifiedAnswer(text=text, verdict=verdict, unmatched=unmatched, uncited=uncited,
                          citations=cits, numbers_checked=checked)
