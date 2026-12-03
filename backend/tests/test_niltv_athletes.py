"""NIL TV athletes: announcement phrasing, alternate handles, application
links, the Radar list and the website list. Synthetic handles only."""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from backend import athlete_directory as directory
from backend.database import SessionLocal
from backend.jobs.ambassadors import (
    attribute_posts,
    extract_mentions,
    is_announcement,
    link_known_aliases,
    reads_as_one_person,
    scan_welcome_posts,
)
from backend.main import app
from backend.models import (
    Ambassador,
    AmbassadorSnapshot,
    Application,
    ApplicationEvent,
    Athlete,
    BrandAccount,
    BrandPost,
    NiltvNetworkPost,
    NiltvNetworkPostSnapshot,
)
from backend.onboarding import docusign, mailer, pipeline

client = TestClient(app)
AUTH = {"X-API-Key": "test"}
OCT = datetime(2026, 10, 20, 12, 0, tzinfo=timezone.utc)
AUG = datetime(2026, 8, 20, 12, 0, tzinfo=timezone.utc)


def _clean(db):
    db.query(NiltvNetworkPostSnapshot).delete()
    db.query(NiltvNetworkPost).delete()
    db.query(ApplicationEvent).delete()
    db.query(Application).delete()
    db.query(AmbassadorSnapshot).delete()
    db.query(Ambassador).delete()
    db.query(Athlete).delete()
    db.query(BrandPost).delete()
    db.query(BrandAccount).delete()
    db.commit()
    directory.clear_cache()


@pytest.fixture()
def db():
    session = SessionLocal()
    _clean(session)
    session.add_all([
        BrandAccount(account="niltv", username="niltv", ig_user_id="1"),
        BrandAccount(account="campus_x", username="campusx_tv", ig_user_id="2", campus="duke"),
        BrandAccount(account="partner_brand", username="partner_brand", ig_user_id="3"),
    ])
    session.commit()
    yield session
    _clean(session)
    session.close()


def _post(db, caption, post_id, at=OCT):
    db.add(BrandPost(account="niltv", ig_post_id=post_id, caption=caption, posted_at=at))
    db.commit()


# -- Announcement phrasing ---------------------------------------------------

ATHLETE_ANNOUNCEMENTS = (
    "Meet the newest member of our NILTV athlete family, @test_one ! ✍️⭐️",
    "Our newest NILTV athlete is official! Welcome @test.two",
    "It’s official! Welcome to the NILTV athlete family, @test_three",
    "The NILTV athlete family just got bigger! Welcome @test4",
    "Making it official with @test_five @test_five_alt ! Welcome to the NILTV athlete family",
    "Welcome our newest NIL TV athlete @test_six",
    "Welcome to the NILTV Ambassador team @test_seven",
)

NOT_ANNOUNCEMENTS = (
    "Join us at the NIL TV Athlete Summit this weekend! Welcome to all our guests @guest_x",
    "Welcome to the NIL TV Athlete Summit, @speaker_y",
    "Welcome to How To, NIL TV’s weekly series. Today: @host_z",
    "Welcome to NIL TV. The first media network built for college athletes.",
    "Happy holidays from the NILTV athlete family",
    "Game day energy with @someone",
    "",
)


@pytest.mark.parametrize("caption", ATHLETE_ANNOUNCEMENTS)
def test_announcement_phrasings_match(caption):
    assert is_announcement(caption), caption


@pytest.mark.parametrize("caption", NOT_ANNOUNCEMENTS)
def test_non_announcements_do_not_match(caption):
    assert not is_announcement(caption), caption


def test_one_person_two_handles_rules():
    one = "Making it official with @aa_one @aa_two ! Welcome to the NILTV athlete family"
    assert reads_as_one_person(one, extract_mentions(one))
    two = "Welcome @bb_one and @bb_two to the NILTV athlete family!"
    assert not reads_as_one_person(two, extract_mentions(two))
    plural = "Our newest NILTV athletes are here! Welcome @cc_one @cc_two"
    assert not reads_as_one_person(plural, extract_mentions(plural))
    bare = "Welcome @dd_one @dd_two to the NILTV athlete family"
    assert not reads_as_one_person(bare, extract_mentions(bare))


def test_scan_reads_history_with_new_rules(db):
    _post(db, ATHLETE_ANNOUNCEMENTS[0], "p1")
    _post(db, ATHLETE_ANNOUNCEMENTS[4], "p5")
    _post(db, "Welcome @bb_one and @bb_two to the NILTV athlete family!", "p8")
    _post(db, NOT_ANNOUNCEMENTS[0], "p9")
    counts = scan_welcome_posts(db)
    rows = {a.ig_username: a for a in db.query(Ambassador)}
    assert set(rows) == {"test_one", "test_five", "bb_one", "bb_two"}
    assert rows["test_one"].status == "confirmed" and rows["test_one"].announced_at == OCT
    assert rows["test_five"].status == "confirmed"
    assert rows["test_five"].other_usernames == "test_five_alt"
    assert rows["bb_one"].status == rows["bb_two"].status == "candidate"
    assert counts["one_person_two_handles"] == 1
    # Idempotent.
    scan_welcome_posts(db)
    assert db.query(Ambassador).count() == 4
    assert db.query(Ambassador).filter(Ambassador.ig_username == "test_five").one().other_usernames == "test_five_alt"


def test_scan_retires_old_candidate_for_alias(db):
    caption = "Making it official with @ee_main @ee_alt ! Welcome to the NILTV athlete family"
    _post(db, caption, "p1")
    db.add(Ambassador(ig_username="ee_alt", status="candidate", source="welcome_post", welcome_post_id="p1"))
    db.commit()
    scan_welcome_posts(db)
    alt = db.query(Ambassador).filter(Ambassador.ig_username == "ee_alt").one()
    assert alt.status == "removed"


# -- Alternate handles -------------------------------------------------------

def test_known_aliases_fold_two_rows(db):
    keep = Ambassador(ig_username="ff_main", status="confirmed", display_name="Main Person")
    other = Ambassador(ig_username="ff.alt", status="candidate", school="Test U")
    db.add_all([keep, other])
    db.commit()
    db.add(NiltvNetworkPost(post_id="n1", account_username="ff.alt", collab_accounts="niltv",
                            publish_time=OCT, ambassador_id=other.id))
    db.add(Application(email="ff@example.com", ambassador_id=other.id, status="applicant"))
    db.commit()

    assert link_known_aliases(db, (("ff_main", "ff.alt"),)) == 2
    db.refresh(keep)
    db.refresh(other)
    assert keep.other_usernames == "ff.alt" and keep.school == "Test U"
    assert other.status == "removed"
    assert db.query(NiltvNetworkPost).one().ambassador_id == keep.id
    assert db.query(Application).one().ambassador_id == keep.id
    # Second run changes nothing.
    assert link_known_aliases(db, (("ff_main", "ff.alt"),)) == 0


def test_known_alias_when_only_other_handle_exists(db):
    db.add(Ambassador(ig_username="gg.alt", status="confirmed"))
    db.commit()
    assert link_known_aliases(db, (("gg_main", "gg.alt"),)) == 1
    row = db.query(Ambassador).one()
    assert row.ig_username == "gg.alt" and row.other_usernames == "gg_main"


def test_alias_attribution_directory_and_api(db):
    db.add(Ambassador(ig_username="hh_main", other_usernames="hh_alt", status="confirmed",
                      announced_at=OCT))
    db.add(NiltvNetworkPost(post_id="n2", account_username="HH_alt", collab_accounts="niltv", publish_time=OCT))
    db.commit()
    assert attribute_posts(db) == 1
    amb = db.query(Ambassador).one()
    assert db.query(NiltvNetworkPost).one().ambassador_id == amb.id

    person = directory.resolve_key(directory.build_directory(db), f"amb-{amb.id}")
    assert person["other_handles"] == ["hh_alt"] and "hh_alt" in person["ig_handles"]

    rows = client.get("/api/ambassadors/", headers=AUTH, params={"status": "confirmed"}).json()
    assert rows[0]["other_usernames"] == "hh_alt"


# -- Application links -------------------------------------------------------

@pytest.fixture()
def quiet(monkeypatch):
    monkeypatch.setattr(docusign, "is_configured", lambda: False)
    monkeypatch.setattr(mailer, "send_powerform_agreement", lambda *a, **k: True, raising=False)
    monkeypatch.setattr(mailer, "send_declined", lambda *a, **k: True)


def _app(db, **kw) -> Application:
    values = dict(email=f"{kw.get('instagram', 'x')}@example.com", first_name="Test", last_name="Person",
                  university="Test University", sport="Soccer", year="Junior",
                  roster_link="https://example.com/roster", instagram="@ii_handle", status="applicant")
    values.update(kw)
    row = Application(**values)
    db.add(row)
    db.commit()
    return row


def test_approve_creates_confirmed_registry_row(db, quiet):
    app_row = _app(db)
    pipeline.approve(db, app_row)
    db.refresh(app_row)
    amb = db.query(Ambassador).one()
    assert app_row.ambassador_id == amb.id
    assert (amb.ig_username, amb.status, amb.source) == ("ii_handle", "confirmed", "application")
    assert (amb.display_name, amb.school, amb.sport, amb.year) == ("Test Person", "Test University", "Soccer", "Junior")


def test_approve_links_existing_row_by_alias(db, quiet):
    existing = Ambassador(ig_username="jj_main", other_usernames="jj_alt", status="candidate")
    db.add(existing)
    db.commit()
    app_row = _app(db, instagram="https://instagram.com/jj_alt/")
    pipeline.approve(db, app_row)
    db.refresh(existing)
    assert db.query(Ambassador).count() == 1
    assert app_row.ambassador_id == existing.id and existing.status == "confirmed"
    assert existing.school == "Test University"


def test_pending_and_declined_never_create_rows(db, quiet):
    pending = _app(db, instagram="kk_pending")
    declined = _app(db, instagram="kk_declined", status="declined")
    assert pipeline.link_registry(db, pending) is None
    assert pipeline.backfill_registry_links(db) == 0
    assert db.query(Ambassador).count() == 0
    assert pending.ambassador_id is None and declined.ambassador_id is None


def test_backfill_links_approved_and_is_idempotent(db, quiet):
    _app(db, instagram="ll_one", status="signed")
    _app(db, instagram="ll_two", status="accepted")
    _app(db, instagram="ll_three", status="applicant")
    assert pipeline.backfill_registry_links(db) == 2
    assert pipeline.backfill_registry_links(db) == 0
    assert {a.ig_username for a in db.query(Ambassador)} == {"ll_one", "ll_two"}


def test_decline_removes_row_the_approval_made(db, quiet):
    app_row = _app(db, instagram="mm_handle")
    pipeline.approve(db, app_row)
    pipeline.decline(db, app_row, reason="test")
    assert db.query(Ambassador).one().status == "removed"
    # Re-approval brings it back.
    pipeline.approve(db, app_row)
    assert db.query(Ambassador).one().status == "confirmed"


def test_removed_admin_row_is_not_revived(db, quiet):
    db.add(Ambassador(ig_username="nn_handle", status="removed", source="admin"))
    db.commit()
    app_row = _app(db, instagram="nn_handle")
    pipeline.approve(db, app_row)
    assert db.query(Ambassador).one().status == "removed"
    assert app_row.ambassador_id is None


# -- Radar -------------------------------------------------------------------

def _collab(db, post_id, handle, collab="niltv", at=OCT, permalink=None):
    db.add(NiltvNetworkPost(post_id=post_id, account_username=handle, account_name=f"{handle} name",
                            collab_accounts=collab, publish_time=at,
                            permalink=permalink or f"https://www.instagram.com/reel/{post_id}/"))
    db.commit()


def test_radar_membership(db):
    db.add(Ambassador(ig_username="reg_main", other_usernames="reg_alt", previous_usernames="reg_old",
                      status="confirmed"))
    db.add(Ambassador(ig_username="cand_x", status="candidate"))
    db.add(Application(email="app@example.com", instagram="@Applied_X", status="applicant"))
    db.add(Athlete(name="Roster Person", sport="Lacrosse", ig_handle="roster_x"))
    db.commit()
    _collab(db, "r1", "fresh_x", at=datetime(2026, 10, 5, tzinfo=timezone.utc))
    _collab(db, "r2", "fresh_x", collab="campus_x", at=datetime(2026, 11, 5, tzinfo=timezone.utc))
    _collab(db, "r3", "roster_x", collab="campus_x", at=datetime(2026, 10, 10, tzinfo=timezone.utc))
    for i, h in enumerate(("reg_main", "reg_alt", "reg_old", "cand_x", "applied_x", "niltv", "campusx_tv")):
        _collab(db, f"x{i}", h)
    _collab(db, "old", "too_old", at=AUG)                       # before `since`
    _collab(db, "brand", "brand_only", collab="partner_brand")  # not @niltv or a campus channel

    r = client.get("/api/athlete-directory/radar", headers=AUTH)
    assert r.status_code == 200, r.text
    body = r.json()
    assert [p["handle"] for p in body["items"]] == ["fresh_x", "roster_x"]
    fresh = body["items"][0]
    assert fresh["collab_count"] == 2
    assert fresh["first_collab"].startswith("2026-10-05") and fresh["last_collab"].startswith("2026-11-05")
    assert fresh["latest_permalink"].endswith("/r2/")
    assert set(fresh["channels"]) == {"@niltv", "@campusx_tv"}
    assert fresh["campus"] == "duke" and fresh["school"] == "Duke"
    roster = body["items"][1]
    assert roster["sport"] == "Lacrosse" and roster["display_name"] == "Roster Person"

    earlier = client.get("/api/athlete-directory/radar", headers=AUTH, params={"since": "2026-08-01"}).json()
    assert "too_old" in [p["handle"] for p in earlier["items"]]


# -- Website list ------------------------------------------------------------

WEBSITE_KEYS = {"key", "display_name", "ig_handle", "other_handles", "school", "sport", "year", "campus",
                "profile_pic_url", "announced_at", "followers"}


def test_website_rule_and_contract(db):
    rows = [
        Ambassador(ig_username="web_auto", status="confirmed", announced_at=OCT, display_name="Auto Person",
                   other_usernames="web_auto_alt", school="Test U", sport="Track", cached_followers=1200),
        Ambassador(ig_username="web_old", status="confirmed", announced_at=AUG),
        Ambassador(ig_username="web_forced", status="confirmed", announced_at=AUG, show_on_website=True),
        Ambassador(ig_username="web_hidden", status="confirmed", announced_at=OCT, show_on_website=False),
        Ambassador(ig_username="web_candidate", status="candidate", announced_at=OCT),
        Ambassador(ig_username="web_unannounced", status="confirmed"),
    ]
    db.add_all(rows)
    db.commit()

    r = client.get("/api/athlete-directory/website", headers=AUTH)
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"generated_at", "athletes"}
    datetime.fromisoformat(body["generated_at"])
    handles = [a["ig_handle"] for a in body["athletes"]]
    assert sorted(handles) == ["web_auto", "web_forced"]
    for a in body["athletes"]:
        assert set(a) == WEBSITE_KEYS
    auto = next(a for a in body["athletes"] if a["ig_handle"] == "web_auto")
    assert auto["display_name"] == "Auto Person" and auto["other_handles"] == ["web_auto_alt"]
    assert auto["followers"] == 1200 and auto["school"] == "Test U" and auto["key"].startswith("amb-")
    forced = next(a for a in body["athletes"] if a["ig_handle"] == "web_forced")
    assert forced["display_name"] is None


def test_website_switch(db):
    db.add(Ambassador(ig_username="sw_one", status="confirmed", announced_at=AUG))
    db.commit()
    key = f"amb-{db.query(Ambassador).one().id}"
    r = client.post(f"/api/athlete-directory/{key}/website", headers=AUTH, json={"show_on_website": True})
    assert r.status_code == 200, r.text
    assert r.json()["show_on_website"] is True and r.json()["on_website"] is True
    r = client.post(f"/api/athlete-directory/{key}/website", headers=AUTH, json={"show_on_website": None})
    assert r.json()["show_on_website"] is None and r.json()["on_website"] is False
