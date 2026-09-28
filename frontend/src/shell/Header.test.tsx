import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, test, vi } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import { BrandingProvider } from "../branding/BrandingContext";
import Header from "./Header";

function stubFetch(role = "national_manager") {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          username: "arik",
          display_name: "אריק — מנהל אחזקה ארצי",
          role,
          region: role === "national_manager" ? null : "צפון",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    ),
  );
}

function renderHeader(initialEntries: string[] = ["/"], role = "national_manager") {
  stubFetch(role);
  return render(
    <MemoryRouter initialEntries={initialEntries}>
      <AuthProvider>
        <Header />
      </AuthProvider>
    </MemoryRouter>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

test("renders the verbatim title, subtitle and security badge", () => {
  renderHeader();
  expect(screen.getByText("בניין חכם")).toBeInTheDocument();
  expect(
    screen.getByText("ניטור חכם של מערכות הסניף · בנק הפועלים"),
  ).toBeInTheDocument();
  expect(
    screen.getByText("רשת סלולרית נפרדת (APN פרטי) — מנותק מרשת הבנק"),
  ).toBeInTheDocument();
});

test("current branding: partner logo shown and no data notice", () => {
  renderHeader();
  expect(screen.getByAltText("A.Unite Consulting")).toBeInTheDocument();
  expect(screen.queryByRole("note")).not.toBeInTheDocument();
});

// Public demo instance: neutral branding and one "all data is simulated" line, from settings.
test("public demo branding: product and bank names swapped, no partner logo, one data notice", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input.toString();
      const body = url.startsWith("/api/branding")
        ? {
            product_name: "Pulse",
            org_name: "בנק לדוגמה",
            partner_logo: false,
            data_notice: "כל הנתונים בהדגמה זו מדומים",
          }
        : { username: "galit.exec", display_name: "גלית — הנהלה", role: "executive", region: null };
      return Promise.resolve(
        new Response(JSON.stringify(body), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );
    }),
  );
  render(
    <MemoryRouter>
      <BrandingProvider>
        <AuthProvider>
          <Header />
        </AuthProvider>
      </BrandingProvider>
    </MemoryRouter>,
  );
  expect(await screen.findByText("Pulse")).toBeInTheDocument();
  expect(screen.getByText("ניטור חכם של מערכות הסניף · בנק לדוגמה")).toBeInTheDocument();
  expect(screen.queryByText(/בנק הפועלים/)).not.toBeInTheDocument();
  expect(screen.queryByText("בניין חכם")).not.toBeInTheDocument();
  expect(screen.queryByAltText("A.Unite Consulting")).not.toBeInTheDocument();
  expect(screen.getByRole("note")).toHaveTextContent("כל הנתונים בהדגמה זו מדומים");
});

test("renders the alerts bell button in the top bar", () => {
  renderHeader();
  expect(screen.getByRole("button", { name: "התראות" })).toBeInTheDocument();
});

test("live clock renders HH:MM:SS and ticks every second", () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-07-08T10:00:00.500Z"));
  renderHeader();

  const clock = screen.getByLabelText("שעון");
  expect(clock.textContent).toMatch(/^\d{2}:\d{2}:\d{2}$/);
  const before = clock.textContent;

  act(() => {
    vi.advanceTimersByTime(1000);
  });

  expect(clock.textContent).toMatch(/^\d{2}:\d{2}:\d{2}$/);
  expect(clock.textContent).not.toBe(before);
});

test("active tab underline follows the current route", () => {
  renderHeader(["/insights"]);
  const active = screen.getByRole("link", { name: "תובנות AI" });
  const inactive = screen.getByRole("link", { name: "תמונת מצב" });
  expect(active.className).toMatch(/border-blue-600/);
  expect(inactive.className).not.toMatch(/border-blue-600/);
});

// Plan 7 Task 5 (spec §4.7): the demo panel's header entry point is national-manager-only.
test("shows the demo panel link for a national manager, pointing at /demo", async () => {
  renderHeader();
  const link = await screen.findByRole("link", { name: "פאנל הדגמה" });
  expect(link.getAttribute("href")).toBe("/demo");
});

test("hides the demo panel link for every other role", async () => {
  renderHeader(["/"], "regional_manager");
  // Wait for the auth fetch to resolve (some other, always-present element) before asserting absence.
  await screen.findByText("אריק — מנהל אחזקה ארצי");
  expect(screen.queryByRole("link", { name: "פאנל הדגמה" })).not.toBeInTheDocument();
});

// Client request: the work-plan screen's header entry point is manager-only (national OR regional).
test("shows the work-plan link for a national manager, pointing at /work-plan", async () => {
  renderHeader();
  const link = await screen.findByRole("link", { name: "תכנית עבודה" });
  expect(link.getAttribute("href")).toBe("/work-plan");
});

test("shows the work-plan link for a regional manager too", async () => {
  renderHeader(["/"], "regional_manager");
  const link = await screen.findByRole("link", { name: "תכנית עבודה" });
  expect(link.getAttribute("href")).toBe("/work-plan");
});

test("hides the work-plan link for a technician", async () => {
  renderHeader(["/"], "technician");
  await screen.findByText("אריק — מנהל אחזקה ארצי");
  expect(screen.queryByRole("link", { name: "תכנית עבודה" })).not.toBeInTheDocument();
});

test("hides the work-plan link for an executive", async () => {
  renderHeader(["/"], "executive");
  await screen.findByText("אריק — מנהל אחזקה ארצי");
  expect(screen.queryByRole("link", { name: "תכנית עבודה" })).not.toBeInTheDocument();
});

// Plan 11 Task 6: the allowlist admin screen's header entry point is national-manager-only too.
test("shows the allowlist admin link for a national manager, pointing at /admin/allowlist", async () => {
  renderHeader();
  const link = await screen.findByRole("link", { name: "ניהול הרשאות" });
  expect(link.getAttribute("href")).toBe("/admin/allowlist");
});

test("hides the allowlist admin link for every other role", async () => {
  renderHeader(["/"], "regional_manager");
  await screen.findByText("אריק — מנהל אחזקה ארצי");
  expect(screen.queryByRole("link", { name: "ניהול הרשאות" })).not.toBeInTheDocument();
});

// Mobile shell: the same national-only links ALSO live in the hamburger drawer. Before opening it
// they're only in the desktop cluster (no duplicate), so the assertions above stay unambiguous.
test("opening the mobile hamburger reveals the drawer with the national-only admin links", async () => {
  renderHeader();
  await screen.findByRole("link", { name: "פאנל הדגמה" }); // wait for auth to resolve

  fireEvent.click(screen.getByRole("button", { name: "תפריט" }));
  const dialog = screen.getByRole("dialog");
  expect(within(dialog).getByRole("link", { name: "פאנל הדגמה" })).toHaveAttribute("href", "/demo");
  expect(within(dialog).getByRole("link", { name: "ניהול הרשאות" })).toHaveAttribute(
    "href",
    "/admin/allowlist",
  );
  expect(within(dialog).getByText("אריק — מנהל אחזקה ארצי")).toBeInTheDocument();
});

test("the mobile drawer omits the admin links for a non-national role", async () => {
  renderHeader(["/"], "regional_manager");
  await screen.findByText("אריק — מנהל אחזקה ארצי");

  fireEvent.click(screen.getByRole("button", { name: "תפריט" }));
  const dialog = screen.getByRole("dialog");
  expect(within(dialog).queryByRole("link", { name: "פאנל הדגמה" })).not.toBeInTheDocument();
  expect(within(dialog).queryByRole("link", { name: "ניהול הרשאות" })).not.toBeInTheDocument();
});

// --- isolation badge (ICP review 2026-09-08) ---
// All three buyer personas flagged the always-on badge as an unverifiable standing claim. It
// stays (the PRD mandates it) but now leads to its own scope.

test("the isolation badge opens a panel separating what is isolated from what is not", async () => {
  renderHeader();

  expect(screen.queryByTestId("isolation-detail")).not.toBeInTheDocument();

  fireEvent.click(screen.getByTestId("isolation-badge"));

  const panel = screen.getByTestId("isolation-detail");
  expect(panel).toHaveTextContent("מבודד");
  // The security reviewer's actual objection: the badge describes the sensor path and says
  // nothing about the browser session the reader is using right now.
  expect(panel).toHaveTextContent(/לא מבודד/);
  expect(panel).toHaveTextContent(/הגלישה שלך/);
});

test("the isolation panel closes again", async () => {
  renderHeader();

  fireEvent.click(screen.getByTestId("isolation-badge"));
  expect(screen.getByTestId("isolation-detail")).toBeInTheDocument();

  fireEvent.click(screen.getByText("סגירה"));
  expect(screen.queryByTestId("isolation-detail")).not.toBeInTheDocument();
});
