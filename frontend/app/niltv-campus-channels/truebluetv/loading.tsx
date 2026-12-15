import PageSkeleton from "@/components/PageSkeleton";

// Inside the TrueBlueTV layout, so the channel tabs stay on screen.
export default function Loading() {
  return <PageSkeleton charts={2} />;
}
