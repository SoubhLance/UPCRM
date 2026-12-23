import { Link } from "@tanstack/react-router";
import { LogOut } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { NAV_GROUPS } from "./nav";

const ROW =
  "flex w-full items-center gap-3 rounded-lg px-3 text-sm outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring min-h-11 lg:min-h-9";

/** The navigation links. The sidebar and the mobile menu both use this list. */
export default function NavList({ onNavigate }: { onNavigate?: () => void }) {
  const { user, logout } = useAuth();
  return (
    <>
      <nav aria-label="Main" className="flex-1 space-y-5 overflow-y-auto px-3 py-5">
        {NAV_GROUPS.map((group) => {
          const items = group.items.filter((item) => !item.adminOnly || user?.role === "admin");
          return (
            <div key={group.label}>
              <p className="mb-1 px-3 text-xs text-muted-foreground">{group.label}</p>
              <ul className="space-y-0.5">
                {items.map(({ to, label, icon: Icon }) => (
                  <li key={to}>
                    <Link
                      to={to}
                      onClick={onNavigate}
                      className={ROW}
                      activeProps={{
                        className: "bg-sidebar-accent font-semibold [&_svg]:text-primary",
                      }}
                      inactiveProps={{ className: "font-medium hover:bg-secondary" }}
                    >
                      <Icon size={17} strokeWidth={1.75} aria-hidden="true" />
                      {label}
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          );
        })}
      </nav>
      <div className="border-t p-3">
        <button type="button" onClick={logout} className={`${ROW} font-medium hover:bg-secondary`}>
          <LogOut size={17} strokeWidth={1.75} aria-hidden="true" />
          Log out
        </button>
      </div>
    </>
  );
}
