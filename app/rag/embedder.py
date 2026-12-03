"""Embedder interface. Offline: deterministic hashing embedder (no download, no key).
Live: Azure OpenAI text-embedding-3-small deployment."""
import hashlib
import math
import re
from abc import ABC, abstractmethod

SYNONYMS = {
    "germany": "de", "german": "de", "france": "fr", "french": "fr", "uk": "uk", "britain": "uk",
    "british": "uk", "kingdom": "uk", "netherlands": "nl", "dutch": "nl", "sweden": "se", "swedish": "se",
    "jeans": "denim", "jumpers": "knitwear", "knits": "knitwear", "knit": "knitwear", "dress": "dresses",
    "drop": "fall", "dropped": "fall", "down": "fall", "fell": "fall", "rival": "competitor", "competitors": "competitor",
    "promo": "promotion", "promotions": "promotion", "discount": "promotion", "weather": "cold",
}
STOP = set("the a an of in on for to and is was were did what why how last this week we our it its be by with at as".split())


def tokens(text: str) -> list[str]:
    words = [SYNONYMS.get(w, w) for w in re.findall(r"[a-z]+", text.lower())]
    return [w for w in words if w not in STOP]


class Embedder(ABC):
    dim: int

    @abstractmethod
    def embed(self, texts: list[str]) -> list[list[float]]: ...


class HashEmbedder(Embedder):
    dim = 512

    def embed(self, texts):
        out = []
        for t in texts:
            v = [0.0] * self.dim
            toks = tokens(t)
            feats = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]
            for f in feats:
                h = int(hashlib.md5(f.encode()).hexdigest(), 16)
                v[h % self.dim] += 1.0 if (h >> 9) & 1 else -1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


class AzureEmbedder(Embedder):
    dim = 1536

    def __init__(self, settings):
        from openai import AzureOpenAI
        self.client = AzureOpenAI(azure_endpoint=settings.AZURE_OPENAI_ENDPOINT, api_key=settings.AZURE_OPENAI_API_KEY,
                                  api_version=settings.AZURE_OPENAI_API_VERSION)
        self.deployment = settings.AZURE_OPENAI_EMBED_DEPLOYMENT

    def embed(self, texts):
        r = self.client.embeddings.create(model=self.deployment, input=texts)
        return [d.embedding for d in r.data]
