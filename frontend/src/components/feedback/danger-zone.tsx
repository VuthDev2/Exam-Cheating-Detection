import { Card, CardContent } from "@/components/ui/card";

interface DangerZoneProps {
  title?: string;
  description: string;
  action: React.ReactNode;
}

/** Visually separate destructive actions from normal page actions. */
export function DangerZone({
  title = "Danger zone",
  description,
  action,
}: DangerZoneProps) {
  return (
    <Card className="border-danger/20">
      <CardContent className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0">
          <h2 className="text-section-title text-foreground">{title}</h2>
          <p className="mt-1 max-w-2xl text-description text-secondary">
            {description}
          </p>
        </div>
        <div className="shrink-0">{action}</div>
      </CardContent>
    </Card>
  );
}
