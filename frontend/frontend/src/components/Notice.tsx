import type { ReactNode } from "react";
import { AlertTriangle, CheckCircle2, Info } from "lucide-react";

const TONES = {
  info: { style: "bg-info-soft text-info", icon: Info },
  success: { style: "bg-success-soft text-success", icon: CheckCircle2 },
  warning: { style: "bg-warning-soft text-warning", icon: AlertTriangle },
  error: { style: "bg-destructive-soft text-destructive", icon: AlertTriangle },
};

export type Tone = keyof typeof TONES;

interface NoticeProps {
  tone: Tone;
  children: ReactNode;
  className?: string;
}

/** A coloured line of text with an icon. Errors and warnings are read out when they appear. */
export default function Notice({ tone, children, className = "" }: NoticeProps) {
  const { style, icon: Icon } = TONES[tone];
  return (
    <div
      role={tone === "error" || tone === "warning" ? "alert" : "status"}
      className={`flex gap-2.5 rounded-lg p-3 text-sm ${style} ${className}`}
    >
      <Icon size={18} className="mt-px shrink-0" aria-hidden="true" />
      <div className="min-w-0 break-words">{children}</div>
    </div>
  );
}
