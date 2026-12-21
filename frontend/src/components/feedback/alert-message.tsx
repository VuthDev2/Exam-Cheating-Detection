import type { LucideIcon } from "lucide-react";
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Info,
} from "lucide-react";
import { cn } from "@/lib/utils";

type AlertTone = "info" | "warning" | "danger" | "success";

const TONE_STYLES: Record<AlertTone, string> = {
  info: "border-primary/20 bg-primary-soft/70 text-foreground",
  warning: "border-warning/25 bg-warning/10 text-foreground",
  danger: "border-danger/20 bg-danger/5 text-foreground",
  success: "border-success/20 bg-success/5 text-foreground",
};

const TONE_ICONS: Record<AlertTone, LucideIcon> = {
  info: Info,
  warning: AlertTriangle,
  danger: AlertCircle,
  success: CheckCircle2,
};

const TONE_ICON_COLORS: Record<AlertTone, string> = {
  info: "text-primary",
  warning: "text-warning",
  danger: "text-danger",
  success: "text-success",
};

interface AlertMessageProps {
  tone?: AlertTone;
  title?: string;
  children?: React.ReactNode;
  icon?: LucideIcon;
  role?: "alert" | "note" | "status";
  className?: string;
}

export function AlertMessage({
  tone = "info",
  title,
  children,
  icon,
  role,
  className,
}: AlertMessageProps) {
  const Icon = icon ?? TONE_ICONS[tone];
  const defaultRole = tone === "danger" ? "alert" : "note";

  return (
    <div
      role={role ?? defaultRole}
      className={cn(
        "flex items-start gap-3 rounded-lg border px-4 py-3 text-sm",
        TONE_STYLES[tone],
        className
      )}
    >
      <Icon
        aria-hidden="true"
        className={cn("mt-0.5 h-4 w-4 shrink-0", TONE_ICON_COLORS[tone])}
      />
      <div className="min-w-0 space-y-1 leading-6">
        {title && <p className="font-medium text-foreground">{title}</p>}
        {children && <div>{children}</div>}
      </div>
    </div>
  );
}
