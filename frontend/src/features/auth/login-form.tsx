"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { toast } from "sonner";
import { Eye, EyeOff, Loader2 } from "lucide-react";
import { useAuth } from "@/features/auth/auth-context";
import { resolveRoleHome } from "@/lib/permissions";
import { ApiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label, RequiredMark } from "@/components/ui/label";
import { FormError } from "@/components/feedback/error-state";

const loginSchema = z.object({
  email: z
    .string()
    .trim()
    .min(1, "Email is required.")
    .email("Enter a valid email address."),
  password: z.string().min(1, "Password is required."),
});

type LoginValues = z.infer<typeof loginSchema>;

function getErrorMessage(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 401) return "Invalid email or password.";
    if (error.status === 0) {
      return "Cannot reach the server. Check your connection and try again.";
    }
    if (error.status >= 500) {
      return "The server could not complete the request. Try again later.";
    }
    return error.message;
  }
  return "Sign in failed. Try again.";
}

export function LoginForm() {
  const router = useRouter();
  const { user, status, login } = useAuth();
  const [formError, setFormError] = useState<string | null>(null);
  const [showPassword, setShowPassword] = useState(false);

  useEffect(() => {
    if (status !== "authenticated" || !user) return;
    const home = resolveRoleHome(user.role);
    router.replace(home ?? "/unauthorized");
  }, [status, user, router]);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: "", password: "" },
  });

  const onSubmit = async (values: LoginValues) => {
    setFormError(null);
    try {
      const profile = await login(values);
      toast.success("Signed in successfully.");
      const home = resolveRoleHome(profile.role);
      router.replace(home ?? "/unauthorized");
    } catch (error) {
      setFormError(getErrorMessage(error));
    }
  };

  const busy = isSubmitting || status === "authenticating";

  return (
    <form className="space-y-5" onSubmit={handleSubmit(onSubmit)} noValidate>
      {status === "expired" && (
        <div
          role="status"
          className="rounded-md border border-warning/20 bg-warning/10 px-3 py-2 text-sm text-warning"
        >
          Your session expired. Sign in again to continue.
        </div>
      )}

      <div className="space-y-1.5">
        <Label htmlFor="email">
          Email
          <RequiredMark />
        </Label>
                  <Input
            className="h-11"
            id="email"
            type="email"
          autoComplete="email"
          inputMode="email"
          placeholder="name@example.com"
          aria-invalid={Boolean(errors.email)}
          aria-required="true"
          aria-describedby={errors.email ? "email-error" : undefined}
          disabled={busy}
          {...register("email")}
        />
        {errors.email && (
          <div id="email-error">
            <FormError>{errors.email.message}</FormError>
          </div>
        )}
      </div>

      <div className="space-y-1.5">
        <Label htmlFor="password">
          Password
          <RequiredMark />
        </Label>
        <div className="relative">
          <Input
            className="h-11 pr-11"
            id="password"
            type={showPassword ? "text" : "password"}
            autoComplete="current-password"
            placeholder="Enter your password"
            aria-invalid={Boolean(errors.password)}
            aria-required="true"
            aria-describedby={errors.password ? "password-error" : undefined}
            disabled={busy}
            {...register("password")}
          />
          <button
            type="button"
            onClick={() => setShowPassword((value) => !value)}
            className="absolute inset-y-0 right-0 flex w-11 items-center justify-center rounded-r-lg text-slate-400 transition-colors hover:text-foreground focus:outline-none focus-visible:ring-2 focus-visible:ring-primary/30"
            aria-label={showPassword ? "Hide password" : "Show password"}
            aria-pressed={showPassword}
            disabled={busy}
          >
            {showPassword ? (
              <EyeOff className="h-4 w-4" />
            ) : (
              <Eye className="h-4 w-4" />
            )}
          </button>
        </div>
        {errors.password && (
          <div id="password-error">
            <FormError>{errors.password.message}</FormError>
          </div>
        )}
      </div>

      {formError && (
        <div
          role="alert"
          className="rounded-md border border-danger/20 bg-danger/5 px-3 py-2 text-sm text-danger"
        >
          {formError}
        </div>
      )}

      <Button type="submit" size="lg" className="w-full" disabled={busy}>
        {busy && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
        {busy ? "Signing in…" : "Sign in"}
      </Button>

      <div className="text-center">
        <Link
          href="/forgot-password"
          className="text-sm text-primary underline-offset-4 hover:underline"
        >
          Forgot password?
        </Link>
      </div>
    </form>
  );
}
