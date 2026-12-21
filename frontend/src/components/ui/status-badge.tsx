import type { BadgeProps } from "@/components/ui/badge";
import { Badge } from "@/components/ui/badge";
import type { StatusTone } from "@/lib/status";
import { cn } from "@/lib/utils";

type StatusBadgeToneInput =
  | StatusTone
  | "default"
  | "primary"
  | "informational";

const TONE_VARIANT: Record<StatusBadgeToneInput, BadgeProps["variant"]> = {
  neutral: "neutral",
  default: "neutral",
  info: "informational",
  informational: "informational",
  primary: "informational",
  success: "success",
  warning: "warning",
  danger: "danger",
};

const TONE_DOT: Record<StatusBadgeToneInput, string> = {
  neutral: "bg-neutral",
  default: "bg-neutral",
  info: "bg-primary",
  informational: "bg-primary",
  primary: "bg-primary",
  success: "bg-success",
  warning: "bg-warning",
  danger: "bg-danger",
};

interface StatusBadgeProps extends Omit<BadgeProps, "variant"> {
  tone?: StatusBadgeToneInput;
  /** Add a dot so status is not communicated by color alone. */
  dot?: boolean;
}

/**
 * Shared status indicator. Keep labels from the real backend status values
 * and map them to one of five semantic tones (see `@/lib/status`).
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
      variant={TONE_VARIANT[tone] ?? "neutral"}
      className={cn("gap-1.5 rounded-md px-2 py-0.5 font-medium", className)}
      {...props}
    >
      {dot && (
        <span
          aria-hidden="true"
          className={cn(
            "h-1.5 w-1.5 shrink-0 rounded-full",
            TONE_DOT[tone] ?? TONE_DOT.neutral
          )}
        />
      )}
      {children}
    </Badge>
  );
}

export type { StatusTone };
export type { StatusBadgeToneInput };
