import Link from "next/link";
import { cn } from "@/lib/utils";
import { DIRECTORY_PATH, RADAR_DEFAULT_SINCE, radarPath, type DirectoryTab } from "@/lib/athleteDirectory";

/** Athletes | Radar tabs. Each tab is a link, so the URL keeps the state. */
export default function AthleteTabs({ active }: { active: DirectoryTab }) {
  const tabs: { key: DirectoryTab; label: string; href: string }[] = [
    { key: "athletes", label: "NIL TV athletes", href: DIRECTORY_PATH },
    { key: "radar", label: "Radar", href: radarPath(RADAR_DEFAULT_SINCE) },
  ];
  return (
    <nav aria-label="Athlete lists" className="flex gap-1 border-b border-[#e2e8f0]">
      {tabs.map((t) => (
        <Link key={t.key} href={t.href} aria-current={t.key === active ? "page" : undefined}
              className={cn("-mb-px border-b-2 px-3 py-2 text-sm font-medium transition-colors",
                            t.key === active ? "border-[var(--brand)] text-[var(--brand)]"
                              : "border-transparent text-[#64748b] hover:text-[#0f172a]")}>
          {t.label}
        </Link>
      ))}
    </nav>
  );
}
