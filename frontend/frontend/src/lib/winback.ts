import type { AgentRunDetail, Audience, OfferGroup } from "@/types";

export const GROUPS: { group: OfferGroup; label: string; meaning: string }[] = [
  { group: "critical", label: "Critical", meaning: "High risk and quiet for over 180 days" },
  { group: "high", label: "High", meaning: "High risk, or quiet for over 180 days" },
  { group: "other", label: "Other", meaning: "Everyone else" },
];

export const AUDIENCES: { value: Audience; label: string }[] = [
  { value: "all", label: "Everyone" },
  ...GROUPS.map(({ group, label }) => ({ value: group, label: `Only ${label.toLowerCase()}` })),
];

export const groupLabel = (group: OfferGroup | null) =>
  GROUPS.find((g) => g.group === group)?.label ?? "None";

/** Every page that shows templates uses this key, so a change shows up everywhere. */
export const TEMPLATES_KEY = ["agent", "templates"];
export const RUNS_KEY = ["agent", "runs"];
export const runKey = (id: string) => ["agent", "run", id];

/** All drafts are answered, so the emails are being sent. */
export const isSending = (run: AgentRunDetail) =>
  run.draft_count > 0 && run.decided_count === run.draft_count;

export interface EmailCount {
  send: number;
  /** Skipped, because there is no test address left. */
  noAddress: number;
  /** Skipped, because the offer has expired. */
  expired: number;
}

/**
 * What happens to the approved emails that are not handled yet. The backend gives the test
 * addresses to the approved customers in this order, one each. approveNow is the draft that
 * is about to be approved.
 */
export function countEmails(run: AgentRunDetail, approveNow?: number): EmailCount {
  const waiting = run.drafts
    .filter((d) => d.decision === "approved" || d.customer_id === approveNow)
    .map((d, place) => ({
      handled: d.email_status !== null,
      expired: d.offer_expired,
      hasAddress: place < run.test_address_count,
    }))
    .filter((d) => !d.handled);
  const expired = waiting.filter((d) => d.expired).length;
  const send = waiting.filter((d) => !d.expired && d.hasAddress).length;
  return { send, expired, noAddress: waiting.length - expired - send };
}
