import type { StatusTone } from "@/lib/status";
import type { RetentionApprovalStatus } from "@/types";

export const RETENTION_CATEGORIES = [
  {
    value: "operational_monitoring",
    label: "Operational monitoring",
    description: "Monitoring sessions and their events.",
  },
  {
    value: "academic_review",
    label: "Academic review",
    description: "Supervisor reviews of monitoring events.",
  },
  {
    value: "acknowledgement_evidence",
    label: "Acknowledgement evidence",
    description: "Student monitoring notice acknowledgements.",
  },
  {
    value: "access_audit",
    label: "Access audit",
    description: "Records of who accessed monitoring data.",
  },
  {
    value: "authentication_sessions",
    label: "Authentication sessions",
    description: "Sign-in sessions.",
  },
  {
    value: "login_attempts",
    label: "Login attempts",
    description: "Sign-in attempt records.",
  },
  {
    value: "exam_records",
    label: "Exam records",
    description: "Exam sessions and participant records.",
  },
] as const;

const CATEGORY_LABELS: Record<string, string> = Object.fromEntries(
  RETENTION_CATEGORIES.map((category) => [category.value, category.label])
);

export function retentionCategoryLabel(value: string) {
  return CATEGORY_LABELS[value] ?? value;
}

export const RETENTION_APPROVAL_LABELS: Record<RetentionApprovalStatus, string> =
  {
    draft: "Draft",
    approved: "Approved",
    revoked: "Revoked",
  };

export const RETENTION_APPROVAL_TONES: Record<RetentionApprovalStatus, StatusTone> =
  {
    draft: "neutral",
    approved: "success",
    revoked: "danger",
  };
