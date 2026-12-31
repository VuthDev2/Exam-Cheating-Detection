"use client";

import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { LoadingState } from "@/components/feedback/loading-state";
import { AlertMessage } from "@/components/feedback/alert-message";
import { getApiErrorMessage } from "@/lib/api/errors";
import {
  useAddQuestionBankItemsToExam,
  useQuestionBank,
} from "@/features/question-bank/queries";

const TYPE_LABELS: Record<string, string> = {
  multiple_choice: "Multiple choice",
  multiple_select: "Multiple select",
  true_false: "True / False",
  short_answer: "Short answer",
  long_answer: "Long answer",
};

export function QuestionBankPicker({
  examId,
  onClose,
}: {
  examId: string;
  onClose: () => void;
}) {
  const bankQuery = useQuestionBank();
  const addItems = useAddQuestionBankItemsToExam(examId);
  const [selected, setSelected] = useState<string[]>([]);

  const items = bankQuery.data ?? [];

  const toggle = (itemId: string) => {
    setSelected((current) =>
      current.includes(itemId)
        ? current.filter((id) => id !== itemId)
        : [...current, itemId]
    );
  };

  const submit = async () => {
    if (selected.length === 0) return;
    try {
      const result = await addItems.mutateAsync(selected);
      toast.success(
        `${result.imported} question${result.imported === 1 ? "" : "s"} added from the bank.`
      );
      onClose();
    } catch (error) {
      toast.error(getApiErrorMessage(error));
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !addItems.isPending) onClose();
      }}
    >
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>Add from question bank</DialogTitle>
        </DialogHeader>
        <div className="max-h-96 space-y-2 overflow-y-auto">
          {bankQuery.isLoading ? (
            <LoadingState label="Loading question bank…" />
          ) : bankQuery.isError ? (
            <AlertMessage tone="danger">
              {getApiErrorMessage(bankQuery.error)}
            </AlertMessage>
          ) : items.length === 0 ? (
            <AlertMessage tone="info">
              No questions in the bank yet. Add them on the Question bank page.
            </AlertMessage>
          ) : (
            items.map((item) => (
              <label
                key={item.id}
                className="flex items-start gap-3 rounded-lg border border-border bg-background/50 p-3 text-sm"
              >
                <input
                  type="checkbox"
                  checked={selected.includes(item.id)}
                  onChange={() => toggle(item.id)}
                  className="mt-1 h-4 w-4"
                />
                <span className="min-w-0">
                  <span className="block font-medium text-foreground">
                    {item.prompt}
                  </span>
                  <span className="mt-0.5 block text-xs text-secondary">
                    {TYPE_LABELS[item.question_type] ?? item.question_type} ·{" "}
                    {item.marks} mark
                    {item.marks === 1 ? "" : "s"}
                  </span>
                </span>
              </label>
            ))
          )}
        </div>
        <DialogFooter>
          <Button
            variant="secondary"
            onClick={onClose}
            disabled={addItems.isPending}
          >
            Cancel
          </Button>
          <Button
            onClick={() => void submit()}
            disabled={selected.length === 0 || addItems.isPending}
          >
            {addItems.isPending
              ? "Adding…"
              : `Add selected${selected.length > 0 ? ` (${selected.length})` : ""}`}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
