import { Fragment } from "react";
import type { AgentDraft } from "@/types";
import { Marked } from "./Marked";

const PLACEHOLDER = "{{first_name}}";

/** The text with a clear tag where the first name is filled in later. */
function WithNameTag({ text }: { text: string }) {
  return text.split(PLACEHOLDER).map((part, i) => (
    <Fragment key={i}>
      {i > 0 && (
        <span className="rounded-md border border-dashed border-input bg-secondary px-1.5 py-0.5 text-[0.85em] font-medium whitespace-nowrap">
          first name
        </span>
      )}
      {part}
    </Fragment>
  ));
}

/** The full email as the customer will see it, with the problem words marked. */
export default function EmailPreview({ draft }: { draft: AgentDraft }) {
  const { subject, message, body, issues } = draft;
  // The code puts the message into the body, so everything around it is fixed
  const start = body.indexOf(message);
  return (
    <article aria-label="Email" className="overflow-hidden rounded-xl border bg-background">
      <p className="border-b px-4 py-3 break-words sm:px-5">
        <span className="mr-2 text-sm text-muted-foreground">Subject</span>
        <span className="font-semibold">
          <Marked field="subject" text={subject} issues={issues} />
        </span>
      </p>
      <div className="max-w-prose px-4 py-5 leading-relaxed break-words whitespace-pre-line sm:px-5">
        {start < 0 ? (
          <WithNameTag text={body} />
        ) : (
          <>
            <WithNameTag text={body.slice(0, start)} />
            <Marked field="message" text={message} issues={issues} />
            <WithNameTag text={body.slice(start + message.length)} />
          </>
        )}
      </div>
    </article>
  );
}
