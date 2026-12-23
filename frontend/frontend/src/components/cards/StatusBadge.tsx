import {
  AlertTriangle,
  CheckCircle2,
  Circle,
  CircleDashed,
  Clock,
  XCircle,
  type LucideIcon,
} from "lucide-react";

interface StatusBadgeProps {
  status?: string;
  className?: string;
}

const SUCCESS = { style: "bg-success-soft text-success", icon: CheckCircle2 };
const WARNING = { style: "bg-warning-soft text-warning", icon: AlertTriangle };
const ERROR = { style: "bg-destructive-soft text-destructive", icon: XCircle };
const INFO = { style: "bg-info-soft text-info", icon: Clock };
const DRAFT = { style: "bg-secondary text-muted-foreground", icon: CircleDashed };
const PLAIN = { style: "bg-secondary text-foreground", icon: Circle };

// The icon and the word say the same as the colour, so colour is never the only sign.
const STATUSES: Record<string, { style: string; icon: LucideIcon }> = {
  active: SUCCESS,
  completed: SUCCESS,
  delivered: SUCCESS,
  opened: SUCCESS,
  clicked: SUCCESS,
  pending: WARNING,
  at_risk: WARNING,
  failed: ERROR,
  churned: ERROR,
  running: INFO,
  sent: INFO,
  draft: DRAFT,
  // Win-back runs
  working: INFO,
  waiting: WARNING,
  stopped: ERROR,
  finished: SUCCESS,
  cancelled: DRAFT,
  // Win-back emails
  approved: SUCCESS,
  dry_run: DRAFT,
  skipped: DRAFT,
  refused: ERROR,
  unknown: WARNING,
  // Offer templates
  archived: DRAFT,
  expired: WARNING,
  // Risk
  high: ERROR,
  medium: WARNING,
};

export default function StatusBadge({ status, className = "" }: StatusBadgeProps) {
  if (!status) return <span className="text-muted-foreground">None</span>;
  const { style, icon: Icon } = STATUSES[status.toLowerCase()] ?? PLAIN;
  const text = status.replace(/_/g, " ");
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium whitespace-nowrap ${style} ${className}`}
    >
      <Icon size={13} strokeWidth={2.25} aria-hidden="true" />
      {text.charAt(0).toUpperCase() + text.slice(1)}
    </span>
  );
}
