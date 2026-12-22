import type { LucideIcon } from "lucide-react";
import { formatNumber } from "@/lib/format";

interface StatCardProps {
  label: string;
  /** Numbers get thousands separators. Text is shown as it is. */
  value: number | string;
  icon: LucideIcon;
  note?: string;
  /** The exact value, shown when the pointer rests on a shortened one. */
  exact?: string;
}

export default function StatCard({ label, value, icon: Icon, note, exact }: StatCardProps) {
  return (
    <div className="card-elevated rounded-2xl border bg-card p-4 sm:p-5">
      <div className="flex items-center justify-between gap-2 text-sm text-muted-foreground">
        <p>{label}</p>
        <Icon size={18} strokeWidth={1.75} className="shrink-0 text-primary" aria-hidden="true" />
      </div>
      <p className="mt-3 text-2xl font-semibold tracking-tight sm:text-3xl" title={exact}>
        {typeof value === "number" ? formatNumber(value) : value}
      </p>
      {note && <p className="mt-1.5 text-sm text-muted-foreground">{note}</p>}
    </div>
  );
}
