import { z } from "zod";

export const retentionPolicyFormSchema = z.object({
  record_category: z.string().min(1, "Select a record category."),
  policy_version: z
    .string()
    .trim()
    .min(1, "Policy version is required.")
    .max(30, "Policy version must be 30 characters or fewer."),
  retention_duration_days: z
    .string()
    .trim()
    .refine(
      (value) => value === "" || (/^\d+$/.test(value) && Number(value) >= 1),
      "Enter a whole number of days, 1 or more."
    ),
  legal_hold_supported: z.boolean(),
});

export type RetentionPolicyFormValues = z.infer<
  typeof retentionPolicyFormSchema
>;
