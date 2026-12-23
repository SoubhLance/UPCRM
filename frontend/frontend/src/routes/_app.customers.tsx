import { createFileRoute } from "@tanstack/react-router";
import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Users } from "lucide-react";
import StatusBadge from "@/components/cards/StatusBadge";
import CustomerDialog from "@/components/CustomerDialog";
import DataTable, { Pager, type Column } from "@/components/DataTable";
import { ALL, FilterSelect, SearchField } from "@/components/Filters";
import PageHeader from "@/components/PageHeader";
import { useAuth } from "@/context/AuthContext";
import { useSegments } from "@/hooks/use-analytics";
import { useDebounced } from "@/hooks/use-debounced";
import { getCustomers } from "@/lib/api/customers";
import { formatMoney, formatNumber, humanize } from "@/lib/format";
import type { Customer } from "@/types";

export const Route = createFileRoute("/_app/customers")({
  component: Customers,
});

const PAGE_SIZE = 20;

const COLUMNS: Column<Customer>[] = [
  { header: "Name", cell: (c) => c.name },
  {
    header: "Email",
    from: "lg",
    cell: (c) => <span className="text-muted-foreground">{c.email_addr}</span>,
  },
  { header: "Segment", from: "sm", cell: (c) => <StatusBadge status={c.segment} /> },
  { header: "Orders", from: "md", align: "right", cell: (c) => formatNumber(c.total_orders) },
  { header: "Spent", align: "right", cell: (c) => formatMoney(c.total_spent) },
  {
    header: "Last order",
    align: "right",
    cell: (c) => `${formatNumber(c.days_since_last_order)} days ago`,
  },
];

function Customers() {
  const { user } = useAuth();
  const segments = useSegments();
  const [search, setSearch] = useState("");
  const [segment, setSegment] = useState(ALL);
  const [channel, setChannel] = useState(ALL);
  const [page, setPage] = useState(0);
  const [selected, setSelected] = useState<Customer | null>(null);
  const term = useDebounced(search.trim());

  const query = useQuery({
    queryKey: ["customers", term, segment, channel, page],
    queryFn: () =>
      getCustomers({
        search: term || undefined,
        segment: segment === ALL ? undefined : segment,
        channel: channel === ALL ? undefined : channel,
        limit: PAGE_SIZE,
        offset: page * PAGE_SIZE,
      }),
    placeholderData: keepPreviousData,
    retry: false,
  });

  // Every filter change starts again at the first page
  const filter = (set: (value: string) => void) => (value: string) => {
    set(value);
    setPage(0);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Customers"
        description="Everyone in your database. Open a customer to see the details."
      />
      <div className="flex flex-wrap gap-3">
        <SearchField
          value={search}
          onChange={filter(setSearch)}
          label={user?.role === "admin" ? "Search by name, email or phone" : "Search by name"}
        />
        <FilterSelect
          label="Segment"
          value={segment}
          onChange={filter(setSegment)}
          options={[
            { value: ALL, label: "All segments" },
            ...segments.map((s) => ({ value: s, label: humanize(s) })),
          ]}
        />
        <FilterSelect
          label="Preferred channel"
          value={channel}
          onChange={filter(setChannel)}
          options={[
            { value: ALL, label: "All channels" },
            { value: "email", label: "Email" },
            { value: "sms", label: "SMS" },
            { value: "whatsapp", label: "WhatsApp" },
          ]}
        />
      </div>
      <section className="card-elevated overflow-hidden rounded-2xl border bg-card">
        <DataTable
          label="Customers"
          rows={query.data}
          columns={COLUMNS}
          rowKey={(c) => c.customer_id}
          onOpen={setSelected}
          error={query.error}
          onRetry={query.refetch}
          empty={{
            icon: Users,
            title: "No customers found",
            description: "Try another search or remove a filter.",
          }}
        />
        {query.data && !query.isError && (
          <Pager page={page} onPage={setPage} count={query.data.length} pageSize={PAGE_SIZE} />
        )}
      </section>
      <CustomerDialog customer={selected} onClose={() => setSelected(null)} />
    </div>
  );
}
