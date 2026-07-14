import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import type { AlertSeverity } from "../api/types";
import { useNotifications } from "./NotificationsContext";
import type { NotificationAlertEvent } from "./useNotificationsSocket";

interface Toast {
  key: string;
  alert: NotificationAlertEvent;
}

const AUTO_DISMISS_MS = 6000;
const MAX_TOASTS = 3;

const SEVERITY_BORDER_CLASS: Record<AlertSeverity, string> = {
  critical: "border-red-500",
  warning: "border-orange-500",
  info: "border-slate-300",
};

/**
 * Global toast host (Plan 5 Task 8, PRD §6.1) — mounted once in the app shell, bottom-left
 * corner (fixed physical position regardless of RTL text direction), stacks up to 3 with the
 * oldest dropped first, each auto-dismisses after 6s independent of any later arrival, click
 * navigates to the toast's branch situation view (Plan 10: `/alerts` is retired, and a bare
 * redirect to `/situation` would drop the branch context the toast actually carries).
 *
 * Per-toast dismiss timers are tracked in a ref map rather than as a `useEffect` cleanup keyed
 * on `lastAlert`: an effect cleanup tied to that dependency would cancel toast A's timer the
 * moment toast B arrives (React tears down the previous effect instance before running the new
 * one), which would leave A on screen forever instead of dismissing it on its own schedule.
 */
export default function ToastHost() {
  const { lastAlert } = useNotifications();
  const [toasts, setToasts] = useState<Toast[]>([]);
  const navigate = useNavigate();
  const seqRef = useRef(0);
  const timersRef = useRef(new Map<string, ReturnType<typeof setTimeout>>());

  // Unmount-only cleanup: clears every still-pending dismiss timer.
  useEffect(() => {
    const timers = timersRef.current;
    return () => {
      timers.forEach((timer) => clearTimeout(timer));
      timers.clear();
    };
  }, []);

  useEffect(() => {
    if (!lastAlert) return;
    seqRef.current += 1;
    const key = `${lastAlert.id}-${lastAlert.repeat_count}-${seqRef.current}`;

    setToasts((prev) => {
      const next = [...prev, { key, alert: lastAlert }];
      const overflow = next.length - MAX_TOASTS;
      if (overflow > 0) {
        for (const dropped of next.slice(0, overflow)) {
          const timer = timersRef.current.get(dropped.key);
          if (timer) {
            clearTimeout(timer);
            timersRef.current.delete(dropped.key);
          }
        }
      }
      return next.slice(Math.max(0, overflow));
    });

    const timer = setTimeout(() => {
      timersRef.current.delete(key);
      setToasts((prev) => prev.filter((toast) => toast.key !== key));
    }, AUTO_DISMISS_MS);
    timersRef.current.set(key, timer);
  }, [lastAlert]);

  function dismiss(key: string) {
    const timer = timersRef.current.get(key);
    if (timer) {
      clearTimeout(timer);
      timersRef.current.delete(key);
    }
    setToasts((prev) => prev.filter((toast) => toast.key !== key));
  }

  function handleClick(key: string, alert: NotificationAlertEvent) {
    dismiss(key);
    navigate(`/situation?scope=${encodeURIComponent(`branch:${alert.branch_id}`)}`);
  }

  if (toasts.length === 0) return null;

  return (
    <div className="fixed bottom-4 left-4 z-40 flex w-80 max-w-[calc(100vw-2rem)] flex-col gap-2">
      {toasts.map((toast) => (
        <div
          key={toast.key}
          data-testid="toast"
          className={`flex items-start gap-2 rounded-lg border-r-4 bg-white p-3 shadow-lg ${SEVERITY_BORDER_CLASS[toast.alert.severity]}`}
        >
          <button
            type="button"
            className="flex-1 text-right"
            onClick={() => handleClick(toast.key, toast.alert)}
          >
            <p className="text-sm font-semibold text-slate-900">{toast.alert.title}</p>
            <p className="text-xs text-slate-500">{toast.alert.branch_name}</p>
          </button>
          <button
            type="button"
            aria-label="סגור התראה"
            onClick={() => dismiss(toast.key)}
            className="text-slate-400 hover:text-slate-600"
          >
            ✕
          </button>
        </div>
      ))}
    </div>
  );
}
