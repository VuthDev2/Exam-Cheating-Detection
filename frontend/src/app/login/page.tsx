import type { Metadata } from "next";
import {
  ClipboardList,
  Monitor,
  ShieldCheck,
  Users,
} from "lucide-react";
import { LoginForm } from "@/features/auth/login-form";

export const metadata: Metadata = {
  title: "Sign in",
};

const HIGHLIGHTS = [
  {
    icon: Monitor,
    title: "Camera monitoring",
    description: "Checks frames for faces, head position, gaze, and mouth.",
  },
  {
    icon: ClipboardList,
    title: "Supervisor review",
    description: "Turns automated observations into clear, human decisions.",
  },
  {
    icon: Users,
    title: "Role-based workspaces",
    description: "One portal for administrators, supervisors, and students.",
  },
];

export default function LoginPage() {
  return (
    <div className="grid min-h-screen bg-background lg:grid-cols-[1.05fr_1fr]">
      <aside className="relative hidden overflow-hidden bg-sidebar px-12 py-12 text-sidebar-foreground lg:flex lg:flex-col lg:justify-between xl:px-16">
        <div className="relative flex items-center gap-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-primary text-white shadow-subtle ring-1 ring-white/15">
            <ShieldCheck className="h-5 w-5" aria-hidden="true" />
          </span>
          <div>
            <span className="block text-lg font-semibold tracking-tight">
              KIT Exam
            </span>
            <span className="block text-[11px] font-medium uppercase tracking-wider text-sidebar-muted">
              Institutional Portal
            </span>
          </div>
        </div>

        <div className="relative max-w-lg space-y-8">
          <div className="space-y-4">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-white/5 px-3 py-1 text-xs font-medium text-sidebar-foreground/90 backdrop-blur-sm">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
              Secure College Assessment System
            </span>
            <h2 className="text-4xl font-semibold leading-[1.15] tracking-tight">
              Exam Monitoring &amp; Integrity Portal
            </h2>
            <p className="max-w-md text-sm leading-6 text-sidebar-muted">
              Sign in to manage exam schedules, supervise active sessions, or
              complete your assigned exams.
            </p>
          </div>

          <ul className="space-y-3.5">
            {HIGHLIGHTS.map((item) => {
              const Icon = item.icon;
              return (
                <li
                  key={item.title}
                  className="flex items-start gap-3.5 rounded-xl border border-white/10 bg-white/[0.03] p-3.5 backdrop-blur-sm transition-colors hover:border-white/20 hover:bg-white/[0.06]"
                >
                  <span
                    aria-hidden="true"
                    className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-white/10 bg-white/5 text-sidebar-foreground"
                  >
                    <Icon className="h-4 w-4" />
                  </span>
                  <div className="min-w-0">
                    <p className="text-sm font-medium text-sidebar-foreground">
                      {item.title}
                    </p>
                    <p className="mt-0.5 text-xs leading-5 text-sidebar-muted">
                      {item.description}
                    </p>
                  </div>
                </li>
              );
            })}
          </ul>
        </div>

        <p className="relative text-xs text-sidebar-muted">
          Authorized institutional use only.
        </p>
      </aside>

      <main className="flex items-center justify-center px-4 py-10 sm:px-8">
        <div className="w-full max-w-[420px]">
          <div className="mb-8 flex flex-col items-center text-center lg:hidden">
            <span className="mb-4 flex h-11 w-11 items-center justify-center rounded-xl bg-primary text-white shadow-subtle">
              <ShieldCheck className="h-5 w-5" aria-hidden="true" />
            </span>
            <p className="text-lg font-semibold tracking-tight text-foreground">
              KIT Exam
            </p>
          </div>

          <div className="mb-7 hidden lg:block">
            <p className="mb-2 text-xs font-semibold uppercase tracking-[0.12em] text-primary">
              Welcome back
            </p>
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

          <div className="rounded-xl border border-border bg-surface p-6 shadow-card sm:p-8">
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
