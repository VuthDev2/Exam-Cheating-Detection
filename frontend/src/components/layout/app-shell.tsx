"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import type { LucideIcon } from "lucide-react";
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ClipboardCheck,
  GraduationCap,
  LogOut,
  Menu,
  ShieldCheck,
  X,
} from "lucide-react";
import { useAuth } from "@/features/auth/auth-context";
import { ROLE_HOME, ROLE_LABELS } from "@/lib/permissions";
import { cn } from "@/lib/utils";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { Breadcrumbs, type BreadcrumbItem } from "@/components/ui/breadcrumbs";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import type { Role } from "@/types";

export interface NavItem {
  label: string;
  href: string;
  icon: LucideIcon;
}

interface AppShellProps {
  navItems: NavItem[];
  workspaceLabel: string;
  role: Role;
  children: React.ReactNode;
}

const ROLE_IDENTITY: Record<
  Role,
  { icon: LucideIcon; context: string }
> = {
  administrator: {
    icon: ShieldCheck,
    context: "Platform administration",
  },
  supervisor: {
    icon: ClipboardCheck,
    context: "Oversight and review",
  },
  student: {
    icon: GraduationCap,
    context: "Your exam workspace",
  },
};

const SEGMENT_LABELS: Record<string, string> = {
  dashboard: "Dashboard",
  users: "Users",
  exams: "Exams",
  "exam-sessions": "Exam sessions",
  monitoring: "Monitoring",
  events: "Event review",
  sessions: "Exam sessions",
  reviews: "Event review",
  history: "History",
  profile: "Profile",
};

const ROLE_SEGMENT_LABELS: Record<Role, Record<string, string>> = {
  administrator: {},
  supervisor: {
    exams: "Assigned exams",
    sessions: "Exam sessions",
    users: "Students",
    monitoring: "Monitoring",
    events: "Event review",
    reviews: "Event review",
  },
  student: {
    exams: "My exams",
    "exam-sessions": "My exams",
    sessions: "My exams",
    history: "History",
    profile: "Profile",
  },
};

const DETAIL_LABELS: Record<string, string> = {
  users: "User details",
  students: "Student details",
  exams: "Exam details",
  sessions: "Session details",
  monitoring: "Monitoring details",
  "exam-sessions": "Session details",
};

// Intermediate breadcrumb paths without an index page must not be links.
const NON_LINK_PATHS = new Set(["/supervisor/users"]);

function isRecordId(_segment: string, index: number) {
  // Every role route uses /<role>/<resource>/<id>; short IDs like "user-1"
  // and "exam-1" still belong to details, not separate pages.
  return index >= 2;
}

function getBreadcrumbs(
  pathname: string,
  workspaceLabel: string,
  role: Role
): BreadcrumbItem[] {
  const segments = pathname.split("/").filter(Boolean);
  if (segments.length === 0) return [{ label: workspaceLabel }];

  const items: BreadcrumbItem[] = [{ label: workspaceLabel }];
  let path = "";
  for (let index = 0; index < segments.length; index += 1) {
    const segment = segments[index];
    path += `/${segment}`;
    if (index === 0) continue;

    const isLast = index === segments.length - 1;
    const isId = isRecordId(segment, index);
    const previousSegment = segments[index - 1];
    const label = isId
      ? role === "supervisor" && previousSegment === "users"
        ? "Student details"
        : DETAIL_LABELS[previousSegment] ?? "Details"
      : ROLE_SEGMENT_LABELS[role][segment] ??
        SEGMENT_LABELS[segment] ??
        segment
          .split("-")
          .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
          .join(" ");

    items.push({
      label,
      href:
        !isLast && !isId && !NON_LINK_PATHS.has(path) ? path : undefined,
    });
  }
  return items;
}

export function AppShell({
  navItems,
  workspaceLabel,
  role,
  children,
}: AppShellProps) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, logout } = useAuth();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  const homeHref = ROLE_HOME[role];
  const identity = ROLE_IDENTITY[role];
  const RoleIcon = identity.icon;

  const initials = user?.full_name
    ?.split(" ")
    .filter(Boolean)
    .map((part) => part[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();

  useEffect(() => {
    if (!mobileOpen) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMobileOpen(false);
    };
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [mobileOpen]);

  const handleLogout = () => {
    logout();
    router.replace("/login");
  };

  const sidebarContent = (onNavigate?: () => void) => (
    <div className="flex h-full flex-col">
      <div className="flex h-16 shrink-0 items-center justify-between px-4">
        <Link
          href={homeHref}
          onClick={onNavigate}
          className={cn(
            "flex min-w-0 items-center gap-2.5 overflow-hidden",
            collapsed && "mx-auto"
          )}
        >
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary text-white">
            <ShieldCheck className="h-[18px] w-[18px]" aria-hidden="true" />
          </span>
          {!collapsed && (
            <span className="min-w-0">
              <span className="block truncate text-[15px] font-semibold leading-5 tracking-tight text-white">
                KIT Exam
              </span>
              <span className="block truncate text-[11px] font-medium text-slate-400">
                {workspaceLabel}
              </span>
            </span>
          )}
        </Link>
        {onNavigate && (
          <button
            type="button"
            className="rounded-md p-2 text-slate-400 transition-colors hover:bg-white/10 hover:text-white focus-visible:ring-offset-sidebar"
            onClick={onNavigate}
            aria-label="Close navigation"
            autoFocus
          >
            <X className="h-4 w-4" />
          </button>
        )}
      </div>

      {!collapsed && (
        <div className="px-3 pb-2 pt-2">
          <div className="flex items-center gap-3 rounded-lg border border-white/10 bg-white/[0.04] px-3 py-2.5">
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-white/10 text-blue-200">
              <RoleIcon className="h-4 w-4" aria-hidden="true" />
            </span>
            <span className="min-w-0">
              <span className="block truncate text-xs font-semibold text-white">
                {ROLE_LABELS[role]}
              </span>
              <span className="block truncate text-[11px] text-slate-400">
                {identity.context}
              </span>
            </span>
          </div>
        </div>
      )}

      <nav
        className="flex-1 space-y-1 overflow-y-auto px-3 py-3"
        aria-label="Primary navigation"
      >
        {!collapsed && (
          <p className="px-3 pb-2 text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-500">
            Workspace
          </p>
        )}
        {navItems.map((item) => {
          const active =
            pathname === item.href || pathname.startsWith(`${item.href}/`);
          const Icon = item.icon;
          const link = (
            <Link
              key={item.href}
              href={item.href}
              onClick={onNavigate}
              aria-current={active ? "page" : undefined}
              className={cn(
                "relative flex items-center gap-3 rounded-lg px-3 py-2.5 text-[13px] font-medium transition-colors focus-visible:ring-offset-sidebar",
                active
                  ? "bg-white/10 text-white"
                  : "text-slate-400 hover:bg-white/[0.06] hover:text-white",
                collapsed && "justify-center px-2"
              )}
            >
              {active && (
                <span
                  className="absolute inset-y-2 left-0 w-0.5 rounded-full bg-blue-400"
                  aria-hidden="true"
                />
              )}
              <Icon
                aria-hidden="true"
                className={cn(
                  "h-4 w-4 shrink-0",
                  active ? "text-blue-300" : "text-slate-500"
                )}
              />
              {!collapsed && <span className="truncate">{item.label}</span>}
              {collapsed && <span className="sr-only">{item.label}</span>}
            </Link>
          );

          if (collapsed) {
            return (
              <Tooltip key={item.href}>
                <TooltipTrigger asChild>{link}</TooltipTrigger>
                <TooltipContent side="right">{item.label}</TooltipContent>
              </Tooltip>
            );
          }
          return link;
        })}
      </nav>

      {user && (
        <div className="shrink-0 border-t border-white/10 p-3">
          <div
            className={cn(
              "flex items-center gap-2.5 rounded-lg px-2 py-2",
              collapsed && "flex-col px-0"
            )}
          >
            <Avatar className="h-8 w-8 shrink-0 ring-0">
              <AvatarFallback className="bg-white/10 text-[11px] text-white">
                {initials || "U"}
              </AvatarFallback>
            </Avatar>
            {!collapsed && (
              <div className="min-w-0 flex-1">
                <p className="truncate text-[13px] font-medium leading-5 text-white">
                  {user.full_name}
                </p>
                <p className="truncate text-[11px] leading-4 text-slate-400">
                  {user.email}
                </p>
              </div>
            )}
            <Tooltip>
              <TooltipTrigger asChild>
                <button
                  type="button"
                  onClick={handleLogout}
                  className="rounded-md p-2 text-slate-400 transition-colors hover:bg-white/10 hover:text-white focus-visible:ring-offset-sidebar"
                  aria-label="Sign out"
                >
                  <LogOut className="h-4 w-4" aria-hidden="true" />
                </button>
              </TooltipTrigger>
              <TooltipContent side="right">Sign out</TooltipContent>
            </Tooltip>
          </div>

          <div className="mt-1 hidden border-t border-white/10 pt-2 lg:block">
            <button
              type="button"
              onClick={() => setCollapsed((value) => !value)}
              className={cn(
                "flex w-full items-center gap-2 rounded-lg px-2 py-2 text-xs font-medium text-slate-400 transition-colors hover:bg-white/[0.06] hover:text-white focus-visible:ring-offset-sidebar",
                collapsed ? "justify-center" : "justify-start"
              )}
              aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            >
              {collapsed ? (
                <ChevronRight className="h-4 w-4" aria-hidden="true" />
              ) : (
                <>
                  <ChevronLeft className="h-4 w-4" aria-hidden="true" />
                  <span>Collapse sidebar</span>
                </>
              )}
            </button>
          </div>
        </div>
      )}
    </div>
  );

  return (
    <TooltipProvider delayDuration={200}>
      <a
        href="#main-content"
        className="sr-only z-50 rounded-md bg-primary px-4 py-2 text-sm font-medium text-white focus:not-sr-only focus:fixed focus:left-4 focus:top-4"
      >
        Skip to main content
      </a>
      <div className="min-h-screen bg-background">
        <aside
          id="app-navigation"
          className={cn(
            "fixed inset-y-0 left-0 z-30 hidden border-r border-white/[0.06] bg-sidebar transition-[width] duration-200 md:block",
            collapsed ? "w-[72px]" : "w-[248px]"
          )}
        >
          {sidebarContent()}
        </aside>

        {mobileOpen && (
          <div className="fixed inset-0 z-40 md:hidden">
            <div
              className="absolute inset-0 bg-slate-950/60"
              onClick={() => setMobileOpen(false)}
              aria-hidden="true"
            />
            <aside
              role="dialog"
              aria-modal="true"
              aria-label="Navigation menu"
              className="absolute inset-y-0 left-0 w-[280px] max-w-[85vw] animate-fade-in bg-sidebar shadow-pop"
            >
              {sidebarContent(() => setMobileOpen(false))}
            </aside>
          </div>
        )}

        <div
          className={cn(
            "flex min-h-screen flex-col transition-[padding] duration-200",
            collapsed ? "md:pl-[72px]" : "md:pl-[248px]"
          )}
        >
          <header className="sticky top-0 z-20 flex h-16 items-center justify-between gap-3 border-b border-border bg-surface px-4 sm:px-6 lg:px-8">
            <div className="flex min-w-0 items-center gap-2 sm:gap-3">
              <Button
                variant="ghost"
                size="icon"
                className="-ml-2 md:hidden"
                onClick={() => setMobileOpen(true)}
                aria-label="Open navigation"
                aria-expanded={mobileOpen}
                aria-controls="app-navigation"
              >
                <Menu className="h-5 w-5" />
              </Button>
              <div className="min-w-0">
                <Breadcrumbs
                  items={getBreadcrumbs(pathname, workspaceLabel, role)}
                />
              </div>
            </div>

            <div className="flex items-center gap-2 sm:gap-3">
              <span className="hidden items-center gap-2 rounded-md border border-border bg-slate-50 px-2.5 py-1.5 text-xs font-medium text-secondary lg:inline-flex">
                <RoleIcon className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
                {ROLE_LABELS[role]}
              </span>

              {user && (
                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <button
                      type="button"
                      className="flex items-center gap-2.5 rounded-lg border border-transparent py-1 pl-1 pr-1.5 transition-colors hover:border-border hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-primary/30 sm:pr-2"
                      aria-label="Open profile menu"
                    >
                      <Avatar className="h-8 w-8 ring-0">
                        <AvatarFallback className="bg-primary-soft text-[11px] text-primary">
                          {initials || "U"}
                        </AvatarFallback>
                      </Avatar>
                      <span className="hidden text-left sm:block">
                        <span className="block max-w-36 truncate text-[13px] font-semibold leading-5 text-foreground">
                          {user.full_name}
                        </span>
                        <span className="block text-[11px] leading-4 text-secondary">
                          {ROLE_LABELS[user.role]}
                        </span>
                      </span>
                      <ChevronDown
                        className="hidden h-3.5 w-3.5 text-slate-400 sm:block"
                        aria-hidden="true"
                      />
                    </button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end" className="w-60">
                    <DropdownMenuLabel>
                      <span className="block text-sm font-semibold text-foreground">
                        {user.full_name}
                      </span>
                      <span className="mt-0.5 block truncate font-normal text-secondary">
                        {user.email}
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
              )}
            </div>
          </header>

          <main
            id="main-content"
            className="min-w-0 flex-1 overflow-x-hidden px-4 py-6 sm:px-6 lg:px-8 lg:py-7"
            tabIndex={-1}
          >
            <div className="mx-auto w-full max-w-[1360px]">{children}</div>
          </main>
        </div>
      </div>
    </TooltipProvider>
  );
}
