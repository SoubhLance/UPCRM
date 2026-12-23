import { useEffect, type ReactNode } from "react";
import GlassCurves from "@/components/GlassCurves";

interface PageHeaderProps {
  title: string;
  description?: string;
  actions?: ReactNode;
}

export default function PageHeader({ title, description, actions }: PageHeaderProps) {
  useEffect(() => {
    document.title = `${title} | UPCRM`;
  }, [title]);

  return (
    <header className="relative isolate overflow-hidden rounded-2xl border bg-card px-5 py-6 sm:px-8 sm:py-8">
      <GlassCurves
        variant="quiet"
        className="absolute inset-y-0 right-0 -z-10 h-full w-3/4 mask-l-from-40% sm:w-1/2"
      />
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">{title}</h1>
          {description && (
            <p className="mt-1.5 max-w-prose text-sm text-muted-foreground">{description}</p>
          )}
        </div>
        {actions}
      </div>
    </header>
  );
}
