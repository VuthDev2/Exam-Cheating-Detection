import { Card } from "@/components/ui/card";

interface MetricCardProps {
  label: string;
  value: number | string | null;
  loading?: boolean;
  error?: boolean;
  hint?: string;
}

export function MetricCard({
  label,
  value,
  loading = false,
  error = false,
  hint,
}: MetricCardProps) {
  return (
    <Card className="p-5">
      <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-500">
        {label}
      </p>
      <div className="mt-2.5 min-h-9">
        {loading ? (
          <div
            role="status"
            aria-label={`Loading ${label}`}
            className="h-8 w-20 animate-pulse rounded-lg bg-slate-100"
          >
            <span className="sr-only">Loading {label}</span>
          </div>
        ) : error ? (
          <p className="text-sm font-medium text-secondary">Unavailable</p>
        ) : (
          <p className="text-3xl font-semibold tracking-tight text-foreground">
            {value ?? "—"}
          </p>
        )}
      </div>
      {hint && <p className="mt-1.5 text-xs text-secondary">{hint}</p>}
    </Card>
  );
}
