import { AdminLayout } from "@/components/layout/admin-layout";
import { RoleGuard } from "@/features/auth/role-guard";

export default function AdministratorLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <RoleGuard allowed={["administrator"]}>
      <AdminLayout>{children}</AdminLayout>
    </RoleGuard>
  );
}
