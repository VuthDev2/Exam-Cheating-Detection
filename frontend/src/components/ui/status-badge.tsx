import type { BadgeProps } from "@/components/ui/badge";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

type StatusTone =
  | "neutral"
  | "info"
  | "success"
  | "warning"
  | "danger"
  | NonNullable<BadgeProps["variant"]>;

const TONE_VARIANT: Record<StatusTone, BadgeProps["variant"]> = {
  neutral: "default",
  default: "default",
  info: "primary",
  primary: "primary",
  success: "success",
  warning: "warning",
  danger: "danger",
};

const TONE_DOT: Record<StatusTone, string> = {
  neutral: "bg-slate-400",
  default: "bg-slate-400",
  info: "bg-primary",
  primary: "bg-primary",
  success: "bg-success",
  warning: "bg-warning",
  danger: "bg-danger",
};

interface StatusBadgeProps extends Omit<BadgeProps, "variant"> {
  tone?: StatusTone;
  /** Add a dot so status is not communicated by color alone. */
  dot?: boolean;
}

/**
 * Shared status indicator. Keep labels from the real backend status values
 * and map them to one of five semantic tones.
 */
export function StatusBadge({
  tone = "neutral",
  dot = true,
  className,
  children,
  ...props
}: StatusBadgeProps) {
  return (
    <Badge
      variant={TONE_VARIANT[tone] ?? "default"}
      className={cn("gap-1.5 rounded-md px-2 py-0.5 font-medium", className)}
      {...props}
    >
      {dot && (
        <span
          aria-hidden="true"
          className={cn("h-1.5 w-1.5 shrink-0 rounded-full", TONE_DOT[tone])}
        />
      )}
      {children}
    </Badge>
  );
}
