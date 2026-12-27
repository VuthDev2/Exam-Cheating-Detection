"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  ChevronDown,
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
import type { NavGroup, NavItem } from "@/components/layout/navigation";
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
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/50 focus-visible:ring-offset-2 focus-visible:ring-offset-rail";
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

  const renderNavItem = (
    item: NavItem,
    compact = false,
    onNavigate?: () => void
  ) => {
    const active = isActive(item.href);
    const Icon = item.icon;
    return (
      <Link
        key={item.href}
        href={item.href}
        onClick={onNavigate}
        aria-current={active ? "page" : undefined}
        className={cn(
          "flex items-center gap-2 whitespace-nowrap rounded-lg px-3 py-2 text-sm font-medium transition-colors",
          active
            ? "bg-primary/10 text-primary-hover"
            : "text-secondary hover:bg-accent hover:text-foreground",
          compact && "w-full justify-start"
        )}
      >
        <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
        <span className="truncate">{item.label}</span>
      </Link>
    );
  };

  const sidebarContent = (onNavigate?: () => void) => (
    <div className="flex h-full flex-col">
      <div className="flex h-16 items-center justify-between gap-2 px-3">
        <Link
          href={homeHref}
          onClick={onNavigate}
          className={cn("flex min-w-0 items-center gap-2.5", SIDEBAR_FOCUS)}
        >
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-subtle">
            <ShieldCheck className="h-[18px] w-[18px]" aria-hidden="true" />
          </span>
          <span className="min-w-0">
            <span className="block truncate text-[15px] font-semibold leading-5 tracking-tight text-foreground">
              KIT Exam
            </span>
            <span className="block truncate text-meta text-secondary">
              {workspaceLabel}
            </span>
          </span>
        </Link>
        {onNavigate && (
          <button
            type="button"
            data-autofocus
            className={cn(
              "flex h-control w-control shrink-0 items-center justify-center rounded-lg text-secondary transition-colors duration-fast hover:bg-rail-hover hover:text-foreground",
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
        className="flex-1 overflow-y-auto py-3"
        aria-label="Primary navigation"
      >
        {navGroups.map((group, groupIndex) => (
          <div
            key={group.label}
            className={cn(groupIndex > 0 && "mt-3 border-t border-rail-border pt-3")}
          >
            <p className="px-3 pb-1.5 text-overline uppercase text-rail-muted">
              {group.label}
            </p>
            <div className="space-y-1">
              {group.items.map((item) =>
                renderNavItem(item, true, () => setMobileOpen(false))
              )}
            </div>
          </div>
        ))}
      </nav>

      <div className="border-t border-rail-border p-3">
        <button
          type="button"
          onClick={() => {
            handleLogout();
            onNavigate?.();
          }}
          className={cn(
            "flex w-full items-center gap-3 rounded-xl px-3 py-2 text-sm font-medium text-danger transition-colors hover:bg-danger/10",
            SIDEBAR_FOCUS
          )}
        >
          <LogOut className="h-4 w-4" aria-hidden="true" />
          Sign out
        </button>
      </div>
    </div>
  );

  const profileMenu = (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          className="flex h-control items-center gap-2.5 rounded-lg border border-transparent pl-1 pr-1 transition-colors duration-fast hover:border-border hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40 focus-visible:ring-offset-2 sm:pr-2"
          aria-label={
            user
              ? `Open profile menu: ${initials || "U"} ${user.full_name} ${ROLE_LABELS[user.role]}`
              : "Open profile menu"
          }
        >
          <Avatar className="h-8 w-8 ring-0" aria-hidden="true">
            <AvatarFallback className="bg-primary-soft text-[11px] text-primary">
              {initials || "U"}
            </AvatarFallback>
          </Avatar>{" "}
          <span className="hidden text-left sm:block">
            <span className="block max-w-36 truncate text-[13px] font-semibold capitalize leading-5 text-foreground">
              {user?.full_name}
            </span>{" "}
            <span className="block text-meta text-secondary">
              {user ? ROLE_LABELS[user.role] : ""}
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
            {user ? ROLE_LABELS[user.role] : ""}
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
    <TooltipProviderWrapper>
      <a
        href="#main-content"
        className="sr-only z-50 rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground focus:not-sr-only focus:fixed focus:left-4 focus:top-4"
      >
        Skip to main content
      </a>
      <div className="min-h-screen bg-background">
        {/* Mobile top bar */}
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between gap-3 border-b border-border bg-surface px-4 sm:px-6 lg:hidden">
          <div className="flex items-center gap-2">
            <Button
              ref={menuButtonRef}
              variant="ghost"
              size="icon"
              className="-ml-2"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation"
              aria-expanded={mobileOpen}
              aria-controls={MOBILE_NAV_ID}
            >
              <Menu className="h-5 w-5" aria-hidden="true" />
            </Button>
            <Link href={homeHref} className="flex items-center gap-2">
              <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary text-primary-foreground">
                <ShieldCheck className="h-4 w-4" aria-hidden="true" />
              </span>
              <span className="text-[15px] font-semibold tracking-tight text-foreground">
                KIT Exam
              </span>
            </Link>
          </div>
          <div className="flex shrink-0 items-center gap-2">{profileMenu}</div>
        </header>

        {/* Desktop horizontal navigation */}
        <header
          id="app-desktop-navigation"
          className="hidden border-b border-border bg-surface/95 backdrop-blur lg:block"
          inert={mobileOpen || undefined}
        >
          <div className="mx-auto flex h-16 max-w-[1360px] items-center gap-6 px-4 sm:px-6 lg:px-page">
            <Link
              href={homeHref}
              className="flex shrink-0 items-center gap-2.5 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40"
            >
              <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-subtle">
                <ShieldCheck className="h-[18px] w-[18px]" aria-hidden="true" />
              </span>
              <span className="min-w-0">
                <span className="block truncate text-[15px] font-semibold leading-5 tracking-tight text-foreground">
                  KIT Exam
                </span>
                <span className="block truncate text-meta text-secondary">
                  {workspaceLabel}
                </span>
              </span>
            </Link>

            <nav
              aria-label="Primary navigation"
              className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
            >
              {navGroups.map((group) => (
                <div
                  key={group.label}
                  role="group"
                  aria-label={group.label}
                  className="flex shrink-0 items-center gap-1"
                >
                  <span className="sr-only">{group.label}</span>
                  {group.items.map((item) => renderNavItem(item))}
                </div>
              ))}
            </nav>

            <div className="flex shrink-0 items-center gap-2">{profileMenu}</div>
          </div>
        </header>

        {/* Breadcrumbs bar */}
        <div className="border-b border-border bg-background px-4 py-2 sm:px-6 lg:px-page">
          <div className="mx-auto max-w-[1360px]">
            <Breadcrumbs items={getBreadcrumbsSafe(pathname, role, workspaceLabel)} />
          </div>
        </div>

        {mobileOpen && (
          <div className="fixed inset-0 z-40 lg:hidden">
            <div
              data-testid="navigation-backdrop"
              className="absolute inset-0 bg-foreground/40 backdrop-blur-[2px]"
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
              className="absolute bottom-3 left-3 top-3 w-[272px] max-w-[85vw] overflow-hidden rounded-2xl border border-rail-border bg-rail shadow-pop outline-none"
            >
              {sidebarContent(() => setMobileOpen(false))}
            </aside>
          </div>
        )}

        <div inert={mobileOpen || undefined}>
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
    </TooltipProviderWrapper>
  );
}

// Need getBreadcrumbs import
import { getBreadcrumbs } from "@/components/layout/navigation";
function getBreadcrumbsSafe(pathname: string, role: Role, workspaceLabel: string) {
  return getBreadcrumbs(pathname, role, workspaceLabel);
}

// Tooltip provider wrapper to avoid import complexity
import { TooltipProvider } from "@/components/ui/tooltip";
function TooltipProviderWrapper({ children }: { children: React.ReactNode }) {
  return <TooltipProvider delayDuration={200}>{children}</TooltipProvider>;
}
