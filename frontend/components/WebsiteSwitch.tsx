"use client";

import { useState } from "react";
import { websiteChoice } from "@/lib/athleteDirectory";
import type { DirectoryPerson } from "@/lib/types";

const CHOICES = { auto: null, on: true, off: false } as const;

/** Admins: list this athlete on niltv.com always, never, or by the
 * automatic rule (announced on or after Oct 1, 2026). */
export default function WebsiteSwitch({ person }: { person: DirectoryPerson }) {
  const [choice, setChoice] = useState(websiteChoice(person.show_on_website));
  const [listed, setListed] = useState(Boolean(person.on_website));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save(next: keyof typeof CHOICES) {
    const before = choice;
    setChoice(next);
    setSaving(true);
    setError(null);
    try {
      const r = await fetch(`/api/proxy/api/athlete-directory/${encodeURIComponent(person.key)}/website`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ show_on_website: CHOICES[next] }),
      });
      const body = await r.json().catch(() => null);
      if (!r.ok) throw new Error(body?.detail ?? `Error ${r.status}`);
      setListed(Boolean(body?.on_website));
    } catch (e) {
      setChoice(before);
      setError(e instanceof Error ? e.message : "Not saved");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <label htmlFor="website-switch" className="text-[#64748b]">On niltv.com</label>
      <select id="website-switch" value={choice} disabled={saving}
              onChange={(e) => save(e.target.value as keyof typeof CHOICES)}
              className="rounded-lg border border-[#e2e8f0] bg-white px-2 py-1 text-sm focus:outline-none focus:ring-2 focus:ring-[var(--brand)]">
        <option value="auto">Automatic</option>
        <option value="on">Always show</option>
        <option value="off">Never show</option>
      </select>
      <span className={listed ? "text-green-700" : "text-[#94a3b8]"}>{listed ? "Listed" : "Not listed"}</span>
      {error && <span className="text-red-700">{error}</span>}
    </div>
  );
}
