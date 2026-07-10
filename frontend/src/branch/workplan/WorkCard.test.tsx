import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, test, vi } from "vitest";
import type { WorkPlanOrder } from "../../api/types";
import WorkCard from "./WorkCard";

const apiFetchMock = vi.hoisted(() => vi.fn());
vi.mock("../../api/client", () => ({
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
import { ApiError } from "../../api/client";

function makeOrder(overrides: Partial<WorkPlanOrder> = {}): WorkPlanOrder {
  return {
    id: 1,
    type: "preventive",
    status: "planned",
    window_start: "15:00:00",
    window_end: "17:00:00",
    duration_est_min: 120,
    assignee_name: "יוסי כהן",
    supervisor: null,
    execution_notes: null,
    alert_id: null,
    alert_title: null,
    can_update: false,
    savings_ils: null,
    ...overrides,
  };
}

function renderCard(order: WorkPlanOrder, onUpdated = vi.fn()) {
  return render(
    <MemoryRouter>
      <WorkCard order={order} onUpdated={onUpdated} />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  apiFetchMock.mockReset();
});

// --- status/type labels + colors (PRD table 5) ----------------------------------

test("planned status renders gray pill + label, no ● indicator", () => {
  renderCard(makeOrder({ status: "planned" }));
  const card = screen.getByTestId("work-card-1");
  const pill = within(card).getByText("מתוכנן");
  expect(pill.className).toMatch(/bg-slate-100/);
  expect(card.querySelector(".motion-safe\\:animate-pulse")).not.toBeInTheDocument();
});

test("in_progress status renders blue pill + label + pulsing ● indicator", () => {
  renderCard(makeOrder({ status: "in_progress" }));
  const card = screen.getByTestId("work-card-1");
  const pill = within(card).getByText("בביצוע כעת");
  expect(pill.className).toMatch(/bg-blue-50/);
  expect(card.querySelector(".motion-safe\\:animate-pulse")).toBeInTheDocument();
});

test("done status renders green pill + label", () => {
  renderCard(makeOrder({ status: "done", execution_notes: "בוצע החלפת מסנן" }));
  const card = screen.getByTestId("work-card-1");
  const pill = within(card).getByText("בוצע");
  expect(pill.className).toMatch(/bg-emerald-50/);
});

test("preventive type renders gold-brown (amber) tag", () => {
  renderCard(makeOrder({ type: "preventive" }));
  const tag = within(screen.getByTestId("work-card-1")).getByText("מונע");
  expect(tag.className).toMatch(/bg-amber-50/);
});

test("inspection type renders blue tag", () => {
  renderCard(makeOrder({ type: "inspection" }));
  const tag = within(screen.getByTestId("work-card-1")).getByText("בדיקה");
  expect(tag.className).toMatch(/bg-blue-50/);
});

test("ai type renders red tag 'יזום — חיזוי AI' + alert link chip navigating to /alerts", () => {
  renderCard(
    makeOrder({ type: "ai", alert_id: 42, alert_title: "עליית רעידות במדחס — חריגה מסף" }),
  );
  const card = screen.getByTestId("work-card-1");
  const tag = within(card).getByText("יזום — חיזוי AI");
  expect(tag.className).toMatch(/bg-red-50/);
  const link = within(card).getByRole("link", { name: "עליית רעידות במדחס — חריגה מסף" });
  expect(link.getAttribute("href")).toBe("/alerts");
});

// --- window/duration, assignee/supervisor ---------------------------------------

test("renders the time window and estimated duration", () => {
  renderCard(makeOrder({ window_start: "15:00:00", window_end: "17:00:00", duration_est_min: 120 }));
  expect(screen.getByTestId("work-card-1").textContent).toContain("15:00–17:00 · ~120ד'");
});

test("renders 'מבצע' only when no supervisor", () => {
  renderCard(makeOrder({ assignee_name: "יוסי כהן", supervisor: null }));
  const text = screen.getByTestId("work-card-1").textContent!;
  expect(text).toContain("מבצע: יוסי כהן");
  expect(text).not.toContain("מפקח");
});

test("renders 'מפקח' alongside 'מבצע' when a supervisor is set", () => {
  renderCard(makeOrder({ assignee_name: "יוסי כהן", supervisor: "דנה לוי" }));
  const text = screen.getByTestId("work-card-1").textContent!;
  expect(text).toContain("מבצע: יוסי כהן");
  expect(text).toContain("מפקח: דנה לוי");
});

// --- execution notes box + savings ------------------------------------------------

test("execution-notes box only appears on done cards", () => {
  renderCard(makeOrder({ status: "planned" }));
  expect(screen.queryByText("תיעוד ביצוע")).not.toBeInTheDocument();
});

test("execution-notes box shows the notes text on a done card", () => {
  renderCard(makeOrder({ status: "done", execution_notes: "הוחלף מסנן ראשי" }));
  expect(screen.getByText("תיעוד ביצוע")).toBeInTheDocument();
  expect(screen.getByText("הוחלף מסנן ראשי")).toBeInTheDocument();
});

test("savings line renders only for a done ai order with non-null savings_ils", () => {
  renderCard(makeOrder({ type: "ai", status: "done", savings_ils: 16300, execution_notes: "טופל" }));
  expect(screen.getByText("חיסכון מוערך ₪16,300")).toBeInTheDocument();
});

test("savings line is absent when savings_ils is null (e.g. not yet done)", () => {
  renderCard(makeOrder({ type: "ai", status: "planned", savings_ils: null }));
  expect(screen.queryByText(/חיסכון מוערך/)).not.toBeInTheDocument();
});

test("savings line is absent for non-ai types even if done", () => {
  renderCard(makeOrder({ type: "preventive", status: "done", savings_ils: null, execution_notes: "בוצע" }));
  expect(screen.queryByText(/חיסכון מוערך/)).not.toBeInTheDocument();
});

// --- technician/manager controls, gated by can_update -----------------------------

test("can_update=false hides all status controls regardless of status", () => {
  renderCard(makeOrder({ can_update: false, status: "planned" }));
  expect(screen.queryByRole("button", { name: "התחל ביצוע" })).not.toBeInTheDocument();
  renderCard(makeOrder({ can_update: false, status: "in_progress" }));
  expect(screen.queryByRole("button", { name: "סיים עבודה" })).not.toBeInTheDocument();
});

test("can_update=true + planned shows 'התחל ביצוע', which PATCHes status=in_progress and calls onUpdated", async () => {
  apiFetchMock.mockResolvedValue({ id: 1, status: "in_progress" });
  const onUpdated = vi.fn();
  renderCard(makeOrder({ can_update: true, status: "planned" }), onUpdated);

  await act(async () => {
    screen.getByRole("button", { name: "התחל ביצוע" }).click();
  });

  expect(apiFetchMock).toHaveBeenCalledWith("/api/work-orders/1", {
    method: "PATCH",
    body: JSON.stringify({ status: "in_progress" }),
  });
  expect(onUpdated).toHaveBeenCalled();
});

test("can_update=true + in_progress shows 'סיים עבודה', which opens a required-notes dialog", async () => {
  renderCard(makeOrder({ can_update: true, status: "in_progress" }));

  await act(async () => {
    screen.getByRole("button", { name: "סיים עבודה" }).click();
  });

  const dialog = screen.getByRole("dialog", { name: "תיעוד ביצוע" });
  const submit = within(dialog).getByRole("button", { name: "שמור וסיים" });
  // Empty notes -> submit is blocked.
  expect(submit).toBeDisabled();
});

test("filling the notes textarea enables submit, which PATCHes status=done + execution_notes and calls onUpdated", async () => {
  apiFetchMock.mockResolvedValue({ id: 1, status: "done" });
  const onUpdated = vi.fn();
  renderCard(makeOrder({ can_update: true, status: "in_progress" }), onUpdated);

  await act(async () => {
    screen.getByRole("button", { name: "סיים עבודה" }).click();
  });
  const dialog = screen.getByRole("dialog", { name: "תיעוד ביצוע" });
  const textarea = within(dialog).getByLabelText("תיעוד ביצוע");

  await act(async () => {
    fireEvent.change(textarea, { target: { value: "הוחלף מסנן" } });
  });

  const submit = within(dialog).getByRole("button", { name: "שמור וסיים" });
  expect(submit).not.toBeDisabled();

  await act(async () => {
    submit.click();
  });

  expect(apiFetchMock).toHaveBeenCalledWith("/api/work-orders/1", {
    method: "PATCH",
    body: JSON.stringify({ status: "done", execution_notes: "הוחלף מסנן" }),
  });
  expect(onUpdated).toHaveBeenCalled();
});

test("a PATCH failure (e.g. 422) shows the API's detail and does not call onUpdated", async () => {
  apiFetchMock.mockRejectedValue(new ApiError(422, "execution_notes_required"));
  const onUpdated = vi.fn();
  renderCard(makeOrder({ can_update: true, status: "planned" }), onUpdated);

  await act(async () => {
    screen.getByRole("button", { name: "התחל ביצוע" }).click();
  });

  expect(screen.getByText("execution_notes_required")).toBeInTheDocument();
  expect(onUpdated).not.toHaveBeenCalled();
});

test("done status never shows status controls even when can_update is true", () => {
  renderCard(makeOrder({ can_update: true, status: "done", execution_notes: "בוצע" }));
  expect(screen.queryByRole("button", { name: "התחל ביצוע" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "סיים עבודה" })).not.toBeInTheDocument();
});
