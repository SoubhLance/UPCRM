interface ChartTooltipProps {
  title?: (label: string) => string;
  format: (value: number) => string;
  // Filled in by Recharts
  active?: boolean;
  label?: string;
  payload?: { name: string; value: number; color?: string }[];
}

export default function ChartTooltip({ title, format, active, label, payload }: ChartTooltipProps) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border bg-popover px-3 py-2 text-sm shadow-md">
      <p className="text-muted-foreground">{title ? title(label ?? "") : label}</p>
      {payload.map((item) => (
        <p key={item.name} className="mt-0.5 flex items-center gap-2">
          <span
            className="size-2 rounded-full"
            style={{ backgroundColor: item.color }}
            aria-hidden="true"
          />
          {item.name}
          <span className="ml-auto pl-3 font-semibold tabular-nums">{format(item.value)}</span>
        </p>
      ))}
    </div>
  );
}
