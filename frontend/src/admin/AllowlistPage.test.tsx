import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { AllowlistEntry } from "../api/types";
import AllowlistPage from "./AllowlistPage";

const apiFetchMock = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({
  apiFetch: apiFetchMock,
  ApiError: class ApiError extends Error {
    constructor(
      public status: number,
      public detail: string,
    ) {
      super(`${status}: ${detail}`);
    }
  },
}));
// eslint-disable-next-line import/first -- must follow vi.mock so the mocked class is used
import { ApiError } from "../api/client";

const authMock = vi.hoisted(() => ({
  user: { username: "arik", display_name: "אריק", role: "national_manager", region: null as string | null },
}));
vi.mock("../auth/AuthContext", () => ({
  useAuth: () => authMock,
}));

async function flush(rounds = 4) {
  await act(async () => {
    for (let i = 0; i < rounds; i++) {
      await Promise.resolve();
    }
  });
}

function makeEntries(): AllowlistEntry[] {
  return [
    {
      id: 2,
      email: "hadas@example.com",
      role: "regional_manager",
      role_label_he: "מנהל אזורי",
      region: "צפון",
      added_by_username: "arik",
      added_at: "2026-07-10T09:00:00Z",
      revoked_at: null,
      active: true,
    },
    {
      id: 1,
      email: "old@example.com",
      role: "technician",
      role_label_he: "טכנאי",
      region: null,
      added_by_username: "arik",
      added_at: "2026-07-01T09:00:00Z",
      revoked_at: "2026-07-05T09:00:00Z",
      active: false,
    },
  ];
}

interface ApiStub {
  list?: AllowlistEntry[] | ApiError;
  post?: AllowlistEntry | ApiError;
  del?: Record<number, AllowlistEntry | ApiError>;
}

function mockApi(stub: ApiStub) {
  apiFetchMock.mockImplementation((path: string, init?: RequestInit) => {
    if (path === "/api/allowlist" && (!init || !init.method)) {
      const list = stub.list ?? makeEntries();
      if (list instanceof ApiError) return Promise.reject(list);
      return Promise.resolve(list);
    }
    if (path === "/api/allowlist" && init?.method === "POST") {
      const result = stub.post;
      if (result instanceof ApiError) return Promise.reject(result);
      if (result) return Promise.resolve(result);
    }
    const delMatch = path.match(/^\/api\/allowlist\/(\d+)$/);
    if (delMatch && init?.method === "DELETE") {
      const id = Number(delMatch[1]);
      const result = stub.del?.[id];
      if (result instanceof ApiError) return Promise.reject(result);
      if (result) return Promise.resolve(result);
    }
    return Promise.reject(new Error(`unexpected apiFetch call: ${path} ${init?.method ?? "GET"}`));
  });
}

function renderPage() {
  return render(
    <MemoryRouter>
      <AllowlistPage />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  apiFetchMock.mockReset();
  authMock.user = { username: "arik", display_name: "אריק", role: "national_manager", region: null };
});

afterEach(() => {
  vi.unstubAllGlobals();
});

// --- role gating -----------------------------------------------------------------------------

test("a non-national role sees the compact denial view and no /api/allowlist call is ever made", async () => {
  authMock.user = { username: "moshe", display_name: "משה", role: "regional_manager", region: "צפון" };
  mockApi({});
  renderPage();
  await flush();

  expect(screen.getByText("אין הרשאה לצפות בעמוד זה")).toBeInTheDocument();
  expect(apiFetchMock).not.toHaveBeenCalled();
});

test("a national manager sees the admin screen heading and the add-entry form", async () => {
  mockApi({});
  renderPage();

  expect(await screen.findByRole("heading", { name: "ניהול הרשאות" })).toBeInTheDocument();
  expect(screen.getByLabelText("כתובת מייל")).toBeInTheDocument();
  expect(screen.getByLabelText("תפקיד")).toBeInTheDocument();
});

// --- list rendering ----------------------------------------------------------------------------

test("renders active and revoked rows, distinguished by status label", async () => {
  mockApi({});
  renderPage();
  await flush();

  const activeRow = (await screen.findByText("hadas@example.com")).closest("tr") as HTMLElement;
  expect(within(activeRow).getByText("מנהל אזורי")).toBeInTheDocument();
  expect(within(activeRow).getByText("צפון")).toBeInTheDocument();
  expect(within(activeRow).getByText("פעיל")).toBeInTheDocument();
  expect(within(activeRow).getByRole("button", { name: "ביטול גישה" })).toBeInTheDocument();

  const revokedRow = screen.getByText("old@example.com").closest("tr") as HTMLElement;
  expect(within(revokedRow).getByText("טכנאי")).toBeInTheDocument();
  expect(within(revokedRow).getByText("—")).toBeInTheDocument(); // no region
  expect(within(revokedRow).getByText("בוטל")).toBeInTheDocument();
  expect(within(revokedRow).queryByRole("button", { name: "ביטול גישה" })).not.toBeInTheDocument();
});

// --- add form: region conditional ---------------------------------------------------------------

test("region select is hidden for the default (non-regional) role and shown+required once regional_manager is selected", async () => {
  mockApi({ list: [] });
  renderPage();
  await screen.findByRole("heading", { name: "ניהול הרשאות" });
  await flush();

  expect(screen.queryByLabelText("אזור")).not.toBeInTheDocument();

  const roleSelect = screen.getByLabelText("תפקיד") as HTMLSelectElement;
  await act(async () => {
    fireEvent.change(roleSelect, { target: { value: "regional_manager" } });
  });

  const regionSelect = screen.getByLabelText("אזור") as HTMLSelectElement;
  expect(regionSelect).toBeRequired();
  const optionLabels = [...regionSelect.options].map((o) => o.textContent);
  expect(optionLabels).toEqual(["בחר אזור", "צפון", "מרכז", "שפלה ודרום", "ירושלים"]);
});

test("submitting a non-regional role sends region: null and prepends the new entry on success", async () => {
  const created: AllowlistEntry = {
    id: 5,
    email: "new@example.com",
    role: "technician",
    role_label_he: "טכנאי",
    region: null,
    added_by_username: "arik",
    added_at: "2026-07-14T09:00:00Z",
    revoked_at: null,
    active: true,
  };
  mockApi({ list: [], post: created });
  renderPage();
  await screen.findByRole("heading", { name: "ניהול הרשאות" });
  await flush();

  const emailInput = screen.getByLabelText("כתובת מייל") as HTMLInputElement;
  await act(async () => {
    fireEvent.change(emailInput, { target: { value: "new@example.com" } });
  });
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "הוספה" }));
  });
  await flush();

  expect(apiFetchMock).toHaveBeenCalledWith(
    "/api/allowlist",
    expect.objectContaining({
      method: "POST",
      body: JSON.stringify({ email: "new@example.com", role: "technician", region: null }),
    }),
  );
  expect(await screen.findByText("new@example.com")).toBeInTheDocument();
  // form clears on success
  expect((screen.getByLabelText("כתובת מייל") as HTMLInputElement).value).toBe("");
});

test("submitting regional_manager sends the selected region string", async () => {
  const created: AllowlistEntry = {
    id: 6,
    email: "regional@example.com",
    role: "regional_manager",
    role_label_he: "מנהל אזורי",
    region: "מרכז",
    added_by_username: "arik",
    added_at: "2026-07-14T09:00:00Z",
    revoked_at: null,
    active: true,
  };
  mockApi({ list: [], post: created });
  renderPage();
  await screen.findByRole("heading", { name: "ניהול הרשאות" });
  await flush();

  await act(async () => {
    fireEvent.change(screen.getByLabelText("כתובת מייל"), { target: { value: "regional@example.com" } });
  });
  await act(async () => {
    fireEvent.change(screen.getByLabelText("תפקיד"), { target: { value: "regional_manager" } });
  });
  await act(async () => {
    fireEvent.change(screen.getByLabelText("אזור"), { target: { value: "מרכז" } });
  });
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "הוספה" }));
  });
  await flush();

  expect(apiFetchMock).toHaveBeenCalledWith(
    "/api/allowlist",
    expect.objectContaining({
      method: "POST",
      body: JSON.stringify({ email: "regional@example.com", role: "regional_manager", region: "מרכז" }),
    }),
  );
});

// --- add form: validation feedback ---------------------------------------------------------------

test("a 409 already_allowlisted error renders the mapped Hebrew message", async () => {
  mockApi({ list: [], post: new ApiError(409, "already_allowlisted") });
  renderPage();
  await screen.findByRole("heading", { name: "ניהול הרשאות" });
  await flush();

  await act(async () => {
    fireEvent.change(screen.getByLabelText("כתובת מייל"), { target: { value: "dup@example.com" } });
  });
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "הוספה" }));
  });
  await flush();

  expect(screen.getByText("כתובת המייל כבר מאושרת")).toBeInTheDocument();
});

test("a 422 invalid_email error renders the mapped Hebrew message", async () => {
  mockApi({ list: [], post: new ApiError(422, "invalid_email") });
  renderPage();
  await screen.findByRole("heading", { name: "ניהול הרשאות" });
  await flush();

  await act(async () => {
    fireEvent.change(screen.getByLabelText("כתובת מייל"), { target: { value: "not-an-email" } });
  });
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "הוספה" }));
  });
  await flush();

  expect(screen.getByText("כתובת מייל לא תקינה")).toBeInTheDocument();
});

// --- revoke: inline confirm, no window.confirm --------------------------------------------------

test("revoke uses an inline confirm (no window.confirm) and DELETE flips the row to revoked", async () => {
  const confirmSpy = vi.fn();
  vi.stubGlobal("confirm", confirmSpy);

  const revoked: AllowlistEntry = { ...makeEntries()[0], active: false, revoked_at: "2026-07-14T10:00:00Z" };
  mockApi({ del: { 2: revoked } });
  renderPage();
  await flush();

  const row = (await screen.findByText("hadas@example.com")).closest("tr") as HTMLElement;
  await act(async () => {
    fireEvent.click(within(row).getByRole("button", { name: "ביטול גישה" }));
  });

  // Inline confirm state appears in the row itself — no browser dialog.
  expect(within(row).getByText("בטל גישה?")).toBeInTheDocument();
  expect(confirmSpy).not.toHaveBeenCalled();

  await act(async () => {
    fireEvent.click(within(row).getByRole("button", { name: "אישור" }));
  });
  await flush();

  expect(apiFetchMock).toHaveBeenCalledWith("/api/allowlist/2", { method: "DELETE" });
  expect(confirmSpy).not.toHaveBeenCalled();
  expect(within(row).getByText("בוטל")).toBeInTheDocument();
  expect(within(row).queryByRole("button", { name: "ביטול גישה" })).not.toBeInTheDocument();
});

test("clicking ביטול on the inline confirm cancels without calling DELETE", async () => {
  mockApi({});
  renderPage();
  await flush();

  const row = (await screen.findByText("hadas@example.com")).closest("tr") as HTMLElement;
  await act(async () => {
    fireEvent.click(within(row).getByRole("button", { name: "ביטול גישה" }));
  });
  await act(async () => {
    fireEvent.click(within(row).getByRole("button", { name: "ביטול" }));
  });
  await flush();

  expect(apiFetchMock).not.toHaveBeenCalledWith("/api/allowlist/2", expect.objectContaining({ method: "DELETE" }));
  expect(within(row).getByRole("button", { name: "ביטול גישה" })).toBeInTheDocument();
});
