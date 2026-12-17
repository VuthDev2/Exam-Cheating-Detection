import type { Metadata } from "next";
import { UsersManagement } from "@/features/users/users-management";

export const metadata: Metadata = { title: "Users" };

export default function UsersPage() {
  return <UsersManagement />;
}
