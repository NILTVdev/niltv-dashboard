import { getBrandProfile, getNiltvNetworkPosts, getNiltvNetworkSummary } from "@/lib/api";
import NiltvView from "@/components/NiltvView";

export const dynamic = "force-dynamic";

export default async function NiltvPage() {
  const [profile, networkPosts, networkSummary] = await Promise.all([
    getBrandProfile().catch(() => null),
    getNiltvNetworkPosts(1000).catch(() => []),
    getNiltvNetworkSummary().catch(() => null),
  ]);

  // The view needs every post for its date-range totals, but never shows the
  // caption and a few other columns, which are most of the payload.
  const slimPosts = networkPosts.map((p) => ({
    ...p, description: null, duration_sec: null, follows: null, views_source: null,
  }));

  return (
    <NiltvView
      profile={profile}
      networkPosts={slimPosts}
      networkSummary={networkSummary}
    />
  );
}
