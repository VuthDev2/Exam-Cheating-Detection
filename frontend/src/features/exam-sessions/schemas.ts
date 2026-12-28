import { z } from "zod";

const requiredDateTime = (label: string) =>
  z
    .string()
    .min(1, `${label} is required.`)
    .refine(
      (value) => !Number.isNaN(new Date(value).getTime()),
      "Enter a valid date and time."
    );

const scheduleShape = {
  scheduled_start: requiredDateTime("Start time"),
  scheduled_end: requiredDateTime("End time"),
};

type ScheduleValues = {
  scheduled_start: string;
  scheduled_end: string;
};

function refineSchedule(values: ScheduleValues, ctx: z.RefinementCtx) {
  const start = new Date(values.scheduled_start).getTime();
  const end = new Date(values.scheduled_end).getTime();
  if (start === start && end === end && end <= start) {
    ctx.addIssue({
      code: "custom",
      path: ["scheduled_end"],
      message: "End time must be after start time.",
    });
  }
}

export const createExamSessionSchema = z
  .object({
    exam_id: z.string().min(1, "Exam is required."),
    ...scheduleShape,
    allow_link_join: z.boolean().optional(),
    join_code: z.string().optional(),
  })
  .superRefine(refineSchedule);

export const updateExamSessionSchema = z
  .object({
    ...scheduleShape,
    allow_link_join: z.boolean().optional(),
    join_code: z.string().optional(),
  })
  .superRefine(refineSchedule);

export type CreateExamSessionValues = z.infer<
  typeof createExamSessionSchema
>;
export type UpdateExamSessionValues = z.infer<
  typeof updateExamSessionSchema
>;
