import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft, KeyRound } from "lucide-react";

export const metadata: Metadata = {
  title: "Password help",
};

export default function ForgotPasswordPage() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4 py-10 sm:px-6">
      <div className="w-full max-w-md">
        <div className="rounded-lg border border-border bg-surface p-6 text-center shadow-subtle sm:p-8">
          <span className="mx-auto mb-4 flex h-10 w-10 items-center justify-center rounded-full bg-background text-secondary">
            <KeyRound className="h-5 w-5" />
          </span>
          <h1 className="text-xl font-semibold tracking-tight text-foreground">
            Password reset is not available
          </h1>
          <p className="mt-2 text-sm leading-6 text-secondary">
            This platform does not currently support self-service password
            reset. Contact your administrator or examination office to have
            your password reset.
          </p>
          <div className="mt-6">
            <Link
              href="/login"
              className="inline-flex items-center gap-2 text-sm font-medium text-primary underline-offset-4 hover:underline"
            >
              <ArrowLeft className="h-4 w-4" />
              Back to sign in
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
