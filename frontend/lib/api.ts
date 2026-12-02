import type {
  Athlete, Snapshot, Post, ZoomphPost, ZoomphSummary, ZoomphDailyImpressions,
  BrandSnapshot, BrandPost, BrandSummary,
  NiltvNetworkPost, NiltvNetworkSummary,
  TrueBlueSnapshot, TrueBluePost, TrueBlueSummary,
  TrueBlueNetworkSummary, TrueBlueTopAccount, TrueBlueNetworkPost, NetworkMetricsOverTime,
  GA4Snapshot, GSCDailyTotal, GSCQuerySnapshot, GSCPageSnapshot,
  GA4Summary, GSCSummary,
  LibraryPage, LibraryFacets, LibraryStatus,
} from "./types";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";

import { BACKEND_URL as BASE } from "./serverEnv";
import { backendHeaders, getSession, SESSION_COOKIE } from "./session";

/** The account viewing this page (server components only). */
export async function viewerSession() {
  const jar = await cookies();
  return getSession(jar.get(SESSION_COOKIE)?.value);
}

/**
 * Backend headers for the account viewing this page (X-API-Key + X-Dashboard-User).
 * No session means no backend call at all: without the account header the
 * backend would treat the request as a full-access service caller, so the
 * page goes to the login screen instead (the middleware normally does this
 * first; this is the second lock).
 */
async function viewerHeaders(): Promise<Record<string, string>> {
  const session = await viewerSession();
  if (!session) redirect("/login");
  return backendHeaders(session);
}

async function apiFetch<T>(path: string): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: await viewerHeaders(),
    // Never cached: a disabled or demoted account must see the change on its next page load.
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`API ${path} → ${res.status}`);
  return res.json() as Promise<T>;
}

export const getAthletes = () => apiFetch<Athlete[]>("/api/athletes/");
export const getAthlete = (id: number) => apiFetch<Athlete>(`/api/athletes/${id}`);
export const getSnapshots = (id: number) => apiFetch<Snapshot[]>(`/api/snapshots/athletes/${id}`);
export const getPosts = (id: number) => apiFetch<Post[]>(`/api/posts/athletes/${id}`);
export const getZoomphPosts = (limit = 200, author?: string) => {
  const params = new URLSearchParams({ limit: String(limit) });
  if (author) params.set("author", author);
  return apiFetch<ZoomphPost[]>(`/api/zoomph/?${params}`);
};
export const getZoomphSummary = (author?: string) => {
  const params = author ? `?author=${encodeURIComponent(author)}` : "";
  return apiFetch<ZoomphSummary[]>(`/api/zoomph/summary${params}`);
};
export const getZoomphImpressionsByDay = (author?: string, startDate?: string, endDate?: string) => {
  const params = new URLSearchParams();
  if (author) params.set("author", author);
  if (startDate) params.set("start_date", startDate);
  if (endDate) params.set("end_date", endDate);
  const qs = params.toString();
  return apiFetch<ZoomphDailyImpressions[]>(`/api/zoomph/impressions-by-day${qs ? `?${qs}` : ""}`);
};
export const getZoomphAuthors = () => apiFetch<string[]>("/api/zoomph/authors");

// Owned brand Instagram accounts (@niltv default, @nilstar, ...)
export const getBrandProfile = (account = "niltv") => apiFetch<BrandSnapshot | null>(`/api/brand/profile?account=${account}`);
export const getBrandSnapshots = (account = "niltv") => apiFetch<BrandSnapshot[]>(`/api/brand/snapshots?account=${account}`);
export const getBrandPosts = (limit = 200, account = "niltv") => apiFetch<BrandPost[]>(`/api/brand/posts?limit=${limit}&account=${account}`);
export const getBrandSummary = (account = "niltv") => apiFetch<BrandSummary>(`/api/brand/summary?account=${account}`);
export const getNiltvNetworkPosts = (limit = 500) => apiFetch<NiltvNetworkPost[]>(`/api/brand/network/posts?limit=${limit}`);
export const getNiltvNetworkSummary = () => apiFetch<NiltvNetworkSummary>("/api/brand/network/summary");

// Content library (fed by the app's ingest). qs = lib/library.ts libraryQuery().
export const getLibrary = (qs = "") => apiFetch<LibraryPage>(`/api/library/${qs ? `?${qs}` : ""}`);
export const getLibraryFacets = (qs = "") => apiFetch<LibraryFacets>(`/api/library/facets${qs ? `?${qs}` : ""}`);
export const getLibraryStatus = () => apiFetch<LibraryStatus>("/api/library/status");

// TrueBlue TV
export const getTrueBlueProfile = () => apiFetch<TrueBlueSnapshot | null>("/api/trueblue/profile");
export const getTrueBlueSnapshots = () => apiFetch<TrueBlueSnapshot[]>("/api/trueblue/snapshots");
export const getTrueBluePosts = (limit = 200) => apiFetch<TrueBluePost[]>(`/api/trueblue/posts?limit=${limit}`);
export const getTrueBlueSummary = () => apiFetch<TrueBlueSummary>("/api/trueblue/summary");
export const getTrueBlueNetworkSummary = () => apiFetch<TrueBlueNetworkSummary>("/api/trueblue/network/summary");
export const getTrueBlueTopAccounts = () => apiFetch<TrueBlueTopAccount[]>("/api/trueblue/network/top-accounts");
export const getTrueBlueNetworkPosts = (limit = 500) => apiFetch<TrueBlueNetworkPost[]>(`/api/trueblue/network/posts?limit=${limit}`);
export const getNetworkMetricsOverTime = () => apiFetch<NetworkMetricsOverTime[]>("/api/trueblue/network/metrics-over-time");

// Web Analytics — `site` selects the property ("truebluetv" or "niltv")
export const getGA4Snapshots = (days = 90, site = "truebluetv") => apiFetch<GA4Snapshot[]>(`/api/web-analytics/ga4?days=${days}&site=${site}`);
export const getGSCTotals = (days = 90, site = "truebluetv") => apiFetch<GSCDailyTotal[]>(`/api/web-analytics/gsc?days=${days}&site=${site}`);
export const getGSCQueries = (days = 90, site = "truebluetv") => apiFetch<GSCQuerySnapshot[]>(`/api/web-analytics/gsc/queries?days=${days}&site=${site}`);
export const getGSCPages = (days = 90, site = "truebluetv") => apiFetch<GSCPageSnapshot[]>(`/api/web-analytics/gsc/pages?days=${days}&site=${site}`);
export const getGA4Summary = (site = "truebluetv") => apiFetch<GA4Summary>(`/api/web-analytics/ga4/summary?site=${site}`);
export const getGSCSummary = (site = "truebluetv") => apiFetch<GSCSummary>(`/api/web-analytics/gsc/summary?site=${site}`);

// ── Network Screen (Channel Insights) ─────────────────────────────────────────

import type { NetworkScreenSummary, NetworkScreenTopPost } from "./types";

export const getNetworkScreenSummary = (mode = "month") =>
  apiFetch<NetworkScreenSummary>(`/api/network-screen/summary?mode=${mode}`);
export const getNetworkScreenTopPosts = (limit = 20) =>
  apiFetch<NetworkScreenTopPost[]>(`/api/network-screen/top-posts?limit=${limit}`);

// ── YouTube ───────────────────────────────────────────────────────────────────

import type { YoutubeAnalytics, YoutubeStatus, YoutubeSummary, YoutubeVideoPage } from "./types";

export const getYoutubeSummary = () => apiFetch<YoutubeSummary>("/api/youtube/summary");
export const getYoutubeStatus = () => apiFetch<YoutubeStatus>("/api/youtube/status");
export const getYoutubeAnalytics = () => apiFetch<YoutubeAnalytics>("/api/youtube/analytics");
/** One page of uploads; the page sorts and filters the loaded rows itself. */
export const getYoutubeVideos = (pageSize = 500) =>
  apiFetch<YoutubeVideoPage>(`/api/youtube/videos?page_size=${pageSize}&sort=views`);

// ── Campus Channels ───────────────────────────────────────────────────────────

import type { CampusChannelsSummary } from "./types";

export const getCampusChannelsSummary = () =>
  apiFetch<CampusChannelsSummary>("/api/campus-channels/summary");

// ── Athlete onboarding (applications) ─────────────────────────────────────────
// Always fresh: staff act on these rows, a 5-minute cache would show stale state.

import type { Application, ApplicationsSummary } from "./types";

async function apiFetchFresh<T>(path: string): Promise<T> {
  const res = await fetch(`${BASE}${path}`, { headers: await viewerHeaders(), cache: "no-store" });
  if (!res.ok) throw new Error(`API ${path} → ${res.status}`);
  return res.json() as Promise<T>;
}

export const getApplications = (status = "all") =>
  apiFetchFresh<Application[]>(`/api/applications/?status=${encodeURIComponent(status)}`);
export const getApplicationsSummary = () =>
  apiFetchFresh<ApplicationsSummary>("/api/applications/summary");

// ── Community Star (applications + review) ────────────────────────────────────

import type {
  CommunityStarApplication, CommunityStarProgram, CommunityStarSummary, CommunityStarVoteSummary,
} from "./types";

export const getCommunityStarApplications = () =>
  apiFetchFresh<CommunityStarApplication[]>("/api/community-star/applications?limit=5000");
export const getCommunityStarSummary = () =>
  apiFetchFresh<CommunityStarSummary>("/api/community-star/summary");
export const getCommunityStarProgram = () =>
  apiFetchFresh<CommunityStarProgram>("/api/community-star/program");
export const getCommunityStarVoteSummary = () =>
  apiFetchFresh<CommunityStarVoteSummary>("/api/community-star/votes/summary");

// ── Athlete directory ─────────────────────────────────────────────────────────
// Roster-level: admin + general. The backend adds contact fields for admins only.

import type { DirectoryDetail, DirectoryFacets, DirectoryPage } from "./types";

export const getAthleteDirectory = (query: string) =>
  apiFetch<DirectoryPage>(`/api/athlete-directory/${query ? `?${query}` : ""}`);
/** includeDeclined is admin-only: the backend answers 403 to anyone else. */
export const getAthleteDirectoryFacets = () => apiFetch<DirectoryFacets>("/api/athlete-directory/facets");

/** One person, or null when no record has that key. */
export async function getAthleteDirectoryPerson(key: string): Promise<DirectoryDetail | null> {
  const path = `/api/athlete-directory/${encodeURIComponent(key)}`;
  const res = await fetch(`${BASE}${path}`, { headers: await viewerHeaders(), cache: "no-store" });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`API ${path} → ${res.status}`);
  return res.json() as Promise<DirectoryDetail>;
}

// ── Athlete Content Hub (staff side) ──────────────────────────────────────────

import type { HubAsk, HubClaim } from "./types";

export const getHubAsks = (status = "all") =>
  apiFetchFresh<HubAsk[]>(`/api/hub/asks?status=${encodeURIComponent(status)}`);
export const getHubQueue = () =>
  apiFetchFresh<HubClaim[]>("/api/hub/claims?status=submitted");
