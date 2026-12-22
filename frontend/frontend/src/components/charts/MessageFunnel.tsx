import { formatNumber, percent } from "@/lib/format";

interface MessageFunnelProps {
  sent: number;
  delivered: number;
  opened: number;
  clicked: number;
  failed?: number;
}

/** How far messages got. All percentages are parts of the sent messages. */
export default function MessageFunnel({
  sent,
  delivered,
  opened,
  clicked,
  failed,
}: MessageFunnelProps) {
  const stages = [
    { label: "Sent", value: sent, bar: "bg-chart-1" },
    { label: "Delivered", value: delivered, bar: "bg-chart-1" },
    { label: "Opened", value: opened, bar: "bg-chart-1" },
    { label: "Clicked", value: clicked, bar: "bg-chart-1" },
    ...(failed === undefined ? [] : [{ label: "Failed", value: failed, bar: "bg-destructive" }]),
  ];
  return (
    <dl
      className={`grid gap-x-8 gap-y-5 sm:grid-cols-2 ${failed === undefined ? "xl:grid-cols-4" : "lg:grid-cols-5"}`}
    >
      {stages.map((stage) => (
        <div key={stage.label}>
          <div className="flex items-baseline justify-between gap-2">
            <dt className="text-sm">{stage.label}</dt>
            <dd className="text-sm text-muted-foreground tabular-nums">
              {percent(stage.value, sent)}%
            </dd>
          </div>
          <dd className="mt-1 text-2xl font-semibold tracking-tight">
            {formatNumber(stage.value)}
          </dd>
          <div className="mt-2.5 h-2 overflow-hidden rounded-full bg-secondary" aria-hidden="true">
            <div
              className={`h-full rounded-full ${stage.bar}`}
              style={{ width: `${percent(stage.value, sent)}%` }}
            />
          </div>
        </div>
      ))}
    </dl>
  );
}
