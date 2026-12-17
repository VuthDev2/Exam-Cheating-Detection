import type { BadgeProps } from "@/components/ui/badge";
import { ROLE_LABELS, SUPPORTED_ROLES } from "@/lib/permissions";
import type { Role, UserStatus } from "@/types";

export const USER_ROLES = SUPPORTED_ROLES;

export const USER_STATUSES: readonly UserStatus[] = ["active", "disabled"];

export const ROLE_BADGE_VARIANT: Record<Role, BadgeProps["variant"]> = {
  administrator: "primary",
  supervisor: "warning",
  student: "default",
};

export const STATUS_BADGE_VARIANT: Record<UserStatus, BadgeProps["variant"]> = {
  active: "success",
  disabled: "danger",
};

export function roleLabel(role: Role) {
  return ROLE_LABELS[role] ?? role;
}

export function statusLabel(status: UserStatus) {
  return status === "active" ? "Active" : "Disabled";
}
