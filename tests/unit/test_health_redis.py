"""The Redis probe in /health must use the one URL the settings carry."""

import sys
import types

import pytest

from api.routes import health as health_route


class FakeRedis:
    """Accepts the arguments redis-py accepts, and answers ping()."""

    calls = []

    @classmethod
    def from_url(cls, url, **kwargs):
        cls.calls.append(("from_url", url, kwargs))
        return cls()

    def __init__(self, *args, **kwargs):
        FakeRedis.calls.append(("init", args, kwargs))

    def ping(self):
        return True


class FakeConnection:
    async def execute(self, *args, **kwargs):
        return None


@pytest.mark.asyncio
async def test_redis_probe_uses_the_configured_url(monkeypatch):
    from core.config import settings

    monkeypatch.setattr(settings, "redis_url", "redis://cache.internal:6380/2")
    fake_module = types.SimpleNamespace(Redis=FakeRedis)
    monkeypatch.setitem(sys.modules, "redis", fake_module)
    FakeRedis.calls.clear()

    body = await health_route.health_check(db=FakeConnection())

    assert body["dependencies"]["redis"] == "healthy"
    assert FakeRedis.calls[0] == (
        "from_url",
        "redis://cache.internal:6380/2",
        {"decode_responses": True},
    )
