import { useEffect, useState } from "react";
import { Loader2, SquareTerminal } from "lucide-react";
import Panel from "@/components/Panel";
import { Progress } from "@/components/ui/progress";
import { plural } from "@/lib/format";
import { isSending } from "@/lib/winback";
import type { AgentRunDetail } from "@/types";

export default function RunWorking({ run }: { run: AgentRunDetail }) {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const timer = window.setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => window.clearInterval(timer);
  }, []);

  if (run.open_in_terminal) {
    return (
      <Panel title="This run is open in the terminal">
        <div className="flex gap-3 text-sm" role="status">
          <SquareTerminal size={20} className="shrink-0 text-primary" aria-hidden="true" />
          <p className="max-w-prose">
            It cannot be answered or cancelled here at the same time.{" "}
            {isSending(run)
              ? "All drafts are answered, and the terminal is finishing the run."
              : "Answer the drafts there, or type q in the terminal to go on here."}{" "}
            This page updates by itself.
          </p>
        </div>
      </Panel>
    );
  }

  const sending = isSending(run);
  const handled = run.drafts.filter((d) => d.email_status !== null).length;
  const text = sending
    ? "Carrying out your answers"
    : run.draft_count > 0
      ? "Checking the drafts"
      : "Choosing customers and writing the drafts";
  return (
    <Panel title={sending ? "Finishing the run" : "Preparing the drafts"}>
      <p className="flex items-center gap-2.5 font-medium" role="status">
        <Loader2 size={18} className="animate-spin text-primary" aria-hidden="true" />
        {text}
      </p>
      {sending && (
        <Progress
          value={(handled / run.draft_count) * 100}
          aria-label="Answers carried out"
          className="mt-4 h-1.5"
        />
      )}
      <p className="mt-3 text-sm text-muted-foreground">
        {sending
          ? `${handled} of ${run.draft_count} done.`
          : `${plural(seconds, "second")} so far. The drafts are written together and show up here when they are ready.`}{" "}
        You can leave this page, the work goes on.
      </p>
    </Panel>
  );
}
