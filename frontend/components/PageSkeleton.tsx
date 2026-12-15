/**
 * Placeholder shown by the route loading.tsx files while a page's data loads.
 * Next shows it the moment a link is clicked (and can prefetch it), so the
 * click responds at once instead of holding the old page until the new one
 * has rendered. Shapes roughly follow the analytics pages: a title, a row of
 * KPI cards, then chart and table panels.
 */

function Block({ className = "" }: { className?: string }) {
  return <div className={`rounded-md bg-[#eef2f6] animate-pulse ${className}`} />;
}

function Card({ children, className = "" }: { children?: React.ReactNode; className?: string }) {
  return (
    <div className={`bg-white rounded-2xl border border-[#e2e8f0] shadow-sm p-5 flex flex-col gap-3 ${className}`}>
      {children}
    </div>
  );
}

interface Props {
  /** KPI cards in the first row (0 for none). */
  kpis?: number;
  /** Chart-sized panels after the KPIs. */
  charts?: number;
  /** Rows in the table panel at the bottom (0 for none). */
  rows?: number;
  /** Show a segmented control under the title (Channels comparison window). */
  tabs?: boolean;
}

export default function PageSkeleton({ kpis = 4, charts = 1, rows = 8, tabs = false }: Props) {
  return (
    <div className="flex flex-col gap-6" role="status" aria-live="polite" aria-busy="true">
      <span className="sr-only">Loading</span>
      <div className="flex flex-col gap-2">
        <Block className="h-7 w-56" />
        <Block className="h-4 w-80 max-w-full" />
      </div>

      {tabs && (
        <Card className="sm:flex-row sm:items-center sm:justify-between">
          <Block className="h-4 w-40" />
          <Block className="h-8 w-full sm:w-96" />
        </Card>
      )}

      {kpis > 0 && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          {Array.from({ length: kpis }, (_, i) => (
            <Card key={i}>
              <Block className="h-3 w-24" />
              <Block className="h-7 w-20" />
              <Block className="h-3 w-16" />
            </Card>
          ))}
        </div>
      )}

      {Array.from({ length: charts }, (_, i) => (
        <Card key={i}>
          <Block className="h-4 w-36" />
          <Block className="h-56 w-full" />
        </Card>
      ))}

      {rows > 0 && (
        <Card>
          <Block className="h-4 w-40" />
          {Array.from({ length: rows }, (_, i) => (
            <Block key={i} className="h-5 w-full" />
          ))}
        </Card>
      )}
    </div>
  );
}
