import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { toast } from "sonner";
import StatusBadge from "@/components/cards/StatusBadge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { useAuth } from "@/context/AuthContext";
import { apiErrorMessage } from "@/lib/api/client";
import { revealContact } from "@/lib/api/customers";
import { channelLabel, formatDay, formatMoney, formatNumber, humanize } from "@/lib/format";
import type { Customer } from "@/types";

interface CustomerDialogProps {
  customer: Customer | null;
  onClose: () => void;
}

export default function CustomerDialog({ customer, onClose }: CustomerDialogProps) {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  return (
    <Dialog open={customer !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent>
        {customer && (
          <>
            <DialogHeader>
              <DialogTitle className="text-xl">{customer.name}</DialogTitle>
              <DialogDescription>Customer {customer.customer_id}</DialogDescription>
            </DialogHeader>
            {/* The key forgets a shown value when another customer opens */}
            <dl key={customer.customer_id} className="divide-y text-sm">
              <ContactRow customer={customer} field="email" canReveal={isAdmin} />
              <ContactRow customer={customer} field="phone" canReveal={isAdmin} />
              <Row label="Segment">
                <StatusBadge status={customer.segment} />
              </Row>
              <Row label="Total spent">{formatMoney(customer.total_spent)}</Row>
              <Row label="Orders">{formatNumber(customer.total_orders)}</Row>
              <Row label="Last order">
                {customer.last_order_date
                  ? `${formatDay(customer.last_order_date, true)}, ${customer.days_since_last_order} days without an order`
                  : `${customer.days_since_last_order} days without an order`}
              </Row>
              <Row label="Favorite category">{customer.favorite_category || "None"}</Row>
              <Row label="Preferred channel">{channelLabel(customer.channel_preference)}</Row>
              <Row label="Last message">
                {customer.communication_status && customer.last_contacted
                  ? `${humanize(customer.communication_status)}, ${formatDay(customer.last_contacted, true)}`
                  : "Never contacted"}
              </Row>
            </dl>
            {isAdmin && (
              <p className="text-xs text-muted-foreground">
                Each time you show an email or phone, it is saved in the audit log.
              </p>
            )}
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex min-h-11 items-center justify-between gap-4 py-1.5">
      <dt className="shrink-0 text-muted-foreground">{label}</dt>
      <dd className="min-w-0 text-right font-medium break-words">{children}</dd>
    </div>
  );
}

interface ContactRowProps {
  customer: Customer;
  field: "email" | "phone";
  canReveal: boolean;
}

function ContactRow({ customer, field, canReveal }: ContactRowProps) {
  const masked = field === "email" ? customer.email_addr : customer.phone;
  // Kept here only, never in the shared query cache
  const reveal = useMutation({
    mutationFn: () => revealContact(customer.customer_id, field),
    gcTime: 0,
    onError: (err) => toast.error(apiErrorMessage(err, `The ${field} could not be shown`)),
  });
  return (
    <Row label={field === "email" ? "Email" : "Phone"}>
      <span className="flex flex-wrap items-center justify-end gap-x-3 gap-y-1">
        <span className="min-w-0 break-all" aria-live="polite">
          {reveal.data ?? masked ?? "None"}
        </span>
        {canReveal && masked && !reveal.isSuccess && (
          <Button
            variant="outline"
            className="h-9 px-3"
            disabled={reveal.isPending}
            onClick={() => reveal.mutate()}
            aria-label={`Show ${field}`}
          >
            Show
          </Button>
        )}
      </span>
    </Row>
  );
}
