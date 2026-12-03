"""Section-aware chunking: one chunk per markdown section; sections longer than CHUNK_SIZE are split
into CHUNK_SIZE-character windows with 10% overlap on word boundaries. Every chunk carries metadata + version."""
import hashlib
import re
from pathlib import Path

DOCS_DIR = Path(__file__).resolve().parent / "docs"
CHUNK_SIZE = 500
OVERLAP = 50  # 10%


def _front_matter(text: str) -> tuple[dict, str]:
    meta = {}
    if text.startswith("---"):
        _, fm, body = text.split("---", 2)
        for line in fm.strip().splitlines():
            k, _, v = line.partition(":")
            meta[k.strip()] = v.strip()
        return meta, body
    return meta, text


def _windows(text: str) -> list[str]:
    if len(text) <= CHUNK_SIZE:
        return [text]
    out, start = [], 0
    while start < len(text):
        end = min(start + CHUNK_SIZE, len(text))
        if end < len(text):
            sp = text.rfind(" ", start, end)
            end = sp if sp > start else end
        out.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - OVERLAP, start + 1)
    return out


def chunk_document(path: Path) -> list[dict]:
    meta, body = _front_matter(path.read_text(encoding="utf-8"))
    doc_id = path.stem
    chunks = []
    for sec in re.split(r"(?m)^## ", body):
        sec = sec.strip()
        if not sec:
            continue
        heading, _, content = sec.partition("\n")
        for i, piece in enumerate(_windows(" ".join(content.split()))):
            chunks.append({
                "id": f"{doc_id}#{heading.strip().lower().replace(' ', '-')}#{i}",
                "text": piece,
                "meta": {"doc_id": doc_id, "title": meta.get("title", doc_id), "section": heading.strip(),
                         "version": meta.get("version", "1"), "updated": meta.get("updated", ""), "chunk_index": i},
            })
    return chunks


def load_corpus() -> list[dict]:
    out = []
    for p in sorted(DOCS_DIR.glob("*.md")):
        out.extend(chunk_document(p))
    return out


def corpus_hash(chunks: list[dict]) -> str:
    h = hashlib.sha256()
    for c in chunks:
        h.update((c["id"] + c["text"] + c["meta"]["version"]).encode())
    return h.hexdigest()[:12]
