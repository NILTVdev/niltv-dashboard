"""Athlete directory: NIL TV athletes, searchable (merge rules in
backend/athlete_directory.py).

Read access: admin and general (backend/accounts.py lists the prefix with the
roster pages); demo is refused there. Contact fields and free-text application
answers are added to the detail response for admins (and service callers)
only, and the CSV export is admin-only, so a general account never receives
them, whatever the page shows.

Defaults enforced here, not in the page:
  * Every route covers NIL TV athletes only (a confirmed ambassador record,
    directory.is_niltv_athlete). Roster-only, candidate and applicant records
    are not listed, counted, exported or given a detail page.
  * directory.ADMIN_ONLY_FIELDS (NIL deals done and wanted, content
    description) are null in every response to a non-admin.

Two lists sit beside the directory:
  * /radar      collab partners who are not NIL TV athletes and have not
                applied (backend/athlete_radar.py). Admin and general.
  * /website    the niltv.com athletes list, in a fixed contract the website
                build reads. Admin or service key only (also in
                accounts.ADMIN_ONLY_PREFIXES). Staff switch a person on, off
                or back to automatic with POST /{key}/website.
"""

import csv
import io
from datetime import date, datetime, time, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from backend import athlete_directory as directory
from backend import athlete_radar
from backend.auth import require_api_key
from backend.database import get_db
from backend.models import Ambassador, AmbassadorSnapshot, AthleteSnapshot, NiltvNetworkPost
from backend.routers.library import LibraryItemOut, clips_for_handles

router = APIRouter(dependencies=[Depends(require_api_key)])

MAX_LIMIT = 500
POSTS_LIMIT = 60


class PersonOut(BaseModel):
    key: str
    member_keys: list[str]
    sources: list[str]
    display_name: str
    sport: Optional[str]
    school: Optional[str]
    year: Optional[str]
    campus: Optional[str]
    gender: Optional[str]
    status: str
    application_status: Optional[str]
    ig_handle: Optional[str]
    followers: Optional[int]
    followers_source: Optional[str]          # 'ambassador' | 'roster' (measured) | 'application'
    followers_as_of: Optional[datetime]
    followers_self_reported: bool
    tiktok_handle: Optional[str]
    tiktok_followers: Optional[int]          # self-reported
    youtube_handle: Optional[str]
    youtube_subscribers: Optional[int]       # self-reported
    x_handle: Optional[str]
    profile_pic_url: Optional[str]
    # Admins only (directory.ADMIN_ONLY_FIELDS). Null for every other role.
    nil_deals_done: Optional[str]
    nil_deals_wanted: Optional[str]
    content_type: Optional[str]
    partner_consent: Optional[bool]
    applied_at: Optional[datetime]
    first_seen: Optional[datetime]
    collab_posts: Optional[int]              # None = unknown
    collab_views: Optional[int]
    collab_engagement: Optional[int]
    last_pulled: Optional[datetime]
    other_handles: list[str] = []            # their other current Instagram accounts
    announced_at: Optional[datetime] = None  # the @niltv welcome post
    show_on_website: Optional[bool] = None   # staff override; null = automatic
    on_website: bool = False                 # the result of the website rule


class DirectoryPage(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[PersonOut]


class FacetValue(BaseModel):
    value: str
    count: int


class FacetsOut(BaseModel):
    total: int
    sport: list[FacetValue]
    school: list[FacetValue]
    campus: list[FacetValue]
    status: list[FacetValue]


class HistoryPoint(BaseModel):
    pulled_at: Optional[datetime]
    ig_followers: Optional[int]
    tiktok_followers: Optional[int]
    youtube_subscribers: Optional[int]
    source: str                              # 'roster' | 'ambassador' | 'reported'


class PostOut(BaseModel):
    post_id: str
    account_username: Optional[str]
    description: Optional[str]
    publish_time: Optional[datetime]
    permalink: Optional[str]
    post_type: Optional[str]
    media_url: Optional[str]
    thumbnail_url: Optional[str]
    views: Optional[int]
    likes: Optional[int]
    comments: Optional[int]
    shares: Optional[int]
    saves: Optional[int]


class ApplicationPrivateOut(BaseModel):
    application_id: int
    email: str
    college_email: Optional[str]
    phone: Optional[str]
    first_name: Optional[str]
    last_name: Optional[str]
    status: str
    submitted_at: Optional[datetime]
    updated_at: Optional[datetime]
    roster_link: Optional[str]
    international: Optional[bool]
    instagram: Optional[str]
    instagram_followers: Optional[str]
    tiktok: Optional[str]
    tiktok_followers: Optional[str]
    youtube: Optional[str]
    youtube_subscribers: Optional[str]
    other_followers: Optional[str]
    purpose: Optional[str]
    description: Optional[str]
    answers: Optional[Any]
    consent_program_email: bool
    consent_sms: bool
    consent_marketing: bool
    consent_partners: bool
    consent_at: Optional[datetime]


class PersonDetailOut(BaseModel):
    person: PersonOut
    history: list[HistoryPoint]
    posts: list[PostOut]
    # Content library clips that tag one of their Instagram handles, newest
    # first (at most library.CLIPS_LIMIT); clips_total counts them all.
    clips: list[LibraryItemOut] = []
    clips_total: int = 0
    # Admins only. Absent (null) for every other role.
    applications: Optional[list[ApplicationPrivateOut]] = None


def is_admin(request: Request) -> bool:
    """Admin account, or a service caller (no account header) or local mode,
    which keep full access (backend/auth.py)."""
    user = getattr(request.state, "dashboard_user", None)
    return user is None or user.role == "admin"


def person_out(p: dict, admin: bool) -> PersonOut:
    out = PersonOut(**p, on_website=directory.on_website(p))
    if not admin:
        for name in directory.ADMIN_ONLY_FIELDS:
            setattr(out, name, None)
    return out


def _query(
    request: Request,
    q: Optional[str] = Query(None, max_length=200, description="name, handle, school or sport contains"),
    sport: Optional[str] = Query(None, max_length=200),
    school: Optional[str] = Query(None, max_length=200),
    campus: Optional[str] = Query(None, max_length=200),
    min_followers: Optional[int] = Query(None, ge=0),
    max_followers: Optional[int] = Query(None, ge=0),
    has_content: Optional[bool] = Query(None, description="has NIL TV collab posts"),
    sort: str = Query("followers", description=" | ".join(directory.SORTS)),
) -> directory.Query:
    if sort not in directory.SORTS:
        raise HTTPException(status_code=400, detail=f"sort must be one of {', '.join(directory.SORTS)}")
    return directory.Query(q=q, sport=sport, school=school, campus=campus, min_followers=min_followers,
                           max_followers=max_followers, has_content=has_content, sort=sort)


def _people(db: Session) -> list[dict]:
    return directory.niltv_athletes(directory.build_directory(db))


@router.get("/", response_model=DirectoryPage)
def list_people(
    request: Request,
    f: directory.Query = Depends(_query),
    limit: int = Query(50, ge=1, le=MAX_LIMIT),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    matched = directory.apply(_people(db), f)
    return DirectoryPage(total=len(matched), limit=limit, offset=offset,
                         items=[person_out(p, is_admin(request)) for p in matched[offset:offset + limit]])


@router.get("/facets", response_model=FacetsOut)
def get_facets(db: Session = Depends(get_db)):
    people = _people(db)
    return FacetsOut(total=len(people), **directory.facets(people))


_CSV_COLUMNS = (
    "key", "display_name", "status", "sources", "sport", "school", "year", "campus", "gender",
    "ig_handle", "followers", "followers_source", "followers_self_reported", "followers_as_of",
    "tiktok_handle", "tiktok_followers", "youtube_handle", "youtube_subscribers", "x_handle",
    "nil_deals_done", "nil_deals_wanted", "content_type", "partner_consent", "applied_at",
    "collab_posts", "collab_views", "collab_engagement", "last_pulled",
    "email", "college_email", "phone",
)


def _csv_cell(value: Any) -> Any:
    """Spreadsheets run a cell that starts with one of these as a formula, and
    the signup answers come from the public."""
    if isinstance(value, list):
        value = ",".join(str(v) for v in value)
    if isinstance(value, datetime):
        value = value.isoformat()
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return "" if value is None else value


@router.get("/export.csv")
def export_csv(request: Request, f: directory.Query = Depends(_query), db: Session = Depends(get_db)):
    """Every matching person with contact fields from their newest application.
    Admin-only here and in accounts.ADMIN_ONLY_PREFIXES."""
    if not is_admin(request):
        raise HTTPException(status_code=403, detail="Your account does not have access to this")
    people = directory.apply(_people(db), f)
    contacts = directory.contacts_by_application(db, [p["application_ids"][0] for p in people
                                                       if p["application_ids"]])
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(_CSV_COLUMNS)
    for p in people:
        row = {**p, **contacts.get(p["application_ids"][0] if p["application_ids"] else None, {})}
        writer.writerow([_csv_cell(row.get(c)) for c in _CSV_COLUMNS])
    return Response(content=out.getvalue(), media_type="text/csv", headers={
        "Content-Disposition": 'attachment; filename="athletes.csv"', "Cache-Control": "no-store"})


def _history(db: Session, person: dict) -> list[HistoryPoint]:
    points: list[HistoryPoint] = []
    if person["athlete_ids"]:
        for s in (db.query(AthleteSnapshot).filter(AthleteSnapshot.athlete_id.in_(person["athlete_ids"]))
                  .order_by(AthleteSnapshot.pulled_at.desc()).limit(500)):
            points.append(HistoryPoint(pulled_at=s.pulled_at, ig_followers=s.ig_followers,
                                       tiktok_followers=s.tiktok_followers, youtube_subscribers=None,
                                       source="roster"))
    if person["ambassador_ids"]:
        for s in (db.query(AmbassadorSnapshot)
                  .filter(AmbassadorSnapshot.ambassador_id.in_(person["ambassador_ids"]))
                  .order_by(AmbassadorSnapshot.pulled_at.desc()).limit(500)):
            points.append(HistoryPoint(
                pulled_at=s.pulled_at, ig_followers=s.followers, tiktok_followers=s.tiktok_followers,
                youtube_subscribers=s.youtube_subscribers,
                source="reported" if s.source == "reported" else "ambassador"))
    points.sort(key=lambda h: h.pulled_at.timestamp() if h.pulled_at else 0, reverse=True)
    return points


def _posts(db: Session, person: dict) -> list[PostOut]:
    """Their NIL TV network posts: stamped with one of their ambassador ids,
    else posted from their Instagram handle."""
    conds = []
    if person["ambassador_ids"]:
        conds.append(NiltvNetworkPost.ambassador_id.in_(person["ambassador_ids"]))
    if person["ig_handle"]:
        conds.append(func.lower(NiltvNetworkPost.account_username) == person["ig_handle"])
    if not conds:
        return []
    rows = (db.query(NiltvNetworkPost).filter(or_(*conds))
            .order_by(NiltvNetworkPost.publish_time.desc().nullslast()).limit(POSTS_LIMIT).all())
    return [PostOut(
        post_id=r.post_id, account_username=r.account_username, description=r.description,
        publish_time=r.publish_time, permalink=r.permalink, post_type=r.post_type,
        media_url=r.media_url, thumbnail_url=r.thumbnail_url, views=r.views, likes=r.likes,
        comments=r.comments, shares=r.shares, saves=r.saves,
    ) for r in rows]


class RadarPerson(BaseModel):
    handle: str
    display_name: Optional[str]
    collab_count: int
    first_collab: Optional[datetime]
    last_collab: Optional[datetime]
    channels: list[str]
    latest_permalink: Optional[str]
    profile_pic_url: Optional[str]
    campus: Optional[str]
    school: Optional[str]
    sport: Optional[str]
    followers: Optional[int]


class RadarOut(BaseModel):
    since: date
    total: int
    items: list[RadarPerson]


@router.get("/radar", response_model=RadarOut)
def get_radar(
    since: date = Query(athlete_radar.DEFAULT_SINCE.date(), description="first collab day counted (UTC)"),
    db: Session = Depends(get_db),
):
    """Athletes who collabbed with @niltv or a campus channel since ``since``
    but are not in the registry and have not applied. Latest collab first."""
    items = athlete_radar.radar(db, datetime.combine(since, time.min, tzinfo=timezone.utc))
    return RadarOut(since=since, total=len(items), items=[RadarPerson(**r) for r in items])


class WebsiteAthlete(BaseModel):
    """The website build reads these fields by name: do not rename them."""
    key: str
    display_name: Optional[str]
    ig_handle: str
    other_handles: list[str]
    school: Optional[str]
    sport: Optional[str]
    year: Optional[str]
    campus: Optional[str]
    profile_pic_url: Optional[str]
    announced_at: Optional[datetime]
    followers: Optional[int]


class WebsiteOut(BaseModel):
    generated_at: datetime
    athletes: list[WebsiteAthlete]


@router.get("/website", response_model=WebsiteOut)
def get_website_list(request: Request, db: Session = Depends(get_db)):
    """The niltv.com athletes list (directory.on_website). Service key or
    admin only."""
    if not is_admin(request):
        raise HTTPException(status_code=403, detail="Your account does not have access to this")
    athletes = directory.website_athletes(directory.build_directory(db))
    return WebsiteOut(generated_at=datetime.now(tz=timezone.utc),
                      athletes=[WebsiteAthlete(**a) for a in athletes])


class WebsiteSwitchIn(BaseModel):
    # true = always listed, false = never listed, null = automatic
    show_on_website: Optional[bool]


@router.post("/{key}/website", response_model=PersonOut)
def set_website(key: str, payload: WebsiteSwitchIn, request: Request, db: Session = Depends(get_db)):
    """Set the niltv.com switch on the person's registry row. Admin only (a
    POST, so accounts.allowed already refuses other roles)."""
    if not is_admin(request):
        raise HTTPException(status_code=403, detail="Your account does not have access to this")
    person = directory.resolve_key(directory.build_directory(db), key)
    if person is None or not directory.is_niltv_athlete(person) or not person["ambassador_ids"]:
        raise HTTPException(status_code=404, detail="Athlete not found")
    row = db.query(Ambassador).filter(Ambassador.id == person["ambassador_ids"][0]).one()
    row.show_on_website = payload.show_on_website
    row.updated_at = datetime.now(tz=timezone.utc)
    db.commit()
    person = directory.resolve_key(directory.build_directory(db), key)
    return person_out(person, True)


@router.get("/{key}", response_model=PersonDetailOut)
def get_person(key: str, request: Request, db: Session = Depends(get_db)):
    admin = is_admin(request)
    person = directory.resolve_key(directory.build_directory(db), key)
    # Only NIL TV athletes have a page (an old applicant key that now resolves
    # to a confirmed ambassador still works).
    if person is None or not directory.is_niltv_athlete(person):
        raise HTTPException(status_code=404, detail="Athlete not found")
    clips_total, clips = clips_for_handles(db, person["ig_handles"])
    detail = PersonDetailOut(person=person_out(person, admin), history=_history(db, person),
                             posts=_posts(db, person), clips=clips, clips_total=clips_total)
    if admin:
        detail.applications = [ApplicationPrivateOut(**a) for a in directory.private_details(db, person)]
    return detail
