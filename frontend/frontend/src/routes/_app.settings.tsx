import { createFileRoute } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, Clock, XCircle } from "lucide-react";
import PageHeader from "@/components/PageHeader";
import Panel from "@/components/Panel";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/context/AuthContext";
import { getCustomers } from "@/lib/api/customers";
import { checkHealth } from "@/lib/api/health";
import { humanize } from "@/lib/format";

export const Route = createFileRoute("/_app/settings")({
  component: SettingsPage,
});

function SettingsPage() {
  const { user } = useAuth();
  const server = useQuery({ queryKey: ["status", "server"], queryFn: checkHealth, retry: false });
  // The health check does not touch the database, so read one row
  const database = useQuery({
    queryKey: ["status", "database"],
    queryFn: async () => {
      await getCustomers({ limit: 1 });
      return true;
    },
    retry: false,
  });
  const checking = server.isFetching || database.isFetching;

  return (
    <div className="space-y-6">
      <PageHeader title="Settings" description="Your account and the state of the system." />
      <div className="grid gap-6 lg:grid-cols-2">
        <Panel title="Your account">
          <dl className="-my-3 divide-y text-sm">
            <div className="flex justify-between gap-4 py-3.5">
              <dt className="text-muted-foreground">Email</dt>
              <dd className="min-w-0 font-medium break-all">{user?.email}</dd>
            </div>
            <div className="flex justify-between gap-4 py-3.5">
              <dt className="text-muted-foreground">Role</dt>
              <dd className="font-medium">{humanize(user?.role ?? "")}</dd>
            </div>
          </dl>
          <p className="mt-5 text-sm text-muted-foreground">
            {user?.role === "admin"
              ? "You can upload data, start campaigns and show customer contacts."
              : "You can look at data. Uploads, campaigns and full contacts need an admin."}
          </p>
        </Panel>
        <Panel
          title="System status"
          note="Checked when you open this page"
          action={
            <Button
              variant="outline"
              className="h-11"
              disabled={checking}
              onClick={() => {
                server.refetch();
                database.refetch();
              }}
            >
              Check again
            </Button>
          }
        >
          <ul className="-my-3 divide-y text-sm" aria-live="polite">
            <StatusRow name="Backend server" checking={server.isFetching} ok={server.isSuccess} />
            <StatusRow name="Database" checking={database.isFetching} ok={database.isSuccess} />
          </ul>
          <p className="mt-5 text-sm text-muted-foreground">
            The AI copilot is not checked here. It tells you in the chat if it is not set up.
          </p>
        </Panel>
      </div>
    </div>
  );
}

function StatusRow({ name, checking, ok }: { name: string; checking: boolean; ok: boolean }) {
  const [Icon, text, color] = checking
    ? [Clock, "Checking", "text-muted-foreground"]
    : ok
      ? [CheckCircle2, "Working", "text-success"]
      : [XCircle, "Not reachable", "text-destructive"];
  return (
    <li className="flex items-center justify-between gap-4 py-3.5">
      {name}
      <span className={`flex items-center gap-1.5 font-medium ${color}`}>
        <Icon size={16} aria-hidden="true" /> {text}
      </span>
    </li>
  );
}
