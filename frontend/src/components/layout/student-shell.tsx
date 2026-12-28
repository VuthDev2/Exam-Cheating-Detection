"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ChevronDown, LogOut, Menu, ShieldCheck, X } from "lucide-react";
import { useAuth } from "@/features/auth/auth-context";
import { ROLE_LABELS } from "@/lib/permissions";
import { cn } from "@/lib/utils";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

const MOBILE_NAV_ID = "student-mobile-navigation";

const NAV_ITEMS = [
  { label: "Dashboard", href: "/student/dashboard" },
  { label: "My exams", href: "/student/exams" },
  { label: "History", href: "/student/history" },
  { label: "My results", href: "/student/results" },
  { label: "Profile", href: "/student/profile" },
];

const FOCUS_RING =
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40 focus-visible:ring-offset-2 focus-visible:ring-offset-surface";
const FOCUSABLE_SELECTOR =
  'a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])';

function Brand() {
  return (
    <span className="flex min-w-0 items-center gap-2.5">
      <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary text-white">
        <ShieldCheck className="h-[18px] w-[18px]" aria-hidden="true" />
      </span>
      <span className="min-w-0">
        <span className="block truncate text-[15px] font-semibold leading-5 tracking-tight text-foreground">
          KIT Exam
        </span>{" "}
        <span className="block truncate text-[11px] leading-4 text-secondary">
          Student portal
        </span>
      </span>
    </span>
  );
}

/**
 * Student-only application shell. Keeps the student portal compact and does
 * not change the shared administrator or supervisor shell.
 */
export function StudentShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, logout } = useAuth();
  const [mobileOpen, setMobileOpen] = useState(false);
  const menuButtonRef = useRef<HTMLButtonElement>(null);
  const drawerRef = useRef<HTMLElement>(null);
  const wasMobileOpen = useRef(false);

  const initials = user?.full_name
    ?.split(" ")
    .filter(Boolean)
    .map((part) => part[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();

  useEffect(() => {
    if (!mobileOpen) {
      if (wasMobileOpen.current) {
        wasMobileOpen.current = false;
        menuButtonRef.current?.focus();
      }
      return;
    }

    wasMobileOpen.current = true;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const drawer = drawerRef.current;

    drawer?.querySelector<HTMLElement>("[data-autofocus]")?.focus();

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        setMobileOpen(false);
        return;
      }
      if (event.key !== "Tab" || !drawer) return;

      const focusable = Array.from(
        drawer.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)
      );
      if (focusable.length === 0) {
        event.preventDefault();
        drawer.focus();
        return;
      }

      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const active = document.activeElement;

      if (event.shiftKey) {
        if (active === first || !drawer.contains(active)) {
          event.preventDefault();
          last.focus();
        }
      } else if (active === last || !drawer.contains(active)) {
        event.preventDefault();
        first.focus();
      }
    };

    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.body.style.overflow = previousOverflow;
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [mobileOpen]);

  const handleLogout = () => {
    void logout();
    router.replace("/login");
  };

  const isActive = (href: string) =>
    pathname === href || pathname.startsWith(`${href}/`);
  const isAttemptMode = /^\/student\/exams\/[^/]+\/attempt\/?$/.test(
    pathname ?? ""
  );

  const profileMenu = (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          className={cn(
            "flex h-control items-center gap-2.5 rounded-lg border border-transparent pl-1 pr-1 transition-colors hover:border-border hover:bg-accent sm:pr-2",
            FOCUS_RING
          )}
          aria-label={
            user
              ? `Open account menu: ${initials || "ST"} ${user.full_name} ${user.email}`
              : "Open account menu"
          }
        >
          <Avatar className="h-8 w-8 ring-0" aria-hidden="true">
            <AvatarFallback className="bg-primary-soft text-[11px] text-primary">
              {initials || "ST"}
            </AvatarFallback>
          </Avatar>{" "}
          <span className="hidden text-left sm:block">
            <span className="block max-w-40 truncate text-[13px] font-semibold leading-5 text-foreground">
              {user?.full_name}
            </span>{" "}
            <span className="block max-w-44 truncate text-meta text-secondary">
              {user?.email ?? "Student"}
            </span>
          </span>
          <ChevronDown
            className="hidden h-3.5 w-3.5 text-secondary sm:block"
            aria-hidden="true"
          />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-60">
        <DropdownMenuLabel>
          <span className="block text-sm font-semibold text-foreground">
            {user?.full_name}
          </span>
          <span className="mt-0.5 block truncate font-normal text-secondary">
            {user?.email}
          </span>
          <span className="mt-1 block font-normal text-secondary">
            {user ? ROLE_LABELS[user.role] : "Student"}
          </span>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem
          className="text-danger focus:bg-danger/10 focus:text-danger"
          onSelect={handleLogout}
        >
          <LogOut className="h-4 w-4" aria-hidden="true" />
          Sign out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );

  return (
    <>
      <a
        href="#main-content"
        className="sr-only z-50 rounded-md bg-primary px-4 py-2 text-sm font-medium text-white focus:not-sr-only focus:fixed focus:left-4 focus:top-4"
      >
        Skip to main content
      </a>
      <div className="min-h-screen bg-background">
        <header
          inert={mobileOpen || undefined}
          className="sticky top-0 z-30 border-b border-border/80 bg-surface/85 backdrop-blur-md"
        >
          <div className="mx-auto flex h-16 w-full max-w-[1120px] items-center gap-2 px-4 sm:gap-3 sm:px-6 lg:gap-6 lg:px-8">
            {!isAttemptMode && (
              <Button
                ref={menuButtonRef}
                variant="ghost"
                size="icon"
                className="-ml-2 shrink-0 lg:hidden"
                onClick={() => setMobileOpen(true)}
                aria-label="Open navigation"
                aria-expanded={mobileOpen}
                aria-controls={MOBILE_NAV_ID}
              >
                <Menu className="h-5 w-5" aria-hidden="true" />
              </Button>
            )}
            <Link
              href={isAttemptMode ? pathname : "/student/dashboard"}
              className={cn("shrink-0 rounded-lg", FOCUS_RING)}
              aria-label="KIT Exam student portal home"
            >
              <Brand />
            </Link>

            {isAttemptMode ? (
              <div className="hidden flex-1 items-center pl-2 sm:flex">
                <span className="inline-flex items-center gap-1.5 rounded-full bg-primary-soft px-3 py-1 text-xs font-medium text-primary">
                  Focused exam mode
                </span>
              </div>
            ) : (
              <nav
                aria-label="Primary navigation"
                className="hidden h-16 min-w-0 flex-1 items-center gap-1 pl-2 lg:flex"
              >
                {NAV_ITEMS.map((item) => {
                  const active = isActive(item.href);
                  return (
                    <Link
                      key={item.href}
                      href={item.href}
                      aria-current={active ? "page" : undefined}
                      className={cn(
                        "flex h-9 items-center whitespace-nowrap rounded-lg px-3 text-sm font-medium transition-colors",
                        active
                          ? "bg-primary-soft text-primary ring-1 ring-inset ring-primary/15"
                          : "text-secondary hover:bg-accent hover:text-foreground",
                        FOCUS_RING
                      )}
                    >
                      {item.label}
                    </Link>
                  );
                })}
              </nav>
            )}

            <div className="ml-auto flex shrink-0 items-center gap-2 lg:ml-0">
              {profileMenu}
            </div>
          </div>
        </header>

        <div inert={mobileOpen || undefined}>
          <main
            id="main-content"
            tabIndex={-1}
            className="min-w-0 overflow-x-hidden px-4 py-6 sm:px-6 lg:px-8 lg:py-8"
          >
            <div className="mx-auto w-full min-w-0 max-w-[1120px]">
              {children}
            </div>
          </main>
        </div>

        {mobileOpen && (
          <div className="fixed inset-0 z-50 lg:hidden">
            <div
              data-testid="student-navigation-backdrop"
              className="absolute inset-0 bg-foreground/30 backdrop-blur-[2px]"
              onClick={() => setMobileOpen(false)}
              aria-hidden="true"
            />
            <aside
              id={MOBILE_NAV_ID}
              ref={drawerRef}
              role="dialog"
              aria-modal="true"
              aria-label="Navigation menu"
              tabIndex={-1}
              className="absolute inset-y-0 left-0 flex w-[280px] max-w-[85vw] flex-col overflow-hidden border-r border-border/70 bg-surface shadow-pop outline-none"
            >
              <div className="flex h-16 shrink-0 items-center justify-between gap-2 border-b border-border px-4">
                <Link
                  href="/student/dashboard"
                  onClick={() => setMobileOpen(false)}
                  className={cn("rounded-lg", FOCUS_RING)}
                  aria-label="KIT Exam student portal home"
                >
                  <Brand />
                </Link>
                <button
                  type="button"
                  data-autofocus
                  className={cn(
                    "flex h-control w-control shrink-0 items-center justify-center rounded-lg text-secondary transition-colors hover:bg-accent hover:text-foreground",
                    FOCUS_RING
                  )}
                  onClick={() => setMobileOpen(false)}
                  aria-label="Close navigation"
                >
                  <X className="h-5 w-5" aria-hidden="true" />
                </button>
              </div>

              <nav
                aria-label="Mobile navigation"
                className="flex-1 overflow-y-auto p-3"
              >
                <ul className="space-y-1">
                  {NAV_ITEMS.map((item) => {
                    const active = isActive(item.href);
                    return (
                      <li key={item.href}>
                        <Link
                          href={item.href}
                          onClick={() => setMobileOpen(false)}
                          aria-current={active ? "page" : undefined}
                          className={cn(
                            "flex h-11 items-center rounded-lg px-3 text-sm font-medium transition-colors",
                            active
                              ? "bg-primary-soft text-primary ring-1 ring-inset ring-primary/15"
                              : "text-secondary hover:bg-accent hover:text-foreground",
                            FOCUS_RING
                          )}
                        >
                          {item.label}
                        </Link>
                      </li>
                    );
                  })}
                </ul>
              </nav>

              <div className="shrink-0 border-t border-border p-3">
                <button
                  type="button"
                  onClick={() => {
                    setMobileOpen(false);
                    handleLogout();
                  }}
                  className={cn(
                    "flex h-11 w-full items-center gap-2.5 rounded-lg px-3 text-sm font-medium text-danger transition-colors hover:bg-danger/10",
                    FOCUS_RING
                  )}
                >
                  <LogOut className="h-4 w-4" aria-hidden="true" />
                  Sign out
                </button>
              </div>
            </aside>
          </div>
        )}
      </div>
    </>
  );
}
