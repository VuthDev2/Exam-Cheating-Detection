import type { Metadata } from "next";
import { CheckCircle2, ShieldCheck } from "lucide-react";
import { LoginForm } from "@/features/auth/login-form";

export const metadata: Metadata = {
  title: "Sign in",
};

const highlights = [
  {
    title: "Separate workspaces by role",
    description:
      "Administrators, supervisors, and students each get the tools they need.",
  },
  {
    title: "One place for exam operations",
    description:
      "Schedules, participants, monitoring state, and review records stay connected.",
  },
  {
    title: "Human review stays human",
    description:
      "Automated observations are recorded separately from supervisor decisions.",
  },
];

export default function LoginPage() {
  return (
    <div className="grid min-h-screen bg-background lg:grid-cols-[1fr_1.05fr]">
      <aside className="hidden bg-sidebar px-12 py-12 text-white lg:flex lg:flex-col lg:justify-between">
        <div className="flex items-center gap-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-lg bg-primary text-white">
            <ShieldCheck className="h-5 w-5" aria-hidden="true" />
          </span>
          <span className="text-lg font-semibold tracking-tight">KIT Exam</span>
        </div>

        <div className="max-w-md">
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-blue-300">
            Examination management
          </p>
          <h2 className="mt-4 text-3xl font-semibold leading-tight tracking-tight">
            Clear oversight for every exam session.
          </h2>
          <p className="mt-4 text-[15px] leading-7 text-slate-400">
            One workspace to schedule exams, manage participants, and review
            monitoring observations with confidence.
          </p>
          <ul className="mt-9 space-y-5">
            {highlights.map((item) => (
              <li key={item.title} className="flex gap-3">
                <CheckCircle2
                  className="mt-0.5 h-4 w-4 shrink-0 text-blue-300"
                  aria-hidden="true"
                />
                <span>
                  <span className="block text-sm font-medium text-white">
                    {item.title}
                  </span>
                  <span className="mt-0.5 block text-sm leading-6 text-slate-400">
                    {item.description}
                  </span>
                </span>
              </li>
            ))}
          </ul>
        </div>

        <p className="text-xs text-slate-500">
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
            <p className="text-xs font-semibold uppercase tracking-[0.14em] text-primary">
              Welcome back
            </p>
            <h1 className="mt-2 text-2xl font-semibold tracking-tight text-foreground">
              Sign in to your account
            </h1>
            <p className="mt-1.5 text-sm text-secondary">
              Use the account provided by your institution.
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
