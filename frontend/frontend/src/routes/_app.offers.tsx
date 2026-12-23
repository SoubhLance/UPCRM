import { createFileRoute } from "@tanstack/react-router";
import { useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, Copy, Pencil, TicketPercent } from "lucide-react";
import { toast } from "sonner";
import AdminOnly from "@/components/AdminOnly";
import PageHeader from "@/components/PageHeader";
import Panel from "@/components/Panel";
import { EmptyState, ErrorState } from "@/components/StateMessage";
import StatusBadge from "@/components/cards/StatusBadge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import ConfirmDialog from "@/components/winback/ConfirmDialog";
import OfferList from "@/components/winback/OfferList";
import SendModeBanner from "@/components/winback/SendModeBanner";
import TemplateDialog from "@/components/winback/TemplateDialog";
import { archiveTemplate, copyTemplate, getTemplates } from "@/lib/api/agent";
import { apiErrorMessage } from "@/lib/api/client";
import { formatDay, plural } from "@/lib/format";
import { TEMPLATES_KEY } from "@/lib/winback";
import type { OfferTemplate } from "@/types";

export const Route = createFileRoute("/_app/offers")({
  component: OffersPage,
});

function OffersPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="Offer templates"
        description="What a win-back run offers to each group. The AI writes the mood of the email, code adds the offer."
      />
      <AdminOnly>
        <Templates />
      </AdminOnly>
    </div>
  );
}

function Templates() {
  const queryClient = useQueryClient();
  const query = useQuery({ queryKey: TEMPLATES_KEY, queryFn: getTemplates, retry: false });
  // "new", or the template that is being edited
  const [editing, setEditing] = useState<"new" | OfferTemplate | null>(null);
  const [toArchive, setToArchive] = useState<OfferTemplate | null>(null);
  // Apart from toArchive, so the name stays in the dialog while it closes
  const [confirmArchive, setConfirmArchive] = useState(false);
  const [showArchived, setShowArchived] = useState(false);
  const [saving, setSaving] = useState(false);
  const busy = useRef(false);

  const reload = () => queryClient.invalidateQueries({ queryKey: TEMPLATES_KEY });

  const change = async (
    action: (id: number) => Promise<OfferTemplate>,
    template: OfferTemplate,
    failed: string,
  ) => {
    if (busy.current) return undefined;
    busy.current = true;
    setSaving(true);
    try {
      const changed = await action(template.template_id);
      await reload();
      return changed;
    } catch (err) {
      toast.error(apiErrorMessage(err, failed));
      return undefined;
    } finally {
      busy.current = false;
      setSaving(false);
    }
  };
  const copy = async (template: OfferTemplate) => {
    const copied = await change(copyTemplate, template, "The template could not be copied");
    if (copied) {
      toast.success(`Saved as "${copied.name}"`);
      setEditing(copied);
    }
  };
  const archive = async () => {
    if (toArchive && (await change(archiveTemplate, toArchive, "The template was not archived"))) {
      toast.success("Template archived");
    }
  };

  const active = query.data?.templates.filter((t) => !t.archived) ?? [];
  const archived = query.data?.templates.filter((t) => t.archived) ?? [];
  const list = (templates: OfferTemplate[]) => (
    <div className="grid items-start gap-6 lg:grid-cols-2">
      {templates.map((t) => (
        <TemplateCard
          key={t.template_id}
          template={t}
          saving={saving}
          onEdit={() => setEditing(t)}
          onCopy={() => copy(t)}
          onArchive={() => {
            setToArchive(t);
            setConfirmArchive(true);
          }}
        />
      ))}
    </div>
  );

  return (
    <>
      <SendModeBanner dryRun={query.isError ? undefined : query.data?.dry_run} />
      {query.isError ? (
        <section className="card-elevated rounded-2xl border bg-card">
          <ErrorState
            title="The templates could not be loaded"
            message={apiErrorMessage(query.error, "Something went wrong on the server.")}
            onRetry={query.refetch}
          />
        </section>
      ) : !query.data ? (
        <div role="status" aria-label="Loading the templates" className="grid gap-6 lg:grid-cols-2">
          <Skeleton className="h-80 rounded-2xl" />
          <Skeleton className="h-80 rounded-2xl" />
        </div>
      ) : (
        <>
          <Button className="h-11 px-5" onClick={() => setEditing("new")}>
            New template
          </Button>
          {active.length > 0 ? (
            list(active)
          ) : (
            <section className="card-elevated rounded-2xl border bg-card">
              <EmptyState
                icon={TicketPercent}
                title="No templates"
                description="Make a new one, or copy an archived one."
              />
            </section>
          )}
          {archived.length > 0 && (
            <>
              <Button
                variant="outline"
                className="h-11 px-5"
                aria-expanded={showArchived}
                onClick={() => setShowArchived(!showArchived)}
              >
                {showArchived ? "Hide" : "Show"} {plural(archived.length, "archived template")}
              </Button>
              {showArchived && list(archived)}
            </>
          )}
        </>
      )}

      {editing && query.data && (
        <TemplateDialog
          key={editing === "new" ? "new" : editing.template_id}
          template={editing === "new" ? undefined : editing}
          maxPercent={query.data.max_percent_off}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            toast.success("Template saved");
            reload();
          }}
        />
      )}
      <ConfirmDialog
        open={confirmArchive}
        onClose={() => setConfirmArchive(false)}
        title={`Archive "${toArchive?.name ?? ""}"?`}
        confirmLabel="Archive"
        cancelLabel="Keep it"
        onConfirm={archive}
      >
        New runs cannot use it any more. Runs that have already started go on. You can still copy an
        archived template.
      </ConfirmDialog>
    </>
  );
}

interface TemplateCardProps {
  template: OfferTemplate;
  saving: boolean;
  onEdit: () => void;
  onCopy: () => void;
  onArchive: () => void;
}

function TemplateCard({ template: t, saving, onEdit, onCopy, onArchive }: TemplateCardProps) {
  const state = t.archived ? "archived" : t.expired ? "expired" : null;
  const button = (Icon: typeof Copy, text: string, onClick: () => void) => (
    <Button
      variant="outline"
      className="h-11 px-4"
      disabled={saving}
      aria-label={`${text} ${t.name}`}
      onClick={onClick}
    >
      <Icon /> {text}
    </Button>
  );
  return (
    <Panel
      title={t.name}
      note={`Occasion: ${t.occasion}`}
      action={state && <StatusBadge status={state} />}
    >
      <OfferList template={t} />
      <dl className="mt-1 space-y-3 border-t pt-3 text-sm">
        <div>
          <dt className="text-muted-foreground">Theme note for the AI</dt>
          <dd className="mt-0.5 break-words">{t.theme_note || "None"}</dd>
        </div>
        <div>
          <dt className="text-muted-foreground">Valid until</dt>
          <dd className="mt-0.5">
            {t.valid_until ? formatDay(t.valid_until, true) : "No last day"}
          </dd>
        </div>
      </dl>
      {t.expired && !t.archived && (
        <p className="mt-3 text-sm text-muted-foreground">
          New runs cannot use it. Give it a new last day first.
        </p>
      )}
      <div className="mt-5 flex flex-wrap gap-3">
        {!t.archived && button(Pencil, "Edit", onEdit)}
        {button(Copy, "Copy", onCopy)}
        {!t.archived && button(Archive, "Archive", onArchive)}
      </div>
    </Panel>
  );
}
