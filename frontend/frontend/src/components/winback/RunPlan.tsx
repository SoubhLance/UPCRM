import { formatDay } from "@/lib/format";
import { AUDIENCES } from "@/lib/winback";
import type { AgentRunDetail } from "@/types";

/** One line that says what this run was started with. */
export default function RunPlan({ run }: { run: AgentRunDetail }) {
  if (!run.template_name) {
    return (
      <p className="px-1 text-sm text-muted-foreground">
        This run is from before there were templates. Everyone in it has the same offer.
      </p>
    );
  }
  const facts = [
    ["Template", run.template_name],
    ["Occasion", run.occasion],
    ["Audience", AUDIENCES.find((a) => a.value === run.audience)?.label],
    ["Valid until", run.valid_until ? formatDay(run.valid_until, true) : "No last day"],
  ];
  return (
    <dl className="flex flex-wrap gap-x-6 gap-y-1 px-1 text-sm">
      {facts.map(([label, value]) => (
        <div key={label} className="flex min-w-0 gap-1.5">
          <dt className="shrink-0 text-muted-foreground">{label}:</dt>
          <dd className="min-w-0 font-medium break-words">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
