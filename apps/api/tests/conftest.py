import pytest

from src.utils.config import config


@pytest.fixture(autouse=True)
def _no_live_query_rewrite(monkeypatch):
    """Offline tests must never call the rewrite LLM. config loads .env, so with a local
    ANTHROPIC_API_KEY a test reaching retrieve_reranked would make a real, billed call.
    Tests that exercise the rewrite path stub the rewriter and pass query_rewrite=True."""
    monkeypatch.setattr(config, "QUERY_REWRITE_ENABLED", False)
