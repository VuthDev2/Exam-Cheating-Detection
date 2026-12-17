import { StudentLayout } from "@/components/layout/student-layout";
import { RoleGuard } from "@/features/auth/role-guard";

export default function StudentRouteLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <RoleGuard allowed={["student"]}>
      <StudentLayout>{children}</StudentLayout>
    </RoleGuard>
  );
}
