import { cn } from "@/lib/utils";

interface TableToolbarProps {
  children?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
}

/**
 * Horizontal row for server-backed table filters and secondary actions.
 * Do not place search inputs here unless the backend supports that query.
 */
export function TableToolbar({
  children,
  actions,
  className,
}: TableToolbarProps) {
  return (
    <div
      className={cn(
        "flex flex-col gap-3 border-b border-border pb-4 sm:flex-row sm:items-center sm:justify-between",
        className
      )}
    >
      {children ? (
        <div className="flex flex-1 flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center">
          {children}
        </div>
      ) : (
        <span />
      )}
      {actions && (
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          {actions}
        </div>
      )}
    </div>
  );
}

interface FilterGroupProps {
  label: string;
  children: React.ReactNode;
  className?: string;
}

export function FilterGroup({ label, children, className }: FilterGroupProps) {
  return (
    <div className={cn("w-full sm:w-auto", className)}>
      <span className="mb-1.5 block text-xs font-medium text-secondary">
        {label}
      </span>
      <div className="sm:min-w-44">{children}</div>
    </div>
  );
}
