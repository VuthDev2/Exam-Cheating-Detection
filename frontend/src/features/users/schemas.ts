import { z } from "zod";

const roleSchema = z.enum(["administrator", "supervisor", "student"]);
const statusSchema = z.enum(["active", "disabled"]);

export const createUserSchema = z.object({
  email: z
    .string()
    .trim()
    .min(1, "Email is required.")
    .regex(/^[^@\s]+@[^@\s]+$/, "Enter a valid email address."),
  full_name: z.string().trim().min(1, "Full name is required."),
  password: z
    .string()
    .min(1, "Password is required.")
    .max(128, "Password must be 128 characters or fewer."),
  role: roleSchema,
});

export const updateUserSchema = z.object({
  full_name: z.string().trim().min(1, "Full name is required."),
  role: roleSchema,
  status: statusSchema,
});

export const resetPasswordSchema = z
  .object({
    password: z
      .string()
      .min(1, "Password is required.")
      .max(128, "Password must be 128 characters or fewer."),
    confirmPassword: z.string().min(1, "Confirm the new password."),
  })
  .refine((values) => values.password === values.confirmPassword, {
    message: "Passwords do not match.",
    path: ["confirmPassword"],
  });

export type CreateUserValues = z.infer<typeof createUserSchema>;
export type UpdateUserValues = z.infer<typeof updateUserSchema>;
export type ResetPasswordValues = z.infer<typeof resetPasswordSchema>;
