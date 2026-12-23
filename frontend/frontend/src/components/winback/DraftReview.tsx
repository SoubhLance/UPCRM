import { useEffect, useRef, useState, type FormEvent } from "react";
import { Check, Pencil, X } from "lucide-react";
import Notice from "@/components/Notice";
import Panel from "@/components/Panel";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { formatDay, formatNumber, humanize } from "@/lib/format";
import { groupLabel } from "@/lib/winback";
import type { AgentDraft, DraftReply } from "@/types";
import EmailPreview from "./EmailPreview";

interface DraftReviewProps {
  draft: AgentDraft;
  /** Which draft this is, counted from 1. */
  position: number;
  total: number;
  /** The last day of the offer. */
  validUntil: string | null;
  /** The last day is over, so the draft cannot be approved. */
  expired: boolean;
  /** An answer is being saved: every button is off. */
  saving: boolean;
  /** Resolves to true when the answer was saved. */
  onAnswer: (reply: DraftReply) => Promise<boolean>;
}

/** One draft with its buttons. Give it the customer number as key, so nothing is kept for the next draft. */
export default function DraftReview({
  draft,
  position,
  total,
  validUntil,
  expired,
  saving,
  onAnswer,
}: DraftReviewProps) {
  const [mode, setMode] = useState<"view" | "edit" | "reject">("view");
  const top = useRef<HTMLDivElement>(null);
  const hasProblems = draft.problems.length > 0;
  const hint = expired
    ? "The offer has expired, so this draft cannot be approved. Reject it or cancel the run."
    : hasProblems
      ? "This draft has problems, so it cannot be approved. Edit or reject it."
      : null;

  // A new draft: start reading at the top, also with a screen reader
  useEffect(() => top.current?.focus(), []);

  const backToEmail = () => {
    setMode("view");
    top.current?.focus();
  };
  const answer = async (reply: DraftReply) => {
    if (await onAnswer(reply)) backToEmail();
  };

  return (
    <div
      ref={top}
      tabIndex={-1}
      role="group"
      aria-label={`Draft ${position} of ${total}, customer ${draft.customer_id}`}
      className="grid scroll-mt-20 items-start gap-6 rounded-2xl outline-none lg:grid-cols-3"
    >
      <Panel
        title={`Draft ${position} of ${total}`}
        note={
          mode === "edit"
            ? "The greeting, the offer and the last lines are fixed."
            : "This is the email as the customer will see it."
        }
        className="lg:col-span-2"
      >
        {mode === "edit" ? (
          <EditForm draft={draft} saving={saving} onSave={answer} onCancel={backToEmail} />
        ) : (
          <>
            <EmailPreview subject={draft.subject} body={draft.body} />
            {mode === "reject" ? (
              <RejectForm saving={saving} onReject={answer} onCancel={backToEmail} />
            ) : (
              <div className="mt-5 flex flex-wrap gap-3">
                <Button
                  className="h-11 flex-1 px-5 sm:flex-none"
                  disabled={saving || hint !== null}
                  aria-describedby={hint ? "approve-hint" : undefined}
                  onClick={() => answer({ action: "approve" })}
                >
                  <Check /> {saving ? "Saving…" : "Approve"}
                </Button>
                <Button
                  variant="outline"
                  className="h-11 flex-1 px-5 sm:flex-none"
                  disabled={saving}
                  onClick={() => setMode("edit")}
                >
                  <Pencil /> Edit
                </Button>
                <Button
                  variant="outline"
                  className="h-11 flex-1 px-5 sm:flex-none"
                  disabled={saving}
                  onClick={() => setMode("reject")}
                >
                  <X /> Reject
                </Button>
                {hint && (
                  <p id="approve-hint" className="basis-full text-sm text-muted-foreground">
                    {hint}
                  </p>
                )}
              </div>
            )}
          </>
        )}
      </Panel>
      <Panel title={`Customer ${draft.customer_id}`}>
        <dl className="-my-3 divide-y text-sm">
          {[
            // Runs from before there were templates have no group
            ...(draft.group ? [["Group", groupLabel(draft.group)]] : []),
            ["Offer", draft.offer.charAt(0).toUpperCase() + draft.offer.slice(1)],
            ...(validUntil ? [["Valid until", formatDay(validUntil, true)]] : []),
            ["Buyer type", humanize(draft.buyer_type)],
            ["Orders", formatNumber(draft.orders)],
            ["Days quiet", formatNumber(draft.days_quiet)],
            ["Problems", hasProblems ? formatNumber(draft.problems.length) : "None"],
          ].map(([label, value]) => (
            <div key={label} className="flex justify-between gap-4 py-3">
              <dt className="text-muted-foreground">{label}</dt>
              <dd className="text-right font-medium">{value}</dd>
            </div>
          ))}
        </dl>
        {hasProblems && (
          <Notice tone="warning" className="mt-5">
            <ul className="space-y-1.5">
              {draft.problems.map((problem) => (
                <li key={problem}>{problem.charAt(0).toUpperCase() + problem.slice(1)}</li>
              ))}
            </ul>
          </Notice>
        )}
      </Panel>
    </div>
  );
}

interface EditFormProps {
  draft: AgentDraft;
  saving: boolean;
  onSave: (reply: DraftReply) => void;
  onCancel: () => void;
}

function EditForm({ draft, saving, onSave, onCancel }: EditFormProps) {
  const [subject, setSubject] = useState(draft.subject);
  const [message, setMessage] = useState(draft.message);
  const newSubject = subject.trim() === draft.subject ? undefined : subject.trim();
  const newMessage = message.trim() === draft.message ? undefined : message.trim();
  const changed = newSubject !== undefined || newMessage !== undefined;
  const complete = subject.trim() !== "" && message.trim() !== "";

  const submit = (e: FormEvent) => {
    e.preventDefault();
    // Only what changed is sent, the rest stays as it is
    if (changed && complete) onSave({ action: "edit", subject: newSubject, message: newMessage });
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      <div className="space-y-2">
        <Label htmlFor="draft-subject">Subject</Label>
        <Input
          id="draft-subject"
          value={subject}
          onChange={(e) => setSubject(e.target.value)}
          required
          maxLength={300}
          autoFocus
          className="h-11"
        />
      </div>
      <div className="space-y-2">
        <Label htmlFor="draft-message">Message</Label>
        <Textarea
          id="draft-message"
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          required
          maxLength={3000}
          rows={6}
          aria-describedby="draft-message-hint"
        />
        <p id="draft-message-hint" className="text-sm text-muted-foreground">
          Write 2 or 3 sentences. Your text is checked again when you save it.
        </p>
      </div>
      <div className="flex flex-wrap gap-3">
        <Button type="submit" className="h-11 px-5" disabled={saving || !changed || !complete}>
          {saving ? "Saving…" : "Save changes"}
        </Button>
        <Button
          type="button"
          variant="outline"
          className="h-11 px-5"
          disabled={saving}
          onClick={onCancel}
        >
          Back
        </Button>
      </div>
    </form>
  );
}

interface RejectFormProps {
  saving: boolean;
  onReject: (reply: DraftReply) => void;
  onCancel: () => void;
}

function RejectForm({ saving, onReject, onCancel }: RejectFormProps) {
  const [reason, setReason] = useState("");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (reason.trim()) onReject({ action: "reject", reason: reason.trim() });
  };
  return (
    <form onSubmit={submit} className="mt-5 space-y-3">
      <div className="space-y-2">
        <Label htmlFor="reject-reason">Why do you reject this draft?</Label>
        <Input
          id="reject-reason"
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          required
          maxLength={200}
          autoFocus
          className="h-11"
        />
      </div>
      <div className="flex flex-wrap gap-3">
        <Button type="submit" className="h-11 px-5" disabled={saving || !reason.trim()}>
          {saving ? "Saving…" : "Reject draft"}
        </Button>
        <Button
          type="button"
          variant="outline"
          className="h-11 px-5"
          disabled={saving}
          onClick={onCancel}
        >
          Back
        </Button>
      </div>
    </form>
  );
}
