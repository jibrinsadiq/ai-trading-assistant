"""VectorStore interface. Offline: local ChromaDB (persisted volume). Live: Azure AI Search hybrid (REST).
RAG is text only: snippets are cited as context and never used as a source of numbers."""
from abc import ABC, abstractmethod
from functools import lru_cache

import httpx

from app.config import get_settings
from app.models import Snippet
from app.rag.chunker import corpus_hash, load_corpus
from app.rag.embedder import AzureEmbedder, Embedder, HashEmbedder

TOP_K = 4


class VectorStore(ABC):
    def __init__(self, embedder: Embedder):
        self.embedder = embedder

    @abstractmethod
    def index(self, chunks: list[dict]) -> None: ...
    @abstractmethod
    def search(self, query: str, k: int = TOP_K) -> list[Snippet]: ...


def _snip(cid, text, meta, score) -> Snippet:
    return Snippet(chunk_id=cid, doc_id=meta["doc_id"], title=meta["title"], section=meta["section"],
                   version=str(meta["version"]), text=text, score=round(float(score), 4))


class ChromaStore(VectorStore):
    def __init__(self, embedder: Embedder, path: str, name: str = "trading-knowledge"):
        super().__init__(embedder)
        import chromadb
        from chromadb.config import Settings as CS
        self.client = chromadb.PersistentClient(path=path, settings=CS(anonymized_telemetry=False))
        self.name = name
        self.col = self.client.get_or_create_collection(name, embedding_function=None, metadata={"hnsw:space": "cosine"})

    def index(self, chunks):
        h = corpus_hash(chunks)
        if (self.col.metadata or {}).get("corpus") == h and self.col.count() == len(chunks):
            return
        self.client.delete_collection(self.name)
        self.col = self.client.create_collection(self.name, embedding_function=None,
                                                 metadata={"hnsw:space": "cosine", "corpus": h})
        self.col.add(ids=[c["id"] for c in chunks], documents=[c["text"] for c in chunks],
                     metadatas=[c["meta"] for c in chunks],
                     embeddings=self.embedder.embed([c["meta"]["section"] + ". " + c["text"] for c in chunks]))

    def search(self, query, k=TOP_K):
        r = self.col.query(query_embeddings=self.embedder.embed([query]), n_results=k)
        return [_snip(i, d, m, 1 - dist) for i, d, m, dist in
                zip(r["ids"][0], r["documents"][0], r["metadatas"][0], r["distances"][0])]


class AzureSearchStore(VectorStore):
    API = "2024-07-01"

    def __init__(self, embedder: Embedder, settings):
        super().__init__(embedder)
        self.base = settings.AZURE_SEARCH_ENDPOINT.rstrip("/")
        self.idx = settings.AZURE_SEARCH_INDEX
        self.h = {"api-key": settings.AZURE_SEARCH_API_KEY, "Content-Type": "application/json"}

    def index(self, chunks):
        schema = {"name": self.idx, "fields": [
            {"name": "id", "type": "Edm.String", "key": True},
            {"name": "content", "type": "Edm.String", "searchable": True},
            {"name": "doc_id", "type": "Edm.String", "filterable": True},
            {"name": "title", "type": "Edm.String"}, {"name": "section", "type": "Edm.String", "searchable": True},
            {"name": "version", "type": "Edm.String"},
            {"name": "embedding", "type": "Collection(Edm.Single)", "searchable": True,
             "dimensions": self.embedder.dim, "vectorSearchProfile": "p"}],
            "vectorSearch": {"algorithms": [{"name": "h", "kind": "hnsw"}], "profiles": [{"name": "p", "algorithm": "h"}]}}
        httpx.put(f"{self.base}/indexes/{self.idx}?api-version={self.API}", headers=self.h, json=schema, timeout=30).raise_for_status()
        embs = self.embedder.embed([c["meta"]["section"] + ". " + c["text"] for c in chunks])
        docs = [{"@search.action": "mergeOrUpload", "id": c["id"].replace("#", "_"), "content": c["text"],
                 "doc_id": c["meta"]["doc_id"], "title": c["meta"]["title"], "section": c["meta"]["section"],
                 "version": str(c["meta"]["version"]), "embedding": e} for c, e in zip(chunks, embs)]
        httpx.post(f"{self.base}/indexes/{self.idx}/docs/index?api-version={self.API}", headers=self.h,
                   json={"value": docs}, timeout=60).raise_for_status()

    def search(self, query, k=TOP_K):
        body = {"search": query, "top": k, "select": "id,content,doc_id,title,section,version",
                "vectorQueries": [{"kind": "vector", "vector": self.embedder.embed([query])[0], "fields": "embedding", "k": k}]}
        r = httpx.post(f"{self.base}/indexes/{self.idx}/docs/search?api-version={self.API}", headers=self.h, json=body, timeout=30)
        r.raise_for_status()
        return [_snip(v["id"], v["content"], v, v.get("@search.score", 0)) for v in r.json()["value"]]


@lru_cache
def get_store() -> VectorStore:
    s = get_settings()
    store = AzureSearchStore(AzureEmbedder(s), s) if s.live else ChromaStore(HashEmbedder(), str(s.path("chroma")))
    store.index(load_corpus())
    return store
