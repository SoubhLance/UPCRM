import { createFileRoute, useNavigate } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { isAxiosError } from "axios";
import { MailCheck } from "lucide-react";
import AdminOnly from "@/components/AdminOnly";
import StatusBadge from "@/components/cards/StatusBadge";
import DataTable, { type Column } from "@/components/DataTable";
import Notice, { type Tone } from "@/components/Notice";
import PageHeader from "@/components/PageHeader";
import Panel from "@/components/Panel";
import { EmptyState, ErrorState } from "@/components/StateMessage";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import ConfirmDialog from "@/components/winback/ConfirmDialog";
import DraftReview from "@/components/winback/DraftReview";
import RunResults from "@/components/winback/RunResults";
import RunWorking from "@/components/winback/RunWorking";
import RunPlan from "@/components/winback/RunPlan";
import SendModeBanner from "@/components/winback/SendModeBanner";
import StartRun from "@/components/winback/StartRun";
import { answerDraft, cancelRun, continueRun, getRun, getRuns, startRun } from "@/lib/api/agent";
import { apiErrorMessage } from "@/lib/api/client";
import { formatDateTime, plural } from "@/lib/format";
import { countEmails, isSending, RUNS_KEY, runKey, type EmailCount } from "@/lib/winback";
import type { AgentRun, AgentRunDetail, Audience, DraftReply } from "@/types";

export const Route = createFileRoute("/_app/email-approval")({
  // The run is in the address, so a reload and the back button keep it open
  validateSearch: (search: Record<string, unknown>): { run?: string } =>
    typeof search.run === "string" ? { run: search.run } : {},
  component: EmailApprovalPage,
});

const isActive = (run: AgentRun) => ["working", "waiting", "stopped"].includes(run.status);
const currentDraft = (run: AgentRunDetail) =>
  run.drafts.find((d) => d.customer_id === run.current_customer_id);

/** Buttons stay off this long after an answer, so a double click cannot hit the next draft. */
const PAUSE_AFTER_ANSWER = 700;

const RUN_COLUMNS: Column<AgentRun>[] = [
  { header: "Started", cell: (r) => formatDateTime(r.started_at) },
  { header: "Status", cell: (r) => <StatusBadge status={r.status} /> },
  {
    header: "Template",
    from: "md",
    cell: (r) => r.template_name ?? <span className="text-muted-foreground">None</span>,
  },
  {
    header: "Started by",
    from: "lg",
    cell: (r) => (r.started_by === "terminal" ? "Terminal" : r.started_by),
  },
  {
    header: "Answered",
    from: "sm",
    align: "right",
    cell: (r) => `${r.decided_count} of ${r.draft_count}`,
  },
  {
    header: "Sent",
    from: "sm",
    align: "right",
    // A cancelled run has no summary. Its page shows what went out before.
    cell: (r) => r.summary?.sent ?? <span className="text-muted-foreground">Not counted</span>,
  },
];

/** For a confirmation: how many emails go out, and how many do not. */
function describeEmails({ send, noAddress, expired }: EmailCount): string {
  const sent = send
    ? `${plural(send, "email")} will go out to the test addresses.`
    : "No emails will go out.";
  const skipped = (count: number, why: string) =>
    count ? ` ${plural(count, "approved email")} will be skipped, because ${why}.` : "";
  return (
    sent +
    skipped(noAddress, "there is no test address left") +
    skipped(expired, "the offer has expired")
  );
}

interface Message {
  tone: Tone;
  text: string;
}

function EmailApprovalPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="Email approval"
        description="AI writes an email for each customer you want to win back, and code adds the offer. Nothing goes out before you have read and approved it."
      />
      <AdminOnly>
        <Approval />
      </AdminOnly>
    </div>
  );
}

function Approval() {
  const navigate = useNavigate({ from: Route.fullPath });
  const queryClient = useQueryClient();
  const { run: shownId } = Route.useSearch();
  const [message, setMessage] = useState<Message | null>(null);
  const [starting, setStarting] = useState(false);
  const startingNow = useRef(false);

  const runs = useQuery({ queryKey: RUNS_KEY, queryFn: getRuns, retry: false });
  const run = useQuery({
    queryKey: runKey(shownId ?? ""),
    queryFn: () => getRun(shownId!),
    enabled: shownId !== undefined,
    retry: false,
    // Only while work goes on. It also stops when the page is closed or the tab is hidden.
    refetchInterval: (q) => {
      const data = q.state.data;
      if (data?.status !== "working") return false;
      return data.open_in_terminal ? 10_000 : 2_500;
    },
  });

  const active = runs.data?.runs.find(isActive);
  const activeId = active?.run_id;
  useEffect(() => {
    if (!shownId && activeId) navigate({ search: { run: activeId }, replace: true });
  }, [shownId, activeId, navigate]);

  // The list below, and the last email on the At risk page, change with the run
  const progress = run.data && `${run.data.run_id} ${run.data.status} ${run.data.decided_count}`;
  useEffect(() => {
    if (!progress) return;
    queryClient.invalidateQueries({ queryKey: RUNS_KEY });
    queryClient.invalidateQueries({ queryKey: ["agent", "at-risk"] });
  }, [progress, queryClient]);

  const show = (id: string | undefined) => {
    setMessage(null);
    navigate({ search: id ? { run: id } : {} });
  };

  const start = async (templateId: number, audience: Audience) => {
    if (startingNow.current) return;
    startingNow.current = true;
    setStarting(true);
    setMessage(null);
    try {
      const started = await startRun({ template_id: templateId, audience });
      queryClient.setQueryData(runKey(started.run_id), started);
      show(started.run_id);
    } catch (err) {
      const conflict = isAxiosError(err) && err.response?.status === 409;
      const text = apiErrorMessage(err, "The run could not be started.");
      setMessage({
        tone: conflict ? "warning" : "error",
        text: conflict ? `No new run was started. ${text}` : text,
      });
      const { data } = await runs.refetch();
      const other = data?.runs.find(isActive);
      // Open the run that is in the way, and keep the message
      if (other) navigate({ search: { run: other.run_id } });
    } finally {
      startingNow.current = false;
      setStarting(false);
    }
  };

  // The newest answer of the backend decides what the banner says
  const newest = !shownId || runs.dataUpdatedAt > run.dataUpdatedAt ? runs : run;
  const dryRun = newest.isError ? undefined : newest.data?.dry_run;
  const missing = isAxiosError(run.error) && run.error.response?.status === 404;
  const shownIsActive = run.data !== undefined && isActive(run.data);

  return (
    <>
      <SendModeBanner dryRun={dryRun} />
      {message && <Notice tone={message.tone}>{message.text}</Notice>}

      {shownId && !run.data && run.isPending && (
        <div role="status" aria-label="Loading the run">
          <Skeleton className="h-80 rounded-2xl" />
        </div>
      )}
      {shownId && run.isError && (
        <section className="card-elevated rounded-2xl border bg-card">
          {missing ? (
            <EmptyState icon={MailCheck} title="This run does not exist" />
          ) : (
            <ErrorState
              title={run.data ? "The run could not be updated" : "The run could not be loaded"}
              message={apiErrorMessage(run.error, "Something went wrong on the server.")}
              onRetry={run.refetch}
            />
          )}
        </section>
      )}
      {run.data && !run.isError && (
        <RunView key={run.data.run_id} run={run.data} onMessage={setMessage} />
      )}

      {runs.data && !runs.isError && !shownIsActive && (
        <Panel title={active ? "Another run is still open" : "Start a new run"}>
          {active ? (
            <>
              <p className="max-w-prose text-sm text-muted-foreground">
                Only one run can be open at a time. Finish or cancel it before you start a new one.
              </p>
              <Button className="mt-4 h-11 self-start px-5" onClick={() => show(active.run_id)}>
                Go to the open run
              </Button>
            </>
          ) : (
            <StartRun starting={starting} onStart={start} />
          )}
        </Panel>
      )}

      <section className="card-elevated overflow-hidden rounded-2xl border bg-card">
        <div className="px-5 pt-5 pb-1 sm:pt-6">
          <h2 className="font-semibold">Past runs</h2>
          <p className="mt-0.5 text-sm text-muted-foreground">
            From the newest 20 runs. Open one to see its results.
          </p>
        </div>
        <DataTable
          label="Past runs"
          rows={runs.data?.runs.filter((r) => !isActive(r))}
          columns={RUN_COLUMNS}
          rowKey={(r) => r.run_id}
          onOpen={(r) => {
            show(r.run_id);
            window.scrollTo({ top: 0 });
          }}
          error={runs.error}
          onRetry={runs.refetch}
          empty={{
            icon: MailCheck,
            title: "No past runs yet",
            description: "A run shows up here when it is finished or cancelled.",
          }}
        />
      </section>
    </>
  );
}

interface RunViewProps {
  run: AgentRunDetail;
  onMessage: (message: Message | null) => void;
}

/** One run in the state it is in now, with the buttons that fit that state. */
function RunView({ run, onMessage }: RunViewProps) {
  const queryClient = useQueryClient();
  const [saving, setSaving] = useState(false);
  // The ref is there at once. A second click can come before React draws the disabled button.
  const busy = useRef(false);
  const [toConfirm, setToConfirm] = useState<{ reply: DraftReply; emails: EmailCount } | null>(
    null,
  );
  const [confirmSend, setConfirmSend] = useState(false);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [confirmContinue, setConfirmContinue] = useState(false);

  const id = run.run_id;
  const draft = currentDraft(run);
  const approved = run.drafts.filter((d) => d.decision === "approved").length;

  const update = (next: AgentRunDetail) => queryClient.setQueryData(runKey(id), next);
  const loadAgain = () => queryClient.refetchQueries({ queryKey: runKey(id) });

  /** Never sends anything again. It says what happened and shows the run as it is now. */
  const explain = async (err: unknown, notDone: string) => {
    const noAnswer = isAxiosError(err) && !err.response;
    onMessage(
      noAnswer
        ? {
            tone: "error",
            text: "The server did not answer, so it is not certain if this was saved. Check the run below before you try again.",
          }
        : {
            tone: "warning",
            text: `${notDone} ${apiErrorMessage(err, "Something went wrong on the server").replace(/\.$/, "")}. This page now shows the run as it is.`,
          },
    );
    await loadAgain();
  };

  /** One thing at a time. Returns true if the work was done. */
  const doOnce = async (work: () => Promise<boolean>, pause = 0): Promise<boolean> => {
    if (busy.current) return false;
    busy.current = true;
    setSaving(true);
    onMessage(null);
    let done = false;
    try {
      // An older answer that is still on its way must not replace the new one
      await queryClient.cancelQueries({ queryKey: runKey(id) });
      done = await work();
    } finally {
      const release = () => {
        busy.current = false;
        setSaving(false);
      };
      if (done && pause) window.setTimeout(release, pause);
      else release();
    }
    return done;
  };

  const answer = (reply: DraftReply, confirmed = false) =>
    doOnce(async () => {
      if (!draft) return false;
      let now: AgentRunDetail;
      try {
        now = await getRun(id);
      } catch (err) {
        onMessage({
          tone: "error",
          text: `Your answer was not saved. ${apiErrorMessage(err, "Something went wrong on the server.")}`,
        });
        return false;
      }
      update(now);
      // Only the text on the screen may be answered, not a newer one from another window
      const same = currentDraft(now);
      if (
        same?.customer_id !== draft.customer_id ||
        same.template_id !== draft.template_id ||
        same.subject !== draft.subject ||
        same.message !== draft.message
      ) {
        onMessage({
          tone: "warning",
          text:
            now.status === "working"
              ? `Your answer was not saved, because the run is ${now.open_in_terminal ? "open in the terminal" : "still working"}.`
              : "Your answer was not saved, because this run was changed somewhere else. This page now shows the run as it is.",
        });
        return false;
      }
      // After the last answer the emails go out. The sending mode is the one from just now.
      const decides = reply.action === "approve" || reply.action === "reject";
      const isLast = decides && now.decided_count === now.draft_count - 1;
      if (isLast && !now.dry_run && !confirmed) {
        const approveNow = reply.action === "approve" ? draft.customer_id : undefined;
        setToConfirm({ reply, emails: countEmails(now, approveNow) });
        setConfirmSend(true);
        return false;
      }
      try {
        update(await answerDraft(id, draft.customer_id, reply));
        return true;
      } catch (err) {
        await explain(err, "Your answer was not saved.");
        return false;
      }
    }, PAUSE_AFTER_ANSWER);

  const change = (action: typeof cancelRun, notDone: string) =>
    doOnce(async () => {
      try {
        update(await action(id));
        return true;
      } catch (err) {
        await explain(err, notDone);
        return false;
      }
    });
  const goOn = () => change(continueRun, "The run was not continued.");

  // A draft that is written again stays on the screen, with its buttons off
  const rewritten =
    run.status === "working" && !run.open_in_terminal
      ? run.drafts.find((d) => d.customer_id === run.rewriting_customer_id)
      : undefined;
  const shown = run.status === "waiting" ? draft : rewritten;

  const canCancel = run.status === "waiting" || run.status === "stopped";
  // Continuing sends the emails that are left, without another question
  const left = countEmails(run);
  const continueSends = !run.dry_run && left.send > 0 && isSending(run);

  return (
    <>
      <RunPlan run={run} />
      {run.status === "working" && !rewritten && (
        <RunWorking key={`${run.draft_count} ${run.decided_count}`} run={run} />
      )}
      {shown && (
        <DraftReview
          key={shown.customer_id}
          runId={id}
          draft={shown}
          position={run.decided_count + 1}
          total={run.draft_count}
          saving={saving}
          rewriting={rewritten !== undefined}
          onAnswer={answer}
        />
      )}
      {run.status === "stopped" && (
        <Panel title="This run stopped before it was finished">
          <p className="max-w-prose text-sm text-muted-foreground">
            This can happen when the server restarts. Continue goes on from the last saved step. No
            email is sent twice.
          </p>
          <Button
            className="mt-4 h-11 self-start px-5"
            disabled={saving}
            onClick={() => (continueSends ? setConfirmContinue(true) : goOn())}
          >
            {saving ? "Saving…" : "Continue the run"}
          </Button>
        </Panel>
      )}
      {(run.status === "finished" || run.status === "cancelled") && <RunResults run={run} />}

      {canCancel && (
        <div className="flex flex-wrap items-center justify-between gap-3 px-1">
          <p className="text-sm text-muted-foreground">
            {run.draft_count > 0 &&
              `${run.decided_count} of ${run.draft_count} answered, ${approved} approved.${run.decided_count < run.draft_count ? " Nothing goes out before the last answer." : ""}`}
          </p>
          <Button
            variant="outline"
            className="h-11 px-5"
            disabled={saving}
            onClick={() => setConfirmCancel(true)}
          >
            Cancel this run
          </Button>
        </div>
      )}

      <ConfirmDialog
        open={confirmCancel}
        onClose={() => setConfirmCancel(false)}
        title="Cancel this run?"
        confirmLabel="Cancel the run"
        cancelLabel="Keep the run"
        onConfirm={() => change(cancelRun, "The run was not cancelled.")}
      >
        Nothing more is sent, also not the emails you already approved. Emails that went out before
        stay in the log. You cannot undo this.
      </ConfirmDialog>
      <ConfirmDialog
        open={confirmContinue}
        onClose={() => setConfirmContinue(false)}
        title="Continue and send?"
        confirmLabel="Continue and send"
        cancelLabel="Not now"
        onConfirm={goOn}
      >
        Real sending is on, and the approved emails that are left go out right away.{" "}
        {describeEmails(left)}
      </ConfirmDialog>
      <ConfirmDialog
        open={confirmSend}
        onClose={() => setConfirmSend(false)}
        title={
          toConfirm?.emails.send
            ? `Send ${plural(toConfirm.emails.send, "email")} now?`
            : "Finish this run?"
        }
        confirmLabel={
          toConfirm?.emails.send ? `Send ${plural(toConfirm.emails.send, "email")}` : "Finish"
        }
        cancelLabel="Go back"
        onConfirm={() => toConfirm && answer(toConfirm.reply, true)}
      >
        Real sending is on, and this is the last answer.{" "}
        {toConfirm && describeEmails(toConfirm.emails)}
      </ConfirmDialog>
    </>
  );
}
