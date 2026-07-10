import { createContext, useContext } from "react";
import {
  useNotificationsSocket,
  type UseNotificationsSocketResult,
} from "./useNotificationsSocket";

const NotificationsContext = createContext<UseNotificationsSocketResult | null>(null);

/**
 * Single shared `useNotificationsSocket` connection for the whole authenticated shell — mounted
 * once in `App.tsx` (only once a user session exists, i.e. "connect on auth" per the brief) so
 * the header badge, the toast host, and the alerts page all observe the same socket instead of
 * each opening their own.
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
