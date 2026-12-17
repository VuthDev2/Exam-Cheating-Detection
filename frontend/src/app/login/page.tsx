import type { Metadata } from "next";
import { ShieldCheck } from "lucide-react";
import { LoginForm } from "@/features/auth/login-form";

export const metadata: Metadata = {
  title: "Sign in",
};

export default function LoginPage() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4 py-10 sm:px-6">
      <div className="w-full max-w-md">
        <div className="mb-8 flex flex-col items-center text-center">
          <span className="mb-4 flex h-11 w-11 items-center justify-center rounded-lg bg-primary text-white">
            <ShieldCheck className="h-5 w-5" />
          </span>
          <p className="text-lg font-semibold text-foreground">
            Exam Monitoring
          </p>
          <h1 className="mt-4 text-2xl font-semibold tracking-tight text-foreground">
            Sign in to your account
          </h1>
          <p className="mt-1.5 text-sm text-secondary">
            Use the account provided by your institution.
          </p>
        </div>

        <div className="rounded-lg border border-border bg-surface p-6 shadow-subtle sm:p-8">
          <LoginForm />
        </div>

        <p className="mt-6 text-center text-xs text-secondary">
          Authorized users only. Access is controlled by your assigned role.
        </p>
      </div>
    </div>
  );
}
