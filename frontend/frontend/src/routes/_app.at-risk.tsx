import { createFileRoute } from "@tanstack/react-router";
import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { UserRoundSearch } from "lucide-react";
import AdminOnly from "@/components/AdminOnly";
import StatusBadge from "@/components/cards/StatusBadge";
import DataTable, { Pager, type Column } from "@/components/DataTable";
import { ALL, FilterSelect } from "@/components/Filters";
import Notice from "@/components/Notice";
import PageHeader from "@/components/PageHeader";
import SendModeBanner from "@/components/winback/SendModeBanner";
import { getAtRisk } from "@/lib/api/agent";
import { formatNumber, humanize, plural } from "@/lib/format";
import { groupLabel } from "@/lib/winback";
import type { AtRiskCustomer, Risk } from "@/types";

export const Route = createFileRoute("/_app/at-risk")({
  component: AtRiskPage,
});

const PAGE_SIZE = 20;

const COLUMNS: Column<AtRiskCustomer>[] = [
  {
    header: "Customer",
    cell: (c) => (
      <>
        <span className="font-medium">{c.customer_id}</span>
        {/* The columns that do not fit on a phone */}
        <span className="block text-xs text-muted-foreground md:hidden">
          {humanize(c.buyer_type)}, {plural(c.orders, "order")}
          <span className="sm:hidden">
            , group: {groupLabel(c.group).toLowerCase()}
            {c.last_email_status && `, last email: ${humanize(c.last_email_status).toLowerCase()}`}
          </span>
        </span>
      </>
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

  return (
    <>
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
      <section className="card-elevated overflow-hidden rounded-2xl border bg-card">
        <DataTable
          label="Customers at risk"
          rows={query.data?.customers}
          columns={COLUMNS}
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
    </>
  );
}
