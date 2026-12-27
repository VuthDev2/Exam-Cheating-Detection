import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ExamSessionDetail } from "@/features/exam-sessions/exam-session-detail";
import { jsonResponse, renderWithQuery } from "@/test/query";
import type {
  Exam,
  ExamSession,
  Participant,
  SupervisorAssignment,
  User,
} from "@/types";

const { pushMock } = vi.hoisted(() => ({ pushMock: vi.fn() }));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock, replace: vi.fn() }),
}));

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

function makeExam(): Exam {
  return {
    id: "exam-1",
    title: "Algebra Midterm",
    description: null,
    scheduled_start: null,
    scheduled_end: null,
    duration_minutes: 60,
    status: "published",
    created_by: "admin-1",
    created_at: "2026-12-10T10:00:00Z",
    updated_at: "2026-12-10T10:00:00Z",
  };
}

function makeSession(
  status: ExamSession["status"] = "scheduled"
): ExamSession {
  return {
    id: "session-1",
    exam_id: "exam-1",
    scheduled_start: "2026-12-20T09:00:00Z",
    scheduled_end: "2026-12-20T10:00:00Z",
    status,
    started_at: null,
    ended_at: null,
    created_at: "2026-12-10T10:00:00Z",
    updated_at: "2026-12-10T10:00:00Z",
  };
}

function makeStudent(index: number): User {
  return {
    id: `student-${index}`,
    email: `student${index}@example.com`,
    full_name: `Student ${["One", "Two", "Three"][index - 1]}`,
    role: "student",
    status: "active",
  };
}

function makeParticipant(
  index: number,
  join_status: Participant["join_status"]
): Participant {
  return {
    id: `part-${index}`,
    exam_session_id: "session-1",
    student_id: `student-${index}`,
    join_status,
    joined_at: join_status === "joined" ? "2026-12-20T09:05:00Z" : null,
    submitted_at: null,
    created_at: "2026-12-10T10:00:00Z",
    updated_at: "2026-12-10T10:00:00Z",
  };
}

const students = [makeStudent(1), makeStudent(2), makeStudent(3)];

function makeSupervisor(index: number): User {
  return {
    id: `sup-${index}`,
    email: `supervisor${index}@example.com`,
    full_name: `Supervisor ${index}`,
    role: "supervisor",
    status: "active",
  };
}

function makeAssignment(
  index: number,
  overrides: Partial<SupervisorAssignment> = {}
): SupervisorAssignment {
  return {
    id: `assignment-${index}`,
    exam_session_id: "session-1",
    supervisor_id: `sup-${index}`,
    supervisor_name: `Supervisor ${index}`,
    supervisor_email: `supervisor${index}@example.com`,
    supervisor_status: "active",
    assigned_by: "admin-1",
    assigned_at: "2026-12-20T09:00:00Z",
    unassigned_by: null,
    unassigned_at: null,
    ...overrides,
  };
}

function setupFetch(options: {
  session: () => ExamSession;
  participants: () => Participant[];
  supervisors?: () => SupervisorAssignment[];
  supervisorUsers?: () => User[];
  onPostSupervisor?: (body: Record<string, unknown>) => SupervisorAssignment;
  onDeleteSupervisor?: (supervisorId: string) => void;
  onPatchSession?: (body: Record<string, unknown>) => void;
  onPostParticipant?: (body: Record<string, unknown>) => Participant;
  onPatchParticipant?: (
    participantId: string,
    body: Record<string, unknown>
  ) => Participant | null;
  onDeleteSession?: () => void;
}) {
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    const body =
      init?.body && typeof init.body === "string"
        ? (JSON.parse(init.body) as Record<string, unknown>)
        : null;

    if (url.includes("/exam-sessions/session-1/supervisors")) {
      if (method === "POST") {
        const created = options.onPostSupervisor
          ? options.onPostSupervisor(body ?? {})
          : makeAssignment(3);
        return jsonResponse(created, 201);
      }
      if (method === "DELETE") {
        const supervisorId = url.split("/supervisors/")[1];
        options.onDeleteSupervisor?.(supervisorId);
        return new Response(null, { status: 204 });
      }
      return jsonResponse({ items: options.supervisors?.() ?? [] });
    }
    if (url.includes("/exam-sessions/session-1/participants")) {
      if (method === "POST") {
        const created = options.onPostParticipant
          ? options.onPostParticipant(body ?? {})
          : makeParticipant(3, "invited");
        return jsonResponse(created, 201);
      }
      return jsonResponse(options.participants());
    }
    if (url.includes("/exam-sessions/session-1/start")) {
      if (method === "POST") {
        options.onPatchSession?.({ status: "running" });
        return jsonResponse(options.session());
      }
    }
    if (url.includes("/exam-sessions/session-1/finish")) {
      if (method === "POST") {
        options.onPatchSession?.({ status: "finished" });
        return jsonResponse(options.session());
      }
    }
    if (url.includes("/exam-sessions/session-1/cancel")) {
      if (method === "POST") {
        options.onPatchSession?.({ status: "cancelled" });
        return jsonResponse(options.session());
      }
    }
    if (url.endsWith("/exam-sessions/session-1")) {
      if (method === "PATCH") {
        options.onPatchSession?.(body ?? {});
        return jsonResponse(options.session());
      }
      if (method === "DELETE") {
        options.onDeleteSession?.();
        return new Response(null, { status: 204 });
      }
      return jsonResponse(options.session());
    }
    if (url.includes("/participants/")) {
      const participantId = url.split("/participants/")[1];
      const updated = options.onPatchParticipant?.(
        participantId,
        body ?? {}
      );
      if (updated) return jsonResponse(updated);
      return jsonResponse(
        { error: { code: "not_found", message: "Participant not found." } },
        404
      );
    }
    if (url.includes("/users?") && url.includes("role=student")) {
      return jsonResponse(students);
    }
    if (url.includes("/users?") && url.includes("role=supervisor")) {
      return jsonResponse(options.supervisorUsers?.() ?? []);
    }
    if (url.endsWith("/users/student-1")) {
      return jsonResponse(students[0]);
    }
    if (url.endsWith("/exams/exam-1")) {
      return jsonResponse(makeExam());
    }
    throw new Error(`Unexpected request: ${method} ${url}`);
  });
}

describe("ExamSessionDetail", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    pushMock.mockReset();
  });

  it("shows session and participant details", async () => {
    const participants = [
      makeParticipant(1, "invited"),
      makeParticipant(2, "joined"),
    ];
    vi.stubGlobal(
      "fetch",
      setupFetch({
        session: () => makeSession(),
        participants: () => participants,
      })
    );
    const user = userEvent.setup();

    renderWithQuery(<ExamSessionDetail sessionId="session-1" />);

    expect(
      (await screen.findAllByText("Algebra Midterm")).length
    ).toBeGreaterThan(0);
    expect(screen.getByText("session-1")).toBeInTheDocument();
    expect(screen.getByText("Scheduled")).toBeInTheDocument();

    const examLink = screen.getByRole("link", { name: "Algebra Midterm" });
    expect(examLink).toHaveAttribute("href", "/admin/exams/exam-1");

    expect(await screen.findByText("Student One")).toBeInTheDocument();
    expect(screen.getByText("Student Two")).toBeInTheDocument();
    const rowOne = screen.getByText("Student One").closest("tr")!;
    const rowTwo = screen.getByText("Student Two").closest("tr")!;
    expect(within(rowOne).getByText("Invited")).toBeInTheDocument();
    expect(within(rowTwo).getByText("Joined")).toBeInTheDocument();
    expect(screen.getByText("2 participants assigned.")).toBeInTheDocument();

    const row = rowOne;
    await user.click(within(row).getByRole("button", { name: "View" }));

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Participant details")).toBeInTheDocument();
    expect(await within(dialog).findByText("student1@example.com")).toBeInTheDocument();
    expect(
      within(dialog).getByRole("link", { name: "View user account" })
    ).toHaveAttribute("href", "/admin/users/student-1");
  });

  it("adds a participant and marks another participant absent", async () => {
    let participants = [
      makeParticipant(1, "invited"),
      makeParticipant(2, "joined"),
    ];
    let postedBody: unknown = null;
    let patchedBody: unknown = null;

    vi.stubGlobal(
      "fetch",
      setupFetch({
        session: () => makeSession(),
        participants: () => participants,
        onPostParticipant: (body) => {
          postedBody = body;
          const created = makeParticipant(3, "invited");
          participants = [...participants, created];
          return created;
        },
        onPatchParticipant: (participantId, body) => {
          patchedBody = { participantId, ...body };
          participants = participants.map((participant) =>
            participant.id === participantId
              ? {
                  ...participant,
                  join_status:
                    body.join_status as Participant["join_status"],
                }
              : participant
          );
          return participants.find(
            (participant) => participant.id === participantId
          ) ?? null;
        },
      })
    );
    const user = userEvent.setup();

    renderWithQuery(<ExamSessionDetail sessionId="session-1" />);
    await screen.findByText("Student Two");

    await user.click(screen.getByRole("button", { name: "Add participant" }));
    const addDialog = await screen.findByRole("dialog");
    await user.click(
      within(addDialog).getByRole("combobox", { name: "Student" })
    );
    await user.click(
      screen.getByRole("option", { name: /Student Three/ })
    );
    await user.click(
      within(addDialog).getByRole("button", { name: "Add participant" })
    );

    await waitFor(() => {
      expect(postedBody).toEqual({ student_id: "student-3" });
    });
    expect(await screen.findByText("Student Three")).toBeInTheDocument();
    expect(await screen.findByText("3 participants assigned.")).toBeInTheDocument();

    const row = screen.getByText("Student Two").closest("tr")!;
    await user.click(
      within(row).getByRole("button", { name: /mark absent/i })
    );
    const confirmDialog = await screen.findByRole("dialog");
    expect(
      within(confirmDialog).getByText("Mark participant absent")
    ).toBeInTheDocument();
    await user.click(
      within(confirmDialog).getByRole("button", { name: "Mark absent" })
    );

    await waitFor(() => {
      expect(patchedBody).toEqual({
        participantId: "part-2",
        join_status: "absent",
      });
    });
    await waitFor(() => {
      const updatedRow = screen.getByText("Student Two").closest("tr")!;
      expect(within(updatedRow).getByText("Absent")).toBeInTheDocument();
      expect(
        within(updatedRow).queryByRole("button", { name: /mark absent/i })
      ).not.toBeInTheDocument();
    });
  });

  it("edits a scheduled session, starts and finishes it, and keeps the finished record read-only", async () => {
    let session = makeSession();
    const patchBodies: Record<string, unknown>[] = [];

    vi.stubGlobal(
      "fetch",
      setupFetch({
        session: () => session,
        participants: () => [],
        onPatchSession: (body) => {
          patchBodies.push(body);
          session = { ...session, ...body } as ExamSession;
        },
      })
    );
    const user = userEvent.setup();

    renderWithQuery(<ExamSessionDetail sessionId="session-1" />);
    await screen.findAllByText("Algebra Midterm");

    await user.click(screen.getByRole("button", { name: "Edit schedule" }));
    const editDialog = await screen.findByRole("dialog");
    const endInput = within(editDialog).getByLabelText("Scheduled end");
    fireEvent.change(endInput, { target: { value: "2026-12-21T11:00" } });
    await user.click(
      within(editDialog).getByRole("button", { name: "Save changes" })
    );

    await waitFor(() => {
      expect(patchBodies.length).toBe(1);
      expect(patchBodies[0]).toEqual({
        scheduled_start: "2026-12-20T09:00:00.000Z",
        scheduled_end: new Date("2026-12-21T11:00").toISOString(),
      });
    });

    await user.click(screen.getByRole("button", { name: "Start" }));
    const startDialog = await screen.findByRole("dialog");
    expect(
      within(startDialog).getByRole("heading", { name: "Start session" })
    ).toBeInTheDocument();
    await user.click(
      within(startDialog).getByRole("button", { name: "Start session" })
    );
    await waitFor(() => {
      expect(patchBodies).toContainEqual({ status: "running" });
    });
    expect(
      await screen.findByRole("button", { name: "Finish" })
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Finish" }));
    const finishDialog = await screen.findByRole("dialog");
    expect(
      within(finishDialog).getByRole("heading", { name: "Finish session" })
    ).toBeInTheDocument();
    await user.click(
      within(finishDialog).getByRole("button", { name: "Finish session" })
    );
    await waitFor(() => {
      expect(patchBodies).toContainEqual({ status: "finished" });
    });
    expect(
      screen.queryByRole("button", { name: "Start" })
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Finish" })
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Edit schedule" })
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Delete" })
    ).toBeDisabled();
    expect(
      await screen.findByText(/kept as history/i, { selector: "p" })
    ).toBeInTheDocument();
  });

  it("deletes a scheduled session without participants after confirmation", async () => {
    let deleteCalled = false;

    vi.stubGlobal(
      "fetch",
      setupFetch({
        session: () => makeSession("scheduled"),
        participants: () => [],
        onDeleteSession: () => {
          deleteCalled = true;
        },
      })
    );
    const user = userEvent.setup();

    renderWithQuery(<ExamSessionDetail sessionId="session-1" />);
    await screen.findAllByText("Algebra Midterm");

    await user.click(screen.getByRole("button", { name: "Delete" }));
    const deleteDialog = await screen.findByRole("dialog");
    expect(within(deleteDialog).getByText("Delete session")).toBeInTheDocument();
    await user.click(
      within(deleteDialog).getByRole("button", { name: "Delete" })
    );
    await waitFor(() => {
      expect(deleteCalled).toBe(true);
      expect(pushMock).toHaveBeenCalledWith("/admin/exam-sessions");
    });
  });

  it("does not offer schedule edits for a running session", async () => {
    vi.stubGlobal(
      "fetch",
      setupFetch({
        session: () => makeSession("running"),
        participants: () => [],
      })
    );

    renderWithQuery(<ExamSessionDetail sessionId="session-1" />);
    await screen.findAllByText("Algebra Midterm");

    expect(
      screen.queryByRole("button", { name: "Edit schedule" })
    ).not.toBeInTheDocument();
    expect(
      await screen.findByText(/schedule cannot be edited while the session runs/i)
    ).toBeInTheDocument();
  });

  it("cancels a scheduled session", async () => {
    const patchBodies: Record<string, unknown>[] = [];
    vi.stubGlobal(
      "fetch",
      setupFetch({
        session: () => makeSession(),
        participants: () => [],
        onPatchSession: (body) => {
          patchBodies.push(body);
        },
      })
    );
    const user = userEvent.setup();

    renderWithQuery(<ExamSessionDetail sessionId="session-1" />);
    await screen.findAllByText("Algebra Midterm");

    await user.click(screen.getByRole("button", { name: "Cancel" }));
    const dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).getByRole("heading", { name: "Cancel session" })
    ).toBeInTheDocument();
    await user.click(
      within(dialog).getByRole("button", { name: "Cancel session" })
    );

    await waitFor(() => {
      expect(patchBodies).toContainEqual({ status: "cancelled" });
    });
  });

  it("shows a permission error state", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse(
          { error: { code: "forbidden", message: "Insufficient permissions." } },
          403
        )
      )
    );
    renderWithQuery(<ExamSessionDetail sessionId="session-1" />);

    expect(
      await screen.findByText(
        "You do not have permission to perform this action."
      )
    ).toBeInTheDocument();
  });

  it("shows supervisors, history, and supports assign and unassign", async () => {
    let supervisors = [
      makeAssignment(1),
      makeAssignment(2, {
        unassigned_at: "2026-12-20T10:00:00Z",
        unassigned_by: "admin-1",
      }),
    ];
    let postedBody: unknown = null;
    let deletedId: string | null = null;

    vi.stubGlobal(
      "fetch",
      setupFetch({
        session: () => makeSession(),
        participants: () => [],
        supervisors: () => supervisors,
        supervisorUsers: () => [makeSupervisor(1), makeSupervisor(3)],
        onPostSupervisor: (body) => {
          postedBody = body;
          const created = makeAssignment(3);
          supervisors = [...supervisors, created];
          return created;
        },
        onDeleteSupervisor: (supervisorId) => {
          deletedId = supervisorId;
          supervisors = supervisors.map((item) =>
            item.supervisor_id === supervisorId
              ? {
                  ...item,
                  unassigned_at: "2026-12-21T10:00:00Z",
                  unassigned_by: "admin-1",
                }
              : item
          );
        },
      })
    );
    const user = userEvent.setup();

    renderWithQuery(<ExamSessionDetail sessionId="session-1" />);

    expect(await screen.findByText("Supervisor 1")).toBeInTheDocument();
    expect(screen.getByText("Assignment history")).toBeInTheDocument();
    expect(screen.getByText("Supervisor 2")).toBeInTheDocument();

    await user.click(
      screen.getByRole("combobox", { name: "Select supervisor" })
    );
    await user.click(
      screen.getByRole("option", { name: "Supervisor 3" })
    );
    await user.click(screen.getByRole("button", { name: "Assign" }));

    await waitFor(() => {
      expect(postedBody).toEqual({ supervisor_id: "sup-3" });
    });
    const row = (await screen.findByText("Supervisor 3")).closest(
      "div.flex"
    ) as HTMLElement;
    await user.click(
      within(row).getByRole("button", { name: "Unassign" })
    );
    const unassignDialog = await screen.findByRole("dialog");
    expect(
      within(unassignDialog).getByRole("heading", { name: "Unassign supervisor" })
    ).toBeInTheDocument();
    expect(deletedId).toBeNull();
    await user.click(
      within(unassignDialog).getByRole("button", { name: "Unassign" })
    );
    await waitFor(() => {
      expect(deletedId).toBe("sup-3");
    });
  });

  it("hides management controls in supervisor context", async () => {
    vi.stubGlobal(
      "fetch",
      setupFetch({
        session: () => makeSession(),
        participants: () => [makeParticipant(1, "invited")],
      })
    );

    renderWithQuery(
      <ExamSessionDetail sessionId="session-1" context="supervisor" />
    );

    expect(await screen.findByText("Student One")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Edit schedule" })
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Start" })
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Cancel" })
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Delete" })
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Add participant" })
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /mark absent/i })
    ).not.toBeInTheDocument();
    expect(screen.queryByText("Supervisors")).not.toBeInTheDocument();
    expect(
      screen.getAllByRole("button", { name: "View" }).length
    ).toBeGreaterThan(0);
  });
});
