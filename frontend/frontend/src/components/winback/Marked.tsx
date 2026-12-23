import { Fragment, type ComponentProps } from "react";
import type { TextIssue } from "@/types";

type Field = TextIssue["places"][number]["field"];

/** The places of the problem words in one field, in order. */
function placesIn(field: Field, text: string, issues: TextIssue[], exact: boolean) {
  return (
    issues
      .flatMap((issue) => issue.places.map((place) => ({ ...place, word: issue.word })))
      .filter((p) => p.field === field && p.end <= text.length)
      // While someone types, the places are from a moment ago. Keep only those that still fit.
      .filter((p) => exact || text.slice(p.start, p.end) === p.word)
      .sort((a, b) => a.start - b.start)
  );
}

interface MarkedProps {
  field: Field;
  text: string;
  issues: TextIssue[];
  /** False if the text can be newer than the issues. */
  exact?: boolean;
}

/** The text with the problem words marked. */
export function Marked({ field, text, issues, exact = true }: MarkedProps) {
  let done = 0;
  const parts = placesIn(field, text, issues, exact).map((place) => {
    const start = Math.max(place.start, done);
    const before = text.slice(done, start);
    const word = text.slice(start, place.end);
    done = Math.max(done, place.end);
    return (
      <Fragment key={`${place.start} ${place.end}`}>
        {before}
        {word && (
          <mark className="rounded-sm bg-warning-soft text-inherit shadow-[inset_0_-2px_0_var(--warning)]">
            {word}
          </mark>
        )}
      </Fragment>
    );
  });
  return (
    <>
      {parts}
      {text.slice(done)}
    </>
  );
}

/** Both layers must look exactly the same, or the marks are not behind their words. */
const LAYER =
  "col-start-1 row-start-1 w-full rounded-md border px-3 py-2 text-base leading-6 break-words whitespace-pre-wrap md:text-sm md:leading-6";

/**
 * A text field that marks the problem words. A text field cannot colour single words, so
 * the same text lies behind it with only the marks showing. It also makes the field as high as its text.
 */
export function MarkedTextarea({
  value,
  issues,
  className = "",
  ...props
}: Omit<ComponentProps<"textarea">, "value"> & { value: string; issues: TextIssue[] }) {
  return (
    <div className="grid rounded-md bg-card shadow-sm">
      <div aria-hidden="true" className={`${LAYER} min-h-36 border-transparent text-transparent`}>
        <Marked field="message" text={value} issues={issues} exact={false} />
        {/* A line break at the end only counts with something after it */}
        {"\u200b"}
      </div>
      <textarea
        value={value}
        className={`${LAYER} resize-none overflow-hidden border-input bg-transparent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none ${className}`}
        {...props}
      />
    </div>
  );
}
