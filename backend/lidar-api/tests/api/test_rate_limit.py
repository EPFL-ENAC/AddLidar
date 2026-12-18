"""Rate limiting and protected-mission filtering (public listing)."""

import pytest
from fastapi import HTTPException

from src.api.rate_limit import RateLimiter
from src.api import mission_protection_utils


# ---------------------------------------------------------------------------
# RateLimiter (used by the mission password validation endpoint)
# ---------------------------------------------------------------------------


def test_limiter_allows_up_to_limit_then_blocks():
    limiter = RateLimiter(max_requests=3, window_seconds=60, time_func=lambda: 1000.0)
    for _ in range(3):
        limiter.check("1.2.3.4")
    with pytest.raises(HTTPException) as exc_info:
        limiter.check("1.2.3.4")
    assert exc_info.value.status_code == 429
    # Retry-After must tell the client when to come back
    assert int(exc_info.value.headers["Retry-After"]) >= 1


def test_limiter_window_slides():
    clock = {"t": 1000.0}
    limiter = RateLimiter(max_requests=2, window_seconds=60, time_func=lambda: clock["t"])
    limiter.check("ip")
    limiter.check("ip")
    with pytest.raises(HTTPException):
        limiter.check("ip")
    # Old hits age out of the window -> allowed again
    clock["t"] = 1000.0 + 61
    limiter.check("ip")
    limiter.check("ip")
    with pytest.raises(HTTPException):
        limiter.check("ip")


def test_limiter_keys_are_independent():
    limiter = RateLimiter(max_requests=1, window_seconds=60, time_func=lambda: 0.0)
    limiter.check("a")
    with pytest.raises(HTTPException):
        limiter.check("a")
    limiter.check("b")  # different key: unaffected


def test_limiter_evicts_stale_keys_under_flood():
    limiter = RateLimiter(max_requests=1, window_seconds=60, time_func=lambda: 0.0)
    for i in range(20_000):
        limiter.check(f"spoofed-{i}")
    assert len(limiter._hits) <= 10_000


# ---------------------------------------------------------------------------
# filter_protected_missions (public listing endpoints)
# ---------------------------------------------------------------------------


@pytest.fixture
def protection(monkeypatch):
    """Fake protection store: 'protected-mission' is protected with password 'pw'."""
    state = {
        "protected-mission": {"protected": True, "password": "pw"},
    }

    def fake_is_protected(mission_key):
        return state.get(mission_key, {}).get("protected", False)

    def fake_validate(mission_key, password):
        return state.get(mission_key, {}).get("password") == password

    monkeypatch.setattr(mission_protection_utils, "is_mission_protected", fake_is_protected)
    monkeypatch.setattr(
        mission_protection_utils, "validate_mission_password", fake_validate
    )
    return state


def _rows():
    return [
        {"mission_key": "open-mission", "name": "Open", "output_path": "/data/open"},
        {"mission_key": "protected-mission", "name": "Secret", "output_path": "/data/secret"},
    ]


def test_public_listing_hides_protected_missions(protection):
    data = mission_protection_utils.filter_protected_missions(_rows(), None)
    keys = [r["mission_key"] for r in data]
    assert keys == ["open-mission"]


def test_public_listing_hides_protected_missions_on_wrong_password(protection):
    data = mission_protection_utils.filter_protected_missions(_rows(), "wrong")
    assert [r["mission_key"] for r in data] == ["open-mission"]


def test_public_listing_shows_protected_missions_with_valid_password(protection):
    data = mission_protection_utils.filter_protected_missions(_rows(), "pw")
    assert [r["mission_key"] for r in data] == ["open-mission", "protected-mission"]


# ---------------------------------------------------------------------------
# Wiring: the public validate endpoint must carry the rate-limit dependency
# ---------------------------------------------------------------------------


def test_validate_endpoint_has_rate_limit_dependency():
    from src.api.sqlite.mission_protection import public_router

    routes = [
        r
        for r in public_router.routes
        if getattr(r, "path", "").endswith("/validate")
    ]
    assert routes, "public validate route missing"
    assert routes[0].dependencies, "validate endpoint must not be un-throttled"
