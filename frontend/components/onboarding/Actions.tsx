import { useState } from "react";
import { Check, RefreshCw, Send } from "lucide-react";
import { cn } from "@/lib/utils";
import { TO_DO } from "@/lib/onboarding";
import type { Application } from "@/lib/types";
import Btn from "./Btn";

// decline goes first and the next step goes on the right, filled when it's
// staff's move and outlined when it just nudges the athlete. refresh only
// shows in an open row since the refresh buttons by the tabs cover the list
export default function Actions({ row, busy, onRun, withRefresh = false }: {
  row: Application; busy: boolean; onRun: (a: string, b?: unknown) => void; withRefresh?: boolean;
}) {
  const [declining, setDeclining] = useState(false);
  const [reason, setReason] = useState(row.decline_reason ?? "");
  const [notify, setNotify] = useState(false);
  const s = row.status;
  const next = TO_DO.includes(s) ? "primary" : "default";

  const decline = () => {
    onRun("decline", { reason, notify });
    setDeclining(false);
  };

  if (declining) {
    return (
      <div className="ml-auto flex w-64 max-w-full flex-col gap-2 text-left">
        <input autoFocus value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Reason (optional)"
               onKeyDown={(e) => {
                 if (e.key === "Enter" && !busy) decline();
                 if (e.key === "Escape") setDeclining(false);
               }}
               className="rounded-md border px-2 py-1 text-xs max-sm:text-sm" />
        <label className="flex items-center gap-1.5 text-xs text-gray-600">
          <input type="checkbox" checked={notify} onChange={(e) => setNotify(e.target.checked)} />
          Email the athlete that they weren&apos;t selected
        </label>
        <div className="flex justify-end gap-1">
          <Btn tone="quiet" onClick={() => setDeclining(false)}>Cancel</Btn>
          <Btn disabled={busy} onClick={decline}>Decline</Btn>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-wrap items-center justify-end gap-1">
      {(s === "applicant" || s === "approved" || s === "agreement_sent") && (
        <Btn tone="quiet" disabled={busy} onClick={() => setDeclining(true)}>Decline</Btn>
      )}
      {(s === "applicant" || s === "declined") && (
        <Btn tone={next} disabled={busy || row.missing_for_approval.length > 0}
             title={row.missing_for_approval.length ? `Missing: ${row.missing_for_approval.join(", ")}` : "Approve and send the agreement"}
             onClick={() => onRun("approve", { by: "staff" })}>
          <Check className="h-3.5 w-3.5" /> Approve
        </Btn>
      )}
      {(s === "approved" || s === "agreement_sent") && (
        <Btn tone={next} disabled={busy} onClick={() => onRun("resend-agreement")} title="Create or re-send the DocuSign envelope">
          <Send className="h-3.5 w-3.5" /> {s === "approved" ? "Send agreement" : "Resend"}
        </Btn>
      )}
      {(s === "signed" || s === "stripe_pending") && (
        <Btn tone={next} disabled={busy} onClick={() => onRun("resend-stripe-link")} title="Create the Stripe account if missing and re-email the payout link">
          <Send className="h-3.5 w-3.5" /> {row.stripe_account_id ? "Resend link" : "Start Stripe"}
        </Btn>
      )}
      {withRefresh && (row.docusign_envelope_id || row.stripe_account_id) && s !== "declined" && (
        <Btn disabled={busy} onClick={() => onRun("refresh")} title="Pull live DocuSign + Stripe status">
          <RefreshCw className={cn("h-3.5 w-3.5", busy && "animate-spin")} />
        </Btn>
      )}
    </div>
  );
}
