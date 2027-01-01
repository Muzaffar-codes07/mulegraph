import { MantineProvider } from "@mantine/core";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import { ApiError, api } from "../api/client";
import type { CaseStatus, Role } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { CaseActions } from "./CaseActions";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return { ...actual, api: vi.fn() };
});
vi.mock("../auth/AuthContext", () => ({ useAuth: vi.fn() }));

const apiMock = vi.mocked(api);

function signInAs(role: Role) {
  vi.mocked(useAuth).mockReturnValue({
    user: { username: "u", name: "U", role },
    isAuthenticated: true,
    login: vi.fn(),
    logout: vi.fn(),
  });
}

function actionReturns(status: CaseStatus) {
  apiMock.mockImplementation(async (path: string) =>
    path.endsWith("/action") ? { status } : [],
  );
}

function renderActions(status: CaseStatus = "NEW", onStatusChange = vi.fn()) {
  render(
    <MantineProvider>
      <CaseActions accountId="A010482" status={status} onStatusChange={onStatusChange} />
    </MantineProvider>,
  );
  return onStatusChange;
}

beforeEach(() => {
  apiMock.mockReset();
  apiMock.mockResolvedValue([]);
  signInAs("investigator");
});

test("shows the history from the audit endpoint", async () => {
  apiMock.mockResolvedValue([
    { user: "asha", action: "note", ts: "2026-07-01T10:30:00", detail: { note: "called bank" } },
  ]);
  renderActions();
  const row = await screen.findByTestId("history-row");
  expect(row.textContent).toContain("asha");
  expect(row.textContent).toContain("Added a note: called bank");
  expect(apiMock.mock.calls[0]?.[0]).toBe("/cases/A010482/audit");
});

test("says so when there is no history", async () => {
  renderActions();
  expect(await screen.findByText("Nothing has been done on this account yet.")).toBeTruthy();
});

test("freezing posts the action and adds a line to the history", async () => {
  apiMock.mockImplementation(async (path: string) => {
    if (path.endsWith("/action")) return { status: "FROZEN" };
    const froze = apiMock.mock.calls.some(([p]) => String(p).endsWith("/action"));
    return froze
      ? [{ user: "asha", action: "freeze", ts: "2026-07-01T11:00:00", detail: {} }]
      : [];
  });
  const onStatusChange = renderActions();
  await screen.findByText("Nothing has been done on this account yet.");

  fireEvent.click(screen.getByRole("button", { name: "Freeze" }));

  const row = await screen.findByTestId("history-row");
  expect(row.textContent).toContain("Froze the account");
  const post = apiMock.mock.calls.find(([p]) => String(p).endsWith("/action"));
  expect(post?.[0]).toBe("/cases/A010482/action");
  expect(JSON.parse(String(post?.[1]?.body))).toEqual({ action: "freeze" });
  expect(onStatusChange).toHaveBeenCalledWith("FROZEN");
  expect((screen.getByRole("button", { name: "Freeze" }) as HTMLButtonElement).disabled).toBe(
    true,
  );
});

test("false alarm posts the false_alarm action", async () => {
  renderActions();
  await screen.findByText("Nothing has been done on this account yet.");
  actionReturns("FALSE");
  fireEvent.click(screen.getByRole("button", { name: "False alarm" }));
  await waitFor(() => {
    const post = apiMock.mock.calls.find(([p]) => String(p).endsWith("/action"));
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({ action: "false_alarm" });
  });
});

test("a note is sent trimmed and the box is cleared", async () => {
  renderActions();
  await screen.findByText("Nothing has been done on this account yet.");
  const addNote = screen.getByRole("button", { name: "Add note" }) as HTMLButtonElement;
  expect(addNote.disabled).toBe(true);

  actionReturns("NEW");
  const box = screen.getByLabelText("Note") as HTMLTextAreaElement;
  fireEvent.change(box, { target: { value: "  looks odd  " } });
  fireEvent.click(addNote);

  await waitFor(() => expect(box.value).toBe(""));
  const post = apiMock.mock.calls.find(([p]) => String(p).endsWith("/action"));
  expect(JSON.parse(String(post?.[1]?.body))).toEqual({ action: "note", note: "looks odd" });
});

test.each<CaseStatus>(["FROZEN", "FALSE"])(
  "Freeze and False alarm are disabled with a reason when the case is %s",
  async (status) => {
    renderActions(status);
    await screen.findByText("Nothing has been done on this account yet.");
    expect((screen.getByRole("button", { name: "Freeze" }) as HTMLButtonElement).disabled).toBe(
      true,
    );
    expect(
      (screen.getByRole("button", { name: "False alarm" }) as HTMLButtonElement).disabled,
    ).toBe(true);
    expect(screen.getByTestId("case-actions-reason").textContent).toContain("Ask an admin");
  },
);

test("investigators do not see Reopen", async () => {
  renderActions("FROZEN");
  await screen.findByText("Nothing has been done on this account yet.");
  expect(screen.queryByRole("button", { name: "Reopen" })).toBeNull();
});

test("admins see Reopen, and it works on a closed case only", async () => {
  signInAs("admin");
  renderActions("FROZEN");
  await screen.findByText("Nothing has been done on this account yet.");
  const reopen = screen.getByRole("button", { name: "Reopen" }) as HTMLButtonElement;
  expect(reopen.disabled).toBe(false);

  actionReturns("NEW");
  fireEvent.click(reopen);
  await waitFor(() =>
    expect((screen.getByRole("button", { name: "Freeze" }) as HTMLButtonElement).disabled).toBe(
      false,
    ),
  );
  expect((screen.getByRole("button", { name: "Reopen" }) as HTMLButtonElement).disabled).toBe(
    true,
  );
});

test("shows the API error when an action is refused", async () => {
  renderActions();
  await screen.findByText("Nothing has been done on this account yet.");
  apiMock.mockRejectedValue(new ApiError(400, "Cannot freeze a case with status FROZEN"));
  fireEvent.click(screen.getByRole("button", { name: "Freeze" }));
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("Cannot freeze a case with status FROZEN");
});
