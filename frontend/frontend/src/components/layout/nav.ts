import {
  BarChart3,
  Database,
  LayoutDashboard,
  Megaphone,
  Settings,
  Sparkles,
  Upload,
  Users,
  UserX,
  type LucideIcon,
} from "lucide-react";

interface NavItem {
  to:
    | "/dashboard"
    | "/analytics"
    | "/customers"
    | "/inactive"
    | "/campaigns"
    | "/copilot"
    | "/upload"
    | "/database"
    | "/settings";
  label: string;
  icon: LucideIcon;
  /** The backend refuses these for viewers, so viewers do not see the link. */
  adminOnly?: boolean;
}

// Planned pages: "At risk" goes after Inactive, "Email approval" goes after Campaigns.
export const NAV_GROUPS: { label: string; items: NavItem[] }[] = [
  {
    label: "Overview",
    items: [
      { to: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
      { to: "/analytics", label: "Analytics", icon: BarChart3 },
    ],
  },
  {
    label: "Customers",
    items: [
      { to: "/customers", label: "All customers", icon: Users },
      { to: "/inactive", label: "Inactive", icon: UserX },
    ],
  },
  {
    label: "Outreach",
    items: [
      { to: "/campaigns", label: "Campaigns", icon: Megaphone },
      { to: "/copilot", label: "AI copilot", icon: Sparkles, adminOnly: true },
    ],
  },
  {
    label: "Data",
    items: [
      { to: "/upload", label: "Upload", icon: Upload, adminOnly: true },
      { to: "/database", label: "Database", icon: Database },
    ],
  },
  { label: "Account", items: [{ to: "/settings", label: "Settings", icon: Settings }] },
];
