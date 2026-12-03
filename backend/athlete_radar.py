"""Radar: athletes who collabbed with NIL TV but are not NIL TV athletes and
have not applied.

A collab is a niltv_network_posts row carried by @niltv or a campus channel
(collab_accounts names our account keys; a campus channel is a
brand_accounts row with a campus). The poster (account_username) is on the
radar when:

  * the handle is not in the registry (the ambassadors table): not a current,
    alternate or previous handle of any row, whatever its status, so a
    candidate waiting for review or a row staff removed is not shown again;
  * no application names it (applications.instagram, normalized, any status);
  * it is not one of our own accounts (owned_usernames: brand accounts and
    the .env account list).

School and campus come from the campus channels that carried their posts
(most posts wins); sport and school come from the Duke roster when the
handle is on it, with the roster's measured follower count. No table holds
profile photos for people outside the registry, so profile_pic_url stays
null until one does (the page hides the column while it is empty).
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.athlete_directory import normalize_handle
from backend.jobs.ambassadors import owned_usernames, split_handles
from backend.models import Ambassador, Application, Athlete, BrandAccount, NiltvNetworkPost

DEFAULT_SINCE = datetime(2026, 10, 1, tzinfo=timezone.utc)
MAIN_ACCOUNT = "niltv"

# Display names for the campus keys on brand_accounts.campus. A key missing
# here is shown as is.
CAMPUS_SCHOOL_NAMES = {
    "arizona-state": "Arizona State",
    "baylor": "Baylor",
    "duke": "Duke",
    "mississippi-state": "Mississippi State",
    "nc-state": "NC State",
    "notre-dame": "Notre Dame",
    "stanford": "Stanford",
    "syracuse": "Syracuse",
    "texas-am": "Texas A&M",
    "unc": "UNC",
    "vanderbilt": "Vanderbilt",
}


def known_handles(db: Session) -> set[str]:
    """Every handle the registry or an application already accounts for."""
    known: set[str] = set()
    for ig, previous, other in db.query(Ambassador.ig_username, Ambassador.previous_usernames,
                                        Ambassador.other_usernames):
        known.update(h for h in (normalize_handle(ig), *split_handles(previous), *split_handles(other)) if h)
    for (instagram,) in db.query(Application.instagram):
        h = normalize_handle(instagram)
        if h:
            known.add(h)
    return known


def _channels(db: Session) -> tuple[dict[str, str], dict[str, str]]:
    """(account key -> campus) for campus channels, and (account key -> label)
    for every channel the radar reads."""
    campus_of: dict[str, str] = {}
    label: dict[str, str] = {MAIN_ACCOUNT: "@niltv"}
    for account, username, campus in db.query(BrandAccount.account, BrandAccount.username, BrandAccount.campus):
        key = (account or "").strip().lower()
        if not key:
            continue
        if campus:
            campus_of[key] = campus
            label[key] = f"@{(username or account).lstrip('@')}"
    return campus_of, label


def radar(db: Session, since: datetime = DEFAULT_SINCE) -> list[dict]:
    """Radar people, most recent collab first."""
    if since.tzinfo is None:
        since = since.replace(tzinfo=timezone.utc)
    campus_of, label = _channels(db)
    ours = set(label)
    excluded = known_handles(db) | owned_usernames(db)

    rows = db.execute(
        select(NiltvNetworkPost.account_username, NiltvNetworkPost.account_name,
               NiltvNetworkPost.collab_accounts, NiltvNetworkPost.publish_time, NiltvNetworkPost.permalink)
        .where(NiltvNetworkPost.account_username.isnot(None), NiltvNetworkPost.publish_time >= since)
        .order_by(NiltvNetworkPost.publish_time.desc())
    ).all()

    people: dict[str, dict] = {}
    for username, account_name, collab_accounts, published, permalink in rows:
        handle = normalize_handle(username)
        if not handle or handle in excluded:
            continue
        carriers = [a.strip().lower() for a in (collab_accounts or "").split(",") if a.strip()]
        carriers = [a for a in carriers if a in ours]
        if not carriers:
            continue
        p = people.get(handle)
        if p is None:
            # Rows arrive newest first: the first one is the latest post.
            p = people[handle] = {
                "handle": handle, "name": (account_name or "").strip() or None,
                "collabs": 0, "first_collab": published, "last_collab": published,
                "latest_permalink": permalink, "channels": Counter(), "campuses": Counter(),
            }
        p["collabs"] += 1
        p["first_collab"] = published
        if not p["latest_permalink"] and permalink:
            p["latest_permalink"] = permalink
        if not p["name"] and account_name:
            p["name"] = account_name.strip() or None
        for a in carriers:
            p["channels"][a] += 1
            if a in campus_of:
                p["campuses"][campus_of[a]] += 1

    roster = {}
    if people:
        for ig, name, sport, followers in db.execute(
                select(func.lower(Athlete.ig_handle), Athlete.name, Athlete.sport, Athlete.cached_ig_followers)
                .where(func.lower(Athlete.ig_handle).in_(list(people)))):
            roster[ig] = (name, sport, followers)

    out = []
    for handle, p in people.items():
        campus = _top(p["campuses"])
        on_roster = roster.get(handle)
        out.append({
            "handle": handle,
            "display_name": (on_roster[0] if on_roster else None) or p["name"],
            "collab_count": p["collabs"],
            "first_collab": p["first_collab"],
            "last_collab": p["last_collab"],
            "channels": [label[a] for a in sorted(p["channels"], key=lambda a: (-p["channels"][a], a))],
            "latest_permalink": p["latest_permalink"],
            "profile_pic_url": None,
            "campus": campus,
            "school": ("Duke" if on_roster else None) or (CAMPUS_SCHOOL_NAMES.get(campus, campus) if campus else None),
            "sport": on_roster[1] if on_roster else None,
            "followers": on_roster[2] if on_roster else None,
        })
    out.sort(key=lambda r: (-_ts(r["last_collab"]), r["handle"]))
    return out


def _top(counts: Counter) -> Optional[str]:
    if not counts:
        return None
    best = max(counts.values())
    return sorted(k for k, n in counts.items() if n == best)[0]


def _ts(v: Optional[datetime]) -> float:
    return v.timestamp() if v else float("-inf")
