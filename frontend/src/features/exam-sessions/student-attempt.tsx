"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  ArrowLeft,
  Calculator,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock3,
  Flag,
  LayoutList,
  Loader2,
  PenLine,
  SquareStack,
  WifiOff,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { StatusBadge } from "@/components/ui/status-badge";
import { Textarea } from "@/components/ui/textarea";
import {
  ExamCalculatorPanel,
  ExamCountdownTimer,
  ExamScratchpadPanel,
} from "./exam-tools";
import { LiveProctoringDock } from "./live-proctoring-dock";
import { useOptionalStudentExamMonitoring } from "./student-monitoring-context";
import { LoadingState } from "@/components/feedback/loading-state";
import { ConfirmDialog } from "@/components/feedback/confirm-dialog";
import { ErrorState } from "@/components/feedback/error-state";
import { AlertMessage } from "@/components/feedback/alert-message";
import { ApiError } from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime } from "@/lib/format";
import {
  useCreateStudentExamAttempt,
  useSaveStudentExamAnswer,
  useStudentExamAnswers,
  useStudentExamAttempt,
  useStudentExamAttemptQuestions,
  useStudentExamContext,
  useStudentSubmissionReceipt,
  useSubmitStudentExamAttempt,
} from "./queries";
import type { StudentExamQuestion } from "@/types";

interface AnswerState {
  selected: string[];
  text: string;
}

interface SaveControl {
  inFlight: boolean;
  queued: boolean;
  promise: Promise<void> | null;
  version: number;
  savedVersion: number;
  lastErrorStatus: number | null;
  lastErrorCode: string | null;
}

const EMPTY_ANSWER: AnswerState = { selected: [], text: "" };

function questionTypeLabel(type: StudentExamQuestion["question_type"]): string {
  switch (type) {
    case "multiple_choice":
      return "Single choice";
    case "multiple_select":
      return "Multiple select";
    case "true_false":
      return "True / False";
    case "short_answer":
      return "Short answer";
    case "long_answer":
      return "Long answer";
    default:
      return type;
  }
}

function isTerminalSaveError(control: SaveControl) {
  if (control.lastErrorStatus !== 409) return false;
  return (
    control.lastErrorCode === "attempt_expired" ||
    control.lastErrorCode === "attempt_not_active" ||
    control.lastErrorCode === "session_terminal"
  );
}

export function StudentExamAttempt({ sessionId }: { sessionId: string }) {
  const proctoringCtx = useOptionalStudentExamMonitoring();
  const contextQuery = useStudentExamContext(sessionId);
  const attemptQuery = useStudentExamAttempt(sessionId);
  const attempt = attemptQuery.data;
  const hasAttempt = Boolean(attempt);
  const questionsQuery = useStudentExamAttemptQuestions(sessionId, hasAttempt);
  const answersQuery = useStudentExamAnswers(sessionId, hasAttempt);
  const createAttempt = useCreateStudentExamAttempt(sessionId);
  const saveAnswer = useSaveStudentExamAnswer(sessionId);
  const submitAttempt = useSubmitStudentExamAttempt(sessionId);
  const attemptFinalized = Boolean(attempt && attempt.status !== "in_progress");
  const receiptQuery = useStudentSubmissionReceipt(
    sessionId,
    attemptFinalized
  );

  const [confirmOpen, setConfirmOpen] = useState(false);
  const [answerState, setAnswerState] = useState<
    Record<string, AnswerState>
  >({});
  const [saving, setSaving] = useState<Set<string>>(new Set());
  const [saved, setSaved] = useState<Set<string>>(new Set());
  const [saveErrors, setSaveErrors] = useState<Record<string, string>>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [terminalNotice, setTerminalNotice] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [flagged, setFlagged] = useState<Set<string>>(new Set());
  const [showCalculator, setShowCalculator] = useState(false);
  const [showScratchpad, setShowScratchpad] = useState(false);
  const [viewMode, setViewMode] = useState<"all" | "single">("all");
  const [activeIndex, setActiveIndex] = useState(0);
  const [isOnline, setIsOnline] = useState(() =>
    typeof navigator !== "undefined" ? navigator.onLine : true
  );
  const draftKey = attempt?.id
    ? `kit-exam:draft:${sessionId}:${attempt.id}`
    : `kit-exam:draft:${sessionId}`;

  const mountedRef = useRef(true);
  const answerStateRef = useRef<Record<string, AnswerState>>({});
  const controlsRef = useRef<Record<string, SaveControl>>({});
  const timers = useRef<Record<string, ReturnType<typeof setTimeout>>>({});
  const questionsRef = useRef<StudentExamQuestion[]>([]);

  function getControl(questionId: string): SaveControl {
    const existing = controlsRef.current[questionId];
    if (existing) return existing;
    const created: SaveControl = {
      inFlight: false,
      queued: false,
      promise: null,
      version: 0,
      savedVersion: 0,
      lastErrorStatus: null,
      lastErrorCode: null,
    };
    controlsRef.current[questionId] = created;
    return created;
  }

  function buildPayload(question: StudentExamQuestion, state: AnswerState) {
    if (
      question.question_type === "multiple_choice" ||
      question.question_type === "multiple_select" ||
      question.question_type === "true_false"
    ) {
      return { selected_option_ids: state.selected, text_answer: null };
    }
    return { selected_option_ids: null, text_answer: state.text };
  }

  function setAnswer(
    questionId: string,
    updater: (existing: AnswerState) => AnswerState
  ) {
    const existing = answerStateRef.current[questionId] ?? EMPTY_ANSWER;
    const next = updater(existing);
    answerStateRef.current = {
      ...answerStateRef.current,
      [questionId]: next,
    };
    setAnswerState(answerStateRef.current);
    try {
      window.localStorage.setItem(draftKey, JSON.stringify(answerStateRef.current));
    } catch {
      // Ignore storage quota errors.
    }
    const control = getControl(questionId);
    control.version += 1;
    setSaved((current) => {
      if (!current.has(questionId)) return current;
      const copy = new Set(current);
      copy.delete(questionId);
      return copy;
    });
  }

  // Restore any local draft answers not yet persisted on the server.
  useEffect(() => {
    if (!attempt || attempt.status !== "in_progress") return;
    try {
      const raw = window.localStorage.getItem(draftKey);
      if (!raw) return;
      const parsed = JSON.parse(raw) as Record<string, AnswerState>;
      if (!parsed || typeof parsed !== "object") return;
      const merged = { ...answerStateRef.current };
      let changed = false;
      for (const [qId, draftVal] of Object.entries(parsed)) {
        if (!merged[qId] && draftVal && (draftVal.selected?.length || draftVal.text)) {
          merged[qId] = draftVal;
          const control = getControl(qId);
          control.version += 1;
          changed = true;
        }
      }
      if (changed) {
        answerStateRef.current = merged;
        setAnswerState(merged);
      }
    } catch {
      // Ignore malformed draft.
    }
  }, [attempt, draftKey]);

  // Clear local draft once the attempt is finalized.
  useEffect(() => {
    if (!attemptFinalized) return;
    try {
      window.localStorage.removeItem(draftKey);
    } catch {
      // Ignore.
    }
  }, [attemptFinalized, draftKey]);

  // Load saved answers from the server without overwriting local edits that
  // have not been saved yet.
  useEffect(() => {
    if (!answersQuery.data) return;
    const next = { ...answerStateRef.current };
    const loaded: string[] = [];
    for (const answer of answersQuery.data) {
      const control = controlsRef.current[answer.question_id];
      if (control && control.version !== control.savedVersion) continue;
      next[answer.question_id] = {
        selected: answer.selected_option_ids ?? [],
        text: answer.text_answer ?? "",
      };
      loaded.push(answer.question_id);
    }
    answerStateRef.current = next;
    setAnswerState(next);
    if (loaded.length > 0) {
      setSaved((current) => {
        const copy = new Set(current);
        for (const id of loaded) copy.add(id);
        return copy;
      });
    }
  }, [answersQuery.data]);

  function saveNow(question: StudentExamQuestion): Promise<void> {
    const questionId = question.id;
    const control = getControl(questionId);
    if (control.inFlight) {
      control.queued = true;
      return control.promise ?? Promise.resolve();
    }

    control.inFlight = true;
    control.queued = false;
    if (mountedRef.current) {
      setSaving((current) => new Set(current).add(questionId));
      setSaveErrors((current) => {
        if (!(questionId in current)) return current;
        const next = { ...current };
        delete next[questionId];
        return next;
      });
    }

    const promise = (async () => {
      try {
        while (true) {
          const state = answerStateRef.current[questionId] ?? EMPTY_ANSWER;
          const version = control.version;
          control.queued = false;
          try {
            await saveAnswer.mutateAsync({
              questionId,
              payload: buildPayload(question, state),
            });
            if (control.version === version) {
              control.savedVersion = version;
              control.lastErrorStatus = null;
              control.lastErrorCode = null;
              if (mountedRef.current) {
                setSaved((current) => new Set(current).add(questionId));
                setSaveErrors((current) => {
                  if (!(questionId in current)) return current;
                  const next = { ...current };
                  delete next[questionId];
                  return next;
                });
              }
            }
          } catch (error) {
            const status =
              error instanceof ApiError ? error.status : null;
            const code = error instanceof ApiError ? error.code ?? null : null;
            const message = getApiErrorMessage(error);
            if (control.version === version) {
              control.lastErrorStatus = status;
              control.lastErrorCode = code;
              if (mountedRef.current) {
                if (isTerminalSaveError(control)) {
                  setTerminalNotice(
                    code === "attempt_expired"
                      ? "Time is up. This attempt has expired. Answers can no longer be changed."
                      : "This attempt is no longer active. Answers can no longer be changed."
                  );
                }
                setSaveErrors((current) => ({
                  ...current,
                  [questionId]: message,
                }));
              }
            }
            if (control.version === version) break;
            continue;
          }
          if (control.version === version && !control.queued) break;
        }
      } finally {
        control.inFlight = false;
        if (mountedRef.current) {
          setSaving((current) => {
            if (!current.has(questionId)) return current;
            const next = new Set(current);
            next.delete(questionId);
            return next;
          });
        }
        if (control.queued) {
          control.queued = false;
          void saveNow(question);
        }
      }
    })();
    control.promise = promise;
    return promise;
  }

  // Monitor network connectivity and auto-retry unsaved answers on reconnect.
  useEffect(() => {
    const handleOnline = () => {
      setIsOnline(true);
      for (const question of questionsRef.current) {
        const control = controlsRef.current[question.id];
        if (
          control &&
          (control.version !== control.savedVersion ||
            control.lastErrorStatus !== null) &&
          !control.inFlight
        ) {
          void saveNow(question);
        }
      }
    };
    const handleOffline = () => setIsOnline(false);
    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);
    return () => {
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function scheduleTextSave(
    question: StudentExamQuestion,
    delay: number
  ) {
    const existing = timers.current[question.id];
    if (existing) clearTimeout(existing);
    timers.current[question.id] = setTimeout(() => {
      delete timers.current[question.id];
      void saveNow(question);
    }, delay);
  }

  function updateSelected(
    question: StudentExamQuestion,
    optionId: string,
    checked: boolean
  ) {
    setAnswer(question.id, (existing) => {
      let selected: string[];
      if (question.question_type === "multiple_select") {
        if (checked) {
          selected = existing.selected.includes(optionId)
            ? existing.selected
            : [...existing.selected, optionId];
        } else {
          selected = existing.selected.filter((id) => id !== optionId);
        }
      } else {
        selected = [optionId];
      }
      return { ...existing, selected };
    });
    void saveNow(question);
  }

  function updateText(question: StudentExamQuestion, value: string) {
    setAnswer(question.id, (existing) => ({
      ...existing,
      text: value,
    }));
    scheduleTextSave(question, 800);
  }

  async function flushPendingSaves(questions: StudentExamQuestion[]) {
    for (const question of questions) {
      const timer = timers.current[question.id];
      if (timer) {
        clearTimeout(timer);
        delete timers.current[question.id];
      }
    }
    let allSaved = true;
    for (const question of questions) {
      const control = getControl(question.id);
      if (control.inFlight && control.promise) {
        await control.promise;
      }
      if (control.version !== control.savedVersion) {
        await saveNow(question);
      }
      if (
        control.version !== control.savedVersion &&
        !isTerminalSaveError(control)
      ) {
        allSaved = false;
      }
    }
    return allSaved;
  }

  const handleStart = async () => {
    try {
      await createAttempt.mutateAsync();
    } catch {
      // Errors surface via mutation state.
    }
  };

  const autoStartedRef = useRef(false);
  useEffect(() => {
    if (autoStartedRef.current) return;
    if (typeof window === "undefined") return;
    let autoStart = false;
    try {
      const key = `kit-exam:autostart:${sessionId}`;
      autoStart = window.sessionStorage.getItem(key) === "1";
      if (autoStart) {
        window.sessionStorage.removeItem(key);
      }
    } catch {
      autoStart = false;
    }
    if (!autoStart) return;
    if (
      !attempt &&
      !attemptQuery.isLoading &&
      !createAttempt.isPending &&
      contextQuery.data?.actions.can_start_attempt
    ) {
      autoStartedRef.current = true;
      void createAttempt.mutateAsync().catch(() => {});
    }
  }, [
    attempt,
    attemptQuery.isLoading,
    contextQuery.data?.actions.can_start_attempt,
    createAttempt,
    sessionId,
  ]);

  const handleSubmit = async () => {
    setSubmitError(null);
    setSubmitting(true);
    try {
      const allSaved = await flushPendingSaves(questionsRef.current);
      if (!allSaved) {
        setSubmitError(
          "Some answers could not be saved. Check the messages and try again."
        );
        return;
      }
      await submitAttempt.mutateAsync();
      proctoringCtx?.stopCamera(true);
      proctoringCtx?.stopScreenRecording();
      setConfirmOpen(false);
    } catch (error) {
      setSubmitError(getApiErrorMessage(error));
      if (
        error instanceof ApiError &&
        error.code === "attempt_expired"
      ) {
        setTerminalNotice(
          "Time is up. This attempt has expired. Answers can no longer be changed."
        );
      }
    } finally {
      setSubmitting(false);
    }
  };

  // Flush pending text saves when the component unmounts, where safe.
  useEffect(() => {
    mountedRef.current = true;
    const timerMap = timers.current;
    const controlMap = controlsRef.current;
    const questionListRef = questionsRef;
    return () => {
      mountedRef.current = false;
      for (const [questionId, timer] of Object.entries(timerMap)) {
        clearTimeout(timer);
        delete timerMap[questionId];
      }
      for (const question of questionListRef.current) {
        const control = controlMap[question.id];
        if (
          control &&
          control.version !== control.savedVersion &&
          !control.inFlight
        ) {
          void saveNow(question);
        }
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const questionsData = questionsQuery.data;
  useEffect(() => {
    questionsRef.current = questionsData ?? [];
  }, [questionsData]);

  if (contextQuery.isLoading) {
    return <LoadingState label="Loading exam…" />;
  }
  if (contextQuery.isError) {
    return (
      <ErrorState
        message={getApiErrorMessage(contextQuery.error)}
        onRetry={() => void contextQuery.refetch()}
      />
    );
  }
  const context = contextQuery.data;
  if (!context) {
    return (
      <ErrorState
        message="Exam session context is not available."
        onRetry={() => void contextQuery.refetch()}
      />
    );
  }

  const attemptNotFound =
    attemptQuery.isError &&
    attemptQuery.error instanceof ApiError &&
    attemptQuery.error.status === 404;
  if (attemptQuery.isLoading && !attempt) {
    return <LoadingState label="Loading your attempt…" />;
  }
  if (attemptQuery.isError && !attemptNotFound) {
    return (
      <ErrorState
        message={getApiErrorMessage(attemptQuery.error)}
        onRetry={() => void attemptQuery.refetch()}
      />
    );
  }

  const questions = questionsData ?? [];
  const isFinalized = attemptFinalized;
  const isReadOnly = isFinalized || terminalNotice !== null;

  const getAnswer = (questionId: string): AnswerState =>
    answerState[questionId] ?? EMPTY_ANSWER;

  const answeredCount = questions.filter((question) => {
    const state = getAnswer(question.id);
    if (
      question.question_type === "multiple_choice" ||
      question.question_type === "multiple_select" ||
      question.question_type === "true_false"
    ) {
      return state.selected.length > 0;
    }
    return state.text.trim().length > 0;
  }).length;

  const headerCard = (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="text-section-title text-foreground">
            {context.exam.title}
          </h1>
          <div className="flex flex-wrap items-center gap-2">
            {attempt &&
              attempt.status === "in_progress" &&
              proctoringCtx?.capturing && (
                <StatusBadge tone="success">Proctoring active</StatusBadge>
              )}
            {attempt && attempt.status === "in_progress" && (
              <ExamCountdownTimer deadline={attempt.deadline} />
            )}
          </div>
        </div>
      </CardHeader>
      <CardContent className="space-y-2">
        <p className="text-sm text-secondary">
          {context.exam.instructions || "No extra instructions were provided."}
        </p>
        <p className="text-sm text-secondary">
          Duration: {context.exam.duration_minutes} minutes
        </p>
        {attempt && attempt.status === "in_progress" && (
          <p className="text-sm text-secondary">
            Deadline: {formatDateTime(attempt.deadline)}. The server enforces
            this deadline.
          </p>
        )}
      </CardContent>
    </Card>
  );

  // No attempt yet: show the pre-start state. Start is allowed only when the
  // backend context permits it.
  if (!attempt) {
    const canStart = context.actions.can_start_attempt;
    const readinessMessage = (() => {
      if (context.session.status !== "running") {
        return "This exam session is not running yet.";
      }
      if (context.participation.join_status === "submitted") {
        return "You have already submitted this session.";
      }
      if (context.participation.join_status !== "joined") {
        return "Join the exam session from the session page before you start the exam.";
      }
      if (!context.monitoring_notice.acknowledged) {
        return "Acknowledge the monitoring notice before you start the exam.";
      }
      if (context.monitoring.blocking_reasons.includes("monitoring_ended")) {
        return "Monitoring has ended for this session.";
      }
      return "Start camera monitoring from the session page before you start the exam.";
    })();

    return (
      <div className="space-y-6">
        {headerCard}
        <Card>
          <CardHeader>
            <CardTitle>Exam attempt</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {canStart ? (
              <>
                <p className="text-sm text-secondary">
                  You are ready to start. Questions load after the attempt
                  starts.
                </p>
                <Button
                  onClick={() => void handleStart()}
                  disabled={createAttempt.isPending}
                >
                  {createAttempt.isPending ? "Starting…" : "Start exam"}
                </Button>
              </>
            ) : (
              <>
                <p className="text-sm text-secondary" role="status">
                  {readinessMessage}
                </p>
                <Button asChild variant="secondary">
                  <Link href={`/student/exams/${sessionId}`}>
                    Go to exam session
                  </Link>
                </Button>
              </>
            )}
          </CardContent>
        </Card>
        {createAttempt.isError && (
          <p className="text-sm text-danger" role="alert">
            {getApiErrorMessage(createAttempt.error)}
          </p>
        )}
      </div>
    );
  }

  if (questionsQuery.isLoading) {
    return (
      <div className="space-y-6">
        {headerCard}
        <LoadingState label="Loading questions…" />
      </div>
    );
  }
  if (questionsQuery.isError) {
    return (
      <div className="space-y-6">
        {headerCard}
        <ErrorState
          message={getApiErrorMessage(questionsQuery.error)}
          onRetry={() => void questionsQuery.refetch()}
        />
      </div>
    );
  }

  return (
    <div
      className={
        proctoringCtx && !isFinalized
          ? "grid gap-6 xl:grid-cols-[minmax(0,1fr)_320px] xl:items-start"
          : "space-y-6"
      }
    >
      <div className="min-w-0 space-y-6">
        {headerCard}
      {!isOnline && (
        <AlertMessage tone="warning" role="alert">
          <span className="inline-flex items-center gap-2 font-medium">
            <WifiOff className="h-4 w-4 shrink-0" aria-hidden="true" />
            You are offline. Your answers are saved locally on this device and
            will sync automatically when you reconnect.
          </span>
        </AlertMessage>
      )}
      {terminalNotice && !isFinalized && (
        <AlertMessage tone="danger" role="alert">
          {terminalNotice}
        </AlertMessage>
      )}

      <Card className="sticky top-3 z-20 border-border/90 bg-surface/95 backdrop-blur supports-[backdrop-filter]:bg-surface/85 shadow-card">
        <CardHeader className="pb-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2.5">
              <CardTitle>Exam progress</CardTitle>
              {questions.length > 0 && (
                <StatusBadge
                  tone={
                    answeredCount === questions.length ? "success" : "neutral"
                  }
                  dot={false}
                >
                  {answeredCount}/{questions.length} answered
                </StatusBadge>
              )}
              {flagged.size > 0 && (
                <StatusBadge tone="warning" dot={false}>
                  {flagged.size} flagged
                </StatusBadge>
              )}
            </div>
            {!isFinalized && !isReadOnly && (
              <Button
                onClick={() => setConfirmOpen(true)}
                disabled={submitAttempt.isPending || submitting}
                size="sm"
              >
                {submitAttempt.isPending || submitting
                  ? "Submitting…"
                  : "Submit exam"}
              </Button>
            )}
          </div>
        </CardHeader>
        <CardContent className="space-y-3.5">
          <div className="space-y-1.5">
            <p className="text-xs text-secondary">
              Answered {answeredCount} of {questions.length} questions.
            </p>
            {questions.length > 0 && (
              <div
                aria-hidden="true"
                className="h-2 w-full overflow-hidden rounded-full bg-border/70"
              >
                <div
                  className="h-full rounded-full bg-primary transition-all duration-fast"
                  style={{
                    width: `${Math.round((answeredCount / questions.length) * 100)}%`,
                  }}
                />
              </div>
            )}
          </div>

          {questions.length > 1 && (
            <div className="flex flex-wrap gap-1.5" aria-label="Question navigator">
              {questions.map((q, idx) => {
                const st = getAnswer(q.id);
                const hasAns =
                  st.selected.length > 0 || st.text.trim().length > 0;
                const isFlagged = flagged.has(q.id);
                const isCurrent = viewMode === "single" && activeIndex === idx;
                return (
                  <a
                    key={q.id}
                    href={`#question-${q.id}`}
                    onClick={(event) => {
                      if (viewMode === "single") {
                        event.preventDefault();
                        setActiveIndex(idx);
                      }
                    }}
                    className={`inline-flex h-7 min-w-[2rem] items-center justify-center gap-1 rounded-md border px-2 text-xs font-medium transition-colors ${
                      isCurrent
                        ? "border-primary bg-primary text-white"
                        : isFlagged
                          ? "border-warning/50 bg-warning/10 text-warning"
                          : hasAns
                            ? "border-primary/30 bg-primary-soft text-primary"
                            : "border-border bg-background text-secondary hover:border-border-strong hover:text-foreground"
                    }`}
                  >
                    Q{idx + 1}
                    {isFlagged && (
                      <Flag className="h-2.5 w-2.5 fill-current" aria-hidden="true" />
                    )}
                  </a>
                );
              })}
            </div>
          )}

          {!isReadOnly && (
            <div className="flex flex-wrap items-center gap-2 border-t border-border/70 pt-3">
              <Button
                type="button"
                variant={showCalculator ? "primary" : "secondary"}
                size="sm"
                onClick={() => setShowCalculator((prev) => !prev)}
              >
                <Calculator className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                Calculator
              </Button>
              <Button
                type="button"
                variant={showScratchpad ? "primary" : "secondary"}
                size="sm"
                onClick={() => setShowScratchpad((prev) => !prev)}
              >
                <PenLine className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                Scratchpad
              </Button>
              {questions.length > 1 && (
                <div className="ml-auto flex items-center gap-1 rounded-lg border border-border bg-background p-0.5">
                  <button
                    type="button"
                    onClick={() => setViewMode("all")}
                    aria-pressed={viewMode === "all"}
                    className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                      viewMode === "all"
                        ? "bg-surface text-foreground shadow-subtle"
                        : "text-secondary hover:text-foreground"
                    }`}
                  >
                    <LayoutList className="h-3.5 w-3.5" aria-hidden="true" />
                    All
                  </button>
                  <button
                    type="button"
                    onClick={() => setViewMode("single")}
                    aria-pressed={viewMode === "single"}
                    className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                      viewMode === "single"
                        ? "bg-surface text-foreground shadow-subtle"
                        : "text-secondary hover:text-foreground"
                    }`}
                  >
                    <SquareStack className="h-3.5 w-3.5" aria-hidden="true" />
                    One by one
                  </button>
                </div>
              )}
            </div>
          )}

          {showCalculator && !isReadOnly && (
            <ExamCalculatorPanel onClose={() => setShowCalculator(false)} />
          )}
          {showScratchpad && !isReadOnly && (
            <ExamScratchpadPanel
              storageKey={`kit-exam:scratchpad:${sessionId}`}
              onClose={() => setShowScratchpad(false)}
            />
          )}

          {isFinalized ? (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="text-sm text-secondary" role="status">
                This attempt is finalized ({attempt.status}).
              </p>
              <Button asChild variant="secondary" size="sm">
                <Link href={`/student/exams/${sessionId}`}>
                  <ArrowLeft className="mr-1.5 h-4 w-4" aria-hidden="true" />
                  Back to exam session
                </Link>
              </Button>
            </div>
          ) : isReadOnly ? (
            <p className="text-sm text-secondary" role="status">
              This attempt is closed and read-only.
            </p>
          ) : null}
          {submitError && (
            <p className="text-sm text-danger" role="alert">
              {submitError}
            </p>
          )}
          {!isFinalized && submitAttempt.isError && (
            <p className="text-sm text-danger" role="alert">
              {getApiErrorMessage(submitAttempt.error)}
            </p>
          )}
          {isFinalized && receiptQuery.data && (
            <div
              className="space-y-1 rounded-lg border border-success/30 bg-success/5 p-3.5 text-sm text-secondary"
              role="status"
            >
              <p className="font-medium text-foreground">
                Status: {receiptQuery.data.status}
              </p>
              <p className="flex items-center gap-1.5">
                <Clock3 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                Submitted at:{" "}
                {receiptQuery.data.submitted_at
                  ? formatDateTime(receiptQuery.data.submitted_at)
                  : "Not recorded"}
              </p>
              <p>
                Answered {receiptQuery.data.answered_count} of{" "}
                {receiptQuery.data.total_questions}
              </p>
            </div>
          )}
          {isFinalized && receiptQuery.isLoading && (
            <p className="text-sm text-secondary">Loading receipt…</p>
          )}
        </CardContent>
      </Card>

      <ul className="space-y-4">
        {questions.map((question, index) => {
          if (viewMode === "single" && index !== activeIndex) {
            return null;
          }
          const state = getAnswer(question.id);
          const isSaving = saving.has(question.id);
          const isSaved = saved.has(question.id);
          const errorMessage = saveErrors[question.id];
          return (
            <li key={question.id} id={`question-${question.id}`}>
              <Card>
                <CardHeader>
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <CardTitle>
                      Q{index + 1}. {question.prompt}
                    </CardTitle>
                    <div className="flex items-center gap-2">
                      {!isReadOnly && (
                        <button
                          type="button"
                          onClick={() =>
                            setFlagged((prev) => {
                              const next = new Set(prev);
                              if (next.has(question.id)) {
                                next.delete(question.id);
                              } else {
                                next.add(question.id);
                              }
                              return next;
                            })
                          }
                          aria-pressed={flagged.has(question.id)}
                          aria-label={`Flag question ${index + 1} for review`}
                          className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-medium transition-colors ${
                            flagged.has(question.id)
                              ? "border-warning/40 bg-warning/10 text-warning"
                              : "border-border bg-background text-secondary hover:text-foreground"
                          }`}
                        >
                          <Flag
                            className={`h-3 w-3 ${flagged.has(question.id) ? "fill-current" : ""}`}
                            aria-hidden="true"
                          />
                          {flagged.has(question.id) ? "Flagged" : "Flag"}
                        </button>
                      )}
                      <StatusBadge tone="neutral" dot={false}>
                        {question.marks} {question.marks === 1 ? "mark" : "marks"}
                      </StatusBadge>
                    </div>
                  </div>
                  <p className="text-xs text-secondary">
                    {questionTypeLabel(question.question_type)} ·{" "}
                    {question.marks} marks
                  </p>
                </CardHeader>
                <CardContent className="space-y-3">
                  {(question.question_type === "multiple_choice" ||
                    question.question_type === "multiple_select" ||
                    question.question_type === "true_false") && (
                    <ul className="space-y-2">
                      {question.options.map((option) => {
                        const checked = state.selected.includes(option.id);
                        return (
                          <li key={option.id}>
                            <label
                              className={`flex cursor-pointer items-center gap-3 rounded-lg border px-4 py-3 transition-colors ${
                                checked
                                  ? "border-primary bg-primary-soft/35 text-foreground"
                                  : "border-border bg-surface hover:border-border-strong hover:bg-background/60"
                              } ${isReadOnly ? "cursor-default opacity-80" : ""}`}
                            >
                              <input
                                type={
                                  question.question_type === "multiple_select"
                                    ? "checkbox"
                                    : "radio"
                                }
                                name={`q-${question.id}`}
                                checked={checked}
                                onChange={(event) =>
                                  updateSelected(
                                    question,
                                    option.id,
                                    event.target.checked
                                  )
                                }
                                disabled={isReadOnly}
                                className="h-4 w-4 accent-primary"
                              />
                              <span className="text-sm font-medium">
                                {option.position}. {option.option_text}
                              </span>
                            </label>
                          </li>
                        );
                      })}
                    </ul>
                  )}

                  {(question.question_type === "short_answer" ||
                    question.question_type === "long_answer") && (
                    <Textarea
                      aria-label={`Answer for question ${index + 1}`}
                      placeholder="Type your answer here…"
                      value={state.text}
                      onChange={(event) =>
                        updateText(question, event.target.value)
                      }
                      onBlur={() => {
                        const timer = timers.current[question.id];
                        if (timer) {
                          clearTimeout(timer);
                          delete timers.current[question.id];
                        }
                        const control = getControl(question.id);
                        if (control.version !== control.savedVersion) {
                          void saveNow(question);
                        }
                      }}
                      rows={
                        question.question_type === "long_answer" ? 6 : 3
                      }
                      disabled={isReadOnly}
                    />
                  )}

                  {question.question_type === "long_answer" && (
                    <p className="text-xs text-secondary">
                      Write your response above. Your answer saves automatically.
                    </p>
                  )}

                  <div
                    className="flex flex-wrap items-center gap-2 text-xs text-secondary"
                    aria-live="polite"
                  >
                    <span
                      className={`inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 font-medium ${
                        isSaving
                          ? "bg-primary-soft text-primary"
                          : errorMessage
                            ? "bg-danger/10 text-danger"
                            : isSaved
                              ? "bg-success/10 text-success-strong"
                              : "bg-accent text-secondary"
                      }`}
                    >
                      {isSaving ? (
                        <Loader2
                          className="h-3 w-3 animate-spin"
                          aria-hidden="true"
                        />
                      ) : errorMessage ? (
                        <AlertCircle className="h-3 w-3" aria-hidden="true" />
                      ) : isSaved ? (
                        <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                      ) : null}
                      {isSaving
                        ? "Saving…"
                        : errorMessage
                          ? `Save failed: ${errorMessage}`
                          : isSaved
                            ? "Saved"
                            : "Not saved yet"}
                    </span>
                    {errorMessage && !isReadOnly && (
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        onClick={() => void saveNow(question)}
                        aria-label={`Retry saving answer ${index + 1}`}
                      >
                        Retry save
                      </Button>
                    )}
                  </div>
                </CardContent>
              </Card>
            </li>
          );
        })}
      </ul>

      {viewMode === "single" && questions.length > 1 && (
        <div className="flex items-center justify-between gap-3 rounded-xl border border-border bg-surface px-4 py-3 shadow-subtle">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={activeIndex === 0}
            onClick={() => setActiveIndex((prev) => Math.max(0, prev - 1))}
          >
            <ChevronLeft className="mr-1 h-4 w-4" aria-hidden="true" />
            Previous
          </Button>
          <span className="text-xs font-medium text-secondary">
            Question {activeIndex + 1} of {questions.length}
          </span>
          {activeIndex < questions.length - 1 ? (
            <Button
              type="button"
              size="sm"
              onClick={() =>
                setActiveIndex((prev) => Math.min(questions.length - 1, prev + 1))
              }
            >
              Next
              <ChevronRight className="ml-1 h-4 w-4" aria-hidden="true" />
            </Button>
          ) : !isFinalized && !isReadOnly ? (
            <Button
              type="button"
              size="sm"
              onClick={() => setConfirmOpen(true)}
              disabled={submitAttempt.isPending || submitting}
            >
              Submit exam
            </Button>
          ) : (
            <span />
          )}
        </div>
      )}

      <ConfirmDialog
        open={confirmOpen}
        onOpenChange={setConfirmOpen}
        title="Submit exam"
        description="Submit your exam now? You cannot change answers after submission."
        confirmLabel="Submit"
        loading={submitAttempt.isPending || submitting}
        onConfirm={() => void handleSubmit()}
      />
      </div>

      {proctoringCtx && !isFinalized && <LiveProctoringDock />}
    </div>
  );
}
