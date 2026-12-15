import PageSkeleton from "@/components/PageSkeleton";

// Channel Insights: comparison window, KPI banner, platform panels.
export default function Loading() {
  return <PageSkeleton tabs charts={2} rows={6} />;
}
