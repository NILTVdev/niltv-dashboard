import { describe, it, expect } from "vitest";
import { countBy, inTab, runLine, scopeLabel, waitingOn } from "./onboarding";
import type { Application, ReconcileRun } from "./types";

// just the fields waitingOn reads
const app = (fields: Partial<Application>) =>
  ({ status: "applicant", missing_for_approval: [], progress: [], ...fields }) as Application;

const run = (fields: Partial<ReconcileRun>) =>
  ({ id: 1, trigger: "staff", triggered_by: null, started_at: "", finished_at: null, error: null, stats: {}, ...fields }) as ReconcileRun;

const daysAgo = (n: number) => new Date(Date.now() - n * 86_400_000).toISOString();

describe("waitingOn", () => {
  it("lists what an applicant is missing", () => {
    const row = app({ missing_for_approval: ["roster link", "a social link"] });
    expect(waitingOn(row)).toEqual({ text: "Missing roster link, a social link", alert: true });
  });

  it("says an applicant with nothing missing is ready for review", () => {
    expect(waitingOn(app({}))).toEqual({ text: "Ready for review" });
  });

  it("flags approved and signed rows since staff have to do the next step", () => {
    expect(waitingOn(app({ status: "approved" }))).toEqual({ text: "Agreement not sent", alert: true });
    expect(waitingOn(app({ status: "signed" }))).toEqual({ text: "Stripe not started", alert: true });
  });

  it("says when the agreement was sent and last reminded", () => {
    const row = app({ status: "agreement_sent", agreement_sent_at: daysAgo(3), agreement_reminded_at: daysAgo(1) });
    expect(waitingOn(row)).toEqual({ text: "Sent 3 days ago, reminded yesterday" });
  });

  it("shows nothing for a sent agreement with no send date", () => {
    expect(waitingOn(app({ status: "agreement_sent" }))).toBeNull();
  });

  it("shows what Stripe still needs and when the link went out", () => {
    const row = app({
      status: "stripe_pending",
      stripe_requirements_due: ["external_account"],
      progress: [{ key: "stripe", label: "Stripe", state: "current", detail: "Needs a bank account", at: null }],
      stripe_link_sent_at: daysAgo(0),
    });
    expect(waitingOn(row)).toEqual({ text: "Needs a bank account · link sent today" });
  });

  it("says Stripe isn't started when only the link has gone out", () => {
    const row = app({ status: "stripe_pending", stripe_payouts_enabled: false, stripe_link_sent_at: daysAgo(2) });
    expect(waitingOn(row)).toEqual({ text: "Not started, link sent 2 days ago" });
  });

  it("shows nothing once payouts are on and nothing is due", () => {
    const row = app({ status: "stripe_pending", stripe_payouts_enabled: true, stripe_link_sent_at: daysAgo(2) });
    expect(waitingOn(row)).toBeNull();
  });

  it("shows the decline reason if there is one", () => {
    expect(waitingOn(app({ status: "declined", decline_reason: "Not a college athlete" })))
      .toEqual({ text: "Not a college athlete" });
    expect(waitingOn(app({ status: "declined" }))).toBeNull();
  });

  it("shows nothing for accepted rows", () => {
    expect(waitingOn(app({ status: "accepted" }))).toBeNull();
  });
});

describe("countBy", () => {
  it("sorts by count, then by name, and skips blanks", () => {
    expect(countBy(["Duke", "UNC", null, "Duke", "", "Auburn", undefined]))
      .toEqual([["Duke", 2], ["Auburn", 1], ["UNC", 1]]);
  });
});

describe("scopeLabel", () => {
  it("names a run after what it refreshed", () => {
    expect(scopeLabel(run({ trigger: "nightly" }))).toBe("Nightly");
    expect(scopeLabel(run({}))).toBe("Refresh all");
    expect(scopeLabel(run({ stats: { scope: "stripe_pending" } }))).toBe("Refresh Stripe pending");
  });
});

describe("runLine", () => {
  it("adds up both checks and only mentions errors when there are some", () => {
    expect(runLine(run({ stats: { docusign_checked: 4, stripe_checked: 2, changed: 1 } }))).toBe("6 checked, 1 changed");
    expect(runLine(run({ stats: { docusign_checked: 4, errors: 2 } }))).toBe("4 checked, 0 changed, 2 errors");
  });
});

describe("inTab", () => {
  it("puts rows staff have to act on under To do", () => {
    expect(inTab(app({ status: "applicant" }), "todo")).toBe(true);
    expect(inTab(app({ status: "signed" }), "todo")).toBe(true);
    expect(inTab(app({ status: "agreement_sent" }), "todo")).toBe(false);
  });

  it("keeps declined and accepted rows out of Open", () => {
    expect(inTab(app({ status: "stripe_pending" }), "open")).toBe(true);
    expect(inTab(app({ status: "declined" }), "open")).toBe(false);
    expect(inTab(app({ status: "accepted" }), "open")).toBe(false);
  });
});
