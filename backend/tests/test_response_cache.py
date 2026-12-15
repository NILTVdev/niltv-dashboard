"""Analytics response cache: auth still runs on every hit, keys carry the
role, writes empty it, and the combined network-screen endpoint matches the
per-mode one."""

import pytest
from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.testclient import TestClient

from backend import accounts, response_cache
from backend.database import SessionLocal
from backend.main import app
from backend.models import DashboardUser
from backend.response_cache import CacheHit, PerfMiddleware, cache_hit_handler, cache_lookup

KEY = {"X-API-Key": "test"}


@pytest.fixture(autouse=True)
def cache_on(monkeypatch):
    monkeypatch.setattr(response_cache, "TTL_SECONDS", 300.0)
    response_cache.store.clear()
    yield
    response_cache.store.clear()


# ── A small app with the same wiring as backend.main ─────────────────────────

calls = {"n": 0}
allowed = {"ok": True}


async def fake_auth(request: Request):
    from fastapi import HTTPException
    request.state.dashboard_user = None
    if not allowed["ok"]:
        raise HTTPException(status_code=401, detail="no")


router = APIRouter(dependencies=[Depends(fake_auth), Depends(cache_lookup)])


@router.get("/data")
def data(x: int = 0):
    calls["n"] += 1
    return {"x": x, "n": calls["n"]}


@router.get("/broken")
def broken():
    calls["n"] += 1
    from fastapi import HTTPException
    raise HTTPException(status_code=500, detail="boom")


@router.post("/write")
def write():
    return {"ok": True}


mini = FastAPI()
mini.add_middleware(PerfMiddleware)
mini.add_exception_handler(CacheHit, cache_hit_handler)
mini.include_router(router)
mc = TestClient(mini)


@pytest.fixture(autouse=True)
def reset_mini():
    calls["n"] = 0
    allowed["ok"] = True


def test_second_read_is_served_from_the_cache():
    a = mc.get("/data?x=1")
    b = mc.get("/data?x=1")
    assert a.json() == b.json() == {"x": 1, "n": 1}
    assert "x-cache" not in a.headers and b.headers["x-cache"] == "hit"
    assert 'cache;desc="miss"' in a.headers["server-timing"]
    assert 'cache;desc="hit"' in b.headers["server-timing"]
    assert b.headers["content-type"] == "application/json"


def test_query_order_does_not_matter_but_values_do():
    mc.get("/data?x=1&y=2")
    assert mc.get("/data?y=2&x=1").headers.get("x-cache") == "hit"
    assert mc.get("/data?x=2").json()["n"] == 2


def test_auth_runs_before_a_hit():
    mc.get("/data")
    allowed["ok"] = False
    assert mc.get("/data").status_code == 401


def test_errors_are_not_cached():
    mc.get("/broken")
    mc.get("/broken")
    assert calls["n"] == 2


def test_a_successful_write_empties_the_cache():
    mc.get("/data")
    assert mc.post("/write").status_code == 200
    assert mc.get("/data").json()["n"] == 2


def test_ttl_zero_turns_it_off(monkeypatch):
    monkeypatch.setattr(response_cache, "TTL_SECONDS", 0.0)
    mc.get("/data")
    assert mc.get("/data").json()["n"] == 2


def test_memory_cap_drops_oldest(monkeypatch):
    monkeypatch.setattr(response_cache, "MAX_BYTES", 100)
    monkeypatch.setattr(response_cache, "MAX_ENTRY_BYTES", 60)
    s = response_cache._Store()
    for i in range(4):
        s.put(str(i), response_cache._Entry(1e18, 200, [], b"x" * 40))
    assert s.get("0") is None and s.get("3") is not None
    assert s.size <= 100
    s.put("big", response_cache._Entry(1e18, 200, [], b"x" * 61))
    assert s.get("big") is None


def test_key_carries_the_role():
    class _State:
        pass

    class _Url:
        path = "/api/x"
        query = "b=2&a=1"

    class _Req:
        url = _Url()
        state = _State()

    r = _Req()
    r.state.dashboard_user = None
    assert response_cache._key(r) == "service|/api/x|a=1&b=2"
    r.state.dashboard_user = DashboardUser(role="demo")
    assert response_cache._key(r) == "demo|/api/x|a=1&b=2"


# ── The real app ─────────────────────────────────────────────────────────────

client = TestClient(app)


@pytest.fixture()
def demo_user():
    db = SessionLocal()
    db.query(DashboardUser).delete()
    u = DashboardUser(email="cache@example.com", name="cache", role="demo",
                      password_hash=accounts.hash_password("correct horse battery"), active=True)
    db.add(u)
    db.commit()
    db.refresh(u)
    yield db, u
    db.query(DashboardUser).delete()
    db.commit()
    db.close()


def test_disabled_account_is_refused_even_when_the_response_is_cached(demo_user):
    db, u = demo_user
    h = {**KEY, "X-Dashboard-User": str(u.id), "X-Dashboard-Session-Version": str(u.session_version or 1)}
    assert client.get("/api/network-screen/top-posts", headers=h).status_code == 200
    assert client.get("/api/network-screen/top-posts", headers=h).headers.get("x-cache") == "hit"
    u.active = False
    db.commit()
    assert client.get("/api/network-screen/top-posts", headers=h).status_code == 401
    assert client.get("/api/network-screen/top-posts").status_code == 401


def test_combined_summaries_match_each_mode():
    combined = client.get("/api/network-screen/summaries", headers=KEY)
    assert combined.status_code == 200
    body = combined.json()
    assert set(body) == {"month", "mtd", "rolling30", "prevmonth"}
    response_cache.store.clear()
    for mode, summary in body.items():
        single = client.get(f"/api/network-screen/summary?mode={mode}", headers=KEY).json()
        assert single == summary
