import * as React from "react";
import { Label, RequiredMark } from "@/components/ui/label";
import { FormError } from "@/components/feedback/error-state";
import { cn } from "@/lib/utils";

interface FormFieldProps {
  /** Id of the form control. Used for the label `htmlFor` and message ids. */
  id: string;
  label: React.ReactNode;
  required?: boolean;
  /** Validation message shown below the control. */
  error?: React.ReactNode;
  /** Short helper text shown below the control when there is no error. */
  helper?: React.ReactNode;
  className?: string;
  children: React.ReactNode;
}

/**
 * Shared form field layout: label, control, helper text or validation
 * message in a consistent position. The control should use `id` and set
 * `aria-describedby` to `${id}-error` or `${id}-helper` when present.
 */
export function FormField({
  id,
  label,
  required = false,
  error,
  helper,
  className,
  children,
}: FormFieldProps) {
  return (
    <div className={cn("space-y-1.5", className)}>
      <Label htmlFor={id}>
        {label}
        {required && <RequiredMark />}
      </Label>
      {children}
      {error ? (
        <FormError id={`${id}-error`}>{error}</FormError>
      ) : helper ? (
        <p id={`${id}-helper`} className="text-xs leading-5 text-secondary">
          {helper}
        </p>
      ) : null}
    </div>
  );
}
