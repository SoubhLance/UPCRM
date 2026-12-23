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
  const audience = AUDIENCES.find((a) => a.value === run.audience)?.label ?? "Chosen customers";
  const [first, ...others] = run.templates;
  const facts =
    others.length > 0
      ? // Each draft shows its own occasion and last day
        [
          ["Templates", run.template_name],
          ["Audience", audience],
        ]
      : [
          ["Template", run.template_name],
          ["Occasion", first.occasion],
          ["Audience", audience],
          ["Valid until", first.valid_until ? formatDay(first.valid_until, true) : "No last day"],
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
