"""Show which settings are set (never their values). In live mode, test-call Azure chat, embeddings and search."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import ENV_FILE, LIVE_REQUIRED, Settings  # noqa: E402


def main():
    s = Settings()
    print(f".env file: {'found' if ENV_FILE.exists() else 'not found'} at project root")
    print(f"APP_MODE: {s.APP_MODE}")
    for k in LIVE_REQUIRED:
        print(f"  {k:32s} {'set' if getattr(s, k) else 'NOT SET'}")
    if not s.live:
        print("Offline mode: nothing else required.")
        return 0
    missing = s.missing_live()
    if missing:
        print(f"LIVE MODE WILL FAIL. Missing: {', '.join(missing)}")
        return 1
    ok = True
    for name, fn in [("chat", _chat), ("embeddings", _embed), ("search", _search)]:
        try:
            fn(s)
            print(f"  Azure {name}: OK")
        except Exception as e:  # noqa: BLE001
            ok = False
            print(f"  Azure {name}: FAILED ({type(e).__name__})")
    return 0 if ok else 1


def _chat(s):
    from app.llm.client import AzureChat
    AzureChat(s).complete("Reply with the word ok.", "ping")


def _embed(s):
    from app.rag.embedder import AzureEmbedder
    assert len(AzureEmbedder(s).embed(["ping"])[0]) > 0


def _search(s):
    import httpx
    r = httpx.get(f"{s.AZURE_SEARCH_ENDPOINT.rstrip('/')}/indexes?api-version=2024-07-01&$select=name",
                  headers={"api-key": s.AZURE_SEARCH_API_KEY}, timeout=20)
    r.raise_for_status()


if __name__ == "__main__":
    sys.exit(main())
