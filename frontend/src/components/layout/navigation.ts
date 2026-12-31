import type { LucideIcon } from "lucide-react";
import {
  Activity,
  Archive,
  BookOpen,
  CalendarClock,
  ClipboardList,
  History,
  LayoutDashboard,
  MessageSquareCheck,
  UserCircle,
  Users,
} from "lucide-react";
import { ROLE_HOME } from "@/lib/permissions";
import type { BreadcrumbItem } from "@/components/ui/breadcrumbs";
import type { Role } from "@/types";

export interface NavItem {
  label: string;
  href: string;
  icon: LucideIcon;
}

export interface NavGroup {
  label: string;
  items: NavItem[];
}

export const WORKSPACE_LABELS: Record<Role, string> = {
  administrator: "Administration",
  supervisor: "Examination oversight",
  student: "Student portal",
};

export const NAV_GROUPS: Record<Role, NavGroup[]> = {
  administrator: [
    {
      label: "Overview",
      items: [
        {
          label: "Dashboard",
          href: "/admin/dashboard",
          icon: LayoutDashboard,
        },
      ],
    },
    {
      label: "Management",
      items: [
        { label: "Users", href: "/admin/users", icon: Users },
        { label: "Exams", href: "/admin/exams", icon: ClipboardList },
        {
          label: "Question bank",
          href: "/admin/question-bank",
          icon: BookOpen,
        },
        {
          label: "Exam sessions",
          href: "/admin/exam-sessions",
          icon: CalendarClock,
        },
        { label: "Results", href: "/admin/results", icon: ClipboardList },
        {
          label: "Retention policies",
          href: "/admin/retention",
          icon: Archive,
        },
      ],
    },
    {
      label: "Monitoring and review",
      items: [
        { label: "Monitoring", href: "/admin/monitoring", icon: Activity },
        {
          label: "Event review",
          href: "/admin/events",
          icon: MessageSquareCheck,
        },
      ],
    },
  ],
  supervisor: [
    {
      label: "Overview",
      items: [
        {
          label: "Dashboard",
          href: "/supervisor/dashboard",
          icon: LayoutDashboard,
        },
      ],
    },
    {
      label: "Exam sessions",
      items: [
        {
          label: "Assigned exam sessions",
          href: "/supervisor/exams",
          icon: CalendarClock,
        },
        { label: "Monitoring", href: "/supervisor/monitoring", icon: Activity },
      ],
    },
    {
      label: "Review",
      items: [
        {
          label: "Event review",
          href: "/supervisor/reviews",
          icon: MessageSquareCheck,
        },
        { label: "Review history", href: "/supervisor/history", icon: History },
      ],
    },
  ],
  student: [
    {
      label: "Overview",
      items: [
        {
          label: "Dashboard",
          href: "/student/dashboard",
          icon: LayoutDashboard,
        },
      ],
    },
    {
      label: "Exams",
      items: [
        {
          label: "My exams",
          href: "/student/exams",
          icon: CalendarClock,
        },
        { label: "History", href: "/student/history", icon: History },
        { label: "My results", href: "/student/results", icon: ClipboardList },
      ],
    },
    {
      label: "Account",
      items: [
        { label: "Profile", href: "/student/profile", icon: UserCircle },
      ],
    },
  ],
};

interface RouteDefinition {
  pattern: string;
  crumbs: BreadcrumbItem[];
}

// Exact route patterns for breadcrumb labels. Redirect aliases keep their own
// pattern so a breadcrumb still resolves if aliases are ever rendered.
const ROUTE_BREADCRUMBS: Record<Role, RouteDefinition[]> = {
  administrator: [
    { pattern: "/admin/dashboard", crumbs: [{ label: "Dashboard" }] },
    { pattern: "/admin/users", crumbs: [{ label: "Users" }] },
    {
      pattern: "/admin/users/:userId",
      crumbs: [
        { label: "Users", href: "/admin/users" },
        { label: "User details" },
      ],
    },
    { pattern: "/admin/exams", crumbs: [{ label: "Exams" }] },
    {
      pattern: "/admin/question-bank",
      crumbs: [{ label: "Question bank" }],
    },
    {
      pattern: "/admin/exams/:examId",
      crumbs: [
        { label: "Exams", href: "/admin/exams" },
        { label: "Exam details" },
      ],
    },
    {
      pattern: "/admin/exam-sessions",
      crumbs: [{ label: "Exam sessions" }],
    },
    {
      pattern: "/admin/exam-sessions/:sessionId",
      crumbs: [
        { label: "Exam sessions", href: "/admin/exam-sessions" },
        { label: "Session details" },
      ],
    },
    { pattern: "/admin/monitoring", crumbs: [{ label: "Monitoring" }] },
    {
      pattern: "/admin/monitoring/:monitoringSessionId",
      crumbs: [
        { label: "Monitoring", href: "/admin/monitoring" },
        { label: "Monitoring details" },
      ],
    },
    { pattern: "/admin/events", crumbs: [{ label: "Event review" }] },
    { pattern: "/admin/results", crumbs: [{ label: "Results" }] },
    {
      pattern: "/admin/retention",
      crumbs: [{ label: "Retention policies" }],
    },
    {
      pattern: "/admin/grading/:attemptId",
      crumbs: [
        { label: "Results", href: "/admin/results" },
        { label: "Manual grading" },
      ],
    },
  ],
  supervisor: [
    { pattern: "/supervisor/dashboard", crumbs: [{ label: "Dashboard" }] },
    { pattern: "/supervisor/exams", crumbs: [{ label: "Assigned exam sessions" }] },
    {
      pattern: "/supervisor/exams/:sessionId",
      crumbs: [
        { label: "Assigned exam sessions", href: "/supervisor/exams" },
        { label: "Session details" },
      ],
    },
    {
      pattern: "/supervisor/exam-sessions",
      crumbs: [{ label: "Assigned exam sessions" }],
    },
    {
      pattern: "/supervisor/exam-sessions/:sessionId",
      crumbs: [
        { label: "Assigned exam sessions", href: "/supervisor/exams" },
        { label: "Session details" },
      ],
    },
    {
      pattern: "/supervisor/sessions",
      crumbs: [{ label: "Assigned exam sessions" }],
    },
    {
      pattern: "/supervisor/sessions/:sessionId",
      crumbs: [
        { label: "Assigned exam sessions", href: "/supervisor/exams" },
        { label: "Session details" },
      ],
    },
    { pattern: "/supervisor/monitoring", crumbs: [{ label: "Monitoring" }] },
    {
      pattern: "/supervisor/monitoring/:monitoringSessionId",
      crumbs: [
        { label: "Monitoring", href: "/supervisor/monitoring" },
        { label: "Monitoring details" },
      ],
    },
    { pattern: "/supervisor/reviews", crumbs: [{ label: "Event review" }] },
    { pattern: "/supervisor/events", crumbs: [{ label: "Event review" }] },
    { pattern: "/supervisor/history", crumbs: [{ label: "Review history" }] },
    {
      pattern: "/supervisor/users/:userId",
      crumbs: [{ label: "Students" }, { label: "Student details" }],
    },
  ],
  student: [
    { pattern: "/student/dashboard", crumbs: [{ label: "Dashboard" }] },
    { pattern: "/student/results", crumbs: [{ label: "My results" }] },
    { pattern: "/student/exams", crumbs: [{ label: "My exams" }] },
    {
      pattern: "/student/exams/:sessionId",
      crumbs: [
        { label: "My exams", href: "/student/exams" },
        { label: "Session details" },
      ],
    },
    { pattern: "/student/history", crumbs: [{ label: "History" }] },
    { pattern: "/student/profile", crumbs: [{ label: "Profile" }] },
  ],
};

function matchesPattern(pattern: string, pathname: string) {
  const patternParts = pattern.split("/").filter(Boolean);
  const pathParts = pathname.split("/").filter(Boolean);
  if (patternParts.length !== pathParts.length) return false;
  return patternParts.every(
    (part, index) => part.startsWith(":") || part === pathParts[index]
  );
}

function titleCaseSegment(segment: string) {
  return segment
    .split("-")
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

export function getBreadcrumbs(
  pathname: string,
  role: Role,
  workspaceLabel: string
): BreadcrumbItem[] {
  const normalized =
    pathname.length > 1 ? pathname.replace(/\/+$/, "") : pathname;
  const route = ROUTE_BREADCRUMBS[role].find((definition) =>
    matchesPattern(definition.pattern, normalized)
  );

  const crumbs =
    route?.crumbs ?? [
      {
        label:
          titleCaseSegment(normalized.split("/").filter(Boolean).pop() ?? "") ||
          workspaceLabel,
      },
    ];

  return [
    {
      label: workspaceLabel,
      href: crumbs.length > 1 ? ROLE_HOME[role] : undefined,
    },
    ...crumbs,
  ];
}
