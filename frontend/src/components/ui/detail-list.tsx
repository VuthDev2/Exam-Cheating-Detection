import { cn } from "@/lib/utils";

interface DetailListProps {
  children: React.ReactNode;
  className?: string;
}

/** Consistent two-column metadata grid used across detail pages and dialogs. */
export function DetailList({ children, className }: DetailListProps) {
  return (
    <dl className={cn("grid gap-x-6 gap-y-4 sm:grid-cols-2", className)}>
      {children}
    </dl>
  );
}

interface DetailItemProps {
  label: string;
  children: React.ReactNode;
  className?: string;
  mono?: boolean;
  wide?: boolean;
}

export function DetailItem({
  label,
  children,
  className,
  mono = false,
  wide = false,
}: DetailItemProps) {
  return (
    <div className={cn(wide && "sm:col-span-2", className)}>
      <dt className="text-meta font-medium text-secondary">{label}</dt>
      <dd
        className={cn(
          "mt-1 text-sm text-foreground",
          mono && "break-all font-mono text-xs"
        )}
      >
        {children}
      </dd>
    </div>
  );
}
