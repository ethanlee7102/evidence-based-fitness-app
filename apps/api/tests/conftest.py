import pytest

from src.utils.config import config


@pytest.fixture(autouse=True)
def _no_live_query_llm_calls(monkeypatch):
    """Offline tests must never call the retrieval-path LLMs. config loads .env, so with a
    local ANTHROPIC_API_KEY a test reaching retrieve_reranked would make real, billed calls.
    Tests that exercise these paths stub the calls and pass query_rewrite=True /
    relevance_check=True (or re-enable the message gate)."""
    monkeypatch.setattr(config, "QUERY_REWRITE_ENABLED", False)
    monkeypatch.setattr(config, "RELEVANCE_CHECK_ENABLED", False)
    monkeypatch.setattr(config, "MESSAGE_GATE_ENABLED", False)
