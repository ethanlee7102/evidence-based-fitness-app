"""Offline tests for src/service/chat_usage: mapping the DB functions' rows (migration
025) to what the API reports. The DB is stubbed; the SQL itself is checked against
the real database, not here."""

from datetime import datetime, timezone

import pytest

import src.service.chat_usage as cu
from src.utils.config import config

_RESET = "2026-12-14T00:00:00+00:00"


class _Rpc:
    def __init__(self, rows, calls):
        self.rows, self.calls = rows, calls

    def rpc(self, name, params):
        self.calls.append((name, params))
        return self

    def execute(self):
        return type("R", (), {"data": self.rows})()


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setattr(config, "DEMO_USER_DAILY_CHAT_LIMIT", 10)
    monkeypatch.setattr(config, "DEMO_DAILY_CHAT_CEILING", 100)
    state = {"rows": None, "calls": []}
    monkeypatch.setattr(cu, "get_admin_supabase", lambda: _Rpc(state["rows"], state["calls"]))
    return state


def test_charge_allowed(db):
    db["rows"] = [{"allowed": True, "reason": None, "used": 3, "resets_at": _RESET}]
    r = cu.charge_chat("u1")
    assert (r.allowed, r.reason, r.usage.remaining) == (True, None, 7)
    assert r.usage.resets_at == datetime(2026, 12, 14, tzinfo=timezone.utc)
    assert db["calls"] == [("bump_chat_usage",
                            {"p_user_id": "u1", "p_user_limit": 10, "p_global_limit": 100})]


def test_charge_user_limit(db):
    db["rows"] = [{"allowed": False, "reason": "user_limit", "used": 10, "resets_at": _RESET}]
    r = cu.charge_chat("u1")
    assert (r.allowed, r.reason, r.usage.remaining) == (False, "user_limit", 0)


def test_global_limit_leaves_no_questions_even_with_account_budget(db):
    db["rows"] = [{"allowed": False, "reason": "global_limit", "used": 2, "resets_at": _RESET}]
    r = cu.charge_chat("u1")
    assert (r.reason, r.usage.used, r.usage.remaining) == ("global_limit", 2, 0)


def test_get_usage(db):
    db["rows"] = [{"used": 4, "global_used": 50, "resets_at": "2026-12-14T00:00:00+00:00"}]
    u = cu.get_chat_usage("u1")
    assert (u.used, u.limit, u.remaining) == (4, 10, 6)
    assert u.resets_at == datetime(2026, 12, 14, tzinfo=timezone.utc)
    assert u.as_dict()["resets_at"] == "2026-12-14T00:00:00+00:00"


def test_get_usage_when_global_ceiling_reached(db):
    db["rows"] = [{"used": 4, "global_used": 100, "resets_at": "2026-12-14T00:00:00+00:00"}]
    assert cu.get_chat_usage("u1").remaining == 0
