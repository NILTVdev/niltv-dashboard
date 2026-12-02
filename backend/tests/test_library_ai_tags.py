"""Library AI tags (migration 039): stored, searchable, matched by the
school and sport filters and facets, a Brands facet, and returned on clips."""

import copy

import pytest
from fastapi.testclient import TestClient

from backend.database import SessionLocal
from backend.main import app
from backend.models import LibraryItem, LibrarySyncRun

client = TestClient(app)
KEY = {"X-API-Key": "test"}


def _item(cid, **kw):
    base = {"content_id": cid, "title": f"Clip {cid}", "status": "ready", "keywords": [], "content_types": [],
            "categories": [], "athletes": [], "unresolved_handles": []}
    base.update(kw)
    return base


BODY = {"source": "test", "stage": "dev", "generated_at": "2026-12-01T00:00:00Z", "full": True, "items": [
    _item("ai-1", school="Alpha College", sport="Soccer", schools=["Alpha College", "Beta State"],
          sports=["Soccer", "Track"], brands=["Fizzy Pop"], setting="locker room", moods=["hype", "funny"],
          safety={"profanity": False, "third_party_logos": True, "copyrighted_music": None, "minors": False}),
    _item("ai-2", school="Beta State", sport="Track"),
    _item("ai-3"),
]}


@pytest.fixture()
def db():
    s = SessionLocal()
    s.query(LibraryItem).delete()
    s.query(LibrarySyncRun).delete()
    s.commit()
    r = client.post("/api/library/sync", headers=KEY, json=copy.deepcopy(BODY))
    assert r.status_code == 200, r.text
    yield s
    s.query(LibraryItem).delete()
    s.query(LibrarySyncRun).delete()
    s.commit()
    s.close()


def _ids(**params):
    r = client.get("/api/library/", headers=KEY, params=params)
    assert r.status_code == 200, r.text
    return sorted(i["content_id"] for i in r.json()["items"])


def test_fields_round_trip(db):
    clip = client.get("/api/library/ai-1", headers=KEY).json()
    assert clip["brands"] == ["Fizzy Pop"] and clip["setting"] == "locker room"
    assert clip["moods"] == ["hype", "funny"] and clip["schools"] == ["Alpha College", "Beta State"]
    assert clip["safety"] == {"profanity": False, "third_party_logos": True, "copyrighted_music": None,
                              "minors": False}
    plain = client.get("/api/library/ai-3", headers=KEY).json()
    assert plain["brands"] == [] and plain["safety"] is None and plain["setting"] is None


def test_school_and_sport_filters_match_arrays(db):
    assert _ids(school="Beta State") == ["ai-1", "ai-2"]
    assert _ids(sport="Track") == ["ai-1", "ai-2"]
    assert _ids(school="Alpha College") == ["ai-1"]
    assert _ids(brand="Fizzy Pop") == ["ai-1"]


def test_search_finds_ai_tags(db):
    assert _ids(q="fizzy") == ["ai-1"]
    assert _ids(q="locker") == ["ai-1"]


def test_facets_count_arrays_once(db):
    f = client.get("/api/library/facets", headers=KEY).json()
    schools = {v["value"]: v["count"] for v in f["school"]}
    assert schools == {"Beta State": 2, "Alpha College": 1}
    sports = {v["value"]: v["count"] for v in f["sport"]}
    assert sports == {"Track": 2, "Soccer": 1}
    assert f["brand"] == [{"value": "Fizzy Pop", "label": "Fizzy Pop", "count": 1}]
