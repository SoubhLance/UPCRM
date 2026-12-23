import type { AgentRunDetail, Audience, OfferGroup } from "@/types";

export const GROUPS: { group: OfferGroup; label: string; meaning: string }[] = [
  { group: "critical", label: "Critical", meaning: "High risk and quiet for over 180 days" },
  { group: "high", label: "High", meaning: "High risk and quiet for 180 days or less" },
  { group: "other", label: "Other", meaning: "Medium and low risk" },
];

export const AUDIENCES: { value: Audience; label: string }[] = [
  { value: "all", label: "Everyone" },
  ...GROUPS.map(({ group, label }) => ({ value: group, label: `Only ${label.toLowerCase()}` })),
];

export const groupLabel = (group: OfferGroup | null) =>
  GROUPS.find((g) => g.group === group)?.label ?? "None";

/** Every page that shows templates uses this key, so a change shows up everywhere. */
export const TEMPLATES_KEY = ["agent", "templates"];

/** All drafts are answered, so the emails are being sent. */
export const isSending = (run: AgentRunDetail) =>
  run.draft_count > 0 && run.decided_count === run.draft_count;

export interface EmailCount {
  send: number;
  skip: number;
  /** Why the others are skipped. */
  reason: "no address" | "expired";
}

/**
 * What happens to the approved emails that are not handled yet. The backend gives the test
 * addresses to the approved customers in this order, one each. approveNow is the draft that
 * is about to be approved.
 */
export function countEmails(run: AgentRunDetail, approveNow?: number): EmailCount {
  const waiting = run.drafts
    .filter((d) => d.decision === "approved" || d.customer_id === approveNow)
    .map((d, place) => ({ handled: d.email_status !== null, place }))
    .filter((d) => !d.handled);
  if (run.offer_expired) return { send: 0, skip: waiting.length, reason: "expired" };
  const send = waiting.filter((d) => d.place < run.test_address_count).length;
  return { send, skip: waiting.length - send, reason: "no address" };
}
