import { ROLE_LABELS, SUPPORTED_ROLES } from "@/lib/permissions";
import {
  USER_STATUS_PRESENTATION,
  getStatusPresentation,
  type StatusTone,
} from "@/lib/status";
import type { Role, UserStatus } from "@/types";

export const USER_ROLES = SUPPORTED_ROLES;

export const USER_STATUSES: readonly UserStatus[] = ["active", "disabled"];

export const ROLE_BADGE_VARIANT: Record<Role, StatusTone> = {
  administrator: "info",
  supervisor: "warning",
  student: "neutral",
};

/** Derived from the shared status map. Use `statusTone("user", status)`. */
export const STATUS_BADGE_VARIANT: Record<UserStatus, StatusTone> = {
  active: USER_STATUS_PRESENTATION.active.tone,
  disabled: USER_STATUS_PRESENTATION.disabled.tone,
};

export function roleLabel(role: Role) {
  return ROLE_LABELS[role] ?? role;
}

export function statusLabel(status: UserStatus | string) {
  return getStatusPresentation("user", status).label;
}
