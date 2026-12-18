import type { Metadata } from "next";
import { CheckCircle2, ShieldCheck } from "lucide-react";
import { LoginForm } from "@/features/auth/login-form";

export const metadata: Metadata = {
  title: "Sign in",
};

const highlights = [
  "Role-based workspaces for administrators, supervisors, and students.",
  "Clear session schedules and participant management in one place.",
  "Structured review of automated monitoring observations.",
];

export default function LoginPage() {
  return (
    <div className="grid min-h-screen bg-background lg:grid-cols-[1.05fr_1fr]">
      <aside className="relative hidden overflow-hidden bg-sidebar px-12 py-14 text-white lg:flex lg:flex-col lg:justify-between">
        <div
          className="pointer-events-none absolute inset-0 opacity-70"
          style={{
            background:
              "radial-gradient(circle at 15% 15%, rgba(59,130,246,0.25), transparent 45%), radial-gradient(circle at 85% 85%, rgba(99,102,241,0.2), transparent 50%)",
          }}
          aria-hidden="true"
        />
        <div className="relative flex items-center gap-3">
          <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-gradient-to-br from-blue-500 to-indigo-600 shadow-lg shadow-blue-950/50">
            <ShieldCheck className="h-5 w-5" />
          </span>
          <span className="text-lg font-semibold tracking-tight">
            KIT Exam
          </span>
        </div>

        <div className="relative max-w-md">
          <p className="text-[11px] font-semibold uppercase tracking-[0.2em] text-blue-300/80">
            Exam monitoring platform
          </p>
          <h2 className="mt-4 text-3xl font-semibold leading-tight tracking-tight">
            Calm, clear oversight for every exam session.
          </h2>
          <p className="mt-4 text-[15px] leading-7 text-white/60">
            One workspace to schedule exams, manage participants, and review
            monitoring observations with confidence.
          </p>
          <ul className="mt-8 space-y-3.5">
            {highlights.map((item) => (
              <li key={item} className="flex gap-3 text-sm text-white/75">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-blue-300" />
                <span className="leading-6">{item}</span>
              </li>
            ))}
          </ul>
        </div>

        <p className="relative text-xs text-white/35">
          Authorized institutional use only.
        </p>
      </aside>

      <main className="flex items-center justify-center px-4 py-10 sm:px-8">
        <div className="w-full max-w-[420px]">
          <div className="mb-8 flex flex-col items-center text-center lg:hidden">
            <span className="mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-blue-500 to-indigo-600 text-white shadow-lg shadow-blue-900/20">
              <ShieldCheck className="h-5 w-5" />
            </span>
            <p className="text-lg font-semibold tracking-tight text-foreground">
              KIT Exam
            </p>
          </div>

          <div className="mb-8 hidden text-left lg:block">
            <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-primary">
              Welcome back
            </p>
            <h1 className="mt-2 text-2xl font-semibold tracking-tight text-foreground">
              Sign in to your account
            </h1>
            <p className="mt-1.5 text-sm text-secondary">
              Use the account provided by your institution.
            </p>
          </div>

          <div className="mb-8 text-center lg:hidden">
            <h1 className="text-2xl font-semibold tracking-tight text-foreground">
              Sign in to your account
            </h1>
            <p className="mt-1.5 text-sm text-secondary">
              Use the account provided by your institution.
            </p>
          </div>

          <div className="rounded-2xl border border-border bg-surface p-6 shadow-card sm:p-8">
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
