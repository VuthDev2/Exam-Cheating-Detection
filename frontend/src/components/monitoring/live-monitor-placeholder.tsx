import { Video } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { EmptyState } from "@/components/feedback/empty-state";

export function LiveMonitorPlaceholder() {
  return (
    <Card>
      <CardContent>
        <EmptyState
          icon={Video}
          title="Live monitoring is not connected yet"
          description="The monitoring view will be connected to backend session and event data in a later phase."
        />
      </CardContent>
    </Card>
  );
}
