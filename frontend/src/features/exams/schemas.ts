import { z } from "zod";

const dateTimeField = z
  .string()
  .refine(
    (value) => value === "" || !Number.isNaN(new Date(value).getTime()),
    "Enter a valid date and time."
  );

export const examFormSchema = z
  .object({
    title: z.string().trim().min(1, "Title is required."),
    description: z.string(),
    scheduled_start: dateTimeField,
    scheduled_end: dateTimeField,
    duration_minutes: z
      .number()
      .refine((value) => Number.isFinite(value), "Duration is required.")
      .refine((value) => Number.isInteger(value), "Duration must be a whole number.")
      .refine((value) => value > 0, "Duration must be greater than 0."),
    status: z.enum(["draft", "published", "archived"]),
  })
  .superRefine((values, ctx) => {
    if (values.scheduled_start && values.scheduled_end) {
      const start = new Date(values.scheduled_start).getTime();
      const end = new Date(values.scheduled_end).getTime();
      if (end <= start) {
        ctx.addIssue({
          code: "custom",
          path: ["scheduled_end"],
          message: "End time must be after start time.",
        });
      }
    }
  });

export type ExamFormValues = z.infer<typeof examFormSchema>;
