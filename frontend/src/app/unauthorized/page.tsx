"use client";

import { useRouter } from "next/navigation";
import { ArrowLeft, ShieldAlert } from "lucide-react";
import { useAuth } from "@/features/auth/auth-context";
import { ROLE_HOME } from "@/lib/permissions";
import { Button } from "@/components/ui/button";
import Link from "next/link";

export default function UnauthorizedPage() {
  const router = useRouter();
  const { user, logout } = useAuth();

  const handleSignOut = () => {
    logout();
    router.replace("/login");
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4 py-10 sm:px-6">
      <div className="w-full max-w-md rounded-xl border border-border bg-surface p-6 text-center shadow-card sm:p-8">
        <span className="mx-auto mb-4 flex h-10 w-10 items-center justify-center rounded-lg border border-danger/15 bg-danger/10 text-danger">
          <ShieldAlert className="h-5 w-5" aria-hidden="true" />
        </span>
        <h1 className="text-xl font-semibold tracking-tight text-foreground">
          Access not available
        </h1>
        <p className="mt-2 text-sm leading-6 text-secondary">
          {user
            ? "Your account does not have a supported role for this workspace."
            : "You do not have permission to view this page."}
        </p>
        {user && (
          <p className="mt-3 text-xs text-secondary">
            Signed in as {user.email}
          </p>
        )}
        <div className="mt-6 flex flex-col items-center gap-3 sm:flex-row sm:justify-center">
          {user && (
            <Button asChild variant="secondary" className="w-full sm:w-auto">
              <Link href={ROLE_HOME[user.role]}>
                <ArrowLeft className="mr-2 h-4 w-4" aria-hidden="true" />
                Go to my workspace
              </Link>
            </Button>
          )}
          <Button
            onClick={handleSignOut}
            className="w-full sm:w-auto"
            variant={user ? "ghost" : "primary"}
          >
            {user ? "Sign out" : "Return to sign in"}
          </Button>
        </div>
      </div>
    </div>
  );
}
