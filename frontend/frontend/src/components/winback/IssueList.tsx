import type { TextIssue } from "@/types";

/** What is wrong and what to do, one line for each. */
export default function IssueList({ issues }: { issues: TextIssue[] }) {
  return (
    <ul className="space-y-1.5">
      {issues.map((issue) => (
        <li key={`${issue.word} ${issue.text}`}>
          {issue.word && <strong className="font-semibold">{issue.word}: </strong>}
          {issue.text}
        </li>
      ))}
    </ul>
  );
}
