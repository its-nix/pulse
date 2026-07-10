import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import PushSubscribeBanner from "./PushSubscribeBanner";

const apiFetchMock = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({
  apiFetch: apiFetchMock,
}));

const registerServiceWorkerMock = vi.hoisted(() => vi.fn());
const subscribeToPushMock = vi.hoisted(() => vi.fn());
vi.mock("./push", () => ({
  registerServiceWorker: registerServiceWorkerMock,
  subscribeToPush: subscribeToPushMock,
}));

const DISMISS_KEY = "pdm.push_banner_dismissed";
const SESSION_SUBSCRIBED_KEY = "pdm.push_subscribed_session";

function stubNotification(permission: NotificationPermission) {
  const requestPermission = vi.fn().mockResolvedValue(permission);
  vi.stubGlobal("Notification", { permission, requestPermission });
  return requestPermission;
}

/** Flush the microtask queue so the init effect's chained awaits settle. */
async function flush() {
  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
    await Promise.resolve();
  });
}

beforeEach(() => {
  apiFetchMock.mockReset();
  registerServiceWorkerMock.mockReset().mockResolvedValue(null);
  subscribeToPushMock.mockReset().mockResolvedValue(undefined);
  localStorage.clear();
  sessionStorage.clear();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

test("shows the banner when permission is default and a VAPID key is configured", async () => {
  stubNotification("default");
  apiFetchMock.mockResolvedValue({ key: "abc123" });
  render(<PushSubscribeBanner />);
  await flush();

  expect(screen.getByTestId("push-banner")).toBeInTheDocument();
  expect(screen.getByText("הפעל התראות דחיפה")).toBeInTheDocument();
});

test("stays hidden when the VAPID key is empty (push disabled server-side)", async () => {
  stubNotification("default");
  apiFetchMock.mockResolvedValue({ key: "" });
  render(<PushSubscribeBanner />);
  await flush();

  expect(screen.queryByTestId("push-banner")).not.toBeInTheDocument();
});

test("stays hidden when previously dismissed (localStorage)", async () => {
  localStorage.setItem(DISMISS_KEY, "1");
  stubNotification("default");
  apiFetchMock.mockResolvedValue({ key: "abc123" });
  render(<PushSubscribeBanner />);
  await flush();

  expect(screen.queryByTestId("push-banner")).not.toBeInTheDocument();
});

test("stays hidden when permission is denied", async () => {
  stubNotification("denied");
  apiFetchMock.mockResolvedValue({ key: "abc123" });
  render(<PushSubscribeBanner />);
  await flush();

  expect(screen.queryByTestId("push-banner")).not.toBeInTheDocument();
  expect(subscribeToPushMock).not.toHaveBeenCalled();
});

test("permission already granted: no banner, silently subscribes once", async () => {
  stubNotification("granted");
  apiFetchMock.mockResolvedValue({ key: "abc123" });
  render(<PushSubscribeBanner />);
  await flush();

  expect(screen.queryByTestId("push-banner")).not.toBeInTheDocument();
  expect(subscribeToPushMock).toHaveBeenCalledWith("abc123");
  expect(sessionStorage.getItem(SESSION_SUBSCRIBED_KEY)).toBe("1");
});

test("clicking 'הפעל התראות דחיפה' requests permission and subscribes on grant", async () => {
  const requestPermission = stubNotification("default");
  requestPermission.mockResolvedValue("granted");
  apiFetchMock.mockResolvedValue({ key: "abc123" });
  render(<PushSubscribeBanner />);
  await flush();

  await act(async () => {
    screen.getByText("הפעל התראות דחיפה").click();
    await Promise.resolve();
    await Promise.resolve();
  });

  expect(requestPermission).toHaveBeenCalled();
  expect(subscribeToPushMock).toHaveBeenCalledWith("abc123");
  expect(screen.queryByTestId("push-banner")).not.toBeInTheDocument();
});

test("clicking 'לא עכשיו' dismisses and remembers via localStorage", async () => {
  stubNotification("default");
  apiFetchMock.mockResolvedValue({ key: "abc123" });
  render(<PushSubscribeBanner />);
  await flush();

  act(() => {
    screen.getByText("לא עכשיו").click();
  });

  expect(screen.queryByTestId("push-banner")).not.toBeInTheDocument();
  expect(localStorage.getItem(DISMISS_KEY)).toBe("1");
});
