import { useEffect, useState } from "react";
import { apiFetch, triggerUnauthorized } from "../api/client";
import type { AlertSeverity, AlertsBadge } from "../api/types";

/** `{"type":"alert","alert":{...}}` frame payload (Task 7 report). */
export interface NotificationAlertEvent {
  id: number;
  branch_id: number;
  branch_name: string;
  title: string;
  severity: AlertSeverity;
  status: string;
  opened_at: string;
  repeat_count: number;
}

interface AlertFrame {
  type: "alert";
  alert: NotificationAlertEvent;
}

interface BadgeFrame {
  type: "badge";
  open: number;
}

type NotificationFrame = AlertFrame | BadgeFrame;

const BACKOFF_START_MS = 1000;
const BACKOFF_CAP_MS = 5000;
/** Close code the WS uses for "session gone" (missing/invalid/revoked mid-stream) — Task 7 report. */
const UNAUTHORIZED_CLOSE_CODE = 4401;

export interface UseNotificationsSocketResult {
  lastAlert: NotificationAlertEvent | null;
  badgeCount: number;
  connected: boolean;
}

/**
 * Live connection to `WS /api/ws/notifications` (Plan 5 Task 7/8, PRD §6).
 *
 * Mirrors `useLiveTelemetry`'s reconnect-with-backoff shape (1s → 2s → 4s → 5s-capped, reset
 * after a successful open) with one addition: a close with code 4401 means the session was
 * revoked or expired mid-stream (the WS re-validates every `ws_reauth_seconds`), so it must be
 * treated like the global 401 handler — log out, don't reconnect — rather than retried.
 *
 * `badgeCount` seeds from `GET /api/alerts/badge` on mount (so the tab badge is correct before
 * the socket's first frame arrives), then tracks the `badge` frame that follows every `alert`
 * frame the server sends.
 */
export function useNotificationsSocket(): UseNotificationsSocketResult {
  const [lastAlert, setLastAlert] = useState<NotificationAlertEvent | null>(null);
  const [badgeCount, setBadgeCount] = useState(0);
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    let cancelled = false;
    apiFetch<AlertsBadge>("/api/alerts/badge")
      .then((result) => {
        if (!cancelled) setBadgeCount(result.open);
      })
      .catch(() => {
        // Best-effort seed; the WS's own `badge` frames will correct it once connected.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let intentionalClose = false;
    let backoffMs = BACKOFF_START_MS;
    let reconnectTimer: ReturnType<typeof setTimeout> | undefined;
    let currentSocket: WebSocket | undefined;

    const connect = () => {
      const protocol = location.protocol === "https:" ? "wss" : "ws";
      const socket = new WebSocket(`${protocol}://${location.host}/api/ws/notifications`);

      socket.onopen = () => {
        backoffMs = BACKOFF_START_MS;
        setConnected(true);
      };

      socket.onmessage = (event) => {
        try {
          const frame = JSON.parse(event.data) as NotificationFrame;
          if (frame.type === "alert") {
            setLastAlert(frame.alert);
          } else if (frame.type === "badge") {
            setBadgeCount(frame.open);
          }
        } catch (err) {
          console.warn("Failed to parse notifications frame:", err);
        }
      };

      socket.onclose = (event) => {
        setConnected(false);
        if (event.code === UNAUTHORIZED_CLOSE_CODE) {
          intentionalClose = true;
          triggerUnauthorized();
          return;
        }
        if (intentionalClose) return;
        reconnectTimer = setTimeout(() => {
          connect();
        }, backoffMs);
        backoffMs = Math.min(backoffMs * 2, BACKOFF_CAP_MS);
      };

      socket.onerror = () => {
        setConnected(false);
      };

      currentSocket = socket;
    };

    connect();

    return () => {
      intentionalClose = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      currentSocket?.close();
    };
  }, []);

  return { lastAlert, badgeCount, connected };
}
