import { useState } from "react";
import { Link } from "@tanstack/react-router";
import { ErrorState } from "@/components/StateMessage";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { useTemplates } from "@/hooks/use-templates";
import { apiErrorMessage } from "@/lib/api/client";
import { formatDay } from "@/lib/format";
import { AUDIENCES } from "@/lib/winback";
import type { Audience } from "@/types";
import OfferList from "./OfferList";
import TemplateSelect from "./TemplateSelect";

interface StartRunProps {
  starting: boolean;
  onStart: (templateId: number, audience: Audience) => void;
}

/** Choose a template and an audience, see the offers, then start. */
export default function StartRun({ starting, onStart }: StartRunProps) {
  const [chosenId, setChosenId] = useState<number>();
  const [audience, setAudience] = useState<Audience>("all");
  const { query, usable } = useTemplates();

  if (query.isError) {
    return (
      <ErrorState
        title="The templates could not be loaded"
        message={apiErrorMessage(query.error, "Something went wrong on the server.")}
        onRetry={query.refetch}
      />
    );
  }
  if (!query.data) {
    return (
      <div role="status" aria-label="Loading the templates">
        <Skeleton className="h-48" />
      </div>
    );
  }

  const template = usable.find((t) => t.template_id === chosenId) ?? usable[0];
  const manage = (
    <Link
      to="/offers"
      className="inline-flex min-h-11 items-center rounded-md text-sm font-medium text-primary outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring"
    >
      Change the templates
    </Link>
  );
  if (!template) {
    return (
      <>
        <p className="max-w-prose text-sm text-muted-foreground">
          There is no template you can use now. All of them are archived or expired.
        </p>
        {manage}
      </>
    );
  }

  return (
    <div className="grid gap-x-8 gap-y-5 lg:grid-cols-2">
      <div className="space-y-4">
        <p className="max-w-prose text-sm text-muted-foreground">
          It chooses the five best customers of an audience and writes one email for each. You then
          approve, edit or reject them one by one. You can also{" "}
          <Link
            to="/at-risk"
            className="rounded font-medium text-primary underline underline-offset-2 outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            choose the customers yourself
          </Link>
          .
        </p>
        <div className="space-y-2">
          <Label htmlFor="run-template">Template</Label>
          <TemplateSelect
            id="run-template"
            templates={usable}
            value={template.template_id}
            onChange={setChosenId}
          />
        </div>
        <div className="space-y-2">
          <Label htmlFor="run-audience">Audience</Label>
          <Select value={audience} onValueChange={(value) => setAudience(value as Audience)}>
            <SelectTrigger id="run-audience" className="h-11">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {AUDIENCES.map((a) => (
                <SelectItem key={a.value} value={a.value} className="min-h-10 sm:min-h-8">
                  {a.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1">
          <Button
            className="h-11 px-5"
            disabled={starting}
            onClick={() => onStart(template.template_id, audience)}
          >
            {starting ? "Starting…" : "Start a run"}
          </Button>
          {manage}
        </div>
      </div>
      <div className="self-start rounded-xl border bg-background px-4 py-2">
        <OfferList template={template} />
        <p className="border-t py-2.5 text-sm text-muted-foreground">
          {template.valid_until
            ? `Valid until ${formatDay(template.valid_until, true)}`
            : "The offers have no last day"}
        </p>
      </div>
    </div>
  );
}
