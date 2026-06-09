"""Lightweight progress side-channel for the demo.

The durable HTTP agent hands back an instance_id and you poll for the final
result — it does not stream intermediate progress. To narrate "what's happening
now" (e.g. "running the research tool"), we push short status lines to a Redis
list that the client tails.

This is intentionally demo-grade: it's a SINGLE global feed, so it assumes one
active run at a time. A production version would publish per-instance events
over a Dapr pub/sub topic keyed by the workflow instance_id and stream them to
the client via SSE. Kept simple here so the mechanics are obvious.

All functions are fail-safe: if Redis is unreachable they no-op, because
progress reporting must never break the agent.
"""

import os

import redis

_KEY = "research_assistant:progress"
_URL = os.getenv("PROGRESS_REDIS_URL", "redis://localhost:6379/0")


def _client() -> "redis.Redis":
    return redis.Redis.from_url(_URL, decode_responses=True)


def notify(message: str) -> None:
    """Append one progress line. Never raises."""
    try:
        c = _client()
        c.rpush(_KEY, message)
        c.expire(_KEY, 600)
    except Exception:
        pass


def reset() -> None:
    """Clear the feed (call at the start of a run)."""
    try:
        _client().delete(_KEY)
    except Exception:
        pass


def drain() -> list[str]:
    """Pop and return all currently-queued progress lines, oldest first."""
    out: list[str] = []
    try:
        c = _client()
        while (item := c.lpop(_KEY)) is not None:
            out.append(str(item))
    except Exception:
        pass
    return out
