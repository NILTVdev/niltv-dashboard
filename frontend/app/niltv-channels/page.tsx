import {
  getNetworkScreenSummaries, getNetworkScreenTopPosts, getYoutubeAnalytics, getYoutubeSummary, getYoutubeVideos,
} from "@/lib/api";
import NetworkScreenView from "@/components/NetworkScreenView";

export const dynamic = "force-dynamic";

interface Props {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}

export default async function NiltvChannelsPage({ searchParams }: Props) {
  const raw = (await searchParams).platform;
  const platform = Array.isArray(raw) ? raw[0] : raw;
  // One call for the four comparison windows (they share most of their reads).
  const [summaries, topPosts, ytSummary, ytVideos, ytAnalytics] =
    await Promise.all([
      getNetworkScreenSummaries().catch(() => null),
      getNetworkScreenTopPosts(20).catch(() => []),
      getYoutubeSummary().catch(() => null),
      getYoutubeVideos(500).catch(() => null),
      getYoutubeAnalytics().catch(() => null),
    ]);

  return (
    <NetworkScreenView
      summaries={{
        month: summaries?.month ?? null,
        mtd: summaries?.mtd ?? null,
        rolling30: summaries?.rolling30 ?? null,
        prevmonth: summaries?.prevmonth ?? null,
      }}
      topPosts={topPosts}
      youtube={{ summary: ytSummary, videos: ytVideos, analytics: ytAnalytics }}
      initialPlatform={platform}
    />
  );
}
