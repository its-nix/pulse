import { createContext, useContext } from "react";
import {
  useNotificationsSocket,
  type UseNotificationsSocketResult,
} from "./useNotificationsSocket";

const NotificationsContext = createContext<UseNotificationsSocketResult | null>(null);

/**
 * Single shared `useNotificationsSocket` connection for the whole authenticated shell — mounted
 * once in `App.tsx` (only once a user session exists, i.e. "connect on auth" per the brief) so
 * the header badge and the alerts bell both observe the same socket instead of each opening
 * their own.
 *
 * Push notifications disabled (client request): browser web-push subscription (the
 * `PushSubscribeBanner` opt-in + `push.ts` service-worker registration) and the in-app toast
 * popups are no longer rendered — alerts surface as a LIST behind the Header bell instead. This
 * live WebSocket stays: it's the source of the bell's live `badgeCount`. Do NOT reintroduce a
 * browser Push API subscription here.
 */
export function NotificationsProvider({ children }: { children: React.ReactNode }) {
  const state = useNotificationsSocket();
  return (
    <NotificationsContext.Provider value={state}>{children}</NotificationsContext.Provider>
  );
}

export function useNotifications(): UseNotificationsSocketResult {
  const ctx = useContext(NotificationsContext);
  if (!ctx) throw new Error("useNotifications outside NotificationsProvider");
  return ctx;
}
