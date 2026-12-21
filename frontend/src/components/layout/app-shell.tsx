"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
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
import { Breadcrumbs } from "@/components/ui/breadcrumbs";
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
import {
  getBreadcrumbs,
  type NavGroup,
  type NavItem,
} from "@/components/layout/navigation";
import type { Role } from "@/types";

export type { NavGroup, NavItem };

interface AppShellProps {
  navGroups: NavGroup[];
  workspaceLabel: string;
  role: Role;
  children: React.ReactNode;
}

const MOBILE_NAV_ID = "app-mobile-navigation";
const SIDEBAR_FOCUS =
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/50 focus-visible:ring-offset-2 focus-visible:ring-offset-sidebar";
const SIDEBAR_FOCUSABLE_SELECTOR =
  'a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])';

export function AppShell({
  navGroups,
  workspaceLabel,
  role,
  children,
}: AppShellProps) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, logout } = useAuth();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const menuButtonRef = useRef<HTMLButtonElement>(null);
  const drawerRef = useRef<HTMLElement>(null);
  const wasMobileOpen = useRef(false);

  const homeHref = ROLE_HOME[role];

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

    drawer
      ?.querySelector<HTMLElement>("[data-autofocus]")
      ?.focus();

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        setMobileOpen(false);
        return;
      }
      if (event.key !== "Tab" || !drawer) return;

      const focusable = Array.from(
        drawer.querySelectorAll<HTMLElement>(SIDEBAR_FOCUSABLE_SELECTOR)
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
    logout();
    router.replace("/login");
  };

  const isActive = (href: string) =>
    pathname === href || pathname.startsWith(`${href}/`);

  const sidebarContent = (onNavigate?: () => void) => {
    const compact = collapsed && !onNavigate;
    return (
      <div className="flex h-full flex-col">
        <div className="flex h-16 shrink-0 items-center justify-between gap-2 border-b border-sidebar-border px-4">
          <Link
            href={homeHref}
            onClick={onNavigate}
            className={cn(
              "flex min-w-0 items-center gap-2.5 rounded-lg overflow-hidden",
              compact && "mx-auto",
              SIDEBAR_FOCUS
            )}
          >
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground">
              <ShieldCheck className="h-[18px] w-[18px]" aria-hidden="true" />
            </span>
            {compact ? (
              <span className="sr-only">KIT Exam home</span>
            ) : (
              <span className="min-w-0">
                <span className="block truncate text-[15px] font-semibold leading-5 tracking-tight text-white">
                  KIT Exam
                </span>
                <span className="block truncate text-meta text-sidebar-muted">
                  {workspaceLabel}
                </span>
              </span>
            )}
          </Link>
          {!onNavigate && (
            <button
              type="button"
              onClick={() => setCollapsed((value) => !value)}
              className={cn(
                "flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-sidebar-muted transition-colors duration-fast hover:bg-sidebar-hover hover:text-white",
                SIDEBAR_FOCUS
              )}
              aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
              aria-expanded={!collapsed}
              title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            >
              {collapsed ? (
                <ChevronRight className="h-4 w-4" aria-hidden="true" />
              ) : (
                <ChevronLeft className="h-4 w-4" aria-hidden="true" />
              )}
            </button>
          )}
          {onNavigate && (
            <button
              type="button"
              data-autofocus
              className={cn(
                "flex h-control w-control shrink-0 items-center justify-center rounded-lg text-sidebar-muted transition-colors duration-fast hover:bg-sidebar-hover hover:text-white",
                SIDEBAR_FOCUS
              )}
              onClick={onNavigate}
              aria-label="Close navigation"
            >
              <X className="h-5 w-5" aria-hidden="true" />
            </button>
          )}
        </div>

        <nav
          className="flex-1 overflow-y-auto px-3 py-4"
          aria-label="Primary navigation"
        >
          {navGroups.map((group, groupIndex) => (
            <div
              key={group.label}
              className={cn(
                groupIndex > 0 &&
                  "mt-4 border-t border-sidebar-border pt-4"
              )}
            >
              {!compact && (
                <p className="px-3 pb-1.5 text-overline uppercase text-sidebar-muted">
                  {group.label}
                </p>
              )}
              <div className="space-y-1">
                {group.items.map((item) => {
                  const active = isActive(item.href);
                  const Icon = item.icon;
                  const link = (
                    <Link
                      key={item.href}
                      href={item.href}
                      onClick={onNavigate}
                      aria-current={active ? "page" : undefined}
                      className={cn(
                        "group relative flex h-control items-center gap-3 rounded-lg px-3 text-subtitle transition-colors duration-fast",
                        active
                          ? "bg-sidebar-active text-white"
                          : "text-white hover:bg-sidebar-hover",
                        compact && "justify-center px-0",
                        SIDEBAR_FOCUS
                      )}
                    >
                      {active && (
                        <span
                          className="absolute left-0 top-1/2 h-5 w-0.5 -translate-y-1/2 rounded-r-full bg-sidebar-accent"
                          aria-hidden="true"
                        />
                      )}
                      <Icon
                        aria-hidden="true"
                        className={cn(
                          "h-4 w-4 shrink-0",
                          active
                            ? "text-sidebar-accent"
                            : "text-sidebar-muted group-hover:text-white"
                        )}
                      />
                      {compact ? (
                        <span className="sr-only">{item.label}</span>
                      ) : (
                        <span className="truncate">{item.label}</span>
                      )}
                    </Link>
                  );

                  if (compact) {
                    return (
                      <Tooltip key={item.href}>
                        <TooltipTrigger asChild>{link}</TooltipTrigger>
                        <TooltipContent side="right">
                          {item.label}
                        </TooltipContent>
                      </Tooltip>
                    );
                  }
                  return link;
                })}
              </div>
            </div>
          ))}
        </nav>
      </div>
    );
  };

  return (
    <TooltipProvider delayDuration={200}>
      <a
        href="#main-content"
        className="sr-only z-50 rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground focus:not-sr-only focus:fixed focus:left-4 focus:top-4"
      >
        Skip to main content
      </a>
      <div className="min-h-screen bg-background">
        <aside
          id="app-desktop-navigation"
          className={cn(
            "fixed inset-y-0 left-0 z-30 hidden border-r border-sidebar-border bg-sidebar transition-[width] duration-base lg:block",
            collapsed ? "w-[72px]" : "w-[264px]"
          )}
          inert={mobileOpen || undefined}
        >
          {sidebarContent()}
        </aside>

        {mobileOpen && (
          <div className="fixed inset-0 z-40 lg:hidden">
            <div
              data-testid="navigation-backdrop"
              className="absolute inset-0 bg-foreground/50"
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
              className="absolute inset-y-0 left-0 w-[280px] max-w-[85vw] bg-sidebar shadow-pop outline-none"
            >
              {sidebarContent(() => setMobileOpen(false))}
            </aside>
          </div>
        )}

        <div
          className={cn(
            "flex min-h-screen min-w-0 flex-col transition-[padding] duration-base",
            collapsed ? "lg:pl-[72px]" : "lg:pl-[264px]"
          )}
          inert={mobileOpen || undefined}
        >
          <header className="sticky top-0 z-20 flex h-16 items-center justify-between gap-3 border-b border-border bg-surface px-4 sm:px-6 lg:px-page">
            <div className="flex min-w-0 items-center gap-2 sm:gap-3">
              <Button
                ref={menuButtonRef}
                variant="ghost"
                size="icon"
                className="-ml-2 lg:hidden"
                onClick={() => setMobileOpen(true)}
                aria-label="Open navigation"
                aria-expanded={mobileOpen}
                aria-controls={MOBILE_NAV_ID}
              >
                <Menu className="h-5 w-5" aria-hidden="true" />
              </Button>
              <div className="min-w-0">
                <Breadcrumbs
                  items={getBreadcrumbs(pathname, role, workspaceLabel)}
                />
              </div>
            </div>

            <div className="flex shrink-0 items-center gap-2">
              {user && (
                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <button
                      type="button"
                      className="flex h-control items-center gap-2.5 rounded-lg border border-transparent pl-1 pr-1 transition-colors duration-fast hover:border-border hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40 focus-visible:ring-offset-2 sm:pr-2"
                      aria-label="Open profile menu"
                    >
                      <Avatar className="h-8 w-8 ring-0">
                        <AvatarFallback className="bg-primary-soft text-[11px] text-primary">
                          {initials || "U"}
                        </AvatarFallback>
                      </Avatar>
                      <span className="hidden text-left sm:block">
                        <span className="block max-w-36 truncate text-[13px] font-semibold capitalize leading-5 text-foreground">
                          {user.full_name}
                        </span>
                        <span className="block text-meta text-secondary">
                          {ROLE_LABELS[user.role]}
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
                        {user.full_name}
                      </span>
                      <span className="mt-0.5 block truncate font-normal text-secondary">
                        {user.email}
                      </span>
                      <span className="mt-1 block font-normal text-secondary">
                        {ROLE_LABELS[user.role]}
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
            className="min-w-0 flex-1 overflow-x-hidden px-4 py-6 sm:px-6 lg:px-page lg:py-page"
            tabIndex={-1}
          >
            <div className="mx-auto min-w-0 w-full max-w-[1360px]">
              {children}
            </div>
          </main>
        </div>
      </div>
    </TooltipProvider>
  );
}
