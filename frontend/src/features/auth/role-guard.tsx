"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/features/auth/auth-context";
import { resolveRoleHome } from "@/lib/permissions";
import type { Role } from "@/types";
import { LoadingState } from "@/components/feedback/loading-state";

interface RoleGuardProps {
  allowed: Role[];
  children: React.ReactNode;
}

export function RoleGuard({ allowed, children }: RoleGuardProps) {
  const { user, status } = useAuth();
  const router = useRouter();
  const home = user ? resolveRoleHome(user.role) : null;

  useEffect(() => {
    if (status === "authenticating") return;
    if (!user) {
      const target =
        status === "expired" ? "/login?reason=expired" : "/login";
      router.replace(target);
      return;
    }
    if (!home) {
      router.replace("/unauthorized");
      return;
    }
    if (!allowed.includes(user.role)) {
      router.replace(home);
    }
  }, [user, status, allowed, home, router]);

  if (status === "authenticating" || !user || !home || !allowed.includes(user.role)) {
    return <LoadingState label="Checking access…" />;
  }

  return <>{children}</>;
}
