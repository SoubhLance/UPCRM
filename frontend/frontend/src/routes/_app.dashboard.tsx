import { createFileRoute, Link } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { DollarSign, Megaphone, ShoppingCart, Upload, Users, UserX } from "lucide-react";
import StatCard from "@/components/cards/StatCard";
import StatusBadge from "@/components/cards/StatusBadge";
import MessageFunnel from "@/components/charts/MessageFunnel";
import RevenueChart from "@/components/charts/RevenueChart";
import PageHeader from "@/components/PageHeader";
import Panel from "@/components/Panel";
import SimulatedNote from "@/components/SimulatedNote";
import { EmptyState, ErrorState } from "@/components/StateMessage";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useAuth } from "@/context/AuthContext";
import { useAnalytics } from "@/hooks/use-analytics";
import { getCampaigns } from "@/lib/api/campaigns";
import { apiErrorMessage } from "@/lib/api/client";
import {
  channelLabel,
  formatMoney,
  formatMoneyShort,
  formatNumber,
  humanize,
  percent,
} from "@/lib/format";
import type { Analytics, Campaign } from "@/types";

export const Route = createFileRoute("/_app/dashboard")({
  component: Dashboard,
});

function Dashboard() {
  const { user } = useAuth();
  const analytics = useAnalytics();
  const campaigns = useQuery({ queryKey: ["campaigns"], queryFn: getCampaigns, retry: false });

  return (
    <div className="space-y-6">
      <PageHeader
        title="Dashboard"
        description="How your customers are doing, and the simulated results of your campaigns."
        actions={
          <Button asChild className="h-11 px-5">
            <Link to="/inactive">See inactive customers</Link>
          </Button>
        }
      />

      {analytics.isPending ? (
        <NumbersSkeleton />
      ) : analytics.isError ? (
        <Panel title="Customers and sales">
          <ErrorState
            title="The numbers could not be loaded"
            message={apiErrorMessage(analytics.error, "Something went wrong on the server.")}
            onRetry={() => analytics.refetch()}
          />
        </Panel>
      ) : analytics.data.kpis.total_customers === 0 ? (
        <NoCustomers />
      ) : (
        <Numbers data={analytics.data} />
      )}

      <Panel
        title="Recent campaigns"
        note="Simulated results"
        action={
          <Link
            to="/campaigns"
            className="-my-3 rounded-md py-3 text-sm font-medium text-primary underline-offset-4 outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring"
          >
            All campaigns
          </Link>
        }
      >
        {campaigns.isPending ? (
          <div className="space-y-3" role="status" aria-label="Loading campaigns">
            {Array.from({ length: 4 }, (_, i) => (
              <Skeleton key={i} className="h-12" />
            ))}
          </div>
        ) : campaigns.isError ? (
          <ErrorState
            title="Campaigns could not be loaded"
            message={apiErrorMessage(campaigns.error, "Something went wrong on the server.")}
            onRetry={() => campaigns.refetch()}
          />
        ) : campaigns.data.length === 0 ? (
          <EmptyState
            icon={Megaphone}
            title="No campaigns yet"
            description={
              user?.role === "admin"
                ? "Start one from the Inactive page. Its results will show up here."
                : "When an admin starts one, its results will show up here."
            }
          />
        ) : (
          <RecentCampaigns campaigns={campaigns.data.slice(0, 6)} />
        )}
      </Panel>
    </div>
  );
}

function Numbers({ data }: { data: Analytics }) {
  const { kpis, charts } = data;
  const stage = (name: string) => charts.delivery_funnel.find((s) => s.stage === name)?.value ?? 0;
  const funnel = {
    sent: stage("Sent"),
    delivered: stage("Delivered"),
    opened: stage("Opened"),
    clicked: stage("Clicked"),
  };
  const inactiveShare = percent(kpis.inactive_customers, kpis.total_customers);
  return (
    <>
      <div className="grid grid-cols-1 gap-4 min-[360px]:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Customers"
          value={kpis.total_customers}
          icon={Users}
          note={`${formatNumber(kpis.active_customers)} active`}
        />
        <StatCard
          label="Inactive"
          value={kpis.inactive_customers}
          icon={UserX}
          note={`${inactiveShare}% of customers`}
        />
        <StatCard label="Orders" value={kpis.total_orders} icon={ShoppingCart} note="All time" />
        <StatCard
          label="Revenue"
          value={formatMoneyShort(kpis.total_revenue)}
          exact={formatMoney(kpis.total_revenue)}
          icon={DollarSign}
          note={`${formatMoney(kpis.total_orders ? kpis.total_revenue / kpis.total_orders : 0)} per order`}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Panel
          title="Revenue per day"
          note="The last 30 days that have orders"
          className="lg:col-span-2"
        >
          <RevenueChart trend={charts.sales_trend} />
        </Panel>
        <Panel title="Active and inactive" note="Inactive means no order for more than 90 days">
          <ActiveSplit active={kpis.active_customers} inactive={kpis.inactive_customers} />
        </Panel>
      </div>

      <SimulatedNote />
      <Panel
        title="Message results"
        note={`Simulated, from ${formatNumber(kpis.total_campaigns)} ${kpis.total_campaigns === 1 ? "campaign" : "campaigns"}`}
      >
        {kpis.emails_sent === 0 ? (
          <EmptyState
            icon={Megaphone}
            title="No simulated messages yet"
            description="After your first campaign you will see how many were delivered, opened and clicked."
          />
        ) : (
          <MessageFunnel {...funnel} />
        )}
      </Panel>
    </>
  );
}

function ActiveSplit({ active, inactive }: { active: number; inactive: number }) {
  const rows = [
    { label: "Active", value: active, color: "bg-chart-2" },
    { label: "Inactive", value: inactive, color: "bg-chart-1" },
  ];
  return (
    <div className="flex flex-1 flex-col">
      <div className="flex min-h-12 max-h-20 flex-1 gap-0.5" aria-hidden="true">
        {rows
          .filter((row) => row.value > 0)
          .map((row) => (
            <div
              key={row.label}
              className={`min-w-1 basis-0 first:rounded-l-md last:rounded-r-md ${row.color}`}
              style={{ flexGrow: row.value }}
            />
          ))}
      </div>
      <dl className="mt-auto divide-y pt-5">
        {rows.map((row) => (
          <div key={row.label} className="flex items-center gap-2.5 py-3">
            <span className={`size-2.5 rounded-full ${row.color}`} aria-hidden="true" />
            <dt className="text-sm">{row.label}</dt>
            <dd className="ml-auto text-right text-sm tabular-nums">
              <span className="font-semibold">{formatNumber(row.value)}</span>
              <span className="ml-2 inline-block w-10 text-muted-foreground">
                {percent(row.value, active + inactive)}%
              </span>
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function RecentCampaigns({ campaigns }: { campaigns: Campaign[] }) {
  return (
    <ul className="-my-3 divide-y">
      {campaigns.map((c) => (
        <li key={c.campaign_id}>
          <Link
            to="/campaigns/$id"
            params={{ id: String(c.campaign_id) }}
            className="-mx-2 flex items-center gap-4 rounded-lg px-2 py-3.5 outline-none hover:bg-secondary focus-visible:ring-2 focus-visible:ring-ring"
          >
            <div className="min-w-0 flex-1">
              <p className="truncate font-medium">{c.campaign_name}</p>
              <p className="mt-0.5 truncate text-sm text-muted-foreground">
                {c.segment ? humanize(c.segment) : "No segment"},{" "}
                {channelLabel(c.channel).toLowerCase()}
              </p>
            </div>
            <p className="hidden text-right text-sm text-muted-foreground tabular-nums sm:block">
              {c.sent_count > 0
                ? `Simulated: ${c.sent_count} sent, ${percent(c.opened_count, c.sent_count)}% opened`
                : "Not sent"}
            </p>
            <StatusBadge status={c.status} />
          </Link>
        </li>
      ))}
    </ul>
  );
}

function NoCustomers() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  return (
    <section className="card-elevated rounded-2xl border bg-card">
      <EmptyState
        icon={Upload}
        title="No customers yet"
        description={
          isAdmin
            ? "Upload a customer file first, then your orders. The numbers appear here."
            : "Ask an admin to upload the customer data."
        }
        action={
          isAdmin && (
            <Button asChild className="h-11 px-5">
              <Link to="/upload">Upload data</Link>
            </Button>
          )
        }
      />
    </section>
  );
}

function NumbersSkeleton() {
  return (
    <div role="status" aria-label="Loading numbers" className="space-y-6">
      <div className="grid grid-cols-1 gap-4 min-[360px]:grid-cols-2 xl:grid-cols-4">
        {Array.from({ length: 4 }, (_, i) => (
          <Skeleton key={i} className="h-36 rounded-2xl" />
        ))}
      </div>
      <div className="grid gap-6 lg:grid-cols-3">
        <Skeleton className="h-80 rounded-2xl lg:col-span-2" />
        <Skeleton className="h-80 rounded-2xl" />
      </div>
    </div>
  );
}
