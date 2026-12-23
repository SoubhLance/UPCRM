import { useEffect, useRef, useState, type FormEvent } from "react";
import { Check, FileText, Loader2, Pencil, Sparkles, X } from "lucide-react";
import Notice from "@/components/Notice";
import Panel from "@/components/Panel";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { formatDay, formatNumber, humanize, plural } from "@/lib/format";
import { groupLabel } from "@/lib/winback";
import type { AgentDraft, DraftReply } from "@/types";
import ChangeTemplate from "./ChangeTemplate";
import ConfirmDialog from "./ConfirmDialog";
import EditForm from "./EditForm";
import EmailPreview from "./EmailPreview";
import IssueList from "./IssueList";

const SOURCES: Record<AgentDraft["source"], string> = {
  llm: "Written by AI",
  template: "Standard text",
  standard: "Standard text",
  edited: "Edited",
};

/** These write the draft again. They never approve or send anything. */
const isRewrite = (reply: DraftReply) =>
  ["write_again", "standard_text", "change_template"].includes(reply.action);

interface DraftReviewProps {
  runId: string;
  draft: AgentDraft;
  /** Which draft this is, counted from 1. */
  position: number;
  total: number;
  /** An answer is being saved: every button is off. */
  saving: boolean;
  /** The draft is being written again: every button is off. */
  rewriting: boolean;
  /** Resolves to true when the answer was saved. */
  onAnswer: (reply: DraftReply) => Promise<boolean>;
}

/** One draft with its buttons. Give it the customer number as key, so nothing is kept for the next draft. */
export default function DraftReview({
  runId,
  draft,
  position,
  total,
  saving,
  rewriting,
  onAnswer,
}: DraftReviewProps) {
  const [mode, setMode] = useState<"view" | "edit" | "reject">("view");
  const [asked, setAsked] = useState<"nothing" | "rewrite" | "other">("nothing");
  const [isNew, setIsNew] = useState(false);
  const [unsaved, setUnsaved] = useState(false);
  const [toConfirm, setToConfirm] = useState<DraftReply | null>(null);
  const top = useRef<HTMLDivElement>(null);

  const off = saving || rewriting;
  const writing = rewriting || (saving && asked === "rewrite");
  const hasProblems = draft.problems.length > 0;
  const hint = draft.offer_expired
    ? "The offer has expired, so this draft cannot be approved. Change the template, reject the draft or cancel the run."
    : hasProblems
      ? "This draft has problems, so it cannot be approved. Edit it, write it again or reject it."
      : null;

  // A new draft: start reading at the top, also with a screen reader
  useEffect(() => top.current?.focus(), []);

  const backToEmail = () => {
    setMode("view");
    setUnsaved(false);
    top.current?.focus();
  };
  const answer = async (reply: DraftReply) => {
    setAsked(isRewrite(reply) ? "rewrite" : "other");
    setIsNew(false);
    const done = await onAnswer(reply);
    setAsked("nothing");
    if (!done) return;
    setIsNew(isRewrite(reply));
    backToEmail();
  };
  /** A new text replaces what is typed, so ask first. */
  const writeAgain = (reply: DraftReply) => {
    if (mode === "edit" && unsaved) setToConfirm(reply);
    else answer(reply);
  };

  return (
    <div
      ref={top}
      tabIndex={-1}
      role="group"
      aria-label={`Draft ${position} of ${total}, customer ${draft.customer_id}`}
      aria-busy={writing}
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
        <div role="status">
          {writing ? (
            <p className="mb-4 flex items-center gap-2.5 rounded-lg bg-info-soft p-3 text-sm text-info">
              <Loader2 size={18} className="shrink-0 animate-spin" aria-hidden="true" />
              This draft is being written again. The other drafts stay as they are.
            </p>
          ) : isNew ? (
            <p className="mb-4 flex items-center gap-2.5 rounded-lg bg-info-soft p-3 text-sm text-info">
              <FileText size={18} className="shrink-0" aria-hidden="true" />
              {draft.source === "template"
                ? "The AI did not answer, so this is the standard text. Read it before you approve it."
                : "This is the new text. Read it before you approve it."}
            </p>
          ) : null}
        </div>
        {mode === "edit" ? (
          <EditForm
            runId={runId}
            draft={draft}
            saving={off}
            onChanged={setUnsaved}
            onSave={answer}
            onCancel={backToEmail}
          />
        ) : (
          <>
            <div className={writing ? "opacity-50" : undefined}>
              <EmailPreview draft={draft} />
            </div>
            {hasProblems && !writing && (
              <Notice tone="warning" className="mt-4">
                <IssueList issues={draft.issues} />
              </Notice>
            )}
            {mode === "reject" ? (
              <RejectForm saving={off} onReject={answer} onCancel={backToEmail} />
            ) : (
              <div className="mt-5 flex flex-wrap gap-3">
                <Button
                  className="h-11 flex-1 px-5 sm:flex-none"
                  disabled={off || hint !== null}
                  aria-describedby={hint && !writing ? "approve-hint" : undefined}
                  onClick={() => answer({ action: "approve" })}
                >
                  <Check /> {saving && !writing ? "Saving…" : "Approve"}
                </Button>
                <Button
                  variant="outline"
                  className="h-11 flex-1 px-5 sm:flex-none"
                  disabled={off}
                  onClick={() => setMode("edit")}
                >
                  <Pencil /> Edit
                </Button>
                <Button
                  variant="outline"
                  className="h-11 flex-1 px-5 sm:flex-none"
                  disabled={off}
                  onClick={() => setMode("reject")}
                >
                  <X /> Reject
                </Button>
                {hint && !writing && (
                  <p id="approve-hint" className="basis-full text-sm text-muted-foreground">
                    {hint}
                  </p>
                )}
              </div>
            )}
          </>
        )}
        {mode !== "reject" && (
          <div className="mt-6 border-t pt-5">
            <h3 className="text-sm font-medium">Do you want another text?</h3>
            <div className="mt-3 flex flex-wrap gap-3">
              <Button
                variant="outline"
                className="h-11 flex-1 px-5 sm:flex-none"
                disabled={off || draft.rewrites_left === 0}
                aria-describedby="rewrite-hint"
                onClick={() => writeAgain({ action: "write_again" })}
              >
                <Sparkles /> Write again with AI
              </Button>
              <Button
                variant="outline"
                className="h-11 flex-1 px-5 sm:flex-none"
                disabled={off}
                onClick={() => writeAgain({ action: "standard_text" })}
              >
                <FileText /> Use the standard text
              </Button>
            </div>
            <p id="rewrite-hint" className="mt-3 text-sm text-muted-foreground">
              {draft.rewrites_left > 0
                ? `The AI can write this draft again ${plural(draft.rewrites_left, "more time")}.${draft.group ? " This also counts when you change the template." : ""}`
                : "The AI cannot write this draft again. Edit it or use the standard text."}{" "}
              Nothing is approved or sent.
            </p>
          </div>
        )}
      </Panel>
      <Panel title={`Customer ${draft.customer_id}`}>
        <dl className="-my-3 divide-y text-sm">
          {[
            // Runs from before there were templates have no group and no template
            ...(draft.group ? [["Group", groupLabel(draft.group)]] : []),
            ...(draft.template_name ? [["Template", draft.template_name]] : []),
            ["Offer", draft.offer.charAt(0).toUpperCase() + draft.offer.slice(1)],
            ...(draft.valid_until ? [["Valid until", formatDay(draft.valid_until, true)]] : []),
            ["Buyer type", humanize(draft.buyer_type)],
            ["Orders", formatNumber(draft.orders)],
            ["Days quiet", formatNumber(draft.days_quiet)],
            ["Text", SOURCES[draft.source]],
          ].map(([label, value]) => (
            <div key={label} className="flex justify-between gap-4 py-3">
              <dt className="text-muted-foreground">{label}</dt>
              <dd className="min-w-0 text-right font-medium break-words">{value}</dd>
            </div>
          ))}
        </dl>
        {draft.group && (
          <ChangeTemplate draft={draft} group={draft.group} saving={off} onChange={writeAgain} />
        )}
      </Panel>
      <ConfirmDialog
        open={toConfirm !== null}
        onClose={() => setToConfirm(null)}
        title="Replace your text?"
        confirmLabel="Replace it"
        cancelLabel="Keep my text"
        onConfirm={() => toConfirm && answer(toConfirm)}
      >
        You have changes that are not saved. The new text replaces them.
      </ConfirmDialog>
    </div>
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
