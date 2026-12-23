import { useRef } from "react";
import { Link } from "@tanstack/react-router";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { isAxiosError } from "axios";
import Notice from "@/components/Notice";
import { Button } from "@/components/ui/button";
import SendModeBanner from "@/components/winback/SendModeBanner";
import { startPlan } from "@/lib/api/chat";
import { apiErrorMessage } from "@/lib/api/client";
import { formatDay, formatTime, plural } from "@/lib/format";
import { groupLabel, RUNS_KEY } from "@/lib/winback";
import type { CopilotPlan, StartedPlan } from "@/types";

const LINK =
  "rounded font-medium underline underline-offset-2 outline-none focus-visible:ring-2 focus-visible:ring-ring";

interface PlanCardProps {
  plan: CopilotPlan;
  /** The run, once this plan was started. */
  runId?: string;
  /** There is a newer plan in this chat, so this one cannot be started here. */
  replaced: boolean;
  onAnswer: (answer: StartedPlan) => void;
}

/** What would happen, with the only button that starts it. All of it comes from the backend. */
export default function PlanCard({ plan, runId, replaced, onAnswer }: PlanCardProps) {
  const queryClient = useQueryClient();
  // Two quick clicks can come before the button is off
  const busy = useRef(false);
  const start = useMutation({
    mutationFn: () => startPlan(plan.plan_id),
    onSuccess: (answer) => {
      onAnswer(answer);
      queryClient.invalidateQueries({ queryKey: RUNS_KEY });
    },
    // The same plan can be tried again, for example when another run has ended
    onSettled: () => {
      busy.current = false;
    },
  });
  const conflict = isAxiosError(start.error) && start.error.response?.status === 409;

  const sum = plan.percent_parts.length > 1 && ` (${plan.percent_parts.join("% + ")}%)`;
  const facts = [
    ["Template", `${plan.template_name} (${plan.occasion})`],
    [
      "Offer",
      plan.chat_offer ? (
        <>
          <span className="block first-letter:uppercase">
            {plan.chat_offer} in total{sum}
          </span>
          <span className="block text-xs font-normal text-muted-foreground">
            For everyone, only in this run
          </span>
        </>
      ) : (
        "From the template, by group"
      ),
    ],
    ["Last valid day", plan.valid_until ? formatDay(plan.valid_until, true) : "No last day"],
  ] as const;

  return (
    <section
      aria-label={`Plan for ${plural(plan.customers.length, "customer")}`}
      className="w-full max-w-xl space-y-4 rounded-2xl border bg-background p-4 text-sm sm:p-5"
    >
      <h2 className="text-base font-semibold">
        Plan: write to {plural(plan.customers.length, "customer")}
      </h2>
      <SendModeBanner dryRun={plan.dry_run} />
      <dl className="divide-y border-y">
        {facts.map(([label, value]) => (
          <div key={label} className="flex justify-between gap-4 py-2.5">
            <dt className="shrink-0 text-muted-foreground">{label}</dt>
            <dd className="min-w-0 text-right font-medium break-words">{value}</dd>
          </div>
        ))}
      </dl>
      <ul aria-label="Customers" className="space-y-2.5">
        {plan.customers.map((c) => (
          <li key={c.customer_id} className="flex justify-between gap-4">
            <span>
              <span className="font-medium">{c.customer_id}</span>
              <span className="block text-xs text-muted-foreground">
                Group: {groupLabel(c.group)}, {plural(c.days_quiet, "day")} quiet
              </span>
            </span>
            <span className="text-right font-medium first-letter:uppercase">{c.offer}</span>
          </li>
        ))}
      </ul>
      {plan.left_out.length > 0 && (
        <Notice tone="warning">
          Left out, because they were emailed in the last 30 days: {plan.left_out.join(", ")}
        </Notice>
      )}
      {runId ? (
        <Notice tone="success">
          The emails are being written.{" "}
          <Link to="/email-approval" search={{ run: runId }} className={LINK}>
            Read and approve them on Email approval
          </Link>
        </Notice>
      ) : replaced ? (
        <p className="text-muted-foreground">There is a newer plan below.</p>
      ) : (
        <div className="space-y-3">
          {start.isError && (
            <Notice tone={conflict ? "warning" : "error"}>
              Nothing was started.{" "}
              {apiErrorMessage(start.error, "Something went wrong.").replace(/\.$/, "")}.{" "}
              {conflict && (
                <Link to="/email-approval" className={LINK}>
                  Go to Email approval
                </Link>
              )}
            </Notice>
          )}
          <Button
            className="h-11 w-full px-5 sm:w-auto"
            disabled={start.isPending}
            onClick={() => {
              if (busy.current) return;
              busy.current = true;
              start.mutate();
            }}
          >
            {start.isPending ? "Starting…" : "Start"}
          </Button>
          <p className="text-muted-foreground">
            You can start it until {formatTime(plan.expires_at)}. The emails are only written then.
            You read and approve each one before anything is sent.
          </p>
        </div>
      )}
    </section>
  );
}
