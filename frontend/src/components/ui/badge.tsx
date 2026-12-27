import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1.5 whitespace-nowrap rounded-md border px-2 py-0.5 text-xs font-medium leading-5",
  {
    variants: {
      variant: {
        neutral: "border-border bg-accent text-secondary",
        default: "border-border bg-accent text-secondary",
        success: "border-success/20 bg-success/10 text-success-strong",
        warning: "border-warning/20 bg-warning/10 text-warning-strong",
        danger: "border-danger/20 bg-danger/10 text-danger-strong",
        informational: "border-primary/20 bg-primary/10 text-primary-hover",
        primary: "border-primary/20 bg-primary/10 text-primary-hover",
      },
    },
    defaultVariants: { variant: "neutral" },
  }
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, variant, ...props }: BadgeProps) {
  return (
    <span className={cn(badgeVariants({ variant }), className)} {...props} />
  );
}
