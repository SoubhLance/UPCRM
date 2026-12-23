import { useRef, useState } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import { useQueryClient } from "@tanstack/react-query";
import { isAxiosError } from "axios";
import Notice from "@/components/Notice";
import Panel from "@/components/Panel";
import { ErrorState } from "@/components/StateMessage";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { useTemplates } from "@/hooks/use-templates";
import { startRun } from "@/lib/api/agent";
import { apiErrorMessage } from "@/lib/api/client";
import { formatDay, plural } from "@/lib/format";
import { groupLabel, runKey, RUNS_KEY } from "@/lib/winback";
import type { AtRiskCustomer } from "@/types";
import TemplateSelect from "./TemplateSelect";

const LINK =
  "rounded font-medium underline underline-offset-2 outline-none focus-visible:ring-2 focus-visible:ring-ring";

interface ChooseTemplatesProps {
  customers: AtRiskCustomer[];
  onBack: () => void;
}

/** The chosen customers with a template for each, and the offer they will get. Then start. */
export default function ChooseTemplates({ customers, onBack }: ChooseTemplatesProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { query, usable } = useTemplates();
  const [chosen, setChosen] = useState<Record<number, number>>({});
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<{ text: string; conflict: boolean } | null>(null);
  const busy = useRef(false);

  // Everyone starts with the first template that can be used
  const templateOf = (id: number) => usable.find((t) => t.template_id === chosen[id]) ?? usable[0];
  const used = new Set(customers.map((c) => templateOf(c.customer_id)?.template_id));
  const setAll = (templateId: number) =>
    setChosen(Object.fromEntries(customers.map((c) => [c.customer_id, templateId])));

  const start = async () => {
    if (busy.current) return;
    busy.current = true;
    setStarting(true);
    setError(null);
    try {
      const run = await startRun({
        customers: customers.map((c) => ({
          customer_id: c.customer_id,
          template_id: templateOf(c.customer_id).template_id,
        })),
      });
      queryClient.setQueryData(runKey(run.run_id), run);
      queryClient.invalidateQueries({ queryKey: RUNS_KEY });
      navigate({ to: "/email-approval", search: { run: run.run_id } });
    } catch (err) {
      const conflict = isAxiosError(err) && err.response?.status === 409;
      setError({ text: apiErrorMessage(err, "The run could not be started."), conflict });
      // A template or a customer can have changed in the meantime
      queryClient.invalidateQueries({ queryKey: ["agent"] });
      busy.current = false;
      setStarting(false);
    }
  };

  const back = (
    <Button variant="outline" className="h-11 px-5" disabled={starting} onClick={onBack}>
      Back to the list
    </Button>
  );

  return (
    <Panel
      title={`Write to ${plural(customers.length, "customer")}`}
      note="Choose a template for each. The group decides which of its offers a customer gets."
    >
      {query.isError ? (
        <ErrorState
          title="The templates could not be loaded"
          message={apiErrorMessage(query.error, "Something went wrong on the server.")}
          onRetry={query.refetch}
        />
      ) : !query.data ? (
        <div role="status" aria-label="Loading the templates">
          <Skeleton className="h-48" />
        </div>
      ) : usable.length === 0 ? (
        <div className="space-y-4 text-sm">
          <p className="max-w-prose text-muted-foreground">
            There is no template you can use now. All of them are archived or expired.{" "}
            <Link to="/offers" className={`${LINK} text-primary`}>
              Change the templates
            </Link>
          </p>
          {back}
        </div>
      ) : (
        <>
          <div className="max-w-sm space-y-2">
            <Label htmlFor="template-all">Template for everyone</Label>
            <TemplateSelect
              id="template-all"
              templates={usable}
              value={used.size === 1 ? [...used][0] : undefined}
              placeholder="Different templates"
              disabled={starting}
              onChange={setAll}
            />
          </div>
          <ul className="mt-5 divide-y border-y">
            {customers.map((c) => {
              const template = templateOf(c.customer_id);
              return (
                <li
                  key={c.customer_id}
                  className="grid items-center gap-x-6 gap-y-3 py-4 sm:grid-cols-[1fr_15rem_11rem]"
                >
                  <div className="text-sm">
                    <p className="text-base font-medium">{c.customer_id}</p>
                    <p className="text-muted-foreground">
                      Group: {groupLabel(c.group)}, {plural(c.days_quiet, "day")} quiet
                    </p>
                  </div>
                  <TemplateSelect
                    id={`template-${c.customer_id}`}
                    label={`Template for customer ${c.customer_id}`}
                    templates={usable}
                    value={template.template_id}
                    disabled={starting}
                    onChange={(id) => setChosen({ ...chosen, [c.customer_id]: id })}
                  />
                  <div className="text-sm sm:text-right">
                    <p className="font-medium first-letter:uppercase">
                      {template.offer_texts[c.group]}
                    </p>
                    <p className="text-muted-foreground">
                      {template.valid_until
                        ? `Valid until ${formatDay(template.valid_until, true)}`
                        : "No last day"}
                    </p>
                  </div>
                </li>
              );
            })}
          </ul>
          {error && (
            <Notice tone={error.conflict ? "warning" : "error"} className="mt-5">
              No emails were written. {error.text.replace(/\.$/, "")}.{" "}
              {error.conflict && (
                <Link to="/email-approval" className={LINK}>
                  Go to Email approval
                </Link>
              )}
            </Notice>
          )}
          <div className="mt-5 flex flex-wrap items-center gap-3">
            <Button className="h-11 px-5" disabled={starting} onClick={start}>
              {starting ? "Starting…" : `Write ${plural(customers.length, "email")}`}
            </Button>
            {back}
            <p className="basis-full text-sm text-muted-foreground">
              Nothing is sent now. You read and approve every email first.
            </p>
          </div>
        </>
      )}
    </Panel>
  );
}
