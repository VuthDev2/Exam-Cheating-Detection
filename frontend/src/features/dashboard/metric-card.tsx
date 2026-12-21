import Link from "next/link";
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
  href?: string;
  className?: string;
}

export function MetricCard({
  label,
  value,
  loading = false,
  error = false,
  hint,
  icon: Icon,
  href,
  className,
}: MetricCardProps) {
  const card = (
    <Card
      className={cn(
        "relative h-full p-5",
        href && "transition-colors duration-fast hover:border-primary/40",
        className
      )}
    >
      {Icon && (
        <span
          aria-hidden="true"
          className="absolute right-4 top-4 flex h-8 w-8 items-center justify-center rounded-md bg-accent text-secondary"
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
            className="h-8 w-20 animate-pulse rounded-md bg-accent"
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
      {hint && (
        <p className="mt-1.5 text-xs leading-5 text-secondary">{hint}</p>
      )}
    </Card>
  );

  if (href) {
    return (
      <Link
        href={href}
        className="block rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40 focus-visible:ring-offset-2"
      >
        {card}
      </Link>
    );
  }
  return card;
}
