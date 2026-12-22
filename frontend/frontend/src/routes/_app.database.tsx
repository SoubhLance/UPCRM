import { createFileRoute } from "@tanstack/react-router";
import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Database, Download, RefreshCw } from "lucide-react";
import StatusBadge from "@/components/cards/StatusBadge";
import DataTable, { Pager, type Column } from "@/components/DataTable";
import { ALL, FilterSelect, SearchField } from "@/components/Filters";
import PageHeader from "@/components/PageHeader";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useAnalytics, useSegments } from "@/hooks/use-analytics";
import { useDebounced } from "@/hooks/use-debounced";
import { getCampaignEvents, getCampaigns } from "@/lib/api/campaigns";
import { getCustomers } from "@/lib/api/customers";
import { getOrders } from "@/lib/api/orders";
import { downloadCsv } from "@/lib/csv";
import { channelLabel, formatMoney, formatNumber, humanize } from "@/lib/format";
import type { Campaign, CampaignEvent, Customer, Order } from "@/types";

export const Route = createFileRoute("/_app/database")({
  component: DatabasePage,
});

const PAGE_SIZE = 20;

type Cell = string | number | boolean | null | undefined;

const time = (value?: string) => (value ? value.replace("T", " ").slice(0, 16) : "None");

function DatabasePage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="Database"
        description="Look through the stored tables. Open a row to see every field."
      />
      <Tabs defaultValue="customers">
        <div className="overflow-x-auto">
          <TabsList className="h-14">
            <TabsTrigger value="customers">Customers</TabsTrigger>
            <TabsTrigger value="orders">Orders</TabsTrigger>
            <TabsTrigger value="campaigns">Campaigns</TabsTrigger>
            <TabsTrigger value="events">Events</TabsTrigger>
          </TabsList>
        </div>
        <TabsContent value="customers" className="mt-5">
          <CustomersTable />
        </TabsContent>
        <TabsContent value="orders" className="mt-5">
          <OrdersTable />
        </TabsContent>
        <TabsContent value="campaigns" className="mt-5">
          <CampaignsTable />
        </TabsContent>
        <TabsContent value="events" className="mt-5">
          <EventsTable />
        </TabsContent>
      </Tabs>
    </div>
  );
}

function CustomersTable() {
  const segments = useSegments();
  return (
    <TableView<Customer>
      name="customers"
      searchLabel="Search customers by name"
      filter={{
        label: "Segment",
        all: "All segments",
        options: segments.map((s) => ({ value: s, label: humanize(s) })),
      }}
      load={(search, segment, limit, offset) => getCustomers({ search, segment, limit, offset })}
      id={(c) => c.customer_id}
      columns={[
        { header: "ID", cell: (c) => c.customer_id },
        { header: "Name", cell: (c) => c.name },
        { header: "Email", from: "lg", cell: (c) => c.email_addr },
        { header: "Segment", from: "sm", cell: (c) => <StatusBadge status={c.segment} /> },
        { header: "Orders", from: "md", align: "right", cell: (c) => formatNumber(c.total_orders) },
        { header: "Spent", align: "right", cell: (c) => formatMoney(c.total_spent) },
      ]}
    />
  );
}

function OrdersTable() {
  const { data } = useAnalytics();
  return (
    <TableView<Order>
      name="orders"
      searchLabel="Search by category, order ID or customer ID"
      filter={{
        label: "Category",
        all: "All categories",
        options: (data?.charts.top_categories ?? []).map((c) => ({ value: c.name, label: c.name })),
      }}
      load={(search, category, limit, offset) => getOrders({ search, category, limit, offset })}
      id={(o) => o.order_id}
      columns={[
        { header: "ID", cell: (o) => o.order_id },
        { header: "Customer ID", from: "sm", cell: (o) => o.customer_id },
        { header: "Date", from: "md", cell: (o) => time(o.purchase_date) },
        { header: "Category", cell: (o) => o.product_category },
        { header: "Quantity", from: "md", align: "right", cell: (o) => o.quantity },
        { header: "Total", align: "right", cell: (o) => formatMoney(o.total_amount) },
      ]}
    />
  );
}

function CampaignsTable() {
  return (
    <TableView<Campaign>
      name="campaigns"
      searchLabel="Search campaigns by name"
      filter={{
        label: "Status",
        all: "All statuses",
        options: ["draft", "running", "completed", "failed"].map((s) => ({
          value: s,
          label: humanize(s),
        })),
      }}
      // The backend sends all campaigns at once, so search and pages happen here
      load={async (search, status, limit, offset) =>
        (await getCampaigns())
          .filter(
            (c) =>
              (!search || c.campaign_name.toLowerCase().includes(search.toLowerCase())) &&
              (!status || c.status === status),
          )
          .slice(offset, offset + limit)
      }
      id={(c) => c.campaign_id}
      columns={[
        { header: "ID", cell: (c) => c.campaign_id },
        { header: "Name", cell: (c) => c.campaign_name },
        { header: "Status", cell: (c) => <StatusBadge status={c.status} /> },
        { header: "Channel", from: "md", cell: (c) => channelLabel(c.channel) },
        { header: "Sent", from: "sm", align: "right", cell: (c) => formatNumber(c.sent_count) },
        { header: "Failed", from: "md", align: "right", cell: (c) => formatNumber(c.failed_count) },
      ]}
    />
  );
}

function EventsTable() {
  return (
    <TableView<CampaignEvent>
      name="campaign_events"
      searchLabel="Search by customer, campaign, status or channel"
      load={async (search, _filter, limit, offset) =>
        (await getCampaignEvents({ search, limit, offset })).map((event) => {
          // The backend makes these two up from the message. They are not stored anywhere.
          const { offer_code: _code, template_name: _template, ...stored } = event;
          return stored;
        })
      }
      id={(e) => e.event_id}
      columns={[
        { header: "ID", cell: (e) => e.event_id },
        { header: "Customer", cell: (e) => e.customer_name },
        { header: "Status", cell: (e) => <StatusBadge status={e.status} /> },
        { header: "Channel", from: "md", cell: (e) => channelLabel(e.channel) },
        { header: "Campaign ID", from: "lg", align: "right", cell: (e) => e.campaign_id },
        { header: "Time", from: "sm", align: "right", cell: (e) => time(e.event_time) },
      ]}
    />
  );
}

interface TableViewProps<T> {
  /** Used for the cache and for the name of the exported file. */
  name: string;
  searchLabel: string;
  filter?: { label: string; all: string; options: { value: string; label: string }[] };
  load: (
    search: string | undefined,
    filter: string | undefined,
    limit: number,
    offset: number,
  ) => Promise<T[]>;
  id: (row: T) => number;
  columns: Column<T>[];
}

/** One database table with search, filter, pages, export and a view of the whole row. */
function TableView<T extends object>({
  name,
  searchLabel,
  filter,
  load,
  id,
  columns,
}: TableViewProps<T>) {
  const [search, setSearch] = useState("");
  const [choice, setChoice] = useState(ALL);
  const [page, setPage] = useState(0);
  const [selected, setSelected] = useState<T | null>(null);
  const term = useDebounced(search.trim());

  const query = useQuery({
    queryKey: ["database", name, term, choice, page],
    queryFn: () =>
      load(term || undefined, choice === ALL ? undefined : choice, PAGE_SIZE, page * PAGE_SIZE),
    placeholderData: keepPreviousData,
    retry: false,
  });

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap gap-3">
        <SearchField
          value={search}
          onChange={(value) => {
            setSearch(value);
            setPage(0);
          }}
          label={searchLabel}
        />
        {filter && (
          <FilterSelect
            label={filter.label}
            value={choice}
            onChange={(value) => {
              setChoice(value);
              setPage(0);
            }}
            options={[{ value: ALL, label: filter.all }, ...filter.options]}
          />
        )}
        <Button
          variant="outline"
          className="h-11"
          disabled={!query.data?.length || query.isPlaceholderData}
          onClick={() => downloadCsv(name, (query.data ?? []) as Record<string, Cell>[])}
        >
          <Download /> Export this page
        </Button>
        <Button
          variant="outline"
          className="size-11"
          aria-label="Refresh"
          disabled={query.isFetching}
          onClick={() => query.refetch()}
        >
          <RefreshCw className={query.isFetching ? "animate-spin" : ""} />
        </Button>
      </div>
      <section className="card-elevated overflow-hidden rounded-2xl border bg-card">
        <DataTable
          label={humanize(name)}
          rows={query.data}
          columns={columns}
          rowKey={id}
          onOpen={setSelected}
          error={query.error}
          onRetry={query.refetch}
          empty={{
            icon: Database,
            title: "No rows found",
            description:
              term || choice !== ALL
                ? "Try another search or remove the filter."
                : "This table is still empty.",
          }}
        />
        {query.data && !query.isError && (
          <Pager page={page} onPage={setPage} count={query.data.length} pageSize={PAGE_SIZE} />
        )}
      </section>
      <Dialog open={selected !== null} onOpenChange={(open) => !open && setSelected(null)}>
        <DialogContent>
          {selected && (
            <>
              <DialogHeader>
                <DialogTitle>Row {id(selected)}</DialogTitle>
                <DialogDescription>{humanize(name)} table</DialogDescription>
              </DialogHeader>
              <dl className="divide-y text-sm">
                {Object.entries(selected).map(([field, value]) => (
                  <div key={field} className="flex justify-between gap-6 py-2.5">
                    <dt className="shrink-0 text-muted-foreground">{humanize(field)}</dt>
                    <dd className="min-w-0 text-right font-medium break-words">
                      {value === null || value === "" ? (
                        <span className="font-normal text-muted-foreground">Empty</span>
                      ) : typeof value === "boolean" ? (
                        value ? (
                          "Yes"
                        ) : (
                          "No"
                        )
                      ) : (
                        String(value)
                      )}
                    </dd>
                  </div>
                ))}
              </dl>
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
