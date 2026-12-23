import { createFileRoute } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { UserRoundSearch } from "lucide-react";
import AdminOnly from "@/components/AdminOnly";
import StatusBadge from "@/components/cards/StatusBadge";
import DataTable, { Pager, type Column } from "@/components/DataTable";
import { ALL, FilterSelect } from "@/components/Filters";
import Notice from "@/components/Notice";
import PageHeader from "@/components/PageHeader";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import ChooseTemplates from "@/components/winback/ChooseTemplates";
import SendModeBanner from "@/components/winback/SendModeBanner";
import { getAtRisk } from "@/lib/api/agent";
import { formatNumber, humanize, plural } from "@/lib/format";
import { groupLabel } from "@/lib/winback";
import type { AtRiskCustomer, Risk } from "@/types";

export const Route = createFileRoute("/_app/at-risk")({
  component: AtRiskPage,
});

const PAGE_SIZE = 20;

interface Choice {
  isChosen: (customer: AtRiskCustomer) => boolean;
  /** No more customers can be added. */
  full: boolean;
  toggle: (customer: AtRiskCustomer) => void;
}

const columns = ({ isChosen, full, toggle }: Choice): Column<AtRiskCustomer>[] => [
  {
    header: "Customer",
    cell: (c) => (
      // The whole cell can be clicked, also on a phone
      <label
        className={`-my-2 flex min-h-13 items-center gap-3 py-2 ${c.recently_emailed ? "" : "cursor-pointer"}`}
      >
        <Checkbox
          className="h-5 w-5"
          checked={isChosen(c)}
          disabled={!isChosen(c) && (full || c.recently_emailed)}
          onCheckedChange={() => toggle(c)}
        />
        <span>
          <span className="font-medium">{c.customer_id}</span>
          {/* The columns that do not fit on a phone */}
          <span className="block text-xs text-muted-foreground md:hidden">
            {humanize(c.buyer_type)}, {plural(c.orders, "order")}
            <span className="sm:hidden">
              , group: {groupLabel(c.group).toLowerCase()}
              {c.last_email_status &&
                `, last email: ${humanize(c.last_email_status).toLowerCase()}`}
            </span>
          </span>
          {c.recently_emailed && (
            <span className="block text-xs text-muted-foreground">Emailed in the last 30 days</span>
          )}
        </span>
      </label>
    ),
  },
  { header: "Risk", cell: (c) => <StatusBadge status={c.risk} /> },
  { header: "Group", from: "sm", cell: (c) => groupLabel(c.group) },
  { header: "Days quiet", align: "right", cell: (c) => formatNumber(c.days_quiet) },
  { header: "Orders", from: "md", align: "right", cell: (c) => formatNumber(c.orders) },
  { header: "Buyer type", from: "md", cell: (c) => humanize(c.buyer_type) },
  {
    header: "Last email",
    from: "sm",
    cell: (c) => <StatusBadge status={c.last_email_status ?? undefined} />,
  },
];

function AtRiskPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="At risk"
        description="Customers who may not come back, with the best ones to win back first."
      />
      <AdminOnly>
        <AtRiskList />
      </AdminOnly>
    </div>
  );
}

function AtRiskList() {
  const [risk, setRisk] = useState<string>(ALL);
  const [page, setPage] = useState(0);
  // The customers themselves, because they can come from different pages
  const [chosen, setChosen] = useState<AtRiskCustomer[]>([]);
  const [writing, setWriting] = useState(false);
  const top = useRef<HTMLDivElement>(null);
  const wasWriting = useRef(false);
  const query = useQuery({
    queryKey: ["agent", "at-risk", risk, page],
    queryFn: () =>
      getAtRisk({
        risk: risk === ALL ? undefined : (risk as Risk),
        limit: PAGE_SIZE,
        offset: page * PAGE_SIZE,
      }),
    placeholderData: keepPreviousData,
    retry: false,
  });

  const max = query.data?.max_chosen ?? 0;
  const isChosen = (c: AtRiskCustomer) => chosen.some((x) => x.customer_id === c.customer_id);
  const toggle = (c: AtRiskCustomer) =>
    setChosen(isChosen(c) ? chosen.filter((x) => x.customer_id !== c.customer_id) : [...chosen, c]);

  // The view changes, so go to its start
  useEffect(() => {
    if (writing || wasWriting.current) {
      top.current?.focus();
      window.scrollTo({ top: 0 });
    }
    wasWriting.current = writing;
  }, [writing]);

  if (writing) {
    return (
      <div ref={top} tabIndex={-1} className="space-y-6 outline-none">
        <SendModeBanner dryRun={query.isError ? undefined : query.data?.dry_run} />
        <ChooseTemplates customers={chosen} onBack={() => setWriting(false)} />
      </div>
    );
  }

  return (
    <div ref={top} tabIndex={-1} className="space-y-6 outline-none">
      <SendModeBanner dryRun={query.isError ? undefined : query.data?.dry_run} />
      <Notice tone="info">
        These customers come from the Online Retail data, so their numbers do not match the All
        customers page.
      </Notice>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
        <FilterSelect
          label="Filter by risk"
          value={risk}
          onChange={(value) => {
            setRisk(value);
            setPage(0);
          }}
          options={[
            { value: ALL, label: "Every risk" },
            { value: "high", label: "High risk" },
            { value: "medium", label: "Medium risk" },
            { value: "low", label: "Low risk" },
          ]}
        />
        <p className="basis-full text-sm text-muted-foreground sm:flex-1 sm:basis-0">
          Risk compares a customer with the other customers. It is not a percentage. The group
          decides the offer.
        </p>
        <p className="text-sm text-muted-foreground" aria-live="polite">
          {query.data && !query.isError && plural(query.data.total, "customer")}
        </p>
      </div>
      {query.data && (
        <p className="px-1 text-sm">
          Tick up to {max} customers to write to them. Customers emailed in the last 30 days cannot
          be ticked, so nobody gets too many emails.
        </p>
      )}
      <section className="card-elevated overflow-hidden rounded-2xl border bg-card">
        <DataTable
          label="Customers at risk"
          rows={query.data?.customers}
          columns={columns({ isChosen, full: chosen.length >= max, toggle })}
          rowKey={(c) => c.customer_id}
          error={query.error}
          onRetry={query.refetch}
          empty={{
            icon: UserRoundSearch,
            title: "No customers here",
            description: risk === ALL ? "The data has no customers." : "Try another risk.",
          }}
        />
        {query.data && !query.isError && (
          <Pager
            page={page}
            onPage={setPage}
            count={query.data.customers.length}
            pageSize={PAGE_SIZE}
            total={query.data.total}
          />
        )}
      </section>
      {chosen.length > 0 && (
        <div
          role="region"
          aria-label="Chosen customers"
          className="card-elevated sticky bottom-4 z-10 flex flex-wrap items-center justify-between gap-3 rounded-2xl border bg-card px-5 py-3"
        >
          <p className="min-w-0 text-sm" aria-live="polite">
            <span className="font-medium">
              {chosen.length} of {max} chosen
            </span>
            <span className="block break-words text-muted-foreground">
              {chosen.map((c) => c.customer_id).join(", ")}
              {chosen.length >= max && ". Untick one to choose another."}
            </span>
          </p>
          <div className="flex gap-3">
            <Button variant="outline" className="h-11 px-5" onClick={() => setChosen([])}>
              Clear
            </Button>
            <Button className="h-11 px-5" onClick={() => setWriting(true)}>
              Write emails
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
