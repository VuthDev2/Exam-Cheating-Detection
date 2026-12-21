import Link from "next/link";
import { ChevronRight } from "lucide-react";
import { cn } from "@/lib/utils";

export interface BreadcrumbItem {
  label: string;
  href?: string;
}

export function Breadcrumbs({ items }: { items: BreadcrumbItem[] }) {
  return (
    <nav
      aria-label="Breadcrumb"
      className="flex min-w-0 items-center gap-1.5 text-meta text-muted"
    >
      {items.map((item, index) => {
        const isLast = index === items.length - 1;
        // On narrow screens keep the two most specific items readable.
        const hideOnMobile = index < items.length - 2;
        return (
          <span
            key={`${item.label}-${index}`}
            className={cn(
              "items-center gap-1.5",
              isLast ? "flex min-w-0" : "flex min-w-0",
              hideOnMobile && "hidden lg:flex"
            )}
          >
            {item.href && !isLast ? (
              <Link
                href={item.href}
                className="truncate transition-colors hover:text-foreground"
              >
                {item.label}
              </Link>
            ) : (
              <span
                aria-current={isLast ? "page" : undefined}
                className={cn(
                  "truncate",
                  isLast && "font-medium text-foreground"
                )}
              >
                {item.label}
              </span>
            )}
            {!isLast && (
              <ChevronRight
                className="h-3.5 w-3.5 shrink-0"
                aria-hidden="true"
              />
            )}
          </span>
        );
      })}
    </nav>
  );
}
