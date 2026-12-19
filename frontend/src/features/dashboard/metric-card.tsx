import type { LucideIcon } from "lucide-react";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/utils";

interface MetricCardProps {
  label: string;
  value: number | string | null;
  loading?: boolean;
  error?: boolean;
  hint?: string;
  icon?: LucideIcon;
  className?: string;
}

export function MetricCard({
  label,
  value,
  loading = false,
  error = false,
  hint,
  icon: Icon,
  className,
}: MetricCardProps) {
  return (
    <Card className={cn("relative p-5", className)}>
      {Icon && (
        <span
          aria-hidden="true"
          className="absolute right-4 top-4 flex h-8 w-8 items-center justify-center rounded-md bg-slate-50 text-slate-400"
        >
          <Icon className="h-4 w-4" />
        </span>
      )}
      <p className="pr-10 text-xs font-medium text-secondary">{label}</p>
      <div className="mt-2 min-h-9">
        {loading ? (
          <div
            role="status"
            aria-label={`Loading ${label}`}
            className="h-8 w-20 animate-pulse rounded-md bg-slate-100"
          >
            <span className="sr-only">Loading {label}</span>
          </div>
        ) : error ? (
          <p className="text-sm font-medium text-secondary">Unavailable</p>
        ) : (
          <p className="text-[28px] font-semibold leading-9 tracking-tight text-foreground">
            {value ?? "—"}
          </p>
        )}
      </div>
      {hint && <p className="mt-1.5 text-xs leading-5 text-secondary">{hint}</p>}
    </Card>
  );
}
