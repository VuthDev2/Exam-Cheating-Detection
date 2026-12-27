import * as React from "react";
import { cn } from "@/lib/utils";

export const Input = React.forwardRef<
  HTMLInputElement,
  React.InputHTMLAttributes<HTMLInputElement>
>(({ className, type, ...props }, ref) => (
  <input
    type={type}
    className={cn(
      "flex h-input w-full rounded-lg border border-border bg-surface px-3 py-2 text-sm text-foreground shadow-subtle transition-colors placeholder:text-neutral/80 hover:border-border-strong focus-visible:border-primary focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-primary/15 focus-visible:ring-offset-0 disabled:cursor-not-allowed disabled:bg-background disabled:opacity-60 aria-[invalid=true]:border-danger aria-[invalid=true]:focus-visible:ring-danger/15 [&[type='datetime-local']:focus-within]:border-primary [&[type='datetime-local']:focus-within]:outline-none [&[type='datetime-local']:focus-within]:ring-4 [&[type='datetime-local']:focus-within]:ring-primary/15",
      className
    )}
    ref={ref}
    {...props}
  />
));
Input.displayName = "Input";
