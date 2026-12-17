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
    <Card className="p-4">
      <p className="text-sm text-secondary">{label}</p>
      <div className="mt-2 min-h-8">
        {loading ? (
          <div
            role="status"
            aria-label={`Loading ${label}`}
            className="h-7 w-16 animate-pulse rounded bg-background"
          >
            <span className="sr-only">Loading {label}</span>
          </div>
        ) : error ? (
          <p className="text-sm font-medium text-secondary">Unavailable</p>
        ) : (
          <p className="text-2xl font-semibold text-foreground">
            {value ?? "—"}
          </p>
        )}
      </div>
      {hint && <p className="mt-1 text-xs text-secondary">{hint}</p>}
    </Card>
  );
}
