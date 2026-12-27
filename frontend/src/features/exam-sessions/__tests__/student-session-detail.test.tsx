import { afterEach, describe, expect, it, vi } from "vitest";
import { toast } from "sonner";
import userEvent from "@testing-library/user-event";
import { screen, waitFor } from "@testing-library/react";
import { StudentSessionDetail } from "@/features/exam-sessions/student-session-detail";
import { jsonResponse, renderWithQuery } from "@/test/query";
import { makeContext, makeSession } from "@/test/student-fixtures";

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

function setupFetch(startStatus = 503) {
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    if (url.endsWith("/exam-sessions/session-1") && method === "GET") {
      return jsonResponse({
        id: "session-1",
        exam_id: "exam-1",
        scheduled_start: "2026-12-20T09:00:00Z",
        scheduled_end: "2026-12-20T10:00:00Z",
        status: "running",
        started_at: "2026-12-20T09:00:00Z",
        ended_at: null,
        created_at: "2026-12-10T10:00:00Z",
        updated_at: "2026-12-10T10:00:00Z",
      });
    }
    if (url.endsWith("/exam-sessions/session-1/participation") && method === "GET") {
      return jsonResponse(
        { error: { code: "not_found", message: "Participant not found." } },
        404
      );
    }
    if (url.includes("/me/monitoring-sessions") && method === "GET") {
      return jsonResponse({ items: [], total: 0, limit: 100, offset: 0 });
    }
    if (url.includes("/monitoring-notice-acknowledgement") && method === "GET") {
      return jsonResponse({ notice_version: "1", acknowledged: false, acknowledged_at: null });
    }
    if (url.includes("/monitoring-notice-acknowledgement") && method === "POST") {
      return jsonResponse({ notice_version: "1", acknowledged: true, acknowledged_at: "2026-12-20T09:00:00Z" });
    }
    if (url.includes("/monitoring-session") && method === "POST") {
      return jsonResponse({ error: { code: "service_unavailable", message: "Monitoring worker is unavailable." } }, startStatus);
    }
    throw new Error(`Unexpected request: ${method} ${url}`);
  });
}

describe("StudentSessionDetail", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    window.sessionStorage.clear();
  });

  it("shows an error when monitoring cannot start", async () => {
    vi.stubGlobal("fetch", setupFetch(503));
    const user = userEvent.setup();
    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);

    expect(await screen.findByText(/Exam session/)).toBeInTheDocument();
    await user.click(
      screen.getByRole("checkbox", { name: /acknowledge/i })
    );
    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: /start monitoring/i })
      ).not.toBeDisabled();
    });
    await user.click(screen.getByRole("button", { name: /start monitoring/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toBeInTheDocument();
    });
  });

  it("shows monitoring notice before monitoring starts", async () => {
    vi.stubGlobal("fetch", setupFetch(503));
    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);
    expect(await screen.findByText(/Monitoring notice/)).toBeInTheDocument();
    expect(screen.getByText(/version 1/i)).toBeInTheDocument();
  });

  it("keeps acknowledgement unchecked initially", async () => {
    vi.stubGlobal("fetch", setupFetch(503));
    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);
    await screen.findByText(/Exam session/);
    const checkbox = screen.getByRole("checkbox", {
      name: /acknowledge/i,
    }) as HTMLInputElement;
    expect(checkbox.checked).toBe(false);
  });

  it("blocks monitoring initiation until acknowledgement", async () => {
    vi.stubGlobal("fetch", setupFetch(503));
    const user = userEvent.setup();
    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);
    await screen.findByText(/Exam session/);
    const button = screen.getByRole("button", { name: /start monitoring/i });
    expect(button).toBeDisabled();
    await user.click(
      screen.getByRole("checkbox", { name: /acknowledge/i })
    );
    await waitFor(() => {
      expect(button).not.toBeDisabled();
    });
  });

  it("shows the exam not published message for a draft session URL", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (
          url.includes("/exam-sessions/session-1") ||
          url.includes("participation")
        ) {
          return jsonResponse(
            {
              error: {
                code: "exam_not_published",
                message: "Exam is not published.",
              },
            },
            409
          );
        }
        if (url.includes("monitoring-notice-acknowledgement")) {
          return jsonResponse({
            notice_version: "1",
            acknowledged: false,
            acknowledged_at: null,
          });
        }
        if (url.includes("monitoring-sessions")) {
          return jsonResponse({ items: [], total: 0, limit: 100, offset: 0 });
        }
        throw new Error(`Unexpected request: ${url}`);
      })
    );

    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);

    expect(
      await screen.findByText("This exam is not open yet.")
    ).toBeInTheDocument();
  });

  it("shows exam title, instructions, and backend scheduling state", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method ?? "GET";
        if (url.endsWith("/exam-sessions/session-1") && method === "GET") {
          return jsonResponse(
            makeSession({
              status: "scheduled",
              started_at: null,
              scheduled_start: "2026-12-28T09:00:00Z",
              scheduled_end: "2026-12-28T10:30:00Z",
            })
          );
        }
        if (
          url.endsWith("/exam-sessions/session-1/student-context") &&
          method === "GET"
        ) {
          return jsonResponse(
            makeContext("session-1", {
              title: "Algorithms Midterm",
              instructions: "Bring a pencil.\nNo notes allowed.",
              durationMinutes: 90,
              sessionStatus: "scheduled",
              joinStatus: "invited",
              canJoin: false,
              canAcknowledgeNotice: true,
              scheduledStart: "2026-12-28T09:00:00Z",
              scheduledEnd: "2026-12-28T10:30:00Z",
              startedAt: null,
            })
          );
        }
        if (url.endsWith("/exam-sessions/session-1/participation")) {
          return jsonResponse({
            id: "participant-1",
            exam_session_id: "session-1",
            student_id: "student-1",
            join_status: "invited",
            joined_at: null,
            submitted_at: null,
            created_at: "2026-12-10T10:00:00Z",
            updated_at: "2026-12-10T10:00:00Z",
          });
        }
        if (url.includes("/me/monitoring-sessions")) {
          return jsonResponse({ items: [], total: 0, limit: 100, offset: 0 });
        }
        if (url.includes("/monitoring-notice-acknowledgement")) {
          return jsonResponse({
            notice_version: "1",
            acknowledged: false,
            acknowledged_at: null,
          });
        }
        throw new Error(`Unexpected request: ${method} ${url}`);
      })
    );

    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);

    expect(
      await screen.findByRole("heading", { name: "Algorithms Midterm" })
    ).toBeInTheDocument();
    expect(screen.getByText(/Bring a pencil\./)).toBeInTheDocument();
    expect(screen.getByText(/Duration:/)).toHaveTextContent(/90 minutes/);
    expect(
      screen.getByText(/This session has not started yet/)
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Join exam session/i })
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: /Session details/i })
    ).toBeInTheDocument();
  });

  it("shows completion information when the session is submitted", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/exam-sessions/session-1")) {
          return jsonResponse(makeSession());
        }
        if (url.endsWith("/exam-sessions/session-1/student-context")) {
          return jsonResponse(
            makeContext("session-1", {
              title: "Data Structures Final",
              joinStatus: "submitted",
              submittedAt: "2026-12-20T09:45:00Z",
              noticeAcknowledged: true,
              canAcknowledgeNotice: false,
              canJoin: false,
              canSubmit: true,
            })
          );
        }
        if (url.endsWith("/exam-sessions/session-1/participation")) {
          return jsonResponse({
            id: "participant-1",
            exam_session_id: "session-1",
            student_id: "student-1",
            join_status: "submitted",
            joined_at: "2026-12-20T09:00:00Z",
            submitted_at: "2026-12-20T09:45:00Z",
            created_at: "2026-12-10T10:00:00Z",
            updated_at: "2026-12-20T09:45:00Z",
          });
        }
        if (url.includes("/me/monitoring-sessions")) {
          return jsonResponse({ items: [], total: 0, limit: 100, offset: 0 });
        }
        if (url.includes("/monitoring-notice-acknowledgement")) {
          return jsonResponse({
            notice_version: "1",
            acknowledged: true,
            acknowledged_at: "2026-12-20T08:55:00Z",
          });
        }
        return jsonResponse({ items: [], total: 0, limit: 100, offset: 0 });
      })
    );

    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);

    expect(await screen.findByText("Session submitted")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Open history" })
    ).toHaveAttribute("href", "/student/history");
    expect(screen.getByRole("button", { name: "Submitted" })).toBeDisabled();
  });

  it("shows separated camera, monitoring, and service status labels", async () => {
    vi.stubGlobal("fetch", setupFetch(503));
    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);

    expect(
      await screen.findByText(/Monitoring notice/)
    ).toBeInTheDocument();
    expect(screen.getByText("Monitoring status")).toBeInTheDocument();
    expect(screen.getByText("Monitoring state")).toBeInTheDocument();
    expect(screen.getByText("Camera permission")).toBeInTheDocument();
    expect(screen.getByText("Monitoring service")).toBeInTheDocument();
    expect(screen.getByText("Camera preview is off")).toBeInTheDocument();
    expect(screen.getByText("Not requested yet")).toBeInTheDocument();
  });
});

describe("StudentSessionDetail server-driven context (UX-2E)", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.clearAllMocks();
    window.sessionStorage.clear();
  });

  function contextFetch(options: {
    sessionStatus?: string;
    contextOverrides?: Parameters<typeof makeContext>[1];
    joinError?: { status: number; code: string; message: string };
    onContext?: () => void;
  } = {}) {
    const { contextOverrides = {}, joinError, onContext } = options;
    const sessionStatus = options.sessionStatus ?? "running";
    const context = makeContext("session-1", {
      sessionStatus,
      ...contextOverrides,
    });
    return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (method === "GET" && url.endsWith("/exam-sessions/session-1/student-context")) {
        onContext?.();
        return jsonResponse(context);
      }
      if (method === "GET" && url.endsWith("/exam-sessions/session-1/participation")) {
        return jsonResponse({
          id: "participant-1",
          exam_session_id: "session-1",
          student_id: "student-1",
          join_status: context.participation.join_status,
          joined_at: context.participation.joined_at,
          submitted_at: context.participation.submitted_at,
          created_at: "2026-12-10T10:00:00Z",
          updated_at: "2026-12-10T10:00:00Z",
        });
      }
      if (method === "GET" && url.endsWith("/exam-sessions/session-1")) {
        return jsonResponse(
          makeSession({
            status: sessionStatus as never,
            started_at: sessionStatus === "scheduled" ? null : "2026-12-20T09:00:00Z",
            ended_at:
              sessionStatus === "finished" || sessionStatus === "cancelled"
                ? "2026-12-20T10:00:00Z"
                : null,
          })
        );
      }
      if (url.includes("/monitoring-notice-acknowledgement")) {
        if (method === "POST") {
          return jsonResponse({
            notice_version: "1",
            acknowledged: true,
            acknowledged_at: "2026-12-20T08:55:00Z",
          });
        }
        return jsonResponse({
          notice_version: "1",
          acknowledged: context.monitoring_notice.acknowledged,
          acknowledged_at: context.monitoring_notice.acknowledged_at,
        });
      }
      if (method === "POST" && url.endsWith("/exam-sessions/session-1/join")) {
        if (joinError) {
          return jsonResponse(
            { error: { code: joinError.code, message: joinError.message } },
            joinError.status
          );
        }
        return jsonResponse({
          id: "participant-1",
          exam_session_id: "session-1",
          student_id: "student-1",
          join_status: "joined",
          joined_at: "2026-12-20T09:01:00Z",
          submitted_at: null,
          created_at: "2026-12-10T10:00:00Z",
          updated_at: "2026-12-20T09:01:00Z",
        });
      }
      if (method === "POST" && url.includes("/monitoring-session")) {
        return jsonResponse({
          monitoring_session: {
            id: "monitoring-1",
            status: "connecting",
            calibration_status: "not_started",
            started_at: "2026-12-20T09:05:00Z",
            ended_at: null,
          },
        });
      }
      if (url.includes("/me/monitoring-sessions")) {
        return jsonResponse({ items: [], total: 0, limit: 20, offset: 0 });
      }
      throw new Error(`Unexpected request: ${method} ${url}`);
    });
  }

  it.each([
    ["not_running", "scheduled", {}, "Waiting for the session to start"],
    ["awaiting_notice", "running", {}, "Notice acknowledgement required"],
    ["awaiting_join", "running", {}, "Waiting for you to join"],
    ["ready", "running", {}, "Ready to start monitoring"],
    ["starting", "running", {}, "Monitoring starting"],
    ["active", "running", {}, "Monitoring active"],
    ["needs_attention", "running", {}, "Retry available"],
    ["completed", "running", {}, "Monitoring completed"],
  ] as const)(
    "shows the %s readiness state from the server",
    async (readiness, sessionStatus, extra, expectedTitle) => {
      vi.stubGlobal(
        "fetch",
        contextFetch({
          sessionStatus,
          contextOverrides: {
            readiness,
            sessionStatus,
            joinStatus: readiness === "awaiting_join" ? "invited" : "joined",
            noticeAcknowledged: readiness !== "awaiting_notice",
            ...extra,
          },
        })
      );
      renderWithQuery(<StudentSessionDetail sessionId="session-1" />);
      expect(await screen.findByText(expectedTitle)).toBeInTheDocument();
    }
  );

  it("hides join when the server says can_join is false", async () => {
    vi.stubGlobal(
      "fetch",
      contextFetch({
        contextOverrides: {
          joinStatus: "invited",
          canJoin: false,
          readiness: "awaiting_notice",
        },
      })
    );
    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);
    await screen.findByText("Notice acknowledgement required");
    expect(
      screen.queryByRole("button", { name: "Join exam session" })
    ).not.toBeInTheDocument();
  });

  it("uses can_start_monitoring from the server for the start button", async () => {
    vi.stubGlobal(
      "fetch",
      contextFetch({
        contextOverrides: {
          joinStatus: "joined",
          noticeAcknowledged: true,
          canStartMonitoring: false,
          canRestartMonitoring: false,
          readiness: "active",
        },
      })
    );
    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);
    const start = await screen.findByRole("button", {
      name: /Start monitoring/i,
    });
    expect(start).toBeDisabled();
  });

  it("shows retry only when the server permits restart", async () => {
    vi.stubGlobal(
      "fetch",
      contextFetch({
        contextOverrides: {
          joinStatus: "joined",
          noticeAcknowledged: true,
          monitoringId: "monitoring-1",
          monitoringStatus: "disconnected",
          calibrationStatus: "not_started",
          canStartMonitoring: false,
          canRestartMonitoring: true,
          readiness: "needs_attention",
        },
      })
    );
    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);
    const retry = await screen.findByRole("button", {
      name: /Retry monitoring/i,
    });
    expect(retry).toBeEnabled();
    expect(
      screen.queryByRole("button", { name: /Start monitoring/i })
    ).not.toBeInTheDocument();
  });

  it("disables submit when the server says can_submit is false", async () => {
    vi.stubGlobal(
      "fetch",
      contextFetch({
        contextOverrides: {
          joinStatus: "joined",
          noticeAcknowledged: true,
          canStartMonitoring: true,
          canSubmit: false,
          readiness: "ready",
        },
      })
    );
    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);
    const submit = await screen.findByRole("button", {
      name: "Submit exam session",
    });
    expect(submit).toBeDisabled();
  });

  it("disables the notice checkbox when acknowledgement is not allowed", async () => {
    vi.stubGlobal(
      "fetch",
      contextFetch({
        contextOverrides: {
          joinStatus: "invited",
          noticeAcknowledged: false,
          canAcknowledgeNotice: false,
          readiness: "awaiting_notice",
        },
      })
    );
    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);
    const checkbox = await screen.findByRole("checkbox", {
      name: /acknowledge/i,
    });
    expect(checkbox).toBeDisabled();
  });

  it("refreshes student context after a successful join", async () => {
    let contextCalls = 0;
    vi.stubGlobal(
      "fetch",
      contextFetch({
        contextOverrides: {
          joinStatus: "invited",
          canJoin: true,
          readiness: "awaiting_notice",
          noticeAcknowledged: true,
        },
        onContext: () => {
          contextCalls += 1;
        },
      })
    );
    const user = userEvent.setup();
    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);
    const join = await screen.findByRole("button", {
      name: "Join exam session",
    });
    const before = contextCalls;
    await user.click(join);
    await waitFor(() => {
      expect(contextCalls).toBeGreaterThan(before);
    });
  });

  it("maps a backend error code to a plain message and no success toast", async () => {
    vi.stubGlobal(
      "fetch",
      contextFetch({
        contextOverrides: {
          joinStatus: "invited",
          canJoin: true,
          readiness: "awaiting_notice",
        },
        joinError: {
          status: 409,
          code: "monitoring_ended",
          message: "Monitoring is finished for this session.",
        },
      })
    );
    const user = userEvent.setup();
    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);
    await user.click(
      await screen.findByRole("button", { name: "Join exam session" })
    );
    expect(
      await screen.findByText("Monitoring has ended for this session.")
    ).toBeInTheDocument();
    expect(toast.success).not.toHaveBeenCalled();
    expect(toast.error).toHaveBeenCalledWith(
      "Monitoring has ended for this session."
    );
  });

  it("shows monitoring ended from server context after submission", async () => {
    vi.stubGlobal(
      "fetch",
      contextFetch({
        contextOverrides: {
          joinStatus: "submitted",
          submittedAt: "2026-12-20T09:45:00Z",
          noticeAcknowledged: true,
          monitoringId: "monitoring-1",
          monitoringStatus: "ended",
          calibrationStatus: "calibrated",
          readiness: "completed",
          canSubmit: false,
        },
      })
    );
    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);
    expect(await screen.findByText("Session submitted")).toBeInTheDocument();
    expect(screen.getByText("Ended")).toBeInTheDocument();
    expect(screen.getByText("Camera preview is off")).toBeInTheDocument();
    expect(
      screen.queryByText(/Camera check in progress/i)
    ).not.toBeInTheDocument();
  });

  it("does not display worker or internal monitoring fields", async () => {
    vi.stubGlobal(
      "fetch",
      contextFetch({
        contextOverrides: {
          joinStatus: "joined",
          noticeAcknowledged: true,
          canStartMonitoring: true,
          canSubmit: true,
          readiness: "ready",
        },
      })
    );
    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);
    await screen.findByText("Ready to start monitoring");
    expect(document.body.textContent ?? "").not.toMatch(
      /worker_instance_id|worker_generation|worker_available|worker_state|connection_id/i
    );
    expect(
      document.body.textContent ?? "").not.toMatch(/\bworker\b/i);
  });
});
