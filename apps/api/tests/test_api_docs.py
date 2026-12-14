"""The interactive API docs can be switched off for production (API_DOCS_ENABLED)."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import docs_urls


def _status(enabled: bool) -> set[int]:
    client = TestClient(FastAPI(**docs_urls(enabled)))
    return {client.get(p).status_code for p in ("/docs", "/redoc", "/openapi.json")}


def test_docs_on_for_development():
    assert _status(True) == {200}


def test_docs_off_in_production():
    assert _status(False) == {404}
