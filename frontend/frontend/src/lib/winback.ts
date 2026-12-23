import type { AgentRunDetail } from "@/types";

/** All drafts are answered, so the emails are being sent. */
export const isSending = (run: AgentRunDetail) =>
  run.draft_count > 0 && run.decided_count === run.draft_count;

export interface EmailCount {
  send: number;
  /** No test address is left for these. */
  skip: number;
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
  const send = waiting.filter((d) => d.place < run.test_address_count).length;
  return { send, skip: waiting.length - send };
}
