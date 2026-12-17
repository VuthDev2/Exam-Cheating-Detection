import { SupervisorLayout } from "@/components/layout/supervisor-layout";
import { RoleGuard } from "@/features/auth/role-guard";

export default function SupervisorRouteLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <RoleGuard allowed={["supervisor"]}>
      <SupervisorLayout>{children}</SupervisorLayout>
    </RoleGuard>
  );
}
