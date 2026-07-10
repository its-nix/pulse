import { useEffect, useState } from "react";
import { apiFetch } from "../api/client";
import type { VapidKeyResponse } from "../api/types";
import { registerServiceWorker, subscribeToPush } from "./push";

const DISMISS_KEY = "pdm.push_banner_dismissed";
const SESSION_SUBSCRIBED_KEY = "pdm.push_subscribed_session";

/**
 * Web Push opt-in banner (Plan 5 Task 8, PRD §6.3). Shown only when:
 * - the browser supports `Notification` at all,
 * - the backend has a VAPID key configured (`GET /api/push/vapid-key` non-empty — empty means
 *   push is disabled server-side, per Task 7's contract),
 * - permission is still `"default"` (never asked, never denied), and
 * - the user hasn't dismissed the banner before (remembered in localStorage — "not now" is
 *   sticky across sessions, unlike browser permission prompts which reset on denial only).
 *
 * If permission is already `"granted"` (e.g. from a previous session before this banner
 * existed), there's nothing to ask — silently (re-)subscribe once per browser session instead,
 * since a subscription can go stale (browser storage cleared, key rotated) without the user
 * ever seeing `"denied"`.
 */
export default function PushSubscribeBanner() {
  const [visible, setVisible] = useState(false);
  const [vapidKey, setVapidKey] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function init() {
      if (typeof Notification === "undefined") return;

      await registerServiceWorker();

      let key: string;
      try {
        const result = await apiFetch<VapidKeyResponse>("/api/push/vapid-key");
        key = result.key;
      } catch {
        return;
      }
      if (cancelled || !key) return;

      if (Notification.permission === "default") {
        if (localStorage.getItem(DISMISS_KEY)) return;
        setVapidKey(key);
        setVisible(true);
      } else if (Notification.permission === "granted") {
        if (sessionStorage.getItem(SESSION_SUBSCRIBED_KEY)) return;
        sessionStorage.setItem(SESSION_SUBSCRIBED_KEY, "1");
        subscribeToPush(key).catch(() => {
          // Best-effort; a failed silent resubscribe isn't worth surfacing to the user.
        });
      }
      // "denied" -> nothing to do; the browser won't prompt again anyway.
    }

    init();
    return () => {
      cancelled = true;
    };
  }, []);

  async function handleAccept() {
    if (!vapidKey) return;
    const key = vapidKey;
    setVisible(false);
    try {
      const permission = await Notification.requestPermission();
      if (permission === "granted") {
        await subscribeToPush(key);
      }
    } catch {
      // Best-effort; the banner is already dismissed either way.
    }
  }

  function handleDismiss() {
    localStorage.setItem(DISMISS_KEY, "1");
    setVisible(false);
  }

  if (!visible) return null;

  return (
    <div
      data-testid="push-banner"
      className="fixed bottom-4 right-4 z-40 flex max-w-[calc(100vw-2rem)] items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-lg sm:w-96"
    >
      <p className="flex-1 text-sm text-slate-700">
        קבלו התראות דחיפה על אירועים קריטיים גם כשהאפליקציה סגורה
      </p>
      <div className="flex shrink-0 flex-col gap-2">
        <button
          type="button"
          onClick={handleAccept}
          className="rounded-lg bg-red-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-red-700"
        >
          הפעל התראות דחיפה
        </button>
        <button
          type="button"
          onClick={handleDismiss}
          className="text-sm text-slate-500 hover:text-slate-700"
        >
          לא עכשיו
        </button>
      </div>
    </div>
  );
}
