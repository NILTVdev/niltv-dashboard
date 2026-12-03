import { getAthleteDirectory, getAthleteDirectoryFacets, getAthleteRadar, viewerSession } from "@/lib/api";
import { filtersFromParams, filtersToApiQuery, tabFromParams } from "@/lib/athleteDirectory";
import AthleteDirectoryView from "@/components/AthleteDirectoryView";
import AthleteRadarView from "@/components/AthleteRadarView";
import AthleteTabs from "@/components/AthleteTabs";

export const dynamic = "force-dynamic";

interface Props {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}

// Admin + general (lib/access.ts ROSTER_PAGES); the backend refuses demo too.
export default async function AthletesPage({ searchParams }: Props) {
  const raw = await searchParams;
  const params = {
    get: (name: string) => {
      const v = raw[name];
      return Array.isArray(v) ? v[0] ?? null : v ?? null;
    },
  };
  const { tab, since } = tabFromParams(params);

  if (tab === "radar") {
    const radar = await getAthleteRadar(since).catch(() => null);
    return (
      <div className="space-y-5">
        <div className="min-w-0">
          <h1 className="text-2xl font-bold text-[#0f172a]">Athletes</h1>
        </div>
        <AthleteTabs active="radar" />
        <AthleteRadarView initialSince={since} initialPage={radar} />
      </div>
    );
  }

  const session = await viewerSession();
  const isAdmin = session?.role === "admin";
  const filters = filtersFromParams(params);
  const [page, facets] = await Promise.all([
    getAthleteDirectory(filtersToApiQuery(filters)).catch(() => null),
    getAthleteDirectoryFacets().catch(() => null),
  ]);
  return (
    <AthleteDirectoryView
      initialFilters={filters}
      initialPage={page}
      facets={facets}
      isAdmin={isAdmin}
      tabs={<AthleteTabs active="athletes" />}
    />
  );
}
