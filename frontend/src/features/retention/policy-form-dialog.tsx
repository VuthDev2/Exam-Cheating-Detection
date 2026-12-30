"use client";

import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { FormField } from "@/components/ui/form-field";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { FormErrorBox } from "@/components/feedback/error-state";
import { retentionApi, type RetentionPolicyCreateInput } from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import { RETENTION_CATEGORIES } from "@/features/retention/constants";
import { retentionQueryKeys } from "@/features/retention/queries";
import {
  retentionPolicyFormSchema,
  type RetentionPolicyFormValues,
} from "@/features/retention/schemas";
import type { RetentionPolicy } from "@/types";

interface RetentionPolicyFormDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  policy?: RetentionPolicy;
}

export function RetentionPolicyFormDialog({
  open,
  onOpenChange,
  policy,
}: RetentionPolicyFormDialogProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-xl">
        {open && (
          <RetentionPolicyForm
            key={policy?.id ?? "create"}
            policy={policy}
            onDone={() => onOpenChange(false)}
          />
        )}
      </DialogContent>
    </Dialog>
  );
}

function RetentionPolicyForm({
  policy,
  onDone,
}: {
  policy?: RetentionPolicy;
  onDone: () => void;
}) {
  const isEdit = Boolean(policy);
  const queryClient = useQueryClient();
  const [formError, setFormError] = useState<string | null>(null);

  const form = useForm<RetentionPolicyFormValues>({
    resolver: zodResolver(retentionPolicyFormSchema),
    defaultValues: {
      record_category:
        policy?.record_category ?? RETENTION_CATEGORIES[0].value,
      policy_version: policy?.policy_version ?? "",
      retention_duration_days:
        policy?.retention_duration_days != null
          ? String(policy.retention_duration_days)
          : "",
      legal_hold_supported: policy?.legal_hold_supported ?? false,
    },
  });

  const createMutation = useMutation({
    mutationFn: (payload: RetentionPolicyCreateInput) =>
      retentionApi.create(payload),
  });
  const updateMutation = useMutation({
    mutationFn: (payload: Partial<RetentionPolicyCreateInput>) =>
      retentionApi.update(policy!.id, payload),
  });

  const onSubmit = form.handleSubmit(async (values) => {
    setFormError(null);
    const payload: RetentionPolicyCreateInput = {
      record_category: values.record_category,
      policy_version: values.policy_version,
      retention_duration_days:
        values.retention_duration_days === ""
          ? null
          : Number(values.retention_duration_days),
      legal_hold_supported: values.legal_hold_supported,
    };

    try {
      if (isEdit) {
        await updateMutation.mutateAsync(payload);
        toast.success("Policy updated.");
      } else {
        await createMutation.mutateAsync(payload);
        toast.success("Policy created as draft.");
      }
      void queryClient.invalidateQueries({ queryKey: retentionQueryKeys.all });
      onDone();
    } catch (error) {
      setFormError(getApiErrorMessage(error));
    }
  });

  const pending = createMutation.isPending || updateMutation.isPending;

  return (
    <>
      <DialogHeader>
        <DialogTitle>
          {isEdit ? "Edit retention policy" : "New retention policy"}
        </DialogTitle>
        <DialogDescription>
          A policy is created as a draft. Approve it first, then activate it.
          Policies set rules only and do not delete records.
        </DialogDescription>
      </DialogHeader>

      <form className="space-y-4" onSubmit={onSubmit} noValidate>
        <Controller
          control={form.control}
          name="record_category"
          render={({ field }) => {
            const selected = RETENTION_CATEGORIES.find(
              (category) => category.value === field.value
            );
            return (
              <FormField
                id="retention-category"
                label="Record category"
                required
                error={form.formState.errors.record_category?.message}
                helper={selected?.description}
              >
                <Select value={field.value} onValueChange={field.onChange}>
                  <SelectTrigger id="retention-category">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {RETENTION_CATEGORIES.map((category) => (
                      <SelectItem key={category.value} value={category.value}>
                        {category.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </FormField>
            );
          }}
        />

        <FormField
          id="retention-version"
          label="Policy version"
          required
          error={form.formState.errors.policy_version?.message}
          helper="For example: v1, 2026.1. Each category and version pair must be unique."
        >
          <Input
            id="retention-version"
            placeholder="v1"
            aria-invalid={Boolean(form.formState.errors.policy_version)}
            aria-required="true"
            aria-describedby={
              form.formState.errors.policy_version
                ? "retention-version-error"
                : "retention-version-helper"
            }
            disabled={pending}
            {...form.register("policy_version")}
          />
        </FormField>

        <FormField
          id="retention-duration"
          label="Retention period in days"
          error={form.formState.errors.retention_duration_days?.message}
          helper="Leave empty to set it later. A policy needs a duration before it can be approved."
        >
          <Input
            id="retention-duration"
            type="number"
            inputMode="numeric"
            min={1}
            step={1}
            placeholder="e.g. 365"
            aria-invalid={Boolean(
              form.formState.errors.retention_duration_days
            )}
            aria-describedby={
              form.formState.errors.retention_duration_days
                ? "retention-duration-error"
                : "retention-duration-helper"
            }
            disabled={pending}
            {...form.register("retention_duration_days")}
          />
        </FormField>

        <div className="flex items-start gap-2.5">
          <Checkbox
            id="retention-legal-hold"
            disabled={pending}
            {...form.register("legal_hold_supported")}
          />
          <label
            htmlFor="retention-legal-hold"
            className="text-sm leading-5 text-foreground"
          >
            This policy supports legal hold
          </label>
        </div>

        {formError && <FormErrorBox>{formError}</FormErrorBox>}

        <DialogFooter>
          <Button
            type="button"
            variant="secondary"
            onClick={onDone}
            disabled={pending}
          >
            Cancel
          </Button>
          <Button type="submit" loading={pending}>
            {isEdit ? "Save changes" : "Create policy"}
          </Button>
        </DialogFooter>
      </form>
    </>
  );
}
