import type { ReactNode } from "react";
import { Lock } from "lucide-react";
import { EmptyState } from "@/components/StateMessage";
import { useAuth } from "@/context/AuthContext";

/** For pages that the backend refuses for viewers. */
export default function AdminOnly({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  if (user?.role === "admin") return children;
  return (
    <section className="card-elevated rounded-2xl border bg-card">
      <EmptyState
        icon={Lock}
        title="Only an admin can use this page"
        description="You are logged in as a viewer, so you can look at data but not change it."
      />
    </section>
  );
}
