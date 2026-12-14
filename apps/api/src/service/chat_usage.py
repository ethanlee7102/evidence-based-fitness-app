"""Daily chat allowance for the public demo: a per-account cap plus a global ceiling,
both counted in the DB (migration 025) so they hold across restarts and instances.

Uses the admin client: the counter tables and their functions are service-role-only.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Optional

from src.db import get_admin_supabase
from src.utils.config import config

LimitReason = Literal["user_limit", "global_limit"]


@dataclass(frozen=True)
class ChatUsage:
    """What the UI needs to show "N of 10 left today"."""

    used: int
    limit: int
    remaining: int
    resets_at: Optional[datetime] = None

    def as_dict(self) -> dict:
        return {
            "used": self.used,
            "limit": self.limit,
            "remaining": self.remaining,
            "resets_at": self.resets_at.isoformat() if self.resets_at else None,
        }


@dataclass(frozen=True)
class ChargeResult:
    allowed: bool
    reason: Optional[LimitReason]
    usage: ChatUsage


def _usage(used: int, global_exhausted: bool, resets_at: Optional[datetime] = None) -> ChatUsage:
    limit = config.DEMO_USER_DAILY_CHAT_LIMIT
    remaining = 0 if global_exhausted else max(limit - used, 0)
    return ChatUsage(used=used, limit=limit, remaining=remaining, resets_at=resets_at)


def charge_chat(user_id: str) -> ChargeResult:
    """Count one chat against the account's and the global daily limits, atomically.
    Nothing is counted when either limit is already reached."""
    rows = (
        get_admin_supabase()
        .rpc("bump_chat_usage", {
            "p_user_id": user_id,
            "p_user_limit": config.DEMO_USER_DAILY_CHAT_LIMIT,
            "p_global_limit": config.DEMO_DAILY_CHAT_CEILING,
        })
        .execute()
    ).data
    row = rows[0]
    reason = row["reason"]
    return ChargeResult(
        allowed=bool(row["allowed"]),
        reason=reason,
        usage=_usage(
            row["used"],
            global_exhausted=reason == "global_limit",
            resets_at=datetime.fromisoformat(row["resets_at"]),
        ),
    )


def get_chat_usage(user_id: str) -> ChatUsage:
    rows = (
        get_admin_supabase()
        .rpc("get_chat_usage", {"p_user_id": user_id})
        .execute()
    ).data
    row = rows[0]
    return _usage(
        row["used"],
        global_exhausted=row["global_used"] >= config.DEMO_DAILY_CHAT_CEILING,
        resets_at=datetime.fromisoformat(row["resets_at"]),
    )
