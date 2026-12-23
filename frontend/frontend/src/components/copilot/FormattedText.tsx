import { Fragment, type ReactNode } from "react";

/** **bold** and `code`. React escapes everything, so HTML in a text can never run. */
function inline(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/).map((part, i) => {
    if (part.startsWith("**") && part.length > 4) {
      return (
        <strong key={i} className="font-semibold">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith("`") && part.length > 2) return <code key={i}>{part.slice(1, -1)}</code>;
    return <Fragment key={i}>{part}</Fragment>;
  });
}

const cells = (row: string) =>
  row
    .replace(/^\s*\||\|\s*$/g, "")
    .split("|")
    .map((cell) => cell.trim());

function Table({ lines }: { lines: string[] }) {
  const [head, marks, ...rows] = lines.map(cells);
  const align = (i: number) => (marks[i]?.endsWith(":") ? "text-right" : "text-left");
  return (
    // On a phone a wide table scrolls in its own box
    <div
      tabIndex={0}
      role="group"
      aria-label="Table"
      className="overflow-x-auto rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <table className="w-full tabular-nums">
        <thead>
          <tr className="border-b border-foreground/20">
            {head.map((cell, i) => (
              <th
                key={i}
                className={`py-1.5 pr-4 font-medium whitespace-nowrap last:pr-0 ${align(i)}`}
              >
                {cell}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, r) => (
            <tr key={r} className="border-b border-foreground/10 last:border-0">
              {row.map((cell, i) => (
                <td key={i} className={`py-1.5 pr-4 last:pr-0 ${align(i)}`}>
                  {inline(cell)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const KINDS: [string, RegExp][] = [
  ["table", /^\s*\|/],
  ["list", /^\s*[-*]\s+/],
  ["numbers", /^\s*\d+\.\s+/],
  ["heading", /^#{1,6}\s+/],
];
const kindOf = (line: string) => KINDS.find(([, start]) => start.test(line))?.[0] ?? "text";

/** Simple Markdown: headings, bold, lists and tables. Anything else is shown as normal text. */
export default function FormattedText({ text }: { text: string }) {
  // Lines of the same kind belong together, until there is an empty line
  const blocks: { kind: string; lines: string[] }[] = [];
  let open = false;
  for (const line of text.replace(/<\/?[a-z][^>]*>/gi, "").split("\n")) {
    if (!line.trim()) {
      open = false;
      continue;
    }
    const kind = kindOf(line);
    const last = blocks.at(-1);
    if (open && last?.kind === kind && kind !== "heading") last.lines.push(line);
    else blocks.push({ kind, lines: [line] });
    open = true;
  }

  return (
    <div className="space-y-3">
      {blocks.map(({ kind, lines }, i) => {
        if (kind === "table" && lines.length > 1) return <Table key={i} lines={lines} />;
        if (kind === "list" || kind === "numbers") {
          const List = kind === "list" ? "ul" : "ol";
          return (
            <List
              key={i}
              className={`space-y-1 pl-5 ${kind === "list" ? "list-disc" : "list-decimal"}`}
            >
              {lines.map((line, n) => (
                <li key={n}>{inline(line.replace(/^\s*(?:[-*]|\d+\.)\s+/, ""))}</li>
              ))}
            </List>
          );
        }
        if (kind === "heading") {
          return (
            <p key={i} className="font-semibold">
              {inline(lines[0].replace(/^#+\s+/, ""))}
            </p>
          );
        }
        return (
          <p key={i} className="whitespace-pre-line">
            {inline(lines.join("\n"))}
          </p>
        );
      })}
    </div>
  );
}
