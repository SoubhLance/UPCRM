import type { ReactNode } from "react";

interface PanelProps {
  title: string;
  note?: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}

export default function Panel({ title, note, action, children, className = "" }: PanelProps) {
  return (
    <section
      className={`card-elevated flex min-w-0 flex-col rounded-2xl border bg-card p-5 sm:p-6 ${className}`}
    >
      <div className="mb-5 flex items-start justify-between gap-4">
        <div>
          <h2 className="font-semibold">{title}</h2>
          {note && <p className="mt-0.5 text-sm text-muted-foreground">{note}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}
