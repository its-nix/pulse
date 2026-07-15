import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, test, vi } from "vitest";
import MobileMenu from "./MobileMenu";

const logoutMock = vi.hoisted(() => vi.fn());
const authMock = vi.hoisted(() => ({
  user: {
    username: "arik",
    display_name: "אריק — מנהל אחזקה ארצי",
    role: "national_manager",
    region: null as string | null,
  },
  logout: logoutMock,
}));
vi.mock("../auth/AuthContext", () => ({
  useAuth: () => authMock,
}));

function setRole(role: string) {
  authMock.user.role = role;
}

function renderMenu() {
  return render(
    <MemoryRouter>
      <MobileMenu />
    </MemoryRouter>,
  );
}

afterEach(() => {
  logoutMock.mockClear();
  setRole("national_manager");
});

test("the hamburger opens the drawer, which shows name, logout, security badge and clock", () => {
  renderMenu();
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "תפריט" }));

  const dialog = screen.getByRole("dialog");
  expect(within(dialog).getByText("אריק — מנהל אחזקה ארצי")).toBeInTheDocument();
  expect(within(dialog).getByRole("button", { name: "התנתקות" })).toBeInTheDocument();
  expect(
    within(dialog).getByText("רשת סלולרית נפרדת (APN פרטי) — מנותק מרשת הבנק"),
  ).toBeInTheDocument();
  expect(within(dialog).getByLabelText("שעון").textContent).toMatch(/^\d{2}:\d{2}:\d{2}$/);
  // Bottom clearance so the clock/badge clear the fixed BottomNav bar (pb-24).
  expect(dialog).toHaveClass("pb-24");
});

test("aria-expanded reflects the open state", () => {
  renderMenu();
  const button = screen.getByRole("button", { name: "תפריט" });
  expect(button).toHaveAttribute("aria-expanded", "false");
  fireEvent.click(button);
  expect(screen.getByRole("button", { name: "תפריט" })).toHaveAttribute("aria-expanded", "true");
});

test("for a national manager the drawer shows both admin links with correct hrefs", () => {
  renderMenu();
  fireEvent.click(screen.getByRole("button", { name: "תפריט" }));
  const dialog = screen.getByRole("dialog");
  expect(within(dialog).getByRole("link", { name: "פאנל הדגמה" })).toHaveAttribute("href", "/demo");
  expect(within(dialog).getByRole("link", { name: "ניהול הרשאות" })).toHaveAttribute(
    "href",
    "/admin/allowlist",
  );
});

test("for a non-national role the drawer hides the admin links", () => {
  setRole("regional_manager");
  renderMenu();
  fireEvent.click(screen.getByRole("button", { name: "תפריט" }));
  const dialog = screen.getByRole("dialog");
  expect(within(dialog).queryByRole("link", { name: "פאנל הדגמה" })).not.toBeInTheDocument();
  expect(within(dialog).queryByRole("link", { name: "ניהול הרשאות" })).not.toBeInTheDocument();
});

test("the logout button calls the auth logout", () => {
  renderMenu();
  fireEvent.click(screen.getByRole("button", { name: "תפריט" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "התנתקות" }));
  expect(logoutMock).toHaveBeenCalledTimes(1);
});

test("Escape closes the drawer", () => {
  renderMenu();
  fireEvent.click(screen.getByRole("button", { name: "תפריט" }));
  expect(screen.getByRole("dialog")).toBeInTheDocument();
  act(() => {
    fireEvent.keyDown(window, { key: "Escape" });
  });
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

test("clicking the backdrop closes the drawer", () => {
  const { container } = renderMenu();
  fireEvent.click(screen.getByRole("button", { name: "תפריט" }));
  const backdrop = container.querySelector(".bg-black\\/30");
  expect(backdrop).not.toBeNull();
  fireEvent.click(backdrop!);
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

test("clicking a link inside the drawer closes it", () => {
  renderMenu();
  fireEvent.click(screen.getByRole("button", { name: "תפריט" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("link", { name: "פאנל הדגמה" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

test("does not use window.confirm", () => {
  const confirmSpy = vi.spyOn(window, "confirm");
  renderMenu();
  fireEvent.click(screen.getByRole("button", { name: "תפריט" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "התנתקות" }));
  expect(confirmSpy).not.toHaveBeenCalled();
  confirmSpy.mockRestore();
});
