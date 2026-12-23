import { createFileRoute, useNavigate } from "@tanstack/react-router";
import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, UserCheck } from "lucide-react";
import CustomerDialog from "@/components/CustomerDialog";
import DataTable, { Pager, type Column } from "@/components/DataTable";
import { SearchField } from "@/components/Filters";
import PageHeader from "@/components/PageHeader";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { useAuth } from "@/context/AuthContext";
import { useNotifications } from "@/context/NotificationContext";
import { useAnalytics } from "@/hooks/use-analytics";
import { useDebounced } from "@/hooks/use-debounced";
import { createCampaign } from "@/lib/api/campaigns";
import { apiErrorMessage } from "@/lib/api/client";
import { getCustomers } from "@/lib/api/customers";
import { channelLabel, formatMoney, formatNumber } from "@/lib/format";
import type { Customer } from "@/types";

export const Route = createFileRoute("/_app/inactive")({
  component: InactivePage,
});

const PAGE_SIZE = 20;
const SEGMENT = "inactive_customers";
/** The backend sends one campaign to at most this many customers. */
const MAX_AUDIENCE = 100;

const COLUMNS: Column<Customer>[] = [
  { header: "Name", cell: (c) => c.name },
  {
    header: "Email",
    from: "lg",
    cell: (c) => <span className="text-muted-foreground">{c.email_addr}</span>,
  },
  { header: "Favorite category", from: "md", cell: (c) => c.favorite_category },
  { header: "Spent", align: "right", cell: (c) => formatMoney(c.total_spent) },
  {
    header: "Without an order",
    align: "right",
    cell: (c) => `${formatNumber(c.days_since_last_order)} days`,
  },
];

function InactivePage() {
  const { user } = useAuth();
  const analytics = useAnalytics();
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const [selected, setSelected] = useState<Customer | null>(null);
  const [creating, setCreating] = useState(false);
  const term = useDebounced(search.trim());

  const query = useQuery({
    queryKey: ["customers", "inactive", term, page],
    queryFn: () =>
      getCustomers({
        segment: SEGMENT,
        search: term || undefined,
        limit: PAGE_SIZE,
        offset: page * PAGE_SIZE,
      }),
    placeholderData: keepPreviousData,
    retry: false,
  });

  const total = analytics.data?.kpis.inactive_customers;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Inactive customers"
        description={`${total === undefined ? "Customers" : `${formatNumber(total)} customers`} without an order for more than 90 days.`}
        actions={
          user?.role === "admin" && (
            <Button className="h-11 px-5" onClick={() => setCreating(true)} disabled={!total}>
              Start a campaign
            </Button>
          )
        }
      />
      <SearchField
        value={search}
        onChange={(value) => {
          setSearch(value);
          setPage(0);
        }}
        label={user?.role === "admin" ? "Search by name, email or phone" : "Search by name"}
      />
      <section className="card-elevated overflow-hidden rounded-2xl border bg-card">
        <DataTable
          label="Inactive customers"
          rows={query.data}
          columns={COLUMNS}
          rowKey={(c) => c.customer_id}
          onOpen={setSelected}
          error={query.error}
          onRetry={query.refetch}
          empty={{
            icon: UserCheck,
            title: term ? "No inactive customer found" : "No inactive customers",
            description: term
              ? "Try another search."
              : "Everyone has ordered in the last 90 days, or there is no data yet.",
          }}
        />
        {query.data && !query.isError && (
          <Pager page={page} onPage={setPage} count={query.data.length} pageSize={PAGE_SIZE} />
        )}
      </section>
      <CustomerDialog customer={selected} onClose={() => setSelected(null)} />
      <CampaignDialog open={creating} onOpenChange={setCreating} total={total ?? 0} />
    </div>
  );
}

interface CampaignDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  total: number;
}

function CampaignDialog({ open, onOpenChange, total }: CampaignDialogProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { addNotification } = useNotifications();
  const [name, setName] = useState("Win back inactive customers");
  const [channel, setChannel] = useState("auto");
  const [message, setMessage] = useState(
    "Hi {name}, we miss you! Come back and get 10% off your next order from {favorite_category}.",
  );

  const launch = useMutation({
    mutationFn: createCampaign,
    onSuccess: (campaign) => {
      addNotification({
        title: "Campaign started",
        message: campaign.campaign_name,
        type: "success",
      });
      queryClient.invalidateQueries({ queryKey: ["campaigns"] });
      queryClient.invalidateQueries({ queryKey: ["analytics"] });
      onOpenChange(false);
      navigate({ to: "/campaigns/$id", params: { id: String(campaign.campaign_id) } });
    },
  });

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    launch.mutate({ campaign_name: name, channel, message, segment: SEGMENT });
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Start a campaign</DialogTitle>
          <DialogDescription>
            {total > MAX_AUDIENCE
              ? `One campaign reaches ${MAX_AUDIENCE} customers. You have ${formatNumber(total)} inactive ones.`
              : `This reaches ${formatNumber(total)} inactive customers.`}
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="campaign-name">Name</Label>
            <Input
              id="campaign-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
              maxLength={255}
              className="h-11"
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="campaign-channel">Channel</Label>
            <Select value={channel} onValueChange={setChannel}>
              <SelectTrigger id="campaign-channel" className="h-11">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {["auto", "email", "sms", "whatsapp"].map((c) => (
                  <SelectItem key={c} value={c}>
                    {channelLabel(c)}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-2">
            <Label htmlFor="campaign-message">Message</Label>
            <Textarea
              id="campaign-message"
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              required
              maxLength={5000}
              rows={4}
              aria-describedby="campaign-hint"
            />
            <p id="campaign-hint" className="text-xs text-muted-foreground">
              {
                "{name}, {favorite_category} and {days_since_last_order} are filled in for each customer."
              }
            </p>
          </div>
          <p className="rounded-lg bg-info-soft p-3 text-sm text-info">
            Delivery is simulated for now. No customer gets a real message.
          </p>
          {launch.isError && (
            <p
              role="alert"
              className="flex gap-2.5 rounded-lg bg-destructive-soft p-3 text-sm text-destructive"
            >
              <AlertTriangle size={18} className="mt-px shrink-0" aria-hidden="true" />
              {apiErrorMessage(launch.error, "The campaign could not be started.")}
            </p>
          )}
          <DialogFooter className="gap-2">
            <Button
              type="button"
              variant="outline"
              className="h-11"
              onClick={() => onOpenChange(false)}
            >
              Cancel
            </Button>
            <Button type="submit" className="h-11" disabled={launch.isPending}>
              {launch.isPending ? "Starting…" : "Start campaign"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
