"""
NIL TV athlete passes: welcome-post discovery, collab attribution, campus inference.

The program used to be called "ambassadors"; the table, model and API keep
that name so the app's roster import keeps working. NIL TV athletes enter the
registry three ways:
  1. The welcome parser scans @niltv brand_posts captions for announcements
     (is_announcement): the older "welcome our new ambassador @x" posts and,
     since Oct 2026, "Welcome to the NILTV athlete family, @x" style posts.
     Exactly one external @mention auto-confirms. Two mentions in a caption
     that reads as one person ("Making it official with @a @b") confirm ONE
     row, the first handle as ig_username and the second stored as an
     alternate account (other_usernames). Anything else with mentions
     creates status='candidate' rows for review.
  2. An approved application creates or links a confirmed row
     (backend/onboarding/pipeline.py link_registry).
  3. The admin endpoints (backend/routers/ambassadors.py) add, confirm,
     remove, or edit rows by hand. status='removed' is final for ingest —
     the parser never resurrects a removed row.

The attribution pass stamps ambassador_id onto niltv_network_posts by
matching the post's account_username (the original poster, captured inline
by the collab fetch) against the registry's current and alternate handles.
Campus is then inferred from which of OUR channels carried the post
(collab_accounts -> brand_accounts.campus); a manually set campus always wins.

Every entry point used by the cron jobs is wrapped by run_ambassador_passes /
run_welcome_scan, which catch and log instead of raising — media and
thumbnail ingestion for the app must never be interrupted by ambassador
bookkeeping.

All scans are full-table and idempotent: re-running is always safe, there is
no incremental state to lose. The welcome scan reads every stored caption of
the announce accounts on every run, so a new phrasing rule applies to the
whole history on the next run.
"""

import logging
import random
import re
import time
from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.models import (
    Ambassador,
    AmbassadorSnapshot,
    Application,
    BrandAccount,
    BrandPost,
    NiltvNetworkPost,
)

logger = logging.getLogger(__name__)

# Re-check inaccessible (personal) accounts after 7 days — same convention
# as the athlete pull; they may switch to a Business/Creator account.
RECHECK_DAYS = 7

# Accounts whose posts are scanned for welcome announcements. Campus channels
# can be added here once they start announcing their own ambassadors.
ANNOUNCE_ACCOUNTS = ("niltv",)

# "welcome ... ambassador" in either order, up to 80 chars apart — covers
# "Welcome our newest NILTV ambassador @x" as well as "Our new ambassador
# @x — welcome to the family". Deliberately requires both words: a caption
# that merely says "welcome" (game hype) or "ambassador" (bio credit) alone
# never matches.
WELCOME_RE = re.compile(
    r"welcom\w*\b.{0,80}?\bambassador|ambassador\w*\b.{0,80}?\bwelcom",
    re.IGNORECASE | re.DOTALL,
)

# NIL TV athlete phrasing (Oct 2026 on): "the NILTV athlete family", "our
# newest NILTV athlete", "welcome ... NIL TV athlete". NILTV, NIL TV and
# NIL-TV all count. The lookaheads keep "NIL TV Athlete Summit" (an event) out.
_NILTV = r"nil[\s-]?tv(?:['’]s)?"
ATHLETE_RE = re.compile(
    r"\bathletes?\s+family\b"
    rf"|\bnew(?:est)?\s+(?:member\s+of\s+(?:our|the)\s+)?{_NILTV}\s+athletes?\b(?!\s+summit)"
    rf"|welcom\w*\b.{{0,80}}?\b{_NILTV}\s+athletes?\b(?!\s+summit)",
    re.IGNORECASE | re.DOTALL,
)
# Athlete phrasing must also read as an announcement: "Happy holidays from the
# NILTV athlete family" is not one.
ANNOUNCE_CUE_RE = re.compile(
    r"welcom|\bnew(?:est)?\b|\bofficial\b|\bjoin(?:s|ed|ing)?\b|\bgot\s+bigger\b|\bmeet\b",
    re.IGNORECASE,
)
# Posts about the athlete summit are never announcements by the athlete
# phrasing, whatever else they say.
SUMMIT_RE = re.compile(r"\bsummit\b", re.IGNORECASE)

# Plural phrasing: the mentions are several people.
PLURAL_RE = re.compile(
    r"\b(?:athletes|ambassadors|members|additions|newcomers)\b"
    r"|@[A-Za-z0-9._]+\s*(?:,|&|\band\b)\s*@",
    re.IGNORECASE,
)
# Singular phrasing: the caption announces one person.
SINGULAR_RE = re.compile(
    r"\bnewest\s+member\b|\bmaking\s+it\s+official\s+with\b"
    rf"|\b(?:our|a|the)\s+new(?:est)?\s+(?:{_NILTV}\s+)?(?:athlete|ambassador)\b(?!s)"
    r"|\b(?:athlete|ambassador)\s+is\s+official\b",
    re.IGNORECASE,
)


def is_announcement(caption: str | None) -> bool:
    """A welcome post for one or more new NIL TV athletes: the older
    ambassador phrasing, or the athlete phrasing plus an announcement cue."""
    text = caption or ""
    if WELCOME_RE.search(text):
        return True
    return bool(ATHLETE_RE.search(text) and ANNOUNCE_CUE_RE.search(text)
                and not SUMMIT_RE.search(text))


def reads_as_one_person(caption: str | None, mentions: list[str]) -> bool:
    """Two handles, one person: the caption is singular ("Making it official
    with @a @b", "our newest NILTV athlete") and nothing in it is plural
    ("athletes", "@a and @b"). Two handles side by side alone are not enough:
    "Welcome @a @b" can be two people, so those stay candidates."""
    text = caption or ""
    return len(mentions) == 2 and not PLURAL_RE.search(text) and SINGULAR_RE.search(text) is not None


# IG usernames: letters, digits, underscore, period (max 30 chars). Trailing
# periods are sentence punctuation, not part of the handle.
MENTION_RE = re.compile(r"@([A-Za-z0-9._]{1,30})")


def normalize_username(handle: str | None) -> str:
    """Lowercased bare username: no @, no whitespace, no trailing periods."""
    if not handle:
        return ""
    return handle.strip().lstrip("@").rstrip(".").lower()


def extract_mentions(caption: str | None) -> list[str]:
    """Normalized @mentions in caption order, deduped."""
    if not caption:
        return []
    seen: set[str] = set()
    mentions: list[str] = []
    for m in MENTION_RE.findall(caption):
        handle = normalize_username(m)
        if handle and handle not in seen:
            seen.add(handle)
            mentions.append(handle)
    return mentions


def owned_usernames(db: Session) -> set[str]:
    """Handles that belong to US — never ambassador candidates. Union of the
    registry rows (account + username) and the legacy .env account names, so
    a welcome caption that also tags @niltv or a campus channel still counts
    as a single-mention announcement."""
    owned: set[str] = set()
    for row in db.query(BrandAccount.account, BrandAccount.username).all():
        for value in row:
            handle = normalize_username(value)
            if handle:
                owned.add(handle)
    try:
        for target in get_settings().brand_ig_targets():
            handle = normalize_username(target.get("account"))
            if handle:
                owned.add(handle)
    except Exception as e:  # settings should never break a scan
        logger.warning(f"Could not read env brand targets for owned-handle set: {e}")
    return owned


def split_handles(text: str | None) -> list[str]:
    """A comma list column (previous_usernames, other_usernames) as
    normalized handles, in order, deduped."""
    out: list[str] = []
    for part in (text or "").split(","):
        handle = normalize_username(part)
        if handle and handle not in out:
            out.append(handle)
    return out


def add_other_usernames(row: Ambassador, handles) -> bool:
    """Add alternate handles to a row (never its own current handle).
    Returns True when the column changed."""
    current = split_handles(row.other_usernames)
    merged = list(current)
    for handle in handles:
        handle = normalize_username(handle)
        if handle and handle != row.ig_username and handle not in merged:
            merged.append(handle)
    if merged == current:
        return False
    row.other_usernames = ",".join(merged)
    return True


def find_by_handle(db: Session, handle: str) -> Ambassador | None:
    """The registry row for a handle: a live row whose current or alternate
    handle it is, else the row (possibly removed) that holds it as its
    current handle, else None."""
    row = db.query(Ambassador).filter(Ambassador.ig_username == handle).first()
    if row is not None and row.status != "removed":
        return row
    for alt in (db.query(Ambassador)
                .filter(Ambassador.status != "removed", Ambassador.other_usernames.isnot(None))
                .order_by(Ambassador.id)):
        if handle in split_handles(alt.other_usernames):
            return alt
    return row


def _upsert_ambassador(
    db: Session,
    username: str,
    status: str,
    post: BrandPost,
    counts: Counter,
    aliases: tuple[str, ...] = (),
) -> None:
    """Create or promote one registry row from a welcome announcement.
    ``aliases`` are the same person's other accounts named in the post."""
    now = datetime.now(tz=timezone.utc)
    existing = find_by_handle(db, username)

    if existing is None:
        row = Ambassador(
            ig_username=username,
            status=status,
            source="welcome_post",
            welcome_post_id=post.ig_post_id,
            announced_at=post.posted_at,
        )
        add_other_usernames(row, aliases)
        db.add(row)
        counts["created_confirmed" if status == "confirmed" else "created_candidates"] += 1
        _retire_alias_candidates(db, row, aliases, post, counts)
        return

    if existing.status == "removed":
        # Admin removal is final for ingest; only the admin page re-adds.
        counts["skipped_removed"] += 1
        return

    changed = False
    if existing.status == "candidate" and status == "confirmed":
        # A clean single-person announcement settles an earlier ambiguous one.
        existing.status = "confirmed"
        counts["promoted"] += 1
        changed = True
    if not existing.welcome_post_id:
        existing.welcome_post_id = post.ig_post_id
        existing.announced_at = post.posted_at
        existing.source = existing.source or "welcome_post"
        changed = True
    if add_other_usernames(existing, aliases):
        counts["aliases_added"] += 1
        changed = True
    if changed:
        existing.updated_at = now
    _retire_alias_candidates(db, existing, aliases, post, counts)


def _retire_alias_candidates(db: Session, main: Ambassador, aliases, post: BrandPost,
                             counts: Counter) -> None:
    """A post now read as one person may have made a candidate row for the
    second handle on an earlier run. Retire that candidate (only one this
    post created and nobody reviewed); a confirmed or hand-added row stays."""
    for alias in aliases:
        row = db.query(Ambassador).filter(Ambassador.ig_username == alias).first()
        if (row is None or row is main or row.status != "candidate"
                or row.welcome_post_id != post.ig_post_id):
            continue
        row.status = "removed"
        row.notes = ((row.notes + "\n") if row.notes else "") + \
            f"Alternate account of @{main.ig_username}, folded into that record by the welcome scan."
        row.updated_at = datetime.now(tz=timezone.utc)
        counts["alias_candidates_retired"] += 1


def scan_welcome_posts(db: Session, accounts: tuple[str, ...] = ANNOUNCE_ACCOUNTS) -> dict:
    """Scan announce-account captions for welcome posts and upsert registry rows.

    Exactly one external mention -> confirmed. Two mentions in a caption that
    reads as one person -> one confirmed row, the second handle stored as an
    alternate account. Otherwise several mentions -> each becomes a candidate
    for the admin queue; zero -> logged, nothing created. Full rescan every
    run — upserts make it idempotent, a night where the parser was broken
    self-heals on the next one, and a new phrasing rule reaches every stored
    caption. The known alternate accounts (KNOWN_ALIASES) are linked last.
    """
    counts: Counter = Counter()
    owned = owned_usernames(db)

    posts = (
        db.query(BrandPost)
        .filter(BrandPost.account.in_(accounts), BrandPost.caption.isnot(None))
        .order_by(BrandPost.posted_at.asc().nullslast())
        .all()
    )

    for post in posts:
        if not is_announcement(post.caption):
            continue
        counts["welcome_posts"] += 1
        mentions = [m for m in extract_mentions(post.caption) if m not in owned]

        if not mentions:
            counts["no_mention"] += 1
            logger.warning(
                f"Welcome post {post.ig_post_id} has no external @mention — "
                f"needs a manual add: {(post.caption or '')[:80]!r}"
            )
            continue

        if len(mentions) == 1:
            _upsert_ambassador(db, mentions[0], "confirmed", post, counts)
        elif reads_as_one_person(post.caption, mentions):
            counts["one_person_two_handles"] += 1
            _upsert_ambassador(db, mentions[0], "confirmed", post, counts, aliases=tuple(mentions[1:]))
        else:
            for username in mentions:
                _upsert_ambassador(db, username, "candidate", post, counts)

    db.commit()
    linked = link_known_aliases(db)
    if linked:
        counts["known_aliases_linked"] += linked
    if counts:
        logger.info(f"Welcome scan: {dict(counts)}")
    return dict(counts)


# Second accounts of one person, confirmed by staff: (main handle, other handle).
# link_known_aliases folds them into one registry row on every welcome scan,
# which is idempotent, so this is the one-time data step and also covers rows
# that only appear later (an announcement the new phrasing rules now read).
KNOWN_ALIASES: tuple[tuple[str, str], ...] = (
    ("0taifo", "otaifobalanced"),
    ("eliana_geva", "eliana.geva"),
    ("kyleianderson_", "kylei.jumps"),
)


def link_known_aliases(db: Session, pairs: tuple[tuple[str, str], ...] = KNOWN_ALIASES) -> int:
    """Make each pair one person. The row to keep is the confirmed one, then
    the one holding the main handle, then the oldest. Every other live row
    holding either handle is folded in: its collab posts and applications
    move to the kept row, fields the kept row lacks are copied, and it is
    marked removed with a note. Returns the number of rows changed; 0 on a
    second run."""
    changed = 0
    now = datetime.now(tz=timezone.utc)
    for main_handle, other_handle in pairs:
        handles = {normalize_username(main_handle), normalize_username(other_handle)}
        rows = [r for r in db.query(Ambassador).filter(Ambassador.status != "removed").order_by(Ambassador.id)
                if r.ig_username in handles or handles & set(split_handles(r.other_usernames))]
        if not rows:
            continue
        rows.sort(key=lambda r: (r.status != "confirmed", r.ig_username != main_handle, r.id))
        keep, folded = rows[0], rows[1:]
        touched = add_other_usernames(keep, handles)
        for row in folded:
            add_other_usernames(keep, [row.ig_username, *split_handles(row.other_usernames)])
            for name in ("display_name", "school", "sport", "year", "gender", "cohort",
                         "profile_pic_url", "website", "athlete_id"):
                if getattr(keep, name) is None and getattr(row, name) is not None:
                    setattr(keep, name, getattr(row, name))
            if keep.campus is None and row.campus is not None:
                keep.campus, keep.campus_source = row.campus, row.campus_source
            if row.announced_at and (keep.announced_at is None or row.announced_at < keep.announced_at):
                keep.announced_at, keep.welcome_post_id = row.announced_at, row.welcome_post_id
            if row.show_on_website is not None and keep.show_on_website is None:
                keep.show_on_website = row.show_on_website
            db.query(NiltvNetworkPost).filter(NiltvNetworkPost.ambassador_id == row.id) \
                .update({NiltvNetworkPost.ambassador_id: keep.id}, synchronize_session=False)
            db.query(Application).filter(Application.ambassador_id == row.id) \
                .update({Application.ambassador_id: keep.id}, synchronize_session=False)
            row.status = "removed"
            row.notes = ((row.notes + "\n") if row.notes else "") + \
                f"Alternate account of @{keep.ig_username}, folded into registry row {keep.id}."
            row.updated_at = now
            touched = True
        if touched:
            keep.updated_at = now
            changed += 1 + len(folded)
    db.commit()
    if changed:
        logger.info(f"Known alternate accounts: {changed} registry rows linked")
    return changed


def registry_handles(rows) -> dict[str, int]:
    """Handle -> registry row id over current and alternate handles. A
    current handle wins over another row's alternate one."""
    out: dict[str, int] = {}
    rows = list(rows)
    for a in rows:
        if a.ig_username:
            out.setdefault(normalize_username(a.ig_username), a.id)
    for a in rows:
        for handle in split_handles(a.other_usernames):
            out.setdefault(handle, a.id)
    return out


def attribute_posts(db: Session) -> int:
    """Stamp ambassador_id on unattributed network posts.

    Matches lowercased account_username against the current and alternate
    handles of non-removed rows. Already-attributed posts are left alone, so
    a handle rename never re-writes history. Returns the number of rows
    stamped.
    """
    registry = registry_handles(db.query(Ambassador).filter(Ambassador.status != "removed").all())
    if not registry:
        return 0

    stamped = 0
    for model in (NiltvNetworkPost,):
        rows = (
            db.query(model)
            .filter(model.ambassador_id.is_(None), model.account_username.isnot(None))
            .all()
        )
        for row in rows:
            ambassador_id = registry.get(normalize_username(row.account_username))
            if ambassador_id is not None:
                row.ambassador_id = ambassador_id
                stamped += 1

    db.commit()
    if stamped:
        logger.info(f"Attribution: stamped ambassador_id on {stamped} network posts")
    return stamped


# School names as they appear on the Campus Ambassadors sheet (free text,
# typed by the athletes) -> brand_accounts.campus keys. Lowercased substring
# match; only campuses that exist in the registry are ever assigned, so an
# entry here for a node that has no channel yet is inert until the channel
# is onboarded with that campus key.
CAMPUS_SCHOOL_ALIASES: dict[str, tuple[str, ...]] = {
    "arizona-state": ("arizona state",),
    "baylor": ("baylor",),
    "duke": ("duke",),
    "mississippi-state": ("mississippi state",),
    "nc-state": ("nc state", "north carolina state"),
    "notre-dame": ("notre dame",),
    "stanford": ("stanford",),
    "syracuse": ("syracuse",),
    "texas-am": ("texas a&m", "texas university a&m", "texas a & m", "texas am"),
    "unc": ("unc chapel hill", "unc-chapel hill", "north carolina at chapel hill", "unc chapel-hill"),
    "vanderbilt": ("vanderbilt",),
}


def campus_from_school(school: str | None, known_campuses: set[str]) -> str | None:
    """Map a sheet-style school name onto one of OUR campus nodes, or None.
    'University of Louisville' -> None (no channel); 'Baylor University' -> 'baylor'."""
    text = (school or "").strip().lower()
    if not text:
        return None
    for campus, aliases in CAMPUS_SCHOOL_ALIASES.items():
        if campus in known_campuses and any(alias in text for alias in aliases):
            return campus
    return None


def infer_campuses(db: Session) -> int:
    """Fill in campus for ambassadors that lack one.

    First from their posts: the carrying channels live in collab_accounts (our
    account names) and map to brand_accounts.campus; most-frequent campus wins,
    alphabetical on ties for determinism. An ambassador with no carried posts
    (most of the roster: the sheet import fills `school` but only ~1 in 4 sits
    at a school with a channel) falls back to the school name via
    CAMPUS_SCHOOL_ALIASES. Rows with campus_source='manual' are never touched,
    and inference never overwrites an existing campus. Returns rows updated.
    """
    account_campus = {
        normalize_username(acct): campus
        for acct, campus in db.query(BrandAccount.account, BrandAccount.campus).all()
        if campus
    }
    if not account_campus:
        return 0
    known_campuses = set(account_campus.values())

    pending = (
        db.query(Ambassador)
        .filter(
            Ambassador.campus.is_(None),
            Ambassador.campus_source == "inferred",
            Ambassador.status != "removed",
        )
        .all()
    )
    if not pending:
        return 0

    now = datetime.now(tz=timezone.utc)
    updated = 0
    for ambassador in pending:
        votes: Counter = Counter()
        posts = (
            db.query(NiltvNetworkPost.collab_accounts)
            .filter(NiltvNetworkPost.ambassador_id == ambassador.id)
            .all()
        )
        for (collab_accounts,) in posts:
            for account in (collab_accounts or "").split(","):
                campus = account_campus.get(normalize_username(account))
                if campus:
                    votes[campus] += 1
        if votes:
            top_count = max(votes.values())
            campus = sorted(c for c, n in votes.items() if n == top_count)[0]
        else:
            campus = campus_from_school(ambassador.school, known_campuses)
        if not campus:
            continue
        ambassador.campus = campus
        ambassador.updated_at = now
        updated += 1

    db.commit()
    if updated:
        logger.info(f"Campus inference: assigned campus to {updated} ambassadors")
    return updated


def enrich_profiles(db: Session) -> int:
    """Business Discovery profile pull for confirmed ambassadors.

    Profile fields ONLY (include_media=False) — an ambassador's own post
    history is deliberately never copied; only collab-with-us content is
    tracked, and that arrives via the network pull. Athlete-linked
    ambassadors are skipped: their trendline already comes from the athlete
    pipeline. Returns the number of snapshots written.
    """
    from backend.sources.instagram import REQUEST_INTERVAL, fetch_ig_profile

    pulled_at = datetime.now(tz=timezone.utc)
    targets = (
        db.query(Ambassador)
        .filter(
            Ambassador.status == "confirmed",
            Ambassador.active == True,  # noqa: E712
            Ambassador.athlete_id.is_(None),
            Ambassador.ig_username.isnot(None),  # sheet-only rows have no handle yet
        )
        .order_by(Ambassador.ig_username)
        .all()
    )

    written = 0
    for i, ambassador in enumerate(targets):
        if (
            ambassador.ig_accessible is False
            and ambassador.ig_checked_at is not None
            and (pulled_at - ambassador.ig_checked_at) < timedelta(days=RECHECK_DAYS)
        ):
            continue

        if written > 0:
            time.sleep(random.uniform(*REQUEST_INTERVAL))

        profile = fetch_ig_profile(ambassador.ig_username, include_media=False)
        ambassador.ig_checked_at = pulled_at
        ambassador.ig_accessible = profile.is_accessible
        if profile.ig_user_id and not ambassador.ig_user_id:
            ambassador.ig_user_id = profile.ig_user_id
        # Refresh CDN-expiring assets every pull; fill display_name only when
        # empty (the sheet name is authoritative once imported).
        if profile.profile_picture_url:
            ambassador.profile_pic_url = profile.profile_picture_url
        if profile.website:
            ambassador.website = profile.website
        if profile.name and not ambassador.display_name:
            ambassador.display_name = profile.name
        if profile.error:
            logger.warning(f"Ambassador @{ambassador.ig_username}: {profile.error[:80]}")

        # Snapshot even on error — keeps the timeline consistent (same
        # convention as athlete_snapshots).
        db.add(AmbassadorSnapshot(
            ambassador_id=ambassador.id,
            pulled_at=pulled_at,
            followers=profile.followers,
            post_count=profile.post_count,
            bio=profile.bio,
        ))
        written += 1

    db.commit()
    if targets:
        logger.info(f"Ambassador enrichment: {written} snapshots for {len(targets)} confirmed")
    return written


# ── Safe entry points for the cron jobs ─────────────────────────────────────
# These never raise: ambassador bookkeeping must not break media ingestion.

def run_welcome_scan(db: Session) -> dict:
    """Welcome parser, then the approved-application links, called at the end
    of run_brand_ig."""
    try:
        counts = scan_welcome_posts(db)
    except Exception:
        logger.exception("Welcome scan failed (media ingest unaffected)")
        db.rollback()
        counts = {}
    try:
        from backend.onboarding.pipeline import backfill_registry_links
        linked = backfill_registry_links(db)
        if linked:
            counts = {**counts, "applications_linked": linked}
    except Exception:
        logger.exception("Application registry links failed (media ingest unaffected)")
        db.rollback()
    return counts


def run_ambassador_passes(db: Session) -> int:
    """Attribution + campus inference + cache, called after the network upsert."""
    try:
        stamped = attribute_posts(db)
        infer_campuses(db)
        from backend.jobs.precompute import precompute_ambassador_cache
        precompute_ambassador_cache(db)
        return stamped
    except Exception:
        logger.exception("Ambassador attribution failed (media ingest unaffected)")
        db.rollback()
        return 0


def run_ambassador_enrichment(db: Session) -> int:
    """Profile enrichment + cache, called at the end of run_instagram."""
    try:
        written = enrich_profiles(db)
        from backend.jobs.precompute import precompute_ambassador_cache
        precompute_ambassador_cache(db)
        return written
    except Exception:
        logger.exception("Ambassador enrichment failed (athlete ingest unaffected)")
        db.rollback()
        return 0
