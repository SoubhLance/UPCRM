import {
  createFileRoute,
  Link,
  Outlet,
  useChildMatches,
  useNavigate,
} from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { Megaphone } from "lucide-react";
import StatusBadge from "@/components/cards/StatusBadge";
import DataTable, { type Column } from "@/components/DataTable";
import PageHeader from "@/components/PageHeader";
import SimulatedNote from "@/components/SimulatedNote";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/context/AuthContext";
import { getCampaigns } from "@/lib/api/campaigns";
import { channelLabel, formatNumber, humanize, percent } from "@/lib/format";
import type { Campaign } from "@/types";

export const Route = createFileRoute("/_app/campaigns")({
  component: CampaignsPage,
});

const rate = (part: number, c: Campaign) =>
  c.sent_count ? `${percent(part, c.sent_count)}%` : "None";

const COLUMNS: Column<Campaign>[] = [
  { header: "Campaign", cell: (c) => c.campaign_name },
  { header: "Status", cell: (c) => <StatusBadge status={c.status} /> },
  { header: "Audience", from: "md", cell: (c) => (c.segment ? humanize(c.segment) : "None") },
  { header: "Channel", from: "lg", cell: (c) => channelLabel(c.channel) },
  { header: "Sent", from: "sm", align: "right", cell: (c) => formatNumber(c.sent_count) },
  { header: "Delivered", from: "lg", align: "right", cell: (c) => rate(c.delivered_count, c) },
  { header: "Opened", from: "sm", align: "right", cell: (c) => rate(c.opened_count, c) },
  { header: "Clicked", from: "md", align: "right", cell: (c) => rate(c.clicked_count, c) },
  { header: "Failed", from: "lg", align: "right", cell: (c) => formatNumber(c.failed_count) },
];

/** /campaigns/$id is a child of this route, so its page is shown in the Outlet. */
function CampaignsPage() {
  const detailIsOpen = useChildMatches().length > 0;
  return detailIsOpen ? <Outlet /> : <CampaignsList />;
}

function CampaignsList() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const query = useQuery({
    queryKey: ["campaigns"],
    queryFn: getCampaigns,
    retry: false,
    // Follow running campaigns until they end
    refetchInterval: (q) => (q.state.data?.some((c) => c.status === "running") ? 2000 : false),
  });
  const start = user?.role === "admin" && (
    <Button asChild className="h-11 px-5">
      <Link to="/inactive">Start a campaign</Link>
    </Button>
  );

  return (
    <div className="space-y-6">
      <PageHeader
        title="Campaigns"
        description="Try out campaigns and see simulated results. Drafts wait here until an admin launches them."
        actions={start}
      />
      <SimulatedNote />
      <section className="card-elevated overflow-hidden rounded-2xl border bg-card">
        <DataTable
          label="Campaigns"
          rows={query.data}
          columns={COLUMNS}
          rowKey={(c) => c.campaign_id}
          onOpen={(c) => navigate({ to: "/campaigns/$id", params: { id: String(c.campaign_id) } })}
          error={query.error}
          onRetry={query.refetch}
          empty={{
            icon: Megaphone,
            title: "No campaigns yet",
            description: "Campaigns for inactive customers show up here.",
            action: start,
          }}
        />
      </section>
    </div>
  );
}
