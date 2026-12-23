import {
  BarChart3,
  Database,
  LayoutDashboard,
  MailCheck,
  Megaphone,
  Settings,
  Sparkles,
  TicketPercent,
  Upload,
  Users,
  UserRoundSearch,
  UserX,
  type LucideIcon,
} from "lucide-react";

interface NavItem {
  to:
    | "/dashboard"
    | "/analytics"
    | "/customers"
    | "/inactive"
    | "/at-risk"
    | "/campaigns"
    | "/email-approval"
    | "/offers"
    | "/copilot"
    | "/upload"
    | "/database"
    | "/settings";
  label: string;
  icon: LucideIcon;
  /** The backend refuses these for viewers, so viewers do not see the link. */
  adminOnly?: boolean;
}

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
      { to: "/at-risk", label: "At risk", icon: UserRoundSearch, adminOnly: true },
    ],
  },
  {
    label: "Outreach",
    items: [
      { to: "/campaigns", label: "Campaigns", icon: Megaphone },
      { to: "/email-approval", label: "Email approval", icon: MailCheck, adminOnly: true },
      { to: "/offers", label: "Offer templates", icon: TicketPercent, adminOnly: true },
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
