from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.auth import require_api_key
from backend.config import get_settings
from backend.onboarding import vote_outbox
from backend.response_cache import CacheHit, PerfMiddleware, cache_hit_handler

from backend.routers import athletes, snapshots, posts, zoomph, web_analytics, trueblue, reports, brand, ambassadors, network_screen, campus_channels, applications, community_star, community_star_voting, users, youtube, athlete_directory, library

# The interactive docs and OpenAPI schema expose the full route map and auth
# model, so they are served outside production only.
_public_docs = get_settings().environment != "production"


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Community Star vote mail. Dev has no crontab, so this lives with the app.
    vote_outbox.start()
    yield
    vote_outbox.stop()


app = FastAPI(
    lifespan=lifespan,
    title="NILTV Dashboard API",
    version="1.0.0",
    docs_url="/docs" if _public_docs else None,
    redoc_url="/redoc" if _public_docs else None,
    openapi_url="/openapi.json" if _public_docs else None,
)

# The public signup form on niltv.com posts to /api/applications/ from the
# browser, so the site origins are allowed too. Every other route still needs
# X-API-Key, which the site never has.
_public_origins = [o.strip() for o in get_settings().public_cors_origins.split(",") if o.strip()]
# Outside production a developer's Next.js dev server (localhost:3000) and the
# dev Amplify branch may call the API directly from the browser.
_dev_origins = [] if get_settings().is_production else [
    "http://localhost:3000", "http://127.0.0.1:3000",
    "https://dashboard-dev.niltv.com", "https://dashboard-dev.truebluetv.com",
]
# The dashboard moved to dashboard.niltv.com; the truebluetv.com host stays
# listed until it is retired.
_dashboard_origins = ["https://dashboard.niltv.com", "https://dashboard.truebluetv.com"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=[*_dashboard_origins, *_public_origins, *_dev_origins],
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

# Outermost: times every request and stores/clears the analytics response
# cache (backend/response_cache.py). A cache hit ends the request through
# cache_hit_handler after the auth dependency has passed.
app.add_middleware(PerfMiddleware)
app.add_exception_handler(CacheHit, cache_hit_handler)

app.include_router(athletes.router, prefix="/api/athletes", tags=["athletes"])
app.include_router(snapshots.router, prefix="/api/snapshots", tags=["snapshots"])
app.include_router(posts.router, prefix="/api/posts", tags=["posts"])
app.include_router(zoomph.router, prefix="/api/zoomph", tags=["zoomph"])
app.include_router(web_analytics.router, prefix="/api/web-analytics", tags=["web-analytics"])
app.include_router(trueblue.router, prefix="/api/trueblue", tags=["trueblue"])
app.include_router(reports.router, prefix="/api/reports", tags=["reports"])
app.include_router(brand.router, prefix="/api/brand", tags=["brand"])
app.include_router(ambassadors.router, prefix="/api/ambassadors", tags=["ambassadors"])
app.include_router(athlete_directory.router, prefix="/api/athlete-directory", tags=["athlete-directory"])
app.include_router(network_screen.router, prefix="/api/network-screen", tags=["network-screen"])
app.include_router(campus_channels.router, prefix="/api/campus-channels", tags=["campus-channels"])
app.include_router(youtube.router, prefix="/api/youtube", tags=["youtube"])
# Public first: /webhooks/... must win over the admin /{application_id} routes.
app.include_router(applications.public_router, prefix="/api/applications", tags=["applications"])
app.include_router(applications.router, prefix="/api/applications", tags=["applications"])
# The niltv.com/communitystar form posts here (public), staff read it (key).
app.include_router(community_star.public_router, prefix="/api/community-star", tags=["community-star"])
app.include_router(community_star.router, prefix="/api/community-star", tags=["community-star"])
app.include_router(community_star_voting.public_router, prefix="/api/community-star", tags=["community-star"])
app.include_router(community_star_voting.router, prefix="/api/community-star", tags=["community-star"])
# The app's ingest Lambda posts its content snapshot to /api/library/sync (key, no account).
app.include_router(library.router, prefix="/api/library", tags=["library"])
app.include_router(users.auth_router, prefix="/api/auth", tags=["auth"])
app.include_router(users.router, prefix="/api/users", tags=["users"])


@app.get("/api/health")
def health():
    s = get_settings()
    return {"status": "ok", "environment": s.environment, "auth": "disabled" if s.auth_disabled else "api-key"}


@app.get("/api/health/auth", dependencies=[Depends(require_api_key)])
def health_auth():
    """Same as /api/health but behind the key. The dashboard's own /api/health
    calls this with the key baked into its build, so a deploy whose key does
    not match this service shows up as unhealthy instead of as a 500 on every
    page."""
    return {"status": "ok", "environment": get_settings().environment, "auth": "ok"}
