import { useEffect, useRef } from "react";
import { MailCheck } from "lucide-react";
import StatusBadge from "@/components/cards/StatusBadge";
import DataTable, { type Column } from "@/components/DataTable";
import Notice from "@/components/Notice";
import Panel from "@/components/Panel";
import { formatNumber, humanize } from "@/lib/format";
import { groupLabel } from "@/lib/winback";
import type { AgentDraft, AgentRunDetail } from "@/types";

const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

const COLUMNS: Column<AgentDraft>[] = [
  {
    header: "Customer",
    cell: (d) => (
      <>
        <span className="font-medium">{d.customer_id}</span>
        <span className="block text-xs text-muted-foreground">
          {humanize(d.buyer_type)}
          <span className="sm:hidden">, {d.offer}</span>
        </span>
      </>
    ),
  },
  {
    header: "Offer",
    from: "sm",
    cell: (d) => (
      <>
        {sentence(d.offer)}
        {d.group && (
          <span className="block text-xs text-muted-foreground">
            Group: {groupLabel(d.group)}
            {d.template_name && <span className="block">Template: {d.template_name}</span>}
          </span>
        )}
      </>
    ),
  },
  {
    header: "Your answer",
    cell: (d) => (
      <>
        <StatusBadge status={d.decision ?? undefined} />
        {d.reject_reason && (
          <span className="mt-1 block max-w-60 text-xs break-words text-muted-foreground">
            {d.reject_reason}
          </span>
        )}
      </>
    ),
  },
  {
    header: "Email",
    cell: (d) =>
      // A rejected draft has no email, the column before says why
      d.decision !== "approved" ? (
        <span className="text-muted-foreground">None</span>
      ) : (
        <>
          <StatusBadge status={d.email_status ?? undefined} />
          {d.email_reason && (
            <span className="mt-1 block max-w-60 text-xs break-words text-muted-foreground">
              {sentence(d.email_reason)}
            </span>
          )}
        </>
      ),
  },
];

const MEANING: Record<string, string> = {
  dry_run: "Dry run: test mode was on, so nothing was sent.",
  skipped: "Skipped: this email was not sent on purpose. The reason is in the table.",
  refused: "Refused: the address is not one of the test addresses, so nothing was sent.",
  failed: "Failed: the email was not sent. The reason is in the table.",
  cancelled: "Cancelled: the run was cancelled before this email was sent.",
};

/** A finished or cancelled run. */
export default function RunResults({ run }: { run: AgentRunDetail }) {
  // The buttons of the last draft are gone, so go to the results
  const top = useRef<HTMLDivElement>(null);
  useEffect(() => top.current?.focus(), []);
  const statuses = new Set(
    run.drafts.filter((d) => d.decision === "approved").map((d) => d.email_status ?? ""),
  );
  const counts = Object.entries(run.summary ?? {}).filter(
    // Always show the main numbers, the others only when something happened
    ([name, count]) => count > 0 || ["approved", "rejected", "sent"].includes(name),
  );
  return (
    <div
      ref={top}
      tabIndex={-1}
      role="group"
      aria-label="Results"
      className="scroll-mt-20 space-y-6 outline-none"
    >
      <Panel title={run.status === "cancelled" ? "This run was cancelled" : "Summary"}>
        {run.status === "cancelled" ? (
          <p className="text-sm text-muted-foreground">
            Nothing more is sent. Emails that went out before are still in the table below.
          </p>
        ) : (
          <dl className="flex flex-wrap gap-x-10 gap-y-5">
            {counts.map(([name, count]) => (
              <div key={name} className="flex flex-col-reverse">
                <dt className="text-sm text-muted-foreground">{humanize(name)}</dt>
                <dd className="text-2xl font-semibold tabular-nums">{formatNumber(count)}</dd>
              </div>
            ))}
          </dl>
        )}
        {statuses.has("unknown") && (
          <Notice tone="warning" className="mt-5">
            <strong className="font-semibold">Unknown</strong> means the connection broke while the
            email was being sent. It may have arrived or not. It is not sent again, so nobody gets
            it twice. Look in the test mailbox to be sure.
          </Notice>
        )}
        {Object.keys(MEANING).some((status) => statuses.has(status)) && (
          <ul className="mt-5 space-y-1.5 text-sm text-muted-foreground">
            {Object.entries(MEANING)
              .filter(([status]) => statuses.has(status))
              .map(([status, text]) => (
                <li key={status}>{text}</li>
              ))}
          </ul>
        )}
      </Panel>
      <section className="card-elevated overflow-hidden rounded-2xl border bg-card">
        <h2 className="px-5 pt-5 pb-1 font-semibold sm:pt-6">Results for each customer</h2>
        <DataTable
          label="Results for each customer"
          rows={run.drafts}
          columns={COLUMNS}
          rowKey={(d) => d.customer_id}
          onRetry={() => {}}
          empty={{
            icon: MailCheck,
            title: "No drafts",
            description:
              run.status === "cancelled"
                ? "The run was cancelled before the drafts were ready."
                : "There was nobody to write to. Customers emailed in the last 30 days are left out, and the audience can be empty.",
          }}
        />
      </section>
    </div>
  );
}
