"""Offline tests for PATCH /profile/me: the units setting after onboarding."""

from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.profile import get_db_service, router
from src.utils.auth import get_current_user

USER = "00000000-0000-0000-0000-000000000001"


class _FakeDB:
    def __init__(self, row):
        self.row = row
        self.calls = []

    def update_profile(self, user_id, data):
        self.calls.append((user_id, data.model_dump()))
        if self.row is None:
            return None
        self.row = {**self.row, **data.model_dump()}
        return self.row


def _client(db: _FakeDB) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: USER
    app.dependency_overrides[get_db_service] = lambda: db
    return TestClient(app)


def _row(**extra):
    return {
        "id": USER,
        "units_preference": "metric",
        "created_at": datetime(2026, 12, 1, tzinfo=timezone.utc).isoformat(),
        **extra,
    }


def test_switches_units_for_the_caller():
    db = _FakeDB(_row())
    r = _client(db).patch("/profile/me", json={"units_preference": "imperial"})
    assert r.status_code == 200
    assert r.json()["units_preference"] == "imperial"
    assert db.calls == [(USER, {"units_preference": "imperial"})]


def test_rejects_unknown_units():
    db = _FakeDB(_row())
    r = _client(db).patch("/profile/me", json={"units_preference": "stone"})
    assert r.status_code == 422
    assert db.calls == []


def test_rejects_other_fields():
    # Only units can change here; e.g. onboarding_completed must not be settable
    db = _FakeDB(_row())
    r = _client(db).patch(
        "/profile/me", json={"units_preference": "metric", "onboarding_completed": False}
    )
    assert r.status_code == 422
    assert db.calls == []


def test_requires_units():
    db = _FakeDB(_row())
    r = _client(db).patch("/profile/me", json={})
    assert r.status_code == 422


def test_missing_profile_is_404():
    db = _FakeDB(None)
    r = _client(db).patch("/profile/me", json={"units_preference": "imperial"})
    assert r.status_code == 404
