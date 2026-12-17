"use client";

import { usePathname } from "next/navigation";
import { Construction } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { EmptyState } from "@/components/feedback/empty-state";
import { PageHeader } from "@/components/ui/page-header";

export function ModulePlaceholder() {
  const pathname = usePathname();
  const title = pathname
    .split("/")
    .filter(Boolean)
    .slice(1)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");

  return (
    <div className="space-y-6">
      <PageHeader title={title || "Module"} />
      <Card>
        <CardContent>
          <EmptyState
            icon={Construction}
            title="This module is not implemented yet"
            description="The route and layout are ready. Data tables, forms, and backend actions will be added in a later phase."
          />
        </CardContent>
      </Card>
    </div>
  );
}
