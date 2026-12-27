"use client";

import Link from "next/link";
import { ArrowLeft, FileQuestion } from "lucide-react";
import { useAuth } from "@/features/auth/auth-context";
import { ROLE_HOME } from "@/lib/permissions";

export default function NotFound() {
  const { user } = useAuth();
  const homeHref = user ? ROLE_HOME[user.role] : "/login";

  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4 py-10 sm:px-6">
      <div className="w-full max-w-md rounded-xl border border-border bg-surface p-6 text-center shadow-card sm:p-8">
        <span className="mx-auto mb-4 flex h-10 w-10 items-center justify-center rounded-lg border border-border bg-accent text-secondary">
          <FileQuestion className="h-5 w-5" aria-hidden="true" />
        </span>
        <p className="text-xs font-semibold uppercase tracking-[0.16em] text-secondary">
          404
        </p>
        <h1 className="mt-1.5 text-xl font-semibold tracking-tight text-foreground">
          Page not found
        </h1>
        <p className="mt-2 text-sm leading-6 text-secondary">
          The page you requested does not exist or is no longer available.
        </p>
        <div className="mt-6">
          <Link
            href={homeHref}
            className="inline-flex items-center gap-2 text-sm font-medium text-primary underline-offset-4 hover:underline"
          >
            <ArrowLeft className="h-4 w-4" />
            {user ? "Go to my workspace" : "Return to sign in"}
          </Link>
        </div>
      </div>
    </div>
  );
}