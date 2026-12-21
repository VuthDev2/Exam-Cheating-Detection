import type { Metadata } from "next";
import { ShieldCheck } from "lucide-react";
import { LoginForm } from "@/features/auth/login-form";

export const metadata: Metadata = {
  title: "Sign in",
};

export default function LoginPage() {
  return (
    <div className="grid min-h-screen bg-background lg:grid-cols-[1fr_1.05fr]">
      <aside className="hidden bg-sidebar px-12 py-12 text-sidebar-foreground lg:flex lg:flex-col lg:justify-between">
        <div className="flex items-center gap-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-lg bg-primary text-white">
            <ShieldCheck className="h-5 w-5" aria-hidden="true" />
          </span>
          <span className="text-lg font-semibold tracking-tight">KIT Exam</span>
        </div>

        <div className="max-w-md space-y-4">
          <h2 className="text-3xl font-semibold leading-tight tracking-tight">
            Exam Monitoring &amp; Integrity Portal
          </h2>
          <p className="text-sm leading-6 text-sidebar-muted">
            Sign in to manage exam schedules, supervise active sessions, or
            complete your assigned exams.
          </p>
        </div>

        <p className="text-xs text-sidebar-muted">
          Authorized institutional use only.
        </p>
      </aside>

      <main className="flex items-center justify-center px-4 py-10 sm:px-8">
        <div className="w-full max-w-[420px]">
          <div className="mb-8 flex flex-col items-center text-center lg:hidden">
            <span className="mb-4 flex h-11 w-11 items-center justify-center rounded-lg bg-primary text-white">
              <ShieldCheck className="h-5 w-5" aria-hidden="true" />
            </span>
            <p className="text-lg font-semibold tracking-tight text-foreground">
              KIT Exam
            </p>
          </div>

          <div className="mb-7 hidden lg:block">
            <h1 className="text-2xl font-semibold tracking-tight text-foreground">
              Sign in to your account
            </h1>
            <p className="mt-1.5 text-sm text-secondary">
              Use the credentials provided by your institution.
            </p>
          </div>

          <div className="mb-7 text-center lg:hidden">
            <h1 className="text-2xl font-semibold tracking-tight text-foreground">
              Sign in to your account
            </h1>
            <p className="mt-1.5 text-sm text-secondary">
              Use the account provided by your institution.
            </p>
          </div>

          <div className="rounded-lg border border-border bg-surface p-6 shadow-card sm:p-8">
            <LoginForm />
          </div>

          <p className="mt-6 text-center text-xs leading-5 text-secondary">
            Authorized users only. Access is controlled by your assigned role.
          </p>
        </div>
      </main>
    </div>
  );
}
