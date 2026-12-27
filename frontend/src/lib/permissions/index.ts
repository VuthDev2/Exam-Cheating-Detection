import type { Role, User } from "@/types";

export const SUPPORTED_ROLES: readonly Role[] = [
  "administrator",
  "supervisor",
  "student",
];

export const ROLE_HOME: Record<Role, string> = {
  administrator: "/admin/dashboard",
  supervisor: "/supervisor/dashboard",
  student: "/student/dashboard",
};

export const ROLE_LABELS: Record<Role, string> = {
  administrator: "Administrator",
  supervisor: "Supervisor",
  student: "Student",
};

export function isSupportedRole(role: string): role is Role {
  return (SUPPORTED_ROLES as readonly string[]).includes(role);
}

export function resolveRoleHome(role: string): string | null {
  if (!isSupportedRole(role)) return null;
  return ROLE_HOME[role];
}

export function isRole(user: User | null, role: Role): boolean {
  return user?.role === role;
}

export function hasRole(user: User | null, roles: Role[]): boolean {
  return Boolean(user && roles.includes(user.role));
}

export function canManageUsers(user: User | null) {
  return isRole(user, "administrator");
}

export function canManageExams(user: User | null) {
  // Exam and exam-session management is administrator-only (UX-2B).
  return isRole(user, "administrator");
}

export function canMonitorSessions(user: User | null) {
  return hasRole(user, ["administrator", "supervisor"]);
}

export function canReviewEvents(user: User | null) {
  return hasRole(user, ["administrator", "supervisor"]);
}

export function homeForRole(role: Role) {
  return ROLE_HOME[role];
}
