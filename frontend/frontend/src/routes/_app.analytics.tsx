import { createFileRoute, Link } from "@tanstack/react-router";
import { DollarSign, Megaphone, RefreshCw, Send, ShoppingCart, Users } from "lucide-react";
import StatCard from "@/components/cards/StatCard";
import BarList from "@/components/charts/BarList";
import CampaignChart from "@/components/charts/CampaignChart";
import MessageFunnel from "@/components/charts/MessageFunnel";
import RevenueChart from "@/components/charts/RevenueChart";
import PageHeader from "@/components/PageHeader";
import Panel from "@/components/Panel";
import SimulatedNote from "@/components/SimulatedNote";
import { EmptyState, ErrorState } from "@/components/StateMessage";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useAnalytics } from "@/hooks/use-analytics";
import { apiErrorMessage } from "@/lib/api/client";
import { formatMoney, formatMoneyShort, formatNumber, humanize } from "@/lib/format";
import type { Analytics } from "@/types";

export const Route = createFileRoute("/_app/analytics")({
  component: AnalyticsPage,
});

function AnalyticsPage() {
  const query = useAnalytics();
  return (
    <div className="space-y-6">
      <PageHeader
        title="Analytics"
        description="Sales, customer segments and simulated campaign results in more detail."
        actions={
          <Button
            variant="outline"
            className="h-11 px-5"
            onClick={() => query.refetch()}
            disabled={query.isFetching}
          >
            <RefreshCw className={query.isFetching ? "animate-spin" : ""} /> Refresh
          </Button>
        }
      />
      {query.isPending ? (
        <div role="status" aria-label="Loading analytics" className="space-y-6">
          <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
            {Array.from({ length: 4 }, (_, i) => (
              <Skeleton key={i} className="h-32 rounded-2xl" />
            ))}
          </div>
          <Skeleton className="h-80 rounded-2xl" />
          <Skeleton className="h-80 rounded-2xl" />
        </div>
      ) : query.isError ? (
        <section className="card-elevated rounded-2xl border bg-card">
          <ErrorState
            title="Analytics could not be loaded"
            message={apiErrorMessage(query.error, "Something went wrong on the server.")}
            onRetry={query.refetch}
          />
        </section>
      ) : (
        <Charts data={query.data} />
      )}
    </div>
  );
}

function Charts({ data: { kpis, charts } }: { data: Analytics }) {
  const stage = (name: string) => charts.delivery_funnel.find((s) => s.stage === name)?.value ?? 0;
  const segments = charts.segment_distribution
    .map((s) => ({ name: humanize(s.name), value: s.value }))
    .sort((a, b) => b.value - a.value);
  return (
    <>
      <div className="grid grid-cols-1 gap-4 min-[360px]:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Revenue"
          value={formatMoneyShort(kpis.total_revenue)}
          exact={formatMoney(kpis.total_revenue)}
          icon={DollarSign}
          note="All time"
        />
        <StatCard label="Orders" value={kpis.total_orders} icon={ShoppingCart} note="All time" />
        <StatCard
          label="Customers"
          value={kpis.total_customers}
          icon={Users}
          note={`${formatNumber(kpis.inactive_customers)} inactive`}
        />
        <StatCard
          label="Simulated messages"
          value={kpis.emails_sent}
          icon={Send}
          note={`${formatNumber(kpis.total_campaigns)} ${kpis.total_campaigns === 1 ? "campaign" : "campaigns"}`}
        />
      </div>

      <Panel title="Revenue per day" note="The last 30 days that have orders">
        <RevenueChart trend={charts.sales_trend} />
      </Panel>

      <div className="grid gap-6 lg:grid-cols-2">
        <Panel title="Customers per segment">
          {segments.length === 0 ? (
            <EmptyState icon={Users} title="No customers yet" />
          ) : (
            <BarList items={segments} format={formatNumber} />
          )}
        </Panel>
        <Panel title="Revenue per category" note="The 10 best categories">
          {charts.top_categories.length === 0 ? (
            <EmptyState icon={ShoppingCart} title="No orders yet" />
          ) : (
            <BarList items={charts.top_categories} format={formatMoneyShort} />
          )}
        </Panel>
      </div>

      <SimulatedNote />
      <Panel
        title="Campaign comparison"
        note="Simulated messages per campaign, for the last 8 campaigns"
        action={
          <Link
            to="/campaigns"
            className="-my-3 rounded-md py-3 text-sm font-medium whitespace-nowrap text-primary underline-offset-4 outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring"
          >
            All campaigns
          </Link>
        }
      >
        {charts.campaign_performance.length === 0 ? (
          <EmptyState icon={Megaphone} title="No campaigns yet" />
        ) : (
          <CampaignChart campaigns={charts.campaign_performance} />
        )}
      </Panel>

      {kpis.emails_sent > 0 && (
        <Panel title="Message results" note="Simulated, all campaigns together">
          <MessageFunnel
            sent={stage("Sent")}
            delivered={stage("Delivered")}
            opened={stage("Opened")}
            clicked={stage("Clicked")}
          />
        </Panel>
      )}
    </>
  );
}
