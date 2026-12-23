import { useState, type FormEvent } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import Notice from "@/components/Notice";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useDebounced } from "@/hooks/use-debounced";
import { checkText } from "@/lib/api/agent";
import type { AgentDraft, DraftReply } from "@/types";
import IssueList from "./IssueList";
import { MarkedTextarea } from "./Marked";

interface EditFormProps {
  runId: string;
  draft: AgentDraft;
  /** Every button is off, and the text cannot be changed. */
  saving: boolean;
  /** Says if there is text that is not saved. */
  onChanged: (changed: boolean) => void;
  onSave: (reply: DraftReply) => void;
  onCancel: () => void;
}

export default function EditForm({
  runId,
  draft,
  saving,
  onChanged,
  onSave,
  onCancel,
}: EditFormProps) {
  const [subject, setSubject] = useState(draft.subject);
  const [message, setMessage] = useState(draft.message);
  const newSubject = subject.trim() === draft.subject ? undefined : subject.trim();
  const newMessage = message.trim() === draft.message ? undefined : message.trim();
  const changed = newSubject !== undefined || newMessage !== undefined;
  const complete = subject.trim() !== "" && message.trim() !== "";

  // The backend checks the text a moment after the last key. All rules are there.
  const typed = JSON.stringify([subject, message]);
  const checked = useDebounced(typed, 400);
  const check = useQuery({
    queryKey: ["agent", "check", runId, draft.customer_id, draft.template_id, checked],
    queryFn: ({ signal }) => {
      const [s, m] = JSON.parse(checked) as [string, string];
      return checkText(runId, { customer_id: draft.customer_id, subject: s, message: m }, signal);
    },
    placeholderData: keepPreviousData,
    staleTime: 60_000,
    retry: false,
  });
  const issues = check.data ?? draft.issues;
  const checking = typed !== checked || check.isFetching;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    // Only what changed is sent, the rest stays as it is
    if (changed && complete && !saving)
      onSave({ action: "edit", subject: newSubject, message: newMessage });
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      <div className="space-y-2">
        <Label htmlFor="draft-subject">Subject</Label>
        <Input
          id="draft-subject"
          value={subject}
          onChange={(e) => {
            setSubject(e.target.value);
            onChanged(true);
          }}
          readOnly={saving}
          required
          maxLength={300}
          autoFocus
          aria-describedby="draft-check"
          className="h-11"
        />
      </div>
      <div className="space-y-2">
        <Label htmlFor="draft-message">Message</Label>
        <MarkedTextarea
          id="draft-message"
          value={message}
          issues={issues}
          onChange={(e) => {
            setMessage(e.target.value);
            onChanged(true);
          }}
          readOnly={saving}
          required
          maxLength={3000}
          aria-describedby="draft-message-hint draft-check"
        />
        <p id="draft-message-hint" className="text-sm text-muted-foreground">
          Write 2 or 3 sentences. Your text is checked while you type.
        </p>
      </div>
      <div id="draft-check">
        {check.isError ? (
          <Notice tone="info">
            Your text could not be checked now. It is checked again when you save it.
          </Notice>
        ) : issues.length > 0 ? (
          <Notice tone="warning">
            <IssueList issues={issues} />
          </Notice>
        ) : (
          <Notice tone={checking ? "info" : "success"}>
            {checking ? "Checking your text…" : "No problems found."}
          </Notice>
        )}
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
