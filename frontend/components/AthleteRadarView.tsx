"use client";

import { useEffect, useState } from "react";
import { ExternalLink } from "lucide-react";
import { cn, fmt, fmtDate } from "@/lib/utils";
import { RADAR_DEFAULT_SINCE, radarColumns, radarPath, socialUrl } from "@/lib/athleteDirectory";
import type { RadarPage } from "@/lib/types";
import AthleteAvatar from "./AthleteAvatar";

interface Props {
  initialSince: string;
  initialPage: RadarPage | null;
}

/** Collab partners who are not NIL TV athletes and have not applied. */
export default function AthleteRadarView({ initialSince, initialPage }: Props) {
  const [since, setSince] = useState(initialSince);
  const [data, setData] = useState<RadarPage | null>(initialPage);
  const [error, setError] = useState<string | null>(initialPage ? null : "The Radar list did not load.");
  const [settled, setSettled] = useState(initialSince);
  const loading = settled !== since;

  useEffect(() => {
    if (since === settled) return;
    window.history.replaceState(null, "", radarPath(since));
    const ctrl = new AbortController();
    fetch(`/api/proxy/api/athlete-directory/radar?since=${encodeURIComponent(since)}`, { signal: ctrl.signal })
      .then(async (r) => {
        if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? `Error ${r.status}`);
        return r.json() as Promise<RadarPage>;
      })
      .then((page) => { setData(page); setError(null); setSettled(since); })
      .catch((e: Error) => {
        if (e.name === "AbortError") return;
        setError(e.message || "The Radar list did not load.");
        setSettled(since);
      });
    return () => ctrl.abort();
  }, [since, settled]);

  const items = data?.items ?? [];
  const cols = radarColumns(items);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <p className="text-sm text-[#64748b]">Athletes who collabbed with NIL TV but have not applied.</p>
        <label className="flex items-center gap-2 text-sm text-[#64748b]">
          Collabs since
          <input type="date" value={since} max={new Date().toISOString().slice(0, 10)}
                 onChange={(e) => setSince(e.target.value || RADAR_DEFAULT_SINCE)}
                 className="rounded-lg border border-[#e2e8f0] bg-white px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[var(--brand)]" />
        </label>
      </div>

      {error && <p className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</p>}

      <p className="text-sm text-[#64748b]" aria-live="polite">
        {loading ? "Loading…" : `${items.length.toLocaleString()} ${items.length === 1 ? "athlete" : "athletes"}`}
      </p>

      {!error && !loading && items.length === 0 && (
        <p className="rounded-2xl border border-[#e2e8f0] bg-white px-4 py-10 text-center text-sm text-[#64748b]">
          Nobody new collabbed in this window.
        </p>
      )}

      {items.length > 0 && (
        <div className={cn("overflow-x-auto rounded-2xl border border-[#e2e8f0] bg-white shadow-sm transition-opacity",
                           loading && "opacity-60")}>
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-[#e2e8f0] text-left text-xs font-semibold uppercase tracking-wide text-[#64748b]">
                <th className="px-4 py-3">Instagram</th>
                {cols.has("school") && <th className="px-4 py-3">School</th>}
                {cols.has("sport") && <th className="px-4 py-3">Sport</th>}
                {cols.has("followers") && <th className="px-4 py-3 text-right">Followers</th>}
                <th className="px-4 py-3 text-right">Collabs</th>
                <th className="px-4 py-3">First</th>
                <th className="px-4 py-3">Latest</th>
                {cols.has("channels") && <th className="px-4 py-3">Channels</th>}
              </tr>
            </thead>
            <tbody>
              {items.map((r) => (
                <tr key={r.handle} className="border-b border-[#f1f5f9] last:border-0 hover:bg-[#f8fafc]">
                  <td className="px-4 py-2.5">
                    <a href={socialUrl("instagram", r.handle) ?? "#"} target="_blank" rel="noopener noreferrer"
                       className="flex items-center gap-3">
                      {cols.has("photo") && <AthleteAvatar name={r.display_name ?? r.handle} src={r.profile_pic_url} size={32} />}
                      <span className="min-w-0">
                        <span className="block font-medium text-[var(--brand)] hover:underline">@{r.handle}</span>
                        {r.display_name && <span className="block truncate text-xs text-[#64748b]">{r.display_name}</span>}
                      </span>
                    </a>
                  </td>
                  {cols.has("school") && <td className="px-4 py-2.5 text-[#475569]">{r.school ?? "—"}</td>}
                  {cols.has("sport") && <td className="px-4 py-2.5 text-[#475569]">{r.sport ?? "—"}</td>}
                  {cols.has("followers") && <td className="px-4 py-2.5 text-right tabular-nums">{fmt(r.followers)}</td>}
                  <td className="px-4 py-2.5 text-right tabular-nums">{fmt(r.collab_count)}</td>
                  <td className="whitespace-nowrap px-4 py-2.5 text-[#475569]">{fmtDate(r.first_collab)}</td>
                  <td className="whitespace-nowrap px-4 py-2.5 text-[#475569]">
                    {r.latest_permalink ? (
                      <a href={r.latest_permalink} target="_blank" rel="noopener noreferrer"
                         className="inline-flex items-center gap-1 hover:text-[var(--brand)]">
                        {fmtDate(r.last_collab)} <ExternalLink size={12} />
                      </a>
                    ) : fmtDate(r.last_collab)}
                  </td>
                  {cols.has("channels") && <td className="px-4 py-2.5 text-[#475569]">{r.channels.join(", ")}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
