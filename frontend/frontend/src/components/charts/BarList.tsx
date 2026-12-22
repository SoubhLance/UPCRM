interface BarListProps {
  items: { name: string; value: number }[];
  format: (value: number) => string;
}

/** Compares values with simple bars. Every value is written next to its bar. */
export default function BarList({ items, format }: BarListProps) {
  const max = Math.max(...items.map((item) => item.value), 1);
  return (
    <ul className="space-y-4">
      {items.map((item) => (
        <li key={item.name}>
          <div className="flex justify-between gap-3 text-sm">
            <span>{item.name}</span>
            <span className="font-semibold tabular-nums">{format(item.value)}</span>
          </div>
          <div className="mt-1.5 h-2.5" aria-hidden="true">
            <div
              className="h-full min-w-1 rounded-r bg-chart-1"
              style={{ width: `${(Math.max(item.value, 0) / max) * 100}%` }}
            />
          </div>
        </li>
      ))}
    </ul>
  );
}
