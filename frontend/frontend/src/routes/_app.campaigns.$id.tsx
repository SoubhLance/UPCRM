import { createFileRoute, Link } from "@tanstack/react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { isAxiosError } from "axios";
import { ArrowLeft, Megaphone, Send } from "lucide-react";
import { toast } from "sonner";
import StatusBadge from "@/components/cards/StatusBadge";
import MessageFunnel from "@/components/charts/MessageFunnel";
import PageHeader from "@/components/PageHeader";
import Panel from "@/components/Panel";
import SimulatedNote from "@/components/SimulatedNote";
import { EmptyState, ErrorState } from "@/components/StateMessage";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useAuth } from "@/context/AuthContext";
import { getCampaign, launchCampaign } from "@/lib/api/campaigns";
import { apiErrorMessage } from "@/lib/api/client";
import { channelLabel, formatDay, humanize } from "@/lib/format";
import type { Campaign } from "@/types";

export const Route = createFileRoute("/_app/campaigns/$id")({
  component: CampaignDetails,
});

function CampaignDetails() {
  const { id } = Route.useParams();
  const query = useQuery({
    queryKey: ["campaigns", id],
    queryFn: () => getCampaign(Number(id)),
    retry: false,
    // Follow a running campaign until it is completed or failed
    refetchInterval: (q) => (q.state.data?.status === "running" ? 2000 : false),
  });

  // 422 means that the address does not contain a number
  const notFound =
    isAxiosError(query.error) && [404, 422].includes(query.error.response?.status ?? 0);

  return (
    <div className="space-y-6">
      <Link
        to="/campaigns"
        className="-mt-2 inline-flex min-h-11 items-center gap-1.5 rounded-md text-sm font-medium text-primary outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring"
      >
        <ArrowLeft size={16} aria-hidden="true" /> All campaigns
      </Link>
      {query.isPending ? (
        <div role="status" aria-label="Loading campaign" className="space-y-6">
          <Skeleton className="h-32 rounded-2xl" />
          <Skeleton className="h-44 rounded-2xl" />
        </div>
      ) : query.isError ? (
        <section className="card-elevated rounded-2xl border bg-card">
          {notFound ? (
            <EmptyState icon={Megaphone} title="This campaign does not exist" />
          ) : (
            <ErrorState
              title="The campaign could not be loaded"
              message={apiErrorMessage(query.error, "Something went wrong on the server.")}
              onRetry={query.refetch}
            />
          )}
        </section>
      ) : (
        <Details campaign={query.data} />
      )}
    </div>
  );
}

function Details({ campaign: c }: { campaign: Campaign }) {
  const { user } = useAuth();
  const isDraft = c.status === "draft";
  return (
    <>
      <PageHeader
        title={c.campaign_name}
        description={
          c.status === "running"
            ? "The simulation is running. This page updates by itself."
            : undefined
        }
        actions={
          <div className="flex items-center gap-3">
            <StatusBadge status={c.status} />
            {isDraft && user?.role === "admin" && <LaunchButton campaign={c} />}
          </div>
        }
      />
      <SimulatedNote />
      <Panel title="Results" note="Simulated">
        {c.sent_count === 0 ? (
          <EmptyState
            icon={Send}
            title={isDraft ? "Not sent yet" : "No messages sent"}
            description={
              isDraft
                ? "Read the message below. An admin can launch the campaign when it is ready."
                : undefined
            }
          />
        ) : (
          <MessageFunnel
            sent={c.sent_count}
            delivered={c.delivered_count}
            opened={c.opened_count}
            clicked={c.clicked_count}
            failed={c.failed_count}
          />
        )}
      </Panel>
      <div className="grid gap-6 lg:grid-cols-3">
        <Panel title="Message" className="lg:col-span-2">
          <p className="max-w-prose leading-relaxed break-words whitespace-pre-line">{c.message}</p>
        </Panel>
        <Panel title="Details">
          <dl className="-my-3 divide-y text-sm">
            {[
              ["Audience", c.segment ? humanize(c.segment) : "None"],
              ["Channel", channelLabel(c.channel)],
              ["Created", c.created_at ? formatDay(c.created_at, true) : "Unknown"],
            ].map(([label, value]) => (
              <div key={label} className="flex justify-between gap-4 py-3">
                <dt className="text-muted-foreground">{label}</dt>
                <dd className="text-right font-medium">{value}</dd>
              </div>
            ))}
          </dl>
        </Panel>
      </div>
    </>
  );
}

function LaunchButton({ campaign }: { campaign: Campaign }) {
  const queryClient = useQueryClient();
  const launch = useMutation({
    mutationFn: () => launchCampaign(campaign.campaign_id),
    onSuccess: () => toast.success("Campaign started"),
    onError: (err) => toast.error(apiErrorMessage(err, "The campaign could not be launched")),
    // Also after an error: someone else may have launched it already
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ["campaigns"] });
      queryClient.invalidateQueries({ queryKey: ["analytics"] });
    },
  });
  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>
        <Button className="h-11 px-5" disabled={launch.isPending}>
          {launch.isPending ? "Launching…" : "Launch"}
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Launch this campaign?</AlertDialogTitle>
          <AlertDialogDescription>
            "{campaign.campaign_name}" starts right away and cannot be stopped. Delivery is
            simulated, so no customer gets a real message.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel className="h-11">Cancel</AlertDialogCancel>
          <AlertDialogAction className="h-11" onClick={() => launch.mutate()}>
            Launch campaign
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
